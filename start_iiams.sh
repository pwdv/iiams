#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
python manage.py migrate
if python manage.py shell -c 'from django.conf import settings; raise SystemExit(0 if settings.SEED_DEMO_DATA else 1)'; then
  python manage.py seed_demo
  python manage.py seed_users
fi
trap 'kill 0' EXIT
python manage.py simulate_live --interval 3 &
# IoT pipeline: requires an MQTT broker reachable at MQTT_HOST:MQTT_PORT
# (see .env). Locally that usually means `mosquitto` running on this
# machine; via Docker Compose the "mqtt" service provides it automatically.
python manage.py mqtt_ingest &
python manage.py simulate_iot --interval 4 &
python manage.py runserver 127.0.0.1:8000
