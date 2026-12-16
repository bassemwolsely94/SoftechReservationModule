"""
apps/tests/test_pos_logic_audit_fixes.py

SOFTECH logic audit 2026-12-16 — Task 3, the indirect-POS pending-order writer (apps/pos_orders).
POS-1 nowqtyout · POS-3 pending-aware availability/FEFO · POS-4 reads before the counter lock ·
POS-5 stktransm_5 reconcile + effective host · POS-6 slice re-foot · POS-7 partial-return loose units ·
POS-8 account code required · POS-10 one placeholder · POS-11 cancel on the full key · POS-12 readback key.

No SOFTECH contact: every branch connection is a FakeConn that answers by SQL pattern and logs
every statement in order.
"""
from datetime import date
from decimal import Decimal
from unittest import mock

from django.test import TestCase, override_settings
from rest_framework.exceptions import ValidationError

from apps.pos_orders import reconcile, stock, writer
from apps.pos_orders.models import (
    SoftechSalesOrder, SoftechSalesOrderLine, SoftechSalesOrderPayment,
)
from apps.pos_orders.validators import validate_order
from .factories import make_branch, make_user


class FakeCur:
    def __init__(self, conn):
        self.conn = conn
        self._rows = []

    def execute(self, sql, params=None):
        self.conn.log.append((sql, list(params or [])))
        self._rows = list(self.conn.answer(sql, list(params or [])) or [])

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)

    def close(self):
        pass


class FakeConn:
    def __init__(self, answer):
        self.answer = answer
        self.log = []
        self.committed = self.rolled_back = False

    def cursor(self):
        return FakeCur(self)

    def begin(self):
        self.log.append(('BEGIN', []))

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        pass

    def sql(self):
        return [s for s, _ in self.log]


def _order(channel='cash', **kw):
    br = make_branch()
    kw.setdefault('softech_pic', '')
    o = SoftechSalesOrder.objects.create(
        branch=br, softech_branchcode=br.softech_branch_id, store_code='130',
        channel=channel, doc_kind=kw.pop('doc_kind', 'sale'), customer_name='T', seller_usercode='2050', **kw)
    return o


def _line(o, code='404', qty='3', price='10', **kw):
    return SoftechSalesOrderLine.objects.create(order=o, softech_itemcode=code, item_name=code,
                                                qty=Decimal(qty), item_sale_price=Decimal(price),
                                                sale_tax_pct=0, cust_discp=0, **kw)


# ── POS-3 ───────────────────────────────────────────────────────────────────────────────────────
class PendingStockSwitchOffTests(TestCase):
    """POS_PENDING_STOCK_SUBTRACT_ENABLED OFF (default) → exactly the old reads, no stktrans5 query."""

    def test_fefo_reads_only_stkbalexpiry(self):
        conn = FakeConn(lambda sql, p: [('2027-01-01 00:00:00', 5.0, ' B1 ')] if 'stkbalexpiry' in sql
                        else [('2027-01-01 00:00:00', 4.0)])
        self.assertEqual(writer._fefo_batches(conn, '130', '404'), [('2027-01-01', 5.0, 'B1')])
        self.assertFalse(any('stktrans5' in s for s in conn.sql()))

    def test_stock_guard_reads_raw_nowqty(self):
        o = _order(); _line(o, qty='1')

        def answer(sql, params):
            if 'FROM stkbal' in sql:
                return [(0.5,)]
            if 'FROM items' in sql:
                return [('1',)]
            return [(9.0,)]
        conn = FakeConn(answer)
        with mock.patch.object(stock, 'get_branch_connection', return_value=conn):
            errs = stock.check_order_stock(o)
        self.assertFalse(any('stktrans5' in s for s in conn.sql()))
        self.assertAlmostEqual(errs[0]['available'], 0.5)


