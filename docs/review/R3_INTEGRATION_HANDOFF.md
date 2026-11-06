# R3 frontend integration: handoff for Codex review and staging plan

**Status: corrective pass and IR-07 fix applied after `CODEX_R3_REVIEW.md` and `CODEX_R3_REREVIEW.md` (CHANGES_REQUIRED). Not committed, not pushed, not deployed. Results below are the author's own; they do not replace an independent review, and they are not an approval.** Details: `CLAUDE_R3_IR07_FIX_REPORT.md`, `CLAUDE_R3_CORRECTIVE_REPORT.md`.

- Branch base: `feat/staging-app` at `3161ac9`, in worktree `scholarship-adaptive-rag-r3` (uncommitted).
- Design source: `scholarlens-stitch/r2/` (`HUX-OWNER-R3-20261104`).
- The requested file `ScholarLens_R3_Existing_Backend_Integration_Handoff_20261104.md` was not found on disk or on Drive. This work follows the request text only; compare it with that file if it exists.

## What changed

| Area | Change |
|---|---|
| `web/app/r3/` | The ten R3 screens as React components, with the prototype's interaction rules in `controller.ts`. URL hash routes and `data-a` controls are kept |
| `web/app/page.tsx` | Sign-in for no session; R3 app for an invited account |
| `web/lib/r3/` | Domain helpers, `/api/ask` client, link filter, metadata boundary (`metadata.mjs`), server-only snapshot loader |
| `web/content/hust_r3/` | `data.json` (clean export, not the approved bytes), `overlay.json` (HUST strings that were hard-coded in the prototype), `schema.json`, `url-policy.json`, `SNAPSHOT_MANIFEST.json` |
| `web/scripts/` | `export-r3-metadata.mjs`, the only way into `data.json`; `check-r3-metadata.mjs`, run inside `npm run build` before and after `next build`; `snapshot-digest.mjs`, the whole-snapshot digest |
| `scripts/check_repo_hygiene.py` | Checks `web/content/` from Git index bytes, recomputes the snapshot digest, and requires an owner decision that pins it |
| `docs/decisions/R3_METADATA_EXCEPTION.md` | The F-01 record, status `PENDING_OWNER_APPROVAL` |
| `web/app/globals.css`, `web/public/fonts/` | R3 CSS unchanged, then a short block of additions; the same two Noto Sans subsets |
| `web/lib/auth.ts` | `isAdminPreview` (`SARAG_ADMIN_PREVIEW_EMAILS`), `isLocalPreview` |
| `web/app/chat.tsx` | Removed; replaced by `app/r3/Chat.tsx` |
| Tests | `ask-client`, `safe-url`, `metadata`, `r3-tables`, `snapshot-digest`, `r3.e2e`, `r3.browser`, `r3.parity`, `tests/test_repo_hygiene_r3.py` |

Unchanged (`git diff` empty): `web/app/api/**`, `web/lib/origin.mjs`, `web/lib/assertion.mjs`, `web/next.config.mjs`, `web/netlify.toml`, `src/**`, `render.yaml`, `Dockerfile`. No backend was added and no new dependency.

## Backend contract versus HUST features

| Screen or feature | Data source | Real backend contract? | How the UI says so |
|---|---|---|---|
| S-U02 Chat answer, `E1`, `E2` | `/api/ask` to `/api/v1/ask` | **Yes**, question only; synthetic fixtures, TEST_DOUBLE | The four API labels on every answer; strip; "không phải từ nguồn HUST" |
| Chat programme and cycle scope | Browser only | **No**: `AskRequest` has no scope | Stamp "Không gửi phạm vi tới backend"; scope note |
| Chat `N1`, `N2` pointers | Static coverage matrix | **No** | Separate block: "không do backend trả lời" |
| S-U03 for `E1` | API citation and anchor | **Yes** | `SYNTHETIC`, "Không phải nguồn HUST", citation, chunk, build, trace IDs |
| S-U03 for a HUST source | Static snapshot | **No** (`CitationResolver` absent) | No excerpt; access states marked as simulation |
| S-U01, S-U05, S-U06 | Static snapshot | **No** | Strip: "tĩnh, không qua backend" |
| S-U04 | Synthetic example | **No** | Unchanged R3 labels; no ISS-002 |
| S-A02 to S-A05 | Static snapshot | **No** | "Vai trò minh họa"; session-only; publish disabled |
| Roles | Server allowlist | **Partial**: read gate only, no RBAC | The owner chose the admin preview account (F-03). Approve and publish stay disabled |

