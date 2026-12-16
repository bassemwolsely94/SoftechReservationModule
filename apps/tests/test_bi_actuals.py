"""Owner BI — allocation, branch history and the monthly actuals build (S1 Task 4).

Money logic: every figure is Decimal, quantized to the cent; nothing reads SOFTECH (the snapshots are
created here, and the GL statement is patched where a closed 2026 month is needed)."""
from datetime import date
from decimal import Decimal as D
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from apps.audit.models import AuditLog
from apps.bi import actuals, allocation
from apps.bi.models import ActualMonth, BackfillMonth, BiLine, BranchHistory, TopUp
from apps.finance.engine.sync_engine import COGS_SOURCE
from apps.branches.models import Branch
from apps.finance.gl.periods import month_period
from apps.finance.models import FinancialSnapshot

from .factories import make_branch, make_hq

BRANCH_PL = 'apps.finance.gl.statements.branch_pl'


def _hist(branch, opened=date(2020, 1, 1), closed=None, source='derived'):
    return BranchHistory.objects.create(branch=branch, opened=opened, closed=closed, source=source)


def _snap(branch, y, m, sales='0', cogs='0', exp='0'):
    """branch None = the company (consolidated) snapshot. cogs is marked as SOFTECH's cost of sales
    (FRD-1: BI only takes snapshot cogs carrying COGS_SOURCE)."""
    return FinancialSnapshot.objects.create(
        period=month_period(date(y, m, 1)), branch=branch, net_revenue=D(sales), cogs=D(cogs),
        gross_profit=D(sales) - D(cogs), total_expenses=D(exp), data_sources=['stktrans', COGS_SOURCE])


def _rows(y, m, source=None):
    qs = ActualMonth.objects.filter(year=y, month=m)
    if source:
        qs = qs.filter(source=source)
    return {(r.branch_id, r.line.code, r.source): r.amount for r in qs.select_related('line')}


class WithTotalsTests(SimpleTestCase):

    def test_totals_from_components(self):
        out = actuals.with_totals({
            'net_sales': D('1000'), 'cost_of_sales': D('600'), 'other_revenue': D('10'),
            'interest_income': D('5'), 'capital_gains': None, 'general_expenses': D('100'),
            'selling_expenses': D('50'), 'depreciation': D('20'), 'operating_expenses': D('30'),
            'financing_expenses': D('7'), 'unclassified': D('-4'), 'income_tax': D('3')})
        self.assertEqual(out['gross_profit'], D('400'))
        self.assertEqual(out['operating_expenses'], D('30'))     # R4b: a line, not a total
        # 400 + 15 − (100 + 50 + 20 + 30) − 7 − (−4) − 3
        self.assertEqual(out['net_profit'], D('209'))
        self.assertEqual(out['net_sales'], D('1000'))

    def test_missing_components_count_zero_and_input_unchanged(self):
        values = {'net_sales': D('500')}
        out = actuals.with_totals(values)
        self.assertEqual(out['gross_profit'], D('500'))
        self.assertNotIn('operating_expenses', out)
        self.assertEqual(out['net_profit'], D('500'))
        self.assertEqual(values, {'net_sales': D('500')})

    def test_all_none_gives_none(self):
        out = actuals.with_totals({'net_sales': None})
        self.assertIsNone(out['gross_profit'])
        self.assertIsNone(out['net_profit'])


