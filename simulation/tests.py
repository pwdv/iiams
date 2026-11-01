"""Tests for sensor-driven automatic maintenance work orders."""

from django.test import TestCase

from assets.models import Asset, Category
from maintenance.models import MaintenanceRequest
from users.models import AuditLog, Notification, User

from .engine import ingest_sensor_reading


class AutomaticWorkOrderTests(TestCase):
    """A sensor reading over the limit opens a work order created by the system."""

    def setUp(self):
        self.tech = User.objects.create_user('tech', password='x', role='TECHNICIAN')
        self.manager = User.objects.create_user('boss', password='x', role='MANAGER')
        self.bystander = User.objects.create_user('wh', password='x', role='WAREHOUSE')
        self.asset = Asset.objects.create(
            name='Server',
            serial_number='S-1',
            category=Category.objects.create(name='IT'),
        )

    def test_normal_reading_opens_nothing(self):
        reading, work = ingest_sensor_reading(self.asset, 50.0, 2.0)
        self.assertFalse(reading.is_anomaly)
        self.assertIsNone(work)

    def test_hot_reading_opens_a_critical_work_order_raised_by_the_system(self):
        _, work = ingest_sensor_reading(self.asset, 91.5, 2.0)
        self.assertEqual(work.priority, MaintenanceRequest.Priority.CRITICAL)
        # The technician is only the assignee.
        self.assertEqual(work.technician, self.tech)
        # Nobody "requested" it.
        self.assertIsNone(work.requested_by)
        log = AuditLog.objects.get(table_affected='MaintenanceRequest', record_id=str(work.pk))
        # The audit log says System.
        self.assertIsNone(log.user)
        self.asset.refresh_from_db()
        self.assertEqual(self.asset.status, Asset.Status.MAINTENANCE)

    def test_only_managers_and_the_assigned_technician_are_notified(self):
        ingest_sensor_reading(self.asset, 91.5, 2.0)
        self.assertTrue(Notification.objects.filter(user=self.manager, level='CRITICAL').exists())
        self.assertTrue(Notification.objects.filter(user=self.tech, level='CRITICAL').exists())
        self.assertFalse(Notification.objects.filter(user=self.bystander).exists())

    def test_no_second_work_order_while_one_is_open(self):
        ingest_sensor_reading(self.asset, 91.5, 2.0)
        _, second = ingest_sensor_reading(self.asset, 95.0, 9.0)
        self.assertIsNone(second)
        self.assertEqual(MaintenanceRequest.objects.filter(asset=self.asset).count(), 1)
