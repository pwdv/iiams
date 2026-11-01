from django.test import TestCase
from django.urls import reverse

from assets.models import Asset, AssetEvent, Category
from users.models import AuditLog, Notification, User


class AssetWorkflowTests(TestCase):
    """Asset tagging, assignment history, and role-based restrictions."""

    def setUp(self):
        self.warehouse = User.objects.create_user('warehouse', password='pw', role='WAREHOUSE')
        self.auditor = User.objects.create_user('auditor', password='pw', role='AUDITOR')
        self.employee = User.objects.create_user('employee', password='pw', role='TECHNICIAN')
        self.category = Category.objects.create(name='IT')
        self.asset = Asset.objects.create(
            name='Laptop', serial_number='LAP-001', category=self.category,
        )

    def test_new_asset_gets_a_tag_code(self):
        self.assertEqual(self.asset.tag_code, f'IIAMS-AST-{self.asset.pk:06d}')

    def test_assignment_records_history_audit_and_notification(self):
        self.client.login(username='warehouse', password='pw')

        response = self.client.post(reverse('asset_assign', args=[self.asset.pk]), {
            'assigned_user': self.employee.pk,
            'note': 'Issued for field work',
        })

        self.assertRedirects(response, reverse('asset_detail', args=[self.asset.pk]))
        self.asset.refresh_from_db()
        self.assertEqual(self.asset.assigned_user, self.employee)
        event = AssetEvent.objects.get(asset=self.asset)
        self.assertEqual(event.event_type, AssetEvent.EventType.ASSIGNED)
        self.assertEqual(event.actor, self.warehouse)
        self.assertEqual(event.to_user, self.employee)
        self.assertEqual(event.note, 'Issued for field work')
        self.assertTrue(AuditLog.objects.filter(
            user=self.warehouse, action='UPDATE', table_affected='Asset',
            record_id=str(self.asset.pk),
        ).exists())
        self.assertTrue(Notification.objects.filter(
            user=self.employee, message__contains='Laptop has been assigned',
        ).exists())

    def test_read_only_role_cannot_assign_asset(self):
        self.client.login(username='auditor', password='pw')
        response = self.client.post(reverse('asset_assign', args=[self.asset.pk]), {
            'assigned_user': self.employee.pk,
        })

        self.assertEqual(response.status_code, 403)
        self.asset.refresh_from_db()
        self.assertIsNone(self.asset.assigned_user)
        self.assertFalse(AssetEvent.objects.filter(asset=self.asset).exists())
