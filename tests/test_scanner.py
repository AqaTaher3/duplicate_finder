import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from duplicate_finder.core.scanner import DuplicateScanner


class ScannerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.good = self.root / "keep.txt"
        self.good.write_text("data")

    def scanner(self, *roots, **options):
        with patch("duplicate_finder.core.scanner.get_logger"):
            return DuplicateScanner(list(map(str, roots)), cache=Mock(), **options)

    def test_explicit_and_nested_roots(self):
        for name in ("backup_deleted", "MyBackup", "excluded"):
            folder = self.root / name
            child = folder / "nested"
            child.mkdir(parents=True)
            (child / "copy").write_text("data")
            scanner = self.scanner(self.root, folder, child, backup_name="mybackup",
                                   excluded_folders=[self.root / "excluded"], include_hidden=True)
            self.assertEqual([x.path for x in scanner.enumerate_files()], [str(self.good)])

    def test_walk_error_only_affects_current_scan(self):
        scanner = self.scanner(self.root)
        with patch("os.scandir", side_effect=PermissionError(13, "denied", str(self.root))):
            failed = scanner.scan(False)
        result = scanner.scan(False)
        self.assertEqual(result.errors, [])
        self.assertEqual(result.scanned_files, 1)
        self.assertIn(str(self.root), failed.errors[0])

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires FIFO support")
    def test_special_files_skipped(self):
        os.mkfifo(self.root / "pipe")
        files = self.scanner(self.root, min_size=0).enumerate_files()
        self.assertEqual([x.path for x in files], [str(self.good)])
