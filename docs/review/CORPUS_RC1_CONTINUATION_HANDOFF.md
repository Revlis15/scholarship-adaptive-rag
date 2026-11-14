# ScholarLens corpus RC1 continuation handoff

Checkpoint: 2026-11-14. **The master corpus-completion task remains INCOMPLETE.** This file is a continuation checkpoint, not a release or approval record.

## Resume state

- Repository: https://github.com/Revlis15/scholarship-adaptive-rag
- PR: https://github.com/Revlis15/scholarship-adaptive-rag/pull/9 (Draft, unmerged).
- Working branch: `fix/c2-v22-structured-html-ctsv-json-20261111`.
- Implementation commit: `12602a31c21530e0e4829df739a6a4f75a10cd50`. Check current branch SHA before edits; follow-up documentation may have a newer SHA.
- Canonical tracker: https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit . Existing tabs236/239/248/251/252/253 remain authoritative. No parallel live tracker was created.
- Full batch report: `V22_RC1_ORIGINAL_ACQUISITION_CATALOGUE_RUNTIME_20261114.md`; machine summary: `V22_RC1_HLK009_RUNTIME_SUMMARY_20261114.json`.

## Verified inventory and evidence limits

The registered baseline contains106 unique sources mapped to51 families. Proposed family lanes:26 bounded C1 candidates,10 identity holds,2 primary-source role/registration holds,9 supporting/reference groups and4 proposed exclusions. Thus38 candidate groups exist;36 currently list a primary in the original106. These are proposed roles, not owner-approved programme counts. Two newly captured DiscoverNUS originals remain outside106, in the source bridge. UPVD re-download is byte-identical to an existing source and is not a new source.

Tab236 still contains historical C1/C2 status fields which have not all been reconciled to the newest per-batch reports. Do not report an exact corpus-wide C1/C2 PASS total from those strings alone. C1 owner-approved and C3 ADMITTED remain0;26 preflight candidates are not an approvable allowlist. Existing PASS evidence should be preserved rather than re-created.

## Completed in this batch

1. Captured DiscoverNUS S1 HUST HTML and Areas PDF, SHA-verified, inspected and archived; updated17 claim rows with original SHA provenance. Original source-ID/ParserService/owner gates remain open.
2. Re-downloaded UPVD HUST URL: same registered nine-page V22G-054, preserving internal duration conflict and missing full13p issuer edition.
3. Added source-bound HLK-009 catalogue adapter and audit script. Actual ParserService produced100 tables/1951 course rows/19510 cells; all boxes match the archived source grid. Retained53 border issues, serial26 empty eligibility,39 text differences, header lineage and6 footnote issues. Overall C2 HOLD.
4. Reconciled Osaka HLK-004 v5 and AOTULE V22A-014 text-only prior technical PASS into tab236. Wrote/read back92 cells across existing tabs251/252/236/239.
5. Local focused regression86 PASS/3 private-fixture SKIP, Ruff/format PASS, changed-source mypy PASS. GitHub CI blocked before job execution by account payments/spending limit; confirmed from live run annotations.

## Priority execution queue

| Priority | Work | Evidence / completion condition |
|---|---|---|
| P0, account owner | Resolve GitHub Actions account billing/spending prerequisite | Run43547527073 annotations; rerun CI only after owner resolves. Do not modify payment/spending settings autonomously. |
| P0, independent of CI | Reconcile latest report evidence across all106 source rows | Read source-specific batches6,9,11,13,28 and Wave1 plus current pinned replays; retain Python3.13/older-PDF runtime caveats instead of blanket PASS. |
| P0, small RC1 lane | Finish bounded source/field review for eight Wave1 families | Existing242 runtime8,240 claims78,241 owner decisions8; prioritize Nitori/K71/EVN/Nhat Minh/Petrolimex and already-parsed AOTULE/Osaka primaries. Pending substantive terms must stay UNKNOWN/CONFLICTING. |
| P1 | Register DiscoverNUS S1 supplemental source IDs under controlled inventory edition; run source-specific ParserService and exact citations | Bridge251 rows2-3 and claims252 now contain actual RAW SHA; old106 membership is immutable. Preserve HTML contact region for private evidence, mask public projections. Areas PDF has independent left/right section lists; never pair same-row subjects across columns. |
| P1 | Obtain complete13p UPVD issuer guide | Current URL returns9p exact original V22G-054. Search issuer stable download; preserve edition and physical-vs-printed page numbers. G03 duration/deadline still requires issuer authority. |
| P1 | Finish HLK-009 reviewed exception/text/header/footnote mapping | Use saved exact RAW+QA;39 cell differences vs independent extraction include9 additional serials outside original53 border rows. No semantic label repair by guess. Source remains HOLD until exact mappings and QA pass. |
| P1 | Resolve remaining C1 issuer conflicts | Niigata final MEXT edition/adoption, ICCR G04 HRA edition and G05 mission age/deadlines, CCU track distinction and remaining gate14 work. |
| P1 | Controlled public-output privacy audit | Embedding/context/LLM/citation/detail/preview/API/UI/logs; use synthetic canaries, classify untested routes NOT_TESTED. ROLE email classification is not publication consent. |
| P2 | Build qualified RC1 candidate snapshot | Per-source/cycle SHA, parser/config, canonical content, locators, claim evidence, privacy/field authority and digest. No complete candidate snapshot exists yet. |
| P2 | Evaluation readiness | Align existing Golden/QREL with approved programme/cycle and chunk locators; retain unknown/conflict/abstain cases. Official baseline/evaluation waits on admission. |

## Reproduction of catalogue evidence

Download the original HLK-009 PDF from its registered Drive URI and the existing QA pack, preserving exact SHA. Use the new script after installing project dependencies:

```bash
uv run python scripts/v22_iccr_catalogue_audit.py \
  --root /private/original-raw \
  --manifest /private/original-raw/staging.json \
  --reference /private/qa/hlk009_1951x10_char_cell_locators_v3_review_flags.json \
  --reference-sha 4d1ce939f5ee4e5ea6056f9a004c4d47800a8b45af8c832517ad79c5ea7bf59f \
  --out /private/results/catalogue-audit.json
```

The manifest selects sourceHLK-009, MIMEapplication/pdf, parser key`v22_pdf_iccr_catalogue_hold`, and SHA`091a8799fe837e135861116a2bad0b0cafbaaf8b1eb565fcc811f6000f1c0d0b`. Its original URL must be the registered source/archive provenance. Do not use the same ID on a converted/rewritten PDF. Output is a reviewer audit, never an admitted ChunkSet or public citation.

## Durable artifacts

- DiscoverNUS original-byte supplement: https://drive.google.com/file/d/17T7V7yZua3qiDziYQg644Rt6Jf5Oqc-1/view
- ICCR actual-runtime cell audit: https://drive.google.com/file/d/11AsAt9AT2Tz5J2YzMfBewFZsaTc3cuRj/view
- Existing reviewer grid pack: https://drive.google.com/file/d/1lF79xei2Qj0FDySzl0aeDSrlKUU5TaMQ/view
- Original ICCR PDF: https://drive.google.com/file/d/1kNOJR_-zHYQQ5LL5Vfd9kmnehZlWPI4A/view

Do not repeat the successful raw acquisition or cell-box comparison unless source/parser changes invalidate them. The next useful work is source registration/citation and reconciliation for the smaller candidate lane, not more generic pass-count tests. Owner approval, publication approval and C3 signatures must remain independent.
