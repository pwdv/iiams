"""Export any list page to Excel or PDF.

Call from a list view once its filtered queryset and column list are ready:

    export = request.GET.get('export')
    if export in ('xlsx', 'pdf'):
        return export_response(export, 'assets', 'Assets', columns, qs)

The same `columns` list the page already uses to render its table (e.g.
['name', 'serial_number', 'category', ...]) drives the export too, so the
file always matches exactly what's on screen (including active search/filter).
"""

import datetime
import io
from decimal import Decimal

from django.http import HttpResponse
from django.utils import timezone

BRAND_COLOR = '0F8A6C'
_DISPLAY_FIELDS = {'status', 'priority', 'maintenance_type'}


def column_label(name):
    return name.replace('_', ' ').title()


def resolve_value(obj, column):
    """Same value the `attr` template filter would render.

    Choice fields (status, priority, maintenance_type) use the human label
    instead of the stored value.
    """
    if column in _DISPLAY_FIELDS:
        getter = getattr(obj, f'get_{column}_display', None)
        if callable(getter):
            return getter()
    value = getattr(obj, column, '')
    return '' if value is None else value


def _row(obj, columns):
    return [resolve_value(obj, c) for c in columns]


def export_xlsx(filename, title, columns, queryset):
    """Stream the rows as an .xlsx attachment."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = (title or 'Report')[:31]

    headers = [column_label(c) for c in columns]
    ws.append(headers)
    header_fill = PatternFill(
        start_color=BRAND_COLOR,
        end_color=BRAND_COLOR,
        fill_type='solid',
    )
    for cell in ws[1]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = header_fill

    for obj in queryset:
        row = []
        for value in _row(obj, columns):
            if isinstance(value, datetime.datetime):
                # openpyxl/Excel can't store timezone-aware datetimes.
                if timezone.is_aware(value):
                    value = timezone.localtime(value).replace(tzinfo=None)
                row.append(value)
            elif isinstance(value, (int, float, Decimal, datetime.date)):
                row.append(value)
            else:
                row.append(str(value))
        ws.append(row)

    for i in range(1, len(headers) + 1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = 22

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    response = HttpResponse(
        buf.read(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}.xlsx"'
    return response


def export_pdf(filename, title, columns, queryset):
    """Stream the rows as a landscape A4 PDF attachment."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    headers = [column_label(c) for c in columns]
    rows = [[str(v) for v in _row(obj, columns)] for obj in queryset]
    data = [headers] + rows

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        topMargin=1.5 * cm,
        bottomMargin=1.5 * cm,
    )
    styles = getSampleStyleSheet()

    table = Table(data, repeatRows=1)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor(f'#{BRAND_COLOR}')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#dce5e1')),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f7faf8')]),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))

    elements = [
        Paragraph(f'<b>IIAMS — {title}</b>', styles['Title']),
        Paragraph(
            f'Generated {timezone.now():%Y-%m-%d %H:%M} · {len(rows)} record(s)',
            styles['Normal'],
        ),
        Spacer(1, 12),
        table,
    ]
    doc.build(elements)
    buf.seek(0)
    response = HttpResponse(buf.read(), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{filename}.pdf"'
    return response


def export_response(fmt, filename, title, columns, queryset):
    """Dispatch to the requested exporter; returns None for unknown formats."""
    if fmt == 'xlsx':
        return export_xlsx(filename, title, columns, queryset)
    if fmt == 'pdf':
        return export_pdf(filename, title, columns, queryset)
    return None
