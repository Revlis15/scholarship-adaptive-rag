"""M0: SC28 identifiers/hashing, SC29 envelope, DF12 errors, DF02 dependency direction."""

from __future__ import annotations

import ast
import uuid
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from sarag.app.settings import Environment, Settings
from sarag.contracts.envelope import RequestEnvelope
from sarag.contracts.errors import V31_ERROR_CODES, ContractError, ErrorCode, ErrorEnvelope
from sarag.contracts.ids import SHA256Hex, SourceId, canonical_json, content_id, new_uuid4
from sarag.contracts.locators import BBox, PdfLocator

SRC = Path(__file__).resolve().parents[1] / "src" / "sarag"


@pytest.mark.contract("SC28")
def test_canonical_json_is_order_independent_and_versioned() -> None:
    a = {"b": 1, "a": [1, {"y": "ệ", "x": None}]}
    b = {"a": [1, {"x": None, "y": "ệ"}], "b": 1}
    assert canonical_json(a) == canonical_json(b)
    assert canonical_json(a) == '{"a":[1,{"x":null,"y":"ệ"}],"b":1}'.encode()
    assert content_id("k", a) == content_id("k", b)
    assert content_id("k", a) != content_id("other-kind", a)
    assert len(content_id("k", a)) == 64


@pytest.mark.contract("SC28")
def test_identifier_types_reject_malformed_values() -> None:
    sha = TypeAdapter(SHA256Hex)
    sha.validate_python("a" * 64)
    for bad in ("A" * 64, "a" * 63, "g" * 64):
        with pytest.raises(ValidationError):
            sha.validate_python(bad)
    src = TypeAdapter(SourceId)
    src.validate_python("SRC056")
    for bad in ("SRC056_SUP1", "src056", "SRC56"):
        with pytest.raises(ValidationError):
            src.validate_python(bad)
    assert new_uuid4().version == 4
    with pytest.raises(ValidationError):
        RequestEnvelope(trace_id=uuid.uuid1())


@pytest.mark.contract("SC29")
def test_request_envelope_is_versioned_and_closed() -> None:
    env = RequestEnvelope(trace_id=new_uuid4())
    assert env.schema_version == "v1" and env.locale == "vi-VN"
    with pytest.raises(ValidationError):
        RequestEnvelope.model_validate({"trace_id": str(new_uuid4()), "build_mode": "OFFICIAL"})
    with pytest.raises(ValidationError):
        RequestEnvelope(trace_id=new_uuid4(), locale="en-US")  # type: ignore[arg-type]


@pytest.mark.contract("DF12", "T-N5-b")
def test_error_envelope_shape_and_codes() -> None:
    # V3.2 r3.1: the 44 V3.1 codes (ER01-ER24) are unchanged; ER25 + ER26 make 46.
    # Changed from "== 44" because V32-08 / O-11 add two public codes.
    assert len(ErrorCode) == len({c.value for c in ErrorCode}) == 46
    assert len(V31_ERROR_CODES) == 44
    assert set(ErrorCode) - V31_ERROR_CODES == {
        ErrorCode.INTERNAL_ERROR,
        ErrorCode.EXTRACTION_NOT_READY,
    }
    trace = new_uuid4()
    err = ContractError(ErrorCode.HASH_MISMATCH, "bytes differ", {"expected": "x"})
    env = err.envelope(trace)
    assert isinstance(env, ErrorEnvelope)
    assert env.model_dump(mode="json") == {
        "code": "HASH_MISMATCH",
        "message": "bytes differ",
        "trace_id": str(trace),
        "details": {"expected": "x"},
    }


@pytest.mark.contract("SC07")
def test_pdf_locator_requires_one_based_page_and_bounded_bbox() -> None:
    PdfLocator(page=1, bbox=BBox(x0=0, top=0, x1=10, bottom=10))
    with pytest.raises(ValidationError):
        PdfLocator(page=0, bbox=BBox(x0=0, top=0, x1=10, bottom=10))
    with pytest.raises(ValidationError):
        BBox(x0=10, top=0, x1=5, bottom=10)
    with pytest.raises(ValidationError):
        BBox(x0=-1, top=0, x1=5, bottom=10)


@pytest.mark.contract("DF02")
def test_domain_and_contracts_do_not_depend_on_adapters_or_app() -> None:
    forbidden = {
        "domain": ("sarag.adapters", "sarag.app"),
        "contracts": ("sarag.adapters", "sarag.app", "sarag.domain"),
    }
    offenders = [
        f"{path.name}: {node.module}"
        for layer, prefixes in forbidden.items()
        for path in (SRC / layer).rglob("*.py")
        for node in ast.walk(ast.parse(path.read_text("utf-8")))
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith(prefixes)
    ]
    assert offenders == []


def test_settings_from_environment() -> None:
    s = Settings.from_env({"SARAG_ENV": "ci", "SARAG_FIXTURES_DIR": "/tmp/fx"})
    assert s.env is Environment.CI and s.fixtures_dir == Path("/tmp/fx")
    with pytest.raises(ValidationError):
        Settings.from_env({"SARAG_ENV": "production"})
