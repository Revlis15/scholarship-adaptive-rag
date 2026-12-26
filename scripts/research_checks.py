"""Offline checks of the research code that need no restricted data, no model and no network.

    uv run --no-sync --with numpy==2.4.2 --with psutil==7.2.2 --with torch==2.15.0 \
        python scripts/research_checks.py

Copies ``research/`` and ``src/`` to a temporary folder, so nothing is written next to the frozen
files, and runs each listed self-test in its own process. A check whose optional dependency is
missing is reported as SKIP, never as PASS. The tests that need the frozen corpus, questions,
answer keys or judge packets are not run here; docs/16_TESTING_GUIDE.md lists them.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = "research/experiment_scripts"
HARNESS = "research/stage_a_harness"
PYTHONPATH = (
    "src",
    HARNESS,
    f"{SCRIPTS}/stage_c/execution",
    f"{SCRIPTS}/stage_c/execution_cpu",
    f"{SCRIPTS}/stage_c/design",
    f"{SCRIPTS}/stage_a/local_baseline",
    "research/stage_c_cpu",
    "research/stage_f/scripts",
)
# (working directory, arguments, optional packages the check imports)
CHECKS: list[tuple[str, list[str], tuple[str, ...]]] = [
    *(
        (HARNESS, ["-m", "unittest", f"tests.{path.stem}"], ("psutil", "torch", "psycopg"))
        for path in sorted((ROOT / HARNESS / "tests").glob("test_*.py"))
    ),
    (f"{SCRIPTS}/stage_a/local_baseline", ["verify_e000_metrics.py"], ()),
    (f"{SCRIPTS}/stage_c/design", ["test_stage_c.py"], ()),
    (f"{SCRIPTS}/stage_c/execution", ["-m", "unittest", "test_stagec_scoring"], ()),
    (f"{SCRIPTS}/stage_c/execution", ["-m", "unittest", "test_stagec_gen"], ()),
    (f"{SCRIPTS}/stage_c/execution_cpu", ["-m", "unittest", "test_stagec_gen_cpu"], ()),
    ("research/stage_c_cpu", ["test_v3.py"], ()),
    ("research/stage_c_cpu/evaluation/sol_de", ["test_stage_de_plan.py"], ()),
    ("research/stage_e/scripts", ["select_e.py"], ()),
    ("research/stage_f/adaptive", ["test_adaptive.py"], ("numpy",)),
    ("research/stage_f/scripts", ["router.py"], ()),
    ("research/stage_f/scripts", ["rerank_latency.py"], ()),
    ("research/stage_g/scripts", ["luna3.py", "test"], ()),
]


def provenance_problems() -> list[str]:
    folder = ROOT / SCRIPTS
    listed = json.loads((folder / "PROVENANCE.json").read_text("utf-8"))["files"]
    return [
        entry["file"]
        for entry in listed
        if hashlib.sha256((folder / entry["file"]).read_bytes()).hexdigest() != entry["sha256"]
    ]


def run(tree: Path, check: tuple[str, list[str], tuple[str, ...]]) -> tuple[str, str, str]:
    folder, arguments, needs = check
    name = f"{folder.removeprefix('research/')} {arguments[-1]}"
    missing = [package for package in needs if importlib.util.find_spec(package) is None]
    if missing:
        return "SKIP", name, "needs " + ", ".join(missing)
    paths = [str(tree / p) for p in PYTHONPATH]
    if os.environ.get("PYTHONPATH"):
        paths.append(os.environ["PYTHONPATH"])
    environment = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(paths),
        "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    result = subprocess.run(
        [sys.executable, *arguments],
        cwd=tree / folder,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    lines = [line for line in (result.stdout + result.stderr).splitlines() if line.strip()]
    ran = next((line for line in lines if line.startswith("Ran ")), "")
    last = lines[-1] if lines else ""
    return ("PASS" if result.returncode == 0 else "FAIL"), name, f"{ran} {last}".strip()[:160]


def main() -> int:
    changed = provenance_problems()
    print(f"{'FAIL' if changed else 'PASS'}  experiment script digests {changed or ''}")
    ignore = shutil.ignore_patterns("__pycache__")
    with tempfile.TemporaryDirectory(prefix="sl-research-") as temporary:
        tree = Path(temporary)
        for part in ("src", "research"):
            shutil.copytree(ROOT / part, tree / part, ignore=ignore)
        with ThreadPoolExecutor(6) as pool:
            results = list(pool.map(lambda check: run(tree, check), CHECKS))
    for status, name, detail in results:
        print(f"{status}  {name}: {detail}")
    counts = {s: sum(r[0] == s for r in results) for s in ("PASS", "FAIL", "SKIP")}
    print(json.dumps(counts))
    return 1 if changed or counts["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
