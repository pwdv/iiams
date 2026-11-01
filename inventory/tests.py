from django.test import TestCase
from django.urls import reverse

from assets.models import Category
from inventory.models import Inventory
from simulation.models import InventoryTransaction
from users.models import AuditLog, Notification, User


class InventoryMovementTests(TestCase):
    """Stock receiving, issuing, reorder alerts, and role restrictions."""

    def setUp(self):
        self.warehouse = User.objects.create_user('warehouse', password='pw', role='WAREHOUSE')
        self.auditor = User.objects.create_user('auditor', password='pw', role='AUDITOR')
        self.manager = User.objects.create_user('manager', password='pw', role='MANAGER')
        category = Category.objects.create(name='Parts')
        self.item = Inventory.objects.create(
            item_name='Filter', category=category, sku='FLT-001',
            quantity_on_hand=12, reorder_level=5,
        )

    def test_receiving_stock_records_movement_and_audit(self):
        self.client.login(username='warehouse', password='pw')

        response = self.client.post(reverse('inventory_receive', args=[self.item.pk]), {
            'quantity': '4', 'reference': 'GRN-101', 'department': '',
        })

        self.assertRedirects(response, reverse('inventory_detail', args=[self.item.pk]))
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity_on_hand, 16)
        movement = InventoryTransaction.objects.get(item=self.item)
        self.assertEqual(movement.movement, InventoryTransaction.Movement.INBOUND)
        self.assertEqual(movement.quantity, 4)
        self.assertEqual(movement.reference, 'GRN-101')
        self.assertTrue(AuditLog.objects.filter(
            user=self.warehouse, table_affected='Inventory', record_id=str(self.item.pk),
        ).exists())

    def test_issue_cannot_reduce_stock_below_zero(self):
        self.client.login(username='warehouse', password='pw')

        response = self.client.post(reverse('inventory_issue', args=[self.item.pk]), {
            'quantity': '13', 'reference': 'ISS-101', 'department': 'Maintenance',
        })

        self.assertContains(response, 'Only 12 units are currently available.')
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity_on_hand, 12)
        self.assertFalse(InventoryTransaction.objects.filter(item=self.item).exists())

    def test_issue_crossing_reorder_level_notifies_relevant_roles(self):
        self.client.login(username='warehouse', password='pw')

        response = self.client.post(reverse('inventory_issue', args=[self.item.pk]), {
            'quantity': '8', 'reference': 'ISS-102', 'department': 'Maintenance',
        })

        self.assertRedirects(response, reverse('inventory_detail', args=[self.item.pk]))
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity_on_hand, 4)
        self.assertTrue(Notification.objects.filter(user=self.manager, level='WARNING').exists())

    def test_read_only_role_cannot_receive_or_issue_stock(self):
        self.client.login(username='auditor', password='pw')

        receive = self.client.post(reverse('inventory_receive', args=[self.item.pk]), {
            'quantity': '2', 'reference': 'GRN-102',
        })
        issue = self.client.post(reverse('inventory_issue', args=[self.item.pk]), {
            'quantity': '2', 'reference': 'ISS-103', 'department': 'IT',
        })

        self.assertEqual(receive.status_code, 403)
        self.assertEqual(issue.status_code, 403)
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity_on_hand, 12)
        self.assertFalse(InventoryTransaction.objects.filter(item=self.item).exists())
