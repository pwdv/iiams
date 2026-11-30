
#!/usr/bin/env bash
set -Eeuo pipefail

echo "Running database migrations..."
python manage.py migrate --noinput

echo "Preparing demo users..."
python manage.py seed_users

echo "Starting MQTT subscriber..."
python manage.py mqtt_ingest &
MQTT_PID=$!

echo "Starting IoT simulator..."
python manage.py simulate_iot &
SIM_PID=$!

echo "Starting Django web server..."
gunicorn iiams.wsgi:application &
WEB_PID=$!

cleanup() {
    echo "Stopping IIAMS processes..."
    kill "$MQTT_PID" "$SIM_PID" "$WEB_PID" 2>/dev/null || true
    wait 2>/dev/null || true
}

trap cleanup TERM INT EXIT

wait -n "$MQTT_PID" "$SIM_PID" "$WEB_PID"
