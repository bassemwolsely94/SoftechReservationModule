"""
KPI board: the screen and every export are one snapshot, and every number stops at the last FULL
day of data (owner, 2026-12-14: "on 14 Dec everything is calculated through 13 Dec").

Covers the root causes found on the office data:
  • the export recomputed targets from a forecast model instead of the APPROVED SalesTargets;
  • the export paced to today's day number (14) while the screen paced to the 13th;
  • the rollup actuals included today's partial sales on both;
  • the freshness date was the UTC day, not the Cairo one.
Synthetic data only.
"""
from datetime import date, datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from io import BytesIO
from unittest import mock

import openpyxl
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from apps.branches.models import Branch
from apps.customers.models import Customer, PurchaseHistory
from apps.forecasting import kpi_board
from apps.forecasting.kpi_export import KpiLayout
from apps.forecasting.models import ChannelBucketMap, KpiActualRollup as K
from apps.incentives.models import SalesTarget
from apps.tests.factories import make_user

CUTOFF = date(2026, 6, 13)          # "today" is 14 June: the last full day is the 13th


def _aware(d, h=12):
    return timezone.make_aware(datetime(d.year, d.month, d.day, h, 0))


def _month_target(branch, metric, value, y=2026, m=6, scope='branch'):
    from calendar import monthrange
    return SalesTarget.objects.create(scope_type=scope, branch=branch, metric=metric,
                                      period_start=date(y, m, 1),
                                      period_end=date(y, m, monthrange(y, m)[1]),
                                      target_value=Decimal(str(value)))


class LastFullDayTests(TestCase):
    def _sync_at(self, when):
        from apps.sync.models import SyncLog, SyncRun
        run = SyncRun.objects.create(status='success')
        log = SyncLog.objects.create(sync_run=run, table_name='stktrans')
        SyncLog.objects.filter(pk=log.pk).update(created_at=when)

    def test_never_today_even_with_a_sync_now(self):
        now = timezone.now()
        self._sync_at(now)
        self.assertEqual(kpi_board.last_full_day(now), timezone.localdate(now) - timedelta(days=1))

    def test_sync_stopped_yesterday_keeps_the_day_before(self):
        now = timezone.now()
        self._sync_at(now - timedelta(days=1))
        self.assertEqual(kpi_board.last_full_day(now), timezone.localdate(now) - timedelta(days=2))

    def test_cairo_calendar_day_not_utc(self):
        # 22:30 UTC on 13 June is already 14 June in Cairo (UTC+2/+3) → the last full day is the 13th
        now = datetime(2026, 6, 13, 22, 30, tzinfo=dt_timezone.utc)
        self._sync_at(now)
        self.assertEqual(kpi_board.last_full_day(now), date(2026, 6, 13))

    def test_month_through(self):
        with mock.patch.object(kpi_board, 'last_full_day', return_value=CUTOFF):
            self.assertEqual(kpi_board.latest_complete_date(2026, 6), CUTOFF)
            self.assertEqual(kpi_board.latest_complete_date(2026, 5), date(2026, 5, 31))
            self.assertIsNone(kpi_board.latest_complete_date(2026, 7))


class RollupStopsAtTheCutoffTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.b = Branch.objects.create(softech_branch_id='961', code='961', name='Cut', name_ar='قطع')
        cust = Customer.objects.create(name='ق', softech_pic='PICCUT', softech_id='C-CUT')
        ChannelBucketMap.objects.create(person_type='10', channel='91', label='91', bucket='cash',
                                        subtype='', counts_customer=True, include_in_profit=True,
                                        active=True)
        for ref, d, total in [('A', date(2026, 6, 12), 100), ('B', CUTOFF, 250),
                              ('T', date(2026, 6, 14), 9999)]:          # 14th = today: partial
            PurchaseHistory.objects.create(
                customer=cust, softech_invoice_id=ref, branch=cls.b, doc_code='115',
                total_amount=Decimal(total), invoice_date=_aware(d), sales_channel='91',
                sales_person_type='10', softech_phcode=ref)

    def test_build_excludes_today_and_stamps_the_day(self):
        with mock.patch.object(kpi_board, 'last_full_day', return_value=CUTOFF):
            call_command('build_kpi_rollups', year=2026, month=6, branch=['961'], verbosity=0)
        row = K.objects.get(branch=self.b, year=2026, month=6, metric=K.M_CASH_DELIVERY)
        self.assertEqual(row.value, Decimal('350.00'))           # 12th + 13th, never the 14th
        self.assertEqual(row.data_through, CUTOFF)

    def test_month_with_no_full_day_is_skipped(self):
        with mock.patch.object(kpi_board, 'last_full_day', return_value=date(2026, 5, 31)):
            call_command('build_kpi_rollups', year=2026, month=6, branch=['961'], verbosity=0)
        self.assertFalse(K.objects.filter(branch=self.b, year=2026, month=6).exists())

    def test_refresh_marks_month_stale_when_a_new_day_completes(self):
        from apps.forecasting import rollup_refresh as RR
        with mock.patch.object(kpi_board, 'last_full_day', return_value=date(2026, 6, 12)):
            call_command('build_kpi_rollups', year=2026, month=6, branch=['961'], verbosity=0)
        now = timezone.now()            # just built: the 2-hour throttle alone would keep it fresh
        with mock.patch.object(kpi_board, 'last_full_day', return_value=CUTOFF):
            st = RR.month_status(2026, 6, now=now)
        self.assertTrue(st['stale'])
        self.assertEqual(st['data_through'], date(2026, 6, 12))


