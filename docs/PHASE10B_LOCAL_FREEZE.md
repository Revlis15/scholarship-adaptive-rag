# ScholarLens Phase 10B local freeze

Owner accepted `PHASE10B_LOCAL_ACCEPTED_WITH_LIMITATIONS` on 08 December 2026. The accepted source is `ac25aaef1a53198ba70fa6ce7d837ba79d5cef8c` on `local/phase10b-focused-integration`. The GCP deployment baseline remains `ef38405`. The accepted corpus is `SL26-HISTORICAL-EVAL-FROZEN-V1`. No publication approval was granted.

- INT-01 is closed for local sanitized integration. F5 is local verified. The remote and cloud gates and SEC9C-22 remain open.
- Independent evidence covers four reproduced real sanitized builds, 718 Python passes, 236 Web passes with three skips, 207 schema parity cases, 48 cross-database connection denials, 250 checksums and 195 original QREL relations. The vectors were deterministic integration fixtures and give no scientific baseline.
- For persistent research PostgreSQL, B1 requires checking maintenance DB access for the new runtime roles, accounting for default PUBLIC CONNECT and preserving legitimate admin access. This freeze makes no GCP change.
- B2 is a byte-exact CRLF exception. Plain `git diff --check ef38405 ac25aaef` reports exit 2 for `fixtures/synthetic/gold_adapter_cases.jsonl`. Its pinned SHA-256 is `b6ed1f25ed30d6bc80222c46e8b59e736e2bd94c406ef5f9bd8612ed33f06b20`. A check using `core.whitespace=cr-at-eol` correctly treats the CR as part of the line ending.
- B3 cleanup is recorded separately in the local handoff. B4 supersedes the old `PHASE10C_READINESS.md` and its epoch-1 instructions.
- L1 remains a UI release gate. BFF validates citation shape and internal consistency. The restricted server authorizes actual evidence against edition, source, locator and cohort. Offline evaluation must use that authoritative binding. Browser source opening and RAW placement fidelity remain outside acceptance.

Independent report and checksums are retained under the handoff's `local_elt_pilot_phase10b` directory. Phase 11 changes are developed separately from the accepted source and GCP branches.
