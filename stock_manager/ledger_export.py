"""One item's record as a sheet: every addition and issue, with its paper.

The page answers "what moved?" on screen; management asks for the same thing as
a file it can filter and attach. Both read :func:`ledger.item_movements`, so the
sheet and the page can never list different movements.
"""

from io import BytesIO
from pathlib import Path

from openpyxl import Workbook
from openpyxl.drawing.image import Image as WorkbookImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties

from .balances import BRAND, CODE_FONT, TEXT_FONT, _add_logo, _style_cell
from .ledger import IN, item_movements, totals
from .models import Admin
from .utils import escape_formula

COLUMNS = (
    ("التاريخ", 14, "code"),
    ("رقم المستند", 22, "code"),
    ("النوع", 20, "text"),
    ("وارد / صادر", 12, "center"),
    ("الكمية", 10, "number"),
    ("الوحدة", 12, "center"),
    ("بالوحدة المخزنية", 14, "number"),
    ("إذن صرف الشركة", 18, "code"),
    ("إذن الصرف", 18, "code"),
    ("ورقة الصرف", 16, "code"),
    ("الطرف", 26, "text"),
    ("الحالة", 18, "text"),
)
HEADERS = tuple(header for header, _width, _kind in COLUMNS)
LAST_COLUMN = get_column_letter(len(COLUMNS))
FIRST_ROW = 6

HEADER_FILL = PatternFill("solid", fgColor=BRAND)
STRIPE_FILL = PatternFill("solid", fgColor="F3F6F9")
BORDER = Border(
    left=Side(style="thin", color="D5DDE5"),
    right=Side(style="thin", color="D5DDE5"),
    top=Side(style="thin", color="D5DDE5"),
    bottom=Side(style="thin", color="D5DDE5"),
)


def _direction_label(movement):
    if movement.direction == IN:
        return "وارد"
    if movement.direction == "out":
        return "صادر"
    return "—"


def movement_rows(item):
    """The item's movements as plain rows, in the order the page lists them."""
    return [
        {
            "day": movement.day.isoformat() if movement.day else "",
            "number": movement.number,
            "kind": movement.kind,
            "direction": _direction_label(movement),
            "quantity": movement.quantity,
            "unit": movement.unit,
            "stock_quantity": movement.stock_quantity,
            "permit_no": movement.permit_no,
            "voucher_no": movement.voucher_no,
            "sheet_no": movement.sheet_no,
            "party": movement.party,
            "status": movement.status if movement.applied else f"{movement.status} (لم يدخل المخزون)".strip(),
        }
        for movement in item_movements(item)
    ]


