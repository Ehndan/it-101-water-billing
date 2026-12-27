"""Opt-in HTTPS deployment settings. See RELEASE.md."""
import os
import re
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F403


if os.environ.get("DJANGO_DEBUG", "0") != "0":
    raise ImproperlyConfigured("Production requires DJANGO_DEBUG=0.")
if len(SECRET_KEY) < 50 or len(set(SECRET_KEY)) < 5 or SECRET_KEY.startswith("django-insecure-"):
    raise ImproperlyConfigured("Set a strong, persistent DJANGO_SECRET_KEY.")

if not os.environ.get("DJANGO_ALLOWED_HOSTS") or not ALLOWED_HOSTS or any(
    host.lower() in {"localhost", "127.0.0.1", "0.0.0.0"}
    or not re.fullmatch(r"[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+", host)
    for host in ALLOWED_HOSTS
):
    raise ImproperlyConfigured("Set explicit deployment hostnames in DJANGO_ALLOWED_HOSTS.")

db_path = Path(os.environ.get("DJANGO_DATABASE_PATH", ""))
if not db_path.is_absolute() or not db_path.is_file() or db_path.resolve().is_relative_to(BASE_DIR):
    raise ImproperlyConfigured("Choose an existing absolute SQLite file outside the application.")
DATABASES = {"default": {**DATABASES["default"], "NAME": db_path.resolve()}}

SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 300
if os.environ.get("DJANGO_TRUST_PROXY") == "1":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
