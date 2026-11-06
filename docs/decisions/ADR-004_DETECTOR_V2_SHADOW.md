# ADR-004: Detector v2 for `UNVERIFIED_TABLE_STRUCTURE`, shadow mode only

| Field | Value |
|---|---|
| Status | PROPOSED. Shadow research allowed by D672. Not approved for production QA. |
| Production | The R3 detector stays authoritative. QA code does not import the v2 module (tested). |
| Blocked on | A named human reviewer labelling the 72 samples and seeded controls. |

## Context

The R3 detector is deliberately fail-closed: it raises CRITICAL on text that looks like a table
without a ruled grid. On HUST V2.1 it raises 498 findings. An AI annotation of a seeded, stratified
sample of 72 suggested 61 false positives, 6 real tables and 5 unclear cases. Those are not human
labels (D672). A 45 pt crop was simulated and lost 1 of the 6 AI-labelled real tables, so it is
rejected.

## Decision

`sarag.adapters.parsers.table_detection_v2` runs the unchanged R3 logic on cleaned inputs:

- **MARGIN_RAIL:** removes tiny words stacked in one narrow x band at the outer page edge. It is
  detected per page from the text, not by a fixed crop; longer words in that band stay. A stack
  with digits or with gaps like table rows is table data and stays.
- **LIST_MARKER:** a bullet is not a column. A number or letter is a list marker only when a
  sentence follows it; a short value after "A." or "1." may be a real label column, so it stays.
- **DOT_LEADER:** only a table of contents is removed: three or more dot-leader lines on the page
  whose ending numbers have at most three digits and never go down. A price list stays.

`scripts/run_detector_shadow.py` runs both detectors on the same inputs and reports, for each v1
finding, whether v2 still flags it, plus anything only v2 raises. Two counts are reported because
they are not a 1-to-1 mapping: `v1_still_flagged_by_v2` (v1 regions a v2 region overlaps) and
`v2_findings_raised` (regions v2 raises itself).

Measured after the safety fixes of CX-005 and the price-list fix: v1 498, still flagged 185, v2 raised
184, only-v2 0. Each safer rule costs false-positive reduction (still flagged 157, then 182, now 185).
On the stored AI labels: TRUE_TABLE 6/6 flagged, FALSE_POSITIVE 48/61 cleared, UNCLEAR 5/5 flagged.
None of these are human labels (0 of 74 filled), and the sample comes from v1 findings, so misses of
both detectors are not measured. `scripts/sample_detector_fp.py` rebuilds the 72 samples from seed
20261104 and fails on any difference.

## Acceptance criteria for any production proposal

All must hold on **human** labels, and the switch needs its own owner decision:

1. No missed real table among the human-labelled samples and the seeded true-table controls.
2. V2 raises no finding class that v1 would have missed on the synthetic R3 fixtures.
3. T-R3-a, T-R3-b and T-R3-c still pass, and new regression tests cover each rule.
4. The false-positive reduction is reported with its confidence interval. With only a handful of
   real tables in the sample, 6/6 on AI labels has a wide interval (0.61 to 1.00) and proves little;
   more real-table controls are needed.
5. Existing findings are not silently removed from records: a change re-runs QA with a new detector
   version, and the old findings stay in history.

## Consequences

Until then nothing changes in QA: v2 results never lift a HOLD and are stored only under
`dataset/audit/fp_study/`.
