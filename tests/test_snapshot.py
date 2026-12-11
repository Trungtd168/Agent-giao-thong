import tempfile
import unittest
from pathlib import Path

from crawler.snapshot import import_pdf


class SnapshotTest(unittest.TestCase):
    def test_retry_and_changed_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "law.pdf"
            source.write_bytes(b"%PDF-v1")
            first = import_pdf(source, root / "archive")
            self.assertEqual(first, import_pdf(source, root / "archive"))
            source.write_bytes(b"%PDF-v2")
            second = import_pdf(source, root / "archive")
            self.assertNotEqual(first, second)
            self.assertEqual(first.read_bytes(), b"%PDF-v1")
            self.assertEqual(second.read_bytes(), source.read_bytes())