class SpreadTests(TestCase):

    def setUp(self):
        self.a, self.b = make_branch('A', 'A1'), make_branch('B', 'B1')
        self.c = make_branch('C', 'C1')
        for br in (self.a, self.b, self.c):
            _hist(br)

    def test_spread_sales_share_sums_exactly(self):
        out = allocation.spread(D('100.00'), 'sales_share', 2024, 3,
                                sales={self.a.pk: D('1'), self.b.pk: D('1'), self.c.pk: D('1')}, fixed=None)
        self.assertEqual(sum(out.values()), D('100.00'))
        self.assertEqual(sorted(out.values()), [D('33.33'), D('33.33'), D('33.34')])
        out = allocation.spread(D('1000'), 'sales_share', 2024, 3,
                                sales={self.a.pk: D('700'), self.b.pk: D('300')}, fixed=None)
        self.assertEqual(out, {self.a.pk: D('700.00'), self.b.pk: D('300.00')})

    def test_spread_hq_only(self):
        self.assertEqual(allocation.spread(D('55.5'), 'hq_only', 2024, 3, sales={}, fixed=None),
                         {None: D('55.50')})

    def test_spread_zero_sales_falls_back_to_equal_live(self):
        BranchHistory.objects.filter(branch=self.c).update(closed=date(2023, 12, 1))   # not live in 2024-03
        out = allocation.spread(D('10'), 'sales_share', 2024, 3,
                                sales={self.a.pk: D('0'), self.b.pk: D('0')}, fixed=None)
        self.assertEqual(out, {self.a.pk: D('5.00'), self.b.pk: D('5.00')})
        eq = allocation.spread(D('10'), 'equal_live', 2024, 3, sales={}, fixed=None)
        self.assertEqual(eq, out)

    def test_spread_fixed_must_sum(self):
        ok = allocation.spread(D('100'), 'fixed', 2024, 3, sales={},
                               fixed={self.a.pk: D('60'), self.b.pk: D('40')})
        self.assertEqual(ok, {self.a.pk: D('60.00'), self.b.pk: D('40.00')})
        with self.assertRaises(ValueError):
            allocation.spread(D('100'), 'fixed', 2024, 3, sales={},
                              fixed={self.a.pk: D('60'), self.b.pk: D('39.99')})

    def test_unknown_rule_raises(self):
        with self.assertRaises(ValueError):
            allocation.spread(D('1'), 'nope', 2024, 3, sales={}, fixed=None)

    def test_year_topup_spread_by_monthly_sales_then_twelfths(self):
        by_sales = allocation.split_year(D('1200'), {1: D('100'), 2: D('300')})
        self.assertEqual(by_sales[1], D('300.00'))
        self.assertEqual(by_sales[2], D('900.00'))
        self.assertEqual(by_sales[7], D('0.00'))
        self.assertEqual(set(by_sales), set(range(1, 13)))
        twelfths = allocation.split_year(D('100'), {})
        self.assertEqual(sum(twelfths.values()), D('100'))
        self.assertEqual(sorted(set(twelfths.values())), [D('8.33'), D('8.37')])
        self.assertEqual(allocation.split_year(D('100'), {3: D('-5')}), twelfths)


class LiveBranchesAndHistoryTests(TestCase):

    def test_live_branches_window_and_kinds(self):
        a, b, c = make_branch('A', 'A1'), make_branch('B', 'B1'), make_branch('C', 'C1')
        hq = make_hq('100', testcase=self)
        _hist(a, opened=date(2024, 1, 1))
        _hist(b, opened=date(2023, 1, 1), closed=date(2024, 2, 1))
        _hist(c, opened=date(2024, 4, 1))
        _hist(hq)
        self.assertEqual(actuals.live_branches(2024, 2), [a, b])
        self.assertEqual(actuals.live_branches(2024, 3), [a])
        self.assertEqual(actuals.live_branches(2024, 4), [a, c])

    def test_derive_history_respects_manual(self):
        a, b = make_branch('A', 'A1'), make_branch('Closed', 'Z9')
        Branch.objects.filter(pk=b.pk).update(kind=Branch.KIND_CLOSED, is_active=False)
        m = make_branch('M', 'M1')
        _snap(a, 2021, 12, sales='0')
        _snap(a, 2022, 1, sales='10')
        _snap(a, 2022, 6, sales='10')
        _snap(b, 2022, 2, sales='5')
        _snap(b, 2022, 4, sales='5')
        _snap(b, 2022, 5, sales='0')
        _snap(m, 2022, 1, sales='9')
        _hist(m, opened=date(2019, 5, 1), source='manual')
        BackfillMonth.objects.create(year=2022, month=6, status='done')
        changes = actuals.derive_branch_history()
        self.assertEqual(changes, {
            a.pk: {'before': None, 'after': {'opened': '2022-01-01', 'closed': None}},
            b.pk: {'before': None, 'after': {'opened': '2022-02-01', 'closed': '2022-04-01'}}})
        ha, hb = BranchHistory.objects.get(branch=a), BranchHistory.objects.get(branch=b)
        self.assertEqual((ha.opened, ha.closed, ha.source), (date(2022, 1, 1), None, 'derived'))
        self.assertEqual((hb.opened, hb.closed), (date(2022, 2, 1), date(2022, 4, 1)))
        self.assertEqual(BranchHistory.objects.get(branch=m).opened, date(2019, 5, 1))   # manual kept
        self.assertEqual(actuals.derive_branch_history(), {})                              # nothing changed
        _snap(a, 2022, 7, sales='1')
        self.assertEqual(actuals.derive_branch_history(), {})                              # still open
        BackfillMonth.objects.create(year=2022, month=9, status='done')
        Branch.objects.filter(pk=a.pk).update(kind=Branch.KIND_CLOSED)
        self.assertEqual(actuals.derive_branch_history(), {a.pk: {
            'before': {'opened': '2022-01-01', 'closed': None},
            'after': {'opened': '2022-01-01', 'closed': '2022-07-01'}}})


