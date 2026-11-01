import json
import random
import time

from django.core.management.base import BaseCommand
from django.utils import timezone

from assets.models import Asset
from simulation.mqtt_client import get_mqtt_client, reading_topic


class Command(BaseCommand):
    """Publish simulated sensor readings to MQTT."""

    help = (
        'Simulate one or more physical IoT sensor devices: periodically measure '
        'temperature/vibration for random assets and PUBLISH the reading over MQTT. '
        'This command never touches the database directly — it plays the role of '
        'the physical device, not the backend. Run mqtt_ingest alongside it to '
        'actually consume and store the readings.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--interval',
            type=float,
            default=4.0,
            help='Seconds between publish cycles.',
        )
        parser.add_argument(
            '--once',
            action='store_true',
            help='Publish a single cycle and exit.',
        )

    def handle(self, *args, **options):
        interval = max(0.5, options['interval'])
        client_id = f'iiams-iot-device-{random.randint(1000, 9999)}'
        client = get_mqtt_client(client_id)
        client.loop_start()

        self.stdout.write(
            self.style.SUCCESS(
                f'Simulated IoT device started (client_id={client_id}, every {interval:g}s). '
                'Press Ctrl+C to stop.'
            )
        )
        try:
            while True:
                assets = list(
                    Asset.objects.filter(
                        status__in=[Asset.Status.ACTIVE, Asset.Status.MAINTENANCE]
                    )
                )
                if not assets:
                    self.stdout.write('No active assets to measure yet.')
                else:
                    sample = random.sample(assets, min(len(assets), random.randint(1, 2)))
                    for asset in sample:
                        temperature = round(random.gauss(48, 8), 1)
                        vibration = round(max(0.15, random.gauss(2.8, 1.2)), 2)
                        # Rare spikes so the anomaly-detection path gets exercised.
                        if random.random() < 0.045:
                            temperature = round(random.uniform(81, 94), 1)
                        if random.random() < 0.035:
                            vibration = round(random.uniform(7.7, 10.5), 2)

                        payload = json.dumps({
                            'asset_id': asset.pk,
                            'temperature': temperature,
                            'vibration': vibration,
                            'measured_at': timezone.now().isoformat(),
                        })
                        topic = reading_topic(asset.pk)
                        client.publish(topic, payload, qos=1)
                        self.stdout.write(
                            f"[{time.strftime('%H:%M:%S')}] published -> {topic}: "
                            f"temp={temperature}C vibration={vibration}mm/s"
                        )
                if options['once']:
                    break
                time.sleep(interval)
        except KeyboardInterrupt:
            self.stdout.write(self.style.WARNING('Simulated IoT device stopped.'))
        finally:
            client.loop_stop()
            client.disconnect()
