"""Incremental, opt-in transfer of verified priority duplicates."""
import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from .actions import move_to_backup, format_transfer_entry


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
    def __init__(self, scanner, destination, notify, on_log=None):
        self.scanner = scanner
        self.destination = Path(destination).resolve()
        self.report = self.destination / f"live-{uuid4().hex}.jsonl"
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        self.text_report = self.destination / f"report_live_{stamp}_{self.report.stem[-8:]}.txt"
        self.on_log = on_log or (lambda text: None)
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
            with (self.report.open("a", encoding="utf-8") as log,
                  self.text_report.open("a", encoding="utf-8") as readable):
                scanner._check()
                moves, errors = move_to_backup([item.path], str(dest.parent), dest.name, scanner.resolver)
                scanner.errors.extend(errors)
                for src, dst in moves:
                    self.moved.add(src)
                    self.notify((src, dst))
                    entry = format_transfer_entry(len(self.moved), src, dst, [keeper.path])
                    if len(self.moved) == 1:
                        self.on_log(f"مسیر گزارش انتقال فوری: {self.text_report}")
                    self.on_log(entry)
                    readable.write(entry + "\n\n")
                    readable.flush()
                    log.write(json.dumps(dict(source=src, destination=dst, keeper=keeper.path),
                                         ensure_ascii=False) + "\n")
                    log.flush()
                    scanner.engine.cache.forget([src])
        except OSError as exc:
            error = f"{item.path}: {exc}"
            scanner.errors.append(error)
            self.on_log(f"خطای بررسی، انتقال یا ثبت گزارش: {error}")
