"""Purchase order detail and the three-way matching screens.

Views here only read the request and call `procurement.matching`, which owns
the business rules (what can be received, what counts as a discrepancy...).
"""

from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import F, Sum
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from procurement.matching import (
    MatchingError,
    approve_invoice,
    can_approve_invoice,
    compare_invoice,
    match_invoice,
    receive_goods,
    received_qty,
    record_invoice,
    reject_invoice,
)
from procurement.models import Invoice, PurchaseOrder

from dashboard.forms import POLineForm
from dashboard.permissions import (
    CAN_MANAGE_PROCUREMENT,
    CAN_RECEIVE_GOODS,
    INVOICE_READ_ROLES,
    PROCUREMENT_READ_ROLES,
    can_access,
    in_role,
    require_role,
)
from dashboard.utils import record_audit

OPEN_INVOICE_STATUSES = (Invoice.Status.PENDING, Invoice.Status.MATCHED, Invoice.Status.DISCREPANCY)


def _ip(request):
    return request.META.get('REMOTE_ADDR')


def _whole_number(raw):
    """Parse a quantity field, treating a blank value as zero."""
    raw = (raw or '').strip()
    if not raw:
        return 0
    try:
        return int(raw)
    except ValueError:
        raise MatchingError('Quantities must be whole numbers.')


def _money(raw):
    """Parse a price field, returning None for a blank value."""
    raw = (raw or '').strip()
    if not raw:
        return None
    try:
        return Decimal(raw).quantize(Decimal('0.01'))
    except InvalidOperation:
        raise MatchingError('Prices must be numbers, for example 120.50.')


def _line_figures(po):
    """One dict per PO line with the ordered / received / billed numbers."""
    figures = []
    for line in po.lines.select_related('item'):
        received = received_qty(line)
        billed = (
            line.invoice_lines
            .exclude(invoice__status=Invoice.Status.REJECTED)
            .aggregate(t=Sum('quantity_billed'))['t'] or 0
        )
        figures.append({
            'line': line,
            'received': received,
            'outstanding': line.quantity_ordered - received,
            'billed': billed,
            'unbilled_received': max(received - billed, 0),
            'deletable': not received and not line.invoice_lines.exists(),
        })
    return figures


def _sync_total(po):
    """Once an order has lines, its total follows them."""
    po.total_value = po.lines_total
    po.save(update_fields=['total_value'])


@can_access(*PROCUREMENT_READ_ROLES)
def po_detail(request, pk):
    """PO header, lines and receipts, plus the flags the template uses for actions."""
    po = get_object_or_404(PurchaseOrder.objects.select_related('supplier', 'requested_by'), pk=pk)
    lines = _line_figures(po)
    can_manage = in_role(request.user, CAN_MANAGE_PROCUREMENT)
    has_receipts = po.receipts.exists()

    Status = PurchaseOrder.Status
    return render(request, 'dashboard/po_detail.html', {
        'title': f'PO-{po.pk}',
        'section': 'procurement',
        'po': po,
        'lines': lines,
        'receipts': (
            po.receipts
            .select_related('received_by')
            .prefetch_related('lines__po_line__item')
        ),
        'invoices': po.invoices.all() if in_role(request.user, INVOICE_READ_ROLES) else [],
        'lines_total': po.lines_total,
        'can_manage': can_manage,
        'can_edit_lines': (
            can_manage
            and po.status in (Status.DRAFT, Status.SENT)
            and not has_receipts
        ),
        'can_receive': (
            bool(lines)
            and in_role(request.user, CAN_RECEIVE_GOODS)
            and po.status in (Status.SENT, Status.PARTIALLY_DELIVERED)
        ),
        'can_invoice': (
            bool(lines)
            and can_manage
            and po.status in (Status.SENT, Status.PARTIALLY_DELIVERED, Status.DELIVERED)
        ),
    })


