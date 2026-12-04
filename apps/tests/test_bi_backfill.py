"""Owner BI — night back-fill of finance snapshots (S1 Task 3) and the unknown-branch fix.

SOFTECH is never touched: the engine's reads (`get_monthly_branch_snapshot`, the dailyexpenses query)
are patched and a dummy connection object is passed so no Sybase connection is opened."""
from datetime import date, datetime
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from apps.bi import backfill
from apps.bi.models import BackfillMonth
from apps.branches.models import Branch
from apps.config.models import SystemSetting
from apps.config.services import invalidate_setting
from apps.finance.engine.sync_engine import FinanceSyncEngine
from apps.finance.models import FinancialSnapshot

from .factories import make_branch

SNAP = 'apps.finance.engine.sync_engine.get_monthly_branch_snapshot'
EXPENSES = 'apps.finance.queries.sybase_accounting.get_dailyexpenses_with_master_by_month'
CONN = object()   # never used: every SOFTECH read is patched


def _row(code, sales_net, purchases_net='0'):
    return {'branchcode': code, 'total_sales_gross': sales_net, 'total_sales_net': sales_net,
            'total_sales_returns': '0', 'total_purchases_gross': purchases_net,
            'total_purchases_net': purchases_net, 'total_purchase_returns': '0', 'total_tax': '0'}


def _engine(**kw):
    return FinanceSyncEngine(2020, 1, skip_coa=True, skip_journal=True, skip_inventory=True,
                             skip_expenses=True, skip_treasury=True, sybase_conn=CONN, **kw)


class UnknownBranchEngineTests(TestCase):

    def setUp(self):
        self.known = make_branch(softech_id='160')

    def test_unknown_branch_not_written_to_company_row(self):
        rows = [_row('160', '1000'), _row('999', '50')]
        with mock.patch(SNAP, return_value=rows):
            engine = _engine()
            engine.run()
        company = FinancialSnapshot.objects.get(period__year=2020, period__month=1, branch=None)
        # the company total is every SOFTECH row — not overwritten by branch 999's 50
        self.assertEqual(company.net_revenue, Decimal('1050'))
        self.assertEqual(FinancialSnapshot.objects.get(branch=self.known).net_revenue, Decimal('1000'))
        self.assertEqual(FinancialSnapshot.objects.count(), 2)
        self.assertFalse(Branch.objects.filter(softech_branch_id='999').exists())
        self.assertEqual(engine.skipped_branch_codes, ['999'])
        self.assertEqual(engine.branch_snapshots_written, 1)

    def test_unknown_branch_created_closed_when_flag_on(self):
        rows = [_row('160', '1000'), _row('999', '50')]
        with mock.patch(SNAP, return_value=rows):
            engine = _engine(create_missing_branches=True)
            engine.run()
        b = Branch.objects.get(softech_branch_id='999')
        self.assertEqual(b.kind, Branch.KIND_CLOSED)
        self.assertFalse(b.is_active)
        self.assertEqual(b.name, 'فرع 999')
        self.assertEqual(b.name_ar, 'فرع 999')
        self.assertEqual(FinancialSnapshot.objects.get(branch=b).net_revenue, Decimal('50'))
        self.assertEqual(
            FinancialSnapshot.objects.get(period__year=2020, period__month=1, branch=None).net_revenue,
            Decimal('1050'))
        self.assertEqual(engine.created_branch_codes, ['999'])
        self.assertEqual(engine.branch_snapshots_written, 2)


