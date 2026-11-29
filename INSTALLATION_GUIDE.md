# IIAMS — Installation Guide

Run every command from the project folder (the folder that contains `manage.py`).

## 0. Requirements

| Install this | Needed for |
| --- | --- |
| Python 3.10 or newer (3.12 recommended) | Sections 1, 2 and 4 |
| Docker Desktop (with Compose) | Section 3 only |

```bash
python3 --version        # Windows: py --version
docker --version         # only if you use Docker
```

---

## 1. Install on Linux / macOS

```bash
cd iiams_project                              # go into the project folder
chmod +x setup.sh                             # allow the script to run
./setup.sh                                    # installs packages, creates .env, creates the database, creates demo users
python3 manage.py runserver 127.0.0.1:8000    # start the website
```

- The demo-user passwords are printed **once** while `./setup.sh` runs. Copy them somewhere safe.
- If `./setup.sh` prints a different Python command at the end (for example `python3.12`), use that one instead of `python3`.
- Open http://127.0.0.1:8000/login/

Optional flags:

```bash
./setup.sh --postgres             # use PostgreSQL instead of SQLite (PostgreSQL must already be running)
./setup.sh --docker               # run everything in Docker (see section 3)
./setup.sh --no-seed              # skip sample data and demo users
```

---

## 2. Install on Windows (PowerShell)

```powershell
cd iiams_project                              # go into the project folder
Set-ExecutionPolicy -Scope Process Bypass     # allow scripts for this window only
.\setup.ps1                                   # installs packages, creates .env, creates the database, creates demo users
py manage.py runserver 127.0.0.1:8000         # start the website
```

- The demo-user passwords are printed **once** while `.\setup.ps1` runs. Copy them somewhere safe.
- If `.\setup.ps1` prints a different Python command at the end, use that one instead of `py`.
- Open http://127.0.0.1:8000/login/

Optional flags:

```powershell
.\setup.ps1 -Postgres                         # use PostgreSQL instead of SQLite
.\setup.ps1 -Docker                           # run everything in Docker (see section 3)
.\setup.ps1 -NoSeed                           # skip sample data and demo users
```

---

## 3. Install with Docker (no Python needed)

Runs the website, PostgreSQL, and the MQTT broker together.

```bash
cd iiams_project
cp .env.example .env              # Windows: copy .env.example .env
nano .env                         # Windows: notepad .env
```

In `.env`, set:

```dotenv
SECRET_KEY=paste-a-long-random-text-here      # any 50+ random characters
DB_ENGINE=postgresql                          # must stay postgresql for Docker
```

Then:

```bash
docker compose up --build         # build and start everything (first run takes a few minutes)
```

Open http://127.0.0.1:8000/login/

Show the demo-user passwords (printed on the first start):

```bash
docker compose logs web | grep -A8 "Initial passwords"
```

Other Docker commands:

```bash
docker compose up -d --build                                      # run in the background
docker compose down                                               # stop (data is kept)
docker compose down -v                                            # stop AND delete all data
docker compose exec web python manage.py changepassword admin     # set a new password for admin
```

---

## 4. Manual install (without the setup script)

```bash
python3 -m pip install -r requirements.txt                          # Windows: py -m pip install -r requirements.txt
cp .env.example .env                                                # Windows: copy .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(64))"       # prints a random key: copy it
```

Edit `.env` (`nano .env` / `notepad .env`):

```dotenv
SECRET_KEY=paste-the-key-you-copied
DB_ENGINE=sqlite
DEBUG=True
```

Then:

```bash
python3 manage.py migrate                      # create the database tables
python3 manage.py seed_demo                    # sample data + demo users (passwords are printed once)
python3 manage.py seed_users                   # make sure all six role accounts exist
python3 manage.py runserver 127.0.0.1:8000     # start the website
```

---

## 5. Log in

Open http://127.0.0.1:8000/login/ and use one of these usernames with the password that was printed during setup:

