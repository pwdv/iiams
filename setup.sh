#!/usr/bin/env bash
# IIAMS - one-shot project setup (Linux / macOS)
#
# Usage (run from the project root, next to manage.py):
#   ./setup.sh               # SQLite, packages installed directly with pip
#   ./setup.sh --postgres    # PostgreSQL on this machine (must already be running)
#   ./setup.sh --docker      # Docker Compose: Postgres + Mosquitto + web (no pip needed)
#   ./setup.sh --no-seed     # skip demo data
#
# Existing .env files are never overwritten.
set -euo pipefail
cd "$(dirname "$0")"

MODE="sqlite"
SEED=1
for arg in "$@"; do
  case "$arg" in
    --sqlite)   MODE="sqlite" ;;
    --postgres) MODE="postgres" ;;
    --docker)   MODE="docker" ;;
    --no-seed)  SEED=0 ;;
    -h|--help)  sed -n '2,10p' "$0"; exit 0 ;;
    *) echo "Unknown option: $arg (try --help)" >&2; exit 1 ;;
  esac
done

say() { printf '\n==> %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

[ -f manage.py ] || die "manage.py not found. Run this script from the project root."

# ---------- find a usable Python (3.10+; 3.12 recommended) ----------
PY=""
for cand in python3.12 python3.13 python3.11 python3 python; do
  if command -v "$cand" >/dev/null 2>&1 \
     && "$cand" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
    PY="$cand"; break
  fi
done
[ "$MODE" = "docker" ] || [ -n "$PY" ] || die "Python 3.10+ is required (3.12 recommended)."
# .env editing below needs a Python even in docker mode
if [ -z "$PY" ]; then
  PY="$(command -v python3 || command -v python || true)"
  [ -n "$PY" ] || die "No Python found (needed to generate .env)."
fi

set_env() {  # set_env KEY VALUE  -> update or append in .env
  "$PY" - "$1" "$2" <<'PYEOF'
import re, sys
from pathlib import Path
key, value = sys.argv[1], sys.argv[2]
p = Path(".env")
text = p.read_text()
line = f"{key}={value}"
pat = re.compile(rf"^{re.escape(key)}=.*$", re.M)
text = pat.sub(lambda m: line, text) if pat.search(text) else text.rstrip("\n") + "\n" + line + "\n"
p.write_text(text)
PYEOF
}

# ---------- .env ----------
say "Preparing .env"
if [ -f .env ]; then
  echo ".env already exists - leaving it untouched."
else
  [ -f .env.example ] || die ".env.example is missing."
  cp .env.example .env
  set_env SECRET_KEY "$("$PY" -c 'import secrets; print(secrets.token_urlsafe(64))')"
  if [ "$MODE" = "sqlite" ]; then
    set_env DB_ENGINE sqlite
  fi
  echo "Created .env (mode: $MODE) with a freshly generated SECRET_KEY."
fi

# ---------- Docker mode ----------
if [ "$MODE" = "docker" ]; then
  command -v docker >/dev/null 2>&1 || die "Docker is not installed."
  docker compose version >/dev/null 2>&1 || die "Docker Compose plugin is not available."
  say "Starting the Docker stack (Ctrl+C to stop)"
  echo "App will be at http://127.0.0.1:8000/  - demo passwords are printed in the logs on first run."
  exec docker compose up --build
fi

# ---------- dependencies ----------
say "Installing dependencies"
if ! "$PY" -m pip install -r requirements.txt; then
  die "pip install failed (see the error above). If it mentions 'externally-managed-environment', your system Python blocks global installs: use --docker instead."
fi

# ---------- database ----------
say "Applying migrations"
"$PY" manage.py migrate --noinput

if [ "$SEED" = "1" ] && "$PY" manage.py shell -c 'from django.conf import settings; raise SystemExit(0 if settings.SEED_DEMO_DATA else 1)'; then
  say "Seeding demo data (SAVE the passwords printed below - they are shown only once)"
  "$PY" manage.py seed_demo
  "$PY" manage.py seed_users
fi

# ---------- done ----------
cat <<EOF

Setup complete.

Run the web app:
  $PY manage.py runserver 127.0.0.1:8000
  -> http://127.0.0.1:8000/

Run the tests:
  DB_ENGINE=sqlite $PY manage.py collectstatic --noinput
  DB_ENGINE=sqlite $PY manage.py test

Full simulation (business + IoT/MQTT) needs an MQTT broker on MQTT_HOST:MQTT_PORT:
  ./start_iiams.sh   (it calls "python", so make sure that command exists)
  (easiest broker: docker run -d --name iiams-mqtt -p 1883:1883 \\
     -v "\$PWD/mosquitto/mosquitto.conf:/mosquitto/config/mosquitto.conf:ro" eclipse-mosquitto:2)
EOF