@override_settings(POS_PENDING_STOCK_SUBTRACT_ENABLED=True)
class PendingAwareFefoTests(TestCase):

    def _conn(self, batches, pending):
        def answer(sql, params):
            if 'FROM stkbalexpiry' in sql:
                return batches
            if 'FROM stktrans5' in sql:
                return pending
            return []
        return FakeConn(answer)

    def test_pending_sales_are_taken_off_the_batch(self):
        conn = self._conn([('2027-01-01 00:00:00', 5.0, None), ('2027-06-01 00:00:00', 3.0, 'B')],
                          [('2027-01-01 00:00:00', 4.0)])
        self.assertEqual(writer._fefo_batches(conn, '130', '404'),
                         [('2027-01-01', 1.0, None), ('2027-06-01', 3.0, 'B')])
        pend_sql = [s for s in conn.sql() if 'FROM stktrans5' in s][0]
        self.assertIn("doccode='115'", pend_sql)                 # pending SALES only
        self.assertIn("<> '100'", pend_sql)                       # reservation slices hold no stock

    def test_fully_promised_batch_is_skipped(self):
        conn = self._conn([('2027-01-01', 5.0, None), ('2027-06-01', 3.0, None)], [('2027-01-01', 5.0)])
        self.assertEqual(writer._fefo_batches(conn, '130', '404'), [('2027-06-01', 3.0, None)])

    def test_no_pending_keeps_balances(self):
        conn = self._conn([('2027-01-01', 5.0, None)], [])
        self.assertEqual(writer._fefo_batches(conn, '130', '404'), [('2027-01-01', 5.0, None)])

    def test_stock_guard_subtracts_pending(self):
        o = _order(); _line(o, qty='1')

        def answer(sql, params):
            if 'FROM stkbal' in sql:
                return [(2.0,)]
            if 'FROM stktrans5' in sql:
                self.assertEqual(params[-1], writer.softech_token(o))   # our own pending never counts
                return [(1.5,)]
            if 'FROM items' in sql:
                return [('1',)]
            return []
        conn = FakeConn(answer)
        with mock.patch.object(stock, 'get_branch_connection', return_value=conn):
            errs = stock.check_order_stock(o)
        self.assertEqual(len(errs), 1)
        self.assertAlmostEqual(errs[0]['available'], 0.5)


