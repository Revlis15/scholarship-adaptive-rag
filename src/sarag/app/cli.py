"""CLI-first entry point (DF14). Synthetic SANDBOX_DEV only in M0-M1."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any
from uuid import UUID

from sarag.app.bootstrap import Container, FixtureCase, build_container
from sarag.app.errors import public_envelope
from sarag.contracts.errors import ContractError
from sarag.contracts.ids import canonical_json, new_uuid4, sha256_hex
from sarag.domain.index.models import BuildMode, ChunkRequest

MANIFEST_SCHEMA = "derived-manifest-v2"  # RB-5, V3.2 r3.2: chunk/chunkset IDs v2


def _print(payload: Any) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def _fail(c: Container, exc: BaseException) -> int:
    envelope = public_envelope(exc, new_uuid4(), c.incidents).model_dump(mode="json")
    sys.stderr.write(json.dumps(envelope, ensure_ascii=False) + "\n")
    return 2


def _digest(model: Any) -> str:
    return sha256_hex(canonical_json(model.model_dump(mode="json")))


def verify_fixtures(c: Container) -> list[dict[str, Any]]:
    manifest = json.loads((c.settings.fixtures_dir / "MANIFEST.json").read_text("utf-8"))
    problems = []
    for entry in manifest["files"]:
        data = (c.settings.fixtures_dir / entry["path"]).read_bytes()
        if sha256_hex(data) != entry["sha256"] or len(data) != entry["byte_length"]:
            problems.append({"path": entry["path"], "problem": "HASH_MISMATCH"})
    return problems


def run_case(
    c: Container, case: FixtureCase, *, chunk: bool, derived: bool = False
) -> dict[str, Any]:
    adapter = c.parser_profiles[case.parser_profile]
    result: dict[str, Any] = {"case": case.name, "expected": case.expected}
    try:
        ingested = c.pipeline.ingest(
            case.source_id,
            UUID(case.variant_id),
            adapter.config_hash,
            c.qa_profiles[case.qa_profile],
        )
    except ContractError as exc:
        result.update(outcome=str(exc.code), detail=exc.details)
        return result
    result.update(
        outcome=str(ingested.status),
        extraction_state=str(ingested.run.extraction_state),
        parser_run_id=ingested.run.parser_run_id,
        raw_sha256=ingested.run.raw_sha256,
        clean_sha256=ingested.document.clean_sha256,
        blocks=len(ingested.document.blocks),
        qa_status=ingested.assessment.status,
        critical_omissions=ingested.assessment.critical_omissions,
    )
    if derived:
        result.update(
            document_sha256=_digest(ingested.document),
            block_ids=[b.block_id for b in ingested.document.blocks],
        )
    if chunk and ingested.indexable:
        chunkset = c.chunker.chunk(
            ChunkRequest(
                parser_run_id=ingested.run.parser_run_id,
                config_hash=c.chunker.config_hash,
                allowlisted_spans=ingested.document.locators,
                build_mode=BuildMode.SANDBOX_DEV,
            )
        )
        result.update(
            chunkset_id=chunkset.chunkset_id,
            set_hash=chunkset.set_hash,
            chunk_ids=chunkset.chunk_ids,
        )
        if derived:
            result["chunk_payload_sha256"] = [
                _digest(c.chunker.get_chunk(i)) for i in chunkset.chunk_ids
            ]
    return result


def derived_manifest(c: Container) -> dict[str, Any]:
    """Deterministic IDs, hashes and payload digests for the cross-OS comparison (D5)."""
    cases = [run_case(c, case, chunk=True, derived=True) for case in c.cases]
    body = {"schema": MANIFEST_SCHEMA, "registry_version": c.registry_version, "cases": cases}
    return {**body, "manifest_sha256": sha256_hex(canonical_json(body))}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sarag", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("verify-fixtures", help="check synthetic fixture bytes against MANIFEST.json")
    sub.add_parser("registry", help="show the synthetic source registry summary")
    ingest = sub.add_parser("ingest", help="registry -> parse -> QA (-> chunk) for one fixture")
    ingest.add_argument("case")
    ingest.add_argument("--chunk", action="store_true")
    sub.add_parser("smoke", help="E00 SANDBOX smoke over all synthetic fixtures (NON_BENCHMARK)")
    sub.add_parser("manifest", help="deterministic derived-ID manifest for cross-OS comparison")
    args = parser.parse_args(argv)

    c = build_container()
    try:
        if args.command == "verify-fixtures":
            problems = verify_fixtures(c)
            _print({"fixtures_ok": not problems, "problems": problems})
            return 1 if problems else 0
        if args.command == "registry":
            _print(
                {
                    "registry_version": c.registry_version,
                    "source_count": c.registry.source_count,
                    "variant_count": len(c.registry.variants()),
                    "approved_sources": 0,
                }
            )
            return 0
        if args.command == "ingest":
            cases = {k.name: k for k in c.cases}
            if args.case not in cases:
                parser.error(f"unknown case {args.case}; choose from {sorted(cases)}")
            _print(run_case(c, cases[args.case], chunk=args.chunk))
            return 0
        if args.command == "manifest":
            _print(derived_manifest(c))
            return 0
        results = [run_case(c, case, chunk=True) for case in c.cases]
        mismatches = [r["case"] for r in results if r["outcome"] != r["expected"]]
        _print(
            {
                "experiment": "E00",
                "mode": "SANDBOX_DEV",
                "non_benchmark": True,
                "registry_version": c.registry_version,
                "results": results,
                "mismatches": mismatches,
            }
        )
        return 1 if mismatches else 0
    except Exception as exc:
        return _fail(c, exc)


if __name__ == "__main__":
    raise SystemExit(main())
