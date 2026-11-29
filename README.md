# IIAMS — Intelligent Inventory and Asset Management System

IIAMS is a Django web application for managing organizational assets,
inventory, maintenance work orders, suppliers, purchase orders, and supplier
invoices. It includes role-based access, audit logging, reports, and optional
business and IoT simulations.

The application uses Django templates for its web interface and Django REST
Framework for its API. PostgreSQL is the default database; SQLite is available
for local development and tests.

## Features

- Register assets, track their locations and assignments, and keep an asset
  event history.
- Manage inventory items, record receipts and issues, and monitor reorder
  levels.
- Create maintenance work orders and record the inventory parts consumed by
  each job.
- Manage suppliers and purchase orders, receive goods, and compare supplier
  invoices against what was ordered and received.
- Record user actions in an audit log and control access by role.
- Export reports and use global search across modules available to the
  signed-in user's role.
- Optionally run a business activity simulator and an MQTT-based sensor
  pipeline.
- Compare the existing sensor thresholds with an optional Isolation Forest
  anomaly result based on historical MQTT readings.

## Technology

- Python 3.12 (the version used by the supplied Docker image)
- Django 5.x and Django REST Framework
- PostgreSQL 16 in Docker Compose; SQLite is also supported
- Mosquitto and Paho MQTT for the optional IoT pipeline
- Scikit-learn and Joblib for the optional Isolation Forest model
- Gunicorn and WhiteNoise for the container's non-debug web server and static
  files
- OpenPyXL and ReportLab for spreadsheet and PDF exports

## Project documentation

- [Project structure](PROJECT_STRUCTURE.md) explains the apps, data flow, and
  where to change features.
- [Testing guide](TESTING.md) describes the automated tests and how to run
  them.

## Run locally

### 1. Install dependencies

Use Python 3.12 and create a virtual environment:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

On Windows PowerShell, create and activate the environment with:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

### 2. Create local settings

```bash
cp .env.example .env
```

For a quick setup without PostgreSQL, edit `.env` and set:

```dotenv
DB_ENGINE=sqlite
DEBUG=True
ALLOWED_HOSTS=127.0.0.1,localhost
```

The example file is for local development. Do not use its placeholder secret
or database password for a public deployment.

### 3. Initialize and run the web application

```bash
python manage.py migrate
python manage.py seed_demo
python manage.py runserver 127.0.0.1:8000
```

Open <http://127.0.0.1:8000/>. The `seed_demo` command creates sample records
in the selected database, including demo accounts. Newly created accounts get
random initial passwords printed once in the command output. Save those
credentials securely. Existing accounts and passwords are preserved when the
seed command runs again.

The demo catalog is created by a management command, but it is stored in the
database after seeding. The application reads and updates those records in the
database while it runs; the products are not hard-coded as the live catalog.

### Optional: run the full local simulation

The full launcher starts background simulation and MQTT processes as well as
the web server:

```bash
./start_iiams.sh
```

This launcher needs a PostgreSQL database when `DB_ENGINE=postgresql` and an
MQTT broker reachable at `MQTT_HOST:MQTT_PORT`. For a simple SQLite-only web
run without simulations, use the manual steps above. To use the local full
simulation with SQLite, set `DB_ENGINE=sqlite` and install/run Mosquitto
locally, or use Docker Compose for the MQTT broker.

Set `SEED_DEMO_DATA=False` in `.env` to stop either launcher from running the
demo seed commands automatically. The seed commands can still be run manually.

## Run with Docker Compose

Requirements: Docker and the Docker Compose plugin.

```bash
cp .env.example .env
docker compose up --build
```

The Compose stack starts PostgreSQL, Mosquitto, and the Django web container.
The web container waits for its dependencies, applies migrations, optionally
seeds demo data, starts the business and IoT simulation processes, and then
starts the web server. Open <http://127.0.0.1:8000/>.

Inside the Compose network, the app connects to the database and broker using
the service names `db` and `mqtt`; Compose sets these values for the web
container. PostgreSQL data is stored in the `iiams_pgdata` Docker volume and
survives ordinary container restarts.

Stop the stack with `Ctrl+C`, or use `docker compose down`. The following
command also deletes the PostgreSQL data volume and all data stored in it:

```bash
docker compose down -v
```

Rebuild the image after changing Python dependencies:

```bash
docker compose up --build
```

## Three-way invoice matching

The purchase-to-payment workflow compares three records:

1. **Purchase Order (PO):** the items, quantities, and prices that were
   ordered.
2. **Goods Receipt:** the quantities actually received against the PO.
3. **Supplier Invoice:** the quantities and prices the supplier billed.

When an invoice is recorded, IIAMS checks it against the PO and cumulative
goods received. An invoice that matches is marked **Matched**; differences
such as billing more than ordered or received, or a different unit price,
are marked **Discrepancy**. An invoice can only be approved when it is matched,
and the approval rules are checked again at approval time. The application
also enforces separation of duties: an invoice's recorder cannot approve that
same invoice. Rejected invoices require a reason.

The matching rules are in `procurement/matching.py`; browser pages are in
`dashboard/views/matching.py`.

