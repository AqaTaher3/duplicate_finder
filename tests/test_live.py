from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from duplicate_finder.core import Cancelled, DuplicateScanner, restore_moves


class LiveTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.priority = self.root / "priority"
        self.priority.mkdir()
        self.dest = self.priority / "out"
        self.keep = self.priority / "keep"
        self.keep.mkdir()
        with patch("duplicate_finder.core.scanner.get_logger"):
            self.scanner = DuplicateScanner([str(self.root)], priority_folders=[str(self.priority)],
                                            keep_folder=str(self.keep), cache=Mock(), workers=1)
        self.scanner.engine.cache.get.return_value = None
        self.moves = []

    def scan(self):
        return self.scanner.scan(live_destination=self.dest, on_move=self.moves.append)

    def test_priority_first_and_undo(self):
        for name in ("outside", "other"):
            (self.root / name).write_bytes(b"ordinary")
        (self.root / "keeper").write_bytes(b"same")
        src = self.priority / "a"
        src.write_bytes(b"same")
        self.dest.mkdir()
        (self.dest / "a").write_bytes(b"same")
        quick = self.scanner.engine.quick

        def observe(item):
            if item.size == 8:
                observed.append(src.exists())
            return quick(item)

        observed = []
        self.scanner.engine.quick = observe
        result = self.scan()
        self.assertEqual(observed, [False, False])
        self.assertEqual(result.scanned_files, 4)
        self.assertEqual(len(result.duplicate_groups), 1)
        self.assertEqual(len(self.moves), 1)
        self.assertEqual(Path(self.moves[0][1]).name, "a_1")
        self.assertEqual(restore_moves(self.moves), (1, []))
        self.assertEqual(src.read_bytes(), b"same")

    def test_keep_and_priority_only(self):
        for item in (self.keep / "k", self.priority / "x"):
            item.write_bytes(b"one")
        for name in ("y", "longer", "longest"):
            (self.priority / name).write_bytes(b"two")
        self.scan()
        self.assertTrue((self.keep / "k").exists())
        self.assertTrue((self.priority / "y").exists())
        self.assertEqual(len(self.moves), 3)

    def test_bad_cache_does_not_move_different_files(self):
        (self.root / "a").write_bytes(b"ab")
        (self.priority / "b").write_bytes(b"cd")
        self.scanner.engine.quick = lambda item: "collision"
        self.scanner.engine.cache.get.return_value = "collision"
        self.assertTrue(self.scan().errors)
        self.assertFalse(self.moves)

    def test_stop_after_first(self):
        for name in ("one", "two", "three"):
            (self.priority / name).write_bytes(b"abc")

        def stop(pair):
            self.moves.append(pair)
            self.scanner.cancel.set()

        with self.assertRaises(Cancelled):
            self.scanner.scan(live_destination=self.dest, on_move=stop)
        self.assertEqual(len(self.moves), 1)
        self.assertTrue(next(self.dest.glob("live-*.jsonl")).read_text(encoding="utf-8"))
        self.assertIn(self.moves[0][1], next(self.dest.glob("report_live_*.txt")).read_text(encoding="utf-8"))
        self.assertEqual(restore_moves(self.moves), (1, []))

    def test_log_tracks_verified_paths_and_renamed_target(self):
        keeper = self.root / "اصل.mp3"
        source = self.priority / "آهنگ.mp3"
        keeper.write_bytes(b"song")
        source.write_bytes(b"song")
        self.dest.mkdir()
        (self.dest / source.name).write_bytes(b"other")
        messages = []
        self.scanner.scan(live_destination=self.dest, on_log=messages.append)
        report = next(self.dest.glob("report_live_*.txt"))
        self.assertIn(str(report), messages[0])
        entry = report.read_text(encoding="utf-8").strip()
        self.assertEqual(messages[1], entry)
        for path in (source, self.dest / "آهنگ_1.mp3", keeper):
            self.assertIn(str(path), entry)

    def test_manual_log_excludes_changed_copy(self):
        from duplicate_finder.core import verify_before_move, build_transfer_report
        keeper = self.root / "original"
        source = self.priority / "copy"
        changed = self.root / "changed"
        for path in (keeper, source, changed):
            path.write_bytes(b"song")
        groups = self.scanner.scan(False).duplicate_groups
        changed.write_bytes(b"edit")
        verified = {}
        self.assertFalse(verify_before_move([str(source)], groups, verified=verified))
        rows = build_transfer_report([(str(source), str(self.dest / "copy"))], groups,
                                     verified=verified)
        self.assertEqual(rows[0]["kept"], [str(keeper)])
