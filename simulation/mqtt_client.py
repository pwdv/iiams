"""Shared paho-mqtt connection helpers for the simulator and ingestion commands."""

import paho.mqtt.client as mqtt
from django.conf import settings


def get_mqtt_client(client_id):
    """Return a connected paho-mqtt client using MQTT_HOST/MQTT_PORT from settings."""
    client = mqtt.Client(
        client_id=client_id,
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
    )
    client.connect(settings.MQTT_HOST, settings.MQTT_PORT, keepalive=30)
    return client


def reading_topic(asset_id):
    """Topic a simulated/real IoT device publishes a sensor reading to."""
    return f'{settings.MQTT_TOPIC_PREFIX}/{asset_id}/reading'


def reading_topic_wildcard():
    """Topic pattern the backend ingestion service subscribes to (all assets)."""
    return f'{settings.MQTT_TOPIC_PREFIX}/+/reading'
