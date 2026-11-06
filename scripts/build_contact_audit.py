"""Contact audit over preview chunks (D675). Local only; writes under dataset/audit.

Run: uv run python scripts/build_contact_audit.py dataset

No plain person-named address is written: only a digest and a mask. Source files and chunk text
are unchanged; the transformation applies to the text sent to the embedding model.
"""

from __future__ import annotations

import collections
import csv
import json
import sys
from pathlib import Path

from sarag.domain.knowledge.contacts import (
    RULE_VERSION,
    ContactClass,
    classify_email,
    find_emails,
    mask_for_embedding,
    mask_person_contacts,
    record_for,
)
from sarag.domain.retrieval.tokenizer import VietnameseTokenizer


def main(dataset: Path) -> int:
    rows = [
        json.loads(line)
        for line in (dataset / "derived" / "preview_chunks.jsonl").read_text("utf-8").splitlines()
    ]
    metadata = json.loads((dataset / "derived" / "source_metadata.json").read_text("utf-8"))
    out = []
    for row in rows:
        for address in find_emails(row["text"]):
            record = record_for(address)
            is_role = record.contact_class is ContactClass.ROLE
            out.append(
                {
                    "source_id": row["source_id"],
                    "page": row["page_number"],
                    "preview_unit": row["chunk_id"],
                    "address_sha256": record.address_sha256,
                    "address_for_review": address if is_role else record.masked,
                    "domain": record.domain,
                    "class": record.contact_class.value,
                    "source_url": metadata[row["source_id"]]["original_url"],
                    "currentness": "UNKNOWN",
                    "dense_index": "MASKED",
                    "exact_lookup_candidate": "OWNER_OPT_IN" if is_role else "NO",
                    "chunk_text": "UNCHANGED",
                    "source_file": "UNCHANGED",
                    "rule_version": RULE_VERSION,
                    "reviewer_id": "",
                    "review_decision": "",
                }
            )
    leaks = sum(bool(find_emails(mask_for_embedding(row["text"]))) for row in rows)
    tokenizer = VietnameseTokenizer()

    def lexical_terms_with_address(text: str) -> bool:
        """The tokenizer splits an address, so its pieces are what BM25 would index."""
        terms = set(tokenizer.terms(text))
        return any(set(tokenizer.terms(a)) <= terms for a in find_emails(text))

    data_paths = {
        "dense_input_units_with_address": leaks,
        "dense_input_units_with_at_sign": sum("@" in mask_for_embedding(r["text"]) for r in rows),
        "bm25_units_with_address_terms": sum(
            lexical_terms_with_address(mask_for_embedding(r["text"])) for r in rows
        ),
        "bm25_units_with_address_before_policy": sum(
            lexical_terms_with_address(r["text"]) for r in rows
        ),
        "outbound_units_with_person_address": sum(
            any(
                classify_email(a) is ContactClass.PERSON_NAMED
                for a in find_emails(mask_person_contacts(r["text"]))
            )
            for r in rows
        ),
        "outbound_units_with_role_address": sum(
            bool(find_emails(mask_person_contacts(r["text"]))) for r in rows
        ),
        "snapshot_and_citation_units_with_address": sum(bool(find_emails(r["text"])) for r in rows),
        "header_context_units_with_address": sum(
            bool(find_emails(r["header_context"] or "")) for r in rows
        ),
    }
    target = dataset / "audit" / "contact_audit.csv"
    with target.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(out[0]))
        writer.writeheader()
        writer.writerows(out)
    classes = collections.Counter(r["class"] for r in out)
    unique = {r["address_sha256"]: r["class"] for r in out}
    summary = {
        "occurrences": len(out),
        "by_class": dict(classes),
        "unique_addresses": len(unique),
        "unique_by_class": dict(collections.Counter(unique.values())),
        "sources_with_person_named": len(
            {r["source_id"] for r in out if r["class"] == "PERSON_NAMED"}
        ),
        "units_with_address_after_masking": leaks,
        "data_paths": data_paths,
        "role_addresses": sorted({r["address_for_review"] for r in out if r["class"] == "ROLE"}),
    }
    (dataset / "audit" / "contact_audit_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), "utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
