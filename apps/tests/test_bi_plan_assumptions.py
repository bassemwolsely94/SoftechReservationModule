"""Owner BI S3a Task 2 — assumption catalogue, events and opening balances."""
from decimal import Decimal as D

from django.test import TestCase

from apps.bi.plan_engine import ENGINE_VERSION

from apps.audit.models import AuditLog
from apps.bi import official, plan_assumptions as pa, plans
from apps.bi.models import BiLine, PlanAssumption, PlanEvent, PlanOpening, PlanRun
from apps.tests.factories import make_branch, make_user

DATA = {'name': 'موازنة 2027', 'kind': 'budget', 'base_year': 2026, 'base_month': 12, 'horizon_months': 12}


def row(key, value, month=0, branch=None, year=2027, line='', mode=''):
    return {'key': key, 'line': line, 'mode': mode, 'year': year, 'month': month, 'branch': branch,
            'value': value}


class ResolveTests(TestCase):
    def test_resolve_order(self):
        rows = [row('sales_growth_pct', 10), row('sales_growth_pct', 12, month=3),
                row('sales_growth_pct', 15, branch=7), row('sales_growth_pct', 20, month=3, branch=7)]
        g = lambda m, b, y=2027: pa.resolve(rows, 'sales_growth_pct', y, m, branch=b)
        self.assertEqual(g(3, 7)['value'], 20)
        self.assertEqual(g(4, 7)['value'], 15)
        self.assertEqual(g(3, 8)['value'], 12)
        self.assertEqual(g(4, 8)['value'], 10)
        self.assertEqual(g(3, None)['value'], 12)
        self.assertIsNone(g(3, 7, y=2028))

    def test_resolve_line_mode(self):
        rows = [row('line', 5, line='general_expenses', mode='pct_sales')]
        r = pa.resolve(rows, 'line', 2027, 1, line='general_expenses')
        self.assertEqual(r['mode'], 'pct_sales')
        self.assertIsNone(pa.resolve(rows, 'line', 2027, 1, line='selling_expenses'))

    def test_keys_come_from_the_model(self):
        self.assertEqual(len(pa.KEYS), 9)
        self.assertIn('line', pa.KEYS)


class Base(TestCase):
    def setUp(self):
        self.branch = make_branch('فرع أ', 'B01')
        _, self.owner, _ = make_user('bi_pa_owner', role='admin', branch=self.branch)
        self.plan = plans.create(DATA, by=self.owner)

    def audits(self, action):
        return AuditLog.objects.filter(action=action).count()

    def approve(self):
        PlanRun.objects.create(plan=self.plan, inputs_hash='h' * 64, inputs={}, results={}, engine_version=ENGINE_VERSION)
        from apps.bi import access
        access.grant(self.owner, self.owner)
        return plans.approve(self.plan, by=self.owner, inputs_hash='h' * 64)

    def good(self, **kw):
        return {'key': 'sales_growth_pct', 'year': 2027, 'month': 0, 'value': '10', 'note': 'سبب', **kw}


class PlanMonthsTests(Base):
    def test_plan_months(self):
        ms = plans.plan_months(self.plan)
        self.assertEqual((ms[0], ms[-1], len(ms)), ((2027, 1), (2027, 12), 12))
        p2 = plans.create({**DATA, 'name': 'ب', 'base_month': 11, 'horizon_months': 3}, by=self.owner)
        self.assertEqual(plans.plan_months(p2), [(2026, 12), (2027, 1), (2027, 2)])


