"""
Forecast scenarios: a mid-month estimate runs to the last FULL day of data, like the KPI board
(owner, 2026-12-17: "fix the forecast scenario partial-month estimate too").

Root causes fixed:
  • the engine's "latest complete date" was the newest invoice before date.today() — not the KPI
    cut-off (day before the last sales sync, Cairo dates), so a stale sync counted a partial day;
  • a rollup stopped at its data_through day was scaled as if it covered more days (a rollup still
    waiting for its rebuild under-estimated the month);
  • live reads (salesperson / category members) took the whole month, today's partial sales
    included;
  • "the running month" was the server's date, not the Cairo one.
Synthetic data only.
"""
from datetime import date
from decimal import Decimal
from unittest import mock

from django.test import TestCase

from apps.branches.models import Branch
from apps.forecasting.engine import ForecastEngine, current_ym
from apps.forecasting.models import KpiActualRollup as K

CUTOFF = date(2026, 6, 13)          # "today" is 14 June: the last full day is the 13th
PF = {'w_lm': Decimal('0.5'), 'w_pm': Decimal('0.3'), 'w_yoy': Decimal('0.2'), 'bench': Decimal('0.3')}


def _engine():
    e = ForecastEngine()
    e._cutoff = CUTOFF
    return e


class EngineCutoffTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.b = Branch.objects.create(softech_branch_id='971', code='971', name='FC', is_operational=True)

    def _member(self):
        return {'key': '971', 'label': 'FC', 'branch': self.b, 'kwargs': {'branch_ids': [self.b.id]}}

    def test_latest_complete_date_is_the_kpi_cutoff(self):
        e = _engine()
        self.assertEqual(e._latest_complete_date(2026, 6), CUTOFF)
        self.assertEqual(e._latest_complete_date(2026, 5), date(2026, 5, 31))
        self.assertIsNone(e._latest_complete_date(2026, 7))

    def test_cutoff_read_from_the_kpi_board(self):
        with mock.patch('apps.forecasting.kpi_board.last_full_day', return_value=CUTOFF) as lfd:
            e = ForecastEngine()
            self.assertEqual(e._latest_complete_date(2026, 6), CUTOFF)
            e._latest_complete_date(2026, 5)
        lfd.assert_called_once()                       # read once per engine

    def test_rollup_scaled_by_the_days_it_covers(self):
        # the rollup stops at the 10th (rebuild pending) — 10 days of sales, not 13
        K.objects.create(branch=self.b, year=2026, month=6, metric='cash_delivery',
                         value=Decimal('1000'), data_through=date(2026, 6, 10))
        v = _engine()._member_actual(self._member(), 2026, 6, 'cash_delivery')
        self.assertEqual(v, Decimal('3000'))           # 1000 × 30 ÷ 10

    def test_unstamped_rollup_uses_the_cutoff(self):
        K.objects.create(branch=self.b, year=2026, month=6, metric='cash_delivery', value=Decimal('1300'))
        v = _engine()._member_actual(self._member(), 2026, 6, 'cash_delivery')
        self.assertEqual(v, Decimal('3000'))           # 1300 × 30 ÷ 13

    def test_complete_month_passes_through(self):
        K.objects.create(branch=self.b, year=2026, month=5, metric='cash_delivery',
                         value=Decimal('900'), data_through=date(2026, 5, 31))
        self.assertEqual(_engine()._member_actual(self._member(), 2026, 5, 'cash_delivery'),
                         Decimal('900'))

    def test_running_estimate_blends_by_the_rollups_days(self):
        K.objects.create(branch=self.b, year=2026, month=6, metric='cash_delivery',
                         value=Decimal('1000'), data_through=date(2026, 6, 10))
        e = _engine()
        with mock.patch.object(e, '_project', return_value=Decimal('900')):
            v = e._running_estimate(self._member(), 2026, 6, 'cash_delivery', PF)
        self.assertEqual(v.quantize(Decimal('0.01')), Decimal('1600.00'))   # ⅓×3000 + ⅔×900

    def test_live_read_stops_at_the_cutoff(self):
        e = _engine()
        member = {'key': 'u1', 'label': 'S', 'branch': None, 'kwargs': {'softech_user': 'u1'}}
        with mock.patch.object(e.resolver, 'resolve', return_value=Decimal('1300')) as res:
            v = e._member_actual(member, 2026, 6, 'cash_delivery')
        self.assertEqual(res.call_args.kwargs['start'], date(2026, 6, 1))
        self.assertEqual(res.call_args.kwargs['end'], CUTOFF)      # not 30 June, not today
        self.assertEqual(v, Decimal('3000'))

    def test_live_read_of_a_month_with_no_full_day_is_zero(self):
        e = _engine()
        member = {'key': 'u1', 'label': 'S', 'branch': None, 'kwargs': {'softech_user': 'u1'}}
        with mock.patch.object(e.resolver, 'resolve') as res:
            self.assertEqual(e._member_actual(member, 2026, 7, 'cash_delivery'), Decimal('0'))
        res.assert_not_called()


class RunningMonthIsCairoTests(TestCase):
    def test_current_ym_uses_the_cairo_date(self):
        with mock.patch('django.utils.timezone.localdate', return_value=date(2026, 7, 1)):
            self.assertEqual(current_ym(), (2026, 7))
