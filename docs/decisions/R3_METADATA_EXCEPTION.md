# F-01 decision: R3 UI metadata

**Approved by the owner on 2026-12-24 for this exact snapshot.** The basis is the owner's direct decision in the conversation of that date, recorded here by Claude Code. The gate checks that this record matches the snapshot, not who wrote it.

The owner's words: "Duyệt công bố snapshot HUST-R3-META-2.2.1 (30 chương trình, 33 kỳ, 68 nguồn Khám phá; 92 nguồn Chat, 453 chunks)."

This record replaces the one of 2026-11-05 for `HUST-R3-META-2.1.4`, kept unchanged in `R3_METADATA_EXCEPTION_20261105.md`. The snapshot changed, so that decision no longer applies to it.

## What the owner approved

| Item | Value |
|---|---|
| Snapshot | `HUST-R3-META-2.2.1` |
| Snapshot digest | `e36082fabeec232b8bac3169705eb3ab659c9bed353a8a9e5698d218f344d1d4` |
| Public scope | 30 programmes, 33 cycles, 68 sources: `web/publication/PUBLICATION_MANIFEST.json` |
| Whole snapshot in this repository | 32 programmes, 35 cycles, 86 source records |

- UI metadata only: no original PDF or HTML files, no Gold Dataset, QREL or benchmark data, no secrets.
- The six withheld links stay out of distribution: `DOC-017`, `DOC-020`, `DOC-023`, `DOC-024`, `DOC-025`, `HUST-026`.
- The exceptions accepted on 2026-11-05 (three ISS-002 deadline lines in the admin part of `overlay.json`, link labels) are unchanged.
- Chat sources are controlled by the owner-signed index allowlist, not by this record.

Any change to a component, the snapshot version or the schema version changes the digest. The gate then refuses this record and the owner must decide again.

## The decision

<!-- R3-DECISION-BEGIN -->
```text
Decision-Format: hust-r3-metadata-decision/1
Decision-ID: F-01
Status: OWNER_APPROVED
Scope: hust-r3-ui-metadata-only/1
Snapshot-Version: HUST-R3-META-2.2.1
Schema-Version: hust-r3-metadata/1
Digest-Format: hust-r3-snapshot-digest/1
Snapshot-SHA256: e36082fabeec232b8bac3169705eb3ab659c9bed353a8a9e5698d218f344d1d4
Component-SHA256: web/content/hust_r3/data.json 886f0e506bbf295903e3601ac224207aeb894e219cc71e4f0fbe15d04ad31488
Component-SHA256: web/content/hust_r3/overlay.json c5f49471af98f4be97e11aedb04e580423e98708c87782bf6577fb482434a2ac
Component-SHA256: web/content/hust_r3/schema.json d909b52a4756c1a7fe184167ff7a0bc703d4d4fe86ec5ed17b3447f7cce26709
Component-SHA256: web/content/hust_r3/url-policy.json 7a7971d7e86c35dc0f4be811305abdae862cb91a77c37ebd78acba448702934b
Approved-By: Project owner of Revlis15/scholarship-adaptive-rag
Approved-On: 2026-12-24
Decision-Source: Direct owner decision in the conversation of 2026-12-24, recorded by Claude Code
Approval-Form: Owner instruction in chat; the allowlist of the same release carries the owner signature
```
<!-- R3-DECISION-END -->
