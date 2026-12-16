from __future__ import annotations
import hashlib, os, shutil
from pathlib import Path
from typing import Iterable
from .priority import PriorityResolver


def order_for_move(paths: Iterable[str], resolver: PriorityResolver) -> list[str]:
    """ترتیب انتقال: اول محتویات priority_folders (به ترتیب لیست)، بعد بقیه."""
    return sorted(dict.fromkeys(paths), key=lambda p: (resolver.move_order(p), p.casefold()))


def move_to_backup(paths: Iterable[str], scan_root: str, backup_name: str, resolver: PriorityResolver) -> tuple[list[tuple[str,str]], list[str]]:
    backup = Path(scan_root) / backup_name
    backup.mkdir(parents=True, exist_ok=True)
    moved: list[tuple[str, str]] = []
    errors: list[str] = []
    for raw in order_for_move(paths, resolver):
        if resolver.is_protected(raw):
            errors.append(f"محافظت\u200cشده (Keep): {raw}")
            continue
        try:
            src = Path(raw)
            target = backup / src.name
            index = 1
            while os.path.lexists(target):
                target = backup / f"{src.stem}_{index}{src.suffix}"
                index += 1
            shutil.move(str(src), str(target))
            moved.append((str(src), str(target)))
        except Exception as exc:
            errors.append(f"{raw}: {exc}")
    return moved, errors


def compute_digest(path: str, algorithm: str = "sha256") -> str:
    """هش کامل و تازه، بدون هیچ کشی."""
    h = hashlib.new(algorithm if algorithm in hashlib.algorithms_available else "sha256")
    with open(path, "rb", buffering=1024 * 1024) as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def verify_before_move(paths, groups, algorithm: str = "sha256", *, verified=None) -> list[tuple[str, str]]:
    """قبل از انتقال، تکراری بودن را با هش تازه ثابت می\u200cکند.

    برای هر فایل انتخاب\u200cشده بررسی می\u200cشود که دست\u200cکم یک نسخهٔ *باقی\u200cمانده*
    با محتوای دقیقاً یکسان وجود دارد. کش عمداً دور زده می\u200cشود تا اگر رکورد
    کهنه\u200cای در پایگاه داده مانده باشد، اینجا لو برود.

    خروجی: لیست (مسیر، دلیل) برای فایل\u200cهایی که تأیید نشدند. لیست خالی = امن.
    """
    selected = set(paths)
    problems: list[tuple[str, str]] = []
    covered: set[str] = set()
    for group in groups:
        members = [f for f in group.files if f.path in selected]
        if not members:
            continue
        covered.update(f.path for f in members)
        survivors = [f for f in group.files if f.path not in selected]
        survivor_digests: dict[str, list[str]] = {}
        for item in survivors:
            try:
                survivor_digests.setdefault(compute_digest(item.path, algorithm), []).append(item.path)
            except OSError:
                pass
        for item in members:
            try:
                digest = compute_digest(item.path, algorithm)
            except OSError as exc:
                problems.append((item.path, f"خواندن ناموفق: {exc}"))
                continue
            if not survivors:
                problems.append((item.path, "هیچ نسخه\u200cای از این فایل باقی نمی\u200cماند"))
            elif digest not in survivor_digests:
                problems.append((item.path, "محتوای هیچ نسخهٔ باقی\u200cمانده\u200cای با این فایل یکسان نیست"))
            elif verified is not None:
                verified[item.path] = survivor_digests[digest]
    for path in selected - covered:
        problems.append((path, "در هیچ گروه تکراری\u200cای نیست"))
    return problems


def build_transfer_report(moved: list[tuple[str, str]], groups, *, verified=None) -> list[dict]:
    """برای هر فایل منتقل\u200cشده، گزارش می\u200cدهد کدام فایل (یا فایل\u200cها) در همان
    گروه باقی مانده و این یکی از کجا به کجا رفته است.

    خروجی هر ردیف: kept (لیست مسیرهای باقی\u200cمانده در همان گروه)،
    moved_from، moved_to.
    """
    moved_map = dict(moved)
    moved_originals = set(moved_map)
    rows: list[dict] = []
    for group in groups:
        group_moved = [f.path for f in group.files if f.path in moved_originals]
        if not group_moved:
            continue
        kept = [f.path for f in group.files if f.path not in moved_originals]
        for original in group_moved:
            rows.append({
                "kept": kept if verified is None else verified.get(original, []),
                "moved_from": original,
                "moved_to": moved_map[original],
            })
    return rows


def format_transfer_entry(index, source, destination, keepers):
    lines = [f"{index}. منتقل‌شده از: {source}", f"   منتقل‌شده به: {destination}"]
    for path in keepers:
        lines.append(f"   نسخهٔ یکسان باقی‌مانده: {path}")
    if not keepers:
        lines.append("   مسیر نسخهٔ یکسان تأیید نشد.")
    return "\n".join(lines)


def format_transfer_report(rows: list[dict]) -> str:
    if not rows:
        return "هیچ فایلی منتقل نشد."
    lines = [f"گزارش انتقال — {len(rows)} فایل", "=" * 40, ""]
    for index, row in enumerate(rows, 1):
        lines.append(format_transfer_entry(index, row["moved_from"], row["moved_to"], row["kept"]))
        lines.append("")
    return "\n".join(lines)


def save_transfer_report(text: str, backup_root, filename: str | None = None) -> Path:
    import datetime
    backup = Path(backup_root)
    backup.mkdir(parents=True, exist_ok=True)
    if not filename:
        filename = f"report_{datetime.datetime.now():%Y%m%d_%H%M%S_%f}.txt"
    target = backup / filename
    with target.open("x", encoding="utf-8") as stream:
        stream.write(text)
    return target


def restore_moves(moves: Iterable[tuple[str, str]]) -> tuple[int, list[str]]:
    restored, errors = 0, []
    for original, backup in reversed(list(moves)):
        try:
            Path(original).parent.mkdir(parents=True, exist_ok=True)
            if os.path.lexists(original):
                raise FileExistsError(original)
            shutil.move(backup, original)
            restored += 1
        except Exception as exc:
            errors.append(f"{backup}: {exc}")
    return restored, errors

def delete_empty_folders(roots: Iterable[str], backup_name: str, destination: str = "") -> int:
    protected = Path(destination).expanduser().resolve() if destination else None
    count = 0
    for root in roots:
        for current, _, _ in os.walk(root, topdown=False):
            if protected and Path(current).resolve().is_relative_to(protected):
                continue
            if os.path.basename(current).casefold() == backup_name.casefold() or os.path.abspath(current) == os.path.abspath(root):
                continue
            try:
                if not os.listdir(current):
                    os.rmdir(current)
                    count += 1
            except OSError:
                pass
    return count
