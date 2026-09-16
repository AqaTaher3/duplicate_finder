from __future__ import annotations
import hashlib, threading
from pathlib import Path
from duplicate_finder.models import FileInfo
from duplicate_finder.services import HashCache

class Cancelled(RuntimeError):
    pass

class HashEngine:
    def __init__(self, algorithm: str, cache: HashCache, cancel_event: threading.Event):
        self.algorithm = algorithm if algorithm in hashlib.algorithms_available else "sha256"
        self.cache = cache
        self.cancel = cancel_event
        self.cache_hits = 0

    def check(self) -> None:
        if self.cancel.is_set():
            raise Cancelled("operation cancelled")

    # نمونه‌برداری برای هش سریع: چند نقطهٔ کوچک پخش‌شده در کل فایل،
    # به‌جای فقط ابتدا+انتهای فایل. این باعث می‌شود دستکاری وسط فایل
    # (که قبلاً از دید هش سریع پنهان می‌ماند) هم تشخیص داده شود، و چون
    # مجموع بایت‌های خوانده‌شده کمتر یا مساوی حالت قبل است، سرعت افت نمی‌کند.
    SAMPLE_BLOCK = 256 * 1024   # 256KB هر نقطه
    SAMPLE_POINTS = 5           # ابتدا، ۳ نقطهٔ میانی، انتها

    def quick(self, info: FileInfo) -> str:
        self.check()
        h = hashlib.new(self.algorithm)
        size = info.size
        block = self.SAMPLE_BLOCK
        full_threshold = block * self.SAMPLE_POINTS
        with open(info.path, "rb", buffering=0) as f:
            if size <= full_threshold:
                # فایل کوچک: کل آن را می‌خوانیم، نمونه‌برداری معنا ندارد.
                h.update(f.read())
            else:
                usable = size - block
                step = usable / (self.SAMPLE_POINTS - 1)
                for i in range(self.SAMPLE_POINTS):
                    self.check()
                    f.seek(int(step * i))
                    h.update(f.read(block))
        h.update(str(size).encode("ascii"))
        return h.hexdigest()

    def full(self, info: FileInfo) -> str:
        self.check()
        cached = self.cache.get(info.path, info.size, info.modified_ns, self.algorithm)
        if cached:
            self.cache_hits += 1
            return cached
        h = hashlib.new(self.algorithm)
        with open(info.path, "rb", buffering=4 * 1024 * 1024) as f:
            while chunk := f.read(4 * 1024 * 1024):
                self.check()
                h.update(chunk)
        digest = h.hexdigest()
        self.cache.put(info.path, info.size, info.modified_ns, self.algorithm, digest)
        return digest
