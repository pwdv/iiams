"""User, department, audit-log and notification models."""

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower


class Department(models.Model):
    """Organizational unit that groups employees under an optional manager."""

    dept_name = models.CharField(max_length=100, unique=True)
    location = models.CharField(max_length=100, blank=True)
    manager = models.ForeignKey(
        'users.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='managed_departments',
    )

    def __str__(self):
        return self.dept_name


class User(AbstractUser):
    """Represents user and role management with role-based access control."""

    class Role(models.TextChoices):
        ADMIN = 'ADMIN', 'System Admin'
        MANAGER = 'MANAGER', 'Manager'
        WAREHOUSE = 'WAREHOUSE', 'Warehouse Staff'
        PROCUREMENT = 'PROCUREMENT', 'Procurement'
        TECHNICIAN = 'TECHNICIAN', 'Technician'
        AUDITOR = 'AUDITOR', 'Auditor'

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.WAREHOUSE)
    department = models.ForeignKey(
        Department,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='employees',
    )

    def __str__(self):
        return f"{self.get_full_name() or self.username} ({self.get_role_display()})"

    class Meta(AbstractUser.Meta):
        abstract = False
        constraints = [
            models.UniqueConstraint(
                Lower('email'),
                condition=~models.Q(email=''),
                name='uniq_user_email_ci_nonempty',
            ),
            models.CheckConstraint(
                condition=models.Q(
                    role__in=[
                        'ADMIN',
                        'MANAGER',
                        'WAREHOUSE',
                        'PROCUREMENT',
                        'TECHNICIAN',
                        'AUDITOR',
                    ]
                ),
                name='user_role_valid',
            ),
        ]


class AuditLog(models.Model):
    """Audit records for sensitive operations."""

    ACTION_CHOICES = [
        ('CREATE', 'Create'),
        ('UPDATE', 'Update'),
        ('DELETE', 'Delete'),
    ]

    user = models.ForeignKey(
        User,
        null=True,
        on_delete=models.SET_NULL,
        related_name='audit_logs',
    )
    action = models.CharField(max_length=20, choices=ACTION_CHOICES)
    table_affected = models.CharField(max_length=50)
    record_id = models.CharField(max_length=50, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ['-timestamp']
        indexes = [
            models.Index(fields=['-timestamp']),
        ]

    def __str__(self):
        return (
            f"[{self.timestamp:%Y-%m-%d %H:%M}] {self.user} - "
            f"{self.action} on {self.table_affected}"
        )


class Notification(models.Model):
    """An in-app notification delivered to one user (the bell icon in the navbar)."""

    class Level(models.TextChoices):
        INFO = 'INFO', 'Info'
        WARNING = 'WARNING', 'Warning'
        CRITICAL = 'CRITICAL', 'Critical'

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    message = models.CharField(max_length=255)
    level = models.CharField(max_length=10, choices=Level.choices, default=Level.INFO)
    link = models.CharField(
        max_length=255,
        blank=True,
        help_text='Relative URL to open when clicked.',
    )
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'is_read', 'created_at']),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(level__in=['INFO', 'WARNING', 'CRITICAL']),
                name='notification_level_valid',
            ),
        ]

    def __str__(self):
        return f'{self.user}: {self.message}'
