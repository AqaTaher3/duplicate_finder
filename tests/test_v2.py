import gc
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from openpyxl import load_workbook

from duplicate_finder.core import (DuplicateScanner, PriorityResolver, move_to_backup,
                                   restore_moves, verify_before_move)
from duplicate_finder.core.media import thumbnail
from duplicate_finder.services import HashCache
from duplicate_finder.services.report import export_excel


class VersionTwo(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(gc.collect)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "scan"
        self.root.mkdir()
        with patch("duplicate_finder.core.scanner.get_logger"):
            self.scanner = DuplicateScanner([str(self.root)], cache=HashCache(self.base / "cache.db"))
        self.frame = np.zeros((96, 128, 3), np.uint8)
        self.frame[:, 30:80] = (120, 200, 180)

    def test_images(self):
        cv2.imwrite(str(self.root / "a.png"), self.frame)
        cv2.imwrite(str(self.root / "b.jpg"), cv2.resize(self.frame, (256, 192)))
        cv2.imwrite(str(self.root / "c.png"), 255 - self.frame)
        self.assertFalse(self.scanner.scan(False).media_groups)
        result = self.scanner.scan(False, media=True)
        self.assertEqual(len(result.media_groups), 1)
        group = result.media_groups[0]
        self.assertFalse(group.exact)
        self.assertEqual({Path(i.path).stem for i in group.files}, {"a", "b"})
        self.assertTrue(thumbnail(group.files[0].path).startswith(b"\x89PNG"))

    def test_video(self):
        for scale in (1, 2):
            size = (128 * scale, 96 * scale)
            writer = cv2.VideoWriter(str(self.root / f"{scale}.avi"),
                                     cv2.VideoWriter_fourcc(*"MJPG"), 10, size)
            self.assertTrue(writer.isOpened())
            for i in range(20):
                writer.write(cv2.resize(np.roll(self.frame, i, axis=1), size))
            writer.release()
        result = self.scanner.scan(False, media=True)
        self.assertFalse(result.errors)
        self.assertEqual(len(result.media_groups), 1)
        self.assertFalse(result.duplicate_groups)

    def duplicates(self):
        for name in ("a.txt", "b.txt"):
            (self.root / name).write_bytes(b"test")
        return self.scanner.scan(False)

    def test_report_and_cache(self):
        self.duplicates()
        result = self.scanner.scan(False)
        self.assertEqual(result.cache_hits, 2)
        path = self.base / "report.xlsx"
        export_excel(result, path)
        book = load_workbook(path)
        self.assertEqual(len(book.sheetnames), 3)
        self.assertEqual(sum(row[3] for row in list(book.active.values)[1:]), 4)
        book.close()

    def test_changed_survivor(self):
        result = self.duplicates()
        (self.root / "b.txt").write_bytes(b"edit")
        self.assertTrue(verify_before_move([str(self.root / "a.txt")], result.duplicate_groups))

    def test_undo_collision(self):
        self.duplicates()
        src = self.root / "a.txt"
        moves, errors = move_to_backup([str(src)], str(self.root), "backup_deleted", PriorityResolver("", []))
        self.assertFalse(errors)
        src.write_bytes(b"new")
        self.assertEqual(restore_moves(moves)[0], 0)
        self.assertEqual(src.read_bytes(), b"new")
        src.rename(self.root / "other")
        self.assertEqual(restore_moves(moves), (1, []))
        self.assertEqual(src.read_bytes(), b"test")

    @unittest.skipUnless(os.environ.get("DISPLAY") or os.name == "nt", "desktop required")
    def test_tab_selection(self):
        from duplicate_finder.ui import MainWindow
        window = MainWindow()
        self.addCleanup(window.destroy)
        result = self.duplicates()
        result.media_groups = list(result.duplicate_groups)
        window._show(result)
        window.dark.set(True)
        window.theme()
        window.update()
        self.assertEqual(len(window.row_paths), 4)
        window._select_paths({str(self.root / "a.txt")})
        self.assertEqual(window.selected_paths(), [str(self.root / "a.txt")])
        window.notebook.select(2)
        self.assertEqual(window.selected_paths(), [])
        window._invalidate()
        self.assertIsNone(window.result)

    @unittest.skipUnless(os.environ.get("DISPLAY") or os.name == "nt", "desktop required")
    def test_destination(self):
        from duplicate_finder.ui import MainWindow
        from duplicate_finder.services import AppConfig
        with patch.object(AppConfig, "load", return_value=AppConfig()):
            window = MainWindow()
        self.addCleanup(window.destroy)
        roots = [str(self.root)]
        window.last_scan_roots = roots
        self.assertEqual(window.destination(roots), self.root / "backup_deleted")
        window.destination_var.set(str(self.root))
        with self.assertRaises(ValueError):
            window.destination(roots)
        dest = self.root / "out"
        dest.mkdir()
        (dest / "a.txt").write_bytes(b"old")
        window.destination_var.set(str(dest))
        window._show(self.duplicates())
        src = self.root / "a.txt"
        window._select_paths({str(src)})
        with patch("duplicate_finder.ui.main_window.HashCache"), \
             patch("duplicate_finder.ui.main_window.messagebox") as dialogs:
            dialogs.askyesno.return_value = True
            window.remove_selected()
            self.assertFalse(src.exists())
            self.assertEqual((dest / "a.txt").read_bytes(), b"old")
            self.assertEqual((dest / "a_1.txt").read_bytes(), b"test")
            self.assertEqual(len(list(dest.glob("report_*.txt"))), 1)
            with patch("duplicate_finder.core.scanner.get_logger"), \
                 patch("duplicate_finder.core.scanner.HashCache", return_value=self.scanner.engine.cache):
                window._scan_worker(roots, "", [], False, False, dest)
            self.assertEqual(window.events.queue[-1][1].scanned_files, 1)
            window.undo()
            self.assertEqual(src.read_bytes(), b"test")
