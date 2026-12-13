"""Owner BI S3a Task 3 — the plan inputs builder.

Money logic: every amount is a 2 dp string, unknown is None, a gap is a problem (never a guess);
the hash is stable. PostgreSQL only, nothing reads SOFTECH."""
from datetime import date
from decimal import Decimal as D
from unittest import mock

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.bi import plan_inputs as pi, plans, working_capital
from apps.branches.models import Branch
from apps.bi.models import (ActualMonth, BiLine, BranchHistory, Facility, FacilityMonth, OfficialFigure, PlanAssumption,
                            PlanEvent, WorkingCapitalFigure)
from apps.tests.factories import make_branch, make_user

DATA = {'name': 'موازنة 2027', 'kind': 'budget', 'base_year': 2026, 'base_month': 12, 'horizon_months': 12}
BASE = (2026, 12)


def put(month, code, amount, branch=None, year=2026):
    return ActualMonth.objects.create(year=year, month=month, branch=branch, source='softech',
                                      line=BiLine.objects.get(code=code), amount=D(amount))


def term_loan(code='tl', **kw):
    base = dict(code=code, lender='Bank', kind='term_loan', limit=D('1200000'), principal=D('1200000'),
                rate_type='fixed', fixed_rate=D('20'), start=date(2026, 1, 1), tenor_months=24,
                grace_months=0, repayment='equal_principal', payment_day=5)
    base.update(kw)
    return Facility.objects.create(**base)


def problem(problems, code):
    return next((p for p in problems if p['code'] == code), None)


class Base(TestCase):
    def setUp(self):
        patcher = mock.patch('apps.bi.actuals._gl_closed', return_value=False)   # no GL in these tests
        patcher.start()
        self.addCleanup(patcher.stop)
        self.branch = make_branch('فرع أ', 'B01')
        _, self.owner, _ = make_user('bi_pin_owner', role='admin', branch=self.branch)
        self.plan = plans.create(DATA, by=self.owner)
        for m in range(1, 13):
            put(m, 'net_sales', '100000', self.branch)
            put(m, 'cost_of_sales', '75000', self.branch)
            put(m, 'depreciation', '1000')

    def build(self):
        return pi.build(self.plan)

    def event(self, **kw):
        base = dict(plan=self.plan, kind='facility_draw', year=2027, month=1, label='سحب', note='سبب')
        base.update(kw)
        return PlanEvent.objects.create(**base)


class BasePlTests(Base):
    def test_base_pl_per_branch_and_company(self):
        inputs, problems = self.build()
        b = str(self.branch.pk)
        self.assertEqual(inputs['base_pl'][b]['net_sales'], ['100000.00'] * 12)
        self.assertEqual(inputs['base_pl']['company']['depreciation'], ['1000.00'] * 12)
        self.assertEqual(inputs['base_pl']['company']['net_sales'], ['0.00'] * 12)
        self.assertIsNone(problem(problems, 'base_month_missing'))
        self.assertEqual(inputs['window'][0], [2026, 1])
        self.assertEqual(inputs['months'][0], [2027, 1])
        self.assertNotIn('gross_profit', inputs['base_pl']['company'])      # component lines only

    def test_company_row_carries_the_reconciliation(self):
        OfficialFigure.objects.create(year=2026, period='FY', line=BiLine.objects.get(code='net_sales'),
                                      amount=D('1212000'))
        inputs, _ = self.build()
        company = [D(x) for x in inputs['base_pl']['company']['net_sales']]
        self.assertEqual(sum(company), D('12000.00'))
        branch = [D(x) for x in inputs['base_pl'][str(self.branch.pk)]['net_sales']]
        self.assertEqual(sum(company) + sum(branch), D('1212000.00'))       # = the Official grid year

    def test_missing_base_month_blocks_all(self):
        ActualMonth.objects.filter(year=2026, month=5).delete()
        _, problems = self.build()
        p = problem(problems, 'base_month_missing')
        self.assertEqual(p['level'], 'blocks_all')
        self.assertIn('2026-05', p['text'])