class BuildMonthTests(TestCase):

    def setUp(self):
        self.a, self.b = make_branch('A', 'A1'), make_branch('B', 'B1')
        _hist(self.a)
        _hist(self.b)

    def test_build_month_uses_softech_before_2026(self):
        _snap(self.a, 2025, 5, sales='1000', cogs='700', exp='100')
        _snap(self.b, 2025, 5, sales='500', cogs='300', exp='50')
        _snap(None, 2025, 5, sales='1600', cogs='1050', exp='200')     # company (consolidated) row
        counts = actuals.build_month(2025, 5)
        rows = _rows(2025, 5)
        a = self.a.pk
        self.assertEqual(rows[(a, 'net_sales', 'softech')], D('1000.00'))
        self.assertEqual(rows[(a, 'cost_of_sales', 'softech')], D('700.00'))
        self.assertEqual(rows[(a, 'general_expenses', 'softech')], D('100.00'))
        # company level = consolidated − Σ branches (money with no branch is kept)
        self.assertEqual(rows[(None, 'net_sales', 'softech')], D('100.00'))
        self.assertEqual(rows[(None, 'cost_of_sales', 'softech')], D('50.00'))
        self.assertEqual(rows[(None, 'general_expenses', 'softech')], D('50.00'))
        self.assertEqual(rows[(None, 'branch_count', 'softech')], D('2'))
        self.assertEqual(rows[(None, 'sales_per_branch_month', 'softech')], D('750.00'))   # branches only
        # totals are never stored
        self.assertFalse(ActualMonth.objects.filter(line__is_total=True).exists())
        self.assertFalse(ActualMonth.objects.filter(provisional=True).exists())
        self.assertEqual(counts['softech'], 11)
        self.assertEqual(counts['topup'], 0)

    def test_softech_company_totals_match_and_hq_goes_to_company_level(self):
        hq = make_hq('100', testcase=self)
        _snap(self.a, 2025, 6, sales='1000', cogs='700', exp='100')
        _snap(hq, 2025, 6, sales='-20', cogs='5', exp='300')
        _snap(None, 2025, 6, sales='980', cogs='705', exp='450')         # 50 of expenses on no branch
        TopUp.objects.create(year=2025, month=6, line=BiLine.objects.get(code='other_revenue'),
                             amount=D('10'), rule='sales_share')
        TopUp.objects.create(year=2025, month=6, line=BiLine.objects.get(code='selling_expenses'),
                             amount=D('3'), rule='fixed', fixed_split={str(hq.pk): '3'})
        actuals.build_month(2025, 6)
        self.assertEqual(_rows(2025, 6)[(None, 'selling_expenses', 'topup')], D('3.00'))   # HQ id → company
        src = ActualMonth.objects.filter(year=2025, month=6, source='softech')
        for code, want in (('net_sales', '980'), ('cost_of_sales', '705'), ('general_expenses', '450')):
            with self.subTest(code=code):
                self.assertEqual(sum(src.filter(line__code=code).values_list('amount', flat=True)), D(want))
        self.assertFalse(ActualMonth.objects.filter(branch=hq).exists())
        rows = _rows(2025, 6)
        self.assertEqual(rows[(None, 'net_sales', 'softech')], D('-20.00'))
        self.assertEqual(rows[(None, 'general_expenses', 'softech')], D('350.00'))
        self.assertEqual(rows[(self.a.pk, 'other_revenue', 'topup')], D('10.00'))   # HQ not in sales basis
        self.assertNotIn((None, 'other_revenue', 'topup'), rows)

    def test_softech_without_company_row_keeps_hq_at_company_level(self):
        hq = make_hq('100', testcase=self)
        _snap(self.a, 2025, 7, sales='10')
        _snap(hq, 2025, 7, sales='4')
        actuals.build_month(2025, 7)
        rows = _rows(2025, 7)
        self.assertEqual(rows[(None, 'net_sales', 'softech')], D('4.00'))
        self.assertFalse(ActualMonth.objects.filter(branch=hq).exists())

    def test_build_month_open_2026_month_is_provisional_softech(self):
        _snap(self.a, 2026, 2, sales='1000', cogs='700', exp='100')
        month_period(date(2026, 2, 1))   # open
        with mock.patch(BRANCH_PL) as gl:
            actuals.build_month(2026, 2)
        gl.assert_not_called()
        self.assertTrue(ActualMonth.objects.filter(year=2026, month=2).exists())
        self.assertFalse(ActualMonth.objects.filter(year=2026, month=2, provisional=False).exists())
        self.assertEqual(set(ActualMonth.objects.values_list('source', flat=True)), {'softech'})

    def test_build_month_uses_gl_when_closed(self):
        p = month_period(date(2026, 3, 1))
        p.status = 'closed'
        p.save()
        _snap(self.a, 2026, 3, sales='999')   # ignored: GL wins for a closed month
        hq = make_hq('100', testcase=self)
        after_a = {'net_sales': D('800'), 'cost_of_sales': D('500'), 'gross_profit': D('300'),
                   'general_expenses': D('40.004'), 'operating_expenses': D('12'), 'net_profit': D('1'),
                   'total_expenses': D('40'), 'months': 1}
        after_hq = {'net_sales': D('200'), 'cost_of_sales': D('0'), 'depreciation': D('10'),
                    'unclassified': D('-3')}
        cols = [{'branch_id': hq.pk, 'is_hq': True, 'is_total': False, 'after': after_hq},
                {'branch_id': self.a.pk, 'is_hq': False, 'is_total': False, 'after': after_a},
                {'branch_id': None, 'is_hq': False, 'is_total': True, 'after': {'net_sales': D('1000')}}]
        with mock.patch(BRANCH_PL, return_value=cols) as gl:
            counts = actuals.build_month(2026, 3)
        gl.assert_called_once_with(date(2026, 3, 1), date(2026, 3, 31))
        rows = _rows(2026, 3)
        self.assertEqual(rows[(self.a.pk, 'net_sales', 'gl')], D('800.00'))
        self.assertEqual(rows[(self.a.pk, 'general_expenses', 'gl')], D('40.00'))
        self.assertEqual(rows[(None, 'net_sales', 'gl')], D('200.00'))       # HQ column → company level
        self.assertEqual(rows[(None, 'depreciation', 'gl')], D('10.00'))
        self.assertEqual(rows[(None, 'branch_count', 'gl')], D('2'))
        self.assertEqual(rows[(None, 'sales_per_branch_month', 'gl')], D('400.00'))   # 800 / 2, HQ not counted
        self.assertNotIn((self.a.pk, 'gross_profit', 'gl'), rows)
        self.assertEqual(rows[(self.a.pk, 'operating_expenses', 'gl')], D('12.00'))   # R4b: a real GL line
        self.assertEqual(rows[(None, 'unclassified', 'gl')], D('-3.00'))
        self.assertFalse(ActualMonth.objects.filter(branch=hq).exists())
        self.assertFalse(ActualMonth.objects.filter(source='softech').exists())
        self.assertFalse(ActualMonth.objects.filter(provisional=True).exists())
        self.assertGreater(counts['gl'], 0)

    def test_month_without_source_writes_only_topups(self):
        ActualMonth.objects.create(year=2024, month=8, line=BiLine.objects.get(code='net_sales'),
                                   amount=D('1'), source='softech')
        TopUp.objects.create(year=2024, month=8, line=BiLine.objects.get(code='other_revenue'),
                             amount=D('5'), rule='hq_only')
        self.assertEqual(actuals.build_month(2024, 8), {'softech': 0, 'gl': 0, 'topup': 1})
        self.assertEqual(_rows(2024, 8), {(None, 'other_revenue', 'topup'): D('5.00')})   # no drivers
        self.assertEqual(actuals.build_month(2024, 9), {'softech': 0, 'gl': 0, 'topup': 0})
        self.assertFalse(ActualMonth.objects.filter(year=2024, month=9).exists())

    def _year_topup_total(self, year):
        for m in range(1, 13):
            actuals.build_month(year, m)
        return sum(ActualMonth.objects.filter(year=year, source='topup').values_list('amount', flat=True))

    def test_year_topup_complete_year_by_sales_sums_exactly(self):
        for m in range(1, 13):
            _snap(self.a, 2023, m, sales=str(100 + m * 7))
            _snap(self.b, 2023, m, sales=str(m))
            _snap(None, 2023, m, sales=str(100 + m * 8))
        TopUp.objects.create(year=2023, month=None, line=BiLine.objects.get(code='other_revenue'),
                             amount=D('1000.01'), rule='sales_share')
        self.assertEqual(self._year_topup_total(2023), D('1000.01'))
        dec = sum(ActualMonth.objects.filter(year=2023, month=12, source='topup').values_list('amount', flat=True))
        jan = sum(ActualMonth.objects.filter(year=2023, month=1, source='topup').values_list('amount', flat=True))
        self.assertGreater(dec, jan)                          # by sales, not twelfths

    def test_year_topup_incomplete_year_twelfths_sums_exactly(self):
        for m in range(1, 6):
            _snap(self.a, 2026, m, sales=str(1000 * m))
            _snap(None, 2026, m, sales=str(1000 * m))
        TopUp.objects.create(year=2026, month=None, line=BiLine.objects.get(code='income_tax'),
                             amount=D('100'), rule='sales_share')
        TopUp.objects.create(year=2026, month=None, line=BiLine.objects.get(code='other_revenue'),
                             amount=D('77.77'), rule='fixed', fixed_split={str(self.a.pk): '70', str(self.b.pk): '7.77'})
        self.assertEqual(self._year_topup_total(2026), D('177.77'))
        tax = ActualMonth.objects.filter(year=2026, source='topup', line__code='income_tax')
        self.assertEqual(sorted({sum(tax.filter(month=m).values_list('amount', flat=True)) for m in range(1, 13)}),
                         [D('8.33'), D('8.37')])

    def test_topups_month_and_year(self):
        _snap(self.a, 2024, 2, sales='300')
        _snap(self.b, 2024, 2, sales='100')
        for mth, total in ((1, '600'), (2, '400')):     # company rows (Feb = Σ branches)
            FinancialSnapshot.objects.create(period=month_period(date(2024, mth, 1)), branch=None,
                                             net_revenue=D(total))
        other = BiLine.objects.get(code='other_revenue')
        TopUp.objects.create(year=2024, month=2, line=other, amount=D('100'), rule='sales_share')
        TopUp.objects.create(year=2024, month=2, line=other, amount=D('20'), rule='hq_only')
        TopUp.objects.create(year=2024, month=None, line=BiLine.objects.get(code='income_tax'),
                             amount=D('1000'), rule='fixed',
                             fixed_split={str(self.a.pk): '750', str(self.b.pk): '250'})
        counts = actuals.build_month(2024, 2)
        rows = _rows(2024, 2, 'topup')
        self.assertEqual(rows[(self.a.pk, 'other_revenue', 'topup')], D('75.00'))
        self.assertEqual(rows[(self.b.pk, 'other_revenue', 'topup')], D('25.00'))
        self.assertEqual(rows[(None, 'other_revenue', 'topup')], D('20.00'))
        # only Jan + Feb of 2024 have data → twelfths, per branch: 750 / 12, 250 / 12
        self.assertEqual(rows[(self.a.pk, 'income_tax', 'topup')], D('62.50'))
        self.assertEqual(rows[(self.b.pk, 'income_tax', 'topup')], D('20.83'))
        self.assertEqual(counts['topup'], 5)

    def test_topup_on_total_line_raises(self):
        _snap(self.a, 2024, 2, sales='300')
        TopUp.objects.create(year=2024, month=2, line=BiLine.objects.get(code='net_profit'),
                             amount=D('1'), rule='hq_only')
        with self.assertRaises(ValueError):
            actuals.build_month(2024, 2)

    def test_build_month_twice_identical(self):
        _snap(self.a, 2024, 2, sales='333.33', cogs='111.11', exp='10')
        _snap(self.b, 2024, 2, sales='0.01')
        TopUp.objects.create(year=2024, month=2, line=BiLine.objects.get(code='selling_expenses'),
                             amount=D('0.05'), rule='equal_live')
        first_counts = actuals.build_month(2024, 2)
        first = _rows(2024, 2)
        second_counts = actuals.build_month(2024, 2)
        self.assertEqual(first_counts, second_counts)
        self.assertEqual(_rows(2024, 2), first)
        self.assertEqual(ActualMonth.objects.filter(year=2024, month=2).count(), len(first))


