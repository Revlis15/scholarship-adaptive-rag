"""Regression on the real corpus, for a machine that holds dataset/ (D677). Skipped in CI.

Protects the 109 evidence spans, the 36 split groups and Table A. It reads Gold RC1 and never
writes to it. These tests measure preview units, so passing them is not Gate D.
"""

from __future__ import annotations

import collections
import csv
import json
import re
import subprocess
import sys
import unicodedata
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "dataset"
GOLD_ZIP = DATASET / "gold_rc1" / "HUST_V21_Gold_RC1_AIdelegated.zip"
GOLD_SHA = "0651952677cfac7fd11ff8bd092cd30c7aed620c8115f9adacf34f6f3bccc175"
MAPPER = DATASET / "gold_rc1" / "extracted" / "map_qrels_v2.py"
# Measured 2026-11-04. Raise it when spans improve; never lower it without a recorded decision.
PRESERVED_FLOOR = 94

# Skipped only when the real dataset is absent. A dataset that is here but damaged is an error.
_DATASET_PRESENT = DATASET.exists()
pytestmark = pytest.mark.skipif(not _DATASET_PRESENT, reason="real dataset is not on this machine")

# Expected values quote the corpus, so they live with it (git-ignored), never in this file.
_TERMS_FILE = DATASET / "review" / "regression_terms.json"
REQUIRED_TERMS = frozenset(f"t{i:02d}" for i in range(1, 60))
_NOT_LOADED = "<dataset absent: every test here is skipped>"


class FixtureError(Exception):
    """dataset/ is here, but a file this suite depends on is missing or wrong."""


def load_terms(path: Path) -> dict[str, str]:
    """All or nothing: a test must never run with only part of its expected values."""
    try:
        data = json.loads(path.read_text("utf-8"))
    except FileNotFoundError:
        raise FixtureError(f"{path.name} is missing") from None
    except ValueError as exc:
        raise FixtureError(f"{path.name} is not valid JSON: {exc}") from None
    if not isinstance(data, dict):
        raise FixtureError(f"{path.name} must be an object of key to text")
    missing, extra = REQUIRED_TERMS - set(data), set(data) - REQUIRED_TERMS
    if missing or extra:
        raise FixtureError(f"{path.name}: missing {sorted(missing)}, unexpected {sorted(extra)}")
    empty = sorted(k for k, v in data.items() if not isinstance(v, str) or not v.strip())
    if empty:
        raise FixtureError(f"{path.name}: not a non-empty text: {empty}")
    return data


if _DATASET_PRESENT and not GOLD_ZIP.exists():
    raise FixtureError(f"dataset/ exists but {GOLD_ZIP.name} is missing")
_TERMS = load_terms(_TERMS_FILE) if _DATASET_PRESENT else {}


def _T(key: str) -> str:
    if not _DATASET_PRESENT:
        return _NOT_LOADED  # only fills collection-time parameters of tests that are skipped
    if key not in _TERMS:
        raise FixtureError(f"unknown regression term {key}")
    return _TERMS[key]


def _tokens(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFC", text).casefold())


@pytest.fixture(scope="module")
def corpus_run(tmp_path_factory: pytest.TempPathFactory) -> dict[str, object]:
    from sarag.app.corpus import CHUNK_CONFIG, load_corpus, preview_rows

    corpus = load_corpus(DATASET)
    results = {e.source_id: corpus.ingest(e) for e in corpus.entries}
    rows = [
        row
        for source_id, result in results.items()
        for row in preview_rows(result, source_id, CHUNK_CONFIG.max_chars)
    ]
    folder = tmp_path_factory.mktemp("mapping")
    chunks = folder / "chunks.jsonl"
    chunks.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), "utf-8")
    subprocess.run(
        [
            sys.executable,
            "-I",
            str(MAPPER),
            "--chunks",
            str(chunks),
            "--index-build-id",
            "PREVIEW-NOT-A-BUILD",
            "--output",
            str(folder / "out"),
        ],
        check=True,
        capture_output=True,
    )
    mapping = list(
        csv.DictReader((folder / "out" / "01_chunk_qrels_proposed.csv").open(encoding="utf-8-sig"))
    )
    return {"results": results, "rows": rows, "mapping": mapping}


def test_gold_package_is_unchanged() -> None:
    import hashlib

    assert hashlib.sha256(GOLD_ZIP.read_bytes()).hexdigest() == GOLD_SHA


