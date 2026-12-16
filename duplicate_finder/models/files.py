from __future__ import annotations
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# رتبهٔ «ماندگاری» (keep-rank): هرچه عدد کمتر باشد، شانس ماندن فایل بیشتر است.
#
#   KEEP_RANK      (-1) : داخل keep_folder  -> هرگز منتقل نمی‌شود
#   NEUTRAL_RANK   ( 0) : هر جای دیگر       -> در حالت عادی می‌ماند
#   >= PRIORITY_RANK_BASE: داخل priority_folders -> اول از همه منتقل می‌شود
#
# بین خود priority_folderها، پوشهٔ اول لیست بالاترین رتبه را می‌گیرد،
# یعنی زودتر از بقیه منتقل می‌شود.
# ---------------------------------------------------------------------------
KEEP_RANK = -1
NEUTRAL_RANK = 0
PRIORITY_RANK_BASE = 1


@dataclass(frozen=True, slots=True)
class FileInfo:
    path: str
    size: int
    modified_ns: int
    priority: int = NEUTRAL_RANK
    digest: str = ""

    @property
    def protected(self) -> bool:
        """داخل keep_folder است و تحت هیچ شرایطی جابه‌جا نمی‌شود."""
        return self.priority == KEEP_RANK

    @property
    def in_priority_folder(self) -> bool:
        """داخل یکی از priority_folderها است."""
        return self.priority >= PRIORITY_RANK_BASE


@dataclass(slots=True)
class DuplicateGroup:
    files: list[FileInfo]
    exact: bool = True

    # -- ترتیب ماندگاری ---------------------------------------------------
    @staticmethod
    def _order(item: FileInfo) -> tuple:
        return (item.priority, len(item.path), item.modified_ns, item.path.casefold())

    @property
    def keeper(self) -> FileInfo:
        """فایلی که در این گروه باقی می‌ماند. همیشه دقیقاً یکی باقی می‌ماند."""
        return sorted(self.files, key=self._order)[0]

    @property
    def has_protected(self) -> bool:
        return any(f.protected for f in self.files)

    # -- تفکیک انتقال‌ها ---------------------------------------------------
    @property
    def _removals(self) -> list[FileInfo]:
        """همهٔ نسخه‌های اضافی؛ همیشه حداقل یک فایل بیرون از این لیست می‌ماند."""
        if self.has_protected:
            # keep برنده است: تمام نسخه‌های بیرون از keep منتقل می‌شوند.
            return [f for f in self.files if not f.protected]
        keeper = self.keeper
        return [f for f in self.files if f.path != keeper.path]

    @property
    def auto_removals(self) -> list[FileInfo]:
        """انتقال‌هایی که قانون تکلیفشان را روشن کرده و نیازی به پرسش از کاربر ندارند.

        شامل: هر نسخهٔ داخل priority_folders، و در گروهی که فایل keep دارد،
        هر نسخهٔ بیرون از keep.
        """
        forced = self.has_protected
        removals = [f for f in self._removals if forced or f.in_priority_folder]
        # نسخه‌های داخل priority_folders اول منتقل می‌شوند (رتبهٔ بالاتر = زودتر).
        return sorted(removals, key=lambda f: (-f.priority, f.path.casefold()))

    @property
    def manual_removals(self) -> list[FileInfo]:
        """انتقال‌هایی که باید از کاربر پرسیده شود (نسخه‌های تکراری در جاهای دیگر)."""
        auto = {f.path for f in self.auto_removals}
        return [f for f in self._removals if f.path not in auto]

    @property
    def suggested_removals(self) -> list[FileInfo]:
        return self.auto_removals + self.manual_removals

    def survivors(self, selected: set[str]) -> list[FileInfo]:
        """فایل‌هایی که اگر `selected` منتقل شود، در این گروه باقی می‌مانند."""
        return [f for f in self.files if f.path not in selected]


@dataclass(slots=True)
class ScanResult:
    duplicate_groups: list[DuplicateGroup] = field(default_factory=list)
    similar_groups: list[DuplicateGroup] = field(default_factory=list)
    scanned_files: int = 0
    candidate_files: int = 0
    cache_hits: int = 0
    errors: list[str] = field(default_factory=list)
    elapsed_seconds: float = 0.0
    media_groups: list[DuplicateGroup] = field(default_factory=list)