def _legacy_cc():
    """The legacy call-centre branch (a crew since PR 176; kind closed), found by legacy_cc_branch()."""
    return Branch.objects.create(softech_branch_id='C' + 'C', code='C' + 'C', name='Call Center',
                                 name_ar='الكول سنتر', is_operational=False, kind=Branch.KIND_CLOSED)


class CallCentreIsNotABranchTests(TestCase):
    """Owner ruling: the call centre is a crew, not a branch — in BI it is treated exactly like HQ."""

    def setUp(self):
        self.a, self.b = make_branch('A', 'A1'), make_branch('B', 'B1')
        self.cc = _legacy_cc()
        for br in (self.a, self.b, self.cc):
            _hist(br)                                   # even a covering history must not make it live

    def test_cc_snapshot_lands_at_company_level(self):
        _snap(self.a, 2025, 3, sales='600', cogs='400', exp='60')
        _snap(self.b, 2025, 3, sales='200', cogs='150', exp='20')
        _snap(self.cc, 2025, 3, sales='100', cogs='70', exp='15')
        _snap(None, 2025, 3, sales='900', cogs='620', exp='105')       # company total incl. the call centre
        line = lambda c: BiLine.objects.get(code=c)  # noqa: E731
        TopUp.objects.create(year=2025, month=3, line=line('other_revenue'), amount=D('80'), rule='sales_share')
        TopUp.objects.create(year=2025, month=3, line=line('selling_expenses'), amount=D('10'), rule='equal_live')
        TopUp.objects.create(year=2025, month=3, line=line('depreciation'), amount=D('4'), rule='fixed',
                             fixed_split={str(self.cc.pk): '4'})
        actuals.build_month(2025, 3)
        self.assertFalse(ActualMonth.objects.filter(branch=self.cc).exists())
        src = ActualMonth.objects.filter(year=2025, month=3, source='softech')
        for code, want in (('net_sales', '900'), ('cost_of_sales', '620'), ('general_expenses', '105')):
            with self.subTest(code=code):   # company total unchanged
                self.assertEqual(sum(src.filter(line__code=code).values_list('amount', flat=True)), D(want))
        rows = _rows(2025, 3)
        self.assertEqual(rows[(None, 'net_sales', 'softech')], D('100.00'))
        # 105 - (60 + 20) = 25: the call centre's 15 plus 10 of head-office expense in the company total
        self.assertEqual(rows[(None, 'general_expenses', 'softech')], D('25.00'))
        # shares: sales basis and equal spread cover A and B only; a fixed CC share → company level
        self.assertEqual(rows[(self.a.pk, 'other_revenue', 'topup')], D('60.00'))
        self.assertEqual(rows[(self.b.pk, 'other_revenue', 'topup')], D('20.00'))
        self.assertEqual(rows[(self.a.pk, 'selling_expenses', 'topup')], D('5.00'))
        self.assertEqual(rows[(self.b.pk, 'selling_expenses', 'topup')], D('5.00'))
        self.assertEqual(rows[(None, 'depreciation', 'topup')], D('4.00'))
        self.assertNotIn((None, 'other_revenue', 'topup'), rows)
        # drivers: 2 live branches, (600 + 200) / 2 — the call centre in neither part
        self.assertEqual(rows[(None, 'branch_count', 'softech')], D('2'))
        self.assertEqual(rows[(None, 'sales_per_branch_month', 'softech')], D('400.00'))
        self.assertEqual(actuals.live_branches(2025, 3), [self.a, self.b])

    def test_cc_without_company_row_and_no_cc_configured(self):
        _snap(self.a, 2025, 4, sales='10')
        _snap(self.cc, 2025, 4, sales='7')
        actuals.build_month(2025, 4)
        self.assertEqual(_rows(2025, 4)[(None, 'net_sales', 'softech')], D('7.00'))
        self.assertFalse(ActualMonth.objects.filter(branch=self.cc).exists())
        FinancialSnapshot.objects.filter(branch=self.cc).delete()    # none configured: nothing breaks
        BranchHistory.objects.filter(branch=self.cc).delete()
        self.cc.delete()
        self.assertIsNone(actuals._legacy_cc_id())
        self.assertEqual(actuals.company_level_ids(), set())
        actuals.build_month(2025, 4)
        self.assertEqual(_rows(2025, 4)[(self.a.pk, 'net_sales', 'softech')], D('10.00'))

    def test_gl_call_centre_column_goes_to_company_level(self):
        p = month_period(date(2026, 3, 1))
        p.status = 'closed'
        p.save()
        cols = [{'branch_id': None, 'is_hq': True, 'is_total': False, 'after': {'net_sales': D('5')}},
                {'branch_id': self.a.pk, 'is_hq': False, 'is_total': False, 'after': {'net_sales': D('300')}},
                {'branch_id': self.cc.pk, 'is_hq': False, 'is_total': False, 'after': {'net_sales': D('40')}},
                {'branch_id': None, 'is_hq': False, 'is_total': True, 'after': {'net_sales': D('345')}}]
        with mock.patch(BRANCH_PL, return_value=cols):
            actuals.build_month(2026, 3)
        rows = _rows(2026, 3)
        self.assertEqual(rows[(None, 'net_sales', 'gl')], D('45.00'))     # HQ 5 + call centre 40
        self.assertFalse(ActualMonth.objects.filter(branch=self.cc).exists())
        self.assertEqual(rows[(None, 'sales_per_branch_month', 'gl')], D('150.00'))   # 300 / 2 live (A, B)

    def test_derive_history_skips_call_centre_and_hq(self):
        BranchHistory.objects.all().delete()
        hq = make_hq('100', testcase=self)
        for br in (self.a, self.cc, hq):
            _snap(br, 2022, 3, sales='10')
        changes = actuals.derive_branch_history()
        self.assertEqual(set(changes), {self.a.pk})
        self.assertEqual(set(BranchHistory.objects.values_list('branch_id', flat=True)), {self.a.pk})
        # an existing row for either is never updated (manual or derived)
        _hist(self.cc, opened=date(2019, 1, 1), source='manual')
        _hist(hq, opened=date(2018, 1, 1), source='derived')
        self.assertEqual(actuals.derive_branch_history(), {})
        self.assertEqual(BranchHistory.objects.get(branch=self.cc).opened, date(2019, 1, 1))
        self.assertEqual(BranchHistory.objects.get(branch=hq).opened, date(2018, 1, 1))

    def test_sales_per_branch_excludes_branches_not_live(self):
        z = make_branch('Z', 'Z9')
        Branch.objects.filter(pk=z.pk).update(kind=Branch.KIND_CLOSED, is_active=False)
        _hist(z, opened=date(2020, 1, 1), closed=date(2024, 12, 1))     # closed before the month
        _snap(self.a, 2025, 5, sales='500')
        _snap(self.b, 2025, 5, sales='300')
        _snap(z, 2025, 5, sales='1000')                                 # back-fill-created closed branch
        actuals.build_month(2025, 5)
        rows = _rows(2025, 5)
        self.assertEqual(rows[(None, 'branch_count', 'softech')], D('2'))
        self.assertEqual(rows[(None, 'sales_per_branch_month', 'softech')], D('400.00'))   # (500 + 300) / 2
        self.assertEqual(rows[(z.pk, 'net_sales', 'softech')], D('1000.00'))               # still stored