def test_109_spans_are_present_and_mapper_floor_holds(corpus_run: dict[str, object]) -> None:
    with zipfile.ZipFile(GOLD_ZIP) as package:
        qrels = json.loads(package.read("qrel_evidence_spans96.json"))
    spans = [(q["source_id"], s["text"]) for q in qrels for s in q["spans"]]
    assert len(spans) == 109
    by_source: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
    for row in corpus_run["rows"]:  # type: ignore[attr-defined]
        by_source[row["source_id"]].update(_tokens(row["text"]))
    low = []
    for source_id, text in spans:
        want = collections.Counter(_tokens(text))
        kept = sum(min(v, by_source[source_id][k]) for k, v in want.items())
        if kept / sum(want.values()) < 0.88:
            low.append((source_id, text[:50]))
    assert low == []
    statuses = collections.Counter(m["mapping_status"] for m in corpus_run["mapping"])  # type: ignore[attr-defined]
    assert statuses["FULL_SINGLE_CHUNK"] + statuses["SPLIT_ACROSS_CHUNKS"] >= PRESERVED_FLOOR


def test_block_text_survives_into_units(corpus_run: dict[str, object]) -> None:
    results = corpus_run["results"]
    by_source: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
    for row in corpus_run["rows"]:  # type: ignore[attr-defined]
        by_source[row["source_id"]].update(_tokens(f"{row['text']} {row['header_context'] or ''}"))
    for source_id, result in results.items():  # type: ignore[attr-defined]
        blocks = collections.Counter(_tokens(" ".join(b.text for b in result.document.blocks)))
        assert not blocks - by_source[source_id], source_id


def test_no_unit_exceeds_the_limit(corpus_run: dict[str, object]) -> None:
    assert all(len(r["text"]) <= 1200 for r in corpus_run["rows"])  # type: ignore[attr-defined]


def test_36_split_groups_do_not_leak() -> None:
    with zipfile.ZipFile(GOLD_ZIP) as package:
        gold = [
            json.loads(x) for x in package.read("gold_main60_V21_RC1.jsonl").decode().splitlines()
        ]
        groups = [json.loads(x) for x in package.read("split_groups36.jsonl").decode().splitlines()]
    assert len(groups) == 36
    splits: dict[str, set[str]] = collections.defaultdict(set)
    for case in gold:
        splits[case["strict_group_id"]].add(case["split"])
    assert all(len(v) == 1 for v in splits.values())


def _block_of(corpus_run: dict[str, object], source: str, page: int, needle: str) -> object:
    from sarag.domain.knowledge.models import BlockKind

    result = corpus_run["results"][source]  # type: ignore[index]
    return next(
        b
        for b in result.document.blocks
        if b.kind is BlockKind.TABLE and getattr(b.locator, "page", 0) == page and needle in b.text
    )


def _lines(block: object) -> list[str]:
    return block.text.split("\n")  # type: ignore[attr-defined]


def _units(corpus_run: dict[str, object], source: str) -> list[str]:
    return [r["text"] for r in corpus_run["rows"] if r["source_id"] == source]  # type: ignore[attr-defined]


def _table_a_values(corpus_run: dict[str, object]) -> dict[tuple[str, str], str]:
    from sarag.domain.knowledge.models import BlockKind
    from sarag.domain.knowledge.ports import BlockDraft
    from sarag.domain.knowledge.table_structure import with_header_structure

    block = _block_of(corpus_run, "V21-004", 6, _T("t04"))
    draft = with_header_structure(
        BlockDraft(
            kind=BlockKind.TABLE,
            text=block.text,  # type: ignore[attr-defined]
            locator=block.locator,  # type: ignore[attr-defined]
            table_context=block.table_context,  # type: ignore[attr-defined]
            table_geometry=block.table_geometry,  # type: ignore[attr-defined]
        ),
        3,
        0,
    )
    assert draft.table_context is not None
    return {
        (
            " ".join(h.text for h in c.row_header_refs),
            " / ".join(h.text for h in c.col_header_refs),
        ): c.text or ""
        for c in draft.table_context.cells
        if c.row_index >= 3 and c.col_index > 0 and (c.text or "").strip()
    }


