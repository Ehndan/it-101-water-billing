# Run Water Billing in Windows Command Prompt

Install 64-bit Python 3.13 with pip and the Python launcher. Download and extract the repository, or clone it with Git. Open the folder containing `manage.py` in File Explorer, type `cmd` in the address bar and press Enter.

## First run on a new installation

Run these commands one at a time. Setup needs internet access to install dependencies.

```cmd
run-local.cmd setup
run-local.cmd admin
run-local.cmd
```

Follow the administrator prompts. The password stays invisible while you type. Open **http://127.0.0.1:8000/** and sign in with the account you created. The database starts empty. Configure an approved water rate before issuing bills.

## Every later visit

```cmd
run-local.cmd
```

Keep CMD open. Press Ctrl+C to stop the server. Stop any other server using port 8000 first. No environment activation is required.

## Existing installations

Run `run-local.cmd setup` once to prepare the local environment. Skip `admin` if you already have an account. Setup checks an existing database without applying migrations. If migrations are pending, follow the [backup and upgrade checklist](docs/TESTING.md#release-checklist) before running `run-local.cmd migrate`. Use `run-local.cmd check` to verify setup.

The launcher uses a project-local `.venv` and `db.sqlite3`. It reuses the Windows profile's protected signing key at `%LOCALAPPDATA%\MahayahayWaterBilling\local-signing-key.dpapi` or creates one on a fresh installation. An explicitly set `DJANGO_SECRET_KEY` takes precedence and must remain consistent on every run. Preserve the original key and Windows profile for existing printed codes. Never share the key or database.

For local demonstrations only. Debug mode is on, access is limited to this computer and live SMS is disabled.
