"""Bounded HTTP downloads and an auditable content-addressed PDF archive.

Run with ``python3 -m crawler.fetch --help``. Network success never approves
a document's legal validity; every new content version starts pending review.
"""
import argparse
from contextlib import contextmanager
from copy import deepcopy
from datetime import date, datetime, timezone
import fcntl
import hashlib
from http.client import IncompleteRead
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from crawler.snapshot import import_pdf


ROOT = Path(__file__).resolve().parents[1]
OFFICIAL_DOMAINS = ("vbpl.vn", "moj.gov.vn", "chinhphu.vn", "cdnchinhphu.vn")
RETRYABLE = {408, 429, 500, 502, 503, 504}


class CrawlError(RuntimeError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as reader:
        while block := reader.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def check_url(url, allow_localhost=False):
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if allow_localhost and host in {"127.0.0.1", "localhost"} and parsed.scheme == "http":
        return
    if (parsed.scheme != "https" or parsed.username or parsed.password
            or parsed.port not in {None, 443}
            or not any(host == domain or host.endswith("." + domain) for domain in OFFICIAL_DOMAINS)):
        raise ValueError(f"Expected an HTTPS official source URL: {url}")


class SourceRedirects(HTTPRedirectHandler):
    def __init__(self, allow_localhost):
        super().__init__()
        self.allow_localhost = allow_localhost

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl, self.allow_localhost)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class SnapshotStore:
    def __init__(self, root, *, allow_localhost=False, sleep=time.sleep):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.allow_localhost = allow_localhost
        self.sleep = sleep
        self.opener = build_opener(SourceRedirects(allow_localhost))

    @contextmanager
    def _lock(self):
        with (self.root / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    def _manifest(self):
        path = self.root / "manifest.json"
        if not path.exists():
            return {"schema_version": 1, "artifacts": {}}
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("schema_version") != 1:
            raise CrawlError("Unsupported snapshot manifest version")
        return data

    def _save(self, data):
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.root, delete=False) as writer:
            temporary = Path(writer.name)
            try:
                json.dump(data, writer, ensure_ascii=False, indent=2)
                writer.write("\n")
                writer.flush()
                os.fsync(writer.fileno())
                os.replace(temporary, self.root / "manifest.json")
            finally:
                temporary.unlink(missing_ok=True)

    def _history(self, entry, outcome, **fields):
        with self._lock(), (self.root / "history.jsonl").open("a", encoding="utf-8") as writer:
            writer.write(json.dumps({"at": now(), "artifact_id": entry["artifact_id"],
                                     "outcome": outcome, **fields}, ensure_ascii=False) + "\n")
            writer.flush()
            os.fsync(writer.fileno())

    @staticmethod
    def _catalog_revision(artifact, entry):
        encoded = json.dumps(entry, ensure_ascii=False, sort_keys=True).encode("utf-8")
        digest = hashlib.sha256(encoded).hexdigest()
        revisions = artifact.setdefault("catalog_revisions", [])
        if not any(row["sha256"] == digest for row in revisions):
            revisions.append({"sha256": digest, "recorded_at": now(), "metadata": deepcopy(entry)})

    def _record(self, entry, path, provenance, source_url=None, headers=None):
        digest = path.stem
        timestamp = now()
        with self._lock():
            manifest = self._manifest()
            artifact = manifest["artifacts"].setdefault(entry["artifact_id"], {
                "document_id": entry["document_id"], "part": entry.get("part"), "versions": [],
            })
            if artifact["document_id"] != entry["document_id"] or artifact["part"] != entry.get("part"):
                raise CrawlError("Artifact identity changed; use a new artifact_id")
            self._catalog_revision(artifact, entry)
            version = next((v for v in artifact["versions"] if v["sha256"] == digest), None)
            if version is None:
                version = {
                    "sha256": digest, "file": str(path.relative_to(self.root)),
                    "size_bytes": path.stat().st_size, "first_seen_at": timestamp,
                    "review_status": "pending_review", "catalog_metadata": deepcopy(entry),
                    "observations": [],
                }
                artifact["versions"].append(version)
            observation = {"provenance": provenance, "source_url": source_url}
            if not any(all(row.get(k) == v for k, v in observation.items()) for row in version["observations"]):
                version["observations"].append({**observation, "retrieved_at": timestamp})
            artifact["current_sha256"] = digest
            artifact["last_checked_at"] = timestamp
            if provenance == "official_download":
                artifact["http_cache"] = {
                    "url": entry["source_url"], "sha256": digest,
                    "etag": headers.get("ETag"), "last_modified": headers.get("Last-Modified"),
                }
            self._save(manifest)
            return deepcopy(version)

    def cached(self, entry, digest=None):
        with self._lock():
            artifact = self._manifest()["artifacts"].get(entry["artifact_id"], {})
            wanted = digest or artifact.get("current_sha256")
            version = next((v for v in artifact.get("versions", []) if v["sha256"] == wanted), None)
        if version is None:
            raise CrawlError(f"No cached snapshot for {entry['artifact_id']}")
        path = self.root / version["file"]
        if not path.is_file() or sha256(path) != wanted:
            raise CrawlError(f"Missing or corrupt cached snapshot for {entry['artifact_id']}")
        return deepcopy(version)

    def import_local(self, entry, source):
        source = Path(source)
        with source.open("rb") as reader:
            if not reader.read(1024).lstrip().startswith(b"%PDF-"):
                raise CrawlError(f"Not a PDF: {source}")
        path = import_pdf(source, self.root / "objects")
        version = self._record(entry, path, "local_import")
        self._history(entry, "imported", sha256=version["sha256"], local_path=str(source))
        return version

    def fetch(self, entry, *, retries=2, timeout=20, max_bytes=64 * 1024 * 1024):
        url = entry["source_url"]
        check_url(url, self.allow_localhost)
        if retries < 0 or timeout <= 0 or max_bytes <= 0:
            raise ValueError("Invalid retry, timeout or download size limit")
        with self._lock():
            artifact = self._manifest()["artifacts"].get(entry["artifact_id"], {})
            cache = artifact.get("http_cache", {})
        headers = {"User-Agent": "TrafficLawSnapshot/1.0", "Accept": "application/pdf"}
        cached = None
        if cache.get("url") == url:
            try:
                cached = self.cached(entry, cache.get("sha256"))
            except CrawlError:
                pass  # Repair a missing/corrupt blob with an unconditional download.
            if cached is not None:
                if cache.get("etag"):
                    headers["If-None-Match"] = cache["etag"]
                if cache.get("last_modified"):
                    headers["If-Modified-Since"] = cache["last_modified"]
        for attempt in range(1, retries + 2):
            temporary = None
            retryable = True
            try:
                with self.opener.open(Request(url, headers=headers), timeout=timeout) as response:
                    check_url(response.url, self.allow_localhost)
                    with NamedTemporaryFile(dir=self.root, prefix=".download-", delete=False) as writer:
                        temporary = Path(writer.name)
                        total = 0
                        while block := response.read(64 * 1024):
                            total += len(block)
                            if total > max_bytes:
                                raise CrawlError("Download exceeds size limit")
                            writer.write(block)
                        length = response.headers.get("Content-Length")
                        if length is not None and total != int(length):
                            raise IncompleteRead(b"", int(length) - total)
                        writer.flush()
                        os.fsync(writer.fileno())
                    with temporary.open("rb") as reader:
                        if not reader.read(1024).lstrip().startswith(b"%PDF-"):
                            raise CrawlError("Source returned a non-PDF body")
                    path = import_pdf(temporary, self.root / "objects")
                    version = self._record(entry, path, "official_download", response.url, response.headers)
                self._history(entry, "downloaded", attempt=attempt, sha256=version["sha256"], url=url)
                return version
            except HTTPError as exc:
                status = exc.code
                exc.close()
                if status == 304 and cached is not None:
                    # Recheck the blob before accepting the server's cache response.
                    version = self.cached(entry, cached["sha256"])
                    with self._lock():
                        manifest = self._manifest()
                        artifact = manifest["artifacts"][entry["artifact_id"]]
                        self._catalog_revision(artifact, entry)
                        artifact["last_checked_at"] = now()
                        artifact["current_sha256"] = version["sha256"]
                        self._save(manifest)
                    self._history(entry, "not_modified", attempt=attempt, sha256=version["sha256"], url=url)
                    return version
                error = f"HTTP {status}"
                retryable = status in RETRYABLE
            except (URLError, TimeoutError, ConnectionError, IncompleteRead) as exc:
                error = f"{type(exc).__name__}: {exc}"
            except CrawlError as exc:
                error = str(exc)
                retryable = False
            except ValueError as exc:
                error = str(exc)
                retryable = False
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
            retry = retryable and attempt <= retries
            self._history(entry, "retry" if retry else "error", attempt=attempt, error=error, url=url)
            if not retry:
                raise CrawlError(f"{entry['artifact_id']}: {error}")
            self.sleep(min(2 ** (attempt - 1), 8))