# ── POS-1 / POS-4 / POS-6 / POS-12: _execute_write against a fake branch ─────────────────────────
class ExecuteWriteTests(TestCase):

    def setUp(self):
        self.o = _order()
        self.ln = _line(self.o, qty='3')
        writer.prepare_order(self.o, tenders=[{'pay_type': 'cash', 'amount': '30.00'}])
        self.o.refresh_from_db()
        self.ln.refresh_from_db()
        self.inserted = []

    def _run(self, batches):
        inserted = self.inserted

        def answer(sql, params):
            if 'FROM items' in sql:
                return [('1', 10.0, 1.0)]                         # stock-tracked, packqty 10
            if 'FROM stkbalexpiry' in sql:
                return batches
            if 'SUM(transqty)' in sql:
                return []
            if 'lastdocnumbers' in sql and 'paymentsno' in sql:
                return [(900,)]
            if 'lastdocnumbers' in sql:
                return [(470000,)]
            if sql.startswith('SELECT branchcode, doccode, docnumber'):
                return [('130', '115', 470001, 30.0, 30.0, '91', '2026-12-16 10:00:00')]
            if 'COUNT(*) FROM stktrans5' in sql:
                return [(sum(1 for t, _ in inserted if t == 'stktrans5'),)]
            if 'COUNT(*) FROM branchesales5' in sql:
                return [(sum(1 for t, _ in inserted if t == 'branchesales5'),)]
            return [(0,)]
        conn = FakeConn(answer)

        def record(c, table, row):
            inserted.append((table, row))
            c.log.append((f'INSERT INTO {table}', []))
        with mock.patch.object(writer, '_exec_insert', side_effect=record):
            w = writer._execute_write(conn, self.o, '2050')
        return conn, w

    def test_all_reads_come_before_the_counter_lock(self):          # POS-4
        conn, w = self._run([('2027-01-01', 1.0, None), ('2027-06-01', 5.0, None)])
        sql = conn.sql()
        lock = next(i for i, s in enumerate(sql) if 'HOLDLOCK' in s and 'paymentsno' not in s)
        reads = [i for i, s in enumerate(sql) if 'FROM items' in s or 'stkbalexpiry' in s or 'SUM(transqty)' in s]
        self.assertTrue(reads)
        self.assertLess(max(reads), lock)
        first_insert = next(i for i, s in enumerate(sql) if s.startswith('INSERT INTO'))
        self.assertGreater(first_insert, lock)
        self.assertTrue(w['ok'])

    def test_readback_uses_the_full_key(self):                       # POS-12
        conn, w = self._run([('2027-01-01', 5.0, None)])
        token = writer.softech_token(self.o)
        for s, p in conn.log:
            if s.startswith('SELECT COUNT(*)'):
                self.assertIn('docdate = (SELECT docdate FROM stktransm5', s)
                self.assertIn(token, p)
                self.assertIn('doccode=?', s)
        hdr = [(s, p) for s, p in conn.log if s.startswith('SELECT branchcode, doccode, docnumber')][0]
        self.assertIn('vf2=?', hdr[0])
        self.assertEqual(hdr[1][-1], token)

    def test_nowqtyout_not_touched_while_switch_off(self):            # POS-1 default
        conn, w = self._run([('2027-01-01', 5.0, None)])
        self.assertFalse(any('nowqtyout' in s for s in conn.sql()))
        self.assertEqual(w['nowqtyout_added'], {})

    @override_settings(POS_NOWQTYOUT_SYNC_ENABLED=True)
    def test_nowqtyout_added_for_dispensed_slices_only(self):        # POS-1 ON
        conn, w = self._run([('2027-01-01', 1.0, None), ('2027-06-01', 1.5, None)])   # 2.5 + 0.5 reserved
        ups = [s for s in conn.sql() if s.startswith('UPDATE stkbal')]
        self.assertEqual(len(ups), 1)
        self.assertEqual(ups[0], "UPDATE stkbal SET stkbal.nowqtyout = stkbal.nowqtyout + 2.50000 "
                                 "WHERE stkbal.storecode = '130' AND stkbal.itemcode = '404'")
        self.assertEqual(w['nowqtyout_added'], {'404': '2.50000'})
        # same transaction: after the line INSERTs, before the read-back
        sql = conn.sql()
        self.assertLess(max(i for i, s in enumerate(sql) if s == 'INSERT INTO stktrans5'),
                        sql.index(ups[0]))

    @override_settings(POS_NOWQTYOUT_SYNC_ENABLED=True)
    def test_nowqtyout_skipped_for_returns(self):
        self.o.doc_kind = 'return'
        self.o.return_of_invoice = 7044
        self.o.save()
        conn, w = self._run([('2027-01-01', 5.0, None)])
        self.assertFalse(any(s.startswith('UPDATE stkbal') for s in conn.sql()))

    def _split_line(self):
        # 3 × 0.333 sliced 1+1+1 → each slice rounds to 0.33 (0.99) while the line total is 1.00
        SoftechSalesOrderLine.objects.filter(pk=self.ln.pk).update(trans_price=Decimal('0.333'),
                                                                    trans_price_total=Decimal('1.00'))
        return [('2027-01-01', 1.0, None), ('2027-02-01', 1.0, None), ('2027-03-01', 1.0, None)]

    def test_slice_gap_reported_while_switch_off(self):               # POS-6 default
        conn, w = self._run(self._split_line())
        totals = [r['transprice_total'] for t, r in self.inserted if t == 'stktrans5']
        self.assertEqual(totals, [0.33, 0.33, 0.33])                    # unchanged behaviour
        self.assertEqual(w['slice_total_gaps'], [{'itemcode': '404', 'gap': '0.01'}])

    @override_settings(POS_SLICE_REFOOT_ENABLED=True)
    def test_last_slice_absorbs_the_rounding(self):                   # POS-6 ON
        conn, w = self._run(self._split_line())
        totals = [r['transprice_total'] for t, r in self.inserted if t == 'stktrans5']
        self.assertEqual(totals, [0.33, 0.33, 0.34])
        self.assertEqual(sum(Decimal(str(t)) for t in totals), Decimal('1.00'))
        self.assertEqual(w['slice_total_gaps'], [])


