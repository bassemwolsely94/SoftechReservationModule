"""
apps/pos_orders/reconcile.py

READ-ONLY settlement detection for pushed orders (spec §7). After we push a pending
order it sits in stktransm5 awaiting the cashier; the cashier either SETTLES it
(→ final stktransm + the pending rows vanish) or DELETES it. This reconciler reads
the branch DB and updates OUR status accordingly. It NEVER writes to SOFTECH.

Detection signals (see SOFTECH_INDIRECT_POS_ORDER_WRITEBACK.md §6h/§6i/§6k):
  • pending stktransm5 row still present            → still 'pushed' (no change)
  • pending gone + a final document is found         → 'settled' (record final docnumber)
  • pending gone + no final document found           → LEFT UNCHANGED + warned
        (could be a cashier Delete, or our lookup missed it — we never auto-cancel
         on an uncertain read; surface for manual review instead)

POS-5 (audit 2026-12-16): SOFTECH keeps its own pending→final map in `stktransm_5`
(docnumber5 = the pending number — the native fix-up compares max(docnumber5) with
max(stktransm5.docnumber), embedded_sql.txt:938 — docdate5 = its date, docnumber = the final
number, del_docnumber5 = a deletion mark). It is the FIRST signal, keyed on the full pending
key (doccode + number + date). A map row counts as "settled" only when the final header it
names really exists in stktransm; a row carrying del_docnumber5 is flagged for review
(never auto-cancelled). The old branchesales / r_docnumber match stays as a fallback, now
also limited to documents dated on/after the push.

The SOFTECH-reading part is isolated in SoftechReader so reconcile_order() is unit
-testable with a fake reader (no Sybase needed).
"""
import logging

from .models import SoftechSalesOrder

logger = logging.getLogger('elrezeiky.pos_orders')


class SoftechReader:
    """Read-only settlement signals from a branch DB. SELECT only — never writes."""

    def __init__(self, conn):
        self._cur = conn.cursor()

    def _one(self, sql, params):
        self._cur.execute(sql, params)
        rows = self._cur.fetchall()
        return rows[0] if rows else None

    def pending_exists(self, order) -> bool:
        r = self._one(
            "SELECT 1 FROM stktransm5 WHERE branchcode=? AND doccode=? AND docnumber=?",
            [order.softech_branchcode, order.softech_doccode, int(order.softech_docnumber)],
        )
        return r is not None

    def _map_row(self, order):
        """The stktransm_5 row for our pending (doccode, docnumber5[, docdate5]) or None. With no
        recorded push date the number must map to exactly one row (else None — uncertain)."""
        params = [order.softech_doccode, int(order.softech_docnumber)]
        sql = "SELECT docnumber, del_docnumber5 FROM stktransm_5 WHERE doccode=? AND docnumber5=?"
        if order.softech_docdate:
            sql += " AND convert(char(8), docdate5, 112)=?"          # yyyymmdd (as the writer's getdate)
            params.append(f'{order.softech_docdate:%Y%m%d}')
        self._cur.execute(sql, params)
        rows = self._cur.fetchall()
        return rows[0] if len(rows) == 1 else None

    def deleted_at_cashier(self, order) -> bool:
        """stktransm_5 marks our pending as deleted (del_docnumber5 set, no final number)."""
        r = self._map_row(order)
        return bool(r is not None and int(r[1] or 0) != 0 and not int(r[0] or 0))

    def _final_header_exists(self, order, final):
        r = self._one("SELECT 1 FROM stktransm WHERE branchcode=? AND doccode=? AND docnumber=?",
                      [order.softech_branchcode, order.softech_doccode, int(final)])
        return r is not None

    def final_doc(self, order):
        """
        Return the final document number if the order was settled, else None.
          1. POS-5: stktransm_5 maps our pending (number + date) to the final number, not deleted,
             and that final header exists in stktransm.
          2. fallback — sale  : the final payment rows link back via branchesales.ref_docnumber = our
                                pending docnumber, dated on/after the push
                        return: the final return lines link the original invoice via stktrans.r_docnumber,
                                dated on/after the push
        """
        m = self._map_row(order)
        if m is not None and int(m[0] or 0) and not int(m[1] or 0):
            if self._final_header_exists(order, m[0]):
                return m[0]
        since = (f'{order.softech_docdate:%Y%m%d}' if order.softech_docdate else '19000101')
        if order.doc_kind == 'sale':
            r = self._one(
                "SELECT docnumber FROM branchesales WHERE branchcode=? AND doccode='115' AND ref_docnumber=? "
                "AND docdate >= convert(datetime, ?)",
                [order.softech_branchcode, int(order.softech_docnumber), since],
            )
            return r[0] if r else None
        if order.doc_kind == 'return' and order.return_of_invoice:
            r = self._one(
                "SELECT docnumber FROM stktrans WHERE branchcode=? AND doccode='30' AND r_docnumber=? "
                "AND docdate >= convert(datetime, ?)",
                [order.softech_branchcode, int(order.return_of_invoice), since],
            )
            return r[0] if r else None
        return None


