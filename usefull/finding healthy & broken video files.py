import os
import subprocess
import shutil
from pathlib import Path

# ====== تنظیمات ======
SOURCE_FOLDER = r"E:\Amoozeshi\@@@\@@@"  # پوشه‌ای که فایل‌های ریکاوری‌شده هستن
BROKEN_FOLDER = r"E:\Amoozeshi\Broken_Videos"  # پوشه‌ای که ویدیوهای خراب می‌رن
HEALTHY_FOLDER = r"E:\Amoozeshi\Healthy_Videos"  # پوشه‌ای که ویدیوهای سالم می‌رن
# ====================

os.makedirs(BROKEN_FOLDER, exist_ok=True)
os.makedirs(HEALTHY_FOLDER, exist_ok=True)


def is_video_healthy(filepath):
    """چک می‌کنه که ویدیو سالم هست یا نه با ffprobe"""
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                filepath
            ],
            capture_output=True,
            text=True,
            timeout=30
        )
        # اگه duration عدد معتبر برگردوند، سالمه
        if result.returncode == 0 and result.stdout.strip():
            duration = float(result.stdout.strip())
            return duration > 0
        return False
    except Exception as e:
        return False


def main():
    video_exts = {'.mp4', '.mkv', '.avi', '.mov', '.flv', '.wmv', '.webm', '.m4v', '.ts'}

    files = [f for f in Path(SOURCE_FOLDER).rglob('*')
             if f.is_file() and f.suffix.lower() in video_exts]

    total = len(files)
    print(f"تعداد کل ویدیوها: {total}\n")

    broken_count = 0
    healthy_count = 0

    for i, file in enumerate(files, 1):
        print(f"[{i}/{total}] تست: {file.name}", end=" ... ")

        if is_video_healthy(str(file)):
            dest = Path(HEALTHY_FOLDER) / file.name
            # اگه اسم تکراری بود، شماره اضافه کن
            counter = 1
            while dest.exists():
                dest = Path(HEALTHY_FOLDER) / f"{file.stem}_{counter}{file.suffix}"
                counter += 1
            shutil.move(str(file), str(dest))
            print("✅ سالم")
            healthy_count += 1
        else:
            dest = Path(BROKEN_FOLDER) / file.name
            counter = 1
            while dest.exists():
                dest = Path(BROKEN_FOLDER) / f"{file.stem}_{counter}{file.suffix}"
                counter += 1
            shutil.move(str(file), str(dest))
            print("❌ خراب")
            broken_count += 1

    print(f"\n{'=' * 50}")
    print(f"✅ سالم: {healthy_count}")
    print(f"❌ خراب: {broken_count}")
    print(f"{'=' * 50}")


if __name__ == "__main__":
    main()