@login_required
@require_role(*CAN_MANAGE_PROCUREMENT)
def po_line_add(request, pk):
    po = get_object_or_404(PurchaseOrder, pk=pk)
    Status = PurchaseOrder.Status
    if po.status not in (Status.DRAFT, Status.SENT) or po.receipts.exists():
        messages.error(
            request,
            'Lines can only be changed on a Draft or Sent order that has no deliveries yet.',
        )
        return redirect('po_detail', pk=po.pk)

    form = POLineForm(request.POST or None, po=po)
    if request.method == 'POST' and form.is_valid():
        line = form.save(commit=False)
        line.po = po
        line.save()
        _sync_total(po)
        record_audit(request, 'CREATE', 'PurchaseOrderLine', line)
        messages.success(request, f'{line.item.item_name} added to PO-{po.pk}.')
        return redirect('po_detail', pk=po.pk)
    return render(request, 'dashboard/form.html', {
        'form': form,
        'title': f'Add line to PO-{po.pk}',
        'back_url': 'po_detail',
        'back_pk': po.pk,
    })


@login_required
@require_role(*CAN_MANAGE_PROCUREMENT)
@require_POST
def po_line_delete(request, pk, line_pk):
    po = get_object_or_404(PurchaseOrder, pk=pk)
    line = get_object_or_404(po.lines, pk=line_pk)
    Status = PurchaseOrder.Status
    if (
        po.status not in (Status.DRAFT, Status.SENT)
        or received_qty(line)
        or line.invoice_lines.exists()
    ):
        messages.error(
            request,
            'This line already has deliveries or invoices, so it cannot be removed.',
        )
    else:
        name = line.item.item_name
        record_audit(request, 'DELETE', 'PurchaseOrderLine', line)
        line.delete()
        _sync_total(po)
        messages.success(request, f'{name} removed from PO-{po.pk}.')
    return redirect('po_detail', pk=po.pk)


@can_access(*PROCUREMENT_READ_ROLES)
def po_receive(request, pk):
    """Record a delivery for the PO and redirect back to its detail page."""
    if not in_role(request.user, CAN_RECEIVE_GOODS):
        return HttpResponseForbidden('You do not have permission to receive goods.')
    po = get_object_or_404(PurchaseOrder.objects.select_related('supplier'), pk=pk)
    entered = {}
    note = ''

    if request.method == 'POST':
        note = request.POST.get('delivery_note', '')
        try:
            quantities = {}
            for line in po.lines.all():
                raw = request.POST.get(f'qty_{line.pk}', '')
                entered[line.pk] = raw
                quantities[line.pk] = _whole_number(raw)
            receipt = receive_goods(po, request.user, quantities, note, ip=_ip(request))
        except MatchingError as exc:
            messages.error(request, str(exc))
        else:
            po.refresh_from_db()
            messages.success(
                request,
                f'Delivery recorded (GRN-{receipt.pk}). PO-{po.pk} is now '
                f'{po.get_status_display()}.',
            )
            return redirect('po_detail', pk=po.pk)

    rows = _line_figures(po)
    for row in rows:
        row['entered'] = entered.get(row['line'].pk, '')
    return render(request, 'dashboard/po_receive.html', {
        'title': f'Receive goods — PO-{po.pk}',
        'section': 'procurement',
        'po': po,
        'rows': rows,
        'delivery_note': note,
    })


