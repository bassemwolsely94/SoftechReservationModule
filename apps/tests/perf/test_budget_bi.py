"""
Query budgets for owner BI (/bi): the actuals grid, top-ups list, reconciliation and back-fill progress run
the same number of queries with few or many rows (no per-row / per-month queries).
"""
from datetime import date
from decimal import Decimal as D
from unittest import mock

from django.test import TestCase

from apps.bi import access, plan_runs, plans
from apps.bi.models import (ActualMonth, BackfillMonth, BiLine, BranchHistory, Facility, FacilityMonth,
                            FacilityRate, OfficialFigure, Plan, PlanAssumption, PlanEvent, ReconNote,
                            ReferencePlan, TopUp, WorkingCapitalFigure)

from ..factories import make_branch, make_user
from .budget import assert_budget

YEAR = 2024


def _months_with_data(resp):
    ns = next(x for x in resp.data['lines'] if x['code'] == 'net_sales')
    return sum(v is not None for v in ns['values'])


def _rows(resp):
    return len(resp.data['rows'])


def _official_rows(resp):
    return sum(r['official'] is not None for r in resp.data['rows'])


class BiBudgets(TestCase):
    def setUp(self):
        self.branch = make_branch('فرع أداء', 'PB1')
        _, self.profile, self.client = make_user('perf_bi_acc', role='accountant', branch=self.branch)
        access.grant(self.profile, self.profile)
        self.lines = {b.code: b for b in BiLine.objects.all()}
        self.n = 0

    def _actuals(self, months=range(1, 13), branches=4):
        """Rows for many branches and months (and an official figure, so reconciliation spreads)."""
        rows = []
        for i in range(branches):
            b = make_branch(f'فرع أداء {self.n}-{i}', f'PB{self.n}{i:02d}')
            for m in months:
                for code in ('net_sales', 'cost_of_sales', 'general_expenses'):
                    rows.append(ActualMonth(year=YEAR, month=m, branch=b, line=self.lines[code],
                                            amount=D('100'), source='softech'))
        self.n += 1
        ActualMonth.objects.bulk_create(rows)

    def test_actuals(self):
        self._actuals(months=[1], branches=1)
        OfficialFigure.objects.create(year=YEAR, period='FY', line=self.lines['net_sales'], amount=D('99999'))
        assert_budget(self, 'bi/actuals', self.client, f'/api/bi/actuals/?year={YEAR}&view=official',
                      grow=self._actuals, min_rows=12, rows_of=_months_with_data)

    def test_losses(self):
        from django.utils import timezone

        from apps.finance.models import StockLossMonth

        def grow(months=range(1, 13), branches=6):
            self._actuals(months=months, branches=2)
            StockLossMonth.objects.bulk_create([
                StockLossMonth(year=YEAR, month=m, branch_code=f'L{self.n}{i}', expense_issues=D('5'),
                               through=date(YEAR, m, 28), computed_at=timezone.now())
                for m in months for i in range(branches)])
        grow(months=[1], branches=1)
        assert_budget(self, 'bi/losses', self.client, f'/api/bi/losses/?year={YEAR}', grow=grow, min_rows=12,
                      rows_of=lambda resp: len(resp.data['shown_months']))

    def test_topups(self):
        def grow(n=20):
            for i in range(n):
                TopUp.objects.create(year=YEAR, month=(i % 12) + 1, line=self.lines['general_expenses'],
                                     amount=D('10'), rule='hq_only', entered_by=self.profile)
        grow(2)
        assert_budget(self, 'bi/topups', self.client, '/api/bi/topups/', grow=grow, min_rows=20,
                      rows_of=_rows)

    def test_recon(self):
        self._actuals(months=[1], branches=1)

        def grow():
            self._actuals(branches=2)
            for code, line in self.lines.items():
                if line.kind == 'is':
                    OfficialFigure.objects.create(year=YEAR, period='FY', line=line, amount=D('500'))
                    ReconNote.objects.create(year=YEAR, line=line, explanation='سبب', entered_by=self.profile,
                                             difference_at_note=D('1'))
        assert_budget(self, 'bi/recon', self.client, f'/api/bi/recon/?year={YEAR}', grow=grow, min_rows=10,
                      rows_of=_official_rows)

    def test_backfill(self):
        def grow(start=[2010]):
            y = start[0]
            start[0] += 2
            for yy in (y, y + 1):
                for m in range(1, 13):
                    BackfillMonth.objects.create(year=yy, month=m, status='done' if m % 2 else 'pending')
        BackfillMonth.objects.create(year=2000, month=1, status='done')
        assert_budget(self, 'bi/backfill', self.client, '/api/bi/backfill/', grow=grow, min_rows=20,
                      rows_of=_rows)

    def test_grants(self):
        _, admin_p, admin = make_user('perf_bi_admin', role='admin', branch=self.branch)
        access.grant(admin_p, admin_p)

        def grow(n=20):
            for _ in range(n):
                self.n += 1
                _, p, _ = make_user(f'perf_bi_holder_{self.n}', role='accountant', branch=self.branch)
                access.grant(p, admin_p)
        assert_budget(self, 'bi/grants', admin, '/api/bi/grants/', grow=grow, min_rows=20, rows_of=_rows)

    def test_lines(self):
        def grow(n=20):
            top = BiLine.objects.order_by('-order').values_list('order', flat=True).first()
            for i in range(n):
                self.n += 1
                line = BiLine.objects.create(code=f'perf_bs_{self.n}', kind='bs', label_ar='بند', label_en='line',
                                             order=top + 10 * (i + 1), bs_side='asset')
                OfficialFigure.objects.create(year=YEAR, period='FY', line=line, amount=D('1'))
        assert_budget(self, 'bi/lines', self.client, '/api/bi/lines/', grow=grow, min_rows=40, rows_of=_rows)

    def test_branch_history(self):
        def grow(n=20):
            for i in range(n):
                self.n += 1
                b = make_branch(f'فرع تاريخ {self.n}', f'PH{self.n:03d}')
                BranchHistory.objects.create(branch=b, opened=date(2020, 1, 1))
        grow(1)
        assert_budget(self, 'bi/branch-history', self.client, '/api/bi/branch-history/', grow=grow, min_rows=20,
                      rows_of=_rows)

    def test_reference_plans(self):
        def grow(n=20):
            for _ in range(n):
                self.n += 1
                ReferencePlan.objects.create(name=f'خطة {self.n}', years={'2025': {'net_sales': '1'}},
                                             imported_by=self.profile)
        grow(1)
        assert_budget(self, 'bi/reference-plans', self.client, '/api/bi/reference-plans/', grow=grow, min_rows=20,
                      rows_of=_rows)


