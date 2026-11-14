# ScholarLens V2.2 — C2 Batch 7: immutable RAW scope triage (12 November 2026)

**Scope:** Independent, source-bound RAW SHA-256 and HTML document-boundary preflight. This is **not** a `ParserService → locator → SourceQuality QA → preview` execution and grants **zero new C2 parser PASS**. No C1 approval or C3 admission.

**Tracking:** Source Manifest tab `218_V22_C2_B7_RAW_SCOPE_TRIAGE` (six source records). PR #9 remains draft and unmerged.

## Method and integrity

- Read exactly the original Google Drive HTML files recorded in the Source Manifest, rather than revisiting mutable publisher URLs.
- UTF-8 encoded the supplied file text, checked full SHA-256 against the existing per-source manifest pin, and independently inspected selected source/DOM boundary indicators. SHA-256 routine self-test with `abc` returned the standard reference digest.
- **6/6 match**, including five previously unaudited sources from queue tab 214 and an independent recheck of already-audited `HUC-008`.
- This only establishes byte identity and document-scope risk. No original RAW, names, contact numbers, or student content were committed to GitHub.

| Source | SHA-256 from manifest | Byte count | Preflight and deliberate gate |
|---|---|---:|---|
| `HUC-008` | `950253101d1707e3d8a604eeacc7bb115dc1db7e9b7295ff4bf7785941261b87` | 258515 | **HOLD unchanged:** selected NextData `exchange` matches DiscoverNUS 2026–27 but `content`, `info`, `notes` are empty. `exchanges` includes ten *other* records; their tables and policies must never be attributed to the selected programme. Batch 6's two CRITICAL findings remain. |
| `HLK-016` | `15d80f7caa1f56331cda7edfbb9aaa0a8c1bee827ef10258f16d8a43ff173553` | 124751 | HUST scholarship **listing page**, containing a DiscoverNUS news-item URL but not the full article. Acquire the article separately, fingerprint the new bytes, and disambiguate edition before C1. |
| `HUC-014` | `b80c5d7addd6e4b28bf920032df7d9bb1a33c4fd02ca87d5efa8f340007a2bc0` | 17383 | CTT **detail** page with `h3` and inline policy content under `col-md-9`; pre-eligibility evaluation notice, not a final award. Strict article root and claim-specific locators still needed. |
| `V22A-001` | `645d5f7b45716868bcabc356958c807140d09fa9b9f9c0b14165ba6849509ee0` | 16405 | CTT **detail** notice about KKHT result-publication timing. Do not promote amendment timing to a programme award. Needs source-bound DOM/claim-locator QA. |
| `V22G-023` | `d60b6fea2269f6ad6e88a30595c52681c0616195b2a42a0b93fda8afcdab9b46` | 21198 | CTT **listing** with ten `serviceContent` cards, including a link to the notice above. Do not parse ten cards as one scholarship programme or as a full amendment text. |
| `V22G-038` | `6c13faf47e1216bb65b54f93d30df3a63c14ee55a2e5fd431a8b761282560209` | 96784 | Generic Science Tokyo AOTULE home page. Supporting context only; no verified year-specific 2027 award article in this snapshot. |

## Accounting (do not conflate levels)

- Before Batch 7: **44/106 distinct original RAW sources** SHA-audited through the B4 accounting; Batch 6 replayed already-audited sources and therefore does not add 14 more distinct records.
- Batch 7: **5 newly checked SHA-pinned RAW sources**, plus 1 repeat. Provisional distinct RAW-integrity preflight becomes **49/106**, with **57/106 not yet checked at this layer**.
- **No additional actual ParserService/QA PASS recorded in Batch 7.** Refer to Batch 6 report/tab 217 for the latest true parser replay verdicts.
- All six records keep their previous C1 source roles/decisions and **`C3 = NOT_ADMITTED`**. No V2.2 index, C3 candidate allowlist, V2.1 snapshot, Gold/QREL, or `main` changes.

## Next operator work

1. Freeze and QA the *specific* linked HUST DiscoverNUS notice as a new evidence source before considering an edition-specific mapping to `HUC-008`. Current selected QLDT body remains empty; do not attempt a fuzzy fall-back to unrelated cards or reinterpret its registration metadata as an application deadline.
2. Extend source-scoped CTT detail extraction for `HUC-014` and `V22A-001` with byte-pinned original DOM locators and paragraph/line-level claim granularity. Explicitly keep `V22G-023` in a listing-only role.
3. Separately rerun UPVD PDF `V22G-054` with the exact pinned `pdfplumber==0.11.10` and `pypdfium2==5.14.0` environment, compare the five unverified table regions, and preserve the existing critical findings until visually checked. DOCX `V22G-055` table and conflicting 2025/2026 deadline remain HOLD pending C1 issuer evidence.
4. Perform contact suppression on a **private deployed UI** with real RAW and inspect response, citation panel, history, server logs, caches, and telemetry before any privacy release signoff. Do not expose original contact values in this PR or Sheet.

**Status:** New SHA integrity evidence recorded; parser C2 still **OPEN**, privacy release **OPEN**, C1 owner evidence **OPEN**, C3 **NOT_ADMITTED**.
