"""Fail when tracked files could leak secrets, personal data, Gold or raw corpus.

Rules (M0-M1 synthetic-only policy):
- binary/document files (pdf, docx, xlsx, zip, ...) only under fixtures/synthetic/;
- every file under fixtures/synthetic/ is listed in MANIFEST.json with matching SHA-256;
- no .env / key / credential files, no paths that look like raw corpus or Gold exports;
- no tracked file larger than 2 MB.

Real metadata exception (R3): files under web/content/ are checked from the Git index, so the
bytes checked are the bytes a commit would store. They must validate against
web/content/hust_r3/schema.json and url-policy.json and match SNAPSHOT_MANIFEST.json. The digest
of the whole snapshot is recomputed from those bytes and must equal the digest pinned by the owner
decision in docs/decisions/R3_METADATA_EXCEPTION.md. The manifest cannot declare its own approval.
The gate checks the record, not who wrote it: it does not authenticate the owner. Zero problems
here does not approve anything: the decision file is the approval.

One more file is allowed there: web/content/source-titles.json, the display names of the sources. It
holds IDs and names only, every name marked approved; anything else in it fails the check.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
R3_CONTENT = "web/content/hust_r3/"
R3_COMPONENTS = ("data.json", "overlay.json", "schema.json", "url-policy.json")
R3_MANIFEST = "SNAPSHOT_MANIFEST.json"
R3_FILES = {*R3_COMPONENTS, R3_MANIFEST}
SYNTHETIC_CONTENT = "web/content/dev_synthetic/"
SOURCE_TITLES = "web/content/source-titles.json"
SOURCE_ID = re.compile(r"[A-Z][A-Z0-9]*(-[A-Z0-9]+)+")
R3_MANIFEST_KEYS = {
    "snapshotVersion",
    "schemaVersion",
    "digestFormat",
    "status",
    "sourceSha256",
    "files",
    "controlledDelta",
    "snapshotSha256",
}
R3_MANIFEST_STATUS = "CANDIDATE"
R3_SCHEMA_VERSION = "hust-r3-metadata/1"
R3_DIGEST_FORMAT = "hust-r3-snapshot-digest/1"
R3_DECISION = "docs/decisions/R3_METADATA_EXCEPTION.md"
R3_DECISION_FORMAT = "hust-r3-metadata-decision/1"
R3_DECISION_SCOPE = "hust-r3-ui-metadata-only/1"
R3_DECISION_BEGIN = "<!-- R3-DECISION-BEGIN -->"
R3_DECISION_END = "<!-- R3-DECISION-END -->"
R3_DECISION_SINGLE_KEYS = {
    "Decision-Format",
    "Decision-ID",
    "Status",
    "Scope",
    "Snapshot-Version",
    "Schema-Version",
    "Digest-Format",
    "Snapshot-SHA256",
    "Approved-By",
    "Approved-On",
    "Decision-Source",
    "Approval-Form",
}
PENDING = "PENDING_OWNER_APPROVAL"
LINK_OR_CONTACT = re.compile(r"://|\bwww\.|@|sharepoint\.com|1drv\.ms", re.IGNORECASE)
ACCESS_MARKERS = (
    b"sharepoint.com",
    b"1drv.ms",
    b"onedrive.live.com",
    b"action=downloadfile",
    b"fname=",
)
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


def index_bytes(rel: str) -> bytes | None:
    """The staged bytes of a path: what a commit stores, not what the working tree holds."""
    result = subprocess.run(["git", "show", f":{rel}"], cwd=ROOT, capture_output=True)
    return result.stdout if result.returncode == 0 else None


def _check_value(value: Any, node: dict[str, Any], schema: dict[str, Any], path: str) -> list[str]:
    if "$ref" in node:
        node = schema["definitions"][node["$ref"]]
    if value is None and node.get("nullable"):
        return []
    kind = node["type"]
    problems: list[str] = []
    if kind == "object":
        if not isinstance(value, dict):
            return [f"{path}: expected object"]
        problems += [f"{path}.{k}: field not in schema" for k in value if k not in node["fields"]]
        for key, child in node["fields"].items():
            if key in value:
                problems += _check_value(value[key], child, schema, f"{path}.{key}")
            elif not child.get("optional"):
                problems.append(f"{path}.{key}: missing")
    elif kind == "array":
        if not isinstance(value, list):
            return [f"{path}: expected array"]
        for i, item in enumerate(value):
            problems += _check_value(item, node["items"], schema, f"{path}[{i}]")
    elif kind == "map":
        if not isinstance(value, dict):
            return [f"{path}: expected object"]
        for key, item in value.items():
            problems += _check_value(item, node["values"], schema, f"{path}.{key}")
    elif kind == "int":
        if not isinstance(value, int) or isinstance(value, bool):
            problems.append(f"{path}: expected int")
    elif kind == "bool":
        if not isinstance(value, bool):
            problems.append(f"{path}: expected bool")
    elif not isinstance(value, str):
        problems.append(f"{path}: expected {kind}")
    elif kind == "string" and LINK_OR_CONTACT.search(value):
        problems.append(f"{path}: link or contact text outside a reviewed url field")
    return problems


def _check_urls(docs: list[dict[str, Any]], policy: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    entries = policy["entries"]
    for doc in docs:
        doc_id, url = doc.get("id"), doc.get("url")
        entry = entries.get(doc_id)
        if url is None:
            if entry and entry["decision"] == "ALLOW":
                problems.append(f"docs/{doc_id}: policy allows a URL but the record has none")
            if doc.get("linkAudit") is not None:
                problems.append(f"docs/{doc_id}: link audit status without a link")
        elif not isinstance(url, str):
            continue  # the schema check reports the wrong type
        elif not entry:
            problems.append(f"docs/{doc_id}: URL has no policy entry")
        elif entry["decision"] != "ALLOW":
            problems.append(f"docs/{doc_id}: URL is withheld by policy but present")
        elif entry["sha256"] != hashlib.sha256(url.encode("utf-8")).hexdigest():
            problems.append(f"docs/{doc_id}: URL differs from the reviewed one")
        else:
            audit = entry.get("audit") or {}
            if audit.get("status") not in ("VERIFIED", "NOT_VERIFIED"):
                problems.append(f"docs/{doc_id}: allowed URL has no audit status in the policy")
            elif doc.get("linkAudit") != {
                "status": audit["status"],
                "date": audit.get("date"),
                "reasonCode": audit.get("reasonCode"),
            }:
                problems.append(f"docs/{doc_id}: link audit status differs from the policy")
    known = {doc.get("id") for doc in docs}
    problems += [f"policy/{i}: source is not in the snapshot" for i in entries if i not in known]
    for doc_id in policy["mustWithhold"]:
        if entries.get(doc_id, {}).get("decision") != "WITHHOLD":
            problems.append(f"policy/{doc_id}: must be WITHHOLD")
    return problems


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate JSON key")
    return dict(pairs)


def _strict_json(blob: bytes) -> Any:
    return json.loads(blob, object_pairs_hook=_reject_duplicate_keys)


def snapshot_digest(
    component_hashes: dict[str, str],
    snapshot_version: str,
    schema_version: str,
    source_sha256: str,
    controlled_delta: Any,
) -> str:
    """Format hust-r3-snapshot-digest/1: SHA-256 of canonical JSON (sorted keys, no spaces, UTF-8).

    Every component must be present. web/scripts/snapshot-digest.mjs implements the same format;
    both sides pin one test vector.
    """
    components = {f"{R3_CONTENT}{name}": component_hashes[name] for name in R3_COMPONENTS}
    document = {
        "digestFormat": R3_DIGEST_FORMAT,
        "components": components,
        "snapshotVersion": snapshot_version,
        "schemaVersion": schema_version,
        "sourceSha256": source_sha256,
        "controlledDelta": controlled_delta,
    }
    canonical = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _unsafe_content_path(rel: str) -> bool:
    parts = rel.split("/")
    return "\\" in rel or ".." in parts or "." in parts or "" in parts or not rel.isascii()


def _check_manifest(manifest: Any) -> list[str]:
    name = f"{R3_CONTENT}{R3_MANIFEST}"
    if not isinstance(manifest, dict) or set(manifest) != R3_MANIFEST_KEYS:
        return [f"{name}: fields differ from the expected set"]
    problems: list[str] = []
    if manifest["status"] != R3_MANIFEST_STATUS:
        problems.append(f"{name}: status must stay {R3_MANIFEST_STATUS}; approval is not kept here")
    if manifest["digestFormat"] != R3_DIGEST_FORMAT:
        problems.append(f"{name}: unknown digest format")
    if manifest["schemaVersion"] != R3_SCHEMA_VERSION:
        problems.append(f"{name}: unknown schema version")
    files = manifest["files"]
    if not isinstance(files, dict) or set(files) != set(R3_COMPONENTS):
        problems.append(f"{name}: file list differs from the snapshot components")
    return problems


def _parse_decision(text: str) -> tuple[dict[str, str], dict[str, str], list[str]]:
    """The fields of the single machine-readable block, the component hashes, and any defects."""
    lines = [line.strip() for line in text.splitlines()]
    if lines.count(R3_DECISION_BEGIN) != 1 or lines.count(R3_DECISION_END) != 1:
        return {}, {}, ["exactly one decision block is required"]
    start, end = lines.index(R3_DECISION_BEGIN), lines.index(R3_DECISION_END)
    if end < start:
        return {}, {}, ["exactly one decision block is required"]
    fields: dict[str, str] = {}
    components: dict[str, str] = {}
    defects: list[str] = []
    for line in lines[start + 1 : end]:
        if not line or line.startswith("```"):
            continue
        key, separator, value = line.partition(": ")
        value = value.strip()
        if not separator or not value:
            defects.append(f"unreadable or empty line for {key.rstrip(':')}")
        elif key == "Component-SHA256":
            path, _, digest = value.partition(" ")
            if path in components:
                defects.append(f"duplicate component {path}")
            components[path] = digest.strip()
        elif key not in R3_DECISION_SINGLE_KEYS:
            defects.append(f"unknown field {key}")
        elif key in fields:
            defects.append(f"duplicate field {key}")
        else:
            fields[key] = value
    defects += [f"missing field {k}" for k in sorted(R3_DECISION_SINGLE_KEYS - set(fields))]
    return fields, components, defects


def _decision_defects(
    decision: bytes | None, digest: str, version: str, hashes: dict[str, str]
) -> list[str]:
    """Why the decision file does not approve this snapshot. Empty means it does."""
    if decision is None:
        return ["file is missing"]
    fields, components, defects = _parse_decision(decision.decode("utf-8", "replace"))
    if not fields:
        return defects
    expected = {
        "Decision-Format": R3_DECISION_FORMAT,
        "Decision-ID": "F-01",
        "Status": "OWNER_APPROVED",
        "Scope": R3_DECISION_SCOPE,
        "Snapshot-Version": version,
        "Schema-Version": R3_SCHEMA_VERSION,
        "Digest-Format": R3_DIGEST_FORMAT,
        "Snapshot-SHA256": digest,
    }
    defects += [
        f"{key} does not match this snapshot or format"
        for key, value in expected.items()
        if key in fields and fields[key] != value
    ]
    if components != {f"{R3_CONTENT}{name}": hashes[name] for name in R3_COMPONENTS}:
        defects.append("Component-SHA256 lines do not match this snapshot")
    for key in ("Approved-By", "Decision-Source", "Approval-Form"):
        if key in fields and fields[key] == PENDING:
            defects.append(f"{key} is still pending")
    on = fields.get("Approved-On", "")
    if on and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", on):
        defects.append("Approved-On must be a date")
    return defects


def _check_source_titles(blob: bytes | None) -> list[str]:
    """Display names only: no link, no contact, no other field, and no name still waiting."""
    try:
        file = _strict_json(blob or b"")
    except ValueError:
        return [f"{SOURCE_TITLES}: invalid JSON"]
    if (
        not isinstance(file, dict)
        or set(file) != {"note", "titles"}
        or not isinstance(file["note"], str)
        or not isinstance(file["titles"], dict)
    ):
        return [f"{SOURCE_TITLES}: fields differ"]
    problems = []
    for source, entry in file["titles"].items():
        if not SOURCE_ID.fullmatch(source):
            problems.append(f"{SOURCE_TITLES}: a key is not a source ID")
        elif not isinstance(entry, dict) or set(entry) != {"title", "approved"}:
            problems.append(f"{SOURCE_TITLES}: {source}: fields differ")
        elif entry["approved"] is not True:
            problems.append(f"{SOURCE_TITLES}: {source}: name not approved")
        elif (
            not isinstance(entry["title"], str)
            or not 1 <= len(entry["title"].strip()) <= 160
            or re.search(r"https?:|www\.|@|[\x00-\x1f]", entry["title"], re.IGNORECASE)
        ):
            problems.append(f"{SOURCE_TITLES}: {source}: not a plain name")
    return problems


def check_r3_metadata(files: list[str], read: Callable[[str], bytes | None]) -> list[str]:
    """Rules for real metadata. `read` returns the bytes a commit would store for a path."""
    # Phase 7: the generated SYNTHETIC dev profile (web/scripts/make-dev-synthetic.mjs) may hold
    # exactly the same five file names; its own --check keeps it in step with the generator.
    content = [
        rel
        for rel in files
        if rel.startswith("web/content/")
        and not (rel.startswith(SYNTHETIC_CONTENT) and rel[len(SYNTHETIC_CONTENT) :] in R3_FILES)
        and rel != SOURCE_TITLES
    ]
    problems = _check_source_titles(read(SOURCE_TITLES)) if SOURCE_TITLES in files else []
    if not content:
        return problems
    problems += [
        f"{rel}: file not allowed under web/content"
        for rel in content
        if _unsafe_content_path(rel)
        or not rel.startswith(R3_CONTENT)
        or rel[len(R3_CONTENT) :] not in R3_FILES
    ]
    blobs = {name: read(f"{R3_CONTENT}{name}") for name in sorted(R3_FILES)}
    missing = [name for name, blob in blobs.items() if blob is None]
    if missing:
        return [*problems, *(f"{R3_CONTENT}{name}: must be tracked" for name in missing)]
    try:
        manifest, schema, policy, data, overlay = (
            _strict_json(blobs[name] or b"")
            for name in (R3_MANIFEST, "schema.json", "url-policy.json", "data.json", "overlay.json")
        )
    except ValueError:
        return [*problems, f"{R3_CONTENT}: invalid JSON"]

    manifest_problems = _check_manifest(manifest)
    problems += manifest_problems
    if any("fields differ" in p or "file list differs" in p for p in manifest_problems):
        return problems  # nothing below can be read from this manifest

    # Hashes always come from the bytes. Hash fields in the manifest are only compared to them.
    hashes = {name: hashlib.sha256(blobs[name] or b"").hexdigest() for name in R3_COMPONENTS}
    for name in R3_COMPONENTS:
        if manifest["files"][name] != hashes[name]:
            problems.append(f"{R3_CONTENT}{name}: SHA-256 differs from {R3_MANIFEST}")
    digest = snapshot_digest(
        hashes,
        manifest["snapshotVersion"],
        manifest["schemaVersion"],
        manifest["sourceSha256"],
        manifest["controlledDelta"],
    )
    if manifest["snapshotSha256"] != digest:
        problems.append(f"{R3_CONTENT}{R3_MANIFEST}: snapshotSha256 differs from the actual bytes")

    try:
        if schema["schemaVersion"] != R3_SCHEMA_VERSION:
            problems.append(f"{R3_CONTENT}schema.json: unknown schema version")
        if sorted(schema["snapshotComponents"]) != sorted(R3_COMPONENTS):
            problems.append(f"{R3_CONTENT}schema.json: snapshot components differ")
        problems += _check_value(data, schema["data"], schema, "data")
        problems += _check_value(overlay, schema["overlay"], schema, "overlay")
        if isinstance(data.get("docs"), list) and all(isinstance(d, dict) for d in data["docs"]):
            problems += _check_urls(data["docs"], policy)
    except (KeyError, TypeError, AttributeError):
        problems.append(f"{R3_CONTENT}: schema, policy or data has an unexpected shape")
    for name in R3_COMPONENTS:
        lowered = (blobs[name] or b"").lower()
        for marker in ACCESS_MARKERS:
            if marker in lowered:
                problems.append(f"{R3_CONTENT}{name}: holds an access-carrying link marker")

    # Compared with the digest recomputed above, never with a value the manifest declares.
    defects = _decision_defects(read(R3_DECISION), digest, manifest["snapshotVersion"], hashes)
    if defects:
        problems.append(
            f"{R3_CONTENT}: no owner decision in {R3_DECISION} for this snapshot: "
            + "; ".join(defects)
        )
    return problems


def check_r3_worktree(root: Path = ROOT) -> list[str]:
    """The same R3 rules on the bytes on disk: what a deploy build compiles, with no Git index."""

    def read(rel: str) -> bytes | None:
        path = root / rel
        return path.read_bytes() if path.is_file() else None

    content = root / "web" / "content"
    files = sorted(p.relative_to(root).as_posix() for p in content.rglob("*") if p.is_file())
    if not files:
        return ["web/content: a deploy build needs the metadata snapshot"]
    return check_r3_metadata(files, read)


def main() -> int:
    if "--r3-worktree" in sys.argv[1:]:
        gate_problems = check_r3_worktree()
        for problem in gate_problems:
            print(f"R3 DEPLOY GATE FAIL {problem}")
        if not gate_problems:
            print("R3 deploy gate: this snapshot has a matching owner decision")
        return 1 if gate_problems else 0
    problems: list[str] = []
    files = tracked_files()
    problems += check_r3_metadata(files, index_bytes)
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
