"""Three-way matching: purchase order vs goods received vs supplier invoice.

All the business rules live here (not in views), so they can be tested and
reused. Views only parse the request and call these functions.

The flow:
    1. A PO has lines (what we ordered, how many, at what price).
    2. Warehouse/procurement record each delivery with receive_goods(), which
       also adds the stock to the inventory and moves the PO status to
       Partially Delivered / Delivered.
    3. Procurement records the supplier's invoice with record_invoice(); it is
       matched straight away against the PO and everything received so far.
    4. A matched invoice can be approved for payment by a manager/admin other than
       the person who recorded it; one with discrepancies
       is held (and the right people are notified) until it is rejected or
       re-matched after more goods are received.
"""

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from inventory.models import Inventory
from simulation.models import InventoryTransaction
from users.models import AuditLog, User
from users.notify import notify, notify_many

from .models import GoodsReceipt, GoodsReceiptLine, Invoice, InvoiceLine, PurchaseOrder

# Who gets told when an invoice does not match.
MATCH_ALERT_ROLES = ['ADMIN', 'MANAGER', 'PROCUREMENT']

# Separation of duties: only these roles can release a payment, and never for an
# invoice they recorded themselves. Procurement records; a manager/admin approves.
APPROVER_ROLES = ('ADMIN', 'MANAGER')


class MatchingError(Exception):
    """A rule was broken; the message is safe to show to the user."""


def _audit(user, action, table, obj, ip=None):
    """Write an audit-log entry for an object change."""
    AuditLog.objects.create(
        user=user,
        action=action,
        table_affected=table,
        record_id=str(obj.pk),
        ip_address=ip,
    )


def _name(user):
    return (user.get_full_name() or user.username) if user else 'System'


def can_approve_invoice(user, invoice):
    """Return (allowed, reason). `reason` explains a "no" to the user."""
    if not (user.is_superuser or user.role in APPROVER_ROLES):
        return False, 'Only a Manager or an Admin can approve an invoice for payment.'
    if invoice.recorded_by_id == user.pk:
        return False, 'You recorded this invoice, so someone else must approve it.'
    return True, ''


def received_qty(po_line):
    """Total units received so far for one PO line, across all receipts."""
    return po_line.receipt_lines.aggregate(t=Sum('quantity_received'))['t'] or 0


@transaction.atomic
def receive_goods(po, user, quantities, delivery_note='', ip=None):
    """Record a delivery. `quantities` maps PO line id -> units received now.

    Adds the units to stock, writes an inbound inventory movement for each
    line, and sets the PO to Partially Delivered or Delivered.
    """
    po = PurchaseOrder.objects.select_for_update().get(pk=po.pk)
    if po.status not in (
        PurchaseOrder.Status.SENT,
        PurchaseOrder.Status.PARTIALLY_DELIVERED,
    ):
        raise MatchingError(
            f'PO-{po.pk} is {po.get_status_display()}. Goods can only be received on a Sent '
            'or Partially Delivered order.'
        )

    lines = {line.pk: line for line in po.lines.select_related('item')}
    if not lines:
        raise MatchingError(
            'This purchase order has no lines, so there is nothing to receive against.'
        )

    to_receive = {}
    for line_id, qty in quantities.items():
        if not qty:
            continue
        line = lines.get(line_id)
        if line is None:
            raise MatchingError('One of the lines does not belong to this purchase order.')
        if qty < 0:
            raise MatchingError('Received quantities cannot be negative.')
        outstanding = line.quantity_ordered - received_qty(line)
        if qty > outstanding:
            raise MatchingError(
                f'{line.item.item_name}: only {outstanding} unit(s) are still outstanding, '
                f'so {qty} cannot be received.'
            )
        to_receive[line] = qty

    if not to_receive:
        raise MatchingError('Enter a received quantity for at least one line.')

    receipt = GoodsReceipt.objects.create(
        po=po, received_by=user, delivery_note=delivery_note.strip()
    )
    for line, qty in to_receive.items():
        GoodsReceiptLine.objects.create(receipt=receipt, po_line=line, quantity_received=qty)
        item = Inventory.objects.select_for_update().get(pk=line.item_id)
        item.quantity_on_hand += qty
        item.save(update_fields=['quantity_on_hand'])
        InventoryTransaction.objects.create(
            item=item,
            movement=InventoryTransaction.Movement.INBOUND,
            quantity=qty,
            reference=f'PO-{po.pk} · GRN-{receipt.pk}',
            actor_name=_name(user),
        )

    fully_received = all(
        received_qty(line) >= line.quantity_ordered for line in lines.values()
    )
    new_status = (
        PurchaseOrder.Status.DELIVERED
        if fully_received
        else PurchaseOrder.Status.PARTIALLY_DELIVERED
    )
    if po.status != new_status:
        po.status = new_status
        po.save(update_fields=['status'])
        notify(
            po.requested_by,
            f'PO-{po.pk} ({po.supplier}) is now {po.get_status_display()}.',
            level='INFO',
            link=f'/procurement/{po.pk}/',
        )

    _audit(user, 'CREATE', 'GoodsReceipt', receipt, ip)
    return receipt


