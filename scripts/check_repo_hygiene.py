"""Fail when tracked files could leak secrets, personal data, Gold or raw corpus.

Rules (M0-M1 synthetic-only policy):
- binary/document files (pdf, docx, xlsx, zip, ...) only under fixtures/synthetic/;
- every file under fixtures/synthetic/ is listed in MANIFEST.json with matching SHA-256;
- no .env / key / credential files, no paths that look like raw corpus or Gold exports;
- no tracked file larger than 2 MB.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = "fixtures/synthetic/"
DOCUMENT_SUFFIXES = {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".csv", ".zip", ".pptx", ".jsonl"}
SECRET_NAMES = {".env", "credentials.json", "token.json", "client_secret.json", "id_rsa"}
SECRET_SUFFIXES = {".pem", ".key", ".p12", ".pfx"}
FORBIDDEN_PARTS = {"raw", "gold", "qrels", "input", "corpus", "private", "secrets"}
ALLOWED_META = {f"{FIXTURES}MANIFEST.json", f"{FIXTURES}registry.json"}
MAX_BYTES = 2 * 1024 * 1024


def tracked_files() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True
    ).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def main() -> int:
    problems: list[str] = []
    files = tracked_files()
    manifest = json.loads((ROOT / FIXTURES / "MANIFEST.json").read_text("utf-8"))
    listed = {f"{FIXTURES}{e['path']}": e["sha256"] for e in manifest["files"]}

    for rel in files:
        path = Path(rel)
        lower_parts = {p.lower() for p in path.parts[:-1]}
        if path.name in SECRET_NAMES or path.suffix in SECRET_SUFFIXES:
            problems.append(f"{rel}: secret-like file must not be tracked")
        if path.name.startswith(".env") and path.name != ".env.example":
            problems.append(f"{rel}: environment file must not be tracked")
        if lower_parts & FORBIDDEN_PARTS:
            problems.append(f"{rel}: path looks like raw corpus / Gold / private data")
        if (ROOT / rel).stat().st_size > MAX_BYTES:
            problems.append(f"{rel}: larger than {MAX_BYTES} bytes")
        if rel.startswith(FIXTURES):
            if rel in ALLOWED_META:
                continue
            digest = hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()
            if listed.get(rel) != digest:
                problems.append(f"{rel}: fixture missing from MANIFEST.json or SHA differs")
        elif path.suffix.lower() in DOCUMENT_SUFFIXES:
            problems.append(f"{rel}: document/data file outside {FIXTURES}")

    for rel in listed:
        if rel not in files:
            problems.append(f"{rel}: listed in MANIFEST.json but not tracked")

    for p in problems:
        print(f"HYGIENE FAIL {p}")
    print(f"checked {len(files)} tracked files, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
