"""Admin registration for simulation models."""

from django.contrib import admin

from .models import SensorReading


@admin.register(SensorReading)
class SensorReadingAdmin(admin.ModelAdmin):
    """Read-only admin view for sensor readings."""

    list_display = ('asset', 'temperature', 'vibration', 'is_anomaly', 'ai_is_anomaly', 'timestamp')
    list_filter = ('is_anomaly', 'ai_is_anomaly', 'asset')
    readonly_fields = [f.name for f in SensorReading._meta.fields]

    def has_add_permission(self, request):
        """Readings come from ingestion, so they cannot be added by hand."""
        return False
