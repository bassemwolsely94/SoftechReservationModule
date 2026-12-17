"""
/targets: achieved, % and pace run to the last FULL day of data, like the KPI board (owner,
2026-12-17: "fix the /targets page progress % too").

Root causes fixed:
  • the to-date target counted today as elapsed (date.today() − start + 1) while today's sales are
    partial — early in a day every target looked "behind";
  • live actuals read to period_end, so today's partial sales were counted;
  • "met / missed" was decided on the day after period_end even when the sync had not brought the
    last day in yet;
  • the server date, not the Cairo one.
Synthetic data only.
"""
from datetime import date, datetime
from decimal import Decimal
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from apps.branches.models import Branch
from apps.customers.models import PurchaseHistory
from apps.incentives.models import SalesTarget as T
from apps.tests.factories import make_customer, make_user

CUTOFF = date(2026, 6, 13)          # "today" is 14 June: the last full day is the 13th


def _sale(branch, cust, d, amount, ref):
    return PurchaseHistory.objects.create(
        customer=cust, branch=branch, softech_invoice_id=ref, doc_code='115', total_amount=Decimal(amount),
        invoice_date=timezone.make_aware(datetime(d.year, d.month, d.day, 12, 0)))


class TargetsCutoffTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.b = Branch.objects.create(softech_branch_id='973', code='973', name='TC', is_operational=True)
        cust = make_customer()
        _sale(cls.b, cust, date(2026, 6, 5), '1000', 'tc1')
        _sale(cls.b, cust, date(2026, 6, 13), '300', 'tc2')
        _sale(cls.b, cust, date(2026, 6, 14), '700', 'tc3')     # today: partial, must not count

    def _target(self, value='3000', start=date(2026, 6, 1), end=date(2026, 6, 30)):
        return T.objects.create(scope_type=T.SCOPE_BRANCH, branch=self.b, metric=T.METRIC_REVENUE,
                                period_start=start, period_end=end, target_value=Decimal(value))

    def test_actual_stops_at_the_last_full_day(self):
        self.assertEqual(self._target().actual_value(cutoff=CUTOFF), 1300.0)

    def test_to_date_target_and_pace_for_the_same_days(self):
        a = self._target().attainment(cutoff=CUTOFF)
        self.assertEqual(a['data_through'], '2026-06-13')
        self.assertEqual(a['expected_to_date'], 1300.0)          # 3000 × 13 ÷ 30
        self.assertEqual(a['pace'], 'ahead')                     # 1300 ≥ 1300
        self.assertEqual(a['days_left'], 17)
        self.assertEqual(a['pct'], 43.3)                         # vs the full target

    def test_period_not_closed_until_its_last_day_is_complete(self):
        # the period ended on the 13th's eve: still a running pace while the 13th is not complete
        t = self._target(value='1000', start=date(2026, 6, 1), end=date(2026, 6, 13))
        self.assertEqual(t.attainment(cutoff=date(2026, 6, 12))['pace'], 'ahead')
        self.assertEqual(t.attainment(cutoff=CUTOFF)['pace'], 'met')

    def test_period_with_no_full_day_yet(self):
        t = self._target(start=date(2026, 6, 14), end=date(2026, 6, 30))
        a = t.attainment(cutoff=CUTOFF)
        self.assertEqual((a['actual'], a['expected_to_date'], a['data_through']), (0, 0.0, None))

    def test_batch_equals_one_by_one_at_the_cutoff(self):
        ts = [self._target(), T.objects.create(scope_type=T.SCOPE_BRANCH, branch=self.b, metric='cash_delivery',
                                               period_start=date(2026, 6, 1), period_end=date(2026, 6, 30),
                                               target_value=Decimal('100'))]
        self.assertEqual(T.batch_actuals(ts, cutoff=CUTOFF),
                         {t.id: t.actual_value(cutoff=CUTOFF) for t in ts})
        self.assertEqual(T.batch_actuals(ts, cutoff=CUTOFF)[ts[0].id], 1300.0)

    def test_list_api_uses_the_kpi_cutoff(self):
        self._target()
        _, _, client = make_user('tc_admin', role='admin', access_all=True)
        with mock.patch('apps.forecasting.kpi_board.last_full_day', return_value=CUTOFF):
            rows = client.get('/api/incentives/targets/').json()
        a = rows.get('results', rows)[0]['attainment']
        self.assertEqual((a['actual'], a['data_through'], a['pace']), (1300.0, '2026-06-13', 'ahead'))