def workbook_bytes(item):
    """Build the item record workbook in memory and return its bytes."""
    rows = movement_rows(item)
    summary = totals(item_movements(item))
    project = Admin.get_project()

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "سجل الصنف"
    sheet.sheet_view.rightToLeft = True
    sheet.sheet_view.showGridLines = False

    for index, (_header, width, _kind) in enumerate(COLUMNS, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width

    sheet.merge_cells(f"B1:{LAST_COLUMN}1")
    heading = sheet["B1"]
    heading.value = escape_formula(project["name"]) or "—"
    heading.font = Font(name="Arial", size=16, bold=True, color=BRAND)
    heading.alignment = Alignment(horizontal="right", vertical="center")

    sheet.merge_cells(f"B2:{LAST_COLUMN}2")
    title = sheet["B2"]
    title.value = "سجل حركة الصنف"
    title.font = Font(name="Arial", size=12, italic=True, color="5B6B7A")
    title.alignment = Alignment(horizontal="right", vertical="center")

    # The item's own identity, so a printed sheet says which article it is.
    identity = " · ".join(
        part
        for part in (
            f"كود أوراكل: {item.sku}",
            f"الكود الداخلي: {item.internal_code}" if item.internal_code else "",
            escape_formula(item.description),
            escape_formula(item.arabic_name),
            f"وحدة القياس: {item.unit}" if item.unit else "",
            f"الرصيد الحالي: {item.quantity}",
        )
        if part
    )
    sheet.merge_cells(f"A3:{LAST_COLUMN}3")
    facts = sheet["A3"]
    facts.value = identity
    facts.font = TEXT_FONT
    facts.alignment = Alignment(horizontal="right", vertical="center")

    _add_logo(sheet)
    sheet.row_dimensions[1].height = 30
    sheet.row_dimensions[2].height = 22
    sheet.row_dimensions[3].height = 20

    header_row = 5
    for column, header in enumerate(HEADERS, start=1):
        cell = sheet.cell(row=header_row, column=column, value=header)
        _style_cell(
            cell,
            font=Font(name="Arial", size=11, bold=True, color="FFFFFF"),
            fill=HEADER_FILL,
            alignment=Alignment(horizontal="center", vertical="center"),
        )
    sheet.row_dimensions[header_row].height = 28

    centered = Alignment(horizontal="center", vertical="center")
    wrapped = Alignment(horizontal="right", vertical="center", wrap_text=True)

    for offset, row in enumerate(rows):
        excel_row = header_row + 1 + offset
        values = (
            row["day"],
            escape_formula(row["number"]),
            escape_formula(row["kind"]),
            row["direction"],
            row["quantity"],
            escape_formula(row["unit"]),
            row["stock_quantity"],
            escape_formula(row["permit_no"]),
            escape_formula(row["voucher_no"]),
            escape_formula(row["sheet_no"]),
            escape_formula(row["party"]),
            escape_formula(row["status"]),
        )
        for column, value in enumerate(values, start=1):
            kind = COLUMNS[column - 1][2]
            cell = sheet.cell(row=excel_row, column=column, value=value)
            _style_cell(
                cell,
                font=CODE_FONT if kind == "code" else TEXT_FONT,
                fill=STRIPE_FILL if offset % 2 else None,
                alignment=wrapped if kind == "text" else centered,
            )
            if kind == "number":
                cell.number_format = "0"
            else:
                cell.number_format = "@"
        sheet.row_dimensions[excel_row].height = 20

    last_row = header_row + len(rows)
    if rows:
        sheet.auto_filter.ref = f"A{header_row}:{LAST_COLUMN}{last_row}"
    else:
        # An empty table says so; a blank grid reads as a broken export.
        sheet.merge_cells(f"A{FIRST_ROW}:{LAST_COLUMN}{FIRST_ROW}")
        empty = sheet.cell(row=FIRST_ROW, column=1, value="لا توجد حركة مسجّلة للصنف.")
        empty.font = TEXT_FONT
        empty.alignment = Alignment(horizontal="center", vertical="center")
        sheet.row_dimensions[FIRST_ROW].height = 24

    # The two totals the page shows, written where the reader looks for them.
    totals_row = last_row + 2
    labels = (
        ("إجمالي الوارد (المُطبَّق)", summary[IN]),
        ("إجمالي الصادر (المُطبَّق)", summary["out"]),
        ("الرصيد الحالي", item.quantity),
    )
    for offset, (label, value) in enumerate(labels):
        row_number = totals_row + offset
        sheet.merge_cells(f"A{row_number}:D{row_number}")
        label_cell = sheet.cell(row=row_number, column=1, value=label)
        label_cell.font = Font(name="Arial", size=11, bold=True, color=BRAND)
        label_cell.alignment = Alignment(horizontal="right", vertical="center")
        value_cell = sheet.cell(row=row_number, column=5, value=int(value))
        value_cell.font = Font(name="Arial", size=11, bold=True, color=BRAND)
        value_cell.number_format = "0"
        value_cell.alignment = centered

    if summary["unconverted"]:
        note_row = totals_row + len(labels)
        sheet.merge_cells(f"A{note_row}:{LAST_COLUMN}{note_row}")
        note = sheet.cell(
            row=note_row,
            column=1,
            value="سطور بوحدة مش معروفة للصنف دلوقتي، فمش داخلة في الإجماليات.",
        )
        note.font = Font(name="Arial", size=10, italic=True, color="A16207")
        note.alignment = Alignment(horizontal="right", vertical="center")

    sheet.freeze_panes = f"A{header_row + 1}"
    sheet.print_title_rows = f"{header_row}:{header_row}"
    sheet.print_area = f"A1:{LAST_COLUMN}{max(last_row, header_row)}"

    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    sheet.page_margins.top = 0.5
    sheet.page_margins.bottom = 0.5
    sheet.page_margins.left = 0.4
    sheet.page_margins.right = 0.4
    sheet.oddFooter.center.text = "&C&P / &N"

    output = BytesIO()
    workbook.save(output)
    return output.getvalue()
