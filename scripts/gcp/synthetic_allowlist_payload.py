"""OPS-01 operator tool: the UNSIGNED allowlist payload (sarag-elt-allowlist-v2) for the tracked
dev-synthetic fixtures, bound to exact manifest bytes, one pipeline build and one NEW index ID.

    uv run python scripts/gcp/synthetic_allowlist_payload.py --manifest <local copy of the exact
        manifest bytes in the raw store> --manifest-key raw/manifests/<name>.json
        --namespace raw/<label>/ --index-id <new versioned id> --pipeline smoke-hashing
        --allowlist-id <id> --valid-hours 48 --out <payload.json>

The owner then signs it offline (``sarag-job sign-allowlist``); the private key never reaches this
tool, a job or the cloud. Synthetic only: every ADMITTED document must be a tracked fixture byte
string (``sarag.jobs.synthetic_registry``), otherwise the tool refuses. Corpus data is out of scope.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sarag.jobs.cli import load_pipeline
from sarag.jobs.elt import SourceManifest, default_parsers, parser_key
from sarag.jobs.synthetic_registry import SYNTHETIC_FIXTURE_SHA256


def build(args: argparse.Namespace) -> dict:
    data = Path(args.manifest).read_bytes()
    manifest = SourceManifest.model_validate_json(data)
    admitted = [d for d in manifest.documents if d.admission == "ADMITTED"]
    if not admitted or any(d.sha256 not in SYNTHETIC_FIXTURE_SHA256 for d in admitted):
        raise SystemExit("refused: not a tracked synthetic fixture manifest")
    if not args.namespace.startswith("raw/") or not all(
        d.raw_key.startswith(args.namespace) for d in admitted
    ):
        raise SystemExit("refused: every admitted document must be under the namespace")
    if not 1 <= args.valid_hours <= 168:
        raise SystemExit("refused: --valid-hours must be 1..168")
    now = datetime.now(UTC).replace(microsecond=0)
    return {
        "schema": "sarag-elt-allowlist-v2",
        "allowlist_id": args.allowlist_id,
        "corpus_label": manifest.corpus_label,
        "corpus_class": "synthetic",
        "namespace": args.namespace,
        "approval_epoch": args.epoch,
        "issued_at": (now - timedelta(minutes=5)).isoformat(),
        "expires_at": (now + timedelta(hours=args.valid_hours)).isoformat(),
        "binding": {
            "manifest_key": args.manifest_key,
            "manifest_sha256": hashlib.sha256(data).hexdigest(),
            "pipeline_config_hash": load_pipeline(args.pipeline).config_hash,
            "index_id": args.index_id,
        },
        "parsers": {mime: parser_key(a) for mime, a in default_parsers().items()},
        "entries": [
            {
                "document_id": d.document_id,
                "input_ref": d.raw_key,
                "sha256": d.sha256,
                "mime": d.mime,
                "edition": d.metadata.edition,
                "admission": "ADMITTED",
                "privacy": "APPROVED",
            }
            for d in admitted
        ],
    }


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--manifest", required=True)
    p.add_argument("--manifest-key", required=True)
    p.add_argument("--namespace", required=True)
    p.add_argument("--index-id", required=True)
    p.add_argument("--pipeline", default="smoke-hashing")
    p.add_argument("--allowlist-id", required=True)
    p.add_argument("--epoch", type=int, default=1)
    p.add_argument("--valid-hours", type=int, default=48)
    p.add_argument("--out", required=True)
    args = p.parse_args()
    payload = build(args)
    with open(args.out, "x", encoding="utf-8") as handle:  # never overwrite a payload
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    print(
        json.dumps(
            {
                "payload": args.out,
                "index_id": args.index_id,
                "manifest_sha256": payload["binding"]["manifest_sha256"],
                "documents": len(payload["entries"]),
                "expires_at": payload["expires_at"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