# ── POS-11 + POS-1 release: cancel on the full key ───────────────────────────────────────────────
@override_settings(POS_WRITER_ENABLED=True, SYBASE_HOST='hq.test')
class CancelFullKeyTests(TestCase):

    def _pushed(self, **kw):
        o = _order(**kw)
        o.status = SoftechSalesOrder.STATUS_PUSHED
        o.softech_docnumber = 470001
        o.save()
        return o

    def _conn(self, dates_before, dates_after=()):
        state = {'deleted': False}

        def answer(sql, params):
            if sql.startswith('SELECT docdate FROM stktransm5'):
                return dates_after if state['deleted'] else dates_before
            return []
        conn = FakeConn(answer)
        orig = conn.cursor

        def cursor():
            cur = orig()
            ex = cur.execute

            def execute(sql, params=None):
                if sql.startswith('DELETE FROM stktransm5'):
                    state['deleted'] = True
                ex(sql, params)
            cur.execute = execute
            return cur
        conn.cursor = cursor
        return conn

    def test_delete_carries_the_docdate(self):
        o = self._pushed(softech_docdate=date(2026, 12, 15))
        conn = self._conn([('2026-12-15 00:00:00.0',)])
        with mock.patch('config.sybase.get_branch_connection', return_value=conn):
            writer.cancel_order(o)
        dels = [s for s in conn.sql() if s.startswith('DELETE')]
        self.assertEqual(len(dels), 5)
        for s in dels:
            self.assertIn("AND docnumber=470001 AND docdate=convert(datetime, '2026-12-15 00:00:00')", s)
        self.assertTrue(conn.committed)
        self.assertFalse(any('nowqtyout' in s for s in conn.sql()))   # nothing recorded → nothing released
        o.refresh_from_db()
        self.assertEqual(o.status, SoftechSalesOrder.STATUS_CANCELLED)

    def test_releases_exactly_what_the_push_added(self):             # POS-1 release
        o = self._pushed(softech_docdate=date(2026, 12, 15), erp_readback={'nowqtyout_added': {'404': '2.50000'}})
        conn = self._conn([('2026-12-15 00:00:00',)])
        with mock.patch('config.sybase.get_branch_connection', return_value=conn):
            writer.cancel_order(o)
        ups = [s for s in conn.sql() if s.startswith('UPDATE stkbal')]
        self.assertEqual(ups, ["UPDATE stkbal SET stkbal.nowqtyout = stkbal.nowqtyout - 2.50000 "
                               "WHERE stkbal.storecode = '130' AND stkbal.itemcode = '404'"])

    def test_same_number_two_days_without_push_date_refuses(self):
        o = self._pushed()                                              # no softech_docdate
        conn = self._conn([('2026-12-14 00:00:00',), ('2026-12-15 00:00:00',)])
        with mock.patch('config.sybase.get_branch_connection', return_value=conn):
            with self.assertRaises(ValueError):
                writer.cancel_order(o)
        self.assertFalse(any(s.startswith('DELETE') for s in conn.sql()))
        self.assertFalse(conn.committed)

    def test_other_day_header_is_not_ours(self):
        o = self._pushed(softech_docdate=date(2026, 12, 15))
        conn = self._conn([('2026-12-14 00:00:00',)])
        with mock.patch('config.sybase.get_branch_connection', return_value=conn):
            with self.assertRaises(ValueError):
                writer.cancel_order(o)
        self.assertFalse(any(s.startswith('DELETE') for s in conn.sql()))
        o.refresh_from_db()
        self.assertEqual(o.status, SoftechSalesOrder.STATUS_PUSHED)

    def test_header_still_there_after_delete_rolls_back(self):
        o = self._pushed(softech_docdate=date(2026, 12, 15), erp_readback={'nowqtyout_added': {'404': '1'}})
        conn = self._conn([('2026-12-15 00:00:00.123',)], dates_after=[('2026-12-15 00:00:00.123',)])
        with mock.patch('config.sybase.get_branch_connection', return_value=conn):
            with self.assertRaises(RuntimeError):
                writer.cancel_order(o)
        self.assertFalse(conn.committed)
        self.assertTrue(conn.rolled_back)
        self.assertFalse(any(s.startswith('UPDATE stkbal') for s in conn.sql()))   # release never ran