class ScreenEqualsExportTests(TestCase):
    """The /kpi-board JSON and the Excel file hold the same numbers, cell for cell."""

    @classmethod
    def setUpTestData(cls):
        cls.a = Branch.objects.create(softech_branch_id='962', code='962', name='A', name_ar='أ',
                                      display_order=2)
        cls.b = Branch.objects.create(softech_branch_id='963', code='963', name='B', name_ar='ب',
                                      display_order=1)
        figures = {cls.a: {K.M_CASH_DELIVERY: '412345.67', K.M_CASH: '400000', K.M_DELIVERY: '10000',
                           K.M_REGULAR: '2000', K.M_CREDIT: '55555.55', K.M_GROSS_PROFIT: '98765.43',
                           K.M_CUSTOMERS: '1234', K.M_BEAUTY: '22222.22'},
                   cls.b: {K.M_CASH_DELIVERY: '300000', K.M_CASH: '290000', K.M_DELIVERY: '9000',
                           K.M_REGULAR: '1000', K.M_CREDIT: '40000', K.M_GROSS_PROFIT: '70000',
                           K.M_CUSTOMERS: '900', K.M_BEAUTY: '15000'}}
        for br, vals in figures.items():
            for metric, v in vals.items():
                K.objects.create(branch=br, year=2026, month=6, metric=metric, value=Decimal(v),
                                 data_through=CUTOFF)
        # approved targets (as committed from /forecast-scenarios) …
        for br, base in ((cls.a, 1_000_000), (cls.b, 800_000)):
            _month_target(br, K.M_CASH_DELIVERY, base + 0.5)
            _month_target(br, K.M_CREDIT, base // 10)
            _month_target(br, K.M_GROSS_PROFIT, base // 4)
            _month_target(br, K.M_CUSTOMERS, 3000)
            _month_target(br, K.M_BEAUTY, base // 20)
        # … and a stray weekly target overlapping the month must not hijack the month target
        SalesTarget.objects.create(scope_type='branch', branch=cls.a, metric=K.M_CREDIT,
                                   period_start=date(2026, 6, 7), period_end=date(2026, 6, 13),
                                   target_value=Decimal('1'))
        _, _, cls.client_ = make_user('kpi_cut_admin', role='admin', access_all=True)

    def _both(self):
        with mock.patch.object(kpi_board, 'last_full_day', return_value=CUTOFF):
            board = self.client_.get('/api/forecasting/kpi-board/', {'year': 2026, 'month': 6})
            xlsx = self.client_.get('/api/forecasting/kpi-board/export/', {'year': 2026, 'month': 6})
        self.assertEqual(board.status_code, 200)
        self.assertEqual(xlsx.status_code, 200)
        ws = openpyxl.load_workbook(BytesIO(xlsx.content)).worksheets[0]
        return board.json(), ws, xlsx

    def test_cutoff_is_the_last_full_day(self):
        data, ws, resp = self._both()
        self.assertEqual((data['data_through'], data['days_elapsed'], data['days_total']),
                         ('2026-06-13', 13, 30))
        self.assertEqual(data['expected_through'], '2026-06-13')
        self.assertFalse(data['rebuild_pending'])
        self.assertEqual(data['targets_source'], 'approved')
        self.assertEqual(ws['H1'].value, 13)
        self.assertEqual(ws['E1'].value, 30)
        self.assertIn('2026-06-13', ws['C3'].value)
        self.assertIn('_thru_2026-06-13.xlsx', resp['Content-Disposition'])

    def test_every_branch_cell_matches(self):
        data, ws, _ = self._both()
        L = KpiLayout(len(data['branches']))
        # same branches, same (display) order
        self.assertEqual([str(ws[f'C{L.target_row(i)}'].value) for i in range(len(data['branches']))],
                         [str(b['code']) for b in data['branches']])
        self.assertEqual([b['code'] for b in data['branches']], ['963', '962'])
        cols = {K.M_CASH_DELIVERY: ('I', None), K.M_CREDIT: ('L', 'K'),
                K.M_GROSS_PROFIT: ('R', 'Q'), K.M_CUSTOMERS: ('U', 'T'), K.M_BEAUTY: ('Z', 'Y')}
        e1, h1 = ws['E1'].value, ws['H1'].value
        for i, b in enumerate(data['branches']):
            rt, ra = L.target_row(i), L.ach_row(i)
            for metric, (tcol, acol) in cols.items():
                cell = b['cells'][metric]
                target = ws[f'{tcol}{rt}'].value
                self.assertEqual(target, cell['target'], (b['code'], metric))
                if acol:
                    actual = ws[f'{acol}{ra}'].value
                else:
                    actual = round(ws[f'E{ra}'].value + ws[f'F{ra}'].value + ws[f'G{ra}'].value, 2)
                self.assertEqual(actual, cell['actual'], (b['code'], metric))
                # the sheet's to-date target (=target/E1*H1) and % (=achieved/to-date) are the screen's
                # (to display precision: Excel and Python may order the same float ops differently)
                todate = target / e1 * h1
                self.assertAlmostEqual(todate, cell['target_todate'], delta=0.006, msg=(b['code'], metric))
                self.assertAlmostEqual(actual / todate * 100, cell['pct'], delta=0.051,
                                       msg=(b['code'], metric))

    def test_totals_match(self):
        data, ws, _ = self._both()
        L = KpiLayout(len(data['branches']))
        tr = L.total_tgt_row
        n = len(data['branches'])
        total_cash_target = sum(ws[f'I{L.target_row(i)}'].value for i in range(n))
        self.assertEqual(round(total_cash_target, 2), data['totals'][K.M_CASH_DELIVERY]['target'])
        self.assertEqual(ws[f'I{tr}'].value, '=' + '+'.join(f'I{r}' for r in L.target_rows))

    def test_rows_behind_the_cutoff_pace_to_their_own_day(self):
        # the scheduler has not rebuilt yet: the rows stop at the 12th → targets paced to the 12th
        K.objects.filter(year=2026, month=6).update(data_through=date(2026, 6, 12))
        data, ws, _ = self._both()
        self.assertEqual((data['data_through'], data['days_elapsed']), ('2026-06-12', 12))
        self.assertTrue(data['rebuild_pending'])
        self.assertEqual(ws['H1'].value, 12)

    def test_default_period_is_the_month_of_the_last_full_day(self):
        with mock.patch.object(kpi_board, 'last_full_day', return_value=CUTOFF):
            data = self.client_.get('/api/forecasting/kpi-board/').json()
        self.assertEqual((data['year'], data['month']), (2026, 6))
        K.objects.filter(year=2026, month=6).update(data_through=date(2026, 6, 30))
        with mock.patch.object(kpi_board, 'last_full_day', return_value=date(2026, 6, 30)):
            data = self.client_.get('/api/forecasting/kpi-board/').json()   # it is 1 July
        self.assertEqual((data['year'], data['month'], data['data_through']), (2026, 6, '2026-06-30'))
        self.assertEqual(data['days_elapsed'], 30)

    def test_bad_period_400(self):
        r = self.client_.get('/api/forecasting/kpi-board/', {'year': 2026, 'month': 13})
        self.assertEqual(r.status_code, 400)
        r = self.client_.get('/api/forecasting/kpi-board/export/', {'year': 'x', 'month': 1})
        self.assertEqual(r.status_code, 400)


class CrewReturnsBoundTests(TestCase):
    def test_returns_query_stops_at_the_cutoff(self):
        from apps.crews.softech_returns import returns_sql
        _sql, params = returns_sql(2026, 6, ['62'], CUTOFF)
        self.assertEqual(params[:2], ['20260601', '20260614'])      # [1 June, 14 June) = through 13th
        _sql, params = returns_sql(2026, 6, ['62'])
        self.assertEqual(params[:2], ['20260601', '20260701'])


class FreshnessCairoDayTests(TestCase):
    def test_data_through_is_the_cairo_day(self):
        from apps.sync.freshness import _sales_completeness
        b = Branch.objects.create(softech_branch_id='964', code='964', name='F')
        c = Customer.objects.create(name='ف', softech_id='C-FZ')
        day = timezone.localdate() - timedelta(days=1)
        # an invoice dated at Cairo midnight is the previous day in UTC
        PurchaseHistory.objects.create(customer=c, branch=b, softech_invoice_id='FZ1', doc_code='115',
                                       total_amount=Decimal('1'), invoice_date=_aware(day, 0),
                                       sales_channel='91', sales_person_type='10')
        self.assertEqual(_sales_completeness()['data_through'], day.isoformat())
