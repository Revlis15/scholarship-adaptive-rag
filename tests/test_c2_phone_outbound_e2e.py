"""End-to-end phone non-disclosure via candidate index, retrieval, prompt, citation, API JSON.

Synthetic fixtures only: these checks do not assert the production staging app has
the C3 release approval or that a browser UI was independently validated.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import test_corrective_pass as tc


@pytest.mark.parametrize(
    ("source_id", "phone"),
    [
        ("HUC-001", "0912 345 678"),
        ("HUC-005", "024 3869 4242"),
        ("HUC-010", "+84 912 345 678"),
    ],
)
def test_phone_never_leaves_index_llm_citation_or_serialized_answer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    source_id: str,
    phone: str,
) -> None:
    marker = "Scholarship eligibility for " + source_id
    page = (
        "<!doctype html><html><body><p>" + marker + "</p>"
        "<p>Admissions office, contact " + phone + " for questions.</p>"
        "</body></html>"
    ).encode()
    monkeypatch.setattr(tc, "CONTACT_PAGE", page)
    service, llm, spy, _ = tc._served(tmp_path)
    response = service.ask({"query": marker + " " + phone}, tc.AUTH)
    serialized = response.model_dump_json()
    # Test all renderable payloads, including citation excerpts and future JSON wrappers.
    serialized_json = json.dumps(response.model_dump(mode="json"), ensure_ascii=False)
    emitted = (*llm.prompts, *spy.seen, serialized, serialized_json)
    only_digits = "".join(c for c in phone if c.isdigit())
    assert llm.prompts
    for payload in emitted:
        assert phone not in payload
        assert only_digits not in "".join(c for c in payload if c.isdigit())
    for citation in response.citations:
        assert phone not in citation.excerpt
    assert "PHONE" in " ".join((*llm.prompts, serialized))
