"""Follow official document/original/amendment links into a reviewable catalog.

Discovered links are candidates, not legal-effectiveness decisions. Raw source
pages are kept by hash so a changed page never erases the earlier observation.
"""
import argparse
from collections import deque
from copy import deepcopy
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import unquote_plus, urljoin, urldefrag
from urllib.request import Request, build_opener

from crawler.fetch import CrawlError, ROOT, RETRYABLE, SourceRedirects, check_url, now


class LinkParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            attrs = dict(attrs)
            self.current = {"href": attrs.get("href", ""), "label": attrs.get("title", "")}

    def handle_data(self, data):
        if self.current is not None:
            self.current["label"] += " " + data

    def handle_endtag(self, tag):
        if tag == "a" and self.current is not None:
            self.links.append(self.current)
            self.current = None


def extract_links(body, page_url, relevant_numbers=()):
    parser = LinkParser()
    parser.feed(body)
    result, seen = [], set()
    for link in parser.links:
        href = link["href"].strip()
        if not href or href.startswith(("#", "javascript:", "mailto:")):
            continue
        url = urldefrag(urljoin(page_url, href))[0]
        try:
            check_url(url)
        except ValueError:
            continue
        if url in seen:
            continue
        label = re.sub(r"\s+", " ", link["label"]).strip()
        normalized = unquote_plus(url).casefold()
        if ".pdf" in normalized or "format=pdf" in normalized:
            kind = "attachment"
        elif (any(part in normalized for part in ("/van-ban/", "/pages/vbpq-"))
              or "docid=" in normalized):
            kind = "related_document"
        else:
            continue
        lower_label = label.casefold()
        if kind == "related_document" and relevant_numbers:
            is_navigation = any(term in normalized for term in ("vbpq-vanbangoc", "vbpq-luocdo", "vbpq-thuoctinh", "vbpq-toanvan"))
            if not is_navigation and not any(number.casefold() in lower_label for number in relevant_numbers):
                continue  # Exclude the site's latest-document sidebar.
        hint = "unclassified"
        if any(term in lower_label for term in ("sửa đổi", "bổ sung", "đính chính")):
            hint = "amendment"
        elif any(term in lower_label for term in ("bãi bỏ", "thay thế", "đình chỉ")):
            hint = "repeal_or_replacement"
        elif "bản gốc" in lower_label or "vanbangoc" in normalized:
            hint = "original"
        result.append({"url": url, "label": label, "kind": kind, "relation_hint": hint,
                       "found_on": page_url, "verification_status": "pending_review"})
        seen.add(url)
    return result


def fetch_official_page(url, *, retries=2, timeout=15, max_bytes=2 * 1024 * 1024):
    check_url(url)
    opener = build_opener(SourceRedirects(False))
    for attempt in range(retries + 1):
        try:
            with opener.open(Request(url, headers={"User-Agent": "TrafficLawSnapshot/1.0"}), timeout=timeout) as response:
                body = response.read(max_bytes + 1)
                if len(body) > max_bytes:
                    raise CrawlError("Source page exceeds size limit")
                content_type = response.headers.get("Content-Type", "").casefold()
                if "html" not in content_type and not body.lstrip().lower().startswith((b"<!doctype html", b"<html")):
                    raise CrawlError("Expected an HTML document page")
                return body
        except HTTPError as exc:
            status = exc.code
            exc.close()
            if status not in RETRYABLE or attempt == retries:
                raise CrawlError(f"HTTP {status}: {url}") from exc
        except (URLError, TimeoutError, ConnectionError) as exc:
            if attempt == retries:
                raise CrawlError(f"Source page unavailable: {url}: {exc}") from exc
        time.sleep(min(2 ** attempt, 8))


def discover_catalog(catalog, archive, *, fetch_page=fetch_official_page, max_pages=8, max_depth=2):
    if max_pages < 1 or max_depth < 0:
        raise ValueError("Invalid discovery limits")
    resolved = deepcopy(catalog)
    archive = Path(archive)
    page_dir = archive / "source_pages"
    page_dir.mkdir(parents=True, exist_ok=True)
    cache = {}
    results = []
    for entry in resolved["documents"]:
        numbers = [entry["number"]] if entry.get("number") else []
        for relation in entry.get("relations", []):
            if relation.get("document_number"):
                numbers.append(relation["document_number"])
            numbers.extend(other["number"] for other in resolved["documents"]
                           if other.get("number") and other["document_id"] == relation.get("document_id"))
        queue = deque([(entry["official_page_url"], 0)])
        seen, links, pages = set(), [], []
        truncated = False
        while queue:
            url, depth = queue.popleft()
            if url in seen:
                continue
            if len(seen) >= max_pages:
                truncated = True
                break
            seen.add(url)
            try:
                if url not in cache:
                    check_url(url)
                    body = fetch_page(url)
                    digest = hashlib.sha256(body).hexdigest()
                    path = page_dir / (digest + ".html")
                    if not path.exists():
                        path.write_bytes(body)
                    cache[url] = {"url": url, "sha256": digest, "file": str(path.relative_to(archive)),
                                  "retrieved_at": now(), "body": body.decode("utf-8-sig")}
                page = cache[url]
                pages.append({k: v for k, v in page.items() if k != "body"})
                page_links = extract_links(page["body"], url, numbers)
                links.extend(page_links)
                for link in page_links:
                    if link["kind"] == "related_document" and link["url"] not in seen:
                        if depth < max_depth:
                            queue.append((link["url"], depth + 1))
                        else:
                            truncated = True
            except (OSError, ValueError, CrawlError) as exc:
                pages.append({"url": url, "error": str(exc), "retrieved_at": now()})
        needle = entry.get("attachment_match")
        # Require an explicit unique match; never guess between multipart PDFs.
        matches = {link["url"] for link in links if link["kind"] == "attachment" and needle
                   and needle.casefold() in unquote_plus(link["url"] + " " + link["label"]).casefold()}
        status = "resolved" if len(matches) == 1 else "ambiguous" if matches else "unresolved"
        if status == "resolved":
            entry["source_url"] = next(iter(matches))
        entry["verification_status"] = "pending_review"
        results.append({"artifact_id": entry["artifact_id"], "status": status, "pages": pages,
                        "links": links, "truncated": truncated, "matched_urls": sorted(matches)})
    report = {"schema_version": 1, "retrieved_at": now(), "results": results,
              "note": "Link discovery is incomplete if any page failed or traversal was truncated; legal review is required."}
    digest = hashlib.sha256(json.dumps(report, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    (page_dir / (digest + ".json")).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return resolved, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--catalog", type=Path, default=ROOT / "crawler/catalog.json")
    parser.add_argument("--max-pages", type=int, default=8)
    parser.add_argument("--max-depth", type=int, default=2)
    args = parser.parse_args()
    catalog, report = discover_catalog(json.loads(args.catalog.read_text(encoding="utf-8")), args.archive,
                                      max_pages=args.max_pages, max_depth=args.max_depth)
    path = args.archive / "catalog.resolved.json"
    path.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = {"catalog": str(path), "results": [
        {"artifact_id": row["artifact_id"], "status": row["status"], "pages": len(row["pages"]),
         "page_errors": sum("error" in page for page in row["pages"]), "truncated": row["truncated"]}
        for row in report["results"]]}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return int(any(row["status"] != "resolved" or row["truncated"]
                   or any("error" in page for page in row["pages"]) for row in report["results"]))


if __name__ == "__main__":
    raise SystemExit(main())
