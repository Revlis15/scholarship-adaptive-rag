"""OPS-01 / D6: reader credential rotation probe for scholarlens_synth (run through the job
scholarlens-db-check, identity sl-migrator, which may access both versions of
synth-reader-password). Each version's password is read from Secret Manager inside the container
and used once; no password, DSN or secret value is printed. Expected after the rotation: version
1 is refused, version 2 logs in, the reader cannot write, and every open reader session started
after the rotation (no pool of an old revision survives).

The wrapper prepends PROJECT and ROTATED_AT (ISO time of the role bootstrap) to this code.
"""

import base64
import json
import os
import urllib.request

import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo

PROJECT = globals().get("PROJECT", "")
ROTATED_AT = globals().get("ROTATED_AT", "")
INDEX_ID = "dev-synthetic-v2-e50dce2"
BASE = conninfo_to_dict(os.environ["SARAG_RAG_DATABASE_URL"])
META = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"


def token():
    req = urllib.request.Request(META, headers={"Metadata-Flavor": "Google"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.load(r)["access_token"]


def secret(name, version, bearer):
    url = (
        f"https://secretmanager.googleapis.com/v1/projects/{PROJECT}/secrets/{name}"
        f"/versions/{version}:access"
    )
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {bearer}"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return base64.b64decode(json.load(r)["payload"]["data"]).decode()


def attempt(password, db):
    info = dict(BASE, user="sl_synth_reader", password=password, dbname=db)
    try:
        with psycopg.connect(make_conninfo(**info), connect_timeout=10, autocommit=True) as c:
            res = {"login": "ok", "user": c.execute("SELECT current_user").fetchone()[0]}
            try:
                c.execute("UPDATE rag.indexes SET state = state WHERE false")
                res["write"] = "allowed"
            except psycopg.Error as error:
                res["write"] = type(error).__name__
            return res
    except psycopg.Error as error:
        return {
            "login": "refused",
            "error": type(error).__name__,
            "password_auth_failed": "password authentication failed" in str(error),
        }


bearer = token()
out = {}
for version in ("1", "2"):
    out[f"v{version}_synth"] = attempt(
        secret("synth-reader-password", version, bearer), "scholarlens_synth"
    )
with psycopg.connect(make_conninfo(**dict(BASE, dbname="scholarlens_synth")), autocommit=True) as c:
    out["reader_sessions"] = c.execute(
        "SELECT application_name, backend_start, backend_start > %s::timestamptz AS after_rotation"
        " FROM pg_stat_activity WHERE usename = 'sl_synth_reader' ORDER BY backend_start",
        (ROTATED_AT,),
    ).fetchall()
    out["index"] = c.execute(
        "SELECT state, binding_sha256, member_digest FROM rag.indexes WHERE index_id = %s",
        (INDEX_ID,),
    ).fetchone()
print(json.dumps({"severity": "INFO", "message": "ops01 reader probe", **out}, default=str))