class AssumptionTests(Base):
    def test_drawings_refuse_branch(self):
        with self.assertRaises(plans.PlanError):
            pa.set_assumption(self.plan, self.good(key='owner_drawings', branch=self.branch.pk), by=self.owner)

    def test_drawings_refuse_negative(self):
        with self.assertRaises(plans.PlanError):
            pa.set_assumption(self.plan, self.good(key='owner_drawings', value='-1'), by=self.owner)
        row = pa.set_assumption(self.plan, self.good(key='owner_drawings', value='2000'), by=self.owner)
        self.assertEqual(row.value, D("2000"))

    def test_set_assumption_validation(self):
        bad = [
            self.good(key='tax_rate_pct', branch=self.branch.pk),
            self.good(key='line', line='general_expenses'),
            self.good(key='line', line='net_sales', mode='pct_sales'),
            self.good(note='  '),
            self.good(year=2030),
            self.good(value='1001'),
            self.good(key='stock_days', value='721'),
            self.good(month=13),
            self.good(key='tax_rate_pct', value='101'),
            self.good(key='tax_rate_pct', value='-1'),
            self.good(note=5),
            self.good(note=['x']),
        ]
        for data in bad:
            with self.assertRaises(plans.PlanError, msg=str(data)):
                pa.set_assumption(self.plan, data, by=self.owner)
        self.assertEqual(PlanAssumption.objects.count(), 0)
        self.assertEqual(self.audits('bi_plan_assumption_changed'), 0)

    def test_set_assumption_upserts_and_audits(self):
        pa.set_assumption(self.plan, self.good(value='10'), by=self.owner)
        pa.set_assumption(self.plan, self.good(value='12.5'), by=self.owner)
        self.assertEqual(PlanAssumption.objects.count(), 1)
        self.assertEqual(self.audits('bi_plan_assumption_changed'), 2)
        last = AuditLog.objects.filter(action='bi_plan_assumption_changed').order_by('-id').first()
        self.assertEqual(last.old_data['value'], '10.0000')
        self.assertEqual(last.new_data['value'], '12.5000')

    def test_branch_assumption_and_delete(self):
        a = pa.set_assumption(self.plan, self.good(branch=self.branch.pk), by=self.owner)
        b = pa.set_assumption(self.plan, self.good(), by=self.owner)
        self.assertEqual(PlanAssumption.objects.count(), 2)
        pa.delete_assumption(a, by=self.owner)
        self.assertEqual(list(PlanAssumption.objects.all()), [b])
        self.assertEqual(self.audits('bi_plan_assumption_changed'), 3)

    def test_line_assumption(self):
        a = pa.set_assumption(self.plan, self.good(key='line', line='general_expenses', mode='pct_sales',
                                                  value='3'), by=self.owner)
        self.assertEqual((a.line, a.mode), ('general_expenses', 'pct_sales'))


class EventTests(Base):
    def ev(self, **kw):
        return {'kind': 'capex', 'year': 2027, 'month': 3, 'label': 'ثلاجات', 'amount': '50000',
                'life_months': 60, 'note': 'تجهيز', **kw}

    def test_save_update_delete_event(self):
        e = pa.save_event(self.plan, self.ev(), by=self.owner)
        e = pa.save_event(self.plan, self.ev(amount='60000'), by=self.owner, pk=e.pk)
        self.assertEqual((PlanEvent.objects.count(), e.amount), (1, D('60000')))
        pa.delete_event(e, by=self.owner)
        self.assertEqual(PlanEvent.objects.count(), 0)
        self.assertEqual(self.audits('bi_plan_event_changed'), 3)

    def test_event_outside_plan_months_refused(self):
        for y, m in ((2026, 12), (2028, 1)):
            with self.assertRaises(plans.PlanError):
                pa.save_event(self.plan, self.ev(year=y, month=m), by=self.owner)
        self.assertEqual(PlanEvent.objects.count(), 0)

    def test_non_string_note_or_label_is_a_plan_error(self):
        for over in ({'note': 5}, {'label': 7}, {'note': ['a']}):
            with self.assertRaises(plans.PlanError, msg=str(over)):
                pa.save_event(self.plan, self.ev(**over), by=self.owner)

    def test_event_clean_error_is_arabic_plan_error(self):
        with self.assertRaises(plans.PlanError) as cm:
            pa.save_event(self.plan, self.ev(life_months=None), by=self.owner)
        self.assertIn('العمر الإنتاجي', str(cm.exception))
        with self.assertRaises(plans.PlanError):
            pa.save_event(self.plan, self.ev(note=''), by=self.owner)


class DraftOnlyTests(Base):
    def test_writes_refused_on_approved_plan(self):
        a = pa.set_assumption(self.plan, self.good(), by=self.owner)
        e = pa.save_event(self.plan, EventTests.ev(self), by=self.owner)
        plan = self.approve()
        n = AuditLog.objects.count()
        with self.assertRaises(plans.PlanError):
            pa.set_assumption(plan, self.good(value='11'), by=self.owner)
        with self.assertRaises(plans.PlanError):
            pa.delete_assumption(a, by=self.owner)
        with self.assertRaises(plans.PlanError):
            pa.save_event(plan, EventTests.ev(self), by=self.owner)
        with self.assertRaises(plans.PlanError):
            pa.delete_event(e, by=self.owner)
        with self.assertRaises(plans.PlanError):
            pa.set_opening(plan, 'cash', 5, by=self.owner)
        self.assertEqual(AuditLog.objects.count(), n)
        self.assertEqual((PlanAssumption.objects.count(), PlanEvent.objects.count(),
                          PlanOpening.objects.count()), (1, 1, 0))


