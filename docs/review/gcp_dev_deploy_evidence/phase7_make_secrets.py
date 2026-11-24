"""Phase 7: create the secrets of the synthetic database scholarlens_synth (run once, by the owner
account). Values are generated here and piped to Secret Manager; nothing is printed or written to
disk. Existing secrets are left untouched (a new password would no longer match the database role).
The sl_migrator password is read from the existing secret sql-migrator-password.
"""

import secrets
import shutil
import subprocess
import sys

GCLOUD = shutil.which("gcloud") or "gcloud"
BASE = ["--account=nguyenxnghia151@gmail.com", "--project=scholarlens-dev"]
DB = "scholarlens_synth"
SOCKET = "/cloudsql/scholarlens-dev:asia-southeast1:sl-dev-pg"


def gcloud(*args: str, data: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([GCLOUD, *BASE, *args], input=data, capture_output=True, check=False)


def exists(name: str) -> bool:
    return gcloud("secrets", "describe", name, "--format=value(name)").returncode == 0


def create(name: str, value: str) -> str:
    if exists(name):
        return "exists (unchanged)"
    r = gcloud(
        "secrets", "create", name, "--replication-policy=automatic",
        "--labels=app=scholarlens,phase=phase7,scope=synthetic", "--data-file=-",
        data=value.encode("utf-8"),
    )
    return "created" if r.returncode == 0 else f"FAILED ({r.returncode})"


def dsn(user: str, password: str) -> str:
    return f"postgresql://{user}:{password}@/{DB}?host={SOCKET}"


def main() -> int:
    migrator = gcloud("secrets", "versions", "access", "1", "--secret=sql-migrator-password")
    if migrator.returncode != 0:
        print("cannot read sql-migrator-password")
        return 1
    migrator_pw = migrator.stdout.decode("utf-8").strip()
    pw = {r: secrets.token_urlsafe(24) for r in ("app", "rag", "reader")}
    plan = {
        "synth-app-password": pw["app"],
        "synth-rag-password": pw["rag"],
        "synth-reader-password": pw["reader"],
        "synth-migrate-database-url": dsn("sl_migrator", migrator_pw),
        "synth-web-database-url": dsn("sl_synth_app", pw["app"]),
        "synth-rag-database-url": dsn("sl_synth_rag", pw["rag"]),
        "synth-api-database-url": dsn("sl_synth_reader", pw["reader"]),
        "synth-nextauth-secret": secrets.token_urlsafe(48),
        "synth-api-assertion-key": secrets.token_urlsafe(48),
    }
    # The three passwords and the DSNs that embed them must be created together.
    linked = [n for n in plan if n != "synth-nextauth-secret" and n != "synth-api-assertion-key"]
    present = [n for n in linked if exists(n)]
    if present and len(present) != len(linked):
        print("partial set exists; refusing to create mismatched passwords:", present)
        return 1
    for name, value in plan.items():
        print(name, create(name, value))
    return 0


if __name__ == "__main__":
    sys.exit(main())