# ── POS-5 ───────────────────────────────────────────────────────────────────────────────────────
class StktransmMapReconcileTests(TestCase):

    def _pushed(self, **kw):
        o = _order(**kw)
        o.status = SoftechSalesOrder.STATUS_PUSHED
        o.softech_docnumber = 470001
        o.softech_docdate = date(2026, 12, 15)
        o.save()
        return o

    def _reader(self, map_rows, final_exists=True, legacy=()):
        def answer(sql, params):
            if 'FROM stktransm5' in sql:
                return []                                           # pending gone
            if 'FROM stktransm_5' in sql:
                return map_rows
            if 'FROM stktransm ' in sql:
                return [(1,)] if final_exists else []
            if 'FROM branchesales' in sql or 'FROM stktrans ' in sql:
                return legacy
            return []
        self.conn = FakeConn(answer)
        return reconcile.SoftechReader(self.conn)

    def test_map_settles_with_the_final_number(self):
        o = self._pushed()
        reconcile.reconcile_order(o, self._reader([(470500, 0)]))
        o.refresh_from_db()
        self.assertEqual(o.status, SoftechSalesOrder.STATUS_SETTLED)
        self.assertEqual(int(o.softech_final_docnumber), 470500)
        map_sql, map_params = [(s, p) for s, p in self.conn.log if 'stktransm_5' in s][0]
        self.assertIn('docnumber5=?', map_sql)
        self.assertIn('docdate5', map_sql)
        self.assertEqual(map_params, ['115', 470001, '20261215'])

    def test_map_final_header_missing_is_not_settled(self):
        o = self._pushed()
        reconcile.reconcile_order(o, self._reader([(470500, 0)], final_exists=False))
        o.refresh_from_db()
        self.assertEqual(o.status, SoftechSalesOrder.STATUS_PUSHED)
        self.assertTrue(o.needs_review)

    def test_deleted_mark_is_flagged_never_cancelled(self):
        o = self._pushed()
        reconcile.reconcile_order(o, self._reader([(0, 1)]))
        o.refresh_from_db()
        self.assertEqual(o.status, SoftechSalesOrder.STATUS_PUSHED)
        self.assertTrue(o.needs_review)
        self.assertEqual(o.review_reason, 'pending_deleted_at_cashier')

    def test_legacy_fallback_is_limited_to_the_push_date(self):
        o = self._pushed()
        reconcile.reconcile_order(o, self._reader([], legacy=[(470600,)]))
        o.refresh_from_db()
        self.assertEqual(o.status, SoftechSalesOrder.STATUS_SETTLED)
        legacy_sql, legacy_params = [(s, p) for s, p in self.conn.log if 'FROM branchesales' in s][0]
        self.assertIn('docdate >= convert(datetime, ?)', legacy_sql)
        self.assertEqual(legacy_params[-1], '20261215')

    @override_settings(SYBASE_HOST='hq.test', SYBASE_PORT=5000)
    def test_run_reconcile_uses_the_effective_host(self):
        o = self._pushed()                                              # make_branch(): no own db_host
        self.assertFalse(o.branch.db_host)
        conn = FakeConn(lambda sql, params: [(1,)] if 'FROM stktransm5' in sql else [])
        with mock.patch('config.sybase.get_branch_connection', return_value=conn) as connect:
            summary = reconcile.run_reconcile()
        self.assertEqual(connect.call_args[0][0], 'hq.test')
        self.assertEqual(summary['still_pending'], 1)


