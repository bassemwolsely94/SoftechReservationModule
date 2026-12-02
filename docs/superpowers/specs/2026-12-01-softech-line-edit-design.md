# SOFTECH temporary receipt line-edit (replace / omit / add) — design

**Date:** 2026-12-01
**Status:** DRAFT — awaiting owner approval. **No code is written and the SOFTECH writer
stays OFF until this doc is approved and go-live is explicitly authorised.**
**Author:** Claude (brainstorm with owner)

---

## 1. Intent & why

Staff sometimes need the **physical printed receipt** for an insurance prescription to show a
*different item composition* than what was actually dispensed — e.g. the payer will only
reimburse an equivalent product. Today the only SOFTECH edits we can make to a receipt are
**price** (`reprice_service`) and **printed date** (`date_service`). There is no way to change
*which items* are on the receipt.

This feature adds a **surgical, temporary, single-receipt line editor** that can:

- **Replace** a line's item with another item (new item takes **its own catalog price**, and
  the **quantity may differ** from the original line),
- **Omit** a line,
- **Add** a new line,

then **print the corrected physical receipt** and **revert the receipt back to its real state**.
It is the item-level sibling of the existing temporary **date edit**: preview → type the receipt
number to confirm → apply on HQ + branch → reprint → revert, with a full before-image stored so
the revert is exact and the receipt ends **identical** to how it started.

**Two coordinated layers (owner, 2026-12-01).** The edit affects **two systems**:

- **SOFTECH layer (temporary):** the gated write + revert above, so the **physical receipt is
  reprinted by SOFTECH's own printing**.
- **Our-system layer (persistent overlay):** the same edit is recorded in our DB so **our** Motalba
  totals update and we can **print our documents (motalba / كشف) with the edit ON** — and this
  persists independently of the SOFTECH revert.

So **revert offers a choice**: revert **SOFTECH only** (restore the physical receipt to the real
dispensed state, but keep our documents showing the substitution), or revert **both** (everything
back to the real state). This matches the insurance reality: SOFTECH's books stay truthful to what
was dispensed, while the payer-facing documents can carry the substituted item for as long as
needed.

**Concrete first use:** on receipt **925046 / branch 160**, replace **Bronchicum (18438)** with
**Herbal Bronch Syrup (93099)**.

## 2. Goals / non-goals / anti-goals

**Goals**
- Replace / omit / add a line on one receipt, with the new item at its catalog price and an
  editable quantity.
- Move the **financial** figures to stay consistent for the printout: the receipt total
  (`stktransm.docvalue/1/3`), `branchesales.paymentvalue`, the `motalba` payable/grand-total,
  and the receipt's own running balance (`personnewbal` on this receipt's row).
- Exact, one-click **revert** to the original state (receipt prints identically to before), with a
  **SOFTECH-only vs. both-systems** choice.
- Mirror the edit into **our system** as a non-destructive **overlay** so our Motalba totals and our
  printed documents (motalba / كشف / statistical / full-motalba checklist) reflect the edit while it
  is active, without mutating our stored frozen lines.
- Same safety spine as date/price edits: gated writer (default OFF), preview → typed confirm →
  reason-on-warning, per-receipt advisory lock, staleness check, full audit, idempotent apply.

**Non-goals**
- **Physical stock is never touched** — no `stkbal`, no `stkbalexpiry` / FEFO batch movement.
  (Owner decision 2026-12-01: "financial balances, not physical stock.")
- Not a permanent correction tool — it is print-then-revert. (A permanent item change would be
  a separate, larger decision.)
- No batch / multi-receipt mode in v1 (one receipt at a time).
- No change to the live `reprice_service` / `date_service` behaviour.

**Anti-goals (would make this a failure even if it "works")**
- Leaving a receipt in an edited state after the reprint (orphaned edit) with no obvious,
  enforced path back. → open-run guard + prominent "revert" affordance + the full before-image.
- Any chance of a double-apply or a revert that restores the *wrong* state. → atomic
  preview→applying flip, per-receipt lock, whole-receipt snapshot revert.
- Silently corrupting the receipt total on partial-pack / bonus "quirk" lines. → reuse the
  re-price engine's quirk-line refusal.
- Moving physical stock by accident.

