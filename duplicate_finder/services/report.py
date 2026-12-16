from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE


def export_excel(result, path):
    book = Workbook(write_only=True)
    for title, groups in (("دقیق", result.duplicate_groups),
                          ("نام مشابه", result.similar_groups),
                          ("رسانه", result.media_groups)):
        sheet = book.create_sheet(title)
        sheet.sheet_view.rightToLeft = True
        sheet.freeze_panes = "A2"
        sheet.column_dimensions["B"].width = 95
        sheet.column_dimensions["C"].width = 20
        sheet.column_dimensions["D"].width = 24
        sheet.append(["گروه", "مسیر", "حجم (بایت)", "قابل آزادسازی (بایت)"])
        for i, group in enumerate(groups, 1):
            removable = set(group.suggested_removals) if group.exact else set()
            for item in group.files:
                cell = WriteOnlyCell(sheet, ILLEGAL_CHARACTERS_RE.sub("", item.path))
                cell.data_type = "s"
                sheet.append([i, cell, item.size, item.size if item in removable else 0])
    book.save(path)
