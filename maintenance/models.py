"""Maintenance work orders and the parts consumed on them."""

from django.conf import settings
from django.db import models

from assets.models import Asset
from inventory.models import Inventory


class MaintenanceRequest(models.Model):
    """A maintenance work order for a single asset."""

    class MaintenanceType(models.TextChoices):
        PREVENTIVE = "PREVENTIVE", "Preventive"
        CORRECTIVE = "CORRECTIVE", "Corrective"

    class Priority(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"
        CRITICAL = "CRITICAL", "Critical"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        ON_HOLD = "ON_HOLD", "On Hold"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    asset = models.ForeignKey(
        Asset,
        on_delete=models.CASCADE,
        related_name="maintenance_requests",
    )

    maintenance_type = models.CharField(
        max_length=20,
        choices=MaintenanceType.choices,
        default=MaintenanceType.CORRECTIVE,
    )
    priority = models.CharField(
        max_length=20,
        choices=Priority.choices,
        default=Priority.MEDIUM,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
    )

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    technician = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="maintenance_assignments",
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="maintenance_requests_created",
    )

    scheduled_date = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    resolution_notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=['status', 'created_at']),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(status__in=['IN_PROGRESS', 'COMPLETED'], started_at__isnull=False)
                    | ~models.Q(status__in=['IN_PROGRESS', 'COMPLETED'])
                ),
                name='maint_started_required',
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status='COMPLETED', completed_at__isnull=False)
                    | ~models.Q(status='COMPLETED')
                ),
                name='maint_completed_required',
            ),
            models.CheckConstraint(
                condition=models.Q(cost__gte=0),
                name='maint_cost_nonnegative',
            ),
            models.CheckConstraint(
                condition=models.Q(
                    status__in=[
                        'OPEN',
                        'IN_PROGRESS',
                        'ON_HOLD',
                        'COMPLETED',
                        'CANCELLED',
                    ]
                ),
                name='maint_status_valid',
            ),
            models.CheckConstraint(
                condition=models.Q(priority__in=['LOW', 'MEDIUM', 'HIGH', 'CRITICAL']),
                name='maint_priority_valid',
            ),
            models.CheckConstraint(
                condition=models.Q(maintenance_type__in=['PREVENTIVE', 'CORRECTIVE']),
                name='maint_type_valid',
            ),
        ]

    def __str__(self):
        return f"{self.title} - {self.asset}"


class MaintenancePart(models.Model):
    """A stock item consumed while working on a maintenance request."""

    maintenance = models.ForeignKey(
        MaintenanceRequest,
        on_delete=models.CASCADE,
        related_name="parts_used",
    )
    item = models.ForeignKey(
        Inventory,
        on_delete=models.PROTECT,
        related_name="maintenance_usage",
    )
    quantity = models.PositiveIntegerField()
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    notes = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(unit_cost__gte=0),
                name='part_cost_nonnegative',
            ),
        ]

    def __str__(self):
        return f"{self.item} x {self.quantity}"

    @property
    def total_cost(self):
        return self.quantity * self.unit_cost