@transaction.atomic
def record_invoice(po, user, invoice_number, invoice_date, lines, ip=None):
    """Record a supplier invoice and match it immediately.

    `lines` maps PO line id -> (quantity billed, unit price billed); lines
    with a zero/empty quantity are ignored.
    """
    invoice_number = (invoice_number or '').strip()
    if not invoice_number:
        raise MatchingError('Invoice number is required.')
    if invoice_date is None:
        raise MatchingError('Invoice date is required.')
    if po.status in (PurchaseOrder.Status.DRAFT, PurchaseOrder.Status.CANCELLED):
        raise MatchingError(f'PO-{po.pk} is {po.get_status_display()}; it cannot be invoiced.')
    if Invoice.objects.filter(
        po__supplier=po.supplier, invoice_number__iexact=invoice_number
    ).exists():
        raise MatchingError(
            f'Invoice {invoice_number} has already been recorded for {po.supplier}. '
            'Paying the same invoice twice is blocked.'
        )

    po_lines = {line.pk: line for line in po.lines.select_related('item')}
    billed = {}
    for line_id, (qty, price) in lines.items():
        if not qty:
            continue
        if line_id not in po_lines:
            raise MatchingError('One of the lines does not belong to this purchase order.')
        if qty < 0 or price is None or price < 0:
            raise MatchingError('Billed quantities and prices cannot be negative.')
        billed[po_lines[line_id]] = (qty, price)
    if not billed:
        raise MatchingError('Enter a billed quantity for at least one line.')

    invoice = Invoice.objects.create(
        po=po,
        invoice_number=invoice_number,
        invoice_date=invoice_date,
        recorded_by=user,
    )
    for line, (qty, price) in billed.items():
        InvoiceLine.objects.create(
            invoice=invoice,
            po_line=line,
            quantity_billed=qty,
            unit_price_billed=price,
        )
    _audit(user, 'CREATE', 'Invoice', invoice, ip)
    match_invoice(invoice)
    return invoice


def compare_invoice(invoice):
    """Compare an invoice with its PO and the goods received.

    Returns one row per invoice line, each with the ordered / received / billed
    figures and any issues. Rules, per line:
      * billed more than was ordered -> discrepancy
      * billed (plus earlier live invoices) more than was received -> discrepancy
      * billed unit price differs from the PO price -> discrepancy
    Billing less than was received is fine (the rest can be invoiced later).
    """
    earlier = InvoiceLine.objects.filter(
        po_line__po=invoice.po,
        invoice__id__lt=invoice.id,
    ).exclude(invoice__status=Invoice.Status.REJECTED)

    rows = []
    for il in invoice.lines.select_related('po_line__item'):
        pl = il.po_line
        received = received_qty(pl)
        already = earlier.filter(po_line=pl).aggregate(t=Sum('quantity_billed'))['t'] or 0

        issues = []
        if il.quantity_billed > pl.quantity_ordered:
            issues.append(
                f'Billed {il.quantity_billed} but only {pl.quantity_ordered} were ordered.'
            )
        elif already + il.quantity_billed > received:
            if already:
                issues.append(
                    f'Billed {already + il.quantity_billed} in total (with earlier invoices) '
                    f'but only {received} received.'
                )
            else:
                issues.append(f'Billed {il.quantity_billed} but only {received} received.')
        if il.unit_price_billed != pl.unit_price:
            issues.append(
                f'Unit price {il.unit_price_billed} differs from the PO price '
                f'{pl.unit_price}.'
            )

        rows.append({
            'item': pl.item,
            'ordered_qty': pl.quantity_ordered,
            'ordered_price': pl.unit_price,
            'received_qty': received,
            'already_billed': already,
            'billed_qty': il.quantity_billed,
            'billed_price': il.unit_price_billed,
            'issues': issues,
            'ok': not issues,
        })
    return rows


