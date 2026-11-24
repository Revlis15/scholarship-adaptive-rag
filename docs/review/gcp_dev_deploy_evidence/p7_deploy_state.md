# Phase 7D deploy state (24/11/2026)

- Approval commit `02bf7b6` (manifest DEV-SYNTHETIC-PUBLICATION-1 OWNER_APPROVED, digest 493c9753…0f5653).
- Web image `web@sha256:1eb74c3daa83c1fcb5c2b0f9fd7b618f13195c4f095ac4b0cc3b9b7b53e0d23e` (tag `02bf7b6-synthetic`, label content-profile=dev-synthetic, revision 02bf7b6b6d17…). Build log `p7_build_web_synthetic_approved.log`.
- API image `api@sha256:1d67036b9e2d3fc4eb9d6e2ad3fe791ae91b4c2901f0291d6441e8607192004e` (`c5214be`; `src/` unchanged since).
- Before: web `scholarlens-web-b66e1d0` 100 %, API `scholarlens-api-00001-wdn` 100 %, both invoker = sl-web-run only.
- After: web `scholarlens-web-phase7-synth` 100 % (traffic moved with update-traffic, it was pinned), API `scholarlens-api-phase7-synth` 100 %, private.
- Jobs `scholarlens-synth-*` updated to the images above.
- Functional harness `scholarlens-synth-functional-jjwjn`: 30/30 checks, budget check deferred (it closes chat for the UTC day) until after owner acceptance. Output `p7_functional_cloud_1.log`.
- Log scan 08:30Z+ (126 entries): 0 matches for token, DSN, OAuth code, cookie or API-key patterns; ERROR/WARNING entries are the harness's own provoked 502/504/401/422/429.
- Web opened to allUsers at 08:51:39Z for owner acceptance: `/` 200 with `[SYNTHETIC]`, no HUST marker; API anonymous 403.