# ── POS-7 ───────────────────────────────────────────────────────────────────────────────────────
class PartialReturnLooseUnitsTests(TestCase):

    def _line(self, **kw):
        d = {'itemcode': 'A', 'transqty': 2.3, 'pharmacydiscp': 3.0, 'packqty': 10.0}
        d.update(kw)
        return d

    def test_consistent_copy_passes_with_switch_off(self):
        d = self._line(pharmacydiscp=5.0)
        writer._partial_loose_units(d, 1.5)                             # 1.5 of 10 → 5 loose units
        self.assertEqual(d['pharmacydiscp'], 5.0)

    def test_inconsistent_copy_refused_with_switch_off(self):
        with self.assertRaises(ValueError):
            writer._partial_loose_units(self._line(), 0.5)              # 0.5 → 5, sale copied 3

    @override_settings(POS_RETURN_LOOSE_UNITS_ENABLED=True)
    def test_recomputed_with_switch_on(self):
        d = self._line()
        writer._partial_loose_units(d, 0.5)
        self.assertEqual(d['pharmacydiscp'], 5.0)

    @override_settings(POS_RETURN_LOOSE_UNITS_ENABLED=True)
    def test_unknown_packqty_refused(self):
        with self.assertRaises(ValueError):
            writer._partial_loose_units(self._line(packqty=None), 0.5)

    @override_settings(POS_RETURN_LOOSE_UNITS_ENABLED=True)
    def test_build_return_writes_the_recomputed_units(self):
        o = _order(channel='delivery', doc_kind='return', return_of_invoice=7046, cust_branch_code='1500')
        fake = [{'itemcode': 'A', 'dblitemflag': 1, 'transqty': 2.3, 'transprice_total': 230.0,
                 'itemsaleprice': 100.0, 'custdiscp': 0, 'vf4': None, 's_doccode': '000', 'pharmacydiscp': 3.0,
                 'packqty': 10.0, 'returnable': 2.3, 'blocked': False, 'returned_prev': 0,
                 'is_reservation': False}]
        with mock.patch.object(writer, 'read_finalized_sale', return_value=('2026-09-05 00:00:00', fake, [])), \
             mock.patch.object(writer, 'read_return_full_only', return_value=False):
            writer.build_return_from_sale(o, selection=[{'dblitemflag': 1, 'qty': 0.5}])
        self.assertEqual(o.lines.get().source_raw['pharmacydiscp'], 5.0)


