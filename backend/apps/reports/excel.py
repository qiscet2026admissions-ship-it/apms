"""Shared Excel and print output for tabular reports."""

from django.http import HttpResponse
from django.shortcuts import render


def safe_filename(name):
    """ASCII-only download names: '2026–27' becomes '2026-27'."""
    name = name.replace("–", "-").replace("—", "-").replace(" ", "-")
    return "".join(c for c in name if c.isascii() and (c.isalnum() or c in "-_."))


def respond(request, title, headers, rows, filename, **context):
    """?format=xlsx downloads Excel; otherwise a printable page (save as PDF from the browser).

    `context` adds to the print page, e.g. scope_note, or back_url and back_label (default: Back to Reports).
    """
    if request.GET.get("format") == "xlsx":
        return workbook(title, headers, rows, filename)
    return render(request, "reports/print.html", {"title": title, "headers": headers, "rows": rows, **context})


def _cell(value):
    """Decimals as numbers; everything else exactly as given."""
    return float(value) if hasattr(value, "quantize") else value


def workbook(title, headers, rows, filename):
    """An .xlsx download with a bold header row."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for row in rows:
        ws.append([_cell(v) for v in row])
    for line in ws.iter_rows(min_row=2):  # one pass: ws[ws.max_row] per row was quadratic (minutes at 2,400 rows)
        for cell in line:
            if cell.data_type == "f":  # typed text such as "=HYPERLINK(...)" stays text, never a live formula
                cell.data_type = "s"
    for column in ws.columns:
        width = max(len(str(c.value or "")) for c in column)
        ws.column_dimensions[column[0].column_letter].width = min(max(width + 2, 8), 60)
    response = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = f'attachment; filename="{safe_filename(filename)}.xlsx"'
    wb.save(response)
    return response
