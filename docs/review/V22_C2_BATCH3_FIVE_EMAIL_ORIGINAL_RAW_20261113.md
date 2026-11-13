# ScholarLens V2.2 — Batch 3 five additional original-RAW email masking replay

**Date:** 2026-11-13. **Scope:** five original HUST HTML sources that passed parser QA but carried EMAIL_REVIEW flags in the 2026-11-11 C2 Batch 3 report. **Non-admitting, non-publishing** technical check.

## Provenance and runtime

All five private original HTML files were fetched by the connected Drive owner scope and byte-count/SHA-256 compared with the existing V2.2 106-RAW SHA register. No address, phone number, RAW HTML or applicant data was uploaded to the GitHub repository or CI. Replayed with staging `ParserService → SourceQualityService → preview` under Python 3.12.13 and the pinned parser dependencies.

| Source | Parser QA | Blocks | QA preview groups | Distinct original email count | Email remains in embedding | Email remains in serialized QA preview | Email remains in `mask_person_contacts` output |
|---|---|---:|---:|---:|---:|---:|---:|
| HUC-006 IIT Gandhinagar | PASS | 4 | 1 | 1 | 0 | 0 | 0 |
| HUC-012 d'Annunzio | PASS | 9 | 1 | 1 | 0 | 0 | 0 |
| V22G-001 Fulbright | PASS | 13 | 2 | 1 | 0 | 0 | 0 |
| V22G-014 ASEA-UNINET | PASS | 10 | 3 | 4 | 0 | 0 | **3 ROLE mailboxes** |
| V22G-024 semiconductor programme | PASS | 11 | 2 | 1 | 0 | 0 | 0 |

## Interpretation

- Original canonical text remains intact for provenance. `mask_for_embedding` and recursive `V22StagingCorpus.preview` successfully mask *all* 5 sources' email strings.
- Four sources contain a person-classified address; person/answer masking hides those. The ASEA-UNINET document has four distinct address strings; **three class as ROLE**, one PERSON_NAMED. Under existing shared `contacts-v6` behavior, `mask_person_contacts` retains the three ROLE addresses by design, while masking the person-classified address. Do not label these ROLE values a confirmed personal-email leak, but equally do not authorize unreviewed field-level public contact publication.
- Because the source remains unadmitted and owner/steward source-field approval remains open, V22G-014 continues **PUBLIC_PRIVACY_RELEASE_HOLD** even though embedding and QA preview are masked. No shared policy rules were changed.
- HUC-010 ICCR remains a separate claim-granularity HOLD: one large canonical block is insufficient for precise citation attribution even though masking checks pass.

## Remaining release gates

Before any production citation/answer use: approve owner/steward field-level publication; verify role contact disclosure policy, API/citation/LLM/log/browser end-to-end masking against a separately authorized controlled environment; enforce C3 signed admission (currently 0/106), do not infer approval from C2 parser QA. Historical 2026-11-11 EMAIL_REVIEW status is retained in the Sheet audit note.

Sanitized local evidence `SCHOLARLENS_C2_FIVE_HUC_EMAIL_ORIGINAL_RAW_RECHECK_20261113.json` records SHA, counts, and truncated hashes of the role values, not any addresses.