def reconcile_order(order, reader) -> str:
    """
    Resolve one pushed order against the branch DB via `reader`. Returns the
    (possibly new) status. Only flips to 'settled' on a positive final-doc match;
    never auto-cancels on an uncertain read.
    """
    if order.status != SoftechSalesOrder.STATUS_PUSHED or not order.softech_docnumber:
        return order.status

    if reader.pending_exists(order):
        # still awaiting the cashier — clear any stale review flag from a previous uncertain read.
        if order.needs_review:
            order.needs_review = False
            order.review_reason = ''
            order.save(update_fields=['needs_review', 'review_reason', 'updated_at'])
        return order.status

    final = reader.final_doc(order)
    if final:
        order.softech_final_docnumber = final
        order.status = SoftechSalesOrder.STATUS_SETTLED
        order.needs_review = False          # resolved → clear the flag
        order.review_reason = ''
        order.save(update_fields=['softech_final_docnumber', 'status',
                                  'needs_review', 'review_reason', 'updated_at'])
        logger.info('[pos_orders] order=%s settled → final doc %s', order.pk, final)
        return order.status

    # pending gone but no final doc: a possible cashier Delete or a lookup miss. NEVER auto-cancel
    # on an uncertain read — flag it for the Exception Center (leakage bucket) and leave as pushed.
    # POS-5: when SOFTECH's own map marks it deleted, say so (still a person's decision to cancel).
    deleted = getattr(reader, 'deleted_at_cashier', None)
    reason = ('pending_deleted_at_cashier' if (deleted is not None and deleted(order))
              else 'pending_gone_no_final')
    if not order.needs_review or order.review_reason != reason:
        order.needs_review = True
        order.review_reason = reason
        order.save(update_fields=['needs_review', 'review_reason', 'updated_at'])
    logger.warning(
        '[pos_orders] order=%s: pending row gone but no final doc found '
        '(possible cashier Delete, or lookup miss) — flagged needs_review', order.pk)
    return order.status


def run_reconcile(profile=None) -> dict:
    """
    Reconcile all 'pushed' orders, grouped by branch (one branch connection each).
    Read-only. Returns a summary dict.
    """
    from config.sybase import get_branch_connection

    summary = {'checked': 0, 'settled': 0, 'still_pending': 0,
               'unresolved': 0, 'errors': 0, 'branches_down': []}

    pushed = (SoftechSalesOrder.objects
              .filter(status=SoftechSalesOrder.STATUS_PUSHED)
              .select_related('branch'))
    by_branch = {}
    for o in pushed:
        by_branch.setdefault(o.branch_id, []).append(o)

    for orders in by_branch.values():
        br = orders[0].branch
        # POS-5: same host rule as the writer (HQ / no own db_host → the central SYBASE_HOST); the old
        # `br.db_host` skipped HQ orders, so they were never reconciled.
        if not br or not br.effective_db_host:
            continue
        try:
            conn = get_branch_connection(br.effective_db_host, br.effective_db_port, br.db_name or 'SOFTECHDB9')
        except Exception as exc:
            summary['branches_down'].append(br.softech_branch_id)
            summary['errors'] += len(orders)
            logger.warning('[pos_orders] reconcile: branch %s unreachable: %s', br.softech_branch_id, exc)
            continue
        reader = SoftechReader(conn)
        for o in orders:
            summary['checked'] += 1
            try:
                before = o.status
                st = reconcile_order(o, reader)
                if st == SoftechSalesOrder.STATUS_SETTLED and before != st:
                    summary['settled'] += 1
                elif st == SoftechSalesOrder.STATUS_PUSHED:
                    # flagged for review (pending gone, no final doc) vs genuinely still pending
                    if o.needs_review:
                        summary['unresolved'] += 1
                    else:
                        summary['still_pending'] += 1
            except Exception as exc:
                summary['errors'] += 1
                logger.warning('[pos_orders] reconcile order=%s failed: %s', o.pk, exc)
        try:
            conn.close()
        except Exception:
            pass

    return summary
