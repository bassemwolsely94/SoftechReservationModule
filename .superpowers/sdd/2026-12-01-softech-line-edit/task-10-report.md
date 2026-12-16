# Task 10 report — date-edit parity + cross-edit guard (+ Task 9 review fixes)

## Commits
- ed32d0af fix(insurance): line-edit help matches UI labels (Task 9 review fixes 1–5)
- 758527c7 feat(insurance): date-edit dual-system overlay + SOFTECH-only/both revert
- c0feffd0 feat(insurance): block re-price/date revert while a line edit is applied

## Part A — date parity
- `date_service._apply_locked` creates runs with `overlay_active=True`, then clears the overlay cache and recomputes claim totals (`_recompute_after`, failure = warning).
- `revert_date_edit(run, target='both', user=None)`: invalid target → RepriceError; 'softech' keeps overlay; 'both' sets overlay_active=False + overlay_reverted_at. `revert_date_overlay(run, user=None)` standalone, no SOFTECH I/O.
- `line_overlay.active_date_overlays` now reads applied OR reverted with overlay_active=True.
- `discrepancy.py`: both row-date outputs use `effective_docdate` (new `_iso` helper).
- Views: `softech-date/runs/<id>/revert` reads `{target}` (default both; invalid / non-dict body → 400), passes user, redacted errors (`_safe_err`), 502 + public_error on unexpected errors, audit meta target. New `softech-date/runs/<id>/revert-overlay` (audit `softech_date_overlay_revert`, 27 chars). Runs list adds `overlay_active`, `overlay_reverted_at`.
- Frontend: client `dateEditRevert(claimId, runId, target)` + `dateEditRevertOverlay`; date card uses inline «استرجاع سوفتك فقط» / «استرجاع النظامين» + «إلغاء التعديل من مستنداتنا» (inline confirm); open list includes overlay-active reverted runs; «تعديل نشط» badge counts line + date runs with overlay_active.
- Help: softech_reprice body (AR+EN) explains date overlay, dual revert and cross-edit guard; date-open-edits hint updated; new tour targets date-revert-choice / date-revert-overlay; badge hint covers date edits; change_note extended (updated already 2026-12-02).

**Behaviour change (owner-approved):** applying a date edit now changes our documents' dates (prescription, exports, discrepancy rows) until the overlay is reverted.

## Part B — cross-edit guard
- `date_service.line_edit_blocking(docno, branch, doccode)` finds an applying/applied SoftechLineEditRun; message names the run.
- `reprice_service.revert_run` checks under its run lock before `_revert_locked` (so `revert_plan` reports each refusal as a failed row and leaves plan applied). `revert_date_edit` checks under the date lock before any write.
- `preview_line_plan` adds WARN `older_edit_open` (needs reason) listing applied re-price/date runs on the receipt.

## Task 9 review fixes
1–3. Help uses UI labels «استرجاع سوفتك فقط»/«استرجاع النظامين», «عرض بنود الإيصال», the ✎ card title (body, change_note, card hint text, open_hints), badge hint names «عرض فى «تعديلات سوفتك»». The tour label limit is 40 chars, so the card's label is «✎ تعديل بنود الإيصال» with the full title in its hint text.
4. EN change_note: "; without access" lowercase.
5. New `test_revert_null_flag_line_uses_isnull_key` (revert path SQL + params + exact round-trip); the stateful fake now matches NULL flags like isnull(...,0).

## Tests
- New apps/tests/test_insurance_date_overlay.py (17 tests: apply/softech-only/both/overlay/bad target, discrepancy date, guard refusals for date revert, revert_run, revert_plan, other-receipt no-block, views incl. bad body/target, redaction, revert-overlay endpoint).
- Added date-overlay status test in test_insurance_line_overlay, preview warning test in test_insurance_line_edit_preview.
- Ran serially: date_overlay, line_overlay, line_edit_preview/views/apply/revert/compute, help, static_guards, softech_date_guard, softech_reprice_guard, doccode_lookups, r7_claims, money_insurance_replacement, softech_catalog_sync, writer_instance, security softech fixwave/refusal/writes_locks/writes_round2 → 445 OK; test_insurance → 55 OK. esbuild JSX check OK.

## Concerns
- The guard helper lives in date_service (imported lazily by reprice_service) — so commit 758527c7 already contains it; the Part B tests only pass at c0feffd0.
- Line-edit apply does not itself refuse when older re-price/date runs are open (by design only a WARN with reason, per brief).

## Review fix round (Task 10 review: 2 Important + 1 Minor)
1. Migration `apps/insurance/migrations/0042_legacy_date_runs_overlay_off.py` (RunPython, noop reverse): every SoftechDateEditRun present at migration time → overlay_active=False; overlay_reverted_at=reverted_at where set. Line-edit runs untouched. Existing claims' documents unchanged on deploy; only date edits applied after deploy overlay.
2. `_apply_locked` failure branch sets overlay_active=False (error now redacted via core.errors.redact). UI: new `_overlayOn(r)` = overlay_active AND status in (applied, reverted) — used by the date + line `open` lists, the «إلغاء التعديل من مستنداتنا» buttons (status === 'reverted' only), the line status badge, and the «تعديل نشط» badge count.
3. `revert_plan` per-run error passes through `core.errors.redact`.

Tests added (test_insurance_date_overlay): `test_failed_apply_never_overlays`, `test_legacy_migration_turns_overlay_off_then_new_apply_overlays` (seeded applied/reverted/failed date runs + a line run → date overlays off, reverted_at copied, line run untouched; new apply → overlay on); revert_plan error assertion.

Command (serial, --keepdb --noinput): `manage.py test apps.tests.test_insurance_date_overlay apps.tests.test_insurance_line_overlay apps.tests.test_insurance_line_edit_views apps.tests.test_softech_date_guard apps.tests.test_softech_reprice_guard`
Output: `Ran 72 tests ... OK`. `makemigrations insurance --check --dry-run`: No changes detected. esbuild JSX check: OK.
