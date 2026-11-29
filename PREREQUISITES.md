# IIAMS Prerequisites on Windows

This guide lists everything you need to install to run the project on Windows 10 or 11, with verification steps.
Pick **one** of the three paths below.

| Path | Best for | Requires |
|---|---|---|
| **A. Docker Desktop** | Full run with minimal effort (recommended) | Docker Desktop |
| **B. Local + SQLite** | Quick development, web UI only | Python |
| **C. Local + PostgreSQL + MQTT** | Sensor simulation without Docker | Python + PostgreSQL + Mosquitto + Git Bash |

---

## General Requirements (all paths)

- Windows 10 (version 2004 or later) or Windows 11, 64-bit
- Administrator rights during installation
- At least 4 GB RAM (8 GB recommended with Docker)
- About 5 GB of free disk space
- **Git** (optional but useful, and required for Path C because it provides Git Bash):
  ```powershell
  winget install --id Git.Git -e
  ```

Run all commands in **PowerShell**. `winget` is included by default in Windows 11 and most Windows 10 builds.

---

## Path A: Docker Desktop (recommended)

You do not need to install Python, PostgreSQL, or MQTT. Docker Compose runs all of them.

### 1. Enable WSL 2
```powershell
wsl --install
```
Restart your computer when it finishes.

### 2. Install Docker Desktop
```powershell
winget install --id Docker.DockerDesktop -e
```
Or download it from <https://www.docker.com/products/docker-desktop/>. Start Docker Desktop and wait until it shows **Engine running**.

### 3. Verify
```powershell
docker --version
docker compose version
```

### 4. Run
```powershell
cd iiams_project
copy .env.example .env
docker compose up --build
```
Open <http://127.0.0.1:8000/>.

> **Important (line endings):** If you see `exec ./entrypoint.sh: no such file or directory`,
> the file was saved with Windows line endings (CRLF). Convert `entrypoint.sh` to **LF**.
> In VS Code, click `CRLF` in the bottom status bar, choose `LF`, save, then rebuild with
> `docker compose up --build`.
> To avoid this when cloning repositories: `git config --global core.autocrlf input`

---

## Path B: Local with SQLite (simplest)

### 1. Install Python 3.12
```powershell
winget install --id Python.Python.3.12 -e
```
Close and reopen PowerShell, then verify:
```powershell
python --version      # should show 3.12.x
pip --version
```
> If `python` opens the Microsoft Store instead, disable the aliases under
> Settings > Apps > Advanced app settings > App execution aliases.

### 2. Create a virtual environment and install packages
```powershell
cd iiams_project
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```
> If you get `running scripts is disabled on this system`:
> ```powershell
> Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
> ```
> Or activate from Command Prompt instead: `.venv\Scripts\activate.bat`

### 3. Configure `.env`
```powershell
copy .env.example .env
```
Open `.env` and change these lines:
```dotenv
DB_ENGINE=sqlite
DEBUG=True
ALLOWED_HOSTS=127.0.0.1,localhost
```

### 4. Run
```powershell
python manage.py migrate
python manage.py seed_demo
python manage.py runserver 127.0.0.1:8000
```
Save the passwords printed by `seed_demo`. They are shown only once.

This path runs the web UI and API only, without the sensor (MQTT) simulation.

---

## Path C: Local with PostgreSQL and MQTT (no Docker)

First complete steps 1 to 3 of Path B, then add the following.

### 1. Install PostgreSQL 16
```powershell
winget install --id PostgreSQL.PostgreSQL.16 -e
```
During setup, remember the password you set for the `postgres` user and keep port `5432`. Then create the database and user (from `psql` or SQL Shell):
```sql
CREATE USER iiams_user WITH PASSWORD 'iiams_pass';
CREATE DATABASE iiams_db OWNER iiams_user;
```
And in `.env`:
```dotenv
DB_ENGINE=postgresql
DB_NAME=iiams_db
DB_USER=iiams_user
DB_PASSWORD=iiams_pass
DB_HOST=127.0.0.1
DB_PORT=5432
```

### 2. Install Mosquitto (MQTT broker)
Download the installer from <https://mosquitto.org/download/>, or:
```powershell
winget install --id EclipseFoundation.Mosquitto -e
```
Mosquitto 2 should accept local connections (`127.0.0.1`) by default. If the connection is refused, create a config file containing:
```
listener 1883
allow_anonymous true
```
and start it with `mosquitto -c mosquitto.conf -v`. Check that the port is open:
```powershell
Test-NetConnection 127.0.0.1 -Port 1883
```

### 3. Run the simulation
`start_iiams.sh` is a Bash script and will not run in PowerShell. You have two options:

**Option 1: Git Bash**
```bash
./start_iiams.sh
```

**Option 2: Four PowerShell windows** (activate `.venv` in each):
```powershell
python manage.py migrate
python manage.py seed_demo
python manage.py seed_users

python manage.py runserver 127.0.0.1:8000       # Window 1
python manage.py simulate_live --interval 3     # Window 2
python manage.py mqtt_ingest                    # Window 3
python manage.py simulate_iot --interval 4      # Window 4
```

---

## Python Packages (from `requirements.txt`)

| Package | Version | Purpose |
|---|---|---|
| Django | `>=5.0,<5.3` | Web framework |
| djangorestframework | `>=3.15` | REST API |
| psycopg2-binary | `>=2.9` | PostgreSQL driver |
| django-environ | `>=0.11` | Reads `.env` |
| paho-mqtt | `>=2.1` | Receives sensor data |
| scikit-learn | `>=1.5,<2` | Anomaly detection (Isolation Forest) |
| joblib | `>=1.4,<2` | Saves the model |
| openpyxl | `>=3.1` | Excel export |
| reportlab | `>=4.0` | PDF export |
| gunicorn | `>=23,<24` | Production server (inside Docker) |
| whitenoise | `>=6.12,<7` | Static files |

## Ports Used

| Port | Service |
|---|---|
| 8000 | Django app |
| 5432 | PostgreSQL |
| 1883 | Mosquitto (MQTT) |

If a port is already taken, find the program using it:
```powershell
netstat -ano | findstr :8000
```

## Production `.env` Settings

- `DEBUG=False`
- A unique `SECRET_KEY` of **at least 50 characters** that does not contain `change-this`, otherwise the app refuses to start. To generate one:
  ```powershell
  python -c "import secrets; print(secrets.token_urlsafe(64))"
  ```
- `ALLOWED_HOSTS` set to your real domain names
- `SEED_DEMO_DATA=False`
- A strong database password instead of `iiams_pass`

## Quick Checklist

- [ ] Chose one path (A, B, or C)
- [ ] `python --version` shows 3.12 (Paths B and C)
- [ ] `docker compose version` works and Docker Desktop is Running (Path A)
- [ ] Created `.env` from `.env.example`
- [ ] `DB_PASSWORD` is set in `.env` (required for Docker)
- [ ] `entrypoint.sh` uses LF line endings (Path A)
- [ ] Ports 8000, 5432, and 1883 are not used by other programs
