"""
apps/tests/test_t6_read_accuracy.py

SOFTECH logic audit, Task 6 (read accuracy): RD-1, RD-5, RD-6, RD-7, RD-9, RD-10, RD-13, RD-14, FRD-14.
(FRD-15 is in test_tax_invoicing.py.) No SOFTECH: fakes only.
"""
import datetime as dt
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from apps.tests.factories import make_branch, make_branch2

D = Decimal


class ArrivalDoccodesTests(SimpleTestCase):
    def test_15_and_40_are_arrivals_and_nothing_else_was_added(self):
        from apps.batches.expiry_audit import ARRIVAL_DOCCODES
        self.assertEqual(set(ARRIVAL_DOCCODES), {'10', '15', '25', '30', '40', '50'})


class NetExpiryRowsTests(SimpleTestCase):
    def rows(self, *r):
        return list(r)

    def test_negative_row_comes_off_the_earliest_expiry(self):
        from apps.batches.stock_expiry import net_expiry_rows
        e1, e2, e3 = dt.date(2027, 1, 1), dt.date(2027, 6, 1), dt.date(2026, 12, 1)
        out = net_expiry_rows([('I', e1, D(5), '101', 'a', 'n', '10', None),
                               ('I', e2, D(5), '101', 'b', 'n', '10', None),
                               ('I', e3, D(-3), '101', '', 'n', '0', None)])
        got = {r[1]: r[2] for r in out}
        self.assertEqual(got, {e1: D(2), e2: D(5)})          # 3 taken off the earliest (e1; e3 is the debt row)
        self.assertTrue(all(not r[6] for r in out))

    def test_capped_at_stkbal_nowqty_keeping_the_earliest(self):
        from apps.batches.stock_expiry import net_expiry_rows
        e1, e2 = dt.date(2027, 1, 1), dt.date(2027, 6, 1)
        out = net_expiry_rows([('I', e1, D(5), '101', '', 'n', '10', D(6)),
                               ('I', e2, D(5), '101', '', 'n', '10', D(6))])
        self.assertEqual({r[1]: r[2] for r in out}, {e1: D(5), e2: D(1)})

    def test_negative_balance_caps_everything_to_zero(self):
        from apps.batches.stock_expiry import net_expiry_rows
        out = net_expiry_rows([('I', dt.date(2027, 1, 1), D(5), '101', '', 'n', '10', D(-2))])
        self.assertEqual(out, [])

    def test_placeholder_doccode_50_is_untracked_and_not_netted(self):
        from apps.batches.stock_expiry import net_expiry_rows
        out = net_expiry_rows([('I', dt.date(2020, 1, 1), D(4), '101', '', 'n', '50', D(4)),
                               ('I', dt.date(2027, 1, 1), D(2), '101', '', 'n', '10', D(2))])
        by = {r[1]: r for r in out}
        self.assertTrue(by[dt.date(2020, 1, 1)][6])
        self.assertFalse(by[dt.date(2027, 1, 1)][6])
        self.assertEqual(by[dt.date(2027, 1, 1)][2], D(2))


class StockExpirySyncTests(TestCase):
    def test_sync_stores_untracked_flag_and_default_manager_hides_it(self):
        from apps.batches import stock_expiry
        from apps.batches.models import StockExpiryBalance
        make_branch('HQ', '100')
        exp = dt.datetime.now() + dt.timedelta(days=10)

        class Cur:
            def execute(self, *a, **k):
                pass

            def fetchall(self):
                return [('I1', exp, 5, '101', 'L', 'x', '10', 5),
                        ('I2', dt.datetime(2020, 1, 1), 3, '101', '', 'y', '50', 3),
                        ('I3', exp, -2, '101', '', 'z', '0', 0)]

        class Conn:
            def cursor(self):
                return Cur()

            def close(self):
                pass

        with mock.patch.object(stock_expiry, '_node_conn', return_value=Conn()):
            stock_expiry.sync_stock_expiry_all(only_branch='100')
        self.assertEqual(set(StockExpiryBalance.objects.values_list('item_code', flat=True)), {'I1'})
        self.assertEqual(StockExpiryBalance.all_rows.filter(is_untracked=True).count(), 1)
        # a second sync replaces, never duplicates (placeholders included)
        with mock.patch.object(stock_expiry, '_node_conn', return_value=Conn()):
            stock_expiry.sync_stock_expiry_all(only_branch='100')
        self.assertEqual(StockExpiryBalance.all_rows.count(), 2)


