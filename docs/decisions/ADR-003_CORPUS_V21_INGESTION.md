# ADR-003: Ingesting HUST Corpus V2.1

| Field | Value |
|---|---|
| Status | PROPOSED. Direction recorded in the Decision Log: D660, D661, D663, D665-D677. Owner signoff through the repository approval record is pending (D677). |
| Frozen contract | `docs/review/V3_2_AMENDED_CONTRACT.md` r3.1 and the r3.2 amendment stay byte-identical. The contract delta is `docs/review/V3_2_R3_3_SOURCEID_BLOCKSPLIT_PROPOSED.md`. |
| Data | Real corpus and Gold stay in the git-ignored `dataset/`. Nothing here deploys them. |

## Context

The dataset intake gate found that the code could not ingest the real corpus: `SourceId` rejected
all 60 IDs, 4 PDFs crashed the parser, HTML tables always raised CRITICAL, and the pdfplumber text
path lost evidence (54/78 PDF evidence spans contiguous, against 78/78 with PDFium).

## Decisions

1. **SourceId r3.3 (proposed delta to SC01/SC03/SC28).** Pattern
   `^(?:SRC\d{3}|(?:DOC|HUST|V21)-\d{3})$`. `SRC###` stays valid, so synthetic fixtures and their
   derived IDs do not change.
2. **New adapters, old adapters kept.** `HybridPdfParserAdapter` and `StructuredHtmlParserAdapter`
   have their own `parser_id`. The synthetic registry keeps the old adapters, so derived manifests
   are unaffected.
3. **PDF.** PDFium (`pypdfium2==5.14.0`) for body text and reading order; `pdfplumber==0.11.10` for
   ruled tables and the R3 detector. A character belongs to the cell holding its centre. Grid lines
   within 5 pt are one line, because Word-exported tables draw each cell's lines separately.
   Adjacent grid rows join only when a merged cell spans both and no column would hold two
   different texts; rows with no text are dropped. If a word would be lost or two texts would share
   a slot, the table stays as parsed and QA keeps flagging it.
   Two texts in one column are one wrapped cell only when a merged cell spans both rows and nothing
   visible is drawn between them. A fill is invisible only when it has the colour already beneath
   it, in drawing order: Word's white line backgrounds on a white cell draw nothing, but a white
   cell on a coloured panel is a real edge (V21-012 p4). Removed row edges stay on record in the
   INFO finding `TABLE_ROWS_JOINED`.
   A one-row ruled box holding a bare marker and its text is a note block. A page-number line that
   PDFium lists first on a page does not decide where tables go.
4. **HTML.** Full grid with rowspan/colspan. A first-row header without `<th>` is reported as WARN
   `HTML_TABLE_HEADER_INFERRED` until a person reviews it (D667). A headerless table of at most two
   columns becomes `key | value` paragraphs. Site chrome is removed by a testable rule
   (`is_boilerplate`): semantic tags, ARIA roles and exact class/id tokens, never inside
   `<main>`/`<article>` except `<nav>`.
   A first row that is plainly a record (a date in a column of dates) is not used as a header. The
   table reports WARN `HTML_TABLE_HEADERLESS`, and QA holds it because its cells have no header.
5. **Per-table structure declarations (D665).** `TableDeclaration` is keyed by source SHA-256, parser
   version, page or element path, and a grid fingerprint. It states header rows, label column or
   NONE, and layout `DATA_TABLE`, `GRID` or `FORM`, with evidence and reviewer. Only an `APPROVED`
   declaration from an authorized reviewer with matching evidence digest is used. The source is
   parsed again and QA runs unchanged, so a wrong declaration still fails. If the source, parser
   version or table changed, the source gets CRITICAL `TABLE_DECLARATION_STALE`.
   `FORM`/`GRID`/`RECORDS` read rows as text, which removes the table from table checks: that is why
   only a person may declare them. `RECORDS` is a headerless table whose rows are whole records, so
   a merged label repeats on every row it spans.
