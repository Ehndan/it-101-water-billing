"""Isolated settings for the regression suite. No persistent application data."""
import secrets

from .settings import *  # noqa: F403

SECRET_KEY = secrets.token_urlsafe(48)
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
TWILIO_ACCOUNT_SID = TWILIO_AUTH_TOKEN = TWILIO_PHONE_NUMBER = ""
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
