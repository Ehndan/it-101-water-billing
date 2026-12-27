# Release and recovery

## Build a review candidate

Use the Python environment from [README](../README.md#fresh-setup). Review the files in `tools/release-files.txt` for secrets, private data and missing additions whenever the project changes. The builder reads those exact working files including untracked changes. It does not inspect their contents for sensitive values.

```powershell
& $python -B tools/build_release.py
Get-FileHash .\dist\*.zip -Algorithm SHA256
```

Record the printed SHA-256 separately and compare it before extraction. Identical inputs produce the same name and existing archives are never overwritten. Extract into a fresh directory and run [isolated tests](TESTING.md) there.

Earlier commits contain local SQLite data and bytecode. Removing files from the Git index leaves that history intact. Keep that history private. For publication, review the extracted tree and initialize a clean repository only after approval. Keep private recovery material separate.

## Configure staging first

Use a dedicated service account with a private writable data directory outside the code and web roots. Follow README steps 1–3 in the extracted folder. Configure these process variables in the service and management shell. Django does not load .env files.

| Variable | Required value |
| --- | --- |
| DJANGO_SETTINGS_MODULE | water_billing_system.production_settings |
| DJANGO_DEBUG | 0 |
| DJANGO_SECRET_KEY | Persistent random secret from private storage, at least 50 characters. Generate a new one with Python secrets.token_urlsafe(64) for a new installation. Preserve the original for existing printed codes. |
| DJANGO_ALLOWED_HOSTS | Exact comma-separated DNS names without scheme, port or wildcard |
| DJANGO_DATABASE_PATH | Absolute path to an existing private SQLite file outside the application. Provision an empty file only for an approved fresh install. Use a disposable copy for upgrade rehearsal. |
| DJANGO_TRUST_PROXY | Default 0. Use 1 only behind a controlled HTTPS terminator that strips incoming X-Forwarded-Proto and sets it itself. Block direct access to the backend. |

Keep Twilio variables unset for rehearsal. Use a production WSGI server targeting `water_billing_system.wsgi:application` behind HTTPS. Server selection and certificates depend on the host. Serve only collected `staticfiles/` under `/static/`. Disable proxy caching for application responses. Validate the [proxy header](https://docs.djangoproject.com/en/5.2/ref/settings/#secure-proxy-ssl-header) and HTTP redirects before increasing the initial five-minute HSTS lifetime. Follow the [Django deployment checklist](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/).

```powershell
& $python -B manage.py check --deploy
& $python -B manage.py migrate --plan
& $python -B manage.py collectstatic --noinput
```

Review every warning. W005 and W021 are expected during staging because subdomain HSTS and preload require domain-owner review. Keep both off until all affected hosts and long-term HTTPS commitments have been verified. Stop on other warnings, errors or unexpected migrations.

After verifying the target, backup and [migration safeguards](TESTING.md#release-checklist), obtain approval before migrating. For a new install follow README steps 5–6, then configure approved rates and staff access. Keep the production environment selected. Never use the local launcher for hosting.

## Acceptance and rollback

- On staging verify HTTPS without redirect loops, static assets, login, staff restrictions, a sample reading, a correction, payment and receipt, public code lookup and both monthly reports. Reconcile report totals with payments. Check simultaneous writes under expected demand before accepting SQLite for shared use.
- Check printed bill and receipt alignment on the intended printer. Simulate notices. Live SMS needs separate authorization and a controlled recipient.
- Before changing an existing installation, pause writers. With approval, preserve the exact working tree including untracked files and private Git history, dependency lock, service configuration, signing key and a consistent SQLite backup using SQLite's backup API. Restrict and encrypt storage outside the project. The local DPAPI file requires the original Windows profile. Verify key recovery separately before moving machines.
- Restore to an isolated directory. Check SQLite integrity and foreign keys, migration state, counts and financial totals, then verify a previously printed code with notifications disabled. Record the verified restore point.
- If rollout fails, stop writes and preserve any new transactions. Reconcile post-cutover activity before restoring the matching code, database, key and settings together. Rebuild static assets and repeat acceptance checks before reopening.
