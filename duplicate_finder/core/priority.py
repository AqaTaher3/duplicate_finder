from __future__ import annotations
import os
from pathlib import Path
from duplicate_finder.models import KEEP_RANK, NEUTRAL_RANK, PRIORITY_RANK_BASE

NEVER_MOVE = 10 ** 9  # ترتیب انتقال برای فایل‌های keep (عملاً هرگز)
LAST_MOVE = 10 ** 6   # ترتیب انتقال برای فایل‌های جاهای دیگر (بعد از priority)


class PriorityResolver:
    """تبدیل مسیر فایل به رتبهٔ ماندگاری و ترتیب انتقال.

    قوانین:
      * keep_folder      : مطلقاً محافظت‌شده، هرگز منتقل نمی‌شود.
      * priority_folders : اول از همه برای انتقال انتخاب می‌شوند.
      * بقیهٔ مسیرها      : در حالت عادی می‌مانند و انتقالشان با تأیید کاربر است.
    """

    def __init__(self, keep_folder: str = "", priority_folders: list[str] | None = None):
        self.keep = self._valid(keep_folder)
        seen: set[str] = set()
        self.priorities: list[str] = []
        for raw in (priority_folders or []):
            folder = self._valid(raw)
            # keep همیشه برنده است؛ اگر پوشه‌ای با keep یکی بود نادیده گرفته می‌شود.
            if folder and folder != self.keep and folder not in seen:
                seen.add(folder)
                self.priorities.append(folder)

    @staticmethod
    def _valid(path: str) -> str:
        return os.path.normcase(str(Path(path).resolve())) if path and Path(path).is_dir() else ""

    @staticmethod
    def _inside(path: str, folder: str) -> bool:
        if not folder:
            return False
        try:
            return os.path.commonpath([os.path.normcase(os.path.abspath(path)), folder]) == folder
        except ValueError:
            return False

    def _priority_index(self, path: str) -> int | None:
        for index, folder in enumerate(self.priorities):
            if self._inside(path, folder):
                return index
        return None

    def value(self, path: str) -> int:
        """رتبهٔ ماندگاری. کمتر = شانس ماندن بیشتر."""
        if self._inside(path, self.keep):
            return KEEP_RANK
        index = self._priority_index(path)
        if index is None:
            return NEUTRAL_RANK
        # پوشهٔ اول بالاترین رتبه را می‌گیرد تا زودتر از بقیه منتقل شود.
        return PRIORITY_RANK_BASE + (len(self.priorities) - 1 - index)

    def move_order(self, path: str) -> int:
        """ترتیب اجرای انتقال. کمتر = زودتر منتقل می‌شود."""
        if self._inside(path, self.keep):
            return NEVER_MOVE
        index = self._priority_index(path)
        return LAST_MOVE if index is None else index

    def is_protected(self, path: str) -> bool:
        return self._inside(path, self.keep)

    def is_priority(self, path: str) -> bool:
        return not self.is_protected(path) and self._priority_index(path) is not None

    def label(self, path: str) -> str:
        """برچسب خوانا برای نمایش در جدول."""
        if self.is_protected(path):
            return "Keep"
        index = self._priority_index(path)
        return "-" if index is None else f"P{index + 1}"

    @staticmethod
    def rank_label(rank: int, priority_count: int) -> str:
        """همان برچسب، اما فقط از روی عددِ ذخیره‌شده در FileInfo."""
        if rank == KEEP_RANK:
            return "Keep"
        if rank < PRIORITY_RANK_BASE:
            return "-"
        index = priority_count - (rank - PRIORITY_RANK_BASE) - 1
        return f"P{index + 1}" if index >= 0 else "P?"