class PartialReceiptTests(TestCase):
    """RD-6: one 125 received by two 25 documents."""

    def test_remaining_is_125_minus_sum_of_matched_25(self):
        from apps.transits.management.commands.sync_in_transit import Command
        from apps.transits.models import InTransitTransfer
        from apps.tests.test_transits_sync import FakeConn, _hdr, _line
        make_branch('HQ', '100')
        make_branch2('Giza', '140')
        today = dt.date.today()
        conn = FakeConn()
        conn.headers = [_hdr(900500, '100', '140', date=today - dt.timedelta(days=3))]
        conn.lines[(900500, '100', '125')] = [_line('IT001', 10, 700)]
        conn.receipts[('140', '100', 900500)] = [(601, today - dt.timedelta(days=2)), (602, today)]
        conn.lines[(601, '140', '25')] = [_line('IT001', 4, 280)]
        conn.lines[(602, '140', '25')] = [_line('IT001', 3, 210)]
        Command()._sync(conn, 30, '')
        t = InTransitTransfer.objects.get(erp_doc_number='900500')
        rem = t.reconciliation['remaining_items']
        self.assertEqual(len(rem), 1)
        self.assertEqual(rem[0]['received_qty'], 7.0)
        self.assertEqual(rem[0]['remaining_qty'], 3.0)
        self.assertEqual(t.reconciliation['remaining_qty'], 3.0)
        self.assertEqual(t.erp_receipt_doc_number, '602')       # latest receipt

    def test_split_receipts_that_add_up_leave_nothing_remaining(self):
        from apps.transits.management.commands.sync_in_transit import Command
        from apps.transits.models import InTransitTransfer
        from apps.tests.test_transits_sync import FakeConn, _hdr, _line
        make_branch('HQ', '100')
        make_branch2('Giza', '140')
        today = dt.date.today()
        conn = FakeConn()
        conn.headers = [_hdr(900501, '100', '140', date=today - dt.timedelta(days=3))]
        conn.lines[(900501, '100', '125')] = [_line('IT001', 10, 700)]
        conn.receipts[('140', '100', 900501)] = [(611, today), (612, today)]
        conn.lines[(611, '140', '25')] = [_line('IT001', 6, 420)]
        conn.lines[(612, '140', '25')] = [_line('IT001', 4, 280)]
        Command()._sync(conn, 30, '')
        t = InTransitTransfer.objects.get(erp_doc_number='900501')
        self.assertEqual(t.transit_status, 'received')
        self.assertEqual(t.reconciliation['remaining_items'], [])


