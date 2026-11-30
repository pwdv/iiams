
"""Shared Paho MQTT connection helpers."""

import paho.mqtt.client as mqtt
from django.conf import settings


def get_mqtt_client(client_id):
    """Return an authenticated MQTT client with optional TLS."""
    client = mqtt.Client(
        client_id=client_id,
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
    )

    if settings.MQTT_USERNAME:
        client.username_pw_set(
            settings.MQTT_USERNAME,
            settings.MQTT_PASSWORD,
        )

    if settings.MQTT_USE_TLS:
        client.tls_set()

    client.connect(
        settings.MQTT_HOST,
        settings.MQTT_PORT,
        keepalive=30,
    )

    return client


def reading_topic(asset_id):
    return f'{settings.MQTT_TOPIC_PREFIX}/{asset_id}/reading'


def reading_topic_wildcard():
    return f'{settings.MQTT_TOPIC_PREFIX}/+/reading'