## Findings to decide before commit

| ID | Severity | Finding | Recommendation |
|---|---|---|---|
| F-01 | **Blocking, PENDING_OWNER_APPROVAL** | The owner chose option A in principle, not the final bytes. Real HUST manifest metadata would enter this repository and the staging site. The gate fails until a decision pins the digest of this whole snapshot | Confirm `docs/decisions/R3_METADATA_EXCEPTION.md`, digest `ec2f2f99e539e01e17d207a84f8e8d0301f7cc723f10d3fe088f56d66ec962fe` |
| Deploy gate | Added, pending independent review | `npm run build` on any Netlify context runs the IR-07 gate on the bytes being built, also under `ignore-scripts`, and fails while F-01 is pending. Not yet run on real Netlify. It does not stop an administrator who changes the build command or uploads a prebuilt site | See `CLAUDE_R3_DEPLOY_GATE_REPORT.md` |
| IR-07 | Fixed on this candidate, pending independent review | A decision used to pin only the hash of `data.json`, so a changed `overlay.json` could keep it | The digest now covers the whole snapshot |
| F-02 | Fixed; confirmed by the Codex rereview for the distribution path | The links of `DOC-023` and `DOC-024` are removed from the source and the build output; after the F-01 audit, so are those of `DOC-017`, `DOC-020`, `DOC-025` and `HUST-026`. IDs, statuses and provenance are unchanged. `export-r3-metadata.mjs` allows a URL only for a reviewed source ID and exact bytes. Current snapshot: `HUST-R3-META-2.1.4`. The runtime filter stays as a second layer | Older copies outside this repository still hold the links: producer output, prototype exports, Stitch screens |
| F-03 | **Decided by the owner** | The owner chose the admin preview account. It is set in the local, git-ignored `web/.env.local`; the address is not in tracked files. Session, then invite list, then admin list. A missing or empty list means nobody. Scope: viewing the R3 admin preview. Approve and publish stay disabled | For staging, set the same variable in Netlify. That is a deployment step and has not been done |
| F-04 | **Owner agreed** | The owner agreed to approved copy changes as the groups listed in the next table | None |
| F-05 | Note | Backend citations use `E`, HUST pointers use `N`, so the two can never look like the same evidence. R3's mock "ANSWER" that listed HUST locations no longer exists; those locations are the `N` block | Confirm |
| F-06 | Note | Secrets at the root of the original checkout (`.env`, a `client_secret_*.json`) were neither read nor copied. Keep them out of any staging commit | None |

### Approved copy that changed

The expired-session turn no longer says the question is kept: the sign-in link reloads the page and clears the conversation. The owner accepted this wording for the prototype.

UX-01 adds one line by the link in the source drawer and on S-A03: "Liên kết đã được đối chiếu ngày …" or "Liên kết chưa được xác minh …". The owner accepted this wording for the prototype.

Prototype v1 polish, decided by the owner (UX-03 to UX-06): unverified dates read "Chưa xác minh"; document types and formats read as words; the admin role label is "Quản trị minh họa" everywhere; an empty Explore result comes before the policy note. Screen codes such as S-U05 left the visible text and the page title. Snapshot values did not change.

| Place | R3 | Now | Why |
|---|---|---|---|
| Chat `h1` | Hỏi trong đúng chương trình và chu kỳ | Hỏi trợ lý (bản demo dữ liệu tổng hợp) | The backend takes no scope |
| Chat lead, eyebrow, state list | Chỉ trả lời trong phạm vi nguồn… | States the synthetic backend | Same |
| Chat rail | Bộ kiểm thử demo with scenario select | Nguồn của câu trả lời | Spec: "Remove from production" |
| Nav badge, top pill | AI, Bản trải nghiệm | DEMO, STAGING | Model is a test double |
| Strip | "phản hồi là mô phỏng" | Per route: backend or static snapshot | Now true per screen |
| Help notice, SYNTHETIC entry; new TEST_DOUBLE entry | "không gọi backend" | Describes which screen calls it | Same |
| Profile | Người khám phá | Signed-in email, sign-out link | Existing app behaviour |
| Admin and drawer text | "bản thiết kế", "trong prototype" | "bản này", "ở màn Hỏi trợ lý" | 3 text differences on S-A03, S-A04, S-A05; `r3.parity` shows no others |
| Drawer access select | Kiểm thử quyền truy cập | Adds "(mô phỏng)" | No permission backend |