class RebuildCommandTests(TestCase):

    def setUp(self):
        self.a = make_branch('A', 'A1')
        _snap(self.a, 2024, 1, sales='10')
        _snap(self.a, 2024, 2, sales='20')

    def test_rebuild_range_writes_one_audit_row(self):
        out = StringIO()
        call_command('bi_rebuild', '--from', '2024-01', '--to', '2024-02', stdout=out)
        self.assertTrue(BranchHistory.objects.filter(branch=self.a).exists())   # history derived first
        self.assertEqual(ActualMonth.objects.filter(line__code='net_sales').count(), 2)
        logs = AuditLog.objects.filter(action='bi_rebuild')
        self.assertEqual(logs.count(), 1)
        extra = logs.get().extra
        self.assertEqual(extra['months'], ['2024-01', '2024-02'])
        self.assertEqual(extra['from'], '2024-01')
        self.assertEqual(extra['counts']['softech'], 6)
        self.assertEqual(extra['history_changes'], {
            str(self.a.pk): {'before': None, 'after': {'opened': '2024-01-01', 'closed': None}}})

    def test_rebuild_default_is_every_month_with_a_source(self):
        call_command('bi_rebuild', stdout=StringIO())
        self.assertEqual(AuditLog.objects.get(action='bi_rebuild').extra['months'], ['2024-01', '2024-02'])

    def test_nightly_rebuilds_last_three_months(self):
        with mock.patch.object(actuals, 'build_month', return_value={'softech': 0, 'gl': 0, 'topup': 0}) as bm:
            actuals.rebuild_recent(today=date(2026, 2, 10))
        self.assertEqual([c.args for c in bm.call_args_list], [(2025, 12), (2026, 1), (2026, 2)])
        self.assertEqual(AuditLog.objects.filter(action='bi_rebuild').count(), 1)

    def test_nightly_also_rebuilds_years_with_a_whole_year_topup(self):
        line = BiLine.objects.get(code='other_revenue')
        TopUp.objects.create(year=2025, month=None, line=line, amount=D('12'), rule='hq_only')
        TopUp.objects.create(year=2024, month=None, line=line, amount=D('12'), rule='hq_only')   # too old
        TopUp.objects.create(year=2026, month=3, line=line, amount=D('1'), rule='hq_only')       # monthly only
        with mock.patch.object(actuals, 'build_month', return_value={'softech': 0, 'gl': 0, 'topup': 0}) as bm:
            actuals.rebuild_recent(today=date(2026, 5, 10))
        want = [(2025, m) for m in range(1, 13)] + [(2026, 3), (2026, 4), (2026, 5)]
        self.assertEqual([c.args for c in bm.call_args_list], want)


class SchedulerTests(SimpleTestCase):

    def test_bi_rebuild_recent_registered_after_backfill(self):
        from apps.sync import tasks
        from .test_scheduler_jobs import _FakeScheduler
        with mock.patch.object(tasks, 'BackgroundScheduler', _FakeScheduler), \
                mock.patch.object(tasks, '_patch_apscheduler_for_python312', lambda: None), \
                mock.patch.object(tasks, '_scheduler', None):
            tasks.start_scheduler()
            trig, kw = tasks._scheduler.cfg['bi_rebuild_recent']
        self.assertEqual((trig, kw['hour'], kw['minute'], kw['max_instances']), ('cron', 6, 15, 1))