class WideResyncTests(TestCase):
    """RD-7: the weekly wide window removes invoices SOFTECH no longer has."""

    def setUp(self):
        from apps.customers.models import PurchaseHistory
        from apps.tests.factories import make_customer
        self.branch = make_branch('B', '140')
        self.cust = make_customer()
        self.make = lambda n, days_ago=5: PurchaseHistory.objects.create(
            customer=self.cust, branch=self.branch, doc_code='115', total_amount=D('10'),
            softech_invoice_id=f'140-115-{n}-X', invoice_date=timezone.now() - dt.timedelta(days=days_ago))

    def window(self):
        t = timezone.localdate()
        return t - dt.timedelta(days=45), t + dt.timedelta(days=1)

    def test_deleted_invoice_is_removed_others_kept(self):
        from apps.customers.models import PurchaseHistory
        from apps.sync.tasks import prune_deleted_invoices
        keep = [self.make(i) for i in range(10)]
        gone = self.make(99)
        old = self.make(100, days_ago=200)                      # outside the window: untouched
        start, end = self.window()
        n = prune_deleted_invoices({p.softech_invoice_id for p in keep}, start, end)
        self.assertEqual(n, 1)
        self.assertFalse(PurchaseHistory.objects.filter(pk=gone.pk).exists())
        self.assertTrue(PurchaseHistory.objects.filter(pk=old.pk).exists())
        self.assertEqual(PurchaseHistory.objects.count(), 11)

    def test_empty_read_deletes_nothing(self):
        from apps.customers.models import PurchaseHistory
        from apps.sync.tasks import prune_deleted_invoices
        self.make(1)
        start, end = self.window()
        self.assertEqual(prune_deleted_invoices(set(), start, end), 0)
        self.assertEqual(PurchaseHistory.objects.count(), 1)

    def test_partial_looking_read_is_refused(self):
        from apps.customers.models import PurchaseHistory
        from apps.sync.tasks import prune_deleted_invoices
        rows = [self.make(i) for i in range(10)]
        start, end = self.window()
        # SOFTECH "returned" only 5 of 10 -> would remove 50% -> refused
        self.assertEqual(prune_deleted_invoices({p.softech_invoice_id for p in rows[:5]}, start, end), 0)
        self.assertEqual(PurchaseHistory.objects.count(), 10)

    def test_jobs_are_registered_weekly(self):
        import inspect
        from apps.sync import tasks
        src = inspect.getsource(tasks)
        self.assertIn("id='sales_history_resync_weekly'", src)
        self.assertIn("id='stock_ledger_resync_weekly'", src)
        self.assertEqual(tasks.WIDE_RESYNC_DAYS, 45)


class DemandStockTests(TestCase):
    """RD-9 + RD-10 in the demand engine's live stock read."""

    def test_signed_sum_then_clamp_and_unsellable_branches_skipped(self):
        from apps.branches.models import Branch
        from apps.purchasing.engine import DemandEngine
        from apps.purchasing.queries import QUERY_STKBAL
        self.assertNotIn('nowqty    >', QUERY_STKBAL)
        self.assertNotIn('nowqty >', ' '.join(QUERY_STKBAL.split()))
        self.assertIn("NOT (sb.branchcode = '100' AND sb.storecode = '110')", QUERY_STKBAL)
        a = make_branch('A', '140')
        pending = make_branch2('P', '150')
        Branch.objects.filter(pk=pending.pk).update(kind='pending')
        eng = DemandEngine.__new__(DemandEngine)
        eng._item_map = {'I1': (1, 1.0), 'I2': (2, 1.0)}
        eng._branch_map = {'140': a.id, '150': pending.id}

        class Cur:
            def execute(self, *x, **k):
                pass

            def fetchall(self):
                return [('I1', '140', 7), ('I2', '140', -3), ('I1', '150', 9)]

        class Conn:
            def cursor(self):
                return Cur()

            def close(self):
                pass

        with mock.patch('config.sybase.get_sybase_connection', return_value=Conn()):
            m = eng._fetch_stkbal()
        self.assertEqual(m, {(1, a.id): 7.0, (2, a.id): 0.0})


