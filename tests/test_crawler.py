"""Exercise the actual HTTP client against a small local source server."""
import hashlib
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from crawler.fetch import CrawlError, SnapshotStore, crawl_catalog


class CrawlerTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.body = b"%PDF-1.7\nfixture-one\n%%EOF"
        self.etag = '"v1"'
        self.calls = []
        self.mode = "ok"
        test = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                test.calls.append(dict(self.headers))
                if test.mode == "404":
                    self.send_error(404)
                    return
                if test.mode in {"fail_once", "always_fail"}:
                    if test.mode == "fail_once":
                        test.mode = "ok"
                    self.send_error(503)
                    return
                if test.mode == "truncate_once":
                    test.mode = "ok"
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(test.body) + 20))
                    self.end_headers()
                    self.wfile.write(test.body[:8])
                    self.close_connection = True
                    return
                if test.mode == "html":
                    body = b"<html>Login required</html>"
                else:
                    body = test.body
                if self.headers.get("If-None-Match") == test.etag:
                    self.send_response(304)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("ETag", test.etag)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/law.pdf"
        self.entry = {
            "artifact_id": "law-part1", "document_id": "law", "part": 1,
            "local_path": "law.pdf", "source_url": self.url,
            "official_page_url": self.url.replace("law.pdf", "law.html"),
            "effective_events": [{"date": "2025-01-01", "kind": "effective_from", "scope": "document"}],
            "relations": [], "verification_status": "pending_review",
        }
        self.store = SnapshotStore(self.root / "snapshots", allow_localhost=True, sleep=lambda _: None)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.directory.cleanup()

    def manifest(self):
        return json.loads((self.store.root / "manifest.json").read_text())

    def history(self):
        return [json.loads(line) for line in (self.store.root / "history.jsonl").read_text().splitlines()]

    def test_first_download_conditional_cache_and_source_change(self):
        first = self.store.fetch(self.entry)
        self.assertEqual(first["sha256"], hashlib.sha256(self.body).hexdigest())
        self.assertEqual(self.store.fetch(self.entry)["sha256"], first["sha256"])
        self.assertEqual(self.calls[1]["If-None-Match"], '"v1"')
        self.assertEqual(len(self.manifest()["artifacts"]["law-part1"]["versions"]), 1)
        self.etag = '"v2"'
        self.body = b"%PDF-1.7\nfixture-two\n%%EOF"
        second = self.store.fetch(self.entry)
        self.assertNotEqual(first["sha256"], second["sha256"])
        self.assertTrue((self.store.root / first["file"]).exists())
        versions = self.manifest()["artifacts"]["law-part1"]["versions"]
        self.assertEqual(len(versions), 2)
        self.assertEqual(versions[0]["review_status"], "pending_review")
        self.assertEqual(versions[0]["catalog_metadata"]["effective_events"], self.entry["effective_events"])
        self.assertEqual([row["outcome"] for row in self.history()], ["downloaded", "not_modified", "downloaded"])

    def test_interrupted_stream_retries_without_partial_snapshot(self):
        self.mode = "truncate_once"
        result = self.store.fetch(self.entry)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual((self.store.root / result["file"]).read_bytes(), self.body)
        self.assertEqual(list(self.store.root.glob(".download-*")), [])
        self.assertEqual([row["outcome"] for row in self.history()], ["retry", "downloaded"])

    def test_bounded_retry_and_non_retryable_404(self):
        self.mode = "always_fail"
        with self.assertRaises(CrawlError):
            self.store.fetch(self.entry, retries=2)
        self.assertEqual(len(self.calls), 3)
        self.assertFalse((self.store.root / "manifest.json").exists())
        self.mode = "404"
        self.calls.clear()
        with self.assertRaises(CrawlError):
            self.store.fetch(self.entry)
        self.assertEqual(len(self.calls), 1)

    def test_html_is_rejected_without_creating_version(self):
        self.mode = "html"
        with self.assertRaises(CrawlError):
            self.store.fetch(self.entry)
        self.assertFalse((self.store.root / "manifest.json").exists())
        self.assertEqual(list(self.store.root.glob(".download-*")), [])

    def test_local_import_is_idempotent_and_does_not_claim_verified_source(self):
        source = self.root / "law.pdf"
        source.write_bytes(self.body)
        result = self.store.import_local(self.entry, source)
        self.store.import_local(self.entry, source)
        self.assertEqual(len(self.manifest()["artifacts"]["law-part1"]["versions"]), 1)
        self.assertEqual(result["observations"][0]["provenance"], "local_import")
        self.assertIsNone(result["observations"][0]["source_url"])
        self.store.fetch(self.entry)
        version = self.manifest()["artifacts"]["law-part1"]["versions"][0]
        self.assertEqual(len(version["observations"]), 2)
        self.assertEqual(version["observations"][1]["source_url"], self.url)

    def test_offline_checks_integrity_and_online_repairs_corrupt_cache(self):
        result = self.store.fetch(self.entry)
        self.assertEqual(self.store.cached(self.entry)["sha256"], result["sha256"])
        path = self.store.root / result["file"]
        path.write_bytes(b"corruption")
        with self.assertRaises(CrawlError):
            self.store.cached(self.entry)
        self.store.fetch(self.entry)
        self.assertNotIn("If-None-Match", self.calls[-1])
        self.assertEqual(path.read_bytes(), self.body)
        self.assertEqual(len(self.manifest()["artifacts"]["law-part1"]["versions"]), 1)

    def test_metadata_change_keeps_effective_history_without_new_pdf_version(self):
        self.store.fetch(self.entry)
        self.entry["effective_events"].append({"date": "2026-08-15", "kind": "amended", "scope": "article:6"})
        self.store.fetch(self.entry)  # 304 still records the changed catalog metadata.
        artifact = self.manifest()["artifacts"]["law-part1"]
        self.assertEqual(len(artifact["versions"]), 1)
        self.assertEqual(len(artifact["catalog_revisions"]), 2)
        self.assertEqual(len(artifact["catalog_revisions"][0]["metadata"]["effective_events"]), 1)
        self.assertEqual(len(artifact["catalog_revisions"][1]["metadata"]["effective_events"]), 2)

    def test_failed_refresh_preserves_previous_snapshot(self):
        first = self.store.fetch(self.entry)
        self.mode = "html"
        self.etag = '"bad"'
        with self.assertRaises(CrawlError):
            self.store.fetch(self.entry)
        self.assertEqual(self.store.cached(self.entry)["sha256"], first["sha256"])

    def test_size_limit_rejects_without_leaving_staging_files(self):
        with self.assertRaises(CrawlError):
            self.store.fetch(self.entry, max_bytes=4)
        self.assertEqual(list(self.store.root.glob(".download-*")), [])
        self.assertFalse((self.store.root / "manifest.json").exists())

    def test_catalog_reports_failures_and_continues_other_documents(self):
        missing = {**self.entry, "artifact_id": "missing", "local_path": "absent.pdf"}
        (self.root / "law.pdf").write_bytes(self.body)
        report = crawl_catalog(self.store, {"schema_version": 1, "documents": [missing, self.entry]}, self.root, mode="import")
        self.assertEqual(report["success_count"], 1)
        self.assertEqual(report["failure_count"], 1)
        self.assertEqual(report["results"][0]["status"], "error")

    def test_source_policy_rejects_nonofficial_host_and_path_traversal(self):
        store = SnapshotStore(self.root / "production")
        for url in (self.url, "https://vbpl.vn.attacker.example/a.pdf", "file:///etc/passwd"):
            with self.assertRaises(ValueError):
                store.fetch({**self.entry, "source_url": url})
        with self.assertRaises(ValueError):
            crawl_catalog(self.store, {"schema_version": 1, "documents": [self.entry, self.entry]}, self.root, mode="import")
        bad = {**self.entry, "local_path": "../outside.pdf"}
        with self.assertRaises(ValueError):
            crawl_catalog(self.store, {"schema_version": 1, "documents": [bad]}, self.root, mode="import")
