"""OPS-01 (synthetic database scholarlens_synth): the secrets the e50dce2 contract adds, run once by
the owner account after approval. Values are generated here and piped to Secret Manager; nothing is
printed or written to disk, and no existing secret value is read.

  new   synth-replay-password, synth-api-replay-database-url      API replay role (C2)
  new   synth-approver-password, synth-approver-database-url      seal approval authority (F1-A)
  v2    synth-reader-password, synth-api-database-url             reader rotation: API revisions
                                                                  pinned to :1 lose database access

Idempotent: a secret that exists is left alone; the reader rotation is added only while both reader
secrets have exactly one version (they must change together). Account, project and Cloud SQL
connection come from scripts/gcp/config.local.ps1 values passed in the environment
(SL_GCP_ACCOUNT, SL_GCP_PROJECT, SL_GCP_REGION).

    python scripts/gcp/make_ops01_secrets.py [--dry-run]
"""

import os
import secrets
import shutil
import subprocess
import sys

GCLOUD = shutil.which("gcloud") or "gcloud"
PROJECT = os.environ["SL_GCP_PROJECT"]
BASE = [f"--account={os.environ['SL_GCP_ACCOUNT']}", f"--project={PROJECT}"]
SOCKET = f"/cloudsql/{PROJECT}:{os.environ.get('SL_GCP_REGION', 'asia-southeast1')}:sl-dev-pg"
DB = "scholarlens_synth"
LABELS = "--labels=app=scholarlens,phase=ops01,scope=synthetic"


def gcloud(*args, data=None):
    return subprocess.run([GCLOUD, *BASE, *args], input=data, capture_output=True, check=False)


def exists(name):
    return gcloud("secrets", "describe", name, "--format=value(name)").returncode == 0


def versions(name):
    r = gcloud("secrets", "versions", "list", name, "--format=value(name)")
    return [v for v in r.stdout.decode().split() if v]


def dsn(user, password):
    return f"postgresql://{user}:{password}@/{DB}?host={SOCKET}"


def main():
    dry = "--dry-run" in sys.argv
    pw = {r: secrets.token_urlsafe(24) for r in ("replay", "approver", "reader")}
    new = {
        "synth-replay-password": pw["replay"],
        "synth-api-replay-database-url": dsn("sl_synth_replay", pw["replay"]),
        "synth-approver-password": pw["approver"],
        "synth-approver-database-url": dsn("sl_synth_approver", pw["approver"]),
    }
    pairs = [
        ("synth-replay-password", "synth-api-replay-database-url"),
        ("synth-approver-password", "synth-approver-database-url"),
    ]
    for a, b in pairs:  # a password and the DSN that embeds it are created together or not at all
        if exists(a) != exists(b):
            print(f"refused: only one of {a} / {b} exists")
            return 1
    for name, value in new.items():
        if exists(name):
            print(name, "exists (unchanged)")
            continue
        if dry:
            print(name, "would be created")
            continue
        r = gcloud(
            "secrets",
            "create",
            name,
            "--replication-policy=automatic",
            LABELS,
            "--data-file=-",
            data=value.encode(),
        )
        print(name, "created" if r.returncode == 0 else f"FAILED ({r.returncode})")
    reader = {
        "synth-reader-password": pw["reader"],
        "synth-api-database-url": dsn("sl_synth_reader", pw["reader"]),
    }
    counts = {n: len(versions(n)) for n in reader}
    if all(c == 1 for c in counts.values()):
        for name, value in reader.items():
            if dry:
                print(name, "would get version 2")
                continue
            r = gcloud("secrets", "versions", "add", name, "--data-file=-", data=value.encode())
            print(name, "version added" if r.returncode == 0 else f"FAILED ({r.returncode})")
    else:
        print("reader rotation skipped: versions", counts)
    return 0


if __name__ == "__main__":
    sys.exit(main())
