"""Excel downloads for reports. A report is a list of sheets; each sheet is a title, a header row and rows."""
from decimal import Decimal
from io import BytesIO

from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.styles import Font

XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def _cell(v):
    return float(v) if isinstance(v, Decimal) else v


def workbook_response(filename, sheets):
    """sheets: [(title, [header, …], [[cell, …], …]), …] -> a downloadable .xlsx."""
    wb = Workbook()
    wb.remove(wb.active)
    for title, header, rows in sheets:
        ws = wb.create_sheet(title[:31])
        ws.append(header)
        for c in ws[1]:
            c.font = Font(bold=True)
        for r in rows:
            ws.append([_cell(v) for v in r])
        for i, h in enumerate(header, start=1):
            ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = max(12, len(str(h)) + 2)
    buf = BytesIO()
    wb.save(buf)
    resp = HttpResponse(buf.getvalue(), content_type=XLSX)
    resp['Content-Disposition'] = f'attachment; filename="{filename}"'
    return resp