# ── POS-8 ───────────────────────────────────────────────────────────────────────────────────────
class AccountCodeRequiredTests(TestCase):

    def _o(self, channel, pay_type, **kw):
        o = _order(channel=channel, softech_pic='130HD9668', doc_value=Decimal('10'),
                   source_companies_raw={'patientno': '1'}, **kw)
        _line(o, qty='1')
        SoftechSalesOrderPayment.objects.create(order=o, pay_type=pay_type, amount=Decimal('10'))
        return o

    # switch OFF (default): never a new block — a logged, non-blocking warning
    def test_switch_off_warns_without_refusing(self):
        o = self._o('employee', 'credit')
        with self.assertLogs('elrezeiky.pos_orders', level='WARNING'):
            try:
                validate_order(o, for_push=True)
            except ValidationError as e:
                self.assertNotIn('cust_branch_code', e.detail)
        self.assertEqual(len(o._push_warnings), 1)

    def test_switch_off_credit_on_any_channel_warns(self):
        o = self._o('vip', 'credit')
        try:
            validate_order(o, for_push=True)
        except ValidationError as e:
            self.assertNotIn('cust_branch_code', e.detail)
        self.assertTrue(getattr(o, '_push_warnings', None))

    # switch ON: refused in the validator
    @override_settings(POS_REQUIRE_CUST_BRANCH_ENABLED=True)
    def test_named_account_without_code_refused(self):
        with self.assertRaises(ValidationError) as cm:
            validate_order(self._o('employee', 'credit'), for_push=True)
        self.assertIn('cust_branch_code', cm.exception.detail)

    @override_settings(POS_REQUIRE_CUST_BRANCH_ENABLED=True)
    def test_credit_tender_without_code_refused_on_any_channel(self):
        with self.assertRaises(ValidationError) as cm:
            validate_order(self._o('vip', 'credit'), for_push=True)
        self.assertIn('cust_branch_code', cm.exception.detail)

    @override_settings(POS_REQUIRE_CUST_BRANCH_ENABLED=True)
    def test_with_code_passes(self):
        o = self._o('employee', 'credit', cust_branch_code='4233')
        try:
            validate_order(o, for_push=True)
        except ValidationError as e:
            self.assertNotIn('cust_branch_code', e.detail)
        self.assertFalse(getattr(o, '_push_warnings', None))

    @override_settings(POS_REQUIRE_CUST_BRANCH_ENABLED=True)
    def test_cash_walk_in_needs_no_code(self):
        o = self._o('cash', 'cash')
        try:
            validate_order(o, for_push=True)
        except ValidationError as e:
            self.assertNotIn('cust_branch_code', e.detail)
        self.assertFalse(getattr(o, '_push_warnings', None))

    @override_settings(POS_REQUIRE_CUST_BRANCH_ENABLED=True)
    def test_preview_is_not_blocked(self):
        try:
            validate_order(self._o('employee', 'credit'))                 # dry-run validation
        except ValidationError as e:
            self.assertNotIn('cust_branch_code', e.detail)

    # switch ON: refused inside push_order too (flush job / command / replacement legs), before any write
    @override_settings(POS_REQUIRE_CUST_BRANCH_ENABLED=True, POS_WRITER_ENABLED=True)
    def test_push_order_refuses_before_the_claim(self):
        o = self._o('employee', 'credit', status=SoftechSalesOrder.STATUS_READY)   # priced already
        with mock.patch('apps.pos_orders.stock.check_item_restrictions', return_value=[]), \
             mock.patch('config.sybase.get_branch_connection') as gbc:
            res = writer.push_order(o, dry_run=False, live=True)
        gbc.assert_not_called()
        self.assertFalse(res['wrote_to_softech'])
        self.assertEqual(res['account_errors'][0]['field'], 'cust_branch_code')
        o.refresh_from_db()
        self.assertEqual(o.status, SoftechSalesOrder.STATUS_PUSH_FAILED)

    @override_settings(POS_WRITER_ENABLED=True)
    def test_push_order_switch_off_does_not_refuse(self):
        o = self._o('employee', 'credit', status=SoftechSalesOrder.STATUS_READY)   # priced already
        with mock.patch('apps.pos_orders.stock.check_item_restrictions', return_value=[]), \
             mock.patch('apps.pos_orders.stock.enabled', return_value=False), \
             self.assertLogs('elrezeiky.pos_orders', level='WARNING'):
            try:
                res = writer.push_order(o, dry_run=False, live=True)
            except ValueError:                 # stops later (no db_host) — past the account guard
                res = {}
        self.assertNotIn('account_errors', res)

    # data flow (review C-1/I-1): the POS screen sends the entity personcode as cust_branch_code
    def _screen_create(self, username, **extra):
        br = make_branch()
        _, _, client = make_user(username, role='admin', branch=br, access_all=True)
        # the body usePosOrder._createPayload sends for a claim channel with an إسم العميل entity
        body = {'client_token': None, 'branch': br.pk, 'channel': 'employee', 'doc_kind': 'sale',
                'customer': None, 'softech_pic': '130HD9668', 'customer_name': 'شركة',
                'screen_account_code': '4233', 'doc_date': None, 'change_discount': 0,
                'payment_method': 'credit', 'alt_price': False, 'sell_at_cost': False,
                'print_receipt': True, 'items_reservation': False, 'notes': '',
                'claim': {'patientname': 'مريض', 'patientno': '1'},
                'lines': [{'softech_itemcode': '404', 'item_name': '404', 'qty': 1, 'item_sale_price': 10,
                           'cust_discp': 0, 'sale_tax_pct': 0, 'item_expiry': None, 'barcode': '',
                           'bonus_qty': 0, 'pkg_price': 0, 'batchno': '', 'is_reservation': False}]}
        body.update(extra)
        r = client.post('/api/pos-orders/', body, format='json')
        self.assertIn(r.status_code, (200, 201), getattr(r, 'data', r))
        return SoftechSalesOrder.objects.get(pk=r.data['id'])

    def test_screen_account_code_ignored_while_switch_off(self):
        # fix round 2 (N-1): OFF = checkout exactly as before Task 3 — the sent code is not stored
        o = self._screen_create('pos8_screen_off')
        self.assertEqual(o.cust_branch_code or '', '')

    def test_explicit_cust_branch_code_kept_while_switch_off(self):
        # existing callers (replacement flow …) send cust_branch_code itself — handled exactly as on main
        o = self._screen_create('pos8_explicit_off', screen_account_code='', cust_branch_code='4479')
        self.assertEqual(o.cust_branch_code, '4479')

    @override_settings(POS_REQUIRE_CUST_BRANCH_ENABLED=True)
    def test_screen_code_never_overrides_an_explicit_code(self):
        o = self._screen_create('pos8_explicit_on', cust_branch_code='4479')
        self.assertEqual(o.cust_branch_code, '4479')

    @override_settings(POS_REQUIRE_CUST_BRANCH_ENABLED=True)
    def test_order_built_like_the_pos_screen_carries_the_account(self):
        o = self._screen_create('pos8_screen')
        self.assertEqual(o.cust_branch_code, '4233')
        SoftechSalesOrderPayment.objects.create(order=o, pay_type='credit', amount=o.doc_value)
        try:
            validate_order(o, for_push=True)
        except ValidationError as e:
            self.assertNotIn('cust_branch_code', e.detail)
        self.assertEqual(writer._header_row(o, 1, '2050')['cust_branch_code'], '4233')

    def _return_from_sale(self):
        o = _order(channel='employee', doc_kind='return', return_of_invoice=7046)
        fake = [{'itemcode': 'A', 'dblitemflag': 1, 'transqty': 1.0, 'transprice_total': 100.0,
                 'itemsaleprice': 100.0, 'custdiscp': 0, 'vf4': None, 's_doccode': '000', 'pharmacydiscp': 0,
                 'packqty': 1.0, 'returnable': 1.0, 'blocked': False, 'returned_prev': 0,
                 'is_reservation': False, 'sale_cust_branch_code': '4478'}]
        with mock.patch.object(writer, 'read_finalized_sale',
                               return_value=('2026-09-05 00:00:00', fake, [{'paymenttype': '10',
                                                                          'paymentvalue': 100.0}])), \
             mock.patch.object(writer, 'read_return_full_only', return_value=False):
            writer.build_return_from_sale(o)
        o.refresh_from_db()
        return o

    def test_credit_return_keeps_no_account_while_switch_off(self):
        # fix round 2 (N-1): OFF = the return is built exactly as before Task 3
        self.assertEqual(self._return_from_sale().cust_branch_code or '', '')

    @override_settings(POS_REQUIRE_CUST_BRANCH_ENABLED=True)
    def test_credit_return_carries_the_sale_account(self):
        o = self._return_from_sale()
        self.assertEqual(o.cust_branch_code, '4478')
        self.assertEqual(writer._header_row(o, 1, '2050')['cust_branch_code'], '4478')

    def test_read_finalized_sale_hands_on_the_account(self):
        br = make_branch()
        br.db_host = 'hq.test'
        br.save()

        def answer(sql, params):
            if sql.startswith('SELECT docdate, cust_branch_code FROM stktransm'):
                return [('2026-09-05 00:00:00', ' 4478 ')]
            if 'FROM stktrans WHERE' in sql and "doccode='115'" in sql:
                return [tuple(None for _ in writer._SALE_LINE_COLS)]
            return []
        conn = FakeConn(answer)
        with mock.patch('config.sybase.get_branch_connection', return_value=conn), \
             mock.patch.object(type(br), 'effective_db_host', new_callable=mock.PropertyMock,
                               return_value='hq.test'):
            try:
                _, lines, _ = writer.read_finalized_sale(br, br.softech_branch_id, 7046)
            except Exception as e:                              # pragma: no cover - surfaced below
                self.fail(f'read_finalized_sale raised {e!r}')
        self.assertEqual(lines[0]['sale_cust_branch_code'], '4478')


# ── POS-10 ──────────────────────────────────────────────────────────────────────────────────────
class OnePlaceholderTests(TestCase):

    def test_each_placeholder_keeps_its_observed_native_value(self):
        # Fix round 1 (I-2): doc 80 keeps its observed 2012-12-11; the pending slice keeps 2012-12-12.
        # Unifying them waits for a native capture.
        from apps.pos_orders import reservation
        self.assertEqual(reservation.PLACEHOLDER_EXPIRY, '2012-12-11')
        self.assertEqual(writer.RESERVATION_PLACEHOLDER_DATE, '2012-12-12')
        self.assertTrue(writer.RESERVATION_PLACEHOLDER_EXPIRY.startswith(writer.RESERVATION_PLACEHOLDER_DATE))
