"""
python manage.py ap_allocation_probe --allocation <pk>                    (plan only, no connection)
python manage.py ap_allocation_probe --allocation <pk> --amount 0.01 --run  (ROLLBACK probe on HQ)

ROLLBACK PROBE for the D-06 A/P allocation (سداد) writer (apps/finance/recon_writer.py
_write_in_tran), modelled on the D-09 price_change_probe: run the REAL statements against HQ
inside one transaction —

    BEGIN
      stktransm HOLDLOCK read (full key) → chequestrans HOLDLOCK duplicate-link guard →
      balance + voucher checks → INSERT chequestrans → UPDATE stktransm
      docvaluepay = docvaluepay + amount (row count must be 1) → read-backs
      read the whole invoice row and the new link row back (still inside the transaction)
    ROLLBACK

— then diff every column against the rows before, and confirm after the rollback that the invoice
row is exactly as it was and the link is gone. Nothing of ours persists.

What it answers before this version of the writer runs for real:
  * does jConnect report the stktransm UPDATE's row count as 1 (a trigger's own count must not be
    what getUpdateCount() returns)?
  * does `FROM stktransm HOLDLOCK` / `FROM chequestrans HOLDLOCK` parse and lock on this ASE?
  * does the relative SET (docvaluepaybc, docvaluepay = ISNULL(docvaluepay,0) + amount) plus the
    compare-and-set WHERE match the live row and leave docvaluepaybc = docvaluepay?
  * which columns the INSERT / UPDATE (and any trigger) change.

SAFETY
  * Without --run nothing connects: it prints the allocation and the plan.
  * With --run it refuses unless the A/P writer is allowed on this instance (writer_allowed:
    AP_RECONCILE_WRITER_ENABLED on the writer instance).
  * --run never commits: _write_in_tran(commit=False) always ends in ROLLBACK, and nothing in our
    database is modified (an --amount override is in memory only, never saved).
  * It takes the writer's own advisory locks on the invoice and voucher, so it cannot overlap a
    real write of the app.
  * It holds a lock on ONE stktransm row (and the link's chequestrans range) for the length of the
    probe (milliseconds) — run it off-peak on the writer instance, ONLY after the owner says go.
    Not run as of 2026-12-14.
"""
import json
from decimal import Decimal, InvalidOperation

from django.core.management.base import BaseCommand, CommandError

from apps.finance import recon_writer as W
from apps.finance.models import Allocation


# whole-row reads on the writer's full keys (constant SQL, bound values)
ROW_SQL = {
    'stktransm': ('SELECT * FROM SOFTECHDB9.dbo.stktransm '
                  'WHERE branchcode = ? AND doccode = ? AND docnumber = ? AND docdate = ?'),
    'chequestrans': ('SELECT * FROM SOFTECHDB9.dbo.chequestrans '
                     'WHERE branchcode = ? AND doccode = ? AND docnumber = ? AND docdate = ? '
                     'AND cheqsno = ? AND cheqbranchcode = ?'),
}


def _row_dict(cur, table, key):
    """The whole HQ row as {column: str(value)} (read-only), or None."""
    cur.execute(ROW_SQL[table], list(key))
    rows = cur.fetchall() if hasattr(cur, 'fetchall') else [cur.fetchone()]
    rows = [r for r in rows if r is not None]
    if not rows:
        return None
    if len(rows) > 1:
        raise CommandError(f'{table}: {len(rows)} rows for one key — stop and investigate')
    cols = [d[0].lower() for d in cur.description]
    return {c: (None if v is None else str(v)) for c, v in zip(cols, rows[0])}


def _diff(a, b):
    a, b = a or {}, b or {}
    return {c: {'before': a.get(c), 'after': b.get(c)}
            for c in sorted(set(a) | set(b)) if a.get(c) != b.get(c)}