## 3. Constraints

- **SOFTECH integrity (rule 1):** writes only through the established gated methodology; HQ +
  branch kept consistent; every write audited and revertible.
- **Idempotent, no double-post (rule 3):** atomic status flip + advisory lock + open-run guard.
- **Deterministic money (rule 2/10):** totals re-footed by explicit arithmetic (reuse
  `reprice.recompute_line` / incremental re-foot), never estimated.
- **Writer gating (security DoD 3):** new writer flag, default OFF, registered in
  `config/writers.py` + `apps/tests/security/softech_write_manifest.py`, dry-run capable.
- **Branch reachability:** apply is blocked unless the branch node is reachable (can't keep
  HQ/branch consistent otherwise) — same as re-price.
- **jConnect quirks:** dates via `CONVERT(...,112)`, `cp1256` charset on write connections,
  numeric docnumber via `CONVERT(numeric(6),?)` — reuse the existing helpers.

## 4. Approaches considered

**A. Extend the live re-price engine** (`SoftechRepriceRun` + per-field `SoftechRepriceEdit`).
Rejected: the per-field before/after model can't represent line insert/delete without being bent
out of shape, and it threads a structurally different, riskier op through the money path that is
already live and trusted — real regression risk.

**B. New sibling engine + whole-receipt snapshot — CHOSEN.** A new `line_edit_service.py` and
`SoftechLineEditRun` model beside `date_service`/`SoftechDateEditRun`, reusing the shared
low-level helpers from `reprice_service` (`_hq_conn`, `_open_branch`, `_read_receipt`, the
incremental re-foot, `motalba` sync, guards, locks, `write_enabled`). Replace / qty-change are
done **in place** on the existing line so the receipt prints naturally; omit = delete the line;
add = insert a new line. Revert is a **wholesale restore from a full before-image snapshot**.

**C. Omit/add primitives only** (replace = omit + add). Rejected as the primary model: a replace
that deletes-and-re-adds changes line order / count / `dblitemflag`, so the reprint looks unlike a
normal edit. Folded into B: B uses in-place for replace/qty, true insert/delete for add/omit.

## 5. The design (Approach B)

### 5.1 Data model — `SoftechLineEditRun`
Sibling of `SoftechDateEditRun`. Fields:
- `claim` (FK, nullable), `docnumber`, `branchcode`, `doccode` (default `115`), `nodes` (`['HQ', branch]`).
- `status`: `applied | reverted | failed`.
- `ops` (JSON): the requested edits, e.g.
  `[{"op":"replace","from":"18438","to":"93099","qty":"1","price":"…"},
    {"op":"omit","itemcode":"…","dblitemflag":1},
    {"op":"add","itemcode":"…","qty":"2","price":"…"}]`.
- `before_image` (JSON): the full pre-edit snapshot — every `stktrans` line (all columns we
  write) on **HQ and branch**, the `stktransm` header money fields + this receipt's
  `personnewbal`, `branchesales.paymentvalue`, and the `motalba` rows' payable/grand-total.
  Revert restores from this.
- `net_delta` (Decimal), `reason` (text), `plan` (FK `SoftechWritePlan`), audit
  (`applied_by`, `applied_at`, `reverted_at`, `error`).
- Reuse `SoftechWritePlan` with `source='lineedit'` for the preview→confirm→apply gate.

Per-field `SoftechRepriceEdit`-style rows are **not** used here; the whole-receipt snapshot is the
revert source (cleaner for insert/delete).

### 5.2 Operations
- **replace(from → to, qty, price):** on the `from` line, set `itemcode=to`, item name/barcode and
  structural columns (packing, tax category, cost) from `to`'s SOFTECH item master, `transqty=qty`,
  and recompute the price fields at `to`'s catalog price via `reprice.recompute_line`.
- **omit(line):** delete the `stktrans` line (HQ + branch).
- **add(itemcode, qty, price):** insert a new `stktrans` line; copy structural/plumbing columns
  from a sibling line on the same receipt as a template, then set itemcode, name, qty, prices, and a
  fresh `dblitemflag`. (Builder detail 5.6.)
