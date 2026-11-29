"""Train the Isolation Forest using historical MQTT readings below thresholds."""

from django.core.management.base import BaseCommand, CommandError

from simulation.anomaly_detection import InsufficientTrainingData, train_anomaly_model
from simulation.models import SensorReading


class Command(BaseCommand):
    help = 'Train the sensor Isolation Forest from historical, threshold-normal MQTT readings.'

    def handle(self, *args, **options):
        readings = SensorReading.objects.filter(
            source=SensorReading.Source.MQTT,
            is_anomaly=False,
        ).values_list('temperature', 'vibration')

        try:
            sample_count = train_anomaly_model(readings.iterator())
        except InsufficientTrainingData as exc:
            raise CommandError(str(exc)) from exc
        except ImportError as exc:
            raise CommandError(
                'Install the project requirements before training the AI model.'
            ) from exc
        except (OSError, ValueError) as exc:
            raise CommandError(f'Could not train the AI model: {exc}') from exc

        self.stdout.write(self.style.SUCCESS(
            f'Trained Isolation Forest with {sample_count} readings. '
            f'Model saved to {self._model_path()}.'
        ))

    @staticmethod
    def _model_path():
        from django.conf import settings

        return settings.AI_ANOMALY_MODEL_PATH
