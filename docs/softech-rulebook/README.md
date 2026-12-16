# SOFTECH rulebook

What SOFTECH really does when a document is posted, written down so that our document writers
(purchase, purchase return, transfers, customer return, stock count) reproduce it exactly.
This is documentation only. It contains no code and nothing here is run against SOFTECH.

Design: [SOFTECH parallel operation, section 5.2](../superpowers/specs/2026-12-16-softech-parallel-operation-design.md).
Plan: [stage 0](../superpowers/plans/2026-12-16-softech-parallel-stage0.md).

## Layout

- `shared/` holds the rules every workflow depends on, because the triggers fire for every document:
  `numbering.md`, `stock-ledger-and-cost.md`, `expiry-lots.md`, `party-balances.md`,
  `accounting-rows.md`, `replication-marks.md`.
- One file per workflow (`purchase.md`, `purchase-return.md`, `transfer-send.md`,
  `transfer-request.md`, `transfer-receive.md`, `customer-return.md`, `stock-count.md`). At stage 0
  they are stubs. Each is filled in at its stage (spec section 5.4) and lists the workflow's own
  columns and screen behaviour, pointing to the shared rules by ID instead of repeating them.

## Rule IDs

One prefix per shared file, then a number: `NUM-` numbering, `STK-` stock ledger and cost,
`LOT-` expiry lots, `BAL-` party balances and payments, `ACC-` accounting rows, `REP-` replication
marks. IDs are never reused. A retired rule keeps its heading and says why it was retired.

## Confidence marks

| Mark | Meaning |
|---|---|
| V | Verified by a native capture on the test server (a staff member keyed the document in the real SOFTECH screen; before and after rows recorded) |
| T | Read from decrypted trigger or stored procedure text |
| I | Inferred from PowerScript, embedded SQL or data patterns |
| G | Gap, unknown. The rule says what is missing instead of guessing |

At stage 0 nothing is V yet. Native captures are what promote T and I rules to V. Note: spec section
5.2 uses the letters differently (V = recovered SQL, T = native capture). This README is the
authority for the rulebook; the spec letters should be aligned to it.

## Evidence

Every rule cites where it comes from. Paths are relative to one of two roots:

- `Softech-Copycat/...` is the recovered SOFTECH folder (outside this repository, read only).
  The decrypted triggers are stored as one very long line, so the line number is usually 1; the
  rule then names the trigger's own block comment (for example `/* 4.1.2 */`) to find the place.
- `repo:` paths are inside this repository. `audit:` means
  `docs/softech-recovery/2026-12-16-SOFTECH-LOGIC-AUDIT.md` on branch `claude/softech-logic-audit`
  (not merged yet; read with `git show`).

Where a recovered document contradicts the trigger text, the trigger text wins and the rule says so.

## Rule entry template

```
### XXX-n  Short title

- Statement: one plain sentence of what SOFTECH does.
- Worked example: made-up numbers only. No names, phone numbers or real patient data.
- Tables and columns: every table and column touched.
- Trigger, proc or screen: what is responsible.
- Evidence: path and line or block.
- Confidence: V, T, I or G
- Parity test: `parity:<workflow>:<rule-id>` (planned) until the test exists.
```

## "SOFTECH defect" note format

SOFTECH's actual behaviour is the rule, even where it looks wrong. Writers reproduce SOFTECH, not
our idea of correct. When a rule looks like a defect, the rule stays as written and a separate note
follows it:

```
> **SOFTECH defect:** what looks wrong, what it causes, and what we do about it
> (reproduce it, or guard against it outside the document). The rule above is not changed.
```

## Workflow stages

Stages come from spec section 5.4: purchase and purchase return stage 1; transfer send and request
stage 2; transfer receive stage 3; stock count stage 4; customer return stage 5.
