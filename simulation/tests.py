"""Tests for sensor-driven automatic maintenance work orders."""

import json
import logging
import random
from importlib.util import find_spec
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import patch

from django.test import TestCase, override_settings

from assets.models import Asset, Category
from maintenance.models import MaintenanceRequest
from users.models import AuditLog, Notification, User

from .anomaly_detection import (
    InsufficientTrainingData,
    _clear_model_cache,
    predict_anomaly,
    train_anomaly_model,
)
from .engine import ingest_sensor_reading
from .models import MqttPipelineStatus, SensorReading
from .serializers import SensorReadingSerializer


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

    @patch('simulation.engine.predict_anomaly', return_value=True)
    def test_ai_flag_is_stored_separately_and_does_not_open_a_work_order(self, _predict):
        reading, work = ingest_sensor_reading(self.asset, 50.0, 2.0)

        self.assertFalse(reading.is_anomaly)
        self.assertTrue(reading.ai_is_anomaly)
        self.assertIsNone(work)
        self.assertFalse(MaintenanceRequest.objects.filter(asset=self.asset).exists())

    def test_invalid_non_finite_readings_are_rejected(self):
        with self.assertRaises(ValueError):
            ingest_sensor_reading(self.asset, float('nan'), 2.0)

    @patch('simulation.anomaly_detection._load_model')
    def test_prediction_failure_does_not_prevent_reading_storage(self, load_model):
        class BrokenModel:
            def predict(self, _values):
                raise RuntimeError('model is unreadable')

        load_model.return_value = BrokenModel()
        with self.assertLogs('simulation.anomaly_detection', level=logging.ERROR):
            reading, work = ingest_sensor_reading(self.asset, 50.0, 2.0)

        self.assertIsNone(reading.ai_is_anomaly)
        self.assertIsNone(work)
        self.assertTrue(SensorReading.objects.filter(pk=reading.pk).exists())

    def test_mqtt_command_stores_both_results_without_live_broker(self):
        from simulation.management.commands.mqtt_ingest import Command

        class FakeMqttClient:
            def loop_forever(inner_self):
                inner_self.on_message(
                    inner_self,
                    None,
                    SimpleNamespace(
                        payload=json.dumps({
                            'asset_id': self.asset.pk,
                            'temperature': 50.0,
                            'vibration': 2.0,
                        }).encode(),
                        topic=f'iiams/sensors/{self.asset.pk}/reading',
                    ),
                )

            def disconnect(inner_self):
                pass

        client = FakeMqttClient()
        with patch(
            'simulation.management.commands.mqtt_ingest.get_mqtt_client',
            return_value=client,
        ), patch('simulation.engine.predict_anomaly', return_value=True):
            Command().handle()

        reading = SensorReading.objects.get(asset=self.asset)
        self.assertFalse(reading.is_anomaly)
        self.assertTrue(reading.ai_is_anomaly)
        self.assertEqual(reading.source_topic, f'iiams/sensors/{self.asset.pk}/reading')
        self.assertTrue(SensorReadingSerializer(reading).data['ai_is_anomaly'])
        self.assertEqual(MqttPipelineStatus.current().message_count, 1)
        self.assertFalse(MaintenanceRequest.objects.filter(asset=self.asset).exists())


class IsolationForestServiceTests(TestCase):
    def tearDown(self):
        _clear_model_cache()

    @patch('simulation.anomaly_detection._load_model')
    def test_normal_and_anomalous_predictions_are_returned(self, load_model):
        class SimpleModel:
            def predict(self, rows):
                return [-1 if rows[0][0] > 80 else 1]

        load_model.return_value = SimpleModel()
        self.assertFalse(predict_anomaly(50.0, 2.0))
        self.assertTrue(predict_anomaly(90.0, 2.0))

    @patch('django.conf.settings.AI_ANOMALY_MIN_TRAINING_SAMPLES', 50)
    def test_training_rejects_insufficient_or_invalid_data(self):
        with self.assertRaises(InsufficientTrainingData):
            train_anomaly_model([(float('nan'), 2.0)] * 60)

    @patch('simulation.anomaly_detection._load_model', return_value=None)
    def test_prediction_is_unavailable_without_a_trained_model(self, _load_model):
        self.assertIsNone(predict_anomaly(50.0, 2.0))

    @skipUnless(find_spec('sklearn') and find_spec('joblib'), 'ML dependencies are not installed')
    def test_training_persists_a_model_that_scores_new_readings(self):
        # Varied readings (not a few repeated points) so the forest has a real
        # distribution to learn; fixed seed keeps the test repeatable.
        generator = random.Random(42)
        readings = [
            (round(generator.gauss(48, 8), 1), round(max(0.15, generator.gauss(2.8, 1.2)), 2))
            for _ in range(300)
        ]
        with TemporaryDirectory() as directory:
            with override_settings(
                AI_ANOMALY_MODEL_PATH=f'{directory}/sensor_model.joblib',
                AI_ANOMALY_MIN_TRAINING_SAMPLES=50,
                AI_ANOMALY_CONTAMINATION=0.03,
            ):
                self.assertEqual(train_anomaly_model(readings), 300)
                self.assertFalse(predict_anomaly(48.0, 2.8))
                self.assertTrue(predict_anomaly(500.0, 50.0))