class FacilityTests(Base):
    def test_existing_term_loan_rows(self):
        term_loan()
        inputs, problems = self.build()
        f = inputs['facilities'][0]
        self.assertEqual(f['rows'][0], [2027, 1, '50000.00', '10833.33', '0.00'])
        self.assertEqual(f['opening'], '650000.00')
        self.assertFalse(f['revolving'])
        self.assertFalse(f['planned'])
        self.assertEqual((f['rows'][0][:2], f['rows'][-1][:2]), ([2027, 1], [2028, 1]))   # 13 of 24 left
        self.assertEqual(inputs['register_debt'], {'short': '600000.00', 'long': '50000.00'})
        self.assertEqual([p for p in problems if p['level'] == 'blocks_all'], [])

    def test_register_facility_carries_its_limit_and_covenants(self):
        term_loan(dscr_min=D('1.50'), limit=D('900000'))
        f = self.build()[0]['facilities'][0]
        self.assertEqual(f['limit'], '900000.00')
        self.assertEqual(f['covenants'], {'dscr_min': '1.50', 'debt_ebitda_max': '3.00', 'utilisation_max_pct': '85.00'})

    def test_planned_draw_carries_the_default_covenants(self):
        self.event(amount=D('600000'), fac_kind='term_loan', rate_pct=D('20'), tenor_months=24,
                   repayment='equal_principal')
        f = self.build()[0]['facilities'][0]
        self.assertEqual(f['limit'], '600000.00')
        self.assertEqual(f['covenants'], {'dscr_min': '1.25', 'debt_ebitda_max': '3.00', 'utilisation_max_pct': '85.00'})

    def test_revolving_facility_holds_its_balance(self):
        f = Facility.objects.create(code='od', lender='Bank', kind='overdraft', limit=D('2000000'),
                                    rate_type='fixed', fixed_rate=D('24'), start=date(2025, 1, 1),
                                    repayment='revolving')
        FacilityMonth.objects.create(facility=f, year=2026, month=11, drawn_balance=D('1500000'))
        inputs, _ = self.build()
        fac = inputs['facilities'][0]
        self.assertTrue(fac['revolving'])
        self.assertEqual(fac['opening'], '1500000.00')
        plan_rows = [r for r in fac['rows'] if (r[0], r[1]) <= (2027, 12)]
        self.assertEqual(len(plan_rows), 12)
        self.assertTrue(all(r[2] == '0.00' and r[3] == '30000.00' for r in fac['rows']))
        self.assertEqual(len(fac['rows']), 24)                              # plan months + 12 after
        self.assertEqual(inputs['register_debt'], {'short': '1500000.00', 'long': '0.00'})

    def test_floating_without_rate_blocks_all(self):
        term_loan(code='fl', rate_type='floating', fixed_rate=None, margin=D('2'))
        _, problems = self.build()
        p = problem(problems, 'facility_rate_missing')
        self.assertEqual(p['level'], 'blocks_all')
        self.assertIn('fl', p['text'])

    def test_term_loan_balance_difference_is_info(self):
        f = term_loan()
        FacilityMonth.objects.create(facility=f, year=2026, month=12, drawn_balance=D('640000'))
        _, problems = self.build()
        p = problem(problems, 'term_loan_balance_differs')
        self.assertEqual(p['level'], 'info')
        self.assertIn('640000.00', p['text'])
        self.assertIn('650000.00', p['text'])

    def test_planned_draw_becomes_a_facility(self):
        self.event(amount=D('1200000'), fac_kind='term_loan', rate_pct=D('20'), tenor_months=24,
                   repayment='equal_principal')
        inputs, _ = self.build()
        f = inputs['facilities'][0]
        self.assertTrue(f['planned'])
        self.assertEqual(f['draws'], [[2027, 1, '1200000.00']])
        self.assertEqual(f['rows'][0], [2027, 2, '50000.00', '20000.00', '0.00'])
        self.assertEqual(f['opening'], '0.00')

    def test_planned_upfront_fee_lands_in_the_draw_month(self):
        self.event(amount=D('1200000'), fac_kind='term_loan', rate_pct=D('20'), tenor_months=24,
                   repayment='equal_principal', upfront_fee=D('6000'))
        f = self.build()[0]['facilities'][0]
        self.assertEqual(f['rows'][0], [2027, 1, '0.00', '0.00', '6000.00'])