def validate_catalog(catalog, base_dir):
    if catalog.get("schema_version") != 1 or not catalog.get("documents"):
        raise ValueError("Expected a nonempty v1 source catalog")
    seen = set()
    base = Path(base_dir).resolve()
    for entry in catalog["documents"]:
        for key in ("artifact_id", "document_id", "local_path", "official_page_url", "source_url",
                    "effective_events", "relations", "verification_status"):
            if key not in entry:
                raise ValueError(f"Missing catalog field: {key}")
        artifact_id = entry["artifact_id"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", artifact_id) or artifact_id in seen:
            raise ValueError(f"Invalid/duplicate artifact_id: {artifact_id}")
        seen.add(artifact_id)
        path = (base / entry["local_path"]).resolve()
        if not path.is_relative_to(base):
            raise ValueError("Local PDF must stay inside the source directory")
        for event in entry["effective_events"]:
            date.fromisoformat(event["date"])
            if not event.get("scope") or not event.get("kind"):
                raise ValueError("Effective event requires a scope and kind")


def crawl_catalog(store, catalog, base_dir, *, mode="download", retries=2, timeout=20):
    validate_catalog(catalog, base_dir)
    if mode not in {"download", "import", "offline"}:
        raise ValueError(f"Unknown crawl mode: {mode}")
    results = []
    for entry in catalog["documents"]:
        try:
            if mode == "import":
                version = store.import_local(entry, Path(base_dir) / entry["local_path"])
            elif mode == "offline":
                version = store.cached(entry)
            else:
                version = store.fetch(entry, retries=retries, timeout=timeout)
            results.append({"artifact_id": entry["artifact_id"], "status": "ok", "sha256": version["sha256"],
                            "file": version["file"], "review_status": version["review_status"]})
        except (CrawlError, OSError, ValueError) as exc:
            results.append({"artifact_id": entry["artifact_id"], "status": "error", "error": str(exc)})
    success = sum(row["status"] == "ok" for row in results)
    return {"mode": mode, "success_count": success, "failure_count": len(results) - success, "results": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--catalog", type=Path, default=ROOT / "crawler/catalog.json")
    parser.add_argument("--source-dir", type=Path, default=ROOT / "data/raw")
    parser.add_argument("--mode", choices=("download", "import", "offline"), default="download")
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--timeout", type=float, default=20)
    args = parser.parse_args()
    catalog = json.loads(args.catalog.read_text(encoding="utf-8"))
    report = crawl_catalog(SnapshotStore(args.archive), catalog, args.source_dir,
                           mode=args.mode, retries=args.retries, timeout=args.timeout)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(report["failure_count"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
