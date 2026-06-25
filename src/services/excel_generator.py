"""
Excel Generator Service.

Generates styled Excel files from verified expense records using openpyxl.
Includes:
  - Formatted transaction sheet with conditional styling
  - Summary sheet with category/payment mode breakdowns
"""

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side, numbers
from openpyxl.utils import get_column_letter

from src.core.config import settings
from src.core.logging_config import get_logger
from src.schemas.expense import VerifiedExpense

logger = get_logger(__name__)

# Style constants
HEADER_FILL = PatternFill(start_color="1A237E", end_color="1A237E", fill_type="solid")
HEADER_FONT = Font(name="Calibri", bold=True, color="FFFFFF", size=11)
DATA_FONT = Font(name="Calibri", size=10)
LOW_CONF_FILL = PatternFill(start_color="FFF9C4", end_color="FFF9C4", fill_type="solid")  # Yellow
HIGH_CONF_FILL = PatternFill(start_color="C8E6C9", end_color="C8E6C9", fill_type="solid")  # Green
BORDER = Border(
    left=Side(style="thin", color="BDBDBD"),
    right=Side(style="thin", color="BDBDBD"),
    top=Side(style="thin", color="BDBDBD"),
    bottom=Side(style="thin", color="BDBDBD"),
)
CENTER_ALIGN = Alignment(horizontal="center", vertical="center")
WRAP_ALIGN = Alignment(horizontal="left", vertical="center", wrap_text=True)
SUMMARY_HEADER_FILL = PatternFill(start_color="0D47A1", end_color="0D47A1", fill_type="solid")


def generate_excel(
    expenses: list[VerifiedExpense],
    output_path: str,
    task_summary: dict | None = None,
) -> str:
    """
    Generate a styled Excel file from verified expenses.

    Args:
        expenses: List of verified expense records
        output_path: Where to save the Excel file
        task_summary: Optional summary stats (total, duplicates removed, etc.)

    Returns:
        Path to the generated Excel file
    """
    wb = Workbook()

    # ── Sheet 1: Transactions ──
    ws = wb.active
    ws.title = "Transactions"
    _build_transactions_sheet(ws, expenses)

    # ── Sheet 2: Summary ──
    ws_summary = wb.create_sheet("Summary")
    _build_summary_sheet(ws_summary, expenses, task_summary)

    # Save
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)
    logger.info(f"Excel generated: {output_path} ({len(expenses)} transactions)")
    return output_path


