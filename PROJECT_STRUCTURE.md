# IIAMS Project Structure

This document explains how the IIAMS source code is organized and where to
look when changing a feature. IIAMS is a Django application: its server-side
logic, HTML templates, stylesheets, and browser JavaScript live in one project
rather than in separate frontend and backend repositories.

For installation and operation, see [README.md](README.md). For test commands
and coverage notes, see [TESTING.md](TESTING.md).

## Architecture at a glance

```text
Browser
  ├── Django pages: dashboard views → templates → CSS and JavaScript
  └── REST API: Django REST Framework routers → serializers → models
                                      │
                                      ▼
                             PostgreSQL or SQLite

Simulated IoT device → MQTT / Mosquitto → mqtt_ingest → sensor readings
Business simulator ───────────────────────────────────→ operational records
```

The database is the source of truth for assets, stock, purchase orders,
receipts, invoices, users, and audit records. Seed commands insert sample
records into the configured database; the application does not use a Python
list as its live product catalog.

## Top-level files

```text
manage.py                 Django command-line entry point
requirements.txt          Python dependencies
.env.example              Example environment configuration; copy to .env
.env                      Local secrets and settings; do not commit
start_iiams.sh            Local launcher for migrations, simulations, and Django
Dockerfile                Django application image
docker-compose.yml        PostgreSQL, Mosquitto, and web services
entrypoint.sh             Container startup, migrations, seeding, and web server
mosquitto/mosquitto.conf   MQTT broker configuration for the demo stack
README.md                 Setup, workflows, and operational instructions
PROJECT_STRUCTURE.md      This architecture and source-code guide
TESTING.md                Test suite guide
```

`db.sqlite3` is a local SQLite database file. It is not source code and is
ignored by Git. PostgreSQL is the default database configuration; set
`DB_ENGINE=sqlite` for local work without PostgreSQL.

## Django project configuration: `iiams/`

```text
iiams/
  settings.py   Environment-based Django, database, REST, and security settings
  urls.py       Root URL configuration; mounts pages and API routes
  wsgi.py       WSGI entry point used by Gunicorn
  asgi.py       ASGI entry point for ASGI-compatible servers
```

The project configuration is separate from the feature apps. `iiams/urls.py`
includes the dashboard pages at the site root and mounts APIs under `/api/`.

## Feature apps

Each app owns its domain models and REST API. Database schema changes are
recorded as migrations in that app's `migrations/` directory.

| App | Responsibility |
| --- | --- |
| `users/` | Custom user model, roles, departments, notifications, and audit-log records. |
| `assets/` | Asset, category, location, and asset-history records; asset REST API. |
| `inventory/` | Inventory items and stock levels; inventory REST API. |
| `maintenance/` | Maintenance work orders and parts used; maintenance REST API. |
| `procurement/` | Suppliers, purchase orders, order lines, receipts, invoices, and three-way matching rules. |
| `simulation/` | Sensor readings, inventory movement history, MQTT status, and simulation commands. |
| `dashboard/` | User-facing pages, forms, access rules, exports, search, notifications, and dashboard summaries. |

Common files within a domain app include:

```text
models.py       Django models and database relationships
serializers.py  REST API representations and input validation
views.py        REST API viewsets
urls.py         REST API routes for that app
admin.py        Django admin registration
migrations/     Versioned database schema changes
tests.py        Automated tests for the app
```

The dashboard is intentionally different: its page views are split across
`dashboard/views/` to keep related workflows together.

## Dashboard and presentation layer

```text
dashboard/
  views/
    core.py          Dashboard, audit, settings, and administrative pages
    assets.py        Asset list, details, and lifecycle actions
    inventory.py     Inventory list, details, and stock movements
    maintenance.py   Work orders and parts consumption
    procurement.py   Purchase order and supplier pages
    matching.py      Purchase order, goods receipt, and invoice workflows
    simulation.py    Live simulation page, feed, and controls
    search.py        Role-aware global search
    notifications.py Notification pages and actions
    users.py         User and role administration pages
  templates/dashboard/ HTML templates, including the shared base layout
  static/dashboard/    CSS stylesheets and static frontend assets
  templatetags/        Custom Django template tags
  forms.py             HTML form definitions and validation
  permissions.py       Shared role rules and access-control helpers
  reports.py           Excel/PDF export helpers
  utils.py             Shared form and audit utilities
  context_processors.py Data shared with dashboard templates
  urls.py              Browser-facing page routes
```

The templates use Django Template Language. CSS is under
`dashboard/static/dashboard/css/`; browser-side JavaScript is included in
some templates for interactive features such as the live simulation feed.

## REST API

The REST endpoints use Django REST Framework and session authentication.
Routers are declared by each app and mounted by `iiams/urls.py`:

| Prefix | Resource examples |
| --- | --- |
| `/api/users/` | `accounts`, `departments`, `audit-log` |
| `/api/assets/` | `items`, `categories`, `locations` |
| `/api/inventory/` | `items`, `items/low_stock` |
| `/api/maintenance/` | `work-orders` |
| `/api/procurement/` | `suppliers`, `purchase-orders` |
| `/api/simulation/` | `sensor-readings` |

API permissions are enforced on the server. Hiding a menu item is only a UI
choice and is not treated as an access-control boundary. User and department
management is restricted to administrators; purchase orders are read-only
through the API so that their workflow remains on the audited application
pages.

## Procurement and three-way matching

The workflow is implemented in two places:

- `procurement/models.py` stores purchase orders, order lines, receipts,
  invoices, and invoice lines.
- `procurement/matching.py` contains the business rules for receiving goods,
  comparing invoices, approving invoices, and rejecting invoices.
- `dashboard/views/matching.py` provides the browser workflow and calls those
  business rules.

An invoice is checked against the purchase order and goods received before it
can be approved. The matching module is the place to change these rules; the
template should only present the result and collect user input.

## Simulation and MQTT

```text
simulation/
  engine.py                         Business-cycle and sensor-ingestion logic
  mqtt_client.py                    Shared MQTT client setup
  management/commands/
    simulate_live.py                Generates business workflow activity
    simulate_iot.py                 Publishes simulated sensor readings
    mqtt_ingest.py                  Receives readings and stores them
  models.py                         Sensor and inventory transaction records
```

`simulate_iot` acts as a device and publishes readings to MQTT. It does not
write directly to the database. `mqtt_ingest` subscribes to the broker and
passes readings to the application, where sensor records and anomaly-related
maintenance activity are stored. `simulate_live` separately generates
business activity such as stock movements and work-order progress.

`docker-compose.yml` runs Mosquitto as an internal demo service. The included
broker configuration allows anonymous access and is intended for the local
demo network, not as a publicly exposed production broker.

## Data initialization and database changes

- Models describe the persistent records; migrations describe schema changes.
- Run `python manage.py migrate` to apply migrations to the database selected
  in `.env`.
- `python manage.py seed_demo` inserts sample departments, users, assets,
  inventory, suppliers, purchase orders, and matching examples into that
  database.
- `python manage.py seed_users` ensures the demo role accounts exist.
- Newly created demo accounts receive random passwords. The seed command
  prints those initial passwords once; treat that output as sensitive.
- Re-running the seed commands preserves existing user passwords. The demo
  inventory seed also preserves live stock levels unless
  `--reset-stock` is supplied.

## Tests

Automated tests are located in each app's `tests.py` and in
`dashboard/tests.py`. Run them with:

```bash
DB_ENGINE=sqlite python manage.py test
```

See [TESTING.md](TESTING.md) for the full test workflow and known coverage.