class Command(BaseCommand):
    help = 'Rollback probe of the D-06 A/P allocation writer (always ROLLBACK, zero persistence)'

    def add_arguments(self, parser):
        parser.add_argument('--allocation', type=int, required=True,
                            help='an APPROVED Allocation id (never modified)')
        parser.add_argument('--amount', help='probe with this amount instead (in memory only), e.g. 0.01')
        parser.add_argument('--run', action='store_true',
                            help='connect to HQ and run the probe (ROLLBACK). Without it: plan only.')

    def handle(self, *args, **o):
        try:
            alloc = (Allocation.objects.select_related('invoice', 'invoice__party', 'payment')
                     .get(pk=o['allocation']))
        except Allocation.DoesNotExist:
            raise CommandError(f'allocation {o["allocation"]} not found')
        if o.get('amount'):
            try:
                alloc.amount = Decimal(o['amount'])            # in memory only — never saved
            except InvalidOperation:
                raise CommandError(f'--amount {o["amount"]!r} is not a number')
        try:
            W.check_writable(alloc)
            plan = W.build_plan(alloc)
        except W.ReconWriteError as e:
            raise CommandError(f'not writable: {e}')
        self.stdout.write(json.dumps({'plan': plan}, ensure_ascii=False, indent=2, default=str))
        if not o['run']:
            self.stdout.write('Plan only (no --run): nothing connected, nothing written.')
            return
        if not W.writer_enabled():
            raise CommandError('refused: the A/P writer is not allowed on this instance '
                               '(AP_RECONCILE_WRITER_ENABLED / writer instance) — nothing connected')

        inv = plan['invoice']
        inv_key = (inv['branchcode'], inv['doccode'], int(inv['docnumber']), inv['docdate'])
        link_key = inv_key + (int(plan['cheque']['cheqsno']), plan['cheque']['branchcode'])

        from config.sybase import get_sybase_connection
        result = {'steps': []}
        outcome, error = 'written_in_tran', None
        locks = W._WriteLocks(alloc)
        try:
            locks.__enter__()
        except W.ReconWriteError as e:                     # a real write holds this invoice/voucher
            raise CommandError(f'refused: {e}')
        try:
            conn = get_sybase_connection()
            try:
                cur = conn.cursor()
                W._bounded_lock_wait(cur)
                inv_before = _row_dict(cur, 'stktransm', inv_key)
                if inv_before is None:
                    raise CommandError('invoice not found at HQ')
                link_before = _row_dict(cur, 'chequestrans', link_key)
                try:
                    W._write_in_tran(
                        conn, cur, alloc, plan, result, commit=False,
                        inspect=lambda: {'stktransm': _row_dict(cur, 'stktransm', inv_key),
                                         'chequestrans': _row_dict(cur, 'chequestrans', link_key)})
                except W.ReconWriteConflict as e:
                    outcome, error = 'conflict', {'message': str(e), 'detail': e.detail}
                except W.ReconWriteError as e:
                    outcome, error = type(e).__name__, str(e)
                inv_after = _row_dict(cur, 'stktransm', inv_key)
                link_after = _row_dict(cur, 'chequestrans', link_key)
            finally:
                conn.close()
        finally:
            locks.__exit__(None, None, None)

        inside = result.pop('inspect', None) or {}
        restored = inv_after == inv_before and link_after == link_before
        report = {
            'outcome': outcome,                                    # 'written_in_tran' = the write worked
            'error': error,
            'steps': result['steps'],                              # must end in 'probe_rolled_back'
            'rowcount_reported': result.get('rowcount'),           # must be 1
            'live_read_in_tran': result.get('live_before'),
            'projected_docvaluepay': result.get('projected_docvaluepay'),
            'projected_fatcurrentstatus': result.get('fatcurrentstatus'),
            'link_existed_before': link_before is not None,        # must be False for a real test
            'stktransm_columns_changed_in_tran': _diff(inv_before, inside.get('stktransm')) if inside else None,
            'chequestrans_row_in_tran': inside.get('chequestrans'),
            'rows_restored_after_rollback': restored,
            'stktransm_diff_after_rollback': _diff(inv_before, inv_after),       # must be {}
            'chequestrans_diff_after_rollback': _diff(link_before, link_after),  # must be {}
        }
        self.stdout.write(json.dumps({'probe': report}, ensure_ascii=False, indent=2, default=str))
        if not restored:
            raise CommandError('PROBE FAILED: HQ rows differ after rollback — stop and investigate')
        if outcome != 'written_in_tran':
            self.stdout.write(self.style.WARNING(f'Probe rolled back without writing ({outcome}) — see error.'))
            return
        self.stdout.write(self.style.SUCCESS('Probe done: written inside the transaction, rolled back, '
                                             'HQ rows unchanged.'))
