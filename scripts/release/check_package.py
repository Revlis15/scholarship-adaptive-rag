"""RLS-01: positive inventory and content gate of a Submission candidate (stdlib only).

    python scripts/release/check_package.py <candidate root> --out <root>/INVENTORY.json

Every file must be expected, not merely "not known to be bad":

* paths: no evaluation or corpus data (Golden, Ground Truth, QREL, benchmark, RAW, dataset,
  corpus), no HUST snapshot or publication manifest unless the owner gate passed
  (``--allow-hust``), no internal review evidence, no secret-like file;
* binaries: only the listed kinds in the listed folders (synthetic fixture PDFs/ZIP, web fonts);
  any other binary or image fails, so a screenshot or a document cannot slip in;
* text: no workspace/home path, no Gmail address, no credential pattern, no phone number outside
  the declared synthetic canaries;
* lockfiles: every resolved package comes from the public npm registry or PyPI (no git, file,
  link or private registry source);
* provenance: the inventory lists path, size, SHA-256 and kind of every file, sorted, without a
  timestamp, so two packages of one commit produce the same inventory.

Exit 0 and the inventory written, or exit 1 with the problems (paths and rule names only).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

FORBIDDEN_PATH = re.compile(
    r"(?i)(^|/)(golden|gold|ground[_-]?truth|qrels?|benchmark|dataset|corpus|raw|docs/review)(/|[._-]|$)"
    r"|(^|/)\.env(\.(?!example$)[^/]*)?$|(^|/)client_secret[^/]*\.json$|(^|/)config\.local\.ps1$"
    r"|\.(pem|key|p12|pfx)$"
)
HUST_PATH = re.compile(r"^web/content/hust_r3/|^web/publication/PUBLICATION_MANIFEST\.json$")
# (folder prefix, extensions) where binary files are expected
BINARY_OK = (
    ("fixtures/synthetic/pdf/", {".pdf"}),
    ("fixtures/synthetic/broken/", {".pdf", ".zip"}),
    ("web/public/fonts/", {".woff2"}),
)
TEXT_RULES = {
    "workspace-path": re.compile(r"[A-Za-z]:[\\/]+(?:VSC|Users)[\\/]|/[a-z]/(?:VSC|Users)/"),
    "gmail": re.compile(r"[A-Za-z0-9._%+-]+@gmail\.com", re.I),
    "credential": re.compile(
        r"AIza[0-9A-Za-z_-]{30,}|GOCSPX-[0-9A-Za-z_-]{20,}|sk-[A-Za-z0-9]{32,}"
        r"|ya29\.[0-9A-Za-z_-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY"
    ),
    "phone": re.compile(r"(?<![\w.])(?:\+84|0)(?:3|5|7|8|9)\d{8}(?![\w])"),
}
# Declared synthetic canaries (tests that prove the logs never carry them).
TEXT_FIXTURES = {"phone": {"0987654321"}}
NPM_REGISTRY = "https://registry.npmjs.org/"
PYPI = ("https://pypi.org/simple", "https://files.pythonhosted.org/")
SKIP_TEXT_SCAN = re.compile(r"(^|/)(package-lock\.json|uv\.lock)$")


def _is_binary(data: bytes) -> bool:
    if b"\x00" in data[:8192]:
        return True
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return True
    return False


def _lockfile_problems(rel: str, text: str) -> list[str]:
    problems: list[str] = []
    if rel.endswith("package-lock.json"):
        lock = json.loads(text)
        for name, pkg in (lock.get("packages") or {}).items():
            resolved = pkg.get("resolved")
            if name and resolved is not None and not str(resolved).startswith(NPM_REGISTRY):
                problems.append(f"{rel}: {name} resolved outside the npm registry")
            if pkg.get("link"):
                problems.append(f"{rel}: {name} is a link")
    if rel.endswith("uv.lock"):
        for m in re.finditer(r'(?m)^source = \{ (\w+) = "([^"]*)"', text):
            kind, value = m.group(1), m.group(2)
            if kind == "registry" and value.startswith(PYPI):
                continue
            if kind in ("editable", "virtual") and value == ".":
                continue  # the project itself
            problems.append(f"{rel}: a package source is {kind}")
        for url in re.findall(r'url = "([^"]+)"', text):
            if not url.startswith(PYPI):
                problems.append(f"{rel}: a distribution URL is outside PyPI")
    return problems


def check(root: Path, *, allow_hust: bool = False) -> tuple[list[str], dict[str, object]]:
    problems: list[str] = []
    entries = []
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        rel = path.relative_to(root).as_posix()
        if rel == "INVENTORY.json":
            continue
        data = path.read_bytes()
        binary = _is_binary(data)
        entries.append(
            {
                "path": rel,
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "kind": "binary" if binary else "text",
            }
        )
        if FORBIDDEN_PATH.search(rel):
            problems.append(f"{rel}: forbidden path")
        if HUST_PATH.search(rel) and not allow_hust:
            problems.append(f"{rel}: HUST snapshot without the owner publication gate")
        if binary:
            ext = path.suffix.lower()
            if not any(rel.startswith(prefix) and ext in exts for prefix, exts in BINARY_OK):
                problems.append(f"{rel}: unexpected binary file")
            continue
        text = data.decode("utf-8")
        if SKIP_TEXT_SCAN.search(rel):
            try:
                problems += _lockfile_problems(rel, text)
            except ValueError:
                problems.append(f"{rel}: unreadable lockfile")
            continue
        for rule, pattern in TEXT_RULES.items():
            hits = {m.group(0) for m in pattern.finditer(text)} - TEXT_FIXTURES.get(rule, set())
            if hits:
                problems.append(f"{rel}: {rule} ({len(hits)})")
    tops: dict[str, int] = {}
    for e in entries:
        top = str(e["path"]).split("/", 1)[0]
        tops[top] = tops.get(top, 0) + 1
    inventory: dict[str, object] = {
        "schema": "scholarlens-package-inventory-v1",
        "files": len(entries),
        "bytes": sum(int(e["bytes"]) for e in entries),  # type: ignore[call-overload]
        "by_top_level": dict(sorted(tops.items())),
        "binaries": [e["path"] for e in entries if e["kind"] == "binary"],
        "entries": entries,
    }
    return problems, inventory


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("root")
    parser.add_argument("--out", required=True)
    parser.add_argument("--allow-hust", action="store_true")
    args = parser.parse_args(argv)
    problems, inventory = check(Path(args.root), allow_hust=args.allow_hust)
    if problems:
        for p in problems:
            print(f"PACKAGE GATE FAIL {p}")
        return 1
    Path(args.out).write_text(
        json.dumps(inventory, indent=1, sort_keys=True) + "\n", "utf-8", newline="\n"
    )
    print(json.dumps({"inventory": args.out, "files": inventory["files"]}))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
