"""Incremental, opt-in transfer of verified priority duplicates."""
import json
from pathlib import Path
from uuid import uuid4

from .actions import move_to_backup


def verify_pair(source, keeper, check):
    def snapshot(item):
        path = Path(item.path)
        if path.resolve(strict=True) != path or not path.is_file():
            raise OSError(f"مسیر تغییر کرده است: {path}")
        stat = path.stat()
        if (stat.st_size, stat.st_mtime_ns) != (item.size, item.modified_ns):
            raise OSError(f"فایل تغییر کرده است: {path}")
        return stat.st_dev, stat.st_ino, stat.st_ctime_ns

    before = snapshot(source), snapshot(keeper)
    with open(source.path, "rb") as left, open(keeper.path, "rb") as right:
        while True:
            check()
            data = left.read(1024 * 1024)
            if data != right.read(1024 * 1024):
                raise OSError("محتوای فایل‌ها یکسان نیست")
            if not data:
                break
    if before != (snapshot(source), snapshot(keeper)):
        raise OSError("فایل حین بررسی تغییر کرد")


class LiveTransfer:
    def __init__(self, scanner, destination, notify):
        self.scanner = scanner
        self.destination = Path(destination).resolve()
        self.report = self.destination / f"live-{uuid4().hex}.jsonl"
        self.notify = notify
        self.moved = set()
        self.keepers = {}

    def accept(self, item, digest):
        scanner = self.scanner
        keeper = self.keepers.setdefault((item.size, digest), item)
        if keeper is item or not item.in_priority_folder:
            return
        try:
            if not scanner.resolver.is_priority(item.path):
                return
            verify_pair(item, keeper, scanner._check)
            dest = self.destination
            if dest.resolve() != dest or Path(item.path).is_relative_to(dest):
                raise OSError("مسیر مقصد تغییر کرده یا نامعتبر است")
            dest.mkdir(parents=True, exist_ok=True)
            with self.report.open("a", encoding="utf-8") as log:
                scanner._check()
                moves, errors = move_to_backup([item.path], str(dest.parent), dest.name, scanner.resolver)
                scanner.errors.extend(errors)
                for src, dst in moves:
                    self.moved.add(src)
                    self.notify((src, dst))
                    log.write(json.dumps(dict(source=src, destination=dst, keeper=keeper.path),
                                         ensure_ascii=False) + "\n")
                    log.flush()
                    scanner.engine.cache.forget([src])
        except OSError as exc:
            scanner.errors.append(f"{item.path}: {exc}")
