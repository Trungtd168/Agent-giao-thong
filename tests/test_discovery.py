import tempfile
import unittest
from pathlib import Path

from crawler.discover import discover_catalog, extract_links


class DiscoveryTest(unittest.TestCase):
    def test_official_relative_attachments_and_amendment_links(self):
        links = extract_links('''<a href="/original.pdf">Bản gốc</a>
            <a href="/van-ban/amendment.htm"><b>Sửa đổi</b>, bổ sung</a>
            <a href="https://example.org/wrong.pdf">External</a>''',
                              "https://vbpl.vn/van-ban/base.htm")
        self.assertEqual([x["kind"] for x in links], ["attachment", "related_document"])
        self.assertEqual(links[1]["relation_hint"], "amendment")
        self.assertEqual(links[0]["url"], "https://vbpl.vn/original.pdf")

    def test_follow_original_page_keep_snapshot_and_resolve_only_unique_match(self):
        pages = {
            "https://vbpl.vn/van-ban/base.htm": '<a href="/TW/Pages/vbpq-vanbangoc.aspx?ItemID=1">Bản gốc</a><a href="/van-ban/amendment.htm">Văn bản sửa đổi</a>',
            "https://vbpl.vn/TW/Pages/vbpq-vanbangoc.aspx?ItemID=1": '<a href="/files/part1.pdf">part1.pdf</a>',
            "https://vbpl.vn/van-ban/amendment.htm": '<a href="/files/amendment.pdf">amendment.pdf</a>',
        }
        calls = []

        def fetch(url):
            calls.append(url)
            return pages[url].encode()

        entry = {"artifact_id": "base", "official_page_url": next(iter(pages)),
                 "source_url": "https://vbpl.vn/old.pdf", "attachment_match": "part1.pdf"}
        with tempfile.TemporaryDirectory() as directory:
            catalog, report = discover_catalog({"schema_version": 1, "documents": [entry]}, Path(directory), fetch_page=fetch)
            self.assertEqual(catalog["documents"][0]["source_url"], "https://vbpl.vn/files/part1.pdf")
            self.assertEqual(len(calls), 3)
            self.assertEqual(len(list((Path(directory) / "source_pages").glob("*.html"))), 3)
            self.assertEqual(report["results"][0]["status"], "resolved")
            self.assertTrue(any(x["relation_hint"] == "amendment" for x in report["results"][0]["links"]))

    def test_ambiguous_attachments_and_failed_pages_remain_pending(self):
        entry = {"artifact_id": "base", "official_page_url": "https://vbpl.vn/van-ban/base.htm",
                 "source_url": "https://vbpl.vn/old.pdf", "attachment_match": "part"}
        with tempfile.TemporaryDirectory() as directory:
            catalog, report = discover_catalog({"schema_version": 1, "documents": [entry]}, Path(directory),
                fetch_page=lambda _: b'<a href="/part1.pdf">1</a><a href="/part2.pdf">2</a>')
            self.assertEqual(report["results"][0]["status"], "ambiguous")
            self.assertEqual(catalog["documents"][0]["source_url"], entry["source_url"])
            def fail(_):
                raise OSError("offline")
            _, report = discover_catalog({"schema_version": 1, "documents": [entry]}, Path(directory), fetch_page=fail)
            self.assertEqual(report["results"][0]["status"], "unresolved")
            self.assertEqual(report["results"][0]["pages"][0]["error"], "offline")

    def test_latest_document_sidebar_is_not_an_amendment_relation(self):
        links = extract_links('''<a href="/van-ban/other.htm">Sửa đổi Nghị định 99/2024/NĐ-CP</a>
            <a href="/van-ban/relevant.htm">Sửa đổi Nghị định 168/2024/NĐ-CP</a>''',
            "https://vbpl.vn/van-ban/base.htm", ["168/2024/NĐ-CP"])
        self.assertEqual(len(links), 1)
        self.assertIn("relevant.htm", links[0]["url"])