class LedgerOrderTests(TestCase):
    """RD-13 / RD-14."""

    def test_ledger_mirror_carries_dblitemflag(self):
        from apps.stock_audit.ledger import COLUMNS, row_to_line
        self.assertIn('dblitemflag', COLUMNS)
        base = {c: None for c in COLUMNS}
        base.update(branchcode='160', doccode='115', docnumber=1.0, docdate=dt.datetime(2026, 10, 1),
                    itemcode='A', dblitemflag=3.0)
        self.assertEqual(row_to_line(tuple(base[c] for c in COLUMNS), {}).dblitemflag, 3)

    def test_equal_trans_time_lines_chain_in_dblitemflag_order(self):
        from apps.stock_audit import newqty_check
        from apps.stock_audit.models import StockLedgerLine
        t = timezone.make_aware(dt.datetime(2026, 10, 2, 10, 0))
        mk = lambda flag, tq, nq, no: StockLedgerLine.objects.create(      # noqa: E731
            branchcode='160', doccode='115', docnumber=no, docdate=dt.date(2026, 10, 2), trans_time=t,
            storecode='160', itemcode='A', transqty=D(tq), newqty=D(nq), dblitemflag=flag)
        mk(0, '1', '9', 5)       # 10 -> 9  (first posted, but the higher docnumber id sorts it last without the flag)
        mk(1, '2', '7', 4)       # 9 -> 7
        lines = newqty_check.load_lines('160', dt.date(2026, 10, 1))
        self.assertEqual([r['newqty'] for r in lines], [D('9'), D('7')])
        self.assertEqual(newqty_check.chain_check(lines)['consistent'], 1)

    def test_bonusqty_on_a_125_line_is_not_part_of_the_movement(self):
        from apps.stock_audit import newqty_check
        base = dict(storecode='100', itemcode='A', item__name='n', docdate=dt.date(2026, 10, 1), trans_time=None)
        lines = [dict(base, id=1, doccode='10', docnumber=1, transqty=D(10), bonusqty=D(0), newqty=D(10)),
                 # 125 out 4 with bonusqty 4 (the receiver's booked qty): 10 - 4 = 6
                 dict(base, id=2, doccode='125', docnumber=2, transqty=D(4), bonusqty=D(4), newqty=D(6))]
        res = newqty_check.chain_check(lines)
        self.assertEqual(res['by_doccode']['125'], {'out': 1})


class CrmStatus80Tests(TestCase):
    """FRD-14: SOFTECH never moves an order off status 80."""

    def setUp(self):
        from apps.delivery.models import DeliveryOrder
        self.branch = make_branch('B', '140')
        self.order = DeliveryOrder.objects.create(
            branch=self.branch, customer_name='c', status=DeliveryOrder.STATUS_PREPARING,
            softech_crm_branch='100', softech_crm_order_no=77)

    def _apply(self, status):
        from apps.delivery.management.commands.sync_crm_orders import _apply_branch_status_updates

        class Cur:
            def execute(self, *a, **k):
                pass

            def fetchall(self):
                return [('100', 77, '140', status, 'u', dt.datetime(2026, 12, 1))]

        return _apply_branch_status_updates(Cur(), 15, {})

    def test_80_is_recorded_keeps_status_and_later_90_100_do_not_apply(self):
        self._apply(80)
        self.order.refresh_from_db()
        self.assertEqual(self.order.softech_order_status, 80)
        self.assertEqual(self.order.status, 'preparing')
        self._apply(90)
        self._apply(100)
        self.order.refresh_from_db()
        self.assertEqual(self.order.softech_order_status, 80)
        self.assertEqual(self.order.status, 'preparing')

    def test_other_statuses_still_apply(self):
        self._apply(50)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, 'out_for_delivery')