def fill_official(by, year=2026, period='FY', assets=320000, liab=100000, eq=220000, skip=()):
    for l in BiLine.objects.filter(kind='bs'):
        amt = {'cash': assets, 'payables': liab, 'equity': eq}.get(l.code, 0)
        if l.code not in skip:
            official.set_figure(year, period, l.code, amt, by=by)


class OpeningTests(Base):
    def test_seed_opening_from_balanced_official_year(self):
        fill_official(self.owner)
        p = plans.create({**DATA, 'name': 'خطة 1'}, by=self.owner)
        self.assertEqual(p.openings.count(), 11)
        self.assertEqual(set(p.openings.values_list('source', flat=True)), {'official'})
        self.assertEqual(p.openings.get(line__code='cash').amount, D('320000.00'))
        p2 = plans.create({**DATA, 'name': 'خطة 2', 'base_month': 11}, by=self.owner)
        self.assertEqual(p2.openings.count(), 0)

    def test_seed_opening_h1(self):
        fill_official(self.owner, period='H1')
        p = plans.create({**DATA, 'name': 'خطة 3', 'base_month': 6}, by=self.owner)
        self.assertEqual(p.openings.count(), 11)

    def test_seed_opening_skips_unbalanced_year(self):
        fill_official(self.owner, eq=200000)
        p = plans.create({**DATA, 'name': 'خطة 1'}, by=self.owner)
        self.assertEqual(p.openings.count(), 0)

    def test_opening_status_missing_and_difference(self):
        codes = list(BiLine.objects.filter(kind='bs').order_by('order').values_list('code', flat=True))
        for c in codes:
            if c != 'other_assets':
                pa.set_opening(self.plan, c, {'cash': 320000, 'payables': 100000, 'equity': 220000}.get(c, 0),
                               by=self.owner)
        st = pa.opening_status(self.plan)
        self.assertFalse(st['balanced'])
        self.assertEqual(st['missing'], ['other_assets'])
        pa.set_opening(self.plan, 'other_assets', 0, by=self.owner)
        self.assertTrue(pa.opening_status(self.plan)['balanced'])
        pa.set_opening(self.plan, 'equity', 219000, by=self.owner)
        st = pa.opening_status(self.plan)
        self.assertEqual((st['balanced'], st['difference'], st['assets']), (False, D('1000.00'), D('320000.00')))

    def test_set_opening_entered_blank_deletes_and_audits(self):
        o = pa.set_opening(self.plan, 'cash', '1,000.5', by=self.owner)
        self.assertEqual((o.amount, o.source), (D('1000.50'), 'entered'))
        pa.set_opening(self.plan, 'cash', '2000', by=self.owner)
        self.assertEqual(PlanOpening.objects.count(), 1)
        self.assertIsNone(pa.set_opening(self.plan, 'cash', '', by=self.owner))
        self.assertEqual(PlanOpening.objects.count(), 0)
        self.assertEqual(self.audits('bi_plan_opening_changed'), 3)
        with self.assertRaises(plans.PlanError):
            pa.set_opening(self.plan, 'net_sales', 1, by=self.owner)
        with self.assertRaises(plans.PlanError):
            pa.set_opening(self.plan, 'cash', 'abc', by=self.owner)


class OpeningToleranceTests(Base):
    def test_opening_off_by_forty_cents_is_not_balanced(self):
        codes = list(BiLine.objects.filter(kind='bs').order_by('order').values_list('code', flat=True))
        for c in codes:
            pa.set_opening(self.plan, c, {'cash': 320000, 'payables': 100000, 'equity': '219999.60'}.get(c, 0),
                           by=self.owner)
        st = pa.opening_status(self.plan)
        self.assertFalse(st['balanced'])
        self.assertEqual(st['difference'], D('0.40'))
        pa.set_opening(self.plan, 'equity', '219999.97', by=self.owner)
        self.assertTrue(pa.opening_status(self.plan)['balanced'])