@login_required
@require_role(*CAN_MANAGE_PROCUREMENT)
def invoice_create(request, pk):
    po = get_object_or_404(PurchaseOrder.objects.select_related('supplier'), pk=pk)
    entered = {}
    number, invoice_date = '', date.today().isoformat()

    if request.method == 'POST':
        number = request.POST.get('invoice_number', '')
        invoice_date = request.POST.get('invoice_date', '')
        try:
            try:
                parsed_date = date.fromisoformat(invoice_date)
            except ValueError:
                parsed_date = None
            lines = {}
            for line in po.lines.all():
                qty_raw = request.POST.get(f'qty_{line.pk}', '')
                price_raw = request.POST.get(f'price_{line.pk}', '')
                entered[line.pk] = {'qty': qty_raw, 'price': price_raw}
                lines[line.pk] = (_whole_number(qty_raw), _money(price_raw))
            invoice = record_invoice(po, request.user, number, parsed_date, lines, ip=_ip(request))
        except MatchingError as exc:
            messages.error(request, str(exc))
        else:
            if invoice.status == Invoice.Status.MATCHED:
                messages.success(
                    request,
                    f'Invoice {invoice.invoice_number} matches the order and the goods received.',
                )
            else:
                messages.warning(
                    request,
                    f'Invoice {invoice.invoice_number} does not match. '
                    'Review the differences below.',
                )
            return redirect('invoice_detail', pk=invoice.pk)

    rows = _line_figures(po)
    for row in rows:
        default = entered.get(row['line'].pk) or {
            'qty': row['unbilled_received'] or '',
            'price': row['line'].unit_price,
        }
        row['entered'] = default
    return render(request, 'dashboard/invoice_form.html', {
        'title': f'Record invoice — PO-{po.pk}',
        'section': 'procurement',
        'po': po,
        'rows': rows,
        'invoice_number': number,
        'invoice_date': invoice_date,
    })


@can_access(*INVOICE_READ_ROLES)
def invoice_detail(request, pk):
    """Invoice vs PO vs goods received, with the approve/reject controls."""
    invoice = get_object_or_404(
        Invoice.objects.select_related('po__supplier', 'recorded_by', 'decided_by'),
        pk=pk,
    )
    can_decide = (
        in_role(request.user, CAN_MANAGE_PROCUREMENT)
        and invoice.status in OPEN_INVOICE_STATUSES
    )
    allowed, reason = can_approve_invoice(request.user, invoice)
    ready_to_approve = invoice.status == Invoice.Status.MATCHED
    return render(request, 'dashboard/invoice_detail.html', {
        'title': f'Invoice {invoice.invoice_number}',
        'section': 'procurement',
        'invoice': invoice,
        'rows': compare_invoice(invoice),
        'can_decide': can_decide,
        'can_approve': ready_to_approve and allowed,
        # Why the Approve button is missing, shown only to people who manage invoices.
        'approve_note': reason if (ready_to_approve and can_decide and not allowed) else '',
        'summary_lines': invoice.match_summary.splitlines(),
    })


@login_required
@require_role(*CAN_MANAGE_PROCUREMENT)
@require_POST
def invoice_action(request, pk, action):
    """Approve, reject or re-match an invoice; matching re-checks the rules itself."""
    invoice = get_object_or_404(Invoice, pk=pk)
    try:
        if action == 'approve':
            approve_invoice(invoice, request.user, ip=_ip(request))
            messages.success(request, f'Invoice {invoice.invoice_number} approved for payment.')
        elif action == 'reject':
            reject_invoice(invoice, request.user, request.POST.get('reason', ''), ip=_ip(request))
            messages.success(request, f'Invoice {invoice.invoice_number} rejected.')
        elif action == 'rematch':
            match_invoice(invoice)
            invoice.refresh_from_db()
            if invoice.status == Invoice.Status.MATCHED:
                messages.success(
                    request,
                    'The invoice now matches the order and the goods received.',
                )
            else:
                messages.warning(request, 'The invoice still has discrepancies.')
        else:
            messages.error(request, 'Unknown action.')
    except MatchingError as exc:
        messages.error(request, str(exc))
    return redirect('invoice_detail', pk=invoice.pk)


@can_access(*INVOICE_READ_ROLES)
def invoices_page(request):
    status = request.GET.get('status', '')
    qs = (
        Invoice.objects
        .select_related('po__supplier')
        .annotate(amount=Sum(F('lines__quantity_billed') * F('lines__unit_price_billed')))
    )
    counts = {
        value: Invoice.objects.filter(status=value).count()
        for value, _ in Invoice.Status.choices
    }
    if status in Invoice.Status.values:
        qs = qs.filter(status=status)
    return render(request, 'dashboard/invoices.html', {
        'title': 'Invoices',
        'section': 'procurement',
        'invoices': qs,
        'selected_status': status,
        'status_options': [
            (value, label, counts[value]) for value, label in Invoice.Status.choices
        ],
    })