class WideResyncFixRound1Tests(TestCase):
    """Fix round 1: seen at grouping time, per-branch guard."""

    def _conn(self, rows):
        class Cur:
            def execute(self, *a, **k):
                pass

            def fetchall(self):
                return rows

        class Conn:
            def cursor(self):
                return Cur()
        return Conn()

    def test_invoice_softech_returns_but_sync_skips_is_seen_not_deleted(self):
        from apps.customers.models import PurchaseHistory
        from apps.sync.tasks import prune_deleted_invoices, sync_sales
        from apps.sync.models import SyncRun
        from apps.tests.factories import make_customer
        b = make_branch('B', '140')
        PurchaseHistory.objects.create(customer=make_customer(), branch=b, doc_code='115', total_amount=D('1'),
                                       softech_invoice_id='140-115-5-20261210',
                                       invoice_date=timezone.now() - dt.timedelta(days=2))
        # branch 999 is unknown locally -> the row is skipped by sync_sales, but SOFTECH returned it
        row = ('P1', '999', '115', 5.0, dt.datetime(2026, 12, 10), 'I', 1, 1, 1, '1', 'u', '', '', '', '', 0, None)
        row2 = ('P1', '140', '115', 5.0, dt.datetime(2026, 12, 10), 'I', 1, 1, 1, '1', 'u', '', '', '', '', 0, None)
        seen = set()
        run = SyncRun.objects.create(status='running')
        with mock.patch('apps.customers.account_link.CustomerLinker') as L:
            L.return_value.resolve.return_value = None        # customer no longer resolves
            sync_sales(self._conn([row, row2]), run, query='x', seen_ids=seen)
        self.assertIn('140-115-5-20261210', seen)
        self.assertIn('999-115-5-20261210', seen)
        t = timezone.localdate()
        self.assertEqual(prune_deleted_invoices(seen, t - dt.timedelta(days=45), t + dt.timedelta(days=1)), 0)
        self.assertEqual(PurchaseHistory.objects.count(), 1)

    def _mk(self, branch, n, cust):
        from apps.customers.models import PurchaseHistory
        return PurchaseHistory.objects.create(
            customer=cust, branch=branch, doc_code='115', total_amount=D('1'),
            softech_invoice_id=f'{branch.softech_branch_id}-115-{n}-X',
            invoice_date=timezone.now() - dt.timedelta(days=3))

    def test_per_branch_guard_and_branch_missing_from_read(self):
        from apps.customers.models import PurchaseHistory
        from apps.sync.tasks import prune_deleted_invoices
        from apps.tests.factories import make_customer
        a, b, c = make_branch('A', '140'), make_branch2('B', '150'), make_branch('C', '160')
        cust = make_customer()
        rows_a = [self._mk(a, i, cust) for i in range(100)]
        rows_b = [self._mk(b, i, cust) for i in range(10)]
        [self._mk(c, i, cust) for i in range(10)]
        seen = {r.softech_invoice_id for r in rows_a[:-1]}          # a: 1 of 100 gone (ok)
        seen |= {r.softech_invoice_id for r in rows_b[:5]}          # b: 5 of 10 gone (refused, but global 5/120 small)
        # c: nothing in the read at all (never pruned)
        t = timezone.localdate()
        n = prune_deleted_invoices(seen, t - dt.timedelta(days=45), t + dt.timedelta(days=1))
        self.assertEqual(n, 1)
        self.assertEqual(PurchaseHistory.objects.filter(branch=a).count(), 99)
        self.assertEqual(PurchaseHistory.objects.filter(branch=b).count(), 10)
        self.assertEqual(PurchaseHistory.objects.filter(branch=c).count(), 10)


class WideResyncSwitchTests(TestCase):
    """Final review I-4: the weekly wide re-sync (it deletes mirror invoices) is behind
    SALES_WIDE_RESYNC_ENABLED, default off: the scheduled job then only logs."""

    def test_default_is_off(self):
        from django.conf import settings
        self.assertFalse(settings.SALES_WIDE_RESYNC_ENABLED)

    def test_off_is_a_logged_no_op(self):
        from apps.sync import tasks
        from apps.sync.models import SyncRun
        with self.settings(SALES_WIDE_RESYNC_ENABLED=False), \
                mock.patch.object(tasks, 'get_sybase_connection') as conn, \
                mock.patch.object(tasks, 'prune_deleted_invoices') as prune, \
                self.assertLogs('elrezeiky.sync', level='INFO') as logs:
            tasks._run_sales_history_wide_resync()
        conn.assert_not_called()
        prune.assert_not_called()
        self.assertFalse(SyncRun.objects.filter(lane='wide_resync').exists())
        self.assertTrue(any('SALES_WIDE_RESYNC_ENABLED is off' in m for m in logs.output))

    def test_on_reads_and_prunes(self):
        from apps.sync import tasks
        from apps.sync.models import SyncRun
        with self.settings(SALES_WIDE_RESYNC_ENABLED=True), \
                mock.patch.object(tasks, 'get_sybase_connection') as conn, \
                mock.patch.object(tasks, 'sync_sales', return_value=3) as sync, \
                mock.patch.object(tasks, 'prune_deleted_invoices', return_value=0) as prune:
            tasks._run_sales_history_wide_resync()
        conn.assert_called_once()
        sync.assert_called_once()
        prune.assert_called_once()
        self.assertEqual(SyncRun.objects.get(lane='wide_resync').status, 'success')
