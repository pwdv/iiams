# IIAMS Setup: Installation and Setup Guide

Choose **one** option: Docker (recommended) or Local.

## Requirements

| Option | You need |
|---|---|
| Docker | Docker Engine + Docker Compose |
| Local | Python 3.10+ (3.12 recommended), PostgreSQL 16+ |
| Optional | Git, Mosquitto (MQTT broker, only for the IoT simulation page) |

## Quick Setup (Scripts)

One command creates `.env`, installs packages, and applies migrations (Local option only).

```bash
./setup.sh --postgres --no-seed                  # Linux/macOS: use PostgreSQL, skip demo data
```

```powershell
Set-ExecutionPolicy -Scope Process Bypass        # Windows: run first if PowerShell blocks the script
.\setup.ps1 -Postgres -NoSeed                    # Windows: use PostgreSQL, skip demo data
```

Notes:

- Restore the database first (Option 2, step 3), then run the script. On an empty database the script creates the tables, and the restore would then fail with `already exists`.
- Without `--no-seed` / `-NoSeed`, the scripts add new demo data and print new passwords.
- Without `--postgres` / `-Postgres`, the scripts use SQLite instead of the restored database.
- For Docker, follow Option 1 instead, so the dump is restored before the website starts.

## Option 1: Docker (recommended)

Runs the website, PostgreSQL, and the MQTT broker together.

```bash
cd iiams_project                                                                   # enter the project folder
cp .env.example .env                                                               # create the environment file
```

Edit `.env` and set:

```env
SECRET_KEY=<a long random string>
DB_PASSWORD=<your_password>
SEED_DEMO_DATA=False
```

`SEED_DEMO_DATA=False` prevents demo data from being added on top of the restored database.

```bash
docker compose up -d db                                                            # start PostgreSQL only
docker compose exec -T db psql -U iiams_user -d iiams_db < iiams_database.sql      # restore the database dump
docker compose up -d --build                                                       # build and start the website + MQTT
```

Open **http://localhost:8000**

```bash
docker compose logs -f web                                                         # view website logs
docker compose down                                                                # stop everything (data is kept)
```

## Option 2: Local (Python + PostgreSQL)

### 1. Install dependencies

```bash
cd iiams_project                                                                   # enter the project folder
python3 -m venv .venv                                                              # create a virtual environment
source .venv/bin/activate                                                          # activate it (Windows: .venv\Scripts\activate)
pip install -r requirements.txt                                                    # install Python packages
```

### 2. Configure the environment

```bash
cp .env.example .env                                                               # create the environment file
python3 -c "import secrets; print(secrets.token_urlsafe(64))"                      # generate a random key, paste it as SECRET_KEY in .env
```

Make sure `.env` matches your database:

```env
DB_ENGINE=postgresql
DB_NAME=iiams_db
DB_USER=iiams_user
DB_PASSWORD=<your_password>
DB_HOST=127.0.0.1
DB_PORT=5432
```

### 3. Create and restore the database

```bash
sudo -u postgres psql -c "CREATE USER iiams_user WITH PASSWORD 'your_password';"   # create the app user
sudo -u postgres createdb -O iiams_user iiams_db                                   # create the database owned by that user
psql -U iiams_user -h 127.0.0.1 -d iiams_db -f iiams_database.sql                  # restore the dump
psql -U iiams_user -h 127.0.0.1 -d iiams_db -c "\dt"                               # verify: should list 32 tables
```

### 4. Run the website

```bash
python3 manage.py runserver 127.0.0.1:8000                                         # start the website
```

Open **http://127.0.0.1:8000**

## Login

Demo accounts and the default password are listed in `DEMO_CREDENTIALS.md`
(`admin`, `manager`, `warehouse`, `procurement`, `technician`, `auditor`).

## Optional: IoT Simulation (MQTT)

The website works without this. The IoT page (`/simulation/`) needs an MQTT broker.

```bash
docker run -d --name iiams-mqtt -p 1883:1883 -v "$PWD/mosquitto/mosquitto.conf:/mosquitto/config/mosquitto.conf:ro" eclipse-mosquitto:2   # start the broker
./start_iiams.sh                                                                   # start website + simulators (virtual environment must be active)
```

## Run Tests

```bash
DB_ENGINE=sqlite python3 manage.py test                                            # run all tests on a temporary SQLite database
```

## Troubleshooting

| Problem | Solution |
|---|---|
| `password authentication failed` | `DB_PASSWORD` in `.env` must match the database user's password |
| `permission denied to create database` | Run `sudo -u postgres psql -c "ALTER USER iiams_user CREATEDB;"` |
| `No module named django` | Activate the virtual environment, then run `pip install -r requirements.txt` |
| `Port 8000 already in use` | Use another port: `python3 manage.py runserver 127.0.0.1:8001` |
| `permission denied` on Docker | Prefix commands with `sudo`, or run `sudo usermod -aG docker $USER` and log in again |
| Errors about `transaction_timeout` or `\restrict` | The dump was created with PostgreSQL 18. On older versions, ignore them or delete those lines from the top of the file |
