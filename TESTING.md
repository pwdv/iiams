# Testing Guide

The project uses Django's built-in test framework. The suite contains unit and
integration tests for application views and business rules. Django creates a
temporary test database before running the suite and removes it afterward. The
tests do not require demo data or a running MQTT broker.

## Coverage

- **Procurement (`procurement/tests.py`)**: partial and complete receiving,
  inventory updates, over-receiving prevention, invoice matching against the
  purchase order and received goods, price mismatches, duplicate invoices,
  approval and rejection, separation of duties, notifications, and procurement
  page permissions and behavior.
- **Sensor alerts and AI detection (`simulation/tests.py`)**: threshold
  classification, AI result storage and comparison, missing/insufficient model
  data, invalid readings, MQTT callback integration without a live broker,
  automatic critical maintenance requests, notifications, and prevention of
  duplicate open work orders for an asset.
- **Assets (`assets/tests.py`)**: automatic asset tag generation, assignment
  history and audit logging, assignee notification, and denial of assignment
  to read-only users.
- **Inventory (`inventory/tests.py`)**: receipt history and audit logging,
  prevention of issuing more than the available stock, low-stock notifications,
  and denial of stock movements to read-only users.
- **Maintenance parts (`maintenance/tests.py`)**: inventory deduction and
  outbound movement tracking, part cost calculation, prevention of consuming
  more than available stock, and denial of part recording to read-only users.
- **Dashboard (`dashboard/tests.py`)**: table layouts, role-based navigation,
  and hiding creation actions from read-only users.

## Requirements and commands

Install the packages listed in `requirements.txt` and create `.env` from
`.env.example`. To run the suite locally without PostgreSQL, use SQLite for
this command only; this does not change `.env`:

```bash
DB_ENGINE=sqlite python manage.py collectstatic --noinput
DB_ENGINE=sqlite python manage.py test
```

To run selected applications:

```bash
DB_ENGINE=sqlite python manage.py test procurement
DB_ENGINE=sqlite python manage.py test simulation
DB_ENGINE=sqlite python manage.py test assets inventory maintenance dashboard
```

PostgreSQL can also be used to check behavior on the project's default
database:

```bash
python manage.py test
```

PostgreSQL must be available, and its test database user must have permission
to create a temporary database (`CREATEDB`).

## Interpreting results

- `OK`: all discovered tests passed.
- `FAIL`: an assertion failed; review the test name and expected versus actual
  values.
- `ERROR`: an exception occurred during a test or test database setup failed.
- `System check identified no issues`: Django's configuration checks passed;
  this does not replace the test results.

The tests do not connect to external services or a live MQTT broker. Sensor
ingestion is covered by invoking the MQTT message callback with a local fake
client. Model prediction behavior is tested without requiring live sensor
devices or a broker. Training on real historical records should be done
explicitly with `python manage.py train_anomaly_model` after data review.