- After the line mutations: **re-foot** `stktransm.docvalue/1/3` incrementally by the summed line
  deltas, set `branchesales.paymentvalue`, update this receipt's own `personnewbal`, and sync the
  `motalba` payable/grand-total rows (if the receipt is in a motalba).

### 5.3 Gating & safety (reused spine)
- New writer flag **`INSURANCE_SOFTECH_LINE_EDIT_ENABLED`** (separate from reprice; default **OFF**),
  registered in `config/writers.py` + the write manifest.
- `preview_line_plan()` is **read-only**: reads the receipt, builds the resulting diff + totals,
  runs the guards, stores a `SoftechWritePlan`. `apply_line_plan()` requires: fresh (≤10 min),
  previewed-by-this-user, unblocked, **typed receipt number** to confirm, reason when warnings,
  atomic `previewed→applying` flip, branch reachable, and **receipt unchanged since preview**
  (snapshot/hash compare, like `expected_docvalue`).
- **Per-receipt advisory lock** + **open-run guard**: a receipt with an applied line-edit must be
  reverted before another is applied (prevents a revert restoring the wrong state — the same bug
  class the date edit guards against).
- Apply writes HQ + branch inside one transaction each, SOFTECH-last ordering (save the audit
  before committing SOFTECH where applicable).

### 5.4 Revert (with SOFTECH-only vs. both choice)
Revert prompts the user: **SOFTECH only** or **both systems**.
- **SOFTECH side** (both choices): wholesale restore from `before_image` — re-insert any deleted
  (omitted) lines verbatim, delete any lines we inserted (add), restore changed columns on
  replaced/qty-changed lines, and restore the header money fields, `branchesales`, this receipt's
  `personnewbal`, and the `motalba` rows. End state is byte-for-byte the original receipt. Under the
  per-receipt lock, run re-read first.
- **Our-system side** (only when "both"): deactivate the overlay (§5.9) so our Motalba totals and
  documents return to the real composition. "SOFTECH only" leaves the overlay **active**.
- The overlay can also be reverted on its own later (when the payer documents are no longer needed),
  independently of the SOFTECH run's status.
- `personnewbal`: per owner decision, we do **not** run the downstream ledger-wide shift; only this
  receipt's own `personnewbal` is set on apply and restored on the SOFTECH revert.

### 5.5 Guards (reuse `softech_guard` + new structural checks)
- Reuse plausibility checks on the new price (vs catalog / claim / SOFTECH) and on `net_delta`
  (block / warn-needs-reason thresholds), and the **quirk-line refusal** (partial-pack / bonus
  lines whose `transprice_total ≠ transprice×qty`).
- New structural guards: can't omit the **last** remaining line; `add`/`replace` target item must
  exist in the SOFTECH item master; `qty > 0`; the edited/added line must be uniquely targetable by
  `(itemcode, dblitemflag)`; price > 0.

### 5.6 "Add" line plumbing (builder detail)
Because stock is untouched, a new line's cost/batch columns are **print/total cosmetics**, not a
stock movement. Plan: copy the non-item structural columns from a sibling line on the same receipt
(same doc header context) as a template, overwrite the item identity (code/name/barcode), quantity,
and the recomputed price fields, and assign the next `dblitemflag` for that item. The builder
verifies, on the office/UAT box against a real receipt, exactly which `stktrans` columns are NOT
NULL-able and must be populated for the line to print and total correctly.

### 5.7 UI
A new card on the **تعديلات سوفتك** tab (beside date edit / reprice), "**تعديل بنود الإيصال —
مؤقت للطباعة ثم الاسترجاع**", with: pick receipt (number + branch) → list its lines → choose
replace / omit / add per line (item picker reuses the unified item search; price pre-fills from
catalog, qty editable) → **read-only preview** (old→new lines, old→new total, motalba/personnewbal
deltas, guard issues) → type the receipt number to confirm → apply → **print** (SOFTECH reprints the
physical receipt; our documents can be printed with the edit on) → prominent **revert** on the
resulting run that asks **SOFTECH-only or both systems**. An **"edit active"** badge on claim-detail
shows an overlay is on. Mirrors the date-edit flow. Backend owns all rules; React only displays and
confirms.

### 5.8 Help, tests, security DoD
- `apps/help/content/insurance.py`: body + hint for the new card (AR + EN), `updated` bump; help
  test stays green.
