"""
apps/tests/security/softech_write_manifest.py

Every place in the code that holds an INSERT / UPDATE / DELETE aimed at SOFTECH
(HQ or a branch server), keyed "path::Qualname". test_static_guards fails when a
new write site appears without an entry here, or an entry outlives its code —
so adding a SOFTECH write is always a visible, reviewed change.

Fields (fill from the code, never guess — unknown → None + "# unknown — Batch 2"):
  tables          SOFTECH tables written
  flag            settings switch that must be on for the write to run (None = no switch)
  dry_run_default True when the default call path does not write
  idempotency     what stops a retry writing twice (None = nothing)
  audit           where who/what/when is recorded (None = nowhere)
  trigger         how it runs: HTTP endpoint + permission, scheduler job, or command
  owner_batch     the security batch that reviews it (2 = SOFTECH safety)

Verified 2026-10-26 (Batch 2, P-10) against the code, call chain included: `flag` is the switch
that gates EVERY path to the write (in the function or its callers); kind says whether the site
is a real write, a rehearsal (rolled back), a write-then-restore, an SQL builder, or not a write
at all (SQL held as text). idempotency=None / audit=None mean "nothing" — known gaps.

Callers that delegate to a registered site (pos_cancel_writer → pos_orders.writer._exec_insert,
coupon_push → invoices.writer, replacement.legs → POS/invoice writers, pos_orders.live_checks
.credit_missing_points → loyalty.pic_bridge.adjust_softech_points [D-11 missed-points re-credit, new
picpoints write path behind POS_POINTS_RECOVERY_ENABLED=OFF]) are not SQL sites and
are reviewed with the site they call.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class WriteSite:
    tables: tuple
    flag: object            # str | None
    dry_run_default: object  # bool | None
    idempotency: object     # str | None
    audit: object           # str | None
    trigger: str
    kind: str = 'write'      # write | rehearsal | write-then-restore | sql-builder | not-a-write
    owner_batch: int = 2


WRITE_SITES = {
    # ── customers (B7) ── all CLI-only, admin/supervisor --user, AuditLog ─────────
    'apps/customers/branch_copy.py::copy_one': WriteSite(
        tables=('localcustomers',), flag='CUSTOMER_BRANCH_COPY_WRITE_ENABLED', dry_run_default=True,
        idempotency='no_change skip; optimistic WHERE on the 5 flags (conflict); read-back; no lock',
        audit='BranchCopyWrite + AuditLog customer_branch_copy_written',
        trigger='cmd push_customer_branch_copy --commit'),
    'apps/customers/merge_write.py::merge_one': WriteSite(
        tables=('localcustomers', 'picpoints'), flag='CUSTOMER_MERGE_WRITE_ENABLED', dry_run_default=True,
        idempotency="vf1 tag 'B7 merge <id>' read back before write; optimistic UPDATE; pg_lock 7301005",
        audit='CustomerMergeWrite + AuditLog customer_updated',
        trigger='cmd merge_customer_codes --commit'),
    'apps/customers/points_removal.py::remove_one': WriteSite(
        tables=('localcustomers', 'picpoints'), flag='POINTS_REMOVAL_WRITE_ENABLED', dry_run_default=True,
        idempotency='done-skip; WHERE guard; balance re-read; live run under pg lock 7301009 (P-15)',
        audit='PointsRemoval + AuditLog customer_points_removed',
        trigger='cmd remove_from_points --commit'),
    # ── pricing (discount_approvals) ────────────────────────────────────────────
    'apps/discount_approvals/alignment.py::_apply_classification_locked': WriteSite(
        tables=('items',), flag='PRICING_SOFTECH_WRITE_ENABLED', dry_run_default=False,
        idempotency='lock 7_301_011 + item already at target skipped (no UPDATE) — round-2 R1 Q2; '
                    'PRC-4 (2026-12-16): a move into a contract tier with no personsdatacomm rows is refused',
        audit='AuditLog softech_item_class_written (who, before → after) — P-16',
        trigger='POST /api/pricing-approvals/alignment/apply/ (admin in view)'),
    'apps/discount_approvals/alignment.py::create_new_tier': WriteSite(
        tables=('itemsorigin', 'custdiscpclassif'), flag='PRICING_SOFTECH_WRITE_ENABLED', dry_run_default=False,
        idempotency='code-exists check (MAX+1 race); PRC-5 (2026-12-16): code zero-padded to the existing '
                    'width + label sent as cp1256 when PRICING_TIER_NATIVE_FORMAT_ENABLED',
        audit='AuditLog softech_tier_created (who, before → after) — P-16',
        trigger='POST /api/pricing-approvals/alignment/tier-create/ (admin in view)'),
    'apps/discount_approvals/replication.py::_force_replication_locked': WriteSite(
        tables=('items',), flag='REPLICATION_REPAIR_ENABLED', dry_run_default=False,
        idempotency='lock 7_301_012 + same item refused within 10 min (force_replication) — round-2 R1 Q2; '
                    'PRC-3 (2026-12-16): node push only with allow_push=True (push refused, both → restamp only)',
        audit='AuditLog softech_replication_forced on every repair (who, item, mode, result) — round-2 D4; '
              'ReplicationGap.repaired_by (repair_gaps view)',
        trigger='POST pricing-approvals <pk>/force-replication/ + replication/repair/ (IsAdminRole); '
                'jobs pricing_replication_audit / _full_audit (policy auto_repair); cmd audit_replication --repair'),
    # D-09 (owner 2026-11-19): the SQL moved into _cas_write; execute_price_change (switch, audit,
    # status) calls it with commit=True, the rollback probe (cmd price_change_probe) with commit=False.
    'apps/discount_approvals/services.py::_cas_write': WriteSite(
        tables=('items',), flag='PRICING_SOFTECH_WRITE_ENABLED', dry_run_default=False,
        idempotency='request claimed by one conditional status UPDATE (BE-14); in ONE tran: live row read '
                    'HOLDLOCK, already-at-target = no write, compare-and-set WHERE on the approved old '
                    'values + live packqty/itemsalestaxp, row count must be 1, read-back before COMMIT; '
                    'PRC-7 (2026-12-16): pack/unit price at 3 dp when PRICING_PRICE_3DP_ENABLED',
        audit='ItemPriceChangeRequest (reviewed_by, old/new/executed values, softech_conflict) + AuditLog '
              'softech_price_change_written / _conflict / _refused',
        trigger='POST /api/pricing-approvals/<pk>/approve/ (IsAdminRole); cmd price_change_probe --run '
                '(always ROLLBACK TRAN)'),
    # ── finance A/P writer (doc 26 سداد) ──────────────────────────────────────────
    'apps/finance/recon_writer.py::_chequestrans_insert_sql': WriteSite(
        tables=('chequestrans',), flag='AP_RECONCILE_WRITER_ENABLED', dry_run_default=True,
        idempotency='see _relative_header_update', audit='ReconAuditEvent',
        trigger='SQL builder — executed by _write_in_tran._work', kind='sql-builder'),
    'apps/finance/recon_writer.py::_relative_header_update': WriteSite(
        tables=('stktransm',), flag='AP_RECONCILE_WRITER_ENABLED', dry_run_default=True,
        idempotency='runs only inside _write_in_tran._work / _top_up._work (D-06): ONE SOFTECH tran — invoice '
                    'read HOLDLOCK on the full key, chequestrans duplicate-link guard HOLDLOCK (→ conflict), '
                    'remaining balance must cover it (→ rolled-back conflict, planned vs live audited), '
                    'docvaluepay = docvaluepay + amount WHERE still = the locked value, row count must be 1; '
                    'advisory locks per invoice + voucher (PR 150); allocation must be APPROVED',
        audit='ReconAuditEvent allocation_written / _skipped / _failed / _conflict (performed_by = --actor)',
        trigger='POST allocations/<pk>/write-softech/ + bulk-write-softech/ (admin); '
                'cmds push_ap_allocation / push_ap_allocations_bulk --commit; '
                'cmd ap_allocation_probe --run (always ROLLBACK)'),
    'apps/finance/recon_writer.py::_reverse_steps': WriteSite(
        tables=('chequestrans', 'stktransm'), flag='AP_RECONCILE_WRITER_ENABLED', dry_run_default=False,
        idempotency='origin WRITTEN + our audit event + row present & amount match; atomic',
        audit='ReconAuditEvent allocation_reversed / _failed',
        trigger='POST allocations/<pk>/reverse-softech/ + selection-action reverse (admin)'),
    'apps/finance/recon_writer.py::_top_up._work': WriteSite(
        tables=('chequestrans', 'stktransm'), flag='AP_RECONCILE_WRITER_ENABLED', dry_run_default=True,
        idempotency='only when existing row < allocation; our audit event required; invoice + our row re-read '
                    'HOLDLOCK inside the tran, header raised relatively (D-06)', audit='ReconAuditEvent',
        trigger='via push_allocation'),
    'apps/finance/recon_writer.py::build_plan': WriteSite(
        tables=(), flag=None, dry_run_default=True, idempotency=None, audit=None,
        trigger='returns plan text only; its patientdata UPDATE is never executed', kind='not-a-write'),
    'apps/finance/recon_writer.py::_complete_half_reversal_unlocked': WriteSite(
        tables=('stktransm',), flag='AP_RECONCILE_WRITER_ENABLED', dry_run_default=False,
        idempotency='acts only on proven half-landed state',
        audit='ReconAuditEvent on success only (failure not audited)',
        trigger='no production caller (shell / tests)'),
    'apps/finance/recon_writer.py::_complete_half_write_unlocked': WriteSite(
        tables=('stktransm',), flag='AP_RECONCILE_WRITER_ENABLED', dry_run_default=False,
        idempotency='failed attempt + no allocation_written + links−header proof', audit='ReconAuditEvent',
        trigger='no production caller (shell / tests)'),
    'apps/finance/recon_writer.py::fix_due_before._work': WriteSite(
        tables=('chequestrans',), flag='AP_RECONCILE_WRITER_ENABLED', dry_run_default=True,
        idempotency='reads SOFTECH; writes only differing rows; atomic', audit='ReconAuditEvent allocation_due_fixed',
        trigger='rechain_after_write (after write views / bulk cmd); cmd fix_ap_due_before --commit'),
    # ── insurance ───────────────────────────────────────────────────────────────
    'apps/insurance/date_service.py::_set_docdate': WriteSite(
        tables=('stktransm', 'stktrans'), flag='INSURANCE_SOFTECH_WRITE_ENABLED', dry_run_default=True,
        idempotency='refused while an applied edit is open on the receipt; date-edit lock 7301008 (P-15); '
                    'keyed by the full document key incl. the current docdate, header = 1 row, lines = the '
                    'receipt\'s line count (INS-9/INS-3); refused > 3 days back, when paid/returned/e-invoiced '
                    'or linked by date (returns, chequestrans, einv_transm), or a time-of-day docdate '
                    '(INS-5/6/7/8, audit 2026-12-16)',
        audit='SoftechDateEditRun + InsuranceAuditEvent',
        trigger='POST insurance claims <pk>/softech-date/plan/<id>/apply|runs/<id>/revert/ (insurance edit; softech_guard.check_date)'),
    'apps/insurance/date_service.py::_set_motalba_docdate': WriteSite(
        tables=('motalba',), flag='INSURANCE_SOFTECH_WRITE_ENABLED', dry_run_default=True,
        idempotency='runs only inside _apply_locked: LOCK_DATE_EDIT 7_301_008 + open applied-run refusal '
                    '+ expected_old re-check (DateEditTests) — was None until round-2 R1',
        audit='SoftechDateEditRun (motalba_old_dates, read before the UPDATE — round-2 Q1) + InsuranceAuditEvent',
        trigger='POST insurance claims <pk>/softech-date/plan/<id>/apply/'),
    'apps/insurance/date_service.py::_revert_locked': WriteSite(
        tables=('motalba',), flag='INSURANCE_SOFTECH_WRITE_ENABLED', dry_run_default=False,
        idempotency='LOCK_DATE_EDIT 7_301_008 + run re-read; only an APPLIED run reverts (→ REVERTED); '
                    'one UPDATE per recorded motalbano — round-2 Q1 follow-up (owner 2026-11-05)',
        audit='SoftechDateEditRun status/reverted_at + motalba_old_dates it restores',
        trigger='POST insurance claims <pk>/softech-date/runs/<id>/revert/ (insurance edit)'),
    'apps/insurance/line_edit_service.py::_write_line_node': WriteSite(
        tables=('stktrans', 'stktransm', 'branchesales', 'motalba', 'personsdata'),
        flag='INSURANCE_SOFTECH_LINE_EDIT_ENABLED',
        dry_run_default=True,
        idempotency='only via apply_line_plan: previewed→applying atomic flip + LOCK_LINE_EDIT 7_301_009 '
                    '(per receipt) + open/in-flight run refusal + preview docvalue & net re-check; '
                    'every statement must hit exactly one row, keyed with docdate (INS-3/INS-9); the single '
                    'branchesales row by branchcode+paymentsno, >1 row refused (INS-4); paid/returned/'
                    'e-invoiced receipt, reservation-linked line or open date edit refused (INS-5/8/10); '
                    'personsdata.persondebit +Δ on HQ only behind INSURANCE_PARTY_BALANCE_SYNC_ENABLED (INS-2), '
                    'stktransm.docvalue2 re-foot behind INSURANCE_COST_REFOOT_ENABLED (INS-5) — audit 2026-12-16',
        audit='SoftechLineEditRun (full HQ + branch before_image saved before SOFTECH is touched) + SoftechWritePlan',
        trigger='via apply_line_plan (insurance line edit: UPDATE-only — add/omit refused since any stktrans '
                'INSERT fires tr_stktrans and posts stock (audit INS-1, 2026-12-16); no ledger shift)'),
    'apps/insurance/line_edit_service.py::_revert_write_node': WriteSite(
        tables=('stktrans', 'stktransm', 'branchesales', 'motalba', 'personsdata'),
        flag='INSURANCE_SOFTECH_LINE_EDIT_ENABLED',
        dry_run_default=True,
        idempotency='only via revert_line_edit→_revert_softech_locked: LOCK_LINE_EDIT per-receipt lock + run status must be '
                    'applied + current-lines drift check against the applied image; docdate in every key, each '
                    'payment row by its paymentsno + own before-value, persondebit −Δ when apply moved it, '
                    'docvalue2 back to the node snapshot when re-footed, refused while a date edit is open '
                    '(audit 2026-12-16)',
        audit='SoftechLineEditRun status/softech_reverted_at/softech_reverted_by + insurance audit event',
        trigger='via revert_line_edit (POST insurance claims <pk>/softech-lineedit/runs/<id>/revert/); '
                'undo-omit (an INSERT) refused — audit INS-1'),
    'apps/insurance/management/commands/backfill_bonusqty.py::Command.handle': WriteSite(
        tables=('stktrans',), flag='INSURANCE_SOFTECH_WRITE_ENABLED', dry_run_default=True,
        idempotency='writes only drifted lines; HQ + branch together (branch offline → receipt skipped, '
                    'never HQ alone — INS-11); docdate + isnull(dblitemflag,0) key, exactly one row each '
                    '(INS-3/INS-9, audit 2026-12-16)',
        audit='SoftechRepriceRun/Edit (no user; each node\'s own before-value)',
        trigger='cmd backfill_bonusqty --apply'),
    'apps/insurance/receipt_guards.py::<module>': WriteSite(
        tables=('branchesales', 'personsdata'), flag='INSURANCE_SOFTECH_WRITE_ENABLED', dry_run_default=True,
        idempotency='TENDER_WRITE_SQL (one payment row by branchcode+paymentsno+docdate) and PARTY_SHIFT_SQL '
                    '(persondebit +?, behind INSURANCE_PARTY_BALANCE_SYNC_ENABLED) — run only by apply_reprice, '
                    '_write_line_node and their reverts, each exactly one row (INS-2/INS-4, audit 2026-12-16)',
        audit='SoftechRepriceEdit / SoftechLineEditRun.before_image',
        trigger='SQL builder — executed by reprice_service / line_edit_service', kind='sql-builder'),
    'apps/insurance/reprice_service.py::_write_receipt': WriteSite(
        tables=('stktrans', 'stktransm', 'branchesales'), flag='INSURANCE_SOFTECH_WRITE_ENABLED',
        dry_run_default=True,
        idempotency='see apply_reprice; every statement keyed with docdate + isnull(dblitemflag,0) and must hit '
                    'exactly one row; only the single branchesales row, by branchcode+paymentsno '
                    '(INS-3/INS-4/INS-9, audit 2026-12-16)',
        audit='SoftechRepriceEdit before/after (per payment row)',
        trigger='via apply_reprice'),
    'apps/insurance/reprice_service.py::apply_reprice': WriteSite(
        tables=('motalba', 'stktrans', 'stktransm', 'branchesales', 'personsdata'),
        flag='INSURANCE_SOFTECH_WRITE_ENABLED',
        dry_run_default=True, idempotency='plan previewed→applying atomic flip + preview docvalue re-check; '
                                          'recomputed from live data (retry is a no-op in SOFTECH, new run row); '
                                          'paid/returned/e-invoiced receipt, >1 payment row or open date edit '
                                          'refused; personsdata.persondebit +Δ (HQ, exactly one row) only behind '
                                          'INSURANCE_PARTY_BALANCE_SYNC_ENABLED (INS-2/4/5/8/9, audit 2026-12-16); '
                                          'edit rows + APPLIED recorded in PG before the SOFTECH commit (P-15)',
        audit='SoftechWritePlan + SoftechRepriceRun/Edit (reason, guard warnings) + InsuranceAuditEvent',
        trigger='POST insurance claims <pk>/softech-reprice/plan/<id>/apply/ (insurance edit; softech_guard)'),
    'apps/insurance/reprice_service.py::_rebalance_locked': WriteSite(
        tables=('stktransm',), flag='INSURANCE_SOFTECH_WRITE_ENABLED', dry_run_default=True,
        idempotency='run lock 7301007 + run re-read; PG record before SOFTECH commit (P-15); each row keyed '
                    'with its docdate, exactly one row (INS-3/INS-9)',
        audit='SoftechRepriceEdit + InsuranceAuditEvent',
        trigger='POST insurance claims <pk>/softech-reprice/runs/<id>/rebalance/'),
    'apps/insurance/reprice_service.py::_revert_edit': WriteSite(
        tables=('stktrans', 'stktransm', 'branchesales', 'motalba', 'personsdata'),
        flag='INSURANCE_SOFTECH_WRITE_ENABLED',
        dry_run_default=False, idempotency='status APPLIED → REVERTED under the run lock, re-read (P-15); via '
                                           '_revert_locked→_revert_edit (table/field whitelist): docdate when recorded, isnull flag, paymentsno, '
                                           'exactly one row each; persondebit −Δ only while the HQ receipt still '
                                           'holds the applied docvalue (already-reverted → status only, drift → '
                                           'refused); REVERTED recorded before the SOFTECH commit (P-15); '
                                           'refused while a date edit is '
                                           'open (INS-2/3/4/9, audit 2026-12-16)',
        audit='run status + InsuranceAuditEvent', trigger='POST insurance claims <pk>/softech-reprice/runs/<id>/revert/'),
    # ── invoices ────────────────────────────────────────────────────────────────
    'apps/invoices/management/commands/diag_chained.py::Command.handle.sql_row': WriteSite(
        tables=('stktransm', 'stktrans'), flag='SOFTECH_PROBES_ENABLED', dry_run_default=None,
        idempotency=None, audit='stdout', trigger='cmd diag_chained', kind='rehearsal'),
    'apps/invoices/management/commands/diag_purchase3.py::Command.handle': WriteSite(
        tables=('stktransm', 'stktrans'), flag='SOFTECH_PROBES_ENABLED', dry_run_default=None,
        idempotency=None, audit='stdout', trigger='cmd diag_purchase3', kind='rehearsal'),
    'apps/invoices/management/commands/diag_purchase_insert.py::Command.handle': WriteSite(
        tables=('stktransm', 'stktrans'), flag='SOFTECH_PROBES_ENABLED', dry_run_default=None,
        idempotency=None, audit='stdout', trigger='cmd diag_purchase_insert', kind='rehearsal'),
    'apps/invoices/management/commands/diag_purchase_verbatim.py::Command._insert': WriteSite(
        tables=('stktransm', 'stktrans'), flag='SOFTECH_PROBES_ENABLED', dry_run_default=None,
        idempotency=None, audit='stdout', trigger='cmd diag_purchase_verbatim', kind='rehearsal'),
    'apps/invoices/supplier_items.py::inject_mapping': WriteSite(
        tables=('itemssuppliers',), flag='INVOICE_SUPPLIER_ITEM_WRITE_ENABLED', dry_run_default=True,
        idempotency='noop when already set; guarded UPDATE; verified in-batch',
        audit='AuditLog softech_supplier_mapping_written (who, before → after) — P-16 (cmd seed_supplier_items: no actor)',
        trigger='POST invoices <pk>/lines/<lid>/learn/ (invoices edit, main vendors); cmd seed_supplier_items '
                '(dry run = rehearsal → SOFTECH_PROBES_ENABLED)'),
    'apps/invoices/writer.py::_exec_insert': WriteSite(
        tables=('stktransm', 'stktrans'), flag='SOFTECH_PROBES_ENABLED', dry_run_default=None,
        idempotency=None, audit='stdout', trigger='diag_blocked_purchase / diag_newqty / diag_purchase3',
        kind='rehearsal'),
    'apps/invoices/writer.py::_insert_sql': WriteSite(
        tables=('stktransm', 'stktrans'), flag='INVOICE_WRITER_ENABLED', dry_run_default=True,
        idempotency='see _run_write_batch', audit='see _run_write_batch',
        trigger='SQL builder — executed by _run_write_batch', kind='sql-builder'),
    # audit 2026-12-16: PUR-3 every statement guarded (@err = 0 and @@trancount > 0) and adds abs(@@error)
    # — only with PURCHASE_STRICT_BATCH_ERROR_ENABLED (OFF = the pre-audit batch); PUR-2 column-scale
    # literals only with PURCHASE_FIXED_LITERALS_ENABLED (OFF = str(float));
    # PUR-6 the return's UPDATEs on the original also filtered on its docdate (day) + storecode;
    # PUR-8 the itemssuppliers NULL-price fill UPDATE needs PURCHASE_ITEMSSUPPLIERS_FILL_ENABLED as well (OFF).
    'apps/invoices/writer.py::_native_after_save': WriteSite(
        tables=('personsdata', 'itemssuppliers', 'stktransm', 'stktrans'), flag='INVOICE_WRITER_ENABLED',
        dry_run_default=True, idempotency='see _run_write_batch (same batch; @@rowcount must match or rollback; '
                                          'itemssuppliers fill only sets NULL columns — isnull — so a re-run changes nothing)',
        audit='see _run_write_batch',
        trigger='SQL builder — native after-save steps, executed by _run_write_batch; the itemssuppliers fill '
                '(audit PUR-8) also needs PURCHASE_ITEMSSUPPLIERS_FILL_ENABLED', kind='sql-builder'),
    'apps/invoices/writer.py::_run_write_batch': WriteSite(
        tables=('stktransm', 'stktrans', 'lastdocnumbers', 'personsdata', 'itemssuppliers'), flag='INVOICE_WRITER_ENABLED', dry_run_default=True,
        idempotency='atomic PG flip into pushing (one writer per invoice); PG status/softech_docnumber; purchases: '
                    'SOFTECH docnumber2 duplicate guard; returns: cumulative received − already-returned check; '
                    'overrides need a written reason (duplicate / warnings, audited); in-batch: with '
                    'PURCHASE_STRICT_BATCH_ERROR_ENABLED @err sums abs(@@error) of every statement, commit only when '
                    '@err = 0 and @@trancount > 0 (audit PUR-3; OFF = the pre-audit row-count rule); numeric '
                    'literals at the column scale only with PURCHASE_FIXED_LITERALS_ENABLED (PUR-2); a trigger '
                    'raiserror 21100–21240 / 22100–22160 = definite failure softech-refused, a return short of '
                    'stkbal.nowqty is refused before sending (PUR-4)',
        audit='SupplierInvoice erp_payload/readback + AuditLog softech_invoice_pushed (who) — P-16 (views)',
        trigger='POST invoices <pk>/push|push-batch/ (finalize + admin/purchasing/supervisor); probe → '
                'SOFTECH_PROBES_ENABLED; coupons push/probe; cmd push_coupon_batch; cmd clone_purchase; replacement legs'),
    # ── loyalty ─────────────────────────────────────────────────────────────────
    'apps/loyalty/pic_bridge.py::adjust_softech_points': WriteSite(
        tables=('picpoints',), flag='LOYALTY_SOFTECH_WRITE_ENABLED', dry_run_default=False,
        idempotency='view: select_for_update + 120 s duplicate window (P-4); function itself additive; '
                    "CUS-1/2 (2026-12-16): row branch '100' / doccode '0' / transdate getdate() when "
                    'LOYALTY_PICPOINTS_NATIVE_ROW_ENABLED or passed explicitly (D-11 re-credit)',
        audit='SoftechPointsLog (view); vf1/vf2 in SOFTECH',
        trigger='POST /api/loyalty/customers/<id>/adjust/ (LOYALTY_ADJUST_ROLES); cmd test_pic_points '
                '(also SOFTECH_PROBES_ENABLED); D-11 missed-points re-credit: POST /api/pos-orders/'
                'live-check-gaps/<id>/credit-points/ (pos/edit, confirm=true) + cmd credit_pos_missing_points '
                '--commit, also POS_POINTS_RECOVERY_ENABLED — guarded by a PG claim (open→crediting) and a '
                'picpoints vf1 tag check «POS<order>-D11» before the INSERT'),
    # ── offers ──────────────────────────────────────────────────────────────────
    'apps/offers/channel_a.py::_write_posdiscp': WriteSite(
        tables=('items',), flag='POS_OFFERS_POSDISCP_WRITE_ENABLED', dry_run_default=True,
        idempotency='only items whose mirror differs; OFF-4 (2026-12-16): live posdiscp read first, UPDATE only '
                    'while SOFTECH still holds it (compare-and-set), previous kept in PosdiscpChange; items with '
                    'an active native type-2 special offer skipped',
        audit='AuditLog softech_posdiscp_written (who, before → after) — P-16; PosdiscpChange',
        trigger='POST /api/offers/<pk>/posdiscp-apply/ (admin)'),
    'apps/offers/channel_a.py::_write_posdiscp_revert': WriteSite(
        tables=('items',), flag='OFFERS_POSDISCP_REVERT_ENABLED', dry_run_default=True,
        idempotency='OFF-4: restores PosdiscpChange.previous_posdiscp only while SOFTECH still holds the value we '
                    'wrote (compare-and-set); already back = no write; reverted rows marked reverted_at',
        audit='AuditLog softech_posdiscp_reverted (who, before → after); PosdiscpChange.reverted_by/result',
        trigger='POST /api/offers/<pk>/posdiscp-revert/ (admin, confirm=true; also POS_OFFERS_POSDISCP_WRITE_ENABLED)'),
    'apps/offers/channel_b.py::_insert_specialoffer': WriteSite(
        tables=('specialoffers', 'specialoffersitems'), flag='POS_OFFERS_PROMO_WRITE_ENABLED', dry_run_default=True,
        idempotency='identical live offer reused; one transaction; pg lock 7301010 (P-15); 2026-12-16: '
                    'specialoffersitems needs OFFERS_ITEMBLOCK_ENABLED (itemblock=0, OFF-1); dates as real '
                    'start / 23:59:59 finish with OFFERS_PROMO_DATETIME_ENABLED (OFF-2); type 3 refused (OFF-3); '
                    'percent refused while Channel-A posdiscp held (OFF-4)',
        audit='AuditLog softech_promo_written (who, before → after) — P-16', trigger='POST /api/offers/<pk>/promo-apply/ (admin)'),
    # ── personal dashboard ──────────────────────────────────────────────────────
    'apps/personal/writeback.py::_write_and_verify': WriteSite(
        tables=('stktransm', 'cheques'), flag='PERSONAL_COMMENT_WRITE_ENABLED', dry_run_default=False,
        idempotency='absolute SET; ownership re-read must find exactly ONE row, stktransm keyed with its '
                    'docdate (PER-1); branch = effective_db_host, never HQ twice (PER-2)',
        audit='DocumentCommentEdit / DocumentRevision',
        trigger='POST /api/personal/documents/comment/ | cheques/note/ | revision/ (can_edit_erp_comments)'),
    # ── POS (indirect) ──────────────────────────────────────────────────────────
    'apps/pos_orders/writer.py::_build_sql': WriteSite(
        tables=(), flag=None, dry_run_default=True, idempotency=None, audit=None,
        trigger='dry-run preview text for the plan (POS-13 2026-12-16: read+1 under HOLDLOCK, no counter '
                'UPDATE; nowqtyout line only while POS_NOWQTYOUT_SYNC_ENABLED); never executed',
        kind='not-a-write'),
    'apps/pos_orders/writer.py::_delete_pending_from_softech': WriteSite(
        tables=('branchesalescc5', 'companiesitems5', 'branchesales5', 'stktrans5', 'stktransm5', 'stkbal'),
        flag='POS_WRITER_ENABLED', dry_run_default=False,
        idempotency='cancelled order returns early; our header must exist on the full key incl. docdate '
                    '(POS-11); verified gone before commit; stkbal.nowqtyout released only by the amount '
                    'erp_readback.nowqtyout_added recorded at push (POS-1, written only with '
                    'POS_NOWQTYOUT_SYNC_ENABLED), same transaction',
        audit='order status + AuditLog softech_pos_order_cancelled (who) — P-16',
        trigger='POST /api/pos-orders/<pk>/cancel/ (CanPushPosOrders)'),
    'apps/pos_orders/writer.py::_exec_insert': WriteSite(
        tables=('stktransm5', 'stktrans5', 'branchesales5', 'companiesitems5', 'branchesalescc5', 'pos_cancel',
                'stktransm', 'stktrans'),
        flag='POS_WRITER_ENABLED', dry_run_default=True,
        idempotency='per caller (push_order vf2 tag + status; pos_cancel claim-before-write; '
                    'reservation.push_reservation confirm=True, dormant — no callers)',
        audit='per caller',
        trigger='push_order / probe_order / reservation (stktransm+stktrans doc 80) / write_pos_cancel_batch'),
    'apps/pos_orders/writer.py::_execute_write': WriteSite(
        tables=('stktransm5', 'stktrans5', 'branchesales5', 'companiesitems5', 'branchesalescc5', 'stkbal'),
        flag='POS_WRITER_ENABLED', dry_run_default=True,
        idempotency="PG status + 'POS<pk>' vf2 adopt; atomic claim, one flush job (P-11); stkbal.nowqtyout "
                    "+qty (POS-1) only with POS_NOWQTYOUT_SYNC_ENABLED, inside the same transaction as the "
                    "INSERTs (rolled back with them); push_order refuses a named-account/credit sale with no "
                    "cust_branch_code before the claim only with POS_REQUIRE_CUST_BRANCH_ENABLED (POS-8, "
                    "else a logged warning); pending stktrans5 quantities subtracted from FEFO only with "
                    "POS_PENDING_STOCK_SUBTRACT_ENABLED (POS-3)",
        audit='SoftechSalesOrder erp_payload/readback + AuditLog softech_pos_order_pushed (who) — P-16 (views)',
        trigger='POST pos-orders <pk>/push/ + flush/ (CanPushPosOrders); jobs pos_orders_flush + pos_flush_queued; '
                'cmds flush_pos_orders / pos_probe --commit / pos_writer_live_test; replacement legs; '
                'D-18 POST pos-orders checkout/ (CanOperate + CanPush, POS_SERVER_CHECKOUT switch, same '
                'push_order — client_token advisory lock + basket hash in front); cmd pos_checkout_golden '
                '(rollback probe, SOFTECH_PROBES_ENABLED, never commits)'),
    'apps/pos_orders/writer.py::probe_cancel': WriteSite(
        tables=('stktransm5', 'stktrans5', 'branchesales5', 'companiesitems5', 'branchesalescc5'),
        flag='SOFTECH_PROBES_ENABLED', dry_run_default=None, idempotency=None, audit='logger',
        trigger='cmd pos_probe --cancel-probe', kind='rehearsal'),
    # ── purchasing writers ──────────────────────────────────────────────────────
    'apps/purchasing/coverage_writer.py::_apply_coverage_updates': WriteSite(
        tables=('stkbal',), flag='COVERAGE_WRITER_ENABLED', dry_run_default=True,
        idempotency='only differing rows; topup_due',
        audit='CoverageTopUp (top-up) / AuditLog softech_coverage_written (push_coverage) — P-16',
        trigger='cmds push_coverage / topup_coverage --commit; job coverage_topup (+COVERAGE_AUTO_TOPUP_ENABLED)'),
    'apps/purchasing/coverage_writer.py::_apply_reset': WriteSite(
        tables=('stkbal',), flag='COVERAGE_WRITER_ENABLED', dry_run_default=True,
        idempotency='only our non-zero rows', audit='AuditLog softech_coverage_reset — P-16',
        trigger='cmd push_coverage --reset-non-stock --commit'),
    'apps/purchasing/coverage_writer.py::probe_coverage_write._set': WriteSite(
        tables=('stkbal',), flag='SOFTECH_PROBES_ENABLED', dry_run_default=None,
        idempotency='restore in finally (P-13); STK-2: a marker past maxnowqtymonths decimal(4,2) is refused '
                    'before any write', audit='logger',
        trigger='cmd push_coverage --probe-branch/--probe-item', kind='rehearsal'),
    # audit ISR-1 (2026-12-16): _write_isr leaves out lines without a supplier code (stockisr.suppcode /
    # posuppcode NOT NULL) — review_push warns about each one; no placeholder value is written.
    'apps/purchasing/isr_writer.py::_insert_sql': WriteSite(
        tables=('stockisrm', 'stockisr'), flag='ISR_WRITER_ENABLED', dry_run_default=True,
        idempotency='push_isr_record: per-draft lock + status re-read + isr_guards duplicate check; '
                    'W3 review_push re-checked on the write connection (missing/archived refused, odd qty / '
                    'stale need a reason, typed line count; unattended never overrides); push_isr --commit retired (P-15)',
        audit='IsrPush + AuditLog softech_isr_pushed (who, push reason) — P-16 (+ forced duplicate, params.push_review)',
        trigger='POST purchasing isr/pushes/<pk>/push/ (can_supply_write); cmd generate_isr --auto-approve; '
                'probe → SOFTECH_PROBES_ENABLED', kind='sql-builder'),
    # Branch transfers (spec 2026-11-29, doc 42): ONE unchained batch for a doc 125 «إذن صرف لفرع».
    # S0: only the rollback probe runs it (commit=False → the batch ends in rollback tran; a real write
    # raises WriterDisabled while the switch is off). S2 adds the live writer's guards.
    # dry_run_default=False (M1, 2026-12-06): the S2 views call it with commit=True — there is no dry-run
    # default on that path. The read-only rehearsal is GET preview-125 (writer.preview: reads only, never
    # reaches batch_sql) and the rollback probe; the switch TRANSFER_125_WRITER_ENABLED (default OFF) is what
    # gates the live write.
    # audit T125-5 (2026-12-16): the live write (counter_mode 'none') writes stktransm + stktrans only —
    # lastdocnumbers is written by the hidden tr_stktransm, or by this batch only in the rollback probe's
    # counter_mode 'before' / 'after'. T125-4: an in-batch read of stkbal.nowcostprice refuses (no insert) when
    # the cost moved since the plan. The robot path (apps/rpa, RPA-<id>) and this one cross-check each other
    # in PostgreSQL before writing (transfers.writer.rpa_twin_doc / direct_twin_reason; a completed direct 125
    # still counts, a robot document parked for that transfer does not).
    'apps/transfers/writer_125.py::batch_sql': WriteSite(
        tables=('stktransm', 'stktrans'), flag='TRANSFER_125_WRITER_ENABLED', dry_run_default=False,
        idempotency='S0: rollback only (commit=False ends in rollback tran; _safety_rollback after every batch). '
                    'S2: pg lock per transfer + status claim packed→writing + reference read-back before any retry; '
                    'counter lastdocnumberout read holdlock in the same tran, written by tr_stktransm itself (probe 2026-11-29); '
                    'in-batch vf2 guard after the counter holdlock; no double post with the RPA robot: '
                    'write_transfer refuses when a live RPA issue_125 document has the same branches and quantities',
        audit='S0: JSON report media/reports/softech_125/probe_*.json; S2: audit_softech_write',
        trigger='view pack / retry-write (live write, gated by TRANSFER_125_WRITER_ENABLED default OFF, writer '
                'instance); read-only rehearsal = GET preview-125 + the rollback probe'),
    'apps/purchasing/isr_writer.py::approve_isr': WriteSite(
        tables=('stockisrm',), flag='ISR_WRITER_ENABLED', dry_run_default=False,
        idempotency='fixed target israpp=1 (re-stamps user/time)', audit='AuditLog softech_isr_approved — P-16',
        trigger='cmd push_isr --approve'),
    'apps/purchasing/isr_writer.py::probe_approve_isr': WriteSite(
        tables=('stockisrm',), flag='SOFTECH_PROBES_ENABLED', dry_run_default=None,
        idempotency='restore in finally (P-13)', audit='logger',
        trigger='cmd push_isr --probe-approve', kind='rehearsal'),
    'apps/purchasing/rate_writer.py::_apply_rate_updates': WriteSite(
        tables=('stkbal',), flag='SALES_RATE_WRITER_ENABLED', dry_run_default=True,
        idempotency='only differing rows; push APPROVED → EXECUTED (no lock)',
        audit='SalesRatePush/Line + AuditLog softech_sales_rates_written (who) — P-16',
        trigger='POST purchasing rates/pushes/<pk>/execute/ (can_supply_write); cmd push_sales_rates --commit'),
    'apps/purchasing/rate_writer.py::_refresh_maxqty_sql': WriteSite(
        tables=('stkbal',), flag='SALES_RATE_WRITER_ENABLED', dry_run_default=True,
        idempotency='see callers; STK-2 (2026-12-16): rows whose rate × coverage would overflow maxnowqty '
                    'decimal(7,1) are not touched', audit='see callers',
        trigger='SQL builder — rate + coverage writers (COVERAGE_WRITER_ENABLED there)', kind='sql-builder'),
    'apps/purchasing/rate_writer.py::probe_write': WriteSite(
        tables=('stkbal',), flag='SOFTECH_PROBES_ENABLED', dry_run_default=None,
        idempotency='restore NOT in try/finally', audit='logger',
        trigger='cmd push_sales_rates --probe-branch/--probe-item', kind='rehearsal'),
    'apps/purchasing/shortage_writer.py::_write_softech': WriteSite(
        tables=('items',), flag='SHORTAGE_SOFTECH_WRITE_ENABLED', dry_run_default=False,
        idempotency='absolute desired state; synced flag in PG; read → write → verify on one connection; '
                    'missing item refused (not marked synced); STK-3 (2026-12-16): refused without '
                    "ERP_SERVICE_USERCODE (no '00001' fallback)",
        audit='AuditLog softech_shortage_written (who, real SOFTECH before → after; undo restores the recorded '
              'pre-change values, Item.shortage_softech_before) — P-16, W2 (queue flush: no actor, retry=True)',
        trigger="POST purchasing shortage flag|unflag|dismiss|retrieve/ (shortage/approve, P-2); cmd sync_shortage_softech"),
    # ── sync investigations (all SOFTECH_PROBES_ENABLED, P-7) ───────────────────
    'apps/sync/management/commands/investigate_britems.py::Command._investigate': WriteSite(
        tables=('items',), flag='SOFTECH_PROBES_ENABLED', dry_run_default=False,
        idempotency="restored by RowGuards (all columns incl. usercode, even on a crash) — P-14", audit='stdout',
        trigger='cmd investigate_britems', kind='write-then-restore'),
    'apps/sync/management/commands/investigate_britems2.py::Command._investigate': WriteSite(
        tables=('britems', 'items'), flag='SOFTECH_PROBES_ENABLED', dry_run_default=False,
        idempotency="restored by RowGuards (all columns incl. usercode, even on a crash) — P-14", audit='stdout',
        trigger='cmd investigate_britems2', kind='write-then-restore'),
    'apps/sync/management/commands/investigate_crm_orders.py::Command.handle': WriteSite(
        tables=(), flag=None, dry_run_default=True, idempotency=None, audit=None,
        trigger="cmd investigate_crm_orders — SELECT-only; 'INSERT' is label text", kind='not-a-write'),
    'apps/sync/management/commands/investigate_replication.py::Command._investigate': WriteSite(
        tables=('items',), flag='SOFTECH_PROBES_ENABLED', dry_run_default=False,
        idempotency="restored by RowGuards (all columns incl. usercode, even on a crash) — P-14", audit='stdout',
        trigger='cmd investigate_replication', kind='write-then-restore'),
    'apps/sync/management/commands/probe_ap_writeback.py::Command._rehearse': WriteSite(
        tables=('cheques', 'chequestrans'), flag='SOFTECH_PROBES_ENABLED', dry_run_default=True,
        idempotency='one transaction, always rolled back (begin/rollback real since P-12); refuses if its MAX+1 serials are already taken; residue check lists leftovers',
        audit='stdout + docs/architecture/softech_ap_writeback_investigation.txt',
        trigger='cmd probe_ap_writeback --rehearse --confirm-rollback-rehearsal', kind='write'),
    'apps/sync/management/commands/probe_itemlastupdate.py::Command._investigate': WriteSite(
        tables=('items',), flag='SOFTECH_PROBES_ENABLED', dry_run_default=False,
        idempotency="restored by RowGuards (all columns incl. usercode, even on a crash) — P-14", audit='stdout',
        trigger='cmd probe_itemlastupdate', kind='write-then-restore'),
    'apps/sync/management/commands/probe_repl_queue.py::Command._investigate': WriteSite(
        tables=('items',), flag='SOFTECH_PROBES_ENABLED', dry_run_default=False,
        idempotency="real sale-price change chain-wide while it runs; restored by RowGuards (all columns incl. usercode, even on a crash) — P-14", audit='stdout',
        trigger='cmd probe_repl_queue', kind='write-then-restore'),
    'apps/sync/management/commands/probe_replication_source.py::Command._investigate': WriteSite(
        tables=('items', 'britems'), flag='SOFTECH_PROBES_ENABLED', dry_run_default=False,
        idempotency="restored by RowGuards (all columns incl. usercode, even on a crash) — P-14; trans_time as a literal", audit='stdout',
        trigger='cmd probe_replication_source', kind='write-then-restore'),
    'apps/sync/management/commands/test_replication_cycle.py::Command.handle': WriteSite(
        tables=('items',), flag='SOFTECH_PROBES_ENABLED', dry_run_default=None,
        idempotency='--mode restore puts HQ back (only while the markers are still there); second plant refused; state saved before the write — P-14',
        audit='stdout + state JSON', trigger='cmd test_replication_cycle --mode plant', kind='write'),
    'apps/sync/management/commands/test_sybase_vps.py::_run_write_test': WriteSite(
        tables=('picpoints',), flag='SOFTECH_PROBES_ENABLED', dry_run_default=True,
        idempotency=None, audit='report file', trigger='cmd test_sybase_vps --write-test', kind='rehearsal'),
}


# Writes made by typing into a SOFTECH screen (the attended Windows agent, apps/rpa): no SQL in our
# code, so the static scan cannot find them. Keyed like WRITE_SITES on the function that hands a
# document to the agent; test_screen_write_sites_resolve checks each key and flag.
SCREEN_WRITE_SITES = {
    'apps/rpa/dispatch.py::claim_next': WriteSite(
        tables=('stktransm', 'stktrans'), flag='RPA_SOFTECH_ENTRY_ENABLED', dry_run_default=True,
        idempotency='RPA-<id> reference + fingerprint lookup before claim; select_for_update skip_locked; '
                    '10-min lease → needs_person, never auto-requeue; a live issue_125 document matching a direct '
                    '125 transfer (same branches + quantities) goes to needs_person (audit T125-5)',
        audit='RpaRun + AuditLog rpa_*', trigger='Windows agent POST /api/rpa/agent/claim/',
        kind='screen-robot'),
}
