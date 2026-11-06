"""Compare derived-ID manifests produced on different operating systems (D5, T-R1-b).

Usage: python scripts/compare_manifests.py <manifest-a.json> <manifest-b.json> [...]

Exits 1 when any manifest differs from the first one; prints a Markdown summary.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any


def _canonical_sha(body: dict[str, Any]) -> str:
    data = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _load(path: Path) -> dict[str, Any]:
    manifest: dict[str, Any] = json.loads(path.read_text("utf-8"))
    body = {k: v for k, v in manifest.items() if k != "manifest_sha256"}
    if _canonical_sha(body) != manifest["manifest_sha256"]:
        raise SystemExit(f"{path}: manifest_sha256 does not match its content")
    return manifest


def _diff(a: dict[str, Any], b: dict[str, Any]) -> list[str]:
    problems = [
        f"{key}: {a.get(key)!r} != {b.get(key)!r}"
        for key in sorted((a.keys() | b.keys()) - {"cases"})
        if a.get(key) != b.get(key)
    ]
    cases_a = {c["case"]: c for c in a["cases"]}
    cases_b = {c["case"]: c for c in b["cases"]}
    for name in sorted(cases_a.keys() | cases_b.keys()):
        ca, cb = cases_a.get(name), cases_b.get(name)
        if ca is None or cb is None:
            problems.append(f"{name}: present on one side only")
            continue
        for key in sorted(ca.keys() | cb.keys()):
            if ca.get(key) != cb.get(key):
                problems.append(f"{name}.{key}: {ca.get(key)!r} != {cb.get(key)!r}")
    return problems


def main(paths: list[str]) -> int:
    if len(paths) < 2:
        raise SystemExit(__doc__)
    manifests = [(Path(p), _load(Path(p))) for p in paths]
    reference_path, reference = manifests[0]
    lines = ["## Cross-OS derived manifest comparison", ""]
    lines += [f"- `{p}`: `{m['manifest_sha256']}` ({len(m['cases'])} cases)" for p, m in manifests]
    problems = []
    for path, manifest in manifests[1:]:
        problems += [f"{path}: {d}" for d in _diff(reference, manifest)]
    lines.append("")
    if problems:
        lines.append(f"**MISMATCH** against `{reference_path}`:")
        lines += [f"- {p}" for p in problems[:50]]
    else:
        lines.append(f"**IDENTICAL**: manifest_sha256 `{reference['manifest_sha256']}`")
    print("\n".join(lines))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