def test_table_a_keeps_direction_labels(corpus_run: dict[str, object]) -> None:
    values = _table_a_values(corpus_run)
    incoming_students = _T("t01")
    incoming_staff = _T("t02")
    assert values[(_T("t36"), incoming_students)] == "1"
    assert values[(_T("t37"), incoming_staff)] == "1"
    assert values[(_T("t38"), incoming_students)] == "1"
    assert values[(_T("t38"), incoming_staff)] == "1"
    assert values[(_T("t39"), incoming_students)] == "2"
    assert values[(_T("t40"), incoming_students)] == "2"
    assert values[(_T("t41"), incoming_students)] == "2"
    assert values[(_T("t41"), incoming_staff)] == "2"
    assert not [k for k in values if k[0] == _T("t04")]
    assert not [k for k in values if "OUTGOING" in k[1]]


def test_table_a_sao_tome_is_one_row_with_its_note(corpus_run: dict[str, object]) -> None:
    """CX-002: 3 header rows + 18 body rows; the name, the qualified value and Staff stay linked."""
    block = _block_of(corpus_run, "V21-004", 6, _T("t04"))
    context = block.table_context  # type: ignore[attr-defined]
    assert (context.grid_dimensions.rows, context.grid_dimensions.cols) == (21, 5)
    values = _table_a_values(corpus_run)
    row = _T("t03")
    assert values[(row, _T("t01"))] == (_T("t05"))
    assert values[(row, _T("t02"))] == "2"
    assert not [k for k in values if k[0] in (_T("t57"), _T("t58"))]
    assert [getattr(ref, "page", None) for ref in context.footnote_refs] == [6]
    holding = [u for u in _units(corpus_run, "V21-004") if _T("t42") in u]
    assert len(holding) == 1
    assert _T("t06") in holding[0]
    assert holding[0].count(_T("t09")) == 1
    # The page 3 note with the same marker keeps its own place in the body text.
    assert any(u.startswith(_T("t44")) or _T("t45") in u for u in _units(corpus_run, "V21-004"))


def test_table_a_follows_the_sentence_that_introduces_it(corpus_run: dict[str, object]) -> None:
    from sarag.domain.knowledge.models import BlockKind

    blocks = corpus_run["results"]["V21-004"].document.blocks  # type: ignore[index]
    table = next(
        i for i, b in enumerate(blocks) if b.kind is BlockKind.TABLE and _T("t04") in b.text
    )
    intro = next(i for i, b in enumerate(blocks) if b.text.startswith(_T("t46")))
    assert intro < table


@pytest.mark.parametrize(
    ("source", "page", "needle", "row"),
    [
        (
            "V21-002",
            6,
            _T("t04"),
            _T("t10"),
        ),
        ("V21-002", 6, _T("t04"), _T("t11")),
        (
            "V21-010",
            4,
            "ALGERIA",
            _T("t12"),
        ),
        (
            "V21-010",
            4,
            "ALGERIA",
            _T("t13"),
        ),
        (
            "V21-010",
            4,
            _T("t14"),
            _T("t15"),
        ),
        # DOC-015's old t17 literal repeats one merged-cell value three times.
        # Its source-verified 4-column replacement lives in test_doc015_table_extraction.py.
        ("V21-008", 2, _T("t18"), _T("t19")),
    ],
)
def test_wrapped_rows_join_into_one_row(
    corpus_run: dict[str, object], source: str, page: int, needle: str, row: str
) -> None:
    assert row in _lines(_block_of(corpus_run, source, page, needle))


def test_cells_with_a_visible_gap_stay_separate_rows(corpus_run: dict[str, object]) -> None:
    """A white cell on a coloured panel has a visible edge: two programmes, not one wrapped cell."""
    lines = _lines(_block_of(corpus_run, "V21-012", 4, _T("t20")))
    assert sum(line.startswith(_T("t47")) for line in lines) == 1
    assert sum(line.startswith(_T("t48")) for line in lines) == 1
    assert not [line for line in lines if "Automotive Systems Engineering Industrial" in line]


@pytest.mark.parametrize(
    ("source", "page", "needle", "row"),
    [
        ("DOC-005", 1, _T("t21"), _T("t21")),
        ("DOC-005", 1, _T("t21"), _T("t22")),
        ("V21-011", 3, _T("t23"), _T("t24")),
        ("V21-011", 3, _T("t23"), _T("t25")),
    ],
)
def test_evidence_values_stay_in_their_table_on_their_page(
    corpus_run: dict[str, object], source: str, page: int, needle: str, row: str
) -> None:
    assert row in _block_of(corpus_run, source, page, needle).text  # type: ignore[attr-defined]