| Username | Role |
| --- | --- |
| `admin` | Admin (everything) |
| `manager` | Manager |
| `warehouse` | Warehouse |
| `procurement` | Procurement |
| `technician` | Technician |
| `auditor` | Auditor |

Lost a password:

```bash
python3 manage.py changepassword admin        # asks you to type a new password for "admin"
```

Start again from zero (SQLite):

```bash
rm db.sqlite3                                 # Windows: del db.sqlite3
python3 manage.py migrate                     # recreate the tables
python3 manage.py seed_demo                   # new sample data + new random passwords
python3 manage.py seed_users
```

---

## 6. Run the tests

```bash
DB_ENGINE=sqlite python3 manage.py collectstatic --noinput    # prepare static files (needed once)
DB_ENGINE=sqlite python3 manage.py test                       # run all tests
DB_ENGINE=sqlite python3 manage.py test procurement           # run one app only (assets, inventory, maintenance, procurement, simulation, dashboard)
```

Windows PowerShell:

```powershell
$env:DB_ENGINE = "sqlite"                     # applies to this window only
py manage.py collectstatic --noinput
py manage.py test
```

---

## 7. Optional: IoT simulation (MQTT)

The website works without this. The IoT page (`/simulation/`) needs an MQTT broker.

```bash
docker run -d --name iiams-mqtt -p 1883:1883 -v "$PWD/mosquitto/mosquitto.conf:/mosquitto/config/mosquitto.conf:ro" eclipse-mosquitto:2    # start a broker
./start_iiams.sh                  # Linux/macOS/WSL/Git Bash: starts the website + simulators (it uses the command "python")
```

Windows without Git Bash or WSL: open four PowerShell windows in the project folder and run one command in each:

```powershell
py manage.py simulate_live --interval 3       # business activity simulator
py manage.py mqtt_ingest                      # saves sensor messages to the database
py manage.py simulate_iot --interval 4        # fake sensor publisher
py manage.py runserver 127.0.0.1:8000         # the website
```

Train the AI anomaly model (after at least 50 sensor readings exist):

```bash
python3 manage.py train_anomaly_model         # Docker: docker compose exec web python manage.py train_anomaly_model
```

---

## 8. Troubleshooting

| Problem | Fix |
| --- | --- |
| `externally-managed-environment` | Your system Python blocks global installs. Use Docker (section 3) |
| `No module named django` | Packages were installed with a different Python. Use the exact command printed at the end of setup, or run `python3 -m pip install -r requirements.txt` |
| `Permission denied: ./setup.sh` | Run `chmod +x setup.sh` |
| PowerShell: scripts are disabled | Run `Set-ExecutionPolicy -Scope Process Bypass` |
| Port 8000 already in use | Use another port: `python3 manage.py runserver 127.0.0.1:8001` |
| Lost the demo passwords | Run `python3 manage.py changepassword admin` (repeat for other users) |
| `Missing staticfiles manifest entry` | Run `python3 manage.py collectstatic --noinput` |
| Docker keeps printing "Waiting for PostgreSQL" | `DB_PASSWORD` in `.env` does not match the old volume. Run `docker compose down -v` and start again (deletes data) |
| Docker ignores PostgreSQL | `.env` has `DB_ENGINE=sqlite`. Change it to `postgresql` |
| IoT page is empty | Start the MQTT broker, then run `mqtt_ingest` and `simulate_iot` (section 7) |

---

## 9. Before deploying publicly

Edit `.env`:

```dotenv
DEBUG=False                                   # turn off development mode
SECRET_KEY=<unique random text, 50+ chars>
ALLOWED_HOSTS=your-domain.com                 # exact hostnames, never *
DB_PASSWORD=<private database password>
SEED_DEMO_DATA=False                          # do not create demo users
```

Then create a real admin:

```bash
python3 manage.py createsuperuser             # asks for username, email, password
```
