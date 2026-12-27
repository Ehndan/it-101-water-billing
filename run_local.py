"""Windows development launcher. Never imported by deployment settings."""
import argparse
import ctypes
import os
from pathlib import Path
import secrets
import sys


class Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def dpapi(data, *, encrypt):
    """Use Windows current-user protection with the original signing key format."""
    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.addressof(buffer))
    result = Blob()
    api = ctypes.windll.crypt32
    operation = api.CryptProtectData if encrypt else api.CryptUnprotectData
    if not operation(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(result.data))


def signing_key(fresh):
    path = Path(os.environ["LOCALAPPDATA"]) / "MahayahayWaterBilling" / "local-signing-key.dpapi"
    if not path.exists() and fresh:
        path.parent.mkdir(parents=True, exist_ok=True)
        protected = dpapi(secrets.token_urlsafe(64).encode("utf-16-le"), encrypt=True)
        with path.open("x", encoding="ascii") as output:
            output.write(protected.hex())
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-16" if raw.startswith(b"\xff\xfe") else "utf-8-sig")
        key = dpapi(bytes.fromhex(text), encrypt=False).decode("utf-16-le")
    except (OSError, ValueError):
        sys.exit("Cannot open the local signing key. Restore the original key and Windows profile.")
    if not key:
        sys.exit("The local signing key is empty.")
    return key


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", nargs="?", default="start",
                        choices=["setup", "admin", "start", "check", "migrate"])
    action = parser.parse_args().action
    if sys.version_info[:2] != (3, 13):
        sys.exit("Use Python 3.13 for this local environment.")
    if os.environ.get("DJANGO_SETTINGS_MODULE", "water_billing_system.settings") != "water_billing_system.settings" or os.environ.get("DJANGO_DATABASE_PATH"):
        sys.exit("Open a local CMD window without deployment settings.")
    os.chdir(Path(__file__).resolve().parent)
    fresh = not Path("db.sqlite3").exists()
    if fresh and action != "setup":
        sys.exit("No local database. Run python run_local.py setup first.")
    if not os.environ.get("DJANGO_SECRET_KEY"):
        os.environ["DJANGO_SECRET_KEY"] = signing_key(fresh)
    os.environ.update(DJANGO_DEBUG="1", DJANGO_ALLOWED_HOSTS="localhost,127.0.0.1")
    for name in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_PHONE_NUMBER"):
        os.environ.pop(name, None)

    from manage import main as manage

    def command(*args):
        sys.argv = ["manage.py", *args]
        manage()

    if action == "migrate" or fresh:
        command("migrate", "--noinput")
    elif action == "admin":
        command("createsuperuser")
    elif action == "start":
        command("runserver", "127.0.0.1:8000", "--noreload")
    else:
        command("check")
        command("migrate", "--check")
    if action == "setup":
        if fresh:
            print("Create your first administrator with python manage.py createsuperuser")
        print("Start the site with python run_local.py")


if __name__ == "__main__":
    main()