@transaction.atomic
def match_invoice(invoice):
    """(Re)run the match and store the result on the invoice.

    Only invoices that are still open (not approved or rejected) can be matched.
    Notifies procurement/management the first time an invoice lands in Discrepancy.
    """
    # Trust the database, not a possibly stale in-memory copy, for "is it already closed?".
    invoice.status = Invoice.objects.select_for_update().get(pk=invoice.pk).status
    if invoice.status in (Invoice.Status.APPROVED, Invoice.Status.REJECTED):
        raise MatchingError(f'This invoice is already {invoice.get_status_display().lower()}.')

    rows = compare_invoice(invoice)
    problems = [
        f'{row["item"].item_name}: {issue}' for row in rows for issue in row['issues']
    ]
    previous = invoice.status

    invoice.status = Invoice.Status.DISCREPANCY if problems else Invoice.Status.MATCHED
    invoice.match_summary = '\n'.join(problems)
    invoice.save(update_fields=['status', 'match_summary'])

    if invoice.status == Invoice.Status.MATCHED and previous != Invoice.Status.MATCHED:
        approvers = (
            User.objects.filter(role__in=APPROVER_ROLES, is_active=True)
            .exclude(pk=invoice.recorded_by_id)
        )
        notify_many(
            approvers,
            f'Invoice {invoice.invoice_number} for PO-{invoice.po_id} matches and '
            'is waiting for your approval.',
            level='INFO',
            link=f'/invoices/{invoice.pk}/',
        )

    if invoice.status == Invoice.Status.DISCREPANCY and previous != Invoice.Status.DISCREPANCY:
        recipients = User.objects.filter(role__in=MATCH_ALERT_ROLES, is_active=True)
        notify_many(
            recipients,
            f'Invoice {invoice.invoice_number} for PO-{invoice.po_id} does not match '
            f'({len(problems)} issue{"s" if len(problems) != 1 else ""}).',
            level='WARNING',
            link=f'/invoices/{invoice.pk}/',
        )
    return rows


@transaction.atomic
def approve_invoice(invoice, user, ip=None):
    """Approve a matched invoice for payment (re-checks the match first)."""
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    allowed, reason = can_approve_invoice(user, invoice)
    if not allowed:
        raise MatchingError(reason)
    if invoice.status != Invoice.Status.MATCHED:
        raise MatchingError('Only an invoice that matches can be approved for payment.')

    problems = [issue for row in compare_invoice(invoice) for issue in row['issues']]
    if problems:
        match_invoice(invoice)
        raise MatchingError('This invoice no longer matches, so it was moved to Discrepancy.')

    invoice.status = Invoice.Status.APPROVED
    invoice.decided_by = user
    invoice.decided_at = timezone.now()
    invoice.save(update_fields=['status', 'decided_by', 'decided_at'])
    _audit(user, 'UPDATE', 'Invoice', invoice, ip)
    notify(
        invoice.recorded_by,
        f'Invoice {invoice.invoice_number} (PO-{invoice.po_id}) was approved for payment.',
        level='INFO',
        link=f'/invoices/{invoice.pk}/',
    )
    return invoice


@transaction.atomic
def reject_invoice(invoice, user, reason, ip=None):
    """Reject an open invoice; a reason is required so the supplier can be told why."""
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    reason = (reason or '').strip()
    if invoice.status in (Invoice.Status.APPROVED, Invoice.Status.REJECTED):
        raise MatchingError(f'This invoice is already {invoice.get_status_display().lower()}.')
    if len(reason) < 3:
        raise MatchingError('Give a reason for rejecting the invoice.')

    invoice.status = Invoice.Status.REJECTED
    invoice.decided_by = user
    invoice.decided_at = timezone.now()
    invoice.decision_note = reason[:255]
    invoice.save(update_fields=['status', 'decided_by', 'decided_at', 'decision_note'])
    _audit(user, 'UPDATE', 'Invoice', invoice, ip)
    notify(
        invoice.recorded_by,
        f'Invoice {invoice.invoice_number} (PO-{invoice.po_id}) was rejected: {reason}',
        level='WARNING',
        link=f'/invoices/{invoice.pk}/',
    )
    return invoice
