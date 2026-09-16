# -*- coding: utf-8 -*-
"""
اسکریپت متعادل‌سازی تعداد فایل‌ها بین پوشه‌های شماره‌دار (1 تا 44)
و در صورت نیاز ساخت پوشه‌های جدید (45، 46، ...) برای فایل‌های اضافی.

نحوه استفاده:
1) مقدار ROOT_DIR را به مسیر پوشه‌ی اصلی خودتان تغییر دهید
   (پوشه‌ای که پوشه‌های 1 تا 44 داخلش هستند).
2) ابتدا با DRY_RUN = True اجرا کنید تا فقط گزارش ببینید (هیچ فایلی جابه‌جا نمی‌شود).
3) اگر گزارش درست بود، DRY_RUN = False کنید و دوباره اجرا کنید تا واقعاً جابه‌جایی انجام شود.

نکته: هیچ فایلی حذف نمی‌شود، فقط جابه‌جا (move) می‌شود.
اگر در مقصد فایلی با همین اسم وجود داشته باشد، اسم جدید با پسوند عددی
(مثلاً photo (1).jpg) ساخته می‌شود تا چیزی رونویسی/حذف نشود.
"""

import os
import shutil

# ============== تنظیمات - این‌ها را با مقادیر خودتان عوض کنید ==============
ROOT_DIR = r"C:\Users\YourName\Desktop\MyFolders"   # <-- مسیر پوشه‌ی اصلی
TARGET_COUNT = 50            # تعداد هدف فایل در هر پوشه
START_FOLDER = 1             # شماره‌ی اولین پوشه‌ی موجود
END_FOLDER = 44              # شماره‌ی آخرین پوشه‌ی موجود
DRY_RUN = True                # True = فقط نمایش، False = اجرای واقعی
# =============================================================================


def list_files(folder_path):
    """فقط فایل‌ها را برمی‌گرداند (نه زیرپوشه‌ها)."""
    if not os.path.isdir(folder_path):
        return []
    return [
        f for f in os.listdir(folder_path)
        if os.path.isfile(os.path.join(folder_path, f))
    ]


def unique_destination_path(dest_folder, filename):
    """اگر اسم فایل در مقصد تکراری بود، یک اسم جدید (با پسوند عددی) می‌سازد."""
    base, ext = os.path.splitext(filename)
    candidate = filename
    counter = 1
    while os.path.exists(os.path.join(dest_folder, candidate)):
        candidate = f"{base} ({counter}){ext}"
        counter += 1
    return os.path.join(dest_folder, candidate)


def move_file(src_path, dest_folder):
    os.makedirs(dest_folder, exist_ok=True)
    dest_path = unique_destination_path(dest_folder, os.path.basename(src_path))
    if DRY_RUN:
        print(f"[DRY RUN] {src_path}  ->  {dest_path}")
    else:
        shutil.move(src_path, dest_path)
        print(f"جابه‌جا شد: {src_path}  ->  {dest_path}")
    return dest_path


def main():
    existing_folders = list(range(START_FOLDER, END_FOLDER + 1))
    folder_paths = {n: os.path.join(ROOT_DIR, str(n)) for n in existing_folders}

    # 1) شمارش فایل‌های فعلی هر پوشه
    folder_files = {n: list_files(folder_paths[n]) for n in existing_folders}

    print("=== وضعیت فعلی پوشه‌ها ===")
    for n in existing_folders:
        print(f"پوشه {n}: {len(folder_files[n])} فایل")
    print()

    # 2) جدا کردن پوشه‌های پرجمعیت (منبع فایل اضافه) و کم‌جمعیت (نیازمند فایل)
    overflow_queue = []   # لیست (مسیر فایل) هایی که باید جابه‌جا شوند
    needs_files = {}      # {شماره پوشه: تعداد فایل مورد نیاز}

    for n in existing_folders:
        count = len(folder_files[n])
        if count > TARGET_COUNT:
            extra_files = folder_files[n][TARGET_COUNT:]
            for fname in extra_files:
                overflow_queue.append(os.path.join(folder_paths[n], fname))
        elif count < TARGET_COUNT:
            needs_files[n] = TARGET_COUNT - count

    total_overflow = len(overflow_queue)
    total_needed = sum(needs_files.values())
    print(f"تعداد فایل‌های اضافی (از پوشه‌های پرجمعیت): {total_overflow}")
    print(f"تعداد جای خالی در پوشه‌های کم‌جمعیت: {total_needed}\n")

    # این دیکشنری، فارغ از DRY_RUN، تعداد نهایی هر پوشه را (طبق محاسبه) نگه می‌دارد
    planned_counts = {n: len(folder_files[n]) for n in existing_folders}
    for n in needs_files:
        planned_counts[n] = TARGET_COUNT  # این پوشه‌ها قرار است پر شوند
    for n in existing_folders:
        if len(folder_files[n]) > TARGET_COUNT:
            planned_counts[n] = TARGET_COUNT  # پوشه‌های پرجمعیت هم به هدف می‌رسند

    # 3) اول پر کردن پوشه‌های کم‌جمعیت
    for n, need in needs_files.items():
        for _ in range(need):
            if not overflow_queue:
                break
            src = overflow_queue.pop(0)
            move_file(src, folder_paths[n])

    # 4) اگر هنوز فایل اضافه مونده، پوشه‌های جدید بساز (از END_FOLDER+1 به بعد)
    new_folder_number = END_FOLDER + 1
    while overflow_queue:
        dest_folder = os.path.join(ROOT_DIR, str(new_folder_number))
        count_in_this_folder = 0
        for _ in range(TARGET_COUNT):
            if not overflow_queue:
                break
            src = overflow_queue.pop(0)
            move_file(src, dest_folder)
            count_in_this_folder += 1
        planned_counts[new_folder_number] = count_in_this_folder
        new_folder_number += 1

    print("\n=== گزارش محاسباتی (پیش‌بینیِ تعداد نهایی هر پوشه) ===")
    for n in sorted(planned_counts):
        marker = "  <-- توجه: کمتر از هدف" if planned_counts[n] < TARGET_COUNT else ""
        print(f"پوشه {n}: {planned_counts[n]} فایل{marker}")

    print("\n=== پایان ===")
    if DRY_RUN:
        print("این فقط یک تست (DRY RUN) بود. هیچ فایلی واقعاً جابه‌جا نشد.")
        print("برای اجرای واقعی، مقدار DRY_RUN را در بالای فایل به False تغییر دهید.")
    else:
        print("جابه‌جایی فایل‌ها با موفقیت انجام شد.")

    # 5) گزارش نهایی دقیق تعداد فایل هر پوشه (فقط در حالت واقعی، چون در dry run
    #    فایل‌ها هنوز جابه‌جا نشده‌اند و شمارش واقعی روی دیسک معنی ندارد)
    if not DRY_RUN:
        print("\n=== تعداد نهایی فایل هر پوشه (شمارش واقعی روی دیسک) ===")
        last_folder_num = new_folder_number - 1 if new_folder_number > END_FOLDER + 1 else END_FOLDER
        for n in range(START_FOLDER, last_folder_num + 1):
            fp = os.path.join(ROOT_DIR, str(n))
            print(f"پوشه {n}: {len(list_files(fp))} فایل")


if __name__ == "__main__":
    main()