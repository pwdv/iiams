"""API serializers for simulation models."""

from rest_framework import serializers

from .models import SensorReading


class SensorReadingSerializer(serializers.ModelSerializer):
    """API serializer for sensor readings, including the asset name."""

    asset_name = serializers.CharField(source='asset.name', read_only=True)

    class Meta:
        model = SensorReading
        fields = '__all__'
