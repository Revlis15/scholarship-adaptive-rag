# ScholarLens V2.2 — Wave 1 C2 primary RAW runtime / locator replay

Date: 2026-11-12. Scope: eight previously shortlisted HUST scholarship / mobility primary sources; **reviewer-only non-admitting local replay**. **C1 HOLD; C2 primary-only technical QA PASS; C3 0/106 ADMITTED; G1/G2 Gold not finalized.**

## Execution and provenance

- Reused eight original private RAW bytes already acquired from the HUST archive, five CTSV ScholarshipInfo JSON files and three HUST HTML article/notice snapshots. Computed each SHA-256 and checked against Source Manifest `236_RC1_SOURCE106_QA`; **8/8 match**. No raw files, source texts or application personal data committed.
- Extracted a source-only GitHub archive snapshot retained from 2026-11-12 10:31 local C2. Compared Git blob SHA for relevant branch files to PR #9 head `96c1cbc44d066e6330f7a664caf230ec43478103`: `hust_article.py`, `ctsv_json.py`, `v22_structures.py` matched. Updated local `v22_staging.py` to the exact PR head blob `be6d6fcf8dfc95852241c7537d791b74416fbc36` (international-phone preview mask), then reran everything. This is **not** a complete git checkout or a claim that every repository file equals PR head.
- Ran `load_v22_staging` → registered SourceScope/SourceVariant → `ParserService` → `IngestionPipeline/QA` → non-indexing structure-aware **PREVIEW**, then individually resolved every typed HTML locator on the identical original RAW bytes. Canonical source paths were not inferred from edited text.
- Source-set digest: `777acaadaad5481a03f3e027be2cd96512a5e1ce824f3e890b53f28ae6bb3cd6`.
- For CTSV JSON, the staging `original_url` was the captured Drive archive URI because the original API permalink was not separately established; this is a **canonical publisher URL gap**, not proof of URL identity. HUC-001/HUC-004 used canonical URLs supplied in their original HTML. No C1 URL authority was claimed.

## Exact local execution results

| Source | Parser/version | QA | Canonical blocks | Preview groups | Original DOM/JSON locator findings |
|---|---|---|---:|---:|---|
| V22J-265 Nitori | hust-ctsv-scholarship-json / 1 | PASS | 23 | 2 | 4 exact JSON fields; 19 paths found |
| V22J-250 K71 | hust-ctsv-scholarship-json / 1 | PASS | 21 | 2 | 4 exact JSON fields; 17 paths found |
| HUC-001 AOTULE | hust-news-v22-audited-article-html / 3 | PASS | 21 | 6 | 9 exact child spans; 12 paths found |
| HUC-004 Osaka OUICP | hust-news-v22-audited-article-html / 3 | PASS | 12 | 2 | 6 exact child spans; 6 paths found |
| HUC-013 Trần Đại Nghĩa | hust-ctt-v22-notice-scoped / 2 | PASS | 38 | 4 | 37 exact child spans; 1 path found |
| V22J-249 EVN | hust-ctsv-scholarship-json / 1 | PASS | 18 | 2 | 4 exact JSON fields; 14 paths found |
| V22J-266 Nhật Minh | hust-ctsv-scholarship-json / 1 | PASS | 20 | 2 | 4 exact JSON fields; 16 paths found |
| V22J-260 Petrolimex | hust-ctsv-scholarship-json / 1 | PASS | 29 | 3 | 3 exact JSON fields; 26 paths found |

**Totals:** 8/8 input SHA PASS; 8/8 C2 staging QA PASS; **182 canonical blocks**, **23 preview groups**, **52 exact original HTML child-span text SHA+boundary matches**, **19 exact JSON metadata values** and **111 original DOM path-existence matches**, **0 locator validation failures** under these checks. An `HtmlLocator` path-existence match is **not** equivalent to checking semantic entailment, all character offsets, table-cell correctness or publisher approval. No full Gold claim→chunk QREL was created.

Additional machine checks: zero orphan preview-part block IDs or out-of-bound offsets in these 8 runs; zero `CreateMail`/`CreateUser`/contact operational metadata values emitted by CTSV canonical blocks; **8/8 unsigned attempts to run the real structure-aware CANDIDATE_BUILD were rejected `ADMISSION_UNSIGNED`**. This is correct; preview groups are *not* indexable ChunkSets.

## Remaining blockers and owner gates

1. **C1 publisher/claim authorization and role:** 8 Wave1 source/field approvals remain unsigned. `V22G-017` generic portal is proposed QUARANTINE for Nitori, pending owner signoff.
2. **Supporting originals:** AOTULE `HLK-001/002/003`, `V22A-014/015`; Osaka `HLK-004/005`; Trần Đại Nghĩa `HLK-013/V22A-025`; Nhật Minh eHUST duplicate were not fully rehashed/replayed in this run. Amount/eligibility claims depending on these annexes stay HOLD.
3. **Trust and privacy:** AOTULE original HTML contains programme contacts in an article section. Extraction path existence and masking preview tests do not establish all public display/PII policies; proof of safe source-field admission still required.
4. **Gold:** 32 Wave1 G0 questions are only candidates; their 69 relations to 78 C1 claim IDs were earlier checked for *referential integrity*, not entailment. QREL cannot be finalized before C3/C4.
5. **Other difficult C2 sources:** legacy Ruse OLE original table-cell locators and scanned PDF matrix positions remain separately HOLD, as previously reported in C2 Batches 31–32. They are not among these eight primary RAW.

## Deliverables and controls

- Working Sheet tab: `242_RC1_W1_C2_RUNTIME_8`, 8 source-by-source rows with original SHA, parser config SHA, typed locator counts, preview counts, signed-admission denial, annex and owner statuses. Existing signed/frozen tabs untouched.
- Local reviewer-only artifacts (not pushed into repository): `wave1_staging_smoke.json`, `wave1_source_locator_audit.json`, and 8-entry source-bound staging manifest. Raw/corpus/Gold are git-ignored; SHA-pinned evidence on disk only.
- **Gate decision:** C2 primary RAW technical parse/provenance **PASS in measured scope**; composite programme-level C2 **PARTIAL/HOLD** until annexes, claim-level entailment, privacy and source-field approval complete. C1 HOLD. C3 0/106 ADMITTED. No merge, deploy, index, or Gold freeze.

Next action: source-specific claim-to-block relation checks on the 78 Wave1 guarded claims (with true caveats/unknowns), real RAW re-fetch and source-bound annex QA, then return only claim/field-level publication decisions to owner. Do not retry hard OLE/scanned PDF work on sources outside initial RC1 if it blocks a smaller valid release.


## Follow-up original-claim anchor and hard-source replay

- On the same eight SHA-pinned original RAW and current PR9 parser implementation, checked **47 selected high-impact C1 claim IDs** with text-presence probes per original canonical block. All **47/47** probes found the required direct source text and returned source-locked typed locator + block ID + text SHA-256. Source counts: Nitori 7; K71 5; AOTULE 5; Osaka 4; Trần Đại Nghĩa 7; EVN 4; Nhật Minh 6; Petrolimex 9. The probed groups include grant value, eligibility branch thresholds, exclusive/inclusive cutoff words, programme/edition scope and grant uncertainty.
- **Interpretation:** a source-text anchor means necessary literal source evidence exists, **NOT** that the whole atomic claim has been semantically approved or that a Gold answer is correct. Negative/absence cases and cross-document annex evidence are not resolved by a matched phrase. In tab `240_RC1_W1_CLAIM_EVIDENCE`, updated exactly these 47 `C2_claim_locator_status` cells to `PRIMARY_RAW_TEXT_ANCHOR_FOUND;SEMANTIC_AND_CHUNK_QREL_PENDING`, leaving owner/C3 decisions untouched.
- In tab `242_RC1_W1_C2_RUNTIME_8`, recorded per-source 7/5/5/4/7/4/6/9 anchor counts (total 47); tab `243_RC1_C2_HARD_SOURCE_HOLDS` tracks two extra separately blocked originals.
- Independently rendered **both pages** of source `V22A-003` SeoulTech scanned PDF directly, visually inspected matrix o/x availability markings with multilevel headings and merged school cells. Replayed source SHA `6bb527ec4f106965afd3e62cc99f588be9b4b0b3293514f76e1f06c59d36bfdd` under the **exact PR9** `V22ScannedPdfHoldAdapter` v4 (blob `413eed5408a63102e5c04c55d4c1e4301bcfa616`): **HOLD, 0 canonical blocks, 0 previews**, two `PDF_IMAGE_ONLY_PAGE_UNVERIFIED` CRITICAL findings plus `INSUFFICIENT_CONTENT`. Never promote OCR/inferred rows into citations.
- Replayed exact `V22A-016` Ruse OLE `.doc` SHA `275cd5582cdff4d132fea27a434cee04ff3a53fd71aa1f4b6821027f7907cdfa` with original Word-OLE hold adapter v1 (matching PR9 blob `7cf740aec16401c20136218493edae22fa6c48ed`): **HOLD, 0 canonical blocks, 0 previews**, `LEGACY_OLE_DOC_ORIGINAL_TABLE_LOCATOR_UNVERIFIED` CRITICAL plus `INSUFFICIENT_CONTENT`. Previous 134-row/804-cell PDF conversion audit remains secondary.
- These extra HOLD sources are not in Wave1 primary 8. Their correct refusal preserves the partial-release path: do not allow unrelated legacy OLE/scan obstacles to block an otherwise approved smaller RC1, but record their source-specific C1/C2 blockers.

**Additional evidence:** local non-admitting reviewer output `wave1_claim_anchor_audit.json` (47 positive SHA/typed-locator references, no source text); `hard_sources_hold_replay.json` (two sources); `wave1_source_locator_audit.json` (182 block proofs). The source-bound audit scripts and original RAW remain local/private, not added to Git. 


## Gold G0 evidence readiness crosswalk (separate from C3)

Compared the 32 `52_V22_G0_W1_Q32` questions with the 78 `240_RC1_W1_CLAIM_EVIDENCE` source-claim records and the 47 primary-source positive text-anchor probes. Of **69 claim references** across 32 questions, **49 question-to-claim references** pointed to positively text-anchored primary claims (some claims appear in multiple questions). Classified the question-level readiness:

- 20 questions: all required claim IDs have primary text anchors (**not** full semantic correctness / official chunk QREL).
- 10 questions: one or more required claim IDs still lack direct text-anchor proof; additional claim/annex checks needed.
- 1 question `W1Q-008`: ABSTAIN over the absent **numeric renewal CPA/DRL** values for Chắp Cánh K71. Absence must be established over the eventual approved bounded corpus; do not create fake positive text evidence.
- 1 question `W1Q-016`: Osaka 50,000 JPY/month / maximum 3 months requires original host annex `HLK-004`, not included in this eight-primary-source replay. Must stay HOLD until verified.

Recorded all 32 cases in newly created Gold working tab `53_V22_G0_W1_EVIDENCE_GATE`, with anchored count, total refs, unresolved claim IDs, scoped blocker and next action. All remain `CANDIDATE_NOT_GOLD`, `UNMAPPED_UNTIL_C4`; no held-out split or Gold verdict was silently changed.
