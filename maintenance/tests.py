from django.test import TestCase
from django.urls import reverse

from assets.models import Asset, Category
from inventory.models import Inventory
from maintenance.models import MaintenancePart, MaintenanceRequest
from simulation.models import InventoryTransaction
from users.models import User


class MaintenancePartsTests(TestCase):
    """Part consumption, stock checks, and role restrictions."""

    def setUp(self):
        self.technician = User.objects.create_user('tech', password='pw', role='TECHNICIAN')
        self.auditor = User.objects.create_user('auditor', password='pw', role='AUDITOR')
        category = Category.objects.create(name='Equipment')
        self.asset = Asset.objects.create(name='Pump', serial_number='P-001', category=category)
        self.item = Inventory.objects.create(
            item_name='Seal', category=category, sku='SEAL-001', quantity_on_hand=3,
        )
        self.work = MaintenanceRequest.objects.create(asset=self.asset, title='Repair pump')

    def test_recording_part_consumes_stock_and_writes_movement(self):
        self.client.login(username='tech', password='pw')

        response = self.client.post(reverse('maintenance_detail', args=[self.work.pk]), {
            'item': self.item.pk, 'quantity': '2', 'unit_cost': '8.50', 'notes': 'Replaced seal',
        })

        self.assertRedirects(response, reverse('maintenance_detail', args=[self.work.pk]))
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity_on_hand, 1)
        part = MaintenancePart.objects.get(maintenance=self.work)
        self.assertEqual(part.total_cost, 17)
        movement = InventoryTransaction.objects.get(item=self.item)
        self.assertEqual(movement.movement, InventoryTransaction.Movement.OUTBOUND)
        self.assertEqual(movement.quantity, 2)
        self.assertEqual(movement.reference, f'Used on WO-{self.work.pk}')

    def test_part_quantity_cannot_exceed_available_stock(self):
        self.client.login(username='tech', password='pw')

        response = self.client.post(reverse('maintenance_detail', args=[self.work.pk]), {
            'item': self.item.pk, 'quantity': '4', 'unit_cost': '8.50',
        })

        self.assertContains(response, 'Only 3 units of Seal are currently available.')
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity_on_hand, 3)
        self.assertFalse(MaintenancePart.objects.exists())
        self.assertFalse(InventoryTransaction.objects.exists())

    def test_read_only_role_cannot_record_part(self):
        self.client.login(username='auditor', password='pw')

        response = self.client.post(reverse('maintenance_detail', args=[self.work.pk]), {
            'item': self.item.pk, 'quantity': '1', 'unit_cost': '8.50',
        })

        self.assertEqual(response.status_code, 403)
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity_on_hand, 3)