6. **Severities, thresholds and the R3 heuristic are unchanged.** A detector v2 needs its own ADR
   and regression tests (D666). The authorized reviewer list is empty by default, so nothing is
   approved until the operator names a real person.
   Two note rules changed, and the owner should confirm them:
   - An asterisk is multiplication only with evidence on both sides: an amount with its currency
     before it and a count with a time unit after it (CX-009). This removes the
     `UNRESOLVED_FOOTNOTE_MARKER` of HUST-003 and HUST-004 and no other finding on the corpus.
     Anything else stays a marker and must resolve to a real note.
   - A marker links to a note only when the link can be checked (N2): the note follows the table on
     its page, before the next table, in the same column, and is the only such note. A table repeated
     with the same first row on the next page is one table, and a document's sole note with that
     marker may sit on the very next page (T36). Everything else is `UNRESOLVED` or `AMBIGUOUS`:
     nothing is attached, the note keeps its own place, and QA holds the table. Severity and
     thresholds are unchanged. Before, a marker fell back to the first note in the document with the
     same symbol, and QA could not see the wrong link.
7. **Selective decision metadata (D669).** For DOC-026 and HUST-042 only, digits that the signature
   overlay draws inside the blanks of the printed `Số: / ngày / tháng` line are read, on an
   in-memory flatten. All other overlay glyphs are discarded before any text exists. The printed
   signer name under the seal is removed from clean content.
8. **Structured chunking.** Strategy `STRUCTURE_AWARE_SPLIT` splits an oversized block at line,
   sentence or word boundaries, and an oversized table row group by rows, then inside a row. Each
   piece records its parent block and offsets in `Chunk.parts`, keeps the full header in
   `header_context` (and in the text unless the header exceeds half the limit), and keeps every note
   its own cells or header reference. A note too long to travel with the rows gets its own pieces,
   once per table, naming the note block and the table; each row piece keeps the marker and the
   note's locator. A unit that still cannot fit (one word over the limit) is refused with
   `CHUNK_CONFIG_INVALID`, never silently oversized. This is a proposed delta to the rule "blocks
   are never split", which still holds for `STRUCTURE_AWARE`. Unset `parts` is not serialized, so
   r3.2 identities do not move.
9. **Candidate release (D668).** `CandidateRelease` binds the manifest, build config and corpus root.
   It verifies as `SIGNED` only with valid Ed25519 signatures from an owner and a steward who are
   different signers (labels compared after normalization) with different public keys, each a
   canonical large-order Ed25519 point in one exact base64 spelling, in an operator-provided keyring,
   and with no open blocker. A signature covers the release and its own role, signer, key and time.
   The builder enforces the signed build config, not only the signed manifest (N1).
   The keyring is empty by default. `SignedReleaseAuthority` derives admissions only from verified
   releases. No identity or signature is created by code.
10. **Contact e-mail (D675, N1, N4).** Source files, clean text and the internal chunk snapshot are
    unchanged. The BM25 and dense stages run `ContactMaskingPolicy` themselves, so a provider never
    sees an address, and the builder rebuilds the effective config from the wired stages and refuses
    a candidate build when it differs from the signed hash or lacks a working policy. The LLM prompt,
    citation excerpts and answers carry no person-named address. Classification fails closed: an
    address is ROLE only when its local part is made of known function words. Exact lookup, for any
    address, is off until the owner decides. See `docs/review/PRIVACY_END_TO_END_AUDIT.md`.
11. **Data hygiene (D663).** `/dataset/` in `.gitignore` and `.dockerignore`; `check_repo_hygiene.py`
    (run in CI over `git ls-files`, which includes staged files) refuses dataset paths, corpus-style
    file names and HTML outside the synthetic fixtures.

## Licences (package metadata, installed versions)

| Package | Version | Licence |
|---|---|---|
| pypdfium2 | 5.14.0 | BSD-3-Clause, Apache-2.0, plus bundled-dependency licences |
| pdfplumber | 0.11.10 | MIT |
| pdfminer.six | 20260107 | MIT |
| cryptography | 50.0.2 (already required by pdfminer.six) | Apache-2.0 OR BSD-3-Clause |

PyMuPDF (AGPL) is not a dependency. It was only used as an independent comparison outside the repo.
This table is not a legal opinion (D661).

## Consequences

- `preview_rows` measures what the chunker would group, including HOLD documents. It assigns no
  `chunk_id`, passes no gate and feeds no index, so it is not a candidate build.
- `CANDIDATE_BUILD` still needs signed admissions and a signed manifest release (V32-11).
- Detector changes follow ADR-004, in shadow mode only.
- Gold RC1 is `AI_DELEGATED`: usable for development and experiments, no tuning on TEST, and a
  10-15 case human check before publication (D662).