def test_evidence_values_stay_on_the_same_row(corpus_run: dict[str, object]) -> None:
    """Bag-of-words cannot see a value moved to the wrong row; these pin the row itself."""
    fees = _lines(_block_of(corpus_run, "DOC-005", 1, _T("t21")))
    assert any(_T("t21") in r and _T("t22") in r for r in fees)
    assert any(_T("t49") in r and _T("t50") in r for r in fees)
    assert any(_T("t51") in r and _T("t52") in r for r in fees)
    deadlines = _lines(_block_of(corpus_run, "V21-011", 3, _T("t23")))
    assert any(_T("t53") in r and _T("t24") in r for r in deadlines)
    assert any(_T("t53") in r and _T("t54") in r for r in deadlines)
    assert any(_T("t55") in r and _T("t56") in r for r in deadlines)


def test_every_table_row_reaches_a_unit_whole(corpus_run: dict[str, object]) -> None:
    """A row longer than a chunk may split inside its pieces; any other row stays one line."""
    from sarag.app.corpus import _grid_complete
    from sarag.domain.knowledge.models import BlockKind

    broken = []
    for source, result in corpus_run["results"].items():  # type: ignore[attr-defined]
        joined = _units(corpus_run, source)
        text = "\n".join(joined)
        for block in result.document.blocks:
            context = block.table_context
            if block.kind is not BlockKind.TABLE or context is None or not _grid_complete(context):
                continue
            header_rows = {h.row_index for path in context.column_header_paths or [] for h in path}
            slot = {
                (y, x): c
                for c in context.cells
                for y in range(c.row_index, c.row_index + c.rowspan)
                for x in range(c.col_index, c.col_index + c.colspan)
            }
            for y in range(context.grid_dimensions.rows):
                if y in header_rows:
                    continue
                line = " | ".join(
                    slot[(y, x)].text or "" for x in range(context.grid_dimensions.cols)
                )
                if len(line) < 500 and line not in text:
                    broken.append((source, y, line[:60]))
    assert broken == []


def test_timeline_first_record_is_not_a_header(corpus_run: dict[str, object]) -> None:
    from sarag.domain.knowledge.models import BlockKind

    result = corpus_run["results"]["HUST-038"]  # type: ignore[index]
    block = next(b for b in result.document.blocks if b.kind is BlockKind.TABLE)
    assert not any(block.table_context.column_header_paths)
    assert "HTML_TABLE_HEADERLESS" in {f.code for f in result.qa.findings}
    assert not result.indexable
    units = [u for u in _units(corpus_run, "HUST-038") if _T("t43") in u]
    assert units and not any(_T("t59") in u for u in units)


@pytest.mark.parametrize(
    ("source", "months"),
    [("HUST-003", _T("t26")), ("HUST-004", _T("t27"))],
)
def test_multiplication_is_not_a_marker_and_the_source_stays_blocked(
    corpus_run: dict[str, object], source: str, months: str
) -> None:
    result = corpus_run["results"][source]  # type: ignore[index]
    assert months in " ".join(_units(corpus_run, source))
    assert "UNRESOLVED_FOOTNOTE_MARKER" not in {f.code for f in result.qa.findings}
    assert result.qa.status == "WARN" and not result.indexable


def test_nothing_was_promoted_without_a_person(corpus_run: dict[str, object]) -> None:
    results = corpus_run["results"]
    assert sum(r.indexable for r in results.values()) == 29  # type: ignore[attr-defined]
    assert not (DATASET / "review" / "table_declarations.json").exists()
    assert not (DATASET / "review" / "qa_adjudications.json").exists()


def test_rc2_proposal_is_quote_only_and_clean() -> None:
    path = DATASET / "review" / "gold_rc2_proposal" / "patch.json"
    patches = json.loads(path.read_text("utf-8"))["patches"]
    assert {(p["case_id"], p["source_id"]) for p in patches} == {
        ("HQ-017", "DOC-022"),
        ("HQ-025", "HUST-042"),
        ("HQ-039", "HUST-039"),
        ("HQ-048", "HUST-039"),
        ("HQ-051", "V21-010"),
        ("HQ-052", "V21-010"),
    }
    for patch in patches:
        assert "|" not in patch["proposed_text"]
        assert patch["status"] == "PROPOSED_NOT_APPLIED"
        assert patch["reviewer_id"] is None and patch["reviewed_at"] is None
        assert patch["checks"]["letters_unchanged_from_rc1"]
        assert not patch["checks"]["words_missing_from_parser_text"]
        assert bool(patch["governance"]) == (patch["split"] == "TEST")
    by_case = {p["case_id"]: p["proposed_text"] for p in patches}
    assert _T("t28") in by_case["HQ-025"] and _T("t29") in by_case["HQ-025"]
    assert "within" in by_case["HQ-017"] and _T("t30") in by_case["HQ-017"]
    assert _T("t31") in by_case["HQ-051"] and _T("t32") in by_case["HQ-051"]
    assert _T("t33") in by_case["HQ-052"] and _T("t34") in by_case["HQ-052"]
    assert by_case["HQ-039"].endswith(_T("t07"))
    assert _T("t08") not in by_case["HQ-048"]


