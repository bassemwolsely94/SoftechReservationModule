"""
Query budgets for owner BI (/bi): the actuals grid, top-ups list, reconciliation and back-fill progress run
the same number of queries with few or many rows (no per-row / per-month queries).
"""
from datetime import date
from decimal import Decimal as D

from django.test import TestCase

from apps.bi import access
from apps.bi.models import (ActualMonth, BackfillMonth, BiLine, BranchHistory, OfficialFigure, ReconNote,
                            ReferencePlan, TopUp)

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
