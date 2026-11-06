# R3 metadata exception: proposal for an owner decision (F-01)

**Status: PENDING_OWNER_APPROVAL.** On 2026-11-05 the owner chose option A for the cleaned UI metadata, on condition that the sources, the deadline provenance and the 61 links are verified first. The owner has not approved the final bytes. Written by the author of the R3 corrective pass. Nothing here is an owner approval, and no gate opens because of this file. The record the gate reads is `docs/decisions/R3_METADATA_EXCEPTION.md`.

## The decision

The repository and `docs/DEPLOYMENT.md` describe staging as synthetic only. The R3 screens cannot run without real HUST manifest metadata. Should this one snapshot be allowed as a UI-only exception?

| Option | Effect |
|---|---|
| **A. Allow this snapshot, as scoped below (owner's choice in principle)** | The R3 screens can be committed and staged. The exception covers these exact bytes; a new snapshot needs a new decision |
| B. Allow it locally only | No commit and no staging deployment of the R3 screens with HUST data |
| C. Refuse | The R3 screens need a synthetic data set before they can be committed |

Option A fits a private repository and a sign-in gate, and the fields below hold locators and statuses, not requirement text. The three admin lines listed under "Please look at these" are the part most worth checking.

## Exact snapshot

| Item | Value |
|---|---|
| Version | `HUST-R3-META-2.1.4` (`schemaVersion` `hust-r3-metadata/1`) |
| **Snapshot digest**, the unit the owner approves | `ec2f2f99e539e01e17d207a84f8e8d0301f7cc723f10d3fe088f56d66ec962fe` (`hust-r3-snapshot-digest/1`) |
| `web/content/hust_r3/data.json` | SHA-256 `17b23256d38c3d4b81e4a827b8850106fd9ec88ceded451e1eb2b49238e9cc37` |
| Source | R3 producer output, SHA-256 `49ebeb098888bcfee4f35f69df86ca7ff1dde2b921f00d853b5f0a336fea98a0`, from `HUST_CORPUS_V2.1` of 2026-11-03 |
| Other hashes | `web/content/hust_r3/SNAPSHOT_MANIFEST.json` |

The digest covers `data.json`, `overlay.json`, `schema.json`, `url-policy.json`, the snapshot and schema versions, the producer hash and the controlled delta. Any change to these changes the digest and invalidates a decision made on the old one. `data.json` alone is not the unit of approval.

Controlled delta from the source: the links of `DOC-017`, `DOC-020`, `DOC-023`, `DOC-024`, `DOC-025` and `HUST-026` removed; `excluded` and `cycles[].cycle, level, name, url, rule, type` dropped because no screen reads them. IDs, statuses and provenance are unchanged. `V21-008` and `V21-019` remain separate records.

## Data and audience

Every field is listed in `web/content/hust_r3/schema.json`. A field not listed there cannot enter the file or a page.

| Data | Records | Fields | Who sees it |
|---|---|---|---|
| `programmes` | 22 | ID, name, country, level, tab, monogram, cycle IDs, source counts | Invited accounts |
| `cycles` | 24 | ID, programme ID, label, kind, publication date | Invited accounts |
| `docs` | 71, including PENDING and REJECTED records | ID, programme ID, title, issuer, type, cycle, dates, format, pages, verification, admission, SHA-256 prefix, URL, tier, link audit status | Invited accounts |
| `docs[].url` | 57 links; 14 records have none | Allowed per source ID and exact bytes in `url-policy.json` | Invited accounts |
| `coverage`, `subcalls`, `doc026` | 28 rows, 1, 5 | Status and locator per category; section names; no requirement text | Invited accounts |
| `supersedes`, `counts`, `typeLabel` | 1, summary, 3 | Relations, totals, tab names | Invited accounts |
| `overlay.json`, UI part | 5 notes, 1 checklist | Decision number and date, Ulsan checklist with locators | Invited accounts |
| `issues` | 24 | ID, source IDs, type, status | **Admin preview accounts only** |
| `overlay.json`, `admin` part | 1 | Corpus name, date, root prefix, ISS-002 rows and notes | **Admin preview accounts only** |

Access order: valid session, then `SARAG_ALLOWED_EMAILS`, then `SARAG_ADMIN_PREVIEW_EMAILS` for admin data. A missing or empty admin list means nobody.

## Where it would live

| Place | State |
|---|---|
| Git: `feat/staging-app`, `web/content/hust_r3/` | Not committed. GitHub reported the repository as private on 2026-11-05. Git history keeps the file if the repository later becomes public |
| Netlify server chunks, after sign-in | Not deployed. Not in the public static bundle, by test |
| FastAPI backend, Render | Never. The backend stays synthetic |
| Reviewer bundle | The clean candidate, for independent review only |

## What the exception would not allow

Corpus text, source files, Gold or qrels, new sources, admission, indexing or publishing. It would not make any source verified, and it would not open a gate.

## Please look at these

1. **Dates quoted in the admin part.** `overlay.json` `admin.anomaly.rows` holds three deadline lines close to verbatim, because ISS-002 is about those dates. The producer's rule is that deadlines are not copied, so this is an exception inside the exception. Admin preview only.
2. **The 57 allowed links.** The audit of 2026-11-05 verified 54. The other three, `DOC-016`, `V21-016` and `V21-018`, stay shown with the label "Liên kết chưa được xác minh", as the owner decided. Four others are withheld. See `R3_F01_URL_AUDIT.csv` and `url-policy.json`.
3. **Learners see PENDING and REJECTED source records.** The source drawer can open them, as in the approved R3 design. Their links are withheld or absent where the policy says so.
4. **Older copies still hold the two links.** The producer output and the prototype exports under `scholarlens-stitch/r2/` and the Stitch screens are outside this repository and were not changed. A separate issue: `R3_REVIEW_BUNDLE.zip` from the earlier review holds the `e=` value of DOC-024 in a test file.

## How to record the decision

The record is prepared at `docs/decisions/R3_METADATA_EXCEPTION.md`, with status `PENDING_OWNER_APPROVAL`. It states the exact confirmation and how the owner fills it in. `scripts/check_repo_hygiene.py` refuses tracked metadata until that record, read from the Git index, holds the owner's approval and pins the digest recomputed from the actual bytes. The gate checks that the record exists and matches; it cannot tell who wrote it, so writing the approval stays with the owner.
