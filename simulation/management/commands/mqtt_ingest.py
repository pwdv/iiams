import json

from django.conf import settings
from django.core.management.base import BaseCommand

from assets.models import Asset
from simulation.engine import ingest_sensor_reading
from simulation.models import MqttPipelineStatus
from simulation.mqtt_client import get_mqtt_client, reading_topic_wildcard


class Command(BaseCommand):
    """Consume MQTT sensor messages and persist them as readings."""

    help = (
        'Backend IoT ingestion service: subscribes to the sensor-reading MQTT '
        'topic, and for every message received, stores it as a SensorReading '
        'and opens a maintenance alert if it is anomalous. This is the only '
        'part of the pipeline allowed to write sensor data to the database — '
        'run it alongside simulate_iot (or a real device/gateway publishing '
        'to the same broker).'
    )

    def handle(self, *args, **options):
        def on_connect(client, userdata, flags, reason_code, properties=None):
            topic = reading_topic_wildcard()
            client.subscribe(topic, qos=1)
            self.stdout.write(self.style.SUCCESS(f'mqtt_ingest connected, subscribed to {topic}'))

        def on_message(client, userdata, msg):
            # Record a heartbeat for every message seen, even malformed ones —
            # this reflects the broker connection being alive, not just
            # successful ingestion, so the UI's "connected" indicator is
            # accurate even if a device sends bad data.
            MqttPipelineStatus.record_message()

            try:
                payload = json.loads(msg.payload.decode('utf-8'))
                asset = Asset.objects.get(pk=payload['asset_id'])
                reading, work_order = ingest_sensor_reading(
                    asset,
                    float(payload['temperature']),
                    float(payload['vibration']),
                )
                reading.source_topic = msg.topic
                reading.save(update_fields=['source_topic'])
            except Asset.DoesNotExist:
                self.stderr.write(
                    self.style.WARNING(
                        f'Unknown asset in message on {msg.topic}: {msg.payload!r}'
                    )
                )
                return
            except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
                self.stderr.write(
                    self.style.ERROR(f'Malformed message on {msg.topic}: {exc}')
                )
                return

            line = f'stored reading for {asset.name} (id={asset.pk}) [{msg.topic}]'
            if work_order:
                line += f' -> ANOMALY, opened work order #{work_order.pk}'
            self.stdout.write(line)

        client = get_mqtt_client('iiams-mqtt-ingest')
        client.on_connect = on_connect
        client.on_message = on_message

        self.stdout.write(
            self.style.SUCCESS(
                f'mqtt_ingest starting, connecting to {settings.MQTT_HOST}:{settings.MQTT_PORT} ...'
            )
        )
        try:
            client.loop_forever()
        except KeyboardInterrupt:
            self.stdout.write(self.style.WARNING('mqtt_ingest stopped.'))
        finally:
            client.disconnect()
