# SOFTECH temporary receipt line-edit (replace / omit / add) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let staff make a temporary, revertible item edit (replace / omit / add) on one insurance receipt — written to SOFTECH so SOFTECH reprints the physical receipt, and mirrored as a persistent overlay in our system so our documents print with the edit on — then revert SOFTECH-only or both systems.

**Architecture:** A new sibling engine `line_edit_service.py` + `SoftechLineEditRun` model beside `date_service`/`SoftechDateEditRun`, reusing the shared re-price machinery (connections, locks, guards, incremental header re-foot, `motalba` sync). Revert is a wholesale restore from a full before-image snapshot. A separate, non-destructive **overlay resolver** (`line_overlay.py`) applies the same edit to our `build_invoice_dataset`/`refresh_totals` reads so our documents/totals reflect it without mutating stored lines.

**Tech Stack:** Django/DRF, PostgreSQL (our models), Sybase ASE via `config/sybase` (SOFTECH reads/writes), React/Vite (frontend), openpyxl (exports).

**Spec:** `docs/superpowers/specs/2026-12-01-softech-line-edit-design.md`

## Global Constraints

- SOFTECH writer OFF by default: new flag `INSURANCE_SOFTECH_LINE_EDIT_ENABLED` in `config/writers.py::WRITER_FLAGS`; all writes gated by `writer_allowed('INSURANCE_SOFTECH_LINE_EDIT_ENABLED')`.
- **Physical stock is never written** — no `stkbal` / `stkbalexpiry`. Only `stktrans`, `stktransm` (money fields + this receipt's own `personnewbal`), `branchesales.paymentvalue`, `motalba` (payable/grand-total).
- No downstream `personnewbal` ledger-wide shift — only this receipt's own `personnewbal` row.
- SOFTECH reads/writes only through `config/sybase` / the `reprice_service` helpers (`_hq_conn`, `_open_branch`, charset `cp1256`, `CONVERT(numeric(6),?)`).
- HQ + branch kept consistent; apply blocked if branch node unreachable.
- Preview gate: TTL `guard.PREVIEW_TTL_SECONDS` (600s), same-user, typed receipt number to confirm, reason ≥ `guard.REASON_MIN_CHARS` on warnings, atomic `previewed→applying` flip.
- Claim status gate: allow on **draft or ready** (`InsuranceClaim.STATUS_DRAFT`, `STATUS_READY`).
- One receipt at a time (no batch).
- Views use `permission_classes = [InsuranceModuleAccess]` (already the ViewSet default); every new action audited via `record_audit`.
- Help updated for the new card (AR + EN) and the help test kept green; new writer registered in `apps/tests/security/softech_write_manifest.py`.

## Review Focus

- **Partial-pack / bonus "quirk" line** (`transprice_total ≠ transprice×qty`) targeted by replace/omit/qty → reuse re-price's refusal; **Task 3** test `test_compute_refuses_quirk_line`.
- **Omitting the last remaining line** on a receipt → must be blocked (an empty receipt); **Task 4** test `test_guard_blocks_omit_last_line`.
- **Double-apply / stacked edit** on a receipt that already has an applied run → open-run guard refuses; **Task 5** test `test_apply_refuses_open_run`.
- **Receipt changed in SOFTECH since preview** (another edit landed) → staleness refusal; **Task 5** test `test_apply_refuses_stale_preview`.
- **Revert SOFTECH-only leaves overlay active; revert both deactivates it** — the two revert targets must not be confused; **Task 6** tests `test_revert_softech_only_keeps_overlay` / `test_revert_both_deactivates_overlay`.

---

### Task 1: Writer flag + `SoftechLineEditRun` model + migration

**Files:**
- Modify: `config/writers.py` (add flag to `WRITER_FLAGS`)
- Modify: `apps/insurance/models.py` (add `SoftechLineEditRun` near `SoftechDateEditRun` ~line 1402; add overlay fields to `SoftechDateEditRun`)
- Create: `apps/insurance/migrations/0038_line_edit_and_date_overlay.py` (via makemigrations)
- Test: `apps/tests/test_insurance_line_edit_model.py`

**Interfaces:**
- Produces: `SoftechLineEditRun` with fields — `claim` (FK InsuranceClaim, null), `docnumber` (CharField), `branchcode` (CharField), `doccode` (CharField default `'115'`), `nodes` (JSONField), `ops` (JSONField, list), `before_image` (JSONField, dict), `net_delta` (Decimal 14,2), `status` (`applied|reverted|failed`, default `applied`, db_index), `overlay_active` (Bool default True), `reason` (Text), `plan` (FK SoftechWritePlan null), `applied_by` (FK StaffProfile null), `applied_at` (auto_now_add), `softech_reverted_at` (DateTime null), `overlay_reverted_at` (DateTime null), `error` (Text). `STATUS_APPLIED/REVERTED/FAILED` constants.
- Produces: on `SoftechDateEditRun` — two new fields `overlay_active` (Bool default True) and `overlay_reverted_at` (DateTime null) for the date-edit overlay (Task 10). (Its existing `reverted_at` is the SOFTECH-revert time.)
- Produces: `config/writers.py::WRITER_FLAGS['INSURANCE_SOFTECH_LINE_EDIT_ENABLED'] = {'protects': 'تعديل بنود إيصالات التأمين (استبدال/حذف/إضافة صنف)'}`.

- [ ] **Step 1: Write the failing test** — `test_line_edit_run_defaults` asserts a created `SoftechLineEditRun(claim=c, docnumber='925046', branchcode='160', ops=[], before_image={})` has `status == 'applied'`, `overlay_active is True`, `doccode == '115'`; `test_flag_registered` asserts `'INSURANCE_SOFTECH_LINE_EDIT_ENABLED' in config.writers.WRITER_FLAGS`; `test_date_run_has_overlay_fields` asserts a new `SoftechDateEditRun` has `overlay_active is True` and `overlay_reverted_at is None`.
- [ ] **Step 2: Run to verify it fails** — `pytest apps/tests/test_insurance_line_edit_model.py -v` → FAIL (model/flag missing).
- [ ] **Step 3: Add the flag** to `WRITER_FLAGS` and the `SoftechLineEditRun` model per Interfaces.
- [ ] **Step 4: Make the migration** — `python manage.py makemigrations insurance` (name `0038_softechlineeditrun`).
- [ ] **Step 5: Run to verify it passes** — `pytest apps/tests/test_insurance_line_edit_model.py -v` → PASS.
- [ ] **Step 6: Commit** — `feat(insurance): SoftechLineEditRun model + line-edit writer flag (OFF)`.

---

### Task 2: Our-system overlay resolver + wire into `_effective_rx_values`

> **Re-scoped 2026-12-02 (ledger "Task 2 re-scope rulings").** Documents/totals are NOT line-driven. The chokepoint is `invoice_builder._effective_rx_values(rx, claim)` (line 176), which yields per-prescription CATEGORY SPLITS (`local_before`, `imported_before`, `tarsia_before`, `net`, `date`). The overlay stores PRECOMPUTED post-edit splits per prescription (Task 5 computes them); the resolver just substitutes them. No line-level resolver.

**Files:**
- Create: `apps/insurance/line_overlay.py`
- Modify: `apps/insurance/models.py` (add `overlay_rx_values` JSONField to `SoftechLineEditRun`)
- Create: `apps/insurance/migrations/0039_lineeditrun_overlay_rx_values.py` (makemigrations)
- Modify: `apps/insurance/invoice_builder.py` (`_effective_rx_values` substitution + date; day-grouping key line 369)
- Test: `apps/tests/test_insurance_line_overlay.py`

**Interfaces:**
- Produces: `SoftechLineEditRun.overlay_rx_values` JSONField (default dict) — `{"<docno>|<branch>": {"local_before":str,"imported_before":str,"tarsia_before":str,"net":str}}`.
- Produces: `active_rx_value_overlays(claim) -> dict[(docno,branch) -> {local_before,imported_before,tarsia_before,net}]` from `SoftechLineEditRun.objects.filter(claim=claim, overlay_active=True, status='applied')` merging each run's `overlay_rx_values`.
- Produces: `active_date_overlays(claim) -> dict[(docno,branch) -> date]` from `SoftechDateEditRun.objects.filter(claim=claim, overlay_active=True, status='applied')` → its `new_date`.
- Produces: `effective_docdate(rx, date_overlays) -> date` — overlaid date if present, else `rx.softech_docdate`.
- Wiring (in `_effective_rx_values`): in the **no-adjustment branch** (`InsuranceClaimAdjustment.DoesNotExist`), if an active rx-value overlay exists for `(rx.softech_docnumber, rx.softech_branchcode)`, substitute its `local_before/imported_before/tarsia_before/net`; else use the stored rx values. An `InsuranceClaimAdjustment` row (incl. `net_override`) takes precedence — overlay ignored for that rx. The `date` field (line 244) uses `effective_docdate`; the day-grouping key (line 369) uses it too.

- [ ] **Step 1: Write the failing test** (`apps/tests/test_insurance_line_overlay.py`) — `test_active_rx_value_overlays_reads_runs`, `test_effective_docdate_prefers_overlay` (SimpleTestCase ok), `test_effective_rx_values_substitutes_overlay` (DB: a prescription with an active overlay run returns the overlaid splits+net from `_effective_rx_values`; deactivating restores stored), `test_effective_rx_values_overlay_ignored_when_adjustment_present`, `test_day_grouping_uses_effective_date`.
- [ ] **Step 2: Run to verify it fails** — `PYTHONPATH="$PWD" "<venv python>" manage.py test apps.tests.test_insurance_line_overlay -v` → FAIL.
- [ ] **Step 3: Implement** the model field + migration (0039), the three resolver functions in `line_overlay.py`, and the `_effective_rx_values` substitution + date wiring per Interfaces. No-op when no active overlays. Do NOT mutate stored rows.
- [ ] **Step 4: Run to verify it passes** — → PASS.
- [ ] **Step 5: Commit** — `feat(insurance): non-destructive line-edit overlay substituted in claim totals/documents`.

---

### Task 3: SOFTECH read + compute engine (read-only core)

**Files:**
- Create: `apps/insurance/line_edit_service.py`
- Test: `apps/tests/test_insurance_line_edit_compute.py`

**Interfaces:**
- Consumes: `reprice_service._read_receipt`, `reprice_service._hq_conn/_open_branch`, `reprice.recompute_line/_d/r2`, `RepriceError`, `write_enabled`.
- Produces: `read_item_master(cur, itemcode) -> dict` (name, packing, tax category, cost — the structural columns an added/replaced line needs), reading SOFTECH's item master (reuse `apps/catalog` where possible, thin SOFTECH read for columns the receipt line needs).
- Produces: `compute_line_edit(lines, header, ops, item_master) -> (new_lines, header_new, diffs, net_delta)` — applies replace (in-place: set itemcode + structural cols + qty + recomputed price fields at the new catalog price), omit (drop the line), add (append a line built from a sibling template + item_master + fresh `dblitemflag`); re-foots `stktransm.docvalue/1/3` **incrementally** by the summed deltas. Raises `RepriceError` on a quirk line (`transprice_total ≠ transprice×qty`) or an indistinguishable duplicate `(itemcode, dblitemflag)`.

- [ ] **Step 1: Write the failing test** — with stub `lines`/`header` dicts (mirroring `_LINE_COLS`/`_HDR_COLS`): `test_compute_replace_sets_item_and_refoots` (net_delta = new−old line net; header docvalue moves by that delta), `test_compute_omit_drops_line_and_refoots`, `test_compute_add_appends_line_and_refoots`, `test_compute_qty_change_scales_net`, `test_compute_refuses_quirk_line`.
- [ ] **Step 2: Run to verify it fails** — `pytest apps/tests/test_insurance_line_edit_compute.py -v` → FAIL.
- [ ] **Step 3: Implement** `compute_line_edit` + `read_item_master` in `line_edit_service.py` (reuse `recompute_line` for the price fields; incremental re-foot as in `reprice_service._compute`).
- [ ] **Step 4: Run to verify it passes** — → PASS.
- [ ] **Step 5: Commit** — `feat(insurance): line-edit compute engine (replace/omit/add + refoot)`.

---

### Task 4: `preview_line_plan` (read-only) + guards + payload

**Files:**
- Modify: `apps/insurance/line_edit_service.py`
- Test: `apps/tests/test_insurance_line_edit_preview.py`

**Interfaces:**
- Consumes: `compute_line_edit` (Task 3), `softech_guard` (`check_receipt`, `check_plan_total`, `summarize`, `reason_ok`, `_issue`, `PREVIEW_TTL_SECONDS`, `REASON_MIN_CHARS`), `SoftechWritePlan` (source `'lineedit'`), `SoftechLineEditRun`.
- Produces: `preview_line_plan(claim, docno, branch, ops, user=None, doccode='115') -> SoftechWritePlan` — read-only on SOFTECH; stores the resulting diff, net_delta, guard issues, `user_id`, and the current `docvalue` (for the staleness check) in `plan.preview`; `source='lineedit'`, `plan=[{docno, branch, ops}]`.
- Produces: `line_plan_payload(plan) -> dict` (mirror `date_plan_payload`: id, status, blocked, needs_reason, expires_in, write_enabled, the diff, docno, branch, ops).
- Produces structural guards (in this module): block `omit` of the last line; `qty>0`; add/replace target item exists in master; price>0; unique `(itemcode, dblitemflag)`.

- [ ] **Step 1: Write the failing test** — `test_guard_blocks_omit_last_line`, `test_guard_blocks_zero_qty`, `test_guard_blocks_unknown_item`, `test_preview_sets_net_delta_and_issues` (monkeypatch the SOFTECH read to return a stub receipt). Assert blocked plans set `plan.blocked`.
- [ ] **Step 2: Run to verify it fails** → FAIL.
- [ ] **Step 3: Implement** `preview_line_plan`, `line_plan_payload`, and the structural guards.
- [ ] **Step 4: Run to verify it passes** → PASS.
- [ ] **Step 5: Commit** — `feat(insurance): line-edit preview + structural guards`.

---

### Task 5: Gated apply (SOFTECH write + snapshot + overlay activate)

**Files:**
- Modify: `apps/insurance/line_edit_service.py`
- Test: `apps/tests/test_insurance_line_edit_apply.py`

**Interfaces:**
- Consumes: `preview_line_plan`, `compute_line_edit`, the re-price connection/lock helpers, `write_enabled`.
- Produces: `apply_line_plan(plan, user=None, confirm_text='', reason='') -> dict` — validates fresh/same-user/unblocked/typed-receipt-number/reason-on-warning; atomic `previewed→applying` flip; re-reads the live receipt and refuses on staleness (`docvalue` changed) or an **open applied run** for the receipt (advisory lock, per-receipt); snapshots the full `before_image` (HQ + branch lines, header money fields + this receipt's `personnewbal`, `branchesales`, `motalba` rows); writes line mutations + re-foot + `branchesales` + this receipt's `personnewbal` + `motalba` on HQ & branch transactionally; creates `SoftechLineEditRun(status=applied, overlay_active=True)`; returns `{run_id, net_delta}`. Writer-gated by `INSURANCE_SOFTECH_LINE_EDIT_ENABLED`. **Also computes and stores `overlay_rx_values`** (Task 2 ruling R-A): for the affected prescription, the post-edit `{local_before, imported_before, tarsia_before, net}` — start from the rx's stored splits and apply each op's category delta (`classify_item` on the SOFTECH itemcode → local/imported/tarsia; replace = −old_amount@old_cat +new_amount@new_cat; omit = −amount@cat; add = +amount@cat), keyed `"<docno>|<branch>"`. This is the our-system overlay the resolver substitutes.
- Produces: `_LOCK_LINE_EDIT` advisory-lock constant (distinct from date/reprice locks).

- [ ] **Step 1: Write the failing test** — with SOFTECH I/O monkeypatched to an in-memory fake: `test_apply_writes_and_creates_run` (run `applied`, `overlay_active True`, before_image populated), `test_apply_refuses_open_run`, `test_apply_refuses_stale_preview`, `test_apply_requires_typed_receipt_number`, `test_apply_blocked_when_writer_off` (flag OFF → `RepriceError`).
- [ ] **Step 2: Run to verify it fails** → FAIL.
- [ ] **Step 3: Implement** `apply_line_plan` (model on `date_service.apply_date_plan` + `reprice_service.apply_reprice`'s snapshot/transaction/lock/staleness structure).
- [ ] **Step 4: Run to verify it passes** → PASS.
- [ ] **Step 5: Commit** — `feat(insurance): gated line-edit apply with full before-image snapshot`.

---

### Task 6: Revert (SOFTECH-only vs both) + overlay deactivate

**Files:**
- Modify: `apps/insurance/line_edit_service.py`
- Test: `apps/tests/test_insurance_line_edit_revert.py`

**Interfaces:**
- Consumes: `SoftechLineEditRun`, the before-image, the lock helpers.
- Produces: `revert_line_edit(run, target='both', user=None) -> dict` where `target in {'softech','both'}`. `softech` + `both`: wholesale-restore the receipt from `before_image` (re-insert omitted lines, delete added lines, restore changed columns + header + branchesales + this receipt's personnewbal + motalba) on HQ & branch under the lock, set `status=reverted`, `softech_reverted_at`. `both` additionally sets `overlay_active=False`, `overlay_reverted_at`. `softech` leaves `overlay_active=True`.
- Produces: `revert_overlay(run, user=None) -> dict` — standalone later deactivation (`overlay_active=False`).

- [ ] **Step 1: Write the failing test** — `test_revert_softech_only_keeps_overlay` (SOFTECH fake restored to snapshot; `overlay_active` stays True; `status=reverted`), `test_revert_both_deactivates_overlay`, `test_revert_overlay_standalone`, `test_revert_refuses_non_applied`.
- [ ] **Step 2: Run to verify it fails** → FAIL.
- [ ] **Step 3: Implement** `revert_line_edit` + `revert_overlay`.
- [ ] **Step 4: Run to verify it passes** → PASS.
- [ ] **Step 5: Commit** — `feat(insurance): line-edit revert with SOFTECH-only / both-systems choice`.

---

### Task 7: DRF views + permissions + audit

**Files:**
- Modify: `apps/insurance/views.py` (new actions on `InsuranceClaimViewSet`, near the date actions ~line 1389)
- Test: `apps/tests/test_insurance_line_edit_views.py`

**Interfaces:**
- Consumes: `preview_line_plan`, `line_plan_payload`, `apply_line_plan`, `revert_line_edit`, `SoftechLineEditRun`, `SoftechWritePlan`.
- Produces endpoints (mirror `softech-date/*`):
  - `POST softech-lineedit/plan` — body `{docno, branch, ops}` → `line_plan_payload`.
  - `GET  softech-lineedit/receipt-lines?docno=&branch=` → reuse `reprice_service.list_receipt_lines` (lines to edit).
  - `POST softech-lineedit/plan/<plan_id>/apply` — body `{confirm_text, reason}`; `record_audit('softech_line_edit', …)`.
  - `GET  softech-lineedit/runs` — list runs for the claim (id, docnumber, branch, status, overlay_active, ops summary, net_delta, applied_at, reverted times, error).
  - `POST softech-lineedit/runs/<run_id>/revert` — body `{target}` (`softech`|`both`); `record_audit('softech_line_edit_revert', …)`.

- [ ] **Step 1: Write the failing test** — `test_plan_endpoint_read_only` (returns a payload, writes nothing), `test_apply_endpoint_requires_confirm`, `test_runs_endpoint_lists`, `test_revert_endpoint_target_softech` (authenticated via the module permission; SOFTECH layer monkeypatched).
- [ ] **Step 2: Run to verify it fails** → FAIL.
- [ ] **Step 3: Implement** the five actions (pattern from `softech_date_plan`/`_plan_apply`/`_runs`/`_revert`), each wrapping `RepriceError`→400 and unexpected→502 `public_error`.
- [ ] **Step 4: Run to verify it passes** → PASS.
- [ ] **Step 5: Commit** — `feat(insurance): line-edit API (plan/apply/runs/revert)`.

---

### Task 8: Frontend — card, flow, revert choice, edit-active badge

**Files:**
- Modify: `frontend/src/api/client.js` (add `lineEdit*` methods under `insuranceApi`)
- Modify: `frontend/src/pages/InsuranceClaimDetailPage.jsx` (new card on the تعديلات سوفتك tab; edit-active badge)
- Test: manual via preview per `<verification_workflow>` + existing Playwright smoke stays green.

**Interfaces:**
- Consumes: Task 7 endpoints.
- Produces: `insuranceApi.lineEditPlan(claimId, body)`, `lineEditReceiptLines(claimId, docno, branch)`, `lineEditApply(claimId, planId, body)`, `lineEditRuns(claimId)`, `lineEditRevert(claimId, runId, target)`.

- [ ] **Step 1:** Add the client methods (mirror the date-edit client calls).
- [ ] **Step 2:** Add the card: pick receipt → list lines → choose replace/omit/add (item picker reuses the unified item search; price pre-fills from catalog, qty editable) → read-only preview (old→new lines/total + guard issues) → type the receipt number → apply → print hint → runs list with a **revert** control that asks **SOFTECH-only or both**; show an **"edit active"** badge when any run has `overlay_active`.
- [ ] **Step 3:** Verify with `preview_start` + `read_page`/`read_console_messages` (no errors; card renders; preview round-trips against a dev backend with the writer OFF).
- [ ] **Step 4: Commit** — `feat(insurance): line-edit UI with dual revert + edit-active badge`.

---

### Task 9: Help, manifest, perf budget, security DoD wrap

**Files:**
- Modify: `apps/help/content/insurance.py` (body + hint AR/EN for the new card; bump `updated`; change_note)
- Modify: `apps/tests/security/softech_write_manifest.py` (register the line-edit write sites)
- Modify: `apps/tests/perf/budgets.py` (budget row for `softech-lineedit/runs` if it grows with rows)
- Test: `apps/tests/test_help.py`, the security sweep, the perf budget test (run serially, clean test DB)

- [ ] **Step 1:** Add help content (hint `text` ≤160 chars AR/EN) and bump the claim-detail `updated` date + change_note.
- [ ] **Step 2:** Register each SOFTECH write site of `line_edit_service.py` in the manifest (flag `INSURANCE_SOFTECH_LINE_EDIT_ENABLED`, default OFF, idempotency guard = per-receipt lock + open-run, audit = `SoftechLineEditRun`).
- [ ] **Step 3:** Add the perf budget row + assertion for the runs endpoint.
- [ ] **Step 4:** Run `pytest apps/tests/test_help.py -v` and the relevant security/perf tests → PASS.
- [ ] **Step 5: Commit** — `chore(insurance): help, write-manifest, perf budget for line-edit`.

---

### Task 10: Date-edit parity — overlay + dual revert

**Files:**
- Modify: `apps/insurance/date_service.py` (apply activates overlay; revert gains a target)
- Modify: `apps/insurance/views.py` (date revert accepts `{target}`; runs list exposes `overlay_active`)
- Modify: `frontend/src/api/client.js` + `frontend/src/pages/InsuranceClaimDetailPage.jsx` (date revert choice + edit-active badge covers date runs)
- Modify: `apps/help/content/insurance.py` (note the date-edit overlay + dual revert; bump `updated`)
- Test: `apps/tests/test_insurance_date_overlay.py`

**Interfaces:**
- Consumes: `line_overlay.active_date_overlays` / `effective_docdate` (Task 2), `SoftechDateEditRun.overlay_active` (Task 1).
- Changes: `date_service.apply_date_edit` / `_apply_locked` create the run with `overlay_active=True` (no signature change). `revert_date_edit(run, target='both', user=None)` — `target in {'softech','both'}`: both restore the SOFTECH date (existing behaviour) and set `status=reverted`; `both` additionally sets `overlay_active=False`, `overlay_reverted_at`; `softech` keeps the overlay active. Add `revert_date_overlay(run)` for standalone deactivation.
- Changes: view `softech-date/runs/<id>/revert` reads `request.data.get('target','both')` and passes it; `softech-date/runs` adds `overlay_active` to each row.

- [ ] **Step 1: Write the failing test** — `test_date_apply_activates_overlay` (a new applied date run has `overlay_active True` and `active_date_overlays` returns its date for the receipt), `test_date_revert_softech_only_keeps_overlay`, `test_date_revert_both_deactivates_overlay` (SOFTECH layer monkeypatched).
- [ ] **Step 2: Run to verify it fails** — `pytest apps/tests/test_insurance_date_overlay.py -v` → FAIL.
- [ ] **Step 3: Implement** the `target` parameter + overlay activation/deactivation in `date_service`, thread `{target}` through the view, add `overlay_active` to the runs payload, and the frontend date-revert choice + badge.
- [ ] **Step 4: Run to verify it passes** — → PASS; confirm no regression in the existing date-edit tests (`pytest apps/tests -k date_edit -v`).
- [ ] **Step 5: Commit** — `feat(insurance): date-edit dual-system overlay + SOFTECH-only/both revert`.

---

## Rollout (post-merge, not a code task)
Writer stays OFF. Supervised **dry-run** on receipt 925046/160 (Bronchicum 18438 → Herbal Bronch Syrup 93099): preview + would-write inspection, no writes. Owner reviews, then explicitly enables `INSURANCE_SOFTECH_LINE_EDIT_ENABLED` for the first real apply+revert round-trip.
