"""Run sibling sources against an explicitly configured PostgreSQL test instance."""

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from aiosmtpd.controller import Controller

ROOT = Path(__file__).resolve().parents[1]
SERVICES = {"identity": 8001, "fleet": 8002, "booking": 8003, "payments": 8004, "media": 8005}


class DemoInbox:
    async def handle_DATA(self, server, session, envelope):
        target = ROOT / "evidence" / "mail"
        target.mkdir(parents=True, exist_ok=True)
        (target / f"{time.time_ns()}.eml").write_bytes(envelope.original_content)
        return "250 Stored in the local synthetic inbox"


def environment(name, demo):
    app_env = os.environ.copy()
    for service, port in SERVICES.items():
        app_env[f"{service.upper()}_URL"] = f"http://127.0.0.1:{port}"
    app_env.update({
        "SERVICE_NAME": name,
        "DATABASE_URL": os.environ[f"{name.upper()}_DATABASE_URL"],
        "APP_ORIGIN": os.getenv("APP_ORIGIN", "http://localhost:3000"),
        "DEMO_MODE": "true" if demo else "false",
        "PYTHONPATH": str(ROOT.parent / f"rental-{name}"),
        "PYTHONUNBUFFERED": "1",
    })
    if demo:
        app_env.setdefault("INTERNAL_KEY", "synthetic-native-internal-66c2")
        app_env.setdefault("MEDIA_SIGNING_KEY", "synthetic-native-media-755a")
        app_env.setdefault("PAYWAY_MODE", "fake")
        app_env.setdefault("HOLD_SECONDS", "900")
        app_env.setdefault("MEDIA_QUOTA_BYTES", "104857600")
        app_env.setdefault("SMTP_HOST", "127.0.0.1")
        app_env.setdefault("SMTP_PORT", "11025")
        app_env.setdefault("OBJECT_DIR", str(ROOT / "evidence" / "objects"))
    return app_env


def run(demo, only_migrate):
    processes = []
    smtp = Controller(DemoInbox(), hostname="127.0.0.1", port=11025) if demo and not only_migrate else None
    if smtp:
        smtp.start()
    try:
        for service, port in SERVICES.items():
            folder = ROOT.parent / f"rental-{service}"
            env = environment(service, demo)
            subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True, cwd=folder, env=env)
            if demo and service in ("identity", "fleet"):
                subprocess.run([sys.executable, "-m", "app.seed"], check=True, cwd=folder, env=env)
            if not only_migrate:
                args = ["-m", "uvicorn", "app.main:app", "--port", str(port), "--no-access-log"]
                processes.append(subprocess.Popen([sys.executable, *args], cwd=folder, env=env))
                if service == "payments" and env.get("KHQRPAY_MODE") in {"test", "live"}:
                    processes.append(subprocess.Popen([sys.executable, "-m", "app.reconcile"], cwd=folder, env=env))
        if not only_migrate:
            print("MotoKh backend addresses: " + ", ".join(f"{s}={p}" for s, p in SERVICES.items()), flush=True)
            while all(p.poll() is None for p in processes):
                time.sleep(1)
            raise SystemExit("A backend process stopped")
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            process.wait(timeout=5)
        if smtp:
            smtp.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--migrate-only", action="store_true")
    args = parser.parse_args()
    run(args.demo, args.migrate_only)