class BiDebtCashBudgets(TestCase):
    """S2: facilities, loan outflows, cash history, bank ratios. Rows = facilities / months of figures."""

    def setUp(self):
        self.branch = make_branch('فرع أداء', 'PB9')
        _, self.profile, self.client = make_user('perf_bi_s2', role='accountant', branch=self.branch)
        access.grant(self.profile, self.profile)
        self.n = 0

    def _facilities(self, n=10):
        for _ in range(n):
            self.n += 1
            f = Facility.objects.create(
                code=f'perf-f{self.n}', lender='Bank', kind='term_loan', limit=D('1000000'), principal=D('1000000'),
                rate_type='floating', margin=D('2'), start=date(2023, 1, 1), tenor_months=36, grace_months=0,
                repayment='annuity', payment_day=5)
            FacilityRate.objects.create(facility=f, effective_from=date(2023, 1, 1), reference_rate=D('18'))
            FacilityMonth.objects.bulk_create([
                FacilityMonth(facility=f, year=YEAR, month=m, drawn_balance=D('900000'), interest=D('1000'),
                              principal_paid=D('10000')) for m in range(1, 13)])

    def test_facilities(self):
        self._facilities(2)
        assert_budget(self, 'bi/facilities', self.client, '/api/bi/facilities/', grow=self._facilities, min_rows=12,
                      rows_of=_rows)

    def test_loan_outflows(self):
        from apps.finance.models import FixedOutflow

        def grow(n=20):
            for i in range(n):
                FixedOutflow.objects.create(label=f'قسط {i}', category='loans', amount=D('100'), frequency='monthly',
                                            day_of_month=5)
        grow(2)
        assert_budget(self, 'bi/loan-outflows', self.client, '/api/bi/loan-outflows/', grow=grow, min_rows=20,
                      rows_of=_rows)

    def _cash_rows(self, resp):
        return sum(m['cash'] is not None for m in resp.data['months'])

    def test_cash(self):
        WorkingCapitalFigure.objects.create(year=YEAR, month=1, field='cash', amount=D('1'), source='entered')

        def grow():
            for m in range(2, 13):
                for field in ('cash', 'inventory', 'receivables', 'payables'):
                    WorkingCapitalFigure.objects.create(year=YEAR, month=m, field=field, amount=D('1000'),
                                                        source='entered')
        assert_budget(self, 'bi/cash', self.client, f'/api/bi/cash/?year={YEAR}', grow=grow, min_rows=12,
                      rows_of=self._cash_rows)

    def test_ratios(self):
        self._facilities(1)

        def grow():
            self._facilities(10)
        # December's drawn total is 900,000 per facility: it reaches the response only if the facilities did
        assert_budget(self, 'bi/ratios', self.client, f'/api/bi/ratios/?year={YEAR}', grow=grow, min_rows=11,
                      rows_of=lambda r: int(D(r.data['months'][11]['drawn']) / D('900000')))


