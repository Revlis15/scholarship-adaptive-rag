# V2.2 C2: Why four real HTML sources remain HOLD (2026-11-11)

**Scope:** source-only staging evidence. **No C3 admission, no production index, no Gold/QREL revision.**

The 10-source original-RAW preflight recorded 6 QA technical PASS and 4 HOLD
in Source Manifest tab `207_V22_C2_HTML_REAL_BATCH2`. These four HOLD sources
had 14 `HTML_LOCATOR_SCOPE_OVERBROAD` findings, without unresolved locators.
The article DOM was independently re-inspected; this report is **not** a new
repository parser run.

| Source | Prior overbroad locators | Original HTML structure | Remediation gate |
|---|---:|---|---|
| V22G-005 Soon-Gil Yoon | 3 | Bare text between `<strong>` labels and `<ul>` | Exact text-range locator; person-linked staff phone privacy review |
| V22G-006 CCU INTENSE | 2 | Inline strong/anchor/span with bare text | Exact text-range locator; separate *event* registration from scholarship deadline |
| V22G-009 Yeungnam GKS R&D | 4 | Long nested div with distinct adjacent claims | Exact claim ranges and programme/track/cycle review |
| V22G-020 Hạt Ngọc Mùa Vàng | 5 | Lengthy spans of event/news prose | Exact claim ranges; signed applicant rules required |

## Root cause

`HtmlLocator` currently stores only `element_path` and `capture_ref`.
Some HTML contains text directly under a parent alongside separately tagged
children. The generic walker emits a block for that loose text using the
parent's element locator. But the parent includes more than the block text.
The audited parser correctly flags this with CRITICAL
`HTML_LOCATOR_SCOPE_OVERBROAD`.

**Do not** turn the CRITICAL finding into a WARN, mark such parent citation
as precise, or assign fictional child paths. Content may be factually present
without a valid claim-specific citation.

## Proposed fix path (requires separate design/compatibility gate)

1. Specify an immutable, typed HTML text-span provenance representation:
   existing `HtmlLocator` + validated ordered text-node/offset range,
   or an independent immutable `CitationSpan` mapping to the original bytes.
2. Define normalization semantics (source original DOM vs canonical NFC
   text), entity decoding and UTF-8/Unicode offset rules. Carry original SHA.
3. Update parsing block IDs, chunk provenance, locator validation, citation
   rendering, review/allowlist semantics and any identity/release hashes
   **explicitly**. Existing V2.1 paths must remain valid and stable.
4. Add synthetic fixtures for mixed bare text, nested strong/span, duplicate
   substrings, entities, line wraps and ambiguous multi-node ranges.
5. Re-run the selected original-RAW 4-source preflight and verify exact
   original path + substring scope, chunk attribution and no missing claims.
   Retain HOLD on any unresolved/overbroad case.

## Independent phone privacy gate

The original V22G-005 source contains two staff-associated telephone numbers
in its contact section. Existing `ContactMaskingPolicy` masks email
addresses, **not** these phone numbers. Before this source is ever
indexable, either exclude that contact section with source-verified block
boundaries or implement an explicitly reviewed phone redaction policy for
index inputs, prompts, citations and answers. A source-specific omission
must not erase adjacent scholarship amount, eligibility or deadline facts.
Do not copy the phone values into test snapshots or review reports.

Other source-specific review gates remain separate: V22G-006 is primarily
an information-session announcement (its event registration cutoff is not
a scholarship application deadline); V22G-009 needs GKS R&D track/cycle
verification; V22G-020 is supporting news rather than a complete formal
award rule.

## Evidence / status

- Source Manifest: `207_V22_C2_HTML_REAL_BATCH2`, `208_V22_C2_HOLD_TRIAGE`.
- Original RAW SHA-256 are pinned in these tabs and the original-bytes
  manifest. No corpus bytes are committed to this PR.
- Prior batch2 real RAW: 10 sources SHA verified; 6 technical PASS, 4 HOLD.
- C3: **0/106 ADMITTED** (unchanged). This document is not approval.