class OpeningDaysHashTests(Base):
    def test_opening_none_when_unbalanced(self):
        inputs, problems = self.build()
        self.assertIsNone(inputs['opening'])
        p = problem(problems, 'opening_incomplete')
        self.assertEqual(p['level'], 'blocks_balance')

    def test_problem_texts_use_arabic_labels_not_codes(self):
        inputs, problems = self.build()
        text = problem(problems, 'opening_incomplete')['text']
        self.assertNotIn('inventory', text)
        self.assertIn(inputs['labels']['inventory'], text)
        days = ' '.join(p['text'] for p in problems if p['code'] == 'days_missing')
        self.assertNotIn('stock_days', days)
        self.assertIn('أيام المخزون', days)

    def test_opening_when_balanced(self):
        from apps.bi import plan_assumptions as pa
        for line in BiLine.objects.filter(kind='bs'):
            pa.set_opening(self.plan, line.code, '100' if line.bs_side == 'asset' else '0', by=self.owner)
        side = {l.code: l.bs_side for l in BiLine.objects.filter(kind='bs')}
        eq = next(c for c, s in side.items() if s == 'equity')
        n_assets = sum(1 for s in side.values() if s == 'asset')
        pa.set_opening(self.plan, eq, str(100 * n_assets), by=self.owner)
        inputs, problems = self.build()
        self.assertIsNotNone(inputs['opening'])
        self.assertEqual(inputs['opening'][eq], f'{100 * n_assets}.00')
        self.assertIsNone(problem(problems, 'opening_incomplete'))

    def test_days_from_s2_or_problem(self):
        inputs, problems = self.build()
        self.assertEqual(inputs['days'], {'stock': None, 'receivable': None, 'supplier': None})
        self.assertEqual(len([p for p in problems if p['code'] == 'days_missing']), 3)
        self.assertTrue(all(p['level'] == 'blocks_balance' for p in problems if p['code'] == 'days_missing'))
        # a company-level assumption for the first plan year covers one of them
        PlanAssumption.objects.create(plan=self.plan, key='stock_days', year=2027, month=0, value=D('60'),
                                      note='سبب')
        _, problems = self.build()
        self.assertEqual(len([p for p in problems if p['code'] == 'days_missing']), 2)
        # the base month's S2 figures are used when they exist
        for field, amount in (('inventory', '450000'), ('receivables', '300000'), ('payables', '450000')):
            WorkingCapitalFigure.objects.create(year=2026, month=12, field=field, amount=D(amount),
                                                source='entered')
        inputs, problems = self.build()
        expect = working_capital.year_rows(2026)['months'][11]
        self.assertIsNotNone(expect['stock_days'])
        self.assertEqual(inputs['days']['stock'], str(expect['stock_days']))
        self.assertEqual(inputs['days']['supplier'], str(expect['supplier_days']))
        self.assertEqual([p for p in problems if p['code'] == 'days_missing'], [])

    def test_history_has_twelve_entries_each(self):
        h = self.build()[0]['history']
        self.assertEqual({k: len(v) for k, v in h.items()},
                         {'ebitda': 12, 'depreciation': 12, 'interest': 12, 'principal': 12})
        self.assertEqual(h['depreciation'], ['1000.00'] * 12)
        self.assertEqual(h['interest'], ['0.00'] * 12)         # no facility in force = a true zero

    def test_hash_is_stable_and_changes_with_inputs(self):
        PlanAssumption.objects.create(plan=self.plan, key='sales_growth_pct', year=2027, month=0,
                                      value=D('10'), note='سبب')
        h1, h2 = (pi.inputs_hash(self.build()[0]) for _ in range(2))
        self.assertEqual(h1, h2)
        self.assertEqual(len(h1), 64)
        PlanAssumption.objects.filter(plan=self.plan).update(value=D('11'))
        self.assertNotEqual(pi.inputs_hash(self.build()[0]), h1)

    def test_plan_months_is_the_plans_one(self):
        self.assertIs(pi.plan_months, plans.plan_months)


class QueryCountTests(Base):
    def test_query_count_flat_in_branches(self):
        b2 = make_branch('فرع 2', 'B02')
        for m in range(1, 13):
            put(m, 'net_sales', '50000', b2)
        with CaptureQueriesContext(connection) as ctx:
            self.build()
        measured = len(ctx)
        for i in range(3, 7):
            b = make_branch(f'فرع {i}', f'B0{i}')
            for m in range(1, 13):
                put(m, 'net_sales', '50000', b)
        self.assertGreater(len(self.build()[0]['base_pl']), 5)
        with self.assertNumQueries(measured):
            self.build()