@mock.patch(EXPENSES, return_value=[])
class RunMonthTests(TestCase):

    def setUp(self):
        make_branch(softech_id='160')

    def test_run_month_no_rows_marks_no_source(self, _exp):
        with mock.patch(SNAP, return_value=[]):
            bm = backfill.run_month(2020, 1, conn=CONN)
        self.assertEqual(bm.status, 'no_source')
        self.assertEqual(bm.rows, 0)
        self.assertIsNotNone(bm.ran_at)

    def test_run_month_twice_same_snapshots(self, _exp):
        rows = [_row('160', '1000', '600'), _row('777', '200', '100')]
        with mock.patch(SNAP, return_value=rows):
            first = backfill.run_month(2020, 1, conn=CONN)
            before = sorted(FinancialSnapshot.objects.values_list('branch__softech_branch_id', 'net_revenue',
                                                                  'gross_profit'),
                            key=lambda t: t[0] or '')
            second = backfill.run_month(2020, 1, conn=CONN)
            after = sorted(FinancialSnapshot.objects.values_list('branch__softech_branch_id', 'net_revenue',
                                                                 'gross_profit'),
                           key=lambda t: t[0] or '')
        self.assertEqual(first.status, 'done')
        self.assertEqual(first.rows, 2)
        self.assertEqual(second.status, 'done')
        self.assertEqual(second.rows, 2)
        self.assertEqual(before, after)
        self.assertEqual(FinancialSnapshot.objects.count(), 3)
        self.assertEqual(Branch.objects.filter(softech_branch_id='777').count(), 1)
        self.assertEqual(BackfillMonth.objects.filter(year=2020, month=1).count(), 1)

    def test_run_month_expenses_error_marks_failed_and_retried(self, exp):
        exp.return_value = [{'_error': 'x'}]
        with mock.patch(SNAP, return_value=[_row('160', '1000')]):
            bm = backfill.run_month(2020, 1, conn=CONN)
        self.assertEqual(bm.status, 'failed')
        self.assertEqual(bm.error, 'expenses did not load')
        self.assertIn((2020, 1), backfill.next_pending(date(2020, 1, 1), date(2020, 1, 1)))

    def test_run_month_writes_one_audit_row(self, _exp):
        from apps.audit.models import AuditLog
        with mock.patch(SNAP, return_value=[_row('160', '1000'), _row('777', '200')]):
            bm = backfill.run_month(2020, 1, conn=CONN)
        logs = AuditLog.objects.filter(action='bi_backfill_month')
        self.assertEqual(logs.count(), 1)
        log = logs.get()
        self.assertEqual(log.object_id, str(bm.pk))
        self.assertIsNone(log.user)
        self.assertEqual(log.extra['status'], 'done')
        self.assertEqual(log.extra['rows'], 2)
        self.assertEqual(log.extra['created_branches'], ['777'])
        self.assertEqual((log.extra['year'], log.extra['month']), (2020, 1))

    def test_run_month_failure_marks_failed_without_detail(self, _exp):
        with mock.patch(SNAP, side_effect=RuntimeError('password=hunter2 host 10.0.0.1')):
            bm = backfill.run_month(2020, 2, conn=CONN)
        self.assertEqual(bm.status, 'failed')
        self.assertNotIn('hunter2', bm.error)
        self.assertNotIn('10.0.0.1', bm.error)
        self.assertTrue(bm.error)


class NextPendingTests(TestCase):

    def test_next_pending_skips_done_and_no_source(self):
        BackfillMonth.objects.create(year=2020, month=1, status='done')
        BackfillMonth.objects.create(year=2020, month=2, status='no_source')
        BackfillMonth.objects.create(year=2020, month=3, status='failed')
        BackfillMonth.objects.create(year=2020, month=4, status='pending')
        got = backfill.next_pending(date(2019, 12, 1), date(2020, 5, 1))
        self.assertEqual(got, [(2019, 12), (2020, 3), (2020, 4), (2020, 5)])


class CommandWindowTests(TestCase):

    def setUp(self):
        invalidate_setting('bi_backfill_window')
        self.addCleanup(invalidate_setting, 'bi_backfill_window')

    def _at(self, hh, mm=0):
        return timezone.make_aware(datetime(2026, 11, 30, hh, mm))

    def test_command_refuses_outside_window(self):
        with mock.patch('apps.bi.backfill.timezone.localtime', return_value=self._at(14)), \
                mock.patch('apps.bi.backfill.run_month') as run:
            with self.assertRaises(CommandError):
                call_command('bi_backfill', '--from', '2020-01', '--to', '2020-03', stdout=StringIO())
        run.assert_not_called()

    def test_window_setting_and_force_hours(self):
        SystemSetting.objects.create(key='bi_backfill_window', label='bi', value='22:00-02:00')
        self.assertTrue(backfill.in_window(self._at(23)))
        self.assertTrue(backfill.in_window(self._at(1, 30)))
        self.assertFalse(backfill.in_window(self._at(3)))
        fake = BackfillMonth(year=2020, month=1, status='done', rows=3)
        with mock.patch('apps.bi.backfill.timezone.localtime', return_value=self._at(14)), \
                mock.patch('apps.bi.management.commands.bi_backfill.get_sybase_connection') as conn, \
                mock.patch('apps.bi.backfill.run_month', return_value=fake) as run:
            call_command('bi_backfill', '--from', '2020-01', '--to', '2020-03', '--max-months', '2',
                         '--force-hours', stdout=StringIO())
        self.assertEqual(run.call_count, 2)
        conn.assert_called_once()
        self.assertEqual([c.args for c in run.call_args_list], [(2020, 1), (2020, 2)])
        conn.return_value.close.assert_called_once()

    def test_default_window_is_one_to_six(self):
        self.assertTrue(backfill.in_window(self._at(1)))
        self.assertTrue(backfill.in_window(self._at(5, 59)))
        self.assertFalse(backfill.in_window(self._at(6)))
        self.assertFalse(backfill.in_window(self._at(0, 59)))
