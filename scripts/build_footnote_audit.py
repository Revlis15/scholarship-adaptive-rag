"""Every marker-to-note decision on the corpus, for a reviewer to check against the page (N2).

uv run python scripts/build_footnote_audit.py dataset

Writes dataset/audit/footnote_links.csv (git-ignored). It measures and approves nothing. Text is
cut short and any address is masked, so the file can be read next to the page image.
"""

from __future__ import annotations

import collections
import csv
import json
import sys
from pathlib import Path

from sarag.app.corpus import load_corpus
from sarag.domain.knowledge.contacts import mask_for_embedding
from sarag.domain.knowledge.footnotes import cell_markers, table_site
from sarag.domain.knowledge.models import BlockKind
from sarag.domain.knowledge.quality import note_index

FOCUS = (("V21-002", 6), ("DOC-003", 6), ("DOC-008", 15), ("V21-004", 6))


def main(dataset: Path) -> int:
    corpus = load_corpus(dataset)
    rows = []
    for entry in corpus.entries:
        result = corpus.ingest(entry)
        blocks = result.document.blocks
        notes = note_index(blocks)
        for block in blocks:
            context = block.table_context
            if block.kind is not BlockKind.TABLE or context is None:
                continue
            site = table_site(block.ordinal, block.locator, block.text)
            cells: dict[str, list[str]] = collections.defaultdict(list)
            for cell in context.cells:
                conflict = notes.multiplication_conflict(cell.text or "", site)
                if conflict is not None:
                    rows.append(
                        {
                            "source_id": entry.source_id,
                            "qa": result.qa.status,
                            "page": site.page,
                            "table_ordinal": block.ordinal,
                            "table_id": context.table_id,
                            "marker": "*",
                            "cells": f"r{cell.row_index}c{cell.col_index}",
                            "status": conflict.status.value,
                            "reason": conflict.reason,
                            "candidates": " ".join(
                                f"p{c.page}#{c.position}" for c in conflict.candidates
                            ),
                            "note_page": "",
                            "note_ordinal": "",
                            "note_start": "",
                        }
                    )
                for marker in cell_markers(cell.text or ""):
                    cells[marker].append(f"r{cell.row_index}c{cell.col_index}")
            for marker, where in sorted(cells.items()):
                link = notes.resolve(marker, site)
                note = link.note
                rows.append(
                    {
                        "source_id": entry.source_id,
                        "qa": result.qa.status,
                        "page": site.page,
                        "table_ordinal": block.ordinal,
                        "table_id": context.table_id,
                        "marker": marker,
                        "cells": " ".join(where[:8]),
                        "status": link.status.value,
                        "reason": link.reason,
                        "candidates": " ".join(f"p{c.page}#{c.position}" for c in link.candidates),
                        "note_page": getattr(note.locator, "page", None) if note else "",
                        "note_ordinal": note.ordinal if note else "",
                        "note_start": mask_for_embedding(note.text)[:80] if note else "",
                    }
                )
    target = dataset / "audit" / "footnote_links.csv"
    with target.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps(collections.Counter(r["status"] for r in rows)))
    print(json.dumps(collections.Counter(f"{r['qa']}/{r['status']}" for r in rows)))
    for source, page in FOCUS:
        for row in rows:
            if (row["source_id"], row["page"]) == (source, page):
                print(
                    source,
                    page,
                    row["marker"],
                    row["status"],
                    "|",
                    row["reason"],
                    "|",
                    row["candidates"],
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
