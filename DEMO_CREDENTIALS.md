# IIAMS – Demo Login Credentials

All demo accounts use the same password.

**Default Password:** Iiams@2026

| Username | Role |
|---|---|
| admin | System Administrator |
| manager | Manager |
| warehouse | Warehouse Staff |
| procurement | Procurement Staff |
| technician | Technician |
| auditor | Auditor |

## Notes
- The password comes from `DEMO_PASSWORD` in `.env`. Docker and the local setup create the accounts with it on first start.
- To use the supplied database file instead, restore `iiams_database.sql` (see RESTORE.md).
- Change the password before any real deployment (`python manage.py changepassword <username>`).