- Tests: engine unit tests for compute/refoot of each op (replace/omit/add, qty change) and the
  snapshot→revert round-trip; guard tests (quirk line, last-line omit, bad qty/price, stale
  preview, open-run, double-apply); view + permission tests.
- Security DoD: writer flag registered + manifest entry (default OFF, dry-run, idempotency guard,
  audit), `MatrixPermission` on the views, perf budget row for any new list endpoint, no new
  `# nosec`/`# noqa` without reason.

### 5.9 Our-system overlay (persistent, non-destructive)
The same edit is recorded as a **claim-level overlay** so our documents and Motalba totals can show
the substitution while SOFTECH's temporary write may already be reverted.
- A new overlay record (tied to the `SoftechLineEditRun`, or stand-alone when SOFTECH isn't
  touched) holds the per-line ops against the claim's prescription: `replace(from→to, qty, price)`,
  `omit(line)`, `add(item, qty, price)`, plus `active` flag and audit.
- **Non-destructive:** our stored `InsuranceClaimLine` / `InsuranceClaimPrescription` rows are
  **never mutated**. Instead a single **"effective lines" resolver** applies the active overlays on
  read. Every document/total path (motalba totals, the statistical export, the full-motalba
  checklist, the claim-detail figures) goes through that resolver, so turning the overlay on/off
  flips what prints with no data migration and a trivial, safe revert.
- The claim-detail screen shows a clear **"edit active"** badge and the overlay's line changes, so
  no one forgets an overlay is on. Reverting the overlay (or choosing "both" on the SOFTECH revert)
  deactivates it and our documents return to the real composition.
- The overlay affects only **print/display totals**; it does not change what was submitted to the
  payer unless the user prints the edited documents — printing is the deliberate act.

### 5.10 Date-edit parity (owner, 2026-12-01)
The same two-layer behaviour is applied to the existing temporary **date edit**
(`SoftechDateEditRun` / `date_service`):
- Applying a date edit now also activates a **persistent overlay** so our documents print with the
  edited receipt date (the overlay resolver gives each prescription an **effective docdate**;
  `build_invoice_dataset` / the statistical + full-motalba exports use it).
- **Revert asks SOFTECH-only vs. both** — SOFTECH-only restores the printed date in SOFTECH but keeps
  our documents on the edited date; both also deactivates the overlay.
- This is a behaviour change: today the date edit touches SOFTECH only. The overlay is
  non-destructive (our stored `softech_docdate` is not mutated; the resolver overrides it on read).

## 6. Rollout
1. Build behind `INSURANCE_SOFTECH_LINE_EDIT_ENABLED=OFF`; all tests green; merge.
2. **Dry-run** on the office/UAT box against receipt 925046/160 (Bronchicum→93099): confirm the
   preview diff, the would-write SQL, and the snapshot/revert plan — **no writes**.
3. Owner reviews the dry-run. Only on explicit go-live does the owner enable the flag, and the
   first real apply is done together on one receipt, then reverted, to confirm the round-trip.

## 7. Decisions (owner, 2026-12-01 — resolved)
1. **`personnewbal` scope.** Skip the downstream ledger-wide shift; set/restore only this receipt's
   own `personnewbal` on the SOFTECH side. ✅
2. **Claim status gate.** Allow on **draft or ready** (like the date edit). ✅
3. **Scope.** v1 = replace + omit + add, **one receipt at a time**, no batch. ✅
4. **Two layers.** SOFTECH (temporary, reprint from SOFTECH) **and** an our-system overlay
   (persistent, prints our documents with the edit on). ✅
5. **Revert.** Prompt **SOFTECH-only vs. both systems**; "SOFTECH only" keeps the overlay active. ✅

## 8. Left to the builder
- Verify the exact non-nullable `stktrans` column set for an inserted line on the office box.
- Confirm the `stktransm`/`motalba` money-field names reused from `reprice_service` cover all the
  totals the receipt/motalba print from.
- Decide the item-master read for name/packing/tax/cost of the `to`/added item (reuse
  `apps/catalog` + a thin SOFTECH read), and the item picker wiring to the unified search.
- Exact guard thresholds (reuse re-price's where they apply).