Removed: the scenario select and `?demo=1` seeding. Added: an error turn shows the real code and trace ID; expired sessions get a sign-in link.

## Test results

Run on 2026-11-05 after the IR-07 fix, Windows, Node 22.14, Chrome, on a clean production build in a temporary copy of the candidate with no `.env` file. Evidence: `R3_PROTOTYPE_V1_FINAL_REVIEW_BUNDLE.zip`.

| Suite | Result |
|---|---|
| `npm test` | 81/81 |
| `npm run typecheck`, `npm run build` with `prebuild` and `postbuild` checks | Pass |
| `npm run test:e2e` | 23/23, including the unchanged D610 CSRF tests |
| `r3.browser` layout at 4 viewports | 40/40 |
| `r3.browser` content audit | 10/10. No script-free flag any more; see below |
| `r3.browser` original interactions | 58/58 |
| `r3.browser` R2/R3 regressions | 82/82, with the mapping below |
| `r3.browser` integration | 103/103 (adds IR-03, IR-06, F-01 and UX-01 to UX-06 cases) |
| Server-rendering check with scripts off | 1/1, on `GET /` only |
| axe scans without violations | 26/26. **46 undecided `color-contrast` nodes: 16 overlap and 30 gradient, not counted as a pass** |
| `r3.parity`, 8 screens at 2 widths | 0 differences in controls, aria-labels, options, counts, 11 computed style properties per selector and layout boxes; the 3 text differences above |
| `scripts/smoke-api.mjs` on the local real API | 6/6 |
| Real local API responses through the validator | 7/7: 6 ANSWER, 1 ABSTAIN. Only HTML locators occur in these fixtures; PDF and XLSX are covered by test fixtures |
| Negative controls: each gate must refuse bad input | Author-run; see `CLAUDE_R3_IR07_FIX_REPORT.md` |
| Backend `pytest`, `ruff`, `mypy` | Rerun on the final candidate; see the report |
| Hygiene on Git index bytes in a throwaway clone | See the report. It fails on the missing owner decision by design |

`r3.browser` used the real FastAPI app from this branch and a fault proxy.

The deployed Render API was last checked on 2026-11-04, on its two public health endpoints only. It was not called in this pass.

### How the harness differs from `verify.mjs`

- Forced errors come from the fault proxy, not the scenario select.
- S-U02 and S-U03 are reached by asking through the UI, not seeded data. HUST pointers are expected as `N1`, not `E1`.
- Two cases, "failure with no programme or cycle retries to CLARIFY", cannot occur: a missing scope never reaches the network. They became "CLARIFY, nothing sent".
- The script-free export check became one server-rendering check of `GET /`, reported on its own in `noScript`. The ten content records no longer carry an assigned `staticWithoutScripts: true`. Hash routes are unknown to the server, so this does not cover each screen or deep link.
- "R2-01 unknown-cycle failure retries to CLARIFY" and "R2-01 no-programme failure retries to CLARIFY" became the two "nothing sent" cases above. Retry from those states is no longer exercised.
- `lastCites` now reads `N` pointers. API citations are checked separately, so this is not the prototype's citation measurement.
- "Preserve: data.json unchanged since R2" became a check against the manifest, because F-02 changes the bytes on purpose.
- The hostile-text check was split: hostile text on a valid answer, and an unresolved `[E9]`, which is now `BAD_RESPONSE`.
- `coverageMapping` in the output JSON holds this mapping.
- The other assertions, the forbidden-word list and the expected-citation calculation are unchanged. Compare with `scholarlens-stitch/r2/src/verify.mjs`.
- **Session expiry.** The test drops the cookie on one request, restores it, and retries on the same document. It does not run Google OAuth and does not reload. Chat state is in memory and a reload clears it, so keeping a question across a real sign-in is **not verified and not promised**.

### Not verified