def test_no_address_reaches_the_dense_input(corpus_run: dict[str, object]) -> None:
    """Counted on raw "@", so an address the pattern misses shows up here."""
    from sarag.domain.knowledge.contacts import mask_for_embedding

    left = [
        mask_for_embedding(r["text"])
        for r in corpus_run["rows"]  # type: ignore[attr-defined]
        if "@" in mask_for_embedding(r["text"])
    ]
    assert len(left) == 1 and _T("t35") in left[0]


def test_shadow_report_names_both_counts() -> None:
    report = json.loads(
        (DATASET / "audit" / "fp_study" / "shadow_comparison.json").read_text("utf-8")
    )
    assert report["mode"] == "SHADOW_NOT_PRODUCTION"
    assert {"v1_findings", "v1_still_flagged_by_v2", "v2_findings_raised"} <= set(report)
    assert report["v2_findings_raised"] == sum(
        s["v2_findings"] for s in report["per_source"].values()
    )


def test_printed_signer_names_are_not_in_units(corpus_run: dict[str, object]) -> None:
    text = " ".join(
        r["text"]
        for r in corpus_run["rows"]  # type: ignore[attr-defined]
        if r["source_id"] in ("DOC-026", "HUST-042")
    )
    assert not re.search(r"(?:PGS|GS)\.?\s*TS", text)


@pytest.mark.parametrize(("source", "page"), [("V21-002", 6), ("DOC-003", 6), ("DOC-008", 15)])
def test_marker_on_a_shared_symbol_links_nothing_on_these_pages(
    corpus_run: dict[str, object], source: str, page: int
) -> None:
    """N2: seen on the page images. These tables have no note that their marker can be tied to."""
    from sarag.domain.knowledge.footnotes import NoteLinkStatus, cell_markers, table_site
    from sarag.domain.knowledge.models import BlockKind
    from sarag.domain.knowledge.quality import note_index

    result = corpus_run["results"][source]  # type: ignore[index]
    blocks = result.document.blocks
    notes = note_index(blocks)
    tables = [
        b
        for b in blocks
        if b.kind is BlockKind.TABLE and getattr(b.locator, "page", 0) == page and b.table_context
    ]
    marked = 0
    for table in tables:
        site = table_site(table.ordinal, table.locator, table.text)
        for cell in table.table_context.cells:
            for marker in cell_markers(cell.text or ""):
                marked += 1
                link = notes.resolve(marker, site)
                assert link.status is not NoteLinkStatus.RESOLVED
                assert link.note is None and link.candidates
        assert not table.table_context.footnote_refs
    assert marked
    assert "UNRESOLVED_FOOTNOTE_MARKER" in {f.code for f in result.qa.findings}
    assert result.qa.status == "HOLD" and not result.indexable


def test_a_numbered_list_around_a_table_links_nothing_on_doc_008_p13(
    corpus_run: dict[str, object],
) -> None:
    """IR-04: (1) above, (2) and (3) below, as seen on the page image. QA must say so."""
    from sarag.domain.knowledge.footnotes import NoteLinkStatus, table_site
    from sarag.domain.knowledge.models import BlockKind
    from sarag.domain.knowledge.quality import note_index

    result = corpus_run["results"]["DOC-008"]  # type: ignore[index]
    blocks = result.document.blocks
    table = next(
        b for b in blocks if b.kind is BlockKind.TABLE and getattr(b.locator, "page", 0) == 13
    )
    site = table_site(table.ordinal, table.locator, table.text)
    link = note_index(blocks).resolve("(2)", site)
    assert link.status is NoteLinkStatus.AMBIGUOUS and link.note is None
    assert not table.table_context.footnote_refs
    assert any(
        f.code == "UNRESOLVED_FOOTNOTE_MARKER"
        and "marker (2)" in f.message
        and f.locator == table.locator
        for f in result.qa.findings
    )
    assert result.qa.status == "HOLD" and not result.indexable


