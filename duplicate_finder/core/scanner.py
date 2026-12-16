from __future__ import annotations
import os, threading, time
from itertools import islice
from stat import S_ISREG
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable
from duplicate_finder.models import DuplicateGroup, FileInfo, ScanResult
from duplicate_finder.services import HashCache, get_logger
from .hash_engine import Cancelled, HashEngine
from .priority import PriorityResolver
from .similarity import find_similar

Progress = Callable[[int, str], None]

class DuplicateScanner:
    def __init__(self, roots: list[str], *, keep_folder: str = "", priority_folders: list[str] | None = None,
                 excluded_folders: list[str] | None = None, excluded_extensions: list[str] | None = None,
                 min_size: int = 1, workers: int = 4, algorithm: str = "sha256", include_hidden: bool = False,
                 progress: Progress | None = None, cancel_event: threading.Event | None = None,
                 cache: HashCache | None = None, backup_name: str = "backup_deleted"):
        self.roots = [str(Path(x).resolve()) for x in roots if x and Path(x).is_dir()]
        self.resolver = PriorityResolver(keep_folder, priority_folders)
        self.excluded_folders = [os.path.normcase(str(Path(x).resolve())) for x in (excluded_folders or []) if x]
        self.excluded_extensions = {x.casefold() if x.startswith(".") else "." + x.casefold() for x in (excluded_extensions or [])}
        self.min_size = max(0, int(min_size))
        self.workers = max(1, int(workers))
        self.include_hidden = include_hidden
        self.backup_name = (backup_name or "backup_deleted").casefold()
        self.progress = progress or (lambda *_: None)
        self.cancel = cancel_event or threading.Event()
        self.engine = HashEngine(algorithm, cache or HashCache(), self.cancel)
        self.errors: list[str] = []
        self.logger = get_logger()

    def _check(self):
        self.engine.check()

    def _skip_dir(self, path: str, *, check_hidden: bool = True) -> bool:
        name = os.path.basename(path)
        # پوشهٔ پشتیبان هرگز اسکن نمی‌شود، حتی اگر کاربر نامش را عوض کرده باشد.
        if name.casefold() in {self.backup_name, "backup_deleted", ".git", "__pycache__"}:
            return True
        if check_hidden and not self.include_hidden and name.startswith("."):
            return True
        normalized = os.path.normcase(os.path.abspath(path))
        return any(normalized == x or normalized.startswith(x + os.sep) for x in self.excluded_folders)

    def enumerate_files(self) -> list[FileInfo]:
        files: list[FileInfo] = []
        seen: set[str] = set()
        def record_error(exc: OSError) -> None:
            self.errors.append(f"{exc.filename}: {exc.strerror}" if exc.filename else str(exc))

        for root in self.roots:
            self._check()
            # Direct selection must respect backup and exclusion boundaries.
            # Hidden ancestors outside the selected root are allowed.
            selected = Path(root)
            if any(self._skip_dir(str(folder), check_hidden=False)
                   for folder in (selected, *selected.parents)):
                continue
            for current, dirs, names in os.walk(root, followlinks=False, onerror=record_error):
                self._check()
                dirs[:] = [d for d in dirs if not self._skip_dir(os.path.join(current, d))]
                for name in names:
                    self._check()
                    path = os.path.join(current, name)
                    try:
                        if not self.include_hidden and name.startswith("."):
                            continue
                        if Path(name).suffix.casefold() in self.excluded_extensions or os.path.islink(path):
                            continue
                        real = os.path.normcase(os.path.realpath(path))
                        if real in seen:
                            continue
                        seen.add(real)
                        stat = os.stat(path, follow_symlinks=False)
                        if not S_ISREG(stat.st_mode) or stat.st_size < self.min_size:
                            continue
                        files.append(FileInfo(path, stat.st_size, stat.st_mtime_ns, self.resolver.value(path)))
                    except OSError as exc:
                        self.errors.append(f"{path}: {exc}")
        return files

    def _parallel(self, items: list[FileInfo], method, start: int, span: int, label: str, accept=None) -> dict[str, str]:
        output: dict[str, str] = {}
        total = max(1, len(items))
        with ThreadPoolExecutor(max_workers=self.workers, thread_name_prefix="duplicate-hash") as executor:
            pending = iter(items)
            done = 0
            while batch := list(islice(pending, self.workers * 16)):
                self._check()
                futures = {executor.submit(method, item): item for item in batch}
                # Ordered consumption preserves the preferred survivor during live transfers.
                for future in (futures if accept else as_completed(futures)):
                    self._check()
                    item = futures[future]
                    try:
                        output[item.path] = future.result()
                    except Cancelled:
                        raise
                    except Exception as exc:
                        self.errors.append(f"{item.path}: {exc}")
                    else:
                        if accept:
                            accept(item, output[item.path])
                    done += 1
                self.progress(start + int(span * done / total), f"{label}: {done:,}/{total:,}")
        return output

    def scan(self, detect_similar_names: bool = True, similarity_threshold: float = .86, media=False, *, live_destination=None, on_move=None, on_log=None) -> ScanResult:
        self.errors = []
        started = time.perf_counter()
        self.progress(1, "در حال خواندن پوشه‌ها...")
        live = None
        if live_destination:
            from .live import LiveTransfer
            live = LiveTransfer(self, live_destination, on_move or (lambda move: None), on_log)
            if any(Path(root).is_relative_to(live.destination) for root in self.roots):
                raise ValueError("مقصد انتقال شامل پوشهٔ اسکن است")
            self.excluded_folders.append(os.path.normcase(str(live.destination)))
        files = self.enumerate_files()
        scanned = len(files)
        self.progress(15, f"{len(files):,} فایل پیدا شد")
        by_size: dict[int, list[FileInfo]] = defaultdict(list)
        for item in files:
            by_size[item.size].append(item)
        candidates = [x for group in by_size.values() if len(group) > 1 for x in group]
        exact = defaultdict(list)
        total = max(1, len(candidates))
        processed = 0

        def process(items, transfer):
            nonlocal processed
            if not items:
                return
            start = 15 + 75 * processed // total
            processed += len(items)
            end = 15 + 75 * processed // total
            split = start + (end - start) // 3
            quick = self._parallel(items, self.engine.quick, start, split - start, "بررسی سریع")
            buckets = defaultdict(list)
            for item in items:
                if item.path in quick:
                    buckets[item.size, quick[item.path]].append(item)
            full_items = [f for group in buckets.values() if len(group) > 1 for f in group]
            if not full_items:
                return
            full = self._parallel(full_items, self.engine.full, split, end - split,
                                  "هش اولویت‌دار" if transfer else "هش کامل",
                                  transfer.accept if transfer else None)
            for item in full_items:
                digest = full.get(item.path)
                if digest and not (transfer and item.path in transfer.moved):
                    exact[item.size, digest].append(FileInfo(item.path, item.size, item.modified_ns,
                                                             item.priority, digest))

        if live:
            # Keep each size together so a later batch cannot contain a better keeper.
            batch, rest = [], []
            for group in by_size.values():
                if len(group) < 2:
                    continue
                if any(f.in_priority_folder for f in group):
                    batch.extend(sorted(group, key=DuplicateGroup._order))
                    if len(batch) >= self.workers * 8:
                        process(batch, live)
                        batch = []
                else:
                    rest.extend(group)
            process(batch, live)
            process(rest, None)
            files = [f for f in files if f.path not in live.moved]
        else:
            process(candidates, None)
        groups = [DuplicateGroup(sorted(group, key=lambda x: (x.priority, len(x.path), x.modified_ns, x.path.casefold())))
                  for group in exact.values() if len(group) > 1]
        # گروه‌هایی که انتقالشان خودکار است اول نمایش داده می‌شوند.
        groups.sort(key=lambda g: (0 if g.auto_removals else 1, -g.files[0].size, g.keeper.path.casefold()))
        similar = find_similar(files, similarity_threshold) if detect_similar_names else []
        visual = []
        if media:
            from .media import find_media
            self.progress(92, "بررسی تصویر و ویدئو…")
            visual = find_media(files, self._check, self.errors)
        self._check()
        elapsed = time.perf_counter() - started
        self.progress(100, "اسکن کامل شد")
        self.logger.info("scan files=%s exact_groups=%s similar_groups=%s errors=%s elapsed=%.2f",
                         scanned, len(groups), len(similar), len(self.errors), elapsed)
        return ScanResult(groups, similar, scanned, len(candidates), self.engine.cache_hits, self.errors, elapsed, visual)