- Real Google sign-in, including the chosen admin account. Tests use a real next-auth session token minted with a test secret.
- Netlify runtime and `@netlify/plugin-nextjs`. Local tests use `next start`.
- An authenticated call to the deployed Render API, and which commit it runs.
- A real browser `Origin` over https. It is set on the request, because Chrome talks to http locally.
- Screen readers, real devices, Safari. No WCAG claim.
- The 16 overlap `color-contrast` nodes in chat mobile, the nav sheet and Help. axe could not decide them, and no manual or pixel check has run. They are neither a pass nor a contrast failure.

## Staging deployment plan (owner approval required; nothing below has been run)

Backend code is unchanged, so **Render needs no redeploy**.

1. **Preconditions.** Independent review passed; F-01 decided by the owner on the final digest. Re-check `GET /healthz` and `/readyz` on the Render API. Run `web/scripts/smoke-api.mjs` against it (the owner holds the key). Owner commits to `feat/staging-app`, keeping the unrelated ingestion work out, and without review bundles or `web/.env.local`.
2. **Netlify variables.** Add `SARAG_ADMIN_PREVIEW_EMAILS` with the account the owner chose. The others stay as they are, including `NEXTAUTH_URL`, which must remain the canonical URL. The OAuth redirect does not change.
3. **Allowlists.** Every account in `SARAG_ALLOWED_EMAILS` must also be in Render's `SARAG_TESTERS`, or Chat returns `AUTH_DENIED`.
4. **Deploy gate.** Netlify must run `npm run build`, as `web/netlify.toml` sets it; check that the UI does not override it. The build fails until the F-01 record approves the exact snapshot. A failed first build here is correct while F-01 is pending. If it reports that Python or `scripts/check_repo_hygiene.py` is unavailable, the gate could not run: fix that, do not remove the gate.
4b. **Deploy without publishing.** Stop auto-publishing, push, and let the build run `npm ci && npm test && npm run build`. On a deploy permalink, only check that sign-in renders with no HUST data: Chat there is refused by design (D610).
5. **Publish, then smoke-test on the canonical URL:**
   - Signed out: sign-in only; the page source has no `HUST-007`.
   - Invited learner: Explore 22 programmes; no admin switch; `#/sources` falls back to Explore.
   - Chat with a scope: a labelled answer with citations; `E1` drawer shows the IDs; `N1` opens a HUST source; `DevTools` shows only `{query}` sent.
   - Chat after 15 idle minutes: `BACKEND_WAKING`, Retry works, the turn keeps its question.
   - Admin-listed account: S-A02 to S-A05 work; Publish disabled.
   - Uninvited Google account: sign-in refused.
   - Four viewports on a real phone and desktop.
   - `DOC-024` shows no link.
6. **Rollback.** Publish the previous Netlify deploy. No data or backend migration is involved.
7. **Stop conditions.** Any HUST data visible while signed out; any synthetic answer without labels; a CSRF or allowlist check bypassed; a failure shown as `ABSTAIN`. Roll back and report.

## Checklist for Codex

- [ ] Read the diff in the worktree; confirm the unchanged paths listed above.
- [ ] `cd web && npm ci && npm test && npm run typecheck && npm run build && npm run test:e2e`.
- [ ] Run the API as described at the top of `tests/r3.browser.mjs`, then `node tests/r3.browser.mjs <dir with puppeteer, axe-core> http://127.0.0.1:8765 <out.json> <r2/DESIGN.md>`. Read the assertions in the JSON, not the exit code.
- [ ] `node tests/r3.parity.mjs <dir> <r2/review_html_r3> <out.json>`.
- [ ] `node scripts/export-r3-metadata.mjs <r2/src/data.json> --verify` and `node scripts/check-r3-metadata.mjs --build --raw <r2/src/data.json>`.
- [ ] Compare `tests/r3.browser.mjs` with `verify.mjs`: was any assertion weakened? Check `coverageMapping`.
- [ ] Is the bundle grep in `r3.e2e` strong enough? Can the snapshot be reached without a session in any other way?
- [ ] Check IR-07: `tests/test_repo_hygiene_r3.py`, and rerun the overlay probe.
- [ ] Give the technical ruling on IR-07 and F-02 to F-05. F-01 stays with the owner.