def test_only_a_note_that_follows_its_table_links_on_the_corpus(
    corpus_run: dict[str, object],
) -> None:
    from sarag.domain.knowledge.footnotes import NoteLinkStatus, cell_markers, table_site
    from sarag.domain.knowledge.models import BlockKind
    from sarag.domain.knowledge.quality import note_index

    for result in corpus_run["results"].values():  # type: ignore[attr-defined]
        notes = note_index(result.document.blocks)
        for block in result.document.blocks:
            if block.kind is not BlockKind.TABLE or block.table_context is None:
                continue
            site = table_site(block.ordinal, block.locator, block.text)
            for cell in block.table_context.cells:
                for marker in cell_markers(cell.text or ""):
                    link = notes.resolve(marker, site)
                    if link.status is NoteLinkStatus.RESOLVED:
                        assert link.note is not None and link.note.ordinal > block.ordinal
                        assert link.note.locator in block.table_context.footnote_refs


def test_coverage_is_reported_in_three_tiers() -> None:
    tiers = json.loads((DATASET / "audit" / "gate_d_coverage.json").read_text("utf-8"))
    assert tiers["tier1_preview_all_60_sources"] == {"preserved": 94, "spans": 109}
    assert tiers["tier2_indexable_sources_only"]["preserved"] == 52
    assert tiers["tier3_per_case"]["fully_covered"] == 17
    assert tiers["tier3_per_case"]["positive_cases"] == 57
    assert tiers["open_spans"] == 15


def _study_files() -> dict[str, bytes]:
    study = DATASET / "audit" / "fp_study"
    return {p.name: p.read_bytes() for p in study.iterdir() if p.is_file()}


def test_the_72_samples_rebuild_from_their_seed_and_the_check_writes_nothing() -> None:
    before = _study_files()
    report = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "sample_detector_fp.py"), str(DATASET)],
        check=True,
        capture_output=True,
        text=True,
    )
    result = json.loads(report.stdout)
    assert result["reproduced_exactly"] and result["size"] == 72
    assert result["human_labels"] == 0
    assert _study_files() == before


def test_v21_011_pages_read_in_their_visual_order(corpus_run: dict[str, object]) -> None:
    """A page number at the foot of the page is listed last and no longer leads its tables."""
    from sarag.domain.knowledge.models import BlockKind

    blocks = corpus_run["results"]["V21-011"].document.blocks  # type: ignore[index]
    for page in range(2, 7):
        on_page = [b for b in blocks if getattr(b.locator, "page", 0) == page]
        numbers = [i for i, b in enumerate(on_page) if b.text.strip() == str(page)]
        assert numbers and all(b.kind is not BlockKind.TABLE for b in on_page[numbers[0] :]), page


def _git_visible_files() -> list[str]:
    listed = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
    )
    if listed.returncode != 0:
        pytest.skip("not a git checkout")
    return listed.stdout.splitlines()


def test_no_corpus_phrase_in_files_that_git_would_track() -> None:
    """Five or more words in a row taken from the corpus or Gold must stay in dataset/."""
    rows = [
        json.loads(line)
        for line in (DATASET / "derived" / "preview_chunks.jsonl").read_text("utf-8").splitlines()
    ]

    def norm(text: str) -> str:
        return re.sub(r"\s+", " ", text).casefold()

    corpus = norm(" ".join(r["text"] for r in rows))
    with zipfile.ZipFile(GOLD_ZIP) as package:
        corpus += norm(package.read("qrel_evidence_spans96.json").decode())
    found = []
    for name in _git_visible_files():
        path = ROOT / name
        if name.startswith("fixtures/") or path.suffix not in (".py", ".md", ".yaml", ".toml"):
            continue
        if not path.exists():
            continue
        for piece in re.findall(r"[^\n\"\'`|]{20,}", path.read_text("utf-8", errors="ignore")):
            if len(piece.split()) >= 5 and norm(piece.strip()) in corpus:
                found.append((name, len(piece)))
    assert found == []


def test_real_address_never_reaches_a_tracked_file() -> None:
    from sarag.domain.knowledge.contacts import find_emails

    rows = (DATASET / "derived" / "preview_chunks.jsonl").read_text("utf-8").splitlines()
    real = {a.lower() for line in rows for a in find_emails(json.loads(line)["text"])}
    found = []
    for name in _git_visible_files():
        path = ROOT / name
        if path.exists() and path.suffix in (".py", ".md", ".csv", ".json", ".yaml", ".toml"):
            text = path.read_text("utf-8", errors="ignore").lower()
            found += [name for address in real if address in text]
    assert found == []