class DaysAllMonthsTests(Base):
    def test_days_missing_covers_every_plan_month(self):
        # a company row for 2027 only; a 24-month plan has 2028 months without one -> still a problem
        plan = plans.create({**DATA, 'name': 'ثنائية', 'horizon_months': 24}, by=self.owner)
        for k in ('stock_days', 'receivable_days', 'supplier_days'):
            PlanAssumption.objects.create(plan=plan, key=k, year=2027, month=0, value=D('30'), note='سبب')
        _, problems = pi.build(plan)
        self.assertEqual(len([p for p in problems if p['code'] == 'days_missing']), 3)
        for k in ('stock_days', 'receivable_days', 'supplier_days'):
            PlanAssumption.objects.create(plan=plan, key=k, year=2028, month=0, value=D('30'), note='سبب')
        _, problems = pi.build(plan)
        self.assertEqual([p for p in problems if p['code'] == 'days_missing'], [])


class PartialYearTests(Base):
    def test_opened_branch_is_annualised(self):
        b2 = make_branch('فرع جديد', 'B02')
        for m, v in zip(range(9, 13), (100, 200, 300, 400)):
            put(m, 'net_sales', str(v), b2)
            put(m, 'cost_of_sales', str(v // 2), b2)
        inputs, problems = self.build()
        est = inputs['base_estimates'][str(b2.pk)]
        self.assertEqual(est['net_sales'], ['250.00'] * 8 + ['0.00'] * 4)
        self.assertEqual(est['cost_of_sales'], ['125.00'] * 8 + ['0.00'] * 4)     # its own average, the same way
        self.assertEqual(est['general_expenses'], ['0.00'] * 12)                  # every line is present
        self.assertEqual(inputs['base_pl'][str(b2.pk)]['net_sales'], ['0.00'] * 8 + ['100.00', '200.00', '300.00', '400.00'])
        self.assertEqual(inputs['closed_branches'], [])
        p = problem(problems, 'branch_annualised')
        self.assertEqual(p['level'], 'info')
        self.assertIn('فرع جديد', p['text'])
        self.assertIn('2026-01', p['text'])
        self.assertIn('2026-08', p['text'])
        self.assertNotIn('2026-09', p['text'])
        self.assertIn('4', p['text'])
        self.assertEqual(len([x for x in problems if x['code'] == 'branch_annualised']), 1)
        self.assertIsNone(problem(problems, 'branch_partial_year'))

    def test_opened_branch_with_two_months_is_not_filled(self):
        b2 = make_branch('فرع جديد', 'B02')
        for m in (11, 12):
            put(m, 'net_sales', '40000', b2)
        inputs, problems = self.build()
        self.assertNotIn(str(b2.pk), inputs['base_estimates'])
        p = problem(problems, 'branch_partial_year')
        self.assertEqual(p['level'], 'info')
        self.assertIn('فرع جديد', p['text'])
        self.assertIsNone(problem(problems, 'branch_annualised'))
        self.assertEqual(len([x for x in problems if x['code'] == 'branch_partial_year']), 1)

    def test_branch_opened_in_the_base_month_is_not_filled(self):
        b2 = make_branch('فرع جديد', 'B02')
        put(12, 'net_sales', '40000', b2)
        inputs, problems = self.build()
        self.assertEqual(inputs['base_estimates'], {})
        self.assertIsNotNone(problem(problems, 'branch_partial_year'))

    def test_closed_branch_is_listed(self):
        b2 = make_branch('فرع مغلق', 'B02')
        for m in range(1, 6):
            put(m, 'net_sales', '40000', b2)
        inputs, problems = self.build()
        self.assertEqual(inputs['closed_branches'], [str(b2.pk)])
        self.assertNotIn(str(b2.pk), inputs['base_estimates'])
        p = problem(problems, 'branch_closed_in_base')
        self.assertEqual(p['level'], 'info')
        self.assertIn('فرع مغلق', p['text'])
        self.assertIn('2026-06', p['text'])
        self.assertEqual(len([x for x in problems if x['code'] == 'branch_closed_in_base']), 1)
        self.assertIsNone(problem(problems, 'branch_partial_year'))

    def test_gap_month_gets_its_own_notice(self):
        b2 = make_branch('فرع متقطع', 'B02')
        for m in range(1, 13):
            if m != 6:
                put(m, 'net_sales', '40000', b2)
        inputs, problems = self.build()
        self.assertEqual(inputs['base_estimates'], {})
        self.assertEqual(inputs['closed_branches'], [])
        p = problem(problems, 'branch_gap_month')
        self.assertEqual(p['level'], 'info')
        self.assertIn('فرع متقطع', p['text'])
        self.assertIn('2026-06', p['text'])
        self.assertIsNone(problem(problems, 'branch_partial_year'))

    def test_leading_and_trailing_zero_months_is_closed(self):
        b2 = make_branch('فرع مغلق', 'B02')
        for m in range(4, 9):
            put(m, 'net_sales', '40000', b2)
        inputs, problems = self.build()
        self.assertEqual(inputs['closed_branches'], [str(b2.pk)])
        self.assertNotIn(str(b2.pk), inputs['base_estimates'])
        self.assertIsNotNone(problem(problems, 'branch_closed_in_base'))

    def test_single_trailing_zero_month_is_a_warning_not_a_closure(self):
        b2 = make_branch('فرع متأخر', 'B02')
        for m in range(1, 12):
            put(m, 'net_sales', '40000', b2)
        inputs, problems = self.build()
        self.assertEqual(inputs['closed_branches'], [])
        self.assertIsNone(problem(problems, 'branch_closed_in_base'))
        p = problem(problems, 'branch_last_month_zero')
        self.assertEqual(p['level'], 'warn')
        self.assertIn('فرع متأخر', p['text'])
        self.assertIn('2026-12', p['text'])
        self.assertEqual(len([x for x in problems if x['code'] == 'branch_last_month_zero']), 1)

    def test_single_trailing_zero_month_is_closed_when_the_branch_record_says_closed(self):
        b2 = make_branch('فرع مغلق', 'B02')
        for m in range(1, 12):
            put(m, 'net_sales', '40000', b2)
        BranchHistory.objects.create(branch=b2, opened=date(2024, 1, 1), closed=date(2026, 12, 1), source='manual')
        inputs, problems = self.build()
        self.assertEqual(inputs['closed_branches'], [str(b2.pk)])
        self.assertIsNotNone(problem(problems, 'branch_closed_in_base'))
        self.assertIsNone(problem(problems, 'branch_last_month_zero'))

    def test_single_trailing_zero_month_is_closed_when_the_branch_kind_is_closed(self):
        b2 = make_branch('فرع مغلق', 'B02')
        for m in range(1, 12):
            put(m, 'net_sales', '40000', b2)
        Branch.objects.filter(pk=b2.pk).update(kind=Branch.KIND_CLOSED)
        inputs, _ = self.build()
        self.assertEqual(inputs['closed_branches'], [str(b2.pk)])

    def test_a_history_closing_after_the_base_month_does_not_confirm(self):
        b2 = make_branch('فرع لاحق', 'B02')
        for m in range(1, 12):
            put(m, 'net_sales', '40000', b2)
        BranchHistory.objects.create(branch=b2, opened=date(2024, 1, 1), closed=date(2027, 3, 1), source='manual')
        inputs, problems = self.build()
        self.assertEqual(inputs['closed_branches'], [])
        self.assertIsNotNone(problem(problems, 'branch_last_month_zero'))

    def test_full_year_branch_has_no_notice(self):
        inputs, problems = self.build()
        for code in ('branch_partial_year', 'branch_annualised', 'branch_closed_in_base', 'branch_gap_month',
                     'branch_last_month_zero'):
            self.assertIsNone(problem(problems, code))
        self.assertEqual(inputs['base_estimates'], {})
        self.assertEqual(inputs['closed_branches'], [])


class FacilityGuessTests(Base):
    def test_revolving_without_a_balance_uses_the_limit_and_says_so(self):
        Facility.objects.create(code='od2', lender='Bank', kind='overdraft', limit=D('2000000'),
                                rate_type='fixed', fixed_rate=D('24'), start=date(2025, 1, 1),
                                repayment='revolving')
        inputs, problems = self.build()
        p = problem(problems, 'facility_balance_assumed')
        self.assertEqual(p['level'], 'info')
        self.assertIn('od2', p['text'])
        self.assertEqual(inputs['facilities'][0]['opening'], '2000000.00')

    def test_older_balance_names_its_month(self):
        f = Facility.objects.create(code='od3', lender='Bank', kind='overdraft', limit=D('2000000'),
                                    rate_type='fixed', fixed_rate=D('24'), start=date(2025, 1, 1),
                                    repayment='revolving')
        FacilityMonth.objects.create(facility=f, year=2026, month=9, drawn_balance=D('1000000'))
        p = problem(self.build()[1], 'facility_balance_assumed')
        self.assertIn('2026-09', p['text'])

    def test_facility_starting_after_the_base_month(self):
        term_loan(code='later', start=date(2027, 3, 1))
        inputs, problems = self.build()
        p = problem(problems, 'facility_starts_later')
        self.assertEqual(p['level'], 'info')
        self.assertIn('later', p['text'])
        self.assertEqual(inputs['facilities'], [])