def _build_transactions_sheet(ws, expenses: list[VerifiedExpense]) -> None:
    """Build the main transactions sheet."""
    # Headers
    headers = [
        "S.No", "Date", "Vendor / Payee", "Description", "Amount",
        "Currency", "Category", "Payment Mode", "Source",
        "Confidence", "Verified By", "Notes",
    ]
    col_widths = [6, 12, 22, 30, 14, 10, 14, 14, 16, 12, 14, 25]

    for col_idx, (header, width) in enumerate(zip(headers, col_widths), 1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = CENTER_ALIGN
        cell.border = BORDER
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    # Freeze header row
    ws.freeze_panes = "A2"

    # Data rows
    for row_idx, expense in enumerate(expenses, 2):
        verified_by = []
        if expense.ocr_verified:
            verified_by.append("OCR")
        if expense.vlm_verified:
            verified_by.append("VLM")

        notes = ""
        if expense.corrections:
            corrections_text = "; ".join(
                f"{c.get('field', '?')}: {c.get('ocr_value', '?')} → {c.get('correct_value', '?')}"
                for c in expense.corrections
            )
            notes = f"Corrected: {corrections_text}"

        row_data = [
            row_idx - 1,                                    # S.No
            expense.date or "",                              # Date
            expense.vendor_name or "",                       # Vendor
            expense.description or "",                       # Description
            expense.amount,                                  # Amount
            expense.currency,                                # Currency
            expense.category or "Other",                     # Category
            expense.payment_mode,                            # Payment Mode
            expense.source_type.replace("_", " ").title(),   # Source
            f"{expense.confidence * 100:.0f}%",              # Confidence
            " + ".join(verified_by) if verified_by else "—", # Verified By
            notes,                                           # Notes
        ]

        for col_idx, value in enumerate(row_data, 1):
            cell = ws.cell(row=row_idx, column=col_idx, value=value)
            cell.font = DATA_FONT
            cell.border = BORDER
            cell.alignment = WRAP_ALIGN if col_idx in (4, 12) else CENTER_ALIGN

        # Amount formatting
        amount_cell = ws.cell(row=row_idx, column=5)
        amount_cell.number_format = '#,##0.00'
        amount_cell.alignment = Alignment(horizontal="right", vertical="center")

        # Conditional coloring based on confidence
        conf = expense.confidence
        if conf < settings.CONFIDENCE_THRESHOLD:
            for col_idx in range(1, len(headers) + 1):
                ws.cell(row=row_idx, column=col_idx).fill = LOW_CONF_FILL
        elif conf >= 0.9:
            for col_idx in range(1, len(headers) + 1):
                ws.cell(row=row_idx, column=col_idx).fill = HIGH_CONF_FILL


def _build_summary_sheet(ws, expenses: list[VerifiedExpense], task_summary: dict | None) -> None:
    """Build the summary/analytics sheet."""
    ws.column_dimensions["A"].width = 25
    ws.column_dimensions["B"].width = 18
    ws.column_dimensions["C"].width = 15

    row = 1

    # Title
    cell = ws.cell(row=row, column=1, value="Expense Summary Report")
    cell.font = Font(name="Calibri", bold=True, size=14, color="1A237E")
    row += 2

    # Processing stats
    if task_summary:
        ws.cell(row=row, column=1, value="Processing Statistics").font = Font(bold=True, size=12)
        row += 1
        stats = [
            ("Total Images Processed", task_summary.get("total_images", 0)),
            ("Chat Messages Parsed", task_summary.get("total_chat_messages", 0)),
            ("Duplicates Removed", task_summary.get("duplicates_removed", 0)),
            ("Final Transactions", len(expenses)),
        ]
        for label, value in stats:
            ws.cell(row=row, column=1, value=label).font = DATA_FONT
            ws.cell(row=row, column=2, value=value).font = Font(bold=True)
            row += 1
        row += 1

    # Total amount
    total_amount = sum(e.amount for e in expenses if e.amount)
    ws.cell(row=row, column=1, value="Total Expenses").font = Font(bold=True, size=12, color="D32F2F")
    ws.cell(row=row, column=2, value=total_amount).font = Font(bold=True, size=12, color="D32F2F")
    ws.cell(row=row, column=2).number_format = '₹#,##0.00'
    row += 2

    # By Category
    _write_breakdown(ws, row, "By Category", expenses, lambda e: e.category or "Other")
    row += len(set(e.category or "Other" for e in expenses)) + 3

    # By Payment Mode
    _write_breakdown(ws, row, "By Payment Mode", expenses, lambda e: e.payment_mode)
    row += len(set(e.payment_mode for e in expenses)) + 3

    # By Source
    _write_breakdown(ws, row, "By Source", expenses, lambda e: e.source_type.replace("_", " ").title())


def _write_breakdown(ws, start_row: int, title: str, expenses: list[VerifiedExpense], key_fn) -> None:
    """Write a breakdown table (by category, payment mode, etc.)."""
    row = start_row

    # Header
    for col, header in enumerate(["", "Count", "Amount"], 1):
        cell = ws.cell(row=row, column=col, value=title if col == 1 else header)
        cell.fill = SUMMARY_HEADER_FILL
        cell.font = HEADER_FONT
        cell.border = BORDER
    row += 1

    # Group by key
    groups: dict[str, list[VerifiedExpense]] = {}
    for e in expenses:
        key = key_fn(e)
        groups.setdefault(key, []).append(e)

    for key in sorted(groups.keys()):
        items = groups[key]
        total = sum(e.amount for e in items if e.amount)
        ws.cell(row=row, column=1, value=key).font = DATA_FONT
        ws.cell(row=row, column=2, value=len(items)).font = DATA_FONT
        cell = ws.cell(row=row, column=3, value=total)
        cell.font = DATA_FONT
        cell.number_format = '#,##0.00'
        for col in range(1, 4):
            ws.cell(row=row, column=col).border = BORDER
        row += 1