class BiPlanBudgets(TestCase):
    """S3a: the plans list (never builds), the plan detail and the stored results (one build for is_current)."""

    def setUp(self):
        patcher = mock.patch('apps.bi.actuals._gl_closed', return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.branch = make_branch('فرع أداء', 'PB7')
        _, self.profile, self.client = make_user('perf_bi_plan', role='accountant', branch=self.branch)
        access.grant(self.profile, self.profile)
        self.n = 0

    def _plans(self, n=10):
        for _ in range(n):
            self.n += 1
            Plan.objects.create(name=f'خطة {self.n}', kind='budget', base_year=2026, base_month=12,
                                horizon_months=12, entered_by=self.profile)

    def test_plans(self):
        self._plans(2)
        assert_budget(self, 'bi/plans', self.client, '/api/bi/plans/', grow=self._plans, min_rows=12, rows_of=_rows)

    def _actuals(self):
        for m in range(1, 13):
            for code in ('net_sales', 'cost_of_sales', 'depreciation'):
                ActualMonth.objects.create(year=2026, month=m, branch=None if code == 'depreciation' else self.branch,
                                           line=BiLine.objects.get(code=code), amount=D('1000'), source='softech')

    def test_plan_detail(self):
        self._actuals()
        plan = plans.create({'name': 'خطة تفصيل', 'kind': 'budget', 'base_year': 2026, 'base_month': 12,
                             'horizon_months': 12}, by=self.profile)

        def grow(n=15):
            for i in range(n):
                self.n += 1
                PlanAssumption.objects.create(plan=plan, key='line', line=f'general_expenses{self.n}', mode='growth',
                                              year=2027, month=(i % 12) + 1, value=D('1') + self.n, note='سبب')
                PlanEvent.objects.create(plan=plan, kind='capex', year=2027, month=(i % 12) + 1, label=f'م{self.n}',
                                         amount=D('100'), life_months=12, note='سبب')
        grow(2)
        assert_budget(self, 'bi/plan-detail', self.client, f'/api/bi/plans/{plan.id}/', grow=grow, min_rows=30,
                      rows_of=lambda r: len(r.data['assumptions']) + len(r.data['events']))

    def test_plan_results(self):
        self._actuals()
        plan = plans.create({'name': 'خطة نتائج', 'kind': 'budget', 'base_year': 2026, 'base_month': 12,
                             'horizon_months': 12}, by=self.profile)
        plan_runs.run_plan(plan, by=self.profile)

        def grow():           # a longer horizon: a bigger stored row, the same number of queries
            longer = plans.update(plan, {'horizon_months': 48}, by=self.profile)
            out = plan_runs.run_plan(longer, by=self.profile)
            self.assertIsNotNone(out['results'], out['problems'])
        assert_budget(self, 'bi/plan-results', self.client, f'/api/bi/plans/{plan.id}/results/', grow=grow,
                      min_rows=48, rows_of=lambda r: len(r.data['results']['months']))


class BiPlanStressBudgets(TestCase):
    """S3b: shifts and the three stress endpoints re-run the engine on the stored inputs of the shown run, so the
    query count stays flat as assumptions, events and the horizon grow."""

    def setUp(self):
        patcher = mock.patch('apps.bi.actuals._gl_closed', return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.branch = make_branch('فرع أداء', 'PB8')
        _, self.profile, self.client = make_user('perf_bi_stress', role='accountant', branch=self.branch)
        access.grant(self.profile, self.profile)
        self.n = 0

    def _budget(self, name, url_tail):
        for m in range(1, 13):
            for code in ('net_sales', 'cost_of_sales', 'depreciation'):
                ActualMonth.objects.create(year=2026, month=m, branch=None if code == 'depreciation' else self.branch,
                                           line=BiLine.objects.get(code=code), amount=D('1000'), source='softech')
        plan = plans.create({'name': 'خطة ضغط', 'kind': 'budget', 'base_year': 2026, 'base_month': 12,
                             'horizon_months': 12}, by=self.profile)
        plan_runs.run_plan(plan, by=self.profile)

        def grow():
            longer = plans.update(plan, {'horizon_months': 24}, by=self.profile)     # before any row: a basis lock
            for i in range(12):
                self.n += 1
                PlanAssumption.objects.create(plan=plan, key='line', line=f'general_expenses{self.n}', mode='growth',
                                              year=2027, month=(i % 12) + 1, value=D('1') + self.n, note='سبب')
                PlanEvent.objects.create(plan=plan, kind='capex', year=2027, month=(i % 12) + 1, label=f'م{self.n}',
                                         amount=D('100'), life_months=12, note='سبب')
            out = plan_runs.run_plan(longer, by=self.profile)
            self.assertIsNotNone(out['results'], out['problems'])
        assert_budget(self, name, self.client, f'/api/bi/plans/{plan.id}/{url_tail}', grow=grow, min_rows=24,
                      rows_of=lambda r: PlanAssumption.objects.filter(plan=plan).count()
                      + PlanEvent.objects.filter(plan=plan).count())

    def test_plan_shifts(self):
        self._budget('bi/plan-shifts', 'shifts/')

    def test_plan_stress_scenarios(self):
        self._budget('bi/plan-stress-scenarios', 'stress/scenarios/')

    def test_plan_stress_sweep(self):
        self._budget('bi/plan-stress-sweep', 'stress/sweep/?metric=net_profit')

    def test_plan_stress_grid(self):
        self._budget('bi/plan-stress-grid', 'stress/grid/?x=stock_days&y=rate_pct&metric=net_profit')
