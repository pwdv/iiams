#!/usr/bin/env bash
set -e

echo "Waiting for PostgreSQL at ${DB_HOST:-db}:${DB_PORT:-5432}..."
python - <<'PY'
import os
import sys
import time

import psycopg2

host = os.environ.get("DB_HOST", "db")
port = os.environ.get("DB_PORT", "5432")
name = os.environ.get("DB_NAME", "iiams_db")
user = os.environ.get("DB_USER", "iiams_user")
password = os.environ.get("DB_PASSWORD", "iiams_pass")

for attempt in range(30):
    try:
        psycopg2.connect(dbname=name, user=user, password=password, host=host, port=port).close()
        print("PostgreSQL is up.")
        sys.exit(0)
    except Exception as exc:  # noqa: BLE001
        print(f"  ...not ready yet ({exc.__class__.__name__}), retrying ({attempt + 1}/30)")
        time.sleep(2)

print("PostgreSQL never became ready.", file=sys.stderr)
sys.exit(1)
PY

echo "Waiting for MQTT broker at ${MQTT_HOST:-mqtt}:${MQTT_PORT:-1883}..."
python - <<'PY'
import os
import socket
import sys
import time

host = os.environ.get("MQTT_HOST", "mqtt")
port = int(os.environ.get("MQTT_PORT", "1883"))

for attempt in range(30):
    try:
        with socket.create_connection((host, port), timeout=2):
            print("MQTT broker is up.")
            sys.exit(0)
    except OSError as exc:
        print(f"  ...not ready yet ({exc.__class__.__name__}), retrying ({attempt + 1}/30)")
        time.sleep(1)

print("MQTT broker never became ready.", file=sys.stderr)
sys.exit(1)
PY

python manage.py migrate --noinput
if python manage.py shell -c 'from django.conf import settings; raise SystemExit(0 if settings.SEED_DEMO_DATA else 1)'; then
  python manage.py seed_demo
  python manage.py seed_users
fi

# Background simulation engine, same as start_iiams.sh
python manage.py simulate_live --interval 3 &
# IoT pipeline: a simulated device that publishes sensor readings over MQTT,
# and the backend service that consumes them and stores/reacts to them.
python manage.py mqtt_ingest &
python manage.py simulate_iot --interval 4 &

if python manage.py shell -c 'from django.conf import settings; raise SystemExit(0 if settings.DEBUG else 1)'; then
  exec python manage.py runserver 0.0.0.0:8000
fi

python manage.py collectstatic --noinput
exec gunicorn iiams.wsgi:application --bind 0.0.0.0:8000 --workers "${WEB_CONCURRENCY:-3}"
