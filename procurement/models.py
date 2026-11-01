"""Procurement models for suppliers, purchase orders, receipts and invoices."""

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Sum
from django.db.models.functions import Lower


class Supplier(models.Model):
    """A vendor that supplies inventory items and can receive purchase orders."""

    name = models.CharField(max_length=150, unique=True)
    contact_person = models.CharField(max_length=100, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    performance_score = models.FloatField(default=0)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(performance_score__gte=0, performance_score__lte=100),
                name='supplier_score_0_100',
            ),
        ]

    def __str__(self):
        return self.name


class PurchaseOrder(models.Model):
    """A purchase order sent to a supplier, made up of one or more lines."""

    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Draft'
        SENT = 'SENT', 'Sent'
        PARTIALLY_DELIVERED = 'PARTIALLY_DELIVERED', 'Partially Delivered'
        DELIVERED = 'DELIVERED', 'Delivered'
        CANCELLED = 'CANCELLED', 'Cancelled'

    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, related_name='purchase_orders'
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name='purchase_orders',
    )
    order_date = models.DateField(auto_now_add=True)
    expected_delivery = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=25, choices=Status.choices, default=Status.DRAFT)
    total_value = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    class Meta:
        indexes = [
            models.Index(fields=['status']),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(total_value__gte=0),
                name='po_total_nonnegative',
            ),
            models.CheckConstraint(
                condition=models.Q(
                    status__in=['DRAFT', 'SENT', 'PARTIALLY_DELIVERED', 'DELIVERED', 'CANCELLED']
                ),
                name='po_status_valid',
            ),
        ]

    def __str__(self):
        return f"PO-{self.id} ({self.get_status_display()})"

    @property
    def lines_total(self):
        """Sum of quantity x unit price over this order's lines (0 if it has none)."""
        total = self.lines.aggregate(t=Sum(F('quantity_ordered') * F('unit_price')))['t']
        return total or 0


class PurchaseOrderLine(models.Model):
    """One ordered item and its agreed quantity and unit price."""

    po = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name='lines')
    item = models.ForeignKey(
        'inventory.Inventory', on_delete=models.PROTECT, related_name='po_lines'
    )
    quantity_ordered = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    unit_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )

    class Meta:
        ordering = ['id']
        unique_together = [('po', 'item')]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity_ordered__gte=1),
                name='poline_qty_min_1',
            ),
            models.CheckConstraint(
                condition=models.Q(unit_price__gte=0.01),
                name='poline_price_min_001',
            ),
        ]

    @property
    def line_total(self):
        return self.quantity_ordered * self.unit_price

    def __str__(self):
        return f"PO-{self.po_id}: {self.quantity_ordered} x {self.item.item_name}"


class GoodsReceipt(models.Model):
    """A delivery received against a purchase order (one PO can have several)."""

    po = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name='receipts')
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name='goods_receipts',
    )
    received_at = models.DateTimeField(auto_now_add=True)
    delivery_note = models.CharField(
        max_length=80,
        blank=True,
        help_text="Supplier's delivery note / packing slip number.",
    )

    class Meta:
        ordering = ['-received_at', '-id']

    def __str__(self):
        return f"GRN-{self.pk} for PO-{self.po_id}"


class GoodsReceiptLine(models.Model):
    """One received quantity against a purchase-order line."""

    receipt = models.ForeignKey(GoodsReceipt, on_delete=models.CASCADE, related_name='lines')
    po_line = models.ForeignKey(
        PurchaseOrderLine, on_delete=models.PROTECT, related_name='receipt_lines'
    )
    quantity_received = models.PositiveIntegerField(validators=[MinValueValidator(1)])

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity_received__gte=1),
                name='grline_qty_min_1',
            ),
        ]

    def __str__(self):
        return f"{self.quantity_received} x {self.po_line.item.item_name}"


class Invoice(models.Model):
    """A supplier invoice matched against its PO and goods receipts."""

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending match'
        MATCHED = 'MATCHED', 'Matched'
        DISCREPANCY = 'DISCREPANCY', 'Discrepancy'
        APPROVED = 'APPROVED', 'Approved for payment'
        REJECTED = 'REJECTED', 'Rejected'

    po = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name='invoices')
    invoice_number = models.CharField(max_length=60)
    invoice_date = models.DateField()
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name='recorded_invoices',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.PENDING)
    match_summary = models.TextField(
        blank=True, help_text='What did not match, one line per problem.'
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='decided_invoices',
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['-id']
        indexes = [
            models.Index(fields=['status']),
        ]
        constraints = [
            models.UniqueConstraint(
                Lower('invoice_number'),
                'po',
                name='uniq_invoice_number_per_po_ci',
            ),
            models.CheckConstraint(
                condition=models.Q(
                    status__in=['PENDING', 'MATCHED', 'DISCREPANCY', 'APPROVED', 'REJECTED']
                ),
                name='invoice_status_valid',
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        status__in=['APPROVED', 'REJECTED'],
                        decided_by__isnull=False,
                        decided_at__isnull=False,
                    )
                    | ~models.Q(status__in=['APPROVED', 'REJECTED'])
                ),
                name='invoice_decision_actor',
            ),
        ]

    @property
    def total(self):
        total = self.lines.aggregate(t=Sum(F('quantity_billed') * F('unit_price_billed')))['t']
        return total or 0

    def __str__(self):
        return f"Invoice {self.invoice_number} (PO-{self.po_id}, {self.get_status_display()})"


class InvoiceLine(models.Model):
    """One billed quantity and price on an invoice."""

    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='lines')
    po_line = models.ForeignKey(
        PurchaseOrderLine, on_delete=models.PROTECT, related_name='invoice_lines'
    )
    quantity_billed = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    unit_price_billed = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )

    class Meta:
        unique_together = [('invoice', 'po_line')]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity_billed__gte=1),
                name='invline_qty_min_1',
            ),
            models.CheckConstraint(
                condition=models.Q(unit_price_billed__gte=0),
                name='invline_price_nonnegative',
            ),
        ]

    @property
    def line_total(self):
        return self.quantity_billed * self.unit_price_billed

    def __str__(self):
        return f"{self.quantity_billed} x {self.po_line.item.item_name} @ {self.unit_price_billed}"