## Sensor anomaly detection

The MQTT ingestion service keeps the existing rules (temperature above 80°C
or vibration above 7.5 mm/s) and stores their result in `is_anomaly`. A
separately trained Isolation Forest evaluates the same temperature and
vibration features; its result is stored in `ai_is_anomaly` and shown beside
the threshold result in the IoT Simulation page and sensor API. AI results are
left blank when the model is not available. Only the existing threshold rule
can open a maintenance request; an AI flag is informational.

The model is unsupervised and learns patterns from historical MQTT readings
that were not marked anomalous by the existing thresholds. This treats those
readings as mostly normal. The default contamination of 0.03 assumes that
about 3% of training samples may still be outliers; adjust
`AI_ANOMALY_CONTAMINATION` only after reviewing the training data. The model
uses temperature and vibration directly; scaling is not needed for this
tree-based algorithm. The supplied database has no sensor readings, and the
IoT simulator generates synthetic readings, so collect and review sufficient
representative readings before training. The minimum of 50 readings is a
guardrail, not a guarantee that a model is useful.

After installing `requirements.txt`, applying migrations, and collecting
reviewed MQTT readings, train the model from the project directory:

```bash
python manage.py train_anomaly_model
```

The model is stored at `var/models/sensor_isolation_forest.joblib` by default.
Set `AI_ANOMALY_MODEL_PATH` to use another location, and keep that file in
persistent storage. In Docker Compose it is stored in the `iiams_models`
volume. Retrain by running the same command after collecting more suitable
historical readings. New MQTT readings are evaluated by the running ingestion
service; a missing, invalid, or unreadable model leaves `ai_is_anomaly` blank
and does not interrupt ingestion.

## Roles and access

The main page access follows these role assignments:

| Role | Main areas |
| --- | --- |
| Admin | All areas, including Users & Roles and System Admin |
| Manager | Dashboard, assets, inventory, maintenance, procurement, suppliers, and audit log |
| Warehouse | Dashboard, assets, inventory, and procurement; can receive goods |
| Procurement | Dashboard, inventory, procurement, and suppliers |
| Technician | Dashboard, assets, maintenance, and IoT Simulation |
| Auditor | Dashboard, assets, inventory, maintenance, procurement, and audit log |

Read and write access are checked on the server for both pages and API
endpoints. Some roles can view an area without being able to manage its
records. Purchase orders are read-only through the REST API so that edits and
three-way matching remain in the audited application workflow.

## API overview

The API uses Django REST Framework with session authentication. Resource
routes are mounted under:

| Prefix | Resources |
| --- | --- |
| `/api/users/` | Accounts, departments, audit log |
| `/api/assets/` | Assets, categories, locations |
| `/api/inventory/` | Inventory items and the low-stock action |
| `/api/maintenance/` | Work orders |
| `/api/procurement/` | Suppliers and purchase orders |
| `/api/simulation/` | Sensor readings |

Sensor readings include both `is_anomaly` (the threshold result) and
`ai_is_anomaly` (the Isolation Forest result, or `null` when not evaluated).

## Production configuration

The included `.env.example` is a development template. Before running a
public deployment:

- Set `DEBUG=False`.
- Set a unique `SECRET_KEY` of at least 50 characters.
- Set `ALLOWED_HOSTS` to the exact hostnames serving the application; do not
  use `*`.
- Set a private `DB_PASSWORD` and other database connection values.
- Set `SEED_DEMO_DATA=False` so demo users and sample records are not created
  automatically.
- Serve the site over HTTPS. With `DEBUG=False`, secure cookies, HTTPS
  redirects, and HSTS are enabled by default. If TLS terminates at a trusted
  reverse proxy, configure forwarded-protocol handling only when that proxy
  reliably sets the header.
- Keep the MQTT broker on a trusted private network. The bundled Mosquitto
  configuration allows anonymous access for the demo and is not suitable for
  an internet-facing broker.
- Run the supplied Docker image or another production WSGI server; Django's
  development server is for local development only.

The settings reject a missing or placeholder production secret, wildcard or
missing production hosts, and the example password when PostgreSQL is
selected. `start_iiams.sh` is the local development launcher; Docker's
`entrypoint.sh` uses Gunicorn when `DEBUG=False`.

## Tests

Run the complete Django test suite with SQLite:

```bash
DB_ENGINE=sqlite python manage.py collectstatic --noinput
DB_ENGINE=sqlite python manage.py test
```

SQLite is used for the temporary test database, so PostgreSQL is not required
for this command. See [TESTING.md](TESTING.md) for additional commands and
coverage details.

## Troubleshooting

- **Port 8000 is already in use:** stop the other local server or choose a
  different port for `runserver`.
- **PostgreSQL connection errors:** check `DB_ENGINE` and the `DB_*` values in
  `.env`, and confirm the database service is running.
- **MQTT connection errors:** check `MQTT_HOST` and `MQTT_PORT`, and make sure
  a broker is running. MQTT is needed by the full simulation launcher, not
  for the basic web-only steps.
- **Login credentials:** inspect the output from the first seed command run;
  random initial passwords are shown only when demo accounts are created.
