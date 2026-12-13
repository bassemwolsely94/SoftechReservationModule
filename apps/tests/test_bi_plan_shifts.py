"""Owner BI S3b Task 5 — a plan's low and high shifts (stress-test sets, ruling Q7)."""
from decimal import Decimal as D

from django.test import TestCase

from apps.audit.models import AuditLog
from apps.bi import plan_engine, plan_inputs as pi, plan_shifts, plans
from apps.bi.models import PlanRun, PlanShift
from apps.bi.plan_engine import ENGINE_VERSION
from apps.tests.factories import make_branch, make_user

DATA = {'name': 'موازنة 2027', 'kind': 'budget', 'base_year': 2026, 'base_month': 12, 'horizon_months': 12}
ZERO = '0'


class ShiftTests(TestCase):
    def setUp(self):
        self.branch = make_branch('فرع أ', 'B01')
        _, self.owner, _ = make_user('bi_ps_owner', role='admin', branch=self.branch)
        self.plan = plans.create(DATA, by=self.owner)

    def approve(self, plan):
        PlanRun.objects.create(plan=plan, inputs_hash='h' * 64, inputs={}, results={}, engine_version=ENGINE_VERSION)
        from apps.bi import access
        access.grant(self.owner, self.owner)
        return plans.approve(plan, by=self.owner, inputs_hash='h' * 64)

    def test_new_plan_is_seeded(self):
        got = plan_shifts.get(self.plan)
        self.assertEqual(got['low'], {
            'sales_growth_pct': '-5', 'gross_margin_pct': '-1', 'inflation_pct': '5',
            'expenses_pct': '5', 'stock_days': ZERO, 'receivable_days': '10', 'supplier_days': ZERO,
            'rate_pct': '2'})
        self.assertEqual(got['high'], {
            'sales_growth_pct': '5', 'gross_margin_pct': '1', 'inflation_pct': ZERO,
            'expenses_pct': ZERO, 'stock_days': ZERO, 'receivable_days': ZERO, 'supplier_days': ZERO,
            'rate_pct': '-2'})
        self.assertEqual(PlanShift.objects.filter(plan=self.plan).count(), 9)

    def test_model_choices_match_the_engine_keys(self):
        self.assertEqual(tuple(k for k, _ in PlanShift.KEY_CHOICES), plan_engine.SHIFT_KEYS)
        self.assertEqual(tuple(m['key'] for m in plan_shifts.KEY_META), plan_engine.SHIFT_KEYS)
        self.assertEqual({m['key']: m['step'] for m in plan_shifts.KEY_META}, plan_shifts.STEPS)

    def test_set_replaces_the_scenario_and_audits(self):
        out = plan_shifts.set(self.plan, 'low', {'sales_growth_pct': '-10', 'stock_days': 15}, by=self.owner)
        self.assertEqual(out['sales_growth_pct'], '-10')
        self.assertEqual(out['stock_days'], '15')
        self.assertEqual(out['rate_pct'], ZERO)                      # missing key = 0, old seed gone
        self.assertEqual(plan_shifts.get(self.plan)['low'], out)
        self.assertEqual(plan_shifts.get(self.plan)['high']['sales_growth_pct'], '5')   # other scenario kept
        log = AuditLog.objects.filter(action='bi_plan_shift_changed').latest('pk')
        self.assertEqual(log.old_data['rate_pct'], '2')
        self.assertEqual(log.new_data['stock_days'], '15')
        self.assertEqual(AuditLog.objects.filter(action='bi_plan_shift_changed').count(), 1)

    def test_values_show_without_trailing_zeros(self):
        out = plan_shifts.set(self.plan, 'low', {'sales_growth_pct': '-5', 'stock_days': '2.50',
                                                 'rate_pct': '10', 'inflation_pct': '0.1250'}, by=self.owner)
        self.assertEqual((out['sales_growth_pct'], out['stock_days'], out['rate_pct'], out['inflation_pct']),
                         ('-5', '2.5', '10', '0.125'))
        self.assertEqual(out['expenses_pct'], ZERO)

    def test_a_cleared_field_is_zero_not_an_error(self):
        out = plan_shifts.set(self.plan, 'low', {'sales_growth_pct': '', 'stock_days': None, 'rate_pct': '  '},
                              by=self.owner)
        self.assertEqual(set(out.values()), {ZERO})
        self.assertEqual(PlanShift.objects.filter(plan=self.plan, scenario='low').count(), 0)

    def test_engine_labels_match_the_model_labels(self):
        self.assertEqual(plan_engine.SHIFT_LABELS, dict(PlanShift.KEY_CHOICES))
        self.assertEqual({m['key']: m['label'] for m in plan_shifts.KEY_META}, plan_engine.SHIFT_LABELS)

    def test_zero_removes_the_row(self):
        plan_shifts.set(self.plan, 'low', {'sales_growth_pct': '0', 'stock_days': '0.0'}, by=self.owner)
        self.assertEqual(PlanShift.objects.filter(plan=self.plan, scenario='low').count(), 0)
        self.assertEqual(set(plan_shifts.get(self.plan)['low'].values()), {ZERO})

    def test_set_refused_on_an_approved_plan(self):
        p = self.approve(self.plan)
        before = plan_shifts.get(p)
        with self.assertRaises(plans.PlanError):
            plan_shifts.set(p, 'low', {'stock_days': 5}, by=self.owner)
        self.assertEqual(plan_shifts.get(p), before)

    def test_unknown_key_or_scenario_refused(self):
        with self.assertRaises(plans.PlanError):
            plan_shifts.set(self.plan, 'low', {'tax_rate_pct': 1}, by=self.owner)
        with self.assertRaises(plans.PlanError):
            plan_shifts.set(self.plan, 'mid', {'stock_days': 1}, by=self.owner)
        with self.assertRaises(plans.PlanError):
            plan_shifts.set(self.plan, 'low', {'stock_days': 'abc'}, by=self.owner)
        with self.assertRaises(plans.PlanError):
            plan_shifts.set(self.plan, 'low', ['stock_days'], by=self.owner)

    def test_out_of_range_refused(self):
        for key, bad in (('sales_growth_pct', '100.5'), ('expenses_pct', '-101'), ('stock_days', '366'),
                         ('supplier_days', '-366'), ('rate_pct', 'NaN')):
            with self.assertRaises(plans.PlanError, msg=key):
                plan_shifts.set(self.plan, 'high', {key: bad}, by=self.owner)
        plan_shifts.set(self.plan, 'high', {'sales_growth_pct': '100', 'stock_days': '-365'}, by=self.owner)

    def test_revise_copies_shifts(self):
        plan_shifts.set(self.plan, 'low', {'stock_days': 7}, by=self.owner)
        r = plans.revise(self.approve(self.plan), by=self.owner)
        self.assertEqual(plan_shifts.get(r), plan_shifts.get(self.plan))
        self.assertEqual(r.shifts.count(), 4)     # 1 low + 3 high
        plan_shifts.set(r, 'low', {}, by=self.owner)                # the copy is independent
        self.assertEqual(plan_shifts.get(self.plan)['low']['stock_days'], '7')

    def test_shifts_do_not_change_the_inputs_hash(self):
        h1 = pi.inputs_hash(pi.build(self.plan)[0])
        plan_shifts.set(self.plan, 'low', {'stock_days': 30}, by=self.owner)
        self.assertEqual(pi.inputs_hash(pi.build(self.plan)[0]), h1)
