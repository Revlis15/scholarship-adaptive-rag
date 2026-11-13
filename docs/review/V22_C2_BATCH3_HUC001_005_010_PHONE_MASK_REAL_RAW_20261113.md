# ScholarLens V2.2 — Original RAW phone masking recheck (2026-11-13)

**Scope:** C2 non-admitting privacy audit of the three HUST HTML sources flagged in Batch 3 (2026-11-11). This is *not* a C1 approval, C3 admission, deployment, browser test or unrestricted public citation release.

## Immutable originals

The original bytes were fetched privately from the existing Google Drive corpus, kept outside the repository, and SHA-256 checked against the existing 106-source SHA register. No contact strings, student/application personal records, or raw pages were uploaded to GitHub.

| Source | SHA-256 verified | Parser QA | Canonical blocks | QA preview groups | Source phone-like strings |
|---|---|---|---:|---:|---:|
| HUC-001 — Science Tokyo AOTULE Summer 2027 | `afaaf9f3ac5527cd87890184c38a08c6f9bcca676f25545a8f665ed431b6f89e` | PASS | 21 | 6 | 1 |
| HUC-005 — Niigata Doctoral Scholarship 2027 | `7c37a8fe0200c2257fd90f5e866ac82506eac876983f0f72a6eb5ee85b937e1d` | PASS | 12 | 4 | 1 |
| HUC-010 — ICCR Scholarship 2026–27 | `4b57d35fa431c3a975fd72c2d2ad064837ca66f5272607ba06f75a0acefe3051` | PASS | 1 | 2 | 1 |

## Exact source replay and outbound checks

- Non-admitting `load_v22_staging → ParserService → SourceQualityService → preview` was run against all three originals under pinned Python 3.12.13, pdfplumber 0.11.10 and pypdfium2 5.14.0; raw SHA and document block counts matched the prior manifest.
- The source canonical text intentionally retains original contacts as immutable provenance.
- For each of the three source texts, actual contact strings in canonical text were compared against `mask_for_embedding`, `mask_person_contacts` and the **serialized complete nested** `V22StagingCorpus.preview` output. No original phone string remained in any of those three outbound representations. All phone-like matches under the two tested Vietnamese/international detection patterns were zero in these representations; `[PHONE]` was present as expected.
- Embedding and exported preview replaced personal/role email strings with `[EMAIL]`; no original raw source contacts were copied into this report.
- Full original RAW content and application forms were neither indexed nor published. This run did not call a deployed endpoint or test production HTTP headers/logging/tracing.

**Technical result:** three formerly leaking HTML sources PASS the *local original-byte mask regression* in the three verified outbound representations. The older Batch 3 `PHONE_LIKE_UNMASKED_IN_EMBED_AND_ANSWER_HOLD` describes the 2026-11-11 state and must be retained as history, not treated as the current measured result.

## Remaining release gate

**Public privacy release remains HOLD.** Need a separately approved, controlled end-to-end API/UI/citation/log replay with negative phone examples, complete index/retrieval→LLM→citations→JSON response checks and masking of any operator-side export; C1 owner/source-steward field-level signoff; C3 signed admission (0/106 to date). HUC-010 additionally needs claim-level segmentation because one large canonical block is too coarse for reliable specific citations. Do not infer that a technical parser PASS or local masking PASS authorizes publishing.

Internal sanitized proof: `SCHOLARLENS_C2_THREE_HUC_PHONE_ORIGINAL_RAW_RECHECK_20261113.json` (SHA-bound source metrics and only truncated salted phone digests; no contact values).

## Pinned existing regression suite with all three private originals

Staged only within the private local QA workspace, the three immutable, manifest-verified originals were supplied to the existing guarded tests that normally SKIP if private RAW is absent. Using Python 3.12.13 and pinned dependencies, the following existing test files were executed without adding source documents to the repository:

- `tests/test_c2_phone_privacy.py` — three original-RAW parameterizations plus synthetic outbound masking/preview controls.
- `tests/test_c2_phone_outbound_e2e.py` — synthetic only, verifies index/retrieval/LLM/citation/serialized API-answer non-disclosure.
- **Result: 13 passed, 0 failed, 0 skipped**; JUnit XML recorded in the local audit workspace. No secret contact values printed or committed.

This raises the confidence of the narrowly scoped phone-mask regression. **It still does not test an authenticated, deployed public endpoint or browser, production log aggregation, the owner-approved contact disclosure policy, or every other private source. PUBLIC PRIVACY RELEASE: HOLD.**
