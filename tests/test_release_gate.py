"""RLS-01: the Submission package gate refuses anything outside its positive inventory."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "check_package", Path(__file__).resolve().parents[1] / "scripts/release/check_package.py"
)
assert SPEC and SPEC.loader
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)


def _tree(root: Path, files: dict[str, bytes]) -> Path:
    for rel, data in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(data)
    return root


CLEAN = {
    "README.md": b"# ScholarLens\n",
    "src/sarag/app/http.py": b"print('ok')\n",
    "fixtures/synthetic/pdf/a.pdf": b"%PDF-1.4\x00\x01binary",
    "web/public/fonts/f.woff2": b"wOF2\x00\x00",
    "web/package-lock.json": json.dumps(
        {
            "packages": {
                "": {"name": "sarag-web"},
                "node_modules/pg": {"resolved": "https://registry.npmjs.org/pg/-/pg-8.23.1.tgz"},
            }
        }
    ).encode(),
    "uv.lock": b'[[package]]\nname = "x"\nsource = { registry = "https://pypi.org/simple" }\n'
    b'sdist = { url = "https://files.pythonhosted.org/x.tar.gz" }\n'
    b'[[package]]\nname = "sarag"\nsource = { editable = "." }\n',
    "tests/test_logs.py": b"CANARY = 'CANARY-PII-0987654321'\n",
}


def test_a_clean_tree_passes_with_a_deterministic_inventory(tmp_path: Path) -> None:
    root = _tree(tmp_path / "a", CLEAN)
    problems, inv = gate.check(root)
    assert problems == []
    assert inv["files"] == len(CLEAN) and inv["binaries"] == [
        "fixtures/synthetic/pdf/a.pdf",
        "web/public/fonts/f.woff2",
    ]
    again = gate.check(_tree(tmp_path / "b", CLEAN))[1]
    assert json.dumps(inv, sort_keys=True) == json.dumps(again, sort_keys=True)
    out = tmp_path / "INVENTORY.json"
    assert gate.main([str(root), "--out", str(out)]) == 0 and "generated" not in out.read_text()


@pytest.mark.parametrize(
    ("rel", "data", "rule"),
    [
        ("web/content/hust_r3/data.json", b"{}", "HUST snapshot"),
        ("web/publication/PUBLICATION_MANIFEST.json", b"{}", "HUST snapshot"),
        ("benchmark/gold.jsonl", b"{}", "forbidden path"),
        ("data/qrels.tsv", b"q d 1", "forbidden path"),
        ("dataset/ground_truth.json", b"{}", "forbidden path"),
        ("raw/DOC-005.pdf", b"%PDF", "forbidden path"),
        ("docs/review/evidence.log", b"x", "forbidden path"),
        (".env", b"KEY=1", "forbidden path"),
        ("web/.env.local", b"KEY=1", "forbidden path"),
        ("scripts/gcp/config.local.ps1", b"$x=1", "forbidden path"),
        ("keys/owner.key", b"k", "forbidden path"),
        ("docs/screen.png", b"\x89PNG\r\n\x1a\n\x00", "unexpected binary"),
        ("fixtures/synthetic/pdf/a.exe", b"MZ\x00\x00", "unexpected binary"),
        ("docs/notes.md", b"see D:" + b"\\VSC\\project\\file", "workspace-path"),
        ("docs/notes2.md", b"owner: someone.real@" + b"gmail.com", "gmail"),
        ("src/k.py", b"KEY = 'AIza" + b"A" * 35 + b"'", "credential"),
        ("docs/contact.md", b"call 09" + b"12345678", "phone"),
        (
            "web/package-lock.json",
            json.dumps(
                {"packages": {"node_modules/x": {"resolved": "git+https://evil.example/x.git"}}}
            ).encode(),
            "outside the npm registry",
        ),
        (
            "uv.lock",
            b'[[package]]\nname = "x"\nsource = { git = "https://evil.example/x" }\n',
            "package source is git",
        ),
    ],
)
def test_the_gate_refuses_what_is_not_expected(
    tmp_path: Path, rel: str, data: bytes, rule: str
) -> None:
    root = _tree(tmp_path, {**CLEAN, rel: data})
    problems, _ = gate.check(root)
    assert any(rel in p and rule in p for p in problems), problems
    assert gate.main([str(root), "--out", str(tmp_path / "inv.json")]) == 1
    assert not (tmp_path / "inv.json").exists()


def test_the_hust_snapshot_passes_only_with_the_owner_gate(tmp_path: Path) -> None:
    root = _tree(tmp_path, {**CLEAN, "web/content/hust_r3/data.json": b"{}"})
    assert gate.check(root)[0] and not gate.check(root, allow_hust=True)[0]
    script = (
        Path(__file__).resolve().parents[1] / "scripts/release/make-submission.ps1"
    ).read_text("utf-8-sig")
    # the switch is honoured only after the project's own owner gate passed on these bytes
    gate_at = script.index("node scripts/check-r3-metadata.mjs")
    assert "$env:CONTEXT = 'submission'" in script  # deploy mode: OWNER_APPROVED required
    assert script.index("if ($IncludeHustSnapshot) {") < gate_at
    assert 'throw "the HUST snapshot has no OWNER_APPROVED publication' in script
    assert script.index("check_package.py") < script.index("$files = Get-ChildItem")
