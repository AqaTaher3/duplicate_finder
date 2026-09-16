import sys
from pathlib import Path

# چون این فایل الان داخل duplicate_finder/ است، پوشهٔ بالادستش
# (جایی که duplicate_finder به‌عنوان پکیج دیده می‌شود) باید دستی
# به مسیر import اضافه شود؛ وگرنه پایتون پکیج را پیدا نمی‌کند.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from duplicate_finder.app import main

if __name__ == "__main__":
    main()