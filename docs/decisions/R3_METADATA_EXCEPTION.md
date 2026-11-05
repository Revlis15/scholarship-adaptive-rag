# F-01 decision: R3 UI metadata exception

**Approved by the owner on 2026-11-05 for this exact snapshot and the scope below.** The basis is the owner's direct decision in the conversation of that date, recorded here by Claude Code. There is no signature and no identity check: the gate checks that this record matches the snapshot, not who wrote it.

The owner's words: "Cho phép sử dụng metadata HUST đã làm sạch trong repository ScholarLens và môi trường staging có đăng nhập, phục vụ demo và kiểm thử UI/UX với backend FastAPI."

## What the owner approved

Exactly one snapshot of public, cleaned HUST metadata in this repository and in the staging site behind sign-in and the invite allowlist, for the R3 UI only: metadata of 22 programmes, 24 cycles and 71 source records.

| Item | Value |
|---|---|
| Snapshot version | `HUST-R3-META-2.1.4` |
| Snapshot digest (`hust-r3-snapshot-digest/1`) | `ec2f2f99e539e01e17d207a84f8e8d0301f7cc723f10d3fe088f56d66ec962fe` |
| Producer output | SHA-256 `49ebeb098888bcfee4f35f69df86ca7ff1dde2b921f00d853b5f0a336fea98a0` |
| Components | The four files listed in the block below, with their SHA-256 |
| Field list and audience | `docs/review/R3_METADATA_EXCEPTION_PROPOSAL.md`, `web/content/hust_r3/schema.json` |

### Conditions the owner set before approval

The author's audit of 2026-11-05 is in `CLAUDE_R3_F01_VERIFICATION_REPORT.md`. It covers the snapshot before the owner's follow-up decisions, which `CLAUDE_R3_F01_DELTA_REPORT.md` applies. The independent review of the final candidate is `CODEX_R3_PROTOTYPE_V1_SIGNOFF.md`. These reports are not committed to this repository.

| Condition | Author's audit result |
|---|---|
| Sources of the metadata | 60 VERIFIED, 11 NOT_VERIFIED because no archived file exists, 0 MISMATCH |
| Provenance of the deadlines | All three lines match their sources word for word. The year in the first line stays an unverified anomaly; ISS-002 stays `CONFLICT_CANDIDATE` |
| The links | Audited: 54 VERIFIED, 6 NOT_VERIFIED, 1 INACCESSIBLE, 0 MISMATCH of 61. The owner then withheld 4, so this snapshot allows 57: 54 VERIFIED and 3 NOT_VERIFIED |

If the owner changes a snapshot file, the digest changes and this record must be remade.

### Scope

- UI metadata only. Learner and admin data stay separated on the server.
- Distribution: the Git repository, and Netlify server output after sign-in and the allowlist check.
- Purpose: demo and UI/UX testing with the synthetic FastAPI backend.
- The FastAPI chat backend stays synthetic with test doubles. HUST metadata must not be described as evidence the backend used.
- The six withheld links stay out of distribution: `DOC-017`, `DOC-020`, `DOC-023`, `DOC-024`, `DOC-025`, `HUST-026`.

### Not allowed by this decision

- Original corpus PDF or HTML files.
- Gold Dataset, QREL or benchmark data.
- Secrets, tokens or private sharing links.
- Opening admission, indexing, approval, publication or any research gate.
- Production release.
- Presenting the test doubles as a RAG model that uses an LLM or the real HUST corpus.

### Exceptions the owner accepted

1. `overlay.json`, admin part only: three deadline lines of ISS-002, as printed in the sources. The first keeps the source's year 2025 and weekday "(Thứ Sáu)", without correcting either. ISS-002 stays `CONFLICT_CANDIDATE`.
2. 57 links in `url-policy.json`. Three stay shown, labelled "Liên kết chưa được xác minh": `DOC-016`, `V21-016`, `V21-018`. Each link's audit status now reaches invited accounts as `docs[].linkAudit`. A check on 2026-11-05 does not prove that any link stays public or valid.
3. Invited learners can open PENDING and REJECTED source records in the source drawer, without their withheld links.

### What invalidates this decision

Any change to a component, the snapshot version, the schema version, the producer hash or the controlled delta changes the digest. The gate then refuses this record, and the owner must decide again on the new digest.

## The decision

The gate checks that this record exists and matches the snapshot, in `scripts/check_repo_hygiene.py` and in every Netlify build through `npm run build`. It does not authenticate who wrote it.

<!-- R3-DECISION-BEGIN -->
```text
Decision-Format: hust-r3-metadata-decision/1
Decision-ID: F-01
Status: OWNER_APPROVED
Scope: hust-r3-ui-metadata-only/1
Snapshot-Version: HUST-R3-META-2.1.4
Schema-Version: hust-r3-metadata/1
Digest-Format: hust-r3-snapshot-digest/1
Snapshot-SHA256: ec2f2f99e539e01e17d207a84f8e8d0301f7cc723f10d3fe088f56d66ec962fe
Component-SHA256: web/content/hust_r3/data.json 17b23256d38c3d4b81e4a827b8850106fd9ec88ceded451e1eb2b49238e9cc37
Component-SHA256: web/content/hust_r3/overlay.json 25db27ce475f11935e95b35e8df15a337e3fbc26a033a149ce73cfa414dc1956
Component-SHA256: web/content/hust_r3/schema.json d909b52a4756c1a7fe184167ff7a0bc703d4d4fe86ec5ed17b3447f7cce26709
Component-SHA256: web/content/hust_r3/url-policy.json 7442f6f7073c7c18ae43c591ab5dd4523bdef360cbd7eb4e4d50bf58c8493402
Approved-By: Project owner of Revlis15/scholarship-adaptive-rag
Approved-On: 2026-11-05
Decision-Source: Direct owner decision in the conversation of 2026-11-05, recorded by Claude Code
Approval-Form: Owner instruction in chat; no signature or identity proof
```
<!-- R3-DECISION-END -->
