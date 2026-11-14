"""Source-safe semantic fingerprint for C2 candidate-policy deduplication.

Never use this digest as a raw source identity, signed approval or release digest.
The upstream caller must keep every original source ID and SHA-256 separately.
"""

from __future__ import annotations

from sarag.contracts.ids import content_id

from .html import _text, _TreeBuilder


def policy_text_fingerprint(
    content_html: str,
    *,
    programme_id: str,
    cycle_id: str,
) -> str:
    """Return an exact-text dedupe key scoped to one programme and intake cycle.

    Visually identical public policy content from eHUST/CTSV can share a semantic
    group without erasing source provenance. Different cycles or meaningful
    rule differences never get automatically combined.
    """
    if not programme_id.strip() or not cycle_id.strip():
        raise ValueError("programme_id and cycle_id are required for safe policy dedupe")
    builder = _TreeBuilder()
    builder.feed(content_html)
    builder.close()
    visible = _text(builder.root, "", "policy-fingerprint", [])
    normalized = " ".join(visible.split())
    if not normalized:
        raise ValueError("policy has no usable public content")
    return content_id(
        "v22_policy_text",
        {
            "programme_id": programme_id,
            "cycle_id": cycle_id,
            "visible_text": normalized,
        },
    )
