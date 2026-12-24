"""R3 metadata rules of scripts/check_repo_hygiene.py, on made-up data only.

Every decision here is a synthetic in-memory fixture. None is an owner decision, and none is
written to the approval path.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[1]
PREFIX = "web/content/hust_r3/"
DECISION = "docs/decisions/R3_METADATA_EXCEPTION.md"
MANIFEST = f"{PREFIX}SNAPSHOT_MANIFEST.json"
OVERLAY = f"{PREFIX}overlay.json"
DATA = f"{PREFIX}data.json"
GOOD_URL = "https://example.edu/notice?id=45"
LINK_AUDIT = {"status": "VERIFIED", "date": "2000-01-01", "reasonCode": None}
# The same value is pinned in web/tests/snapshot-digest.test.mjs.
VECTOR_DIGEST = "e74355dc3480e5425401b8b19f405413e87d2d688b74892b435125bdc6f05e9e"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_repo_hygiene", REPO / "scripts" / "check_repo_hygiene.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


hygiene = _load()
SCHEMA: dict[str, Any] = {
    "schemaVersion": hygiene.R3_SCHEMA_VERSION,
    "snapshotComponents": list(hygiene.R3_COMPONENTS),
    "definitions": {},
    "data": {
        "type": "object",
        "fields": {
            "docs": {
                "type": "array",
                "items": {
                    "type": "object",
                    "fields": {
                        "id": {"type": "string"},
                        "title": {"type": "string"},
                        "pages": {"type": "int", "nullable": True},
                        "url": {"type": "url", "nullable": True},
                        "linkAudit": {
                            "type": "object",
                            "nullable": True,
                            "optional": True,
                            "fields": {
                                "status": {"type": "string"},
                                "date": {"type": "string"},
                                "reasonCode": {"type": "string", "nullable": True},
                            },
                        },
                    },
                },
            }
        },
    },
    "overlay": {"type": "object", "fields": {"note": {"type": "string"}}},
}


def _digest(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def _dump(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def _seal(repo: dict[str, bytes], version: str = "SYNTHETIC-1") -> dict[str, Any]:
    """Writes a manifest that is fully consistent with the component bytes in `repo`."""
    hashes = {name: _digest(repo[f"{PREFIX}{name}"]) for name in hygiene.R3_COMPONENTS}
    manifest: dict[str, Any] = {
        "snapshotVersion": version,
        "schemaVersion": hygiene.R3_SCHEMA_VERSION,
        "digestFormat": hygiene.R3_DIGEST_FORMAT,
        "status": hygiene.R3_MANIFEST_STATUS,
        "sourceSha256": "e" * 64,
        "files": hashes,
        "controlledDelta": {"urlsWithheld": [], "fieldsDropped": []},
    }
    manifest["snapshotSha256"] = hygiene.snapshot_digest(
        hashes, version, hygiene.R3_SCHEMA_VERSION, "e" * 64, manifest["controlledDelta"]
    )
    repo[MANIFEST] = _dump(manifest)
    return manifest


def _decision_text(manifest: dict[str, Any], **override: str) -> str:
    fields = {
        "Decision-Format": hygiene.R3_DECISION_FORMAT,
        "Decision-ID": "F-01",
        "Status": "OWNER_APPROVED",
        "Scope": hygiene.R3_DECISION_SCOPE,
        "Snapshot-Version": manifest["snapshotVersion"],
        "Schema-Version": manifest["schemaVersion"],
        "Digest-Format": manifest["digestFormat"],
        "Snapshot-SHA256": manifest["snapshotSha256"],
        "Approved-By": "synthetic fixture",
        "Approved-On": "2000-01-01",
        "Decision-Source": "synthetic fixture",
        "Approval-Form": "synthetic fixture",
        **override,
    }
    lines = [f"{key}: {value}" for key, value in fields.items() if value != "<omit>"]
    lines += [f"Component-SHA256: {PREFIX}{n} {d}" for n, d in sorted(manifest["files"].items())]
    return "\n".join(
        ["# fixture", "<!-- R3-DECISION-BEGIN -->", *lines, "<!-- R3-DECISION-END -->"]
    )


def _repo(
    docs: list[dict[str, Any]] | None = None,
    overlay: dict[str, Any] | None = None,
    entries: dict[str, Any] | None = None,
    decision: str | None = "approved",
) -> dict[str, bytes]:
    data = {
        "docs": docs
        if docs is not None
        else [
            {"id": "DOC-001", "title": "t", "pages": 1, "url": GOOD_URL, "linkAudit": LINK_AUDIT},
            {"id": "DOC-023", "title": "t", "pages": None, "url": None},
        ]
    }
    policy = {
        "mustWithhold": ["DOC-023"],
        "entries": entries
        if entries is not None
        else {
            "DOC-001": {
                "decision": "ALLOW",
                "sha256": _digest(GOOD_URL.encode()),
                "audit": {"status": "VERIFIED", "date": "2000-01-01"},
            },
            "DOC-023": {"decision": "WITHHOLD", "reason": "r"},
        },
    }
    repo = {
        DATA: _dump(data),
        OVERLAY: _dump(overlay if overlay is not None else {"note": "deadline A"}),
        f"{PREFIX}schema.json": _dump(SCHEMA),
        f"{PREFIX}url-policy.json": _dump(policy),
    }
    manifest = _seal(repo)
    if decision == "approved":
        repo[DECISION] = _decision_text(manifest).encode()
    elif decision is not None:
        repo[DECISION] = decision.encode()
    return repo


def _check(repo: dict[str, bytes]) -> list[str]:
    return list(hygiene.check_r3_metadata(sorted(repo), repo.get))


def _blocked_only_by_decision(repo: dict[str, bytes]) -> bool:
    problems = _check(repo)
    return len(problems) == 1 and "no owner decision" in problems[0]


def test_clean_snapshot_with_a_decision_for_it_passes() -> None:
    assert _check(_repo()) == []


def test_no_metadata_tracked_needs_no_decision() -> None:
    assert hygiene.check_r3_metadata(["README.md"], lambda _: None) == []


def test_synthetic_profile_files_are_allowed_and_nothing_else() -> None:
    syn = [f"web/content/dev_synthetic/{name}" for name in sorted(hygiene.R3_FILES)]
    assert hygiene.check_r3_metadata(syn, lambda _: None) == []
    extra = ["web/content/dev_synthetic/notes.md", "web/content/other/data.json"]
    problems = hygiene.check_r3_metadata([*syn, *extra], lambda _: None)
    assert all(any(p.startswith(e) for p in problems) for e in extra)


def _titles(entry: Any, source: str = "HUC-001") -> list[str]:
    blob = _dump({"note": "n", "titles": {source: entry}})
    path = "web/content/source-titles.json"
    return hygiene.check_r3_metadata([path], {path: blob}.get)


def test_source_titles_hold_approved_plain_names_only() -> None:
    good = {"title": "Tên nguồn 2027", "approved": True}
    assert _titles(good) == []
    bad: list[Any] = [
        {**good, "approved": False},
        {**good, "approved": "true"},
        {**good, "url": "https://example.edu"},
        {**good, "title": "xem https://example.edu/a?token=1"},
        {**good, "title": "ai@example.edu"},
        {**good, "title": " "},
        {**good, "title": "x" * 161},
        "Tên nguồn",
    ]
    assert all(_titles(entry) for entry in bad)
    assert _titles(good, "not an id")
    path = "web/content/source-titles.json"
    assert hygiene.check_r3_metadata([path], {path: b"{}"}.get)
    assert hygiene.check_r3_metadata([path], {path: b"{"}.get)


def test_source_titles_do_not_open_the_folder() -> None:
    repo = _repo()
    repo["web/content/source-titles.json"] = _dump({"note": "n", "titles": {}})
    assert _check(repo) == []
    repo["web/content/source-titles-2.json"] = _dump({"note": "n", "titles": {}})
    assert any("not allowed under web/content" in p for p in _check(repo))


# --- IR-07: a decision applies to the whole snapshot, not to data.json ---------------------


def test_ir07_changed_deadline_with_the_old_manifest_fails() -> None:
    repo = _repo()
    repo[OVERLAY] = _dump({"note": "deadline B"})
    problems = _check(repo)
    assert any("overlay.json: SHA-256 differs" in p for p in problems)
    assert any("no owner decision" in p for p in problems)


def test_ir07_probe_changed_deadline_with_a_resealed_manifest_keeps_no_old_decision() -> None:
    """The Codex probe: data.json unchanged, overlay changed, manifest updated to match."""
    repo = _repo()
    before = json.loads(repo[MANIFEST])
    repo[OVERLAY] = _dump({"note": "deadline B"})
    after = _seal(repo)
    assert before["files"]["data.json"] == after["files"]["data.json"]
    assert before["snapshotSha256"] != after["snapshotSha256"]
    assert _blocked_only_by_decision(repo)
    assert "Snapshot-SHA256" in _check(repo)[0]


def test_changed_data_with_the_old_decision_fails() -> None:
    repo = _repo()
    repo[DATA] = _dump({"docs": []})
    _seal(repo)
    assert any("no owner decision" in p for p in _check(repo))


def test_old_decision_on_version_change_fails() -> None:
    repo = _repo()
    _seal(repo, version="SYNTHETIC-2")
    assert _blocked_only_by_decision(repo)


def test_changed_delta_or_source_with_the_old_decision_fails() -> None:
    for field, value in (
        ("controlledDelta", {"urlsWithheld": [{"id": "x", "pointer": "/y"}], "fieldsDropped": []}),
        ("sourceSha256", "f" * 64),
    ):
        repo = _repo()
        manifest = json.loads(repo[MANIFEST])
        manifest[field] = value
        manifest["snapshotSha256"] = hygiene.snapshot_digest(
            manifest["files"],
            manifest["snapshotVersion"],
            manifest["schemaVersion"],
            manifest["sourceSha256"],
            manifest["controlledDelta"],
        )
        repo[MANIFEST] = _dump(manifest)
        assert _blocked_only_by_decision(repo), field


def test_changed_schema_with_the_old_decision_fails() -> None:
    repo = _repo()
    changed = json.loads(repo[f"{PREFIX}schema.json"])
    changed["note"] = "changed"
    repo[f"{PREFIX}schema.json"] = _dump(changed)
    _seal(repo)
    assert _blocked_only_by_decision(repo)


def test_changed_url_policy_with_the_old_decision_fails() -> None:
    repo = _repo()
    policy = json.loads(repo[f"{PREFIX}url-policy.json"])
    policy["note"] = "changed"
    repo[f"{PREFIX}url-policy.json"] = _dump(policy)
    _seal(repo)
    assert _blocked_only_by_decision(repo)


def test_unknown_schema_version_fails_even_with_a_matching_decision() -> None:
    repo = _repo()
    changed = json.loads(repo[f"{PREFIX}schema.json"])
    changed["schemaVersion"] = "hust-r3-metadata/2"
    repo[f"{PREFIX}schema.json"] = _dump(changed)
    manifest = _seal(repo)
    repo[DECISION] = _decision_text(manifest).encode()
    assert any("schema.json: unknown schema version" in p for p in _check(repo))


def test_manifest_with_another_schema_or_digest_format_fails() -> None:
    for field, value in (("schemaVersion", "other/1"), ("digestFormat", "other/1")):
        repo = _repo()
        manifest = json.loads(repo[MANIFEST])
        manifest[field] = value
        repo[MANIFEST] = _dump(manifest)
        assert any("unknown" in p for p in _check(repo)), field


def test_added_metadata_file_fails() -> None:
    repo = _repo()
    repo[f"{PREFIX}extra.json"] = b"{}"
    assert any("extra.json: file not allowed" in p for p in _check(repo))


def test_manifest_cannot_add_or_remove_a_component() -> None:
    added = _repo()
    manifest = json.loads(added[MANIFEST])
    manifest["files"]["extra.json"] = "0" * 64
    added[MANIFEST] = _dump(manifest)
    assert any("file list differs" in p for p in _check(added))
    removed = _repo()
    manifest = json.loads(removed[MANIFEST])
    del manifest["files"]["url-policy.json"]
    removed[MANIFEST] = _dump(manifest)
    assert any("file list differs" in p for p in _check(removed))


@pytest.mark.parametrize("name", ["data.json", "overlay.json", "schema.json", "url-policy.json"])
def test_removed_component_fails(name: str) -> None:
    repo = _repo()
    del repo[f"{PREFIX}{name}"]
    assert any(f"{name}: must be tracked" in p for p in _check(repo))


def test_removed_manifest_fails() -> None:
    repo = _repo()
    del repo[MANIFEST]
    assert any("SNAPSHOT_MANIFEST.json: must be tracked" in p for p in _check(repo))


@pytest.mark.parametrize(
    "rel",
    [
        "web/content/hust_r3/../hust_r3/data.json",
        "web/content/hust_r3/./data.json",
        "web/content/hust_r3//data.json",
        "web/content/hust_r3/sub\\data.json",
        "web/content/hust_r3/DATA.json",
        "web/content/hust_r3/dáta.json",
        "web/content/other/data.json",
    ],
)
def test_unnormalised_or_lookalike_paths_fail(rel: str) -> None:
    repo = _repo()
    repo[rel] = repo[DATA]
    assert any(f"{rel}: file not allowed" in p for p in _check(repo))


def test_changed_bytes_under_the_old_hash_fail() -> None:
    repo = _repo()
    repo[DATA] = _dump({"docs": []})
    problems = _check(repo)
    assert any("data.json: SHA-256 differs" in p for p in problems)
    assert any("snapshotSha256 differs" in p for p in problems)


def test_hand_edited_digest_in_the_manifest_fails() -> None:
    repo = _repo()
    manifest = json.loads(repo[MANIFEST])
    manifest["snapshotSha256"] = "0" * 64
    repo[MANIFEST] = _dump(manifest)
    assert any("snapshotSha256 differs" in p for p in _check(repo))


def test_decision_is_compared_with_the_recomputed_digest_not_the_declared_one() -> None:
    """A forger edits overlay, keeps the approved digest in the manifest and the old decision."""
    repo = _repo()
    approved = json.loads(repo[MANIFEST])
    repo[OVERLAY] = _dump({"note": "deadline B"})
    forged = _seal(repo)
    forged["snapshotSha256"] = approved["snapshotSha256"]
    repo[MANIFEST] = _dump(forged)
    problems = _check(repo)
    assert any("snapshotSha256 differs" in p for p in problems)
    assert any("no owner decision" in p for p in problems)


@pytest.mark.parametrize(
    "patch",
    [
        {"status": "OWNER_APPROVED"},
        {"status": "APPROVED"},
        {"approved": True},
        {"ownerApproval": {"by": "someone"}},
    ],
)
def test_manifest_cannot_declare_approval(patch: dict[str, Any]) -> None:
    repo = _repo(decision=None)
    manifest = json.loads(repo[MANIFEST])
    repo[MANIFEST] = _dump({**manifest, **patch})
    problems = _check(repo)
    assert problems
    assert any("status must stay" in p or "fields differ" in p for p in problems)


def test_duplicate_json_keys_in_the_manifest_fail() -> None:
    repo = _repo()
    text = repo[MANIFEST].decode()
    repo[MANIFEST] = text.replace('"status":', '"status": "APPROVED", "status":', 1).encode()
    assert any("invalid JSON" in p for p in _check(repo))


def test_no_owner_decision_fails() -> None:
    assert _blocked_only_by_decision(_repo(decision=None))


@pytest.mark.parametrize(
    "decision",
    [
        None,
        "Status: PROPOSED\nSnapshot-SHA256: abc\n",
        "Status: OWNER_APPROVED\nSnapshot-SHA256: another-snapshot\n",
        "not Status: OWNER_APPROVED anywhere on its own line\n",
    ],
)
def test_metadata_without_an_owner_decision_for_this_snapshot_fails(decision: str | None) -> None:
    problems = _check(_repo(decision=decision))
    assert len(problems) == 1 and "no owner decision" in problems[0]


def test_old_style_decision_naming_the_data_hash_fails() -> None:
    repo = _repo()
    data_hash = json.loads(repo[MANIFEST])["files"]["data.json"]
    repo[DECISION] = f"Status: OWNER_APPROVED\nSnapshot-SHA256: {data_hash}\n".encode()
    assert _blocked_only_by_decision(repo)


@pytest.mark.parametrize(
    "override",
    [
        {"Snapshot-SHA256": "0" * 64},
        {"Snapshot-SHA256": "<omit>"},
        {"Status": "PENDING_OWNER_APPROVAL"},
        {"Status": "APPROVED"},
        {"Status": "<omit>"},
        {"Decision-Format": "hust-r3-metadata-decision/0"},
        {"Decision-Format": "<omit>"},
        {"Decision-ID": "F-02"},
        {"Scope": "everything"},
        {"Snapshot-Version": "OTHER"},
        {"Schema-Version": "hust-r3-metadata/2"},
        {"Digest-Format": "other/1"},
        {"Approved-By": "PENDING_OWNER_APPROVAL"},
        {"Approved-By": "<omit>"},
        {"Approved-On": "soon"},
        {"Decision-Source": "PENDING_OWNER_APPROVAL"},
        {"Approval-Form": "<omit>"},
    ],
)
def test_defective_decisions_fail(override: dict[str, str]) -> None:
    repo = _repo()
    manifest = json.loads(repo[MANIFEST])
    repo[DECISION] = _decision_text(manifest, **override).encode()
    assert _blocked_only_by_decision(repo)


def _edit_decision(repo: dict[str, bytes], old: str, new: str) -> None:
    text = repo[DECISION].decode()
    assert old in text
    repo[DECISION] = text.replace(old, new, 1).encode()


def test_structurally_broken_decisions_fail() -> None:
    begin, end = "<!-- R3-DECISION-BEGIN -->", "<!-- R3-DECISION-END -->"
    for old, new in (
        (begin, ""),
        (end, ""),
        (end, f"Status: OWNER_APPROVED\n{end}"),
        (end, f"Unknown-Field: x\n{end}"),
        (end, f"Snapshot-SHA256:\n{end}"),
        (end, f"{end}\n{begin}\nStatus: OWNER_APPROVED\n{end}"),
    ):
        repo = _repo()
        _edit_decision(repo, old, new)
        assert _blocked_only_by_decision(repo), (old, new)


def test_decision_with_a_wrong_or_missing_component_line_fails() -> None:
    repo = _repo()
    manifest = json.loads(repo[MANIFEST])
    _edit_decision(repo, manifest["files"]["overlay.json"], "0" * 64)
    assert _blocked_only_by_decision(repo)
    repo = _repo()
    _edit_decision(repo, f"Component-SHA256: {OVERLAY} {manifest['files']['overlay.json']}\n", "")
    assert _blocked_only_by_decision(repo)


def test_approval_text_outside_the_block_counts_for_nothing() -> None:
    repo = _repo()
    manifest = json.loads(repo[MANIFEST])
    pending = _decision_text(manifest, Status="PENDING_OWNER_APPROVAL")
    repo[DECISION] = f"Status: OWNER_APPROVED\n{pending}\nStatus: OWNER_APPROVED\n".encode()
    assert _blocked_only_by_decision(repo)


def test_digest_is_deterministic_and_pinned() -> None:
    hashes = {"data.json": "a" * 64, "overlay.json": "b" * 64}
    hashes |= {"schema.json": "c" * 64, "url-policy.json": "d" * 64}
    delta = {"urlsWithheld": [{"pointer": "/docs/0/url", "id": "DOC-1"}], "fieldsDropped": []}
    args = ("SYNTHETIC-1", "hust-r3-metadata/1", "e" * 64, delta)
    first = hygiene.snapshot_digest(hashes, *args)
    second = hygiene.snapshot_digest(dict(reversed(hashes.items())), *args)
    assert first == second == VECTOR_DIGEST
    missing = {k: v for k, v in hashes.items() if k != "overlay.json"}
    with pytest.raises(KeyError):
        hygiene.snapshot_digest(missing, *args)


def test_changed_snapshot_with_a_new_matching_decision_passes() -> None:
    repo = _repo()
    repo[OVERLAY] = _dump({"note": "deadline B"})
    manifest = _seal(repo, version="SYNTHETIC-2")
    assert _blocked_only_by_decision(repo)
    repo[DECISION] = _decision_text(manifest).encode()
    assert _check(repo) == []


# --- Rules from before IR-07 ---------------------------------------------------------------


def test_every_tracked_file_must_be_allowed() -> None:
    repo = _repo()
    repo["web/content/other/secret.json"] = b"{}"
    repo[f"{PREFIX}extra.json"] = b"{}"
    assert sum("not allowed" in p for p in _check(repo)) == 2


def test_missing_required_file_fails() -> None:
    repo = _repo()
    del repo[f"{PREFIX}url-policy.json"]
    assert any("url-policy.json: must be tracked" in p for p in _check(repo))


def test_bytes_that_differ_from_the_manifest_fail() -> None:
    repo = _repo()
    repo[OVERLAY] = _dump({"note": "changed"})
    assert any("overlay.json: SHA-256 differs" in p for p in _check(repo))


def test_only_the_read_bytes_count() -> None:
    """A clean working tree cannot hide a dirty index: the reader decides what is checked."""
    staged = _repo(
        docs=[{"id": "DOC-023", "title": "t", "pages": None, "url": "https://x.example/a"}]
    )
    assert any("withheld by policy" in p for p in _check(staged))


@pytest.mark.parametrize(
    ("docs", "expected"),
    [
        (
            [{"id": "DOC-050", "title": "t", "pages": 1, "url": "https://a.example"}],
            "no policy entry",
        ),
        ([{"id": "DOC-001", "title": "t", "pages": 1, "url": "https://example.edu/x"}], "differs"),
        ([{"id": "DOC-023", "title": "t", "pages": 1, "url": "https://x.example/a"}], "withheld"),
        ([{"id": "DOC-001", "title": "t", "pages": 1, "url": None}], "has none"),
        ([{"id": "DOC-001", "title": "t", "pages": "1", "url": None}], "expected int"),
        ([{"id": "DOC-001", "title": "t", "pages": True, "url": None}], "expected int"),
        ([{"id": "DOC-001", "title": "t", "pages": 1, "url": 3}], "expected url"),
        ([{"id": "DOC-001", "title": "see https://x", "pages": 1, "url": None}], "link or contact"),
        ([{"id": "DOC-001", "title": "a@b.example", "pages": 1, "url": None}], "link or contact"),
        ([{"id": "DOC-001", "title": "t", "pages": 1, "url": None, "more": "x"}], "not in schema"),
        ([{"id": "DOC-001", "title": "t", "url": None}], "missing"),
    ],
)
def test_bad_records_fail(docs: list[dict[str, Any]], expected: str) -> None:
    assert any(expected in p for p in _check(_repo(docs=docs)))


def _with_doc(**patch: Any) -> dict[str, bytes]:
    doc = {"id": "DOC-001", "title": "t", "pages": 1, "url": GOOD_URL, "linkAudit": LINK_AUDIT}
    other = {"id": "DOC-023", "title": "t", "pages": None, "url": None}
    return _repo(docs=[{**doc, **patch}, other])


@pytest.mark.parametrize(
    ("patch", "expected"),
    [
        ({"linkAudit": None}, "differs from the policy"),
        ({"linkAudit": {**LINK_AUDIT, "status": "NOT_VERIFIED"}}, "differs from the policy"),
        ({"linkAudit": {**LINK_AUDIT, "date": "2001-01-01"}}, "differs from the policy"),
        ({"linkAudit": {**LINK_AUDIT, "reason": "x"}}, "not in schema"),
    ],
)
def test_link_audit_must_match_the_policy(patch: dict[str, Any], expected: str) -> None:
    assert any(expected in p for p in _check(_with_doc(**patch)))


def test_link_audit_without_a_link_fails() -> None:
    audit = {"id": "DOC-023", "title": "t", "pages": None, "url": None, "linkAudit": LINK_AUDIT}
    docs = [
        {"id": "DOC-001", "title": "t", "pages": 1, "url": GOOD_URL, "linkAudit": LINK_AUDIT},
        audit,
    ]
    assert any("status without a link" in p for p in _check(_repo(docs=docs)))


@pytest.mark.parametrize("audit", [None, {"status": "MAYBE", "date": "2000-01-01"}])
def test_allowed_url_needs_an_audit_status(audit: dict[str, str] | None) -> None:
    entry: dict[str, Any] = {"decision": "ALLOW", "sha256": _digest(GOOD_URL.encode())}
    if audit:
        entry["audit"] = audit
    entries = {"DOC-001": entry, "DOC-023": {"decision": "WITHHOLD", "reason": "r"}}
    assert any("no audit status" in p for p in _check(_repo(entries=entries)))


def test_withheld_source_must_stay_in_the_policy() -> None:
    audit = {"status": "VERIFIED", "date": "2000-01-01"}
    entry = {"decision": "ALLOW", "sha256": _digest(GOOD_URL.encode()), "audit": audit}
    repo = _repo(entries={"DOC-001": entry})
    assert any("policy/DOC-023: must be WITHHOLD" in p for p in _check(repo))


def test_access_marker_fails_even_in_an_allowed_file() -> None:
    assert any("access-carrying" in p for p in _check(_repo(overlay={"note": "x fname=y"})))


# --- The same rules on bytes on disk, for the Netlify deploy gate ------------------------------


def _write_tree(root: Path, repo: dict[str, bytes]) -> None:
    for rel, blob in repo.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)


def test_worktree_check_uses_the_same_rules(tmp_path: Path) -> None:
    repo = _repo()
    _write_tree(tmp_path, repo)
    assert hygiene.check_r3_worktree(tmp_path) == []
    (tmp_path / OVERLAY).write_bytes(_dump({"note": "deadline B"}))
    assert any("overlay.json: SHA-256 differs" in p for p in hygiene.check_r3_worktree(tmp_path))


def test_worktree_check_without_a_decision_fails(tmp_path: Path) -> None:
    _write_tree(tmp_path, _repo(decision=None))
    problems = hygiene.check_r3_worktree(tmp_path)
    assert len(problems) == 1 and "no owner decision" in problems[0]


def test_worktree_check_without_metadata_fails(tmp_path: Path) -> None:
    assert any("needs the metadata" in p for p in hygiene.check_r3_worktree(tmp_path))


def test_worktree_check_sees_files_git_does_not_track(tmp_path: Path) -> None:
    _write_tree(tmp_path, {**_repo(), f"{PREFIX}sub/extra.json": b"{}"})
    assert any("extra.json: file not allowed" in p for p in hygiene.check_r3_worktree(tmp_path))


# --- The real candidate and its owner decision ---------------------------------------------


# A Submission Candidate built without the (still pending) HUST snapshot has no real candidate.
needs_hust = pytest.mark.skipif(
    not (REPO / PREFIX / "data.json").exists(),
    reason="the HUST snapshot is not in this tree (Submission Candidate without it)",
)


def _real_candidate() -> dict[str, bytes]:
    return {f"{PREFIX}{p.name}": p.read_bytes() for p in (REPO / PREFIX).iterdir()}


@needs_hust
def test_real_candidate_breaks_no_rule_except_the_missing_decision() -> None:
    """The candidate without a decision file: the owner decision is the only remaining rule."""
    assert _blocked_only_by_decision(_real_candidate())


@needs_hust
def test_the_committed_decision_approves_exactly_the_real_candidate() -> None:
    """F-01, owner decision of 2026-12-24: this snapshot, this scope, and nothing wider."""
    text = (REPO / DECISION).read_text("utf-8")
    fields, _, defects = hygiene._parse_decision(text)
    assert defects == []
    assert fields["Status"] == "OWNER_APPROVED"
    assert fields["Scope"] == "hust-r3-ui-metadata-only/1"
    assert fields["Snapshot-Version"] == "HUST-R3-META-2.2.1"
    assert (
        fields["Snapshot-SHA256"]
        == "e36082fabeec232b8bac3169705eb3ab659c9bed353a8a9e5698d218f344d1d4"
    )
    assert fields["Approved-On"] == "2026-12-24"
    repo = _real_candidate()
    repo[DECISION] = text.encode()
    assert _check(repo) == []


@needs_hust
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("Status", "PENDING_OWNER_APPROVAL"),
        ("Approved-By", "PENDING_OWNER_APPROVAL"),
        ("Decision-Source", "PENDING_OWNER_APPROVAL"),
        ("Approval-Form", "PENDING_OWNER_APPROVAL"),
        ("Approved-On", "PENDING_OWNER_APPROVAL"),
        ("Scope", "all-hust-data/1"),
        ("Snapshot-SHA256", "0" * 64),
    ],
)
def test_the_committed_decision_stops_holding_when_a_field_is_changed(
    field: str, value: str
) -> None:
    text = (REPO / DECISION).read_text("utf-8")
    text, count = re.subn(rf"^{field}: .*$", f"{field}: {value}", text, flags=re.MULTILINE)
    assert count == 1
    repo = _real_candidate()
    repo[DECISION] = text.encode()
    problems = _check(repo)
    assert len(problems) == 1 and "no owner decision" in problems[0]


@needs_hust
def test_the_decision_names_the_real_candidate_exactly() -> None:
    """In memory only: other owner fields still satisfy the gate, and nothing else is off."""
    text = (REPO / DECISION).read_text("utf-8")
    for key, value in (
        ("Status", "OWNER_APPROVED"),
        ("Approved-By", "synthetic fixture"),
        ("Approved-On", "2000-01-01"),
        ("Decision-Source", "synthetic fixture"),
        ("Approval-Form", "synthetic fixture"),
    ):
        text, count = re.subn(rf"^{key}: .*$", f"{key}: {value}", text, flags=re.MULTILINE)
        assert count == 1, key
    repo = _real_candidate()
    repo[DECISION] = text.encode()
    assert _check(repo) == []
    # And the same simulated decision stops holding once a deadline changes.
    overlay = json.loads(repo[OVERLAY])
    overlay["admin"]["anomaly"]["rows"][0][2] = "SIMULATED CHANGED DEADLINE"
    repo[OVERLAY] = json.dumps(overlay, ensure_ascii=False).encode()
    manifest = json.loads(repo[MANIFEST])
    manifest["files"]["overlay.json"] = _digest(repo[OVERLAY])
    manifest["snapshotSha256"] = hygiene.snapshot_digest(
        manifest["files"],
        manifest["snapshotVersion"],
        manifest["schemaVersion"],
        manifest["sourceSha256"],
        manifest["controlledDelta"],
    )
    repo[MANIFEST] = json.dumps(manifest).encode()
    assert _blocked_only_by_decision(repo)
