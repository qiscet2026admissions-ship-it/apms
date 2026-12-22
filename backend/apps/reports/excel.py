"""Shared Excel and print output for tabular reports."""

from textwrap import wrap

from django.http import HttpResponse
from django.shortcuts import render


def safe_filename(name):
    """ASCII-only download names: '2026–27' becomes '2026-27'."""
    name = name.replace("–", "-").replace("—", "-").replace(" ", "-")
    return "".join(c for c in name if c.isascii() and (c.isalnum() or c in "-_."))


def respond(request, title, headers, rows, filename, notes=(), **context):
    """?format=xlsx downloads Excel; otherwise a printable page (save as PDF from the browser).

    `notes` are lines that say what the report covers: above the table in Excel, under the title in print.
    `context` adds to the print page, e.g. scope_note, or back_url and back_label (default: Back to Reports).
    """
    if request.GET.get("format") == "xlsx":
        return workbook(title, headers, rows, filename, notes=notes)
    if notes:
        context.setdefault("note_lines", list(notes))
    return render(request, "reports/print.html", {"title": title, "headers": headers, "rows": rows, **context})


def _cell(value):
    """Decimals as numbers; everything else exactly as given."""
    return float(value) if hasattr(value, "quantize") else value


def _fit_wrapped_text(cell, width):
    value = cell.value
    text_width = max(1, int(width) - 2)
    if isinstance(value, str) and (len(value) > text_width or "\n" in value):
        lines = sum(max(1, len(wrap(line, text_width))) for line in value.split("\n"))
        row = cell.parent.row_dimensions[cell.row]
        row.height = max(row.height or 15, min(400, 15 * lines + 3))


def _format_data_sheet(sheet, right_cols, last_data_row, totals_row):
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:{sheet.cell(last_data_row, sheet.max_column).coordinate}"
    sheet.sheet_view.showGridLines = False
    rule = Border(bottom=Side(style="thin", color="E4E9EE"))
    align_left = Alignment(vertical="top", wrap_text=True)
    align_right = Alignment(vertical="top", horizontal="right", wrap_text=True)
    for index, column in enumerate(sheet.iter_cols()):
        width = sheet.column_dimensions[column[0].column_letter].width
        alignment = align_right if index in right_cols else align_left
        for cell in column:
            cell.alignment = alignment
            cell.border = rule
            _fit_wrapped_text(cell, width)

    for cell in sheet[1]:
        cell.fill = PatternFill("solid", fgColor="E9EDF2")
        cell.font = Font(bold=True, color="172431")
    if totals_row is not None:
        for cell in sheet[last_data_row + 1]:
            cell.border = Border(top=Side(style="thin", color="AEBBC8"))
            cell.font = Font(bold=True)


def workbook(title, headers, rows, filename, notes=(), *, metadata=None, right_cols=(), totals_row=None):
    """Write a filterable data sheet with document properties when metadata is supplied."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    if notes and metadata is None:
        for note in notes:
            ws.append([note])
        ws.append([])
    ws.append(headers)
    header_row = ws.max_row
    if metadata is None:
        for cell in ws[header_row]:
            cell.font = Font(bold=True)
    for row in rows:
        ws.append([_cell(v) for v in row])
    last_data_row = ws.max_row
    if totals_row is not None:
        ws.append([_cell(v) for v in totals_row])
    for column in ws.iter_cols(min_row=header_row):
        heading = column[0]
        width = max(len(str(cell.value or "")) for cell in column)
        if metadata is not None:
            width = max(width, len(str(heading.value or "")) + 4)
        ws.column_dimensions[heading.column_letter].width = min(max(width + 2, 8), 60)
    if metadata is not None:
        wb.properties.title = title
        wb.properties.description = "\n".join(f"{label} — {value}" for label, value in metadata)
        _format_data_sheet(ws, right_cols, last_data_row, totals_row)

    # Preserve user-supplied cell values as text instead of formulas.
    for line in ws.iter_rows():
        for cell in line:
            if cell.data_type == "f":
                cell.data_type = "s"
    response = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = f'attachment; filename="{safe_filename(filename)}.xlsx"'
    wb.save(response)
    return response
