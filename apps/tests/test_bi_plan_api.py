"""
Owner BI S3a Task 6 — plan runs (hash, reuse) and the /api/bi/plans/ endpoints.

Two locks on every route, body-shape problems are 400, PlanError / ValidationError are 400 {errors: [...]},
a run is stored once per inputs hash, approving needs the owner and a run for the CURRENT hash.
PostgreSQL only; nothing reads SOFTECH.
"""
from datetime import date
from decimal import Decimal as D
from unittest import mock

from django.test import TestCase

from apps.audit.models import AuditLog
from apps.bi import access, plan_assumptions as pa, plan_engine, plan_inputs, plan_runs, plans
from apps.bi.models import (ActualMonth, BiLine, Facility, Plan, PlanAssumption, PlanEvent, PlanOpening,
                            PlanRun, WorkingCapitalFigure)
from apps.tests.factories import make_branch, make_user

API = '/api/bi/'
DATA = {'name': 'موازنة 2027', 'kind': 'budget', 'base_year': 2026, 'base_month': 12, 'horizon_months': 12}
ASSUMP = {'key': 'sales_growth_pct', 'year': 2027, 'month': 0, 'value': '10', 'note': 'سبب'}
DRAW = {'kind': 'facility_draw', 'year': 2027, 'month': 3, 'label': 'سحب', 'amount': '500000',
        'fac_kind': 'term_loan', 'rate_pct': '20', 'repayment': 'equal_principal', 'note': 'سبب'}
CAPEX = {'kind': 'capex', 'year': 2027, 'month': 2, 'label': 'ماكينة', 'amount': '120000', 'life_months': 60,
         'note': 'سبب'}


def put(month, code, amount, branch=None, year=2026):
    return ActualMonth.objects.create(year=year, month=month, branch=branch, source='softech',
                                      line=BiLine.objects.get(code=code), amount=D(amount))


class ApiBase(TestCase):
    def setUp(self):
        patcher = mock.patch('apps.bi.actuals._gl_closed', return_value=False)   # no GL in these tests
        patcher.start()
        self.addCleanup(patcher.stop)
        self.branch = make_branch('فرع أ', 'B01')
        _, self.owner_p, self.owner = make_user('plan_owner', role='admin', branch=self.branch)
        _, self.acc_p, self.acc = make_user('plan_acc', role='accountant', branch=self.branch)
        _, self.nogrant_p, self.nogrant = make_user('plan_nogrant', role='admin', branch=self.branch)
        _, self.ph_p, self.ph = make_user('plan_ph', role='pharmacist', branch=self.branch)
        access.grant(self.owner_p, self.owner_p)
        access.grant(self.acc_p, self.owner_p)

    def seed_actuals(self):
        for m in range(1, 13):
            put(m, 'net_sales', '100000', self.branch)
            put(m, 'cost_of_sales', '75000', self.branch)
            put(m, 'depreciation', '1000')

    def make_plan(self, **kw):
        return self.owner.post(API + 'plans/', {**DATA, **kw}, format='json').data['id']

    def do_run(self, pid, client=None):
        return (client or self.owner).post(f'{API}plans/{pid}/run/', {}, format='json')


class LocksTests(ApiBase):
    def test_requires_both_locks(self):
        plan = plans.create(DATA, by=self.owner_p)
        a = PlanAssumption.objects.create(plan=plan, key='inflation_pct', year=2027, month=0, value=D('5'),
                                          note='x')
        e = PlanEvent.objects.create(plan=plan, kind='capex', year=2027, month=2, label='م', amount=D('1'),
                                     life_months=12, note='x')
        pid = plan.id
        routes = [
            ('get', 'plans/', None), ('post', 'plans/', {**DATA, 'name': 'جديدة'}),
            ('get', f'plans/{pid}/', None), ('patch', f'plans/{pid}/', {'note': 'x'}),
            ('put', f'plans/{pid}/assumptions/', ASSUMP),
            ('post', f'plans/{pid}/events/', CAPEX), ('patch', f'plans/{pid}/events/{e.id}/', {'note': 'y'}),
            ('put', f'plans/{pid}/opening/cash/', {'amount': '5'}),
            ('post', f'plans/{pid}/run/', {}), ('get', f'plans/{pid}/results/', None),
            ('post', f'plans/{pid}/revise/', {}), ('post', f'plans/{pid}/approve/', {}),
            ('post', f'plans/{pid}/lock/', {}), ('get', 'plan-meta/', None),
            ('delete', f'plans/{pid}/events/{e.id}/', None),
            ('delete', f'plans/{pid}/assumptions/{a.id}/', None), ('delete', f'plans/{pid}/', None),
        ]
        for method, path, body in routes:
            for who in (self.nogrant, self.ph):
                kw = {} if body is None else {'data': body, 'format': 'json'}
                self.assertEqual(getattr(who, method)(API + path, **kw).status_code, 403, (who, method, path))
        self.assertEqual(Plan.objects.count(), 1)


class CrudTests(ApiBase):
    def test_create_then_detail(self):
        r = self.owner.post(API + 'plans/', DATA, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        d = self.owner.get(f'{API}plans/{r.data["id"]}/').data
        self.assertFalse(d['opening_status']['balanced'])
        self.assertEqual((d['assumptions'], d['events'], d['status'], d['version']), ([], [], 'draft', 1))
        self.assertEqual(len(d['opening']), 11)
        self.assertTrue(all(o['amount'] is None for o in d['opening']))
        self.assertFalse(d['is_current'])
        self.assertFalse(d['can_approve'])
        rows = self.owner.get(API + 'plans/').data['rows']
        self.assertEqual([x['id'] for x in rows], [r.data['id']])
        self.assertIsNone(rows[0]['last_run_at'])

    def test_plan_errors_are_arabic_400s(self):
        self.make_plan()
        cases = [({'name': '  '}, 'اسم'), ({'name': 'موازنة 2027'}, 'بنفس الاسم'), ({'name': 'ب', 'kind': 'zz'}, 'نوع'),
                 ({'name': 'ج', 'base_month': 13}, 'من 1 إلى 12'), ({'name': 'د', 'horizon_months': 99}, '72')]
        for over, word in cases:
            r = self.owner.post(API + 'plans/', {**DATA, **over}, format='json')
            self.assertEqual(r.status_code, 400, over)
            self.assertIn(word, r.data['errors'][0], over)
            self.assertFalse(any(c.isascii() and c.isalpha() for c in r.data['errors'][0]), r.data)
        self.assertEqual(Plan.objects.count(), 1)

    def test_plans_service_raises_arabic_plan_error(self):
        with self.assertRaises(plans.PlanError):
            plans.create({**DATA, 'name': ''}, by=self.owner_p)
        plans.create(DATA, by=self.owner_p)
        with self.assertRaises(plans.PlanError):
            plans.create(DATA, by=self.owner_p)
        p = plans.create({**DATA, 'name': 'أخرى'}, by=self.owner_p)
        with self.assertRaises(plans.PlanError):
            plans.update(p, {'kind': 'nope'}, by=self.owner_p)
        with self.assertRaises(plans.PlanError):
            plans.update(p, {'base_month': 0}, by=self.owner_p)

    def test_patch_and_delete_a_draft(self):
        pid = self.make_plan()
        r = self.owner.patch(f'{API}plans/{pid}/', {'note': 'ملاحظة', 'horizon_months': 24}, format='json')
        self.assertEqual((r.status_code, r.data['note'], r.data['horizon_months']), (200, 'ملاحظة', 24))
        self.assertEqual(self.owner.delete(f'{API}plans/{pid}/').status_code, 204)
        self.assertFalse(Plan.objects.exists())
        self.assertEqual(self.owner.get(f'{API}plans/{pid}/').status_code, 404)

    def test_assumption_upsert_and_delete(self):
        pid = self.make_plan()
        r = self.owner.put(f'{API}plans/{pid}/assumptions/', ASSUMP, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.owner.put(f'{API}plans/{pid}/assumptions/', {**ASSUMP, 'value': '12'}, format='json')
        rows = self.owner.get(f'{API}plans/{pid}/').data['assumptions']
        self.assertEqual([(a['key'], a['value']) for a in rows], [('sales_growth_pct', '12.0000')])
        bad = self.owner.put(f'{API}plans/{pid}/assumptions/', {**ASSUMP, 'note': ''}, format='json')
        self.assertEqual(bad.status_code, 400)
        self.assertIn('errors', bad.data)
        self.assertEqual(self.owner.delete(f'{API}plans/{pid}/assumptions/{rows[0]["id"]}/').status_code, 204)
        self.assertEqual(PlanAssumption.objects.count(), 0)
        self.assertEqual(self.owner.delete(f'{API}plans/{pid}/assumptions/{rows[0]["id"]}/').status_code, 404)

    def test_event_crud_validates_per_kind(self):
        pid = self.make_plan()
        bad = self.owner.post(f'{API}plans/{pid}/events/', DRAW, format='json')
        self.assertEqual(bad.status_code, 400)
        self.assertIn('errors', bad.data)                     # a term loan draw without a tenor
        self.assertEqual(PlanEvent.objects.count(), 0)
        ok = self.owner.post(f'{API}plans/{pid}/events/', {**DRAW, 'tenor_months': 24}, format='json')
        self.assertEqual(ok.status_code, 201, ok.content)
        eid = ok.data['id']
        r = self.owner.patch(f'{API}plans/{pid}/events/{eid}/', {'tenor_months': 36}, format='json')
        self.assertEqual((r.status_code, r.data['tenor_months']), (200, 36))
        self.assertEqual(self.owner.delete(f'{API}plans/{pid}/events/{eid}/').status_code, 204)
        self.assertEqual(PlanEvent.objects.count(), 0)

    def test_event_with_a_text_amount_is_a_400(self):
        pid = self.make_plan()
        for field in ('amount', 'life_months', 'year', 'month', 'upfront_fee', 'mature_sales'):
            r = self.owner.post(f'{API}plans/{pid}/events/', {**CAPEX, field: 'abc'}, format='json')
            self.assertEqual(r.status_code, 400, (field, r.content))
            self.assertIn('errors', r.data)
        for bad in ('Infinity', '-Infinity', 'NaN', '1e999999999', 10 ** 13, True):
            for field in ('amount', 'life_months', 'rate_pct'):
                r = self.owner.post(f'{API}plans/{pid}/events/', {**CAPEX, field: bad}, format='json')
                self.assertEqual(r.status_code, 400, (field, bad, r.content))
                self.assertTrue(any('؀' <= c <= 'ۿ' for c in str(r.data['errors'])), (field, bad))
        self.assertEqual(PlanEvent.objects.count(), 0)

    def test_opening_put_and_clear(self):
        pid = self.make_plan()
        r = self.owner.put(f'{API}plans/{pid}/opening/cash/', {'amount': '1500.5'}, format='json')
        self.assertEqual((r.status_code, r.data['amount'], r.data['source']), (200, '1500.50', 'entered'))
        d = self.owner.get(f'{API}plans/{pid}/').data
        self.assertEqual(next(o for o in d['opening'] if o['code'] == 'cash')['amount'], '1500.50')
        self.assertEqual(self.owner.put(f'{API}plans/{pid}/opening/cash/', {'amount': None},
                                        format='json').data['amount'], None)
        self.assertEqual(PlanOpening.objects.count(), 0)
        self.assertEqual(self.owner.put(f'{API}plans/{pid}/opening/nope/', {'amount': '1'},
                                        format='json').status_code, 400)
        self.assertEqual(self.owner.put(f'{API}plans/{pid}/opening/cash/', {'amount': 'abc'},
                                        format='json').status_code, 400)
        self.assertEqual(self.owner.put(f'{API}plans/{pid}/opening/cash/', {}, format='json').status_code, 400)

    def test_non_dict_bodies_are_400(self):
        pid = self.make_plan()
        eid = self.owner.post(f'{API}plans/{pid}/events/', CAPEX, format='json').data['id']
        for method, path in (('post', 'plans/'), ('patch', f'plans/{pid}/'),
                             ('put', f'plans/{pid}/assumptions/'), ('post', f'plans/{pid}/events/'),
                             ('patch', f'plans/{pid}/events/{eid}/'), ('put', f'plans/{pid}/opening/cash/')):
            for body in ([1, 2], 'text', 5):
                r = getattr(self.owner, method)(API + path, data=body, format='json')
                self.assertEqual(r.status_code, 400, (method, path, body))
        self.assertEqual(Plan.objects.count(), 1)
        self.assertEqual(PlanEvent.objects.count(), 1)

    def test_plan_meta_lists_keys_and_branches(self):
        from apps.bi.models import BranchHistory
        BranchHistory.objects.create(branch=self.branch, opened=date(2020, 1, 1))
        m = self.owner.get(API + 'plan-meta/').data
        keys = {k['key']: k for k in m['keys']}
        self.assertEqual(set(keys), set(pa.KEYS))
        self.assertTrue(keys['sales_growth_pct']['branch'])
        self.assertFalse(keys['tax_rate_pct']['branch'])
        self.assertEqual(keys['tax_rate_pct']['default'], '22.5')
        self.assertEqual(keys['stock_days']['unit'], 'days')
        self.assertEqual({x['code'] for x in m['line_codes']}, set(pa.LINE_CODES))
        self.assertEqual([x['value'] for x in m['modes']], list(pa.LINE_MODES))
        self.assertEqual({x['value'] for x in m['event_kinds']},
                         {'branch_open', 'branch_close', 'capex', 'facility_draw'})
        self.assertEqual(len(m['opening_lines']), 11)
        self.assertEqual(m['branches'], [{'id': self.branch.pk, 'name': 'فرع أ'}])
        self.assertTrue(all(any('؀' <= c <= 'ۿ' for c in x['label']) for x in m['keys'] if 'label' in x))


class RunTests(ApiBase):
    def test_run_returns_problems_when_blocked(self):
        pid = self.make_plan()
        r = self.do_run(pid)
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.data['results'])
        self.assertIsNone(r.data['run_id'])
        self.assertTrue(any(p['level'] == 'blocks_all' for p in r.data['problems']))
        self.assertEqual(PlanRun.objects.count(), 0)

    def test_run_stores_and_reuses(self):
        self.seed_actuals()
        pid = self.make_plan()
        r1, r2 = self.do_run(pid), self.do_run(pid)
        self.assertEqual((r1.status_code, r1.data['reused'], r2.data['reused']), (200, False, True))
        self.assertEqual(PlanRun.objects.count(), 1)
        self.assertEqual(r1.data['results'], r2.data['results'])
        self.assertEqual(r1.data['run_id'], r2.data['run_id'])
        self.assertEqual(r1.data['inputs_hash'], r2.data['inputs_hash'])
        self.assertIsNotNone(r1.data['results']['pl'])
        self.owner.put(f'{API}plans/{pid}/assumptions/', ASSUMP, format='json')
        r3 = self.do_run(pid)
        self.assertFalse(r3.data['reused'])
        self.assertNotEqual(r3.data['inputs_hash'], r1.data['inputs_hash'])
        self.assertEqual(PlanRun.objects.count(), 2)
        runs = AuditLog.objects.filter(action='bi_plan_run').order_by('id')
        self.assertEqual([a.new_data['reused'] for a in runs], [False, True, False])
        self.assertEqual(runs[0].new_data['inputs_hash'], r1.data['inputs_hash'])

    def test_results_is_current_flag(self):
        self.seed_actuals()
        pid = self.make_plan()
        self.assertEqual(self.owner.get(f'{API}plans/{pid}/results/').status_code, 404)
        self.do_run(pid)
        r = self.owner.get(f'{API}plans/{pid}/results/')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data['is_current'])
        self.assertIsNotNone(r.data['results']['pl'])
        self.assertTrue(self.owner.get(f'{API}plans/{pid}/').data['is_current'])
        self.owner.put(f'{API}plans/{pid}/assumptions/', ASSUMP, format='json')
        self.assertFalse(self.owner.get(f'{API}plans/{pid}/results/').data['is_current'])
        self.assertFalse(self.owner.get(f'{API}plans/{pid}/').data['is_current'])

    def test_detail_returns_the_current_problems(self):
        pid = self.make_plan()                         # no actuals at all
        d = self.owner.get(f'{API}plans/{pid}/').data
        self.assertTrue(any(p['level'] == 'blocks_all' and p['text'] for p in d['problems']))
        self.seed_actuals()
        self.assertFalse(any(p['level'] == 'blocks_all' for p in self.owner.get(f'{API}plans/{pid}/').data['problems']))

    def test_engine_error_is_a_problem_not_a_500(self):
        self.seed_actuals()
        pid = self.make_plan()
        with mock.patch('apps.bi.plan_engine.run', side_effect=plan_engine.EngineError('الميزانية لا تتوازن')):
            r = self.do_run(pid)
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.data['results'])
        self.assertIsNone(r.data['run_id'])
        p = next(p for p in r.data['problems'] if p['code'] == 'engine_error')
        self.assertEqual(p['level'], 'blocks_all')
        self.assertIn('الميزانية لا تتوازن', p['text'])
        self.assertEqual(PlanRun.objects.count(), 0)

    def test_run_plan_accepts_the_plan_and_lists_last_run(self):
        self.seed_actuals()
        pid = self.make_plan()
        out = plan_runs.run_plan(Plan.objects.get(pk=pid), by=self.owner_p)
        self.assertEqual(plan_runs.latest(Plan.objects.get(pk=pid)).id, out['run_id'])
        self.assertIsNotNone(self.owner.get(API + 'plans/').data['rows'][0]['last_run_at'])

    def test_list_last_run_is_the_pinned_run_for_an_approved_plan(self):
        self.seed_actuals()
        pid = self.make_plan()
        self.do_run(pid)
        self.owner.post(f'{API}plans/{pid}/approve/', {}, format='json')
        plan = Plan.objects.get(pk=pid)
        pinned = plan.approved_run
        PlanRun.objects.create(plan=plan, inputs_hash='x' * 64, inputs={}, results={}, engine_version=1)
        self.assertGreater(PlanRun.objects.exclude(pk=pinned.pk).get().ran_at, pinned.ran_at)
        row = self.owner.get(API + 'plans/').data['rows'][0]
        self.assertEqual(row['last_run_at'], pinned.ran_at)

    def test_run_with_a_real_term_loan_balances(self):
        self.seed_actuals()
        Facility.objects.create(code='tl', lender='Bank', kind='term_loan', limit=D('1200000'),
                                principal=D('1200000'), rate_type='fixed', fixed_rate=D('20'),
                                start=date(2026, 1, 1), tenor_months=24, grace_months=0,
                                repayment='equal_principal', payment_day=5)
        pid = self.make_plan()
        opening = {'cash': '1000000', 'inventory': '450000', 'receivables': '300000', 'other_current_assets': '0',
                   'fixed_assets_net': '500000', 'other_assets': '0', 'payables': '450000',
                   'short_term_debt': '600000', 'long_term_debt': '50000', 'other_liabilities': '0',
                   'equity': '1150000'}
        for code, amount in opening.items():
            self.assertEqual(self.owner.put(f'{API}plans/{pid}/opening/{code}/', {'amount': amount},
                                            format='json').status_code, 200, code)
        for key, value in (('stock_days', '60'), ('receivable_days', '30'), ('supplier_days', '45')):
            r = self.owner.put(f'{API}plans/{pid}/assumptions/', {'key': key, 'year': 2027, 'month': 0,
                                                                  'value': value, 'note': 'سبب'}, format='json')
            self.assertEqual(r.status_code, 200, r.content)
        r = self.do_run(pid)
        self.assertEqual(r.status_code, 200)
        self.assertFalse([p for p in r.data['problems'] if p['code'] == 'engine_error'], r.data['problems'])
        res = r.data['results']
        self.assertIsNotNone(res, r.data['problems'])
        self.assertFalse(res['locked'])
        b = res['balance']
        self.assertIsNotNone(b)
        for t in range(12):
            assets = sum(D(b[c][t]) for c in ('cash', 'inventory', 'receivables', 'other_current_assets',
                                              'fixed_assets_net', 'other_assets'))
            other = sum(D(b[c][t]) for c in ('payables', 'short_term_debt', 'long_term_debt', 'other_liabilities',
                                             'equity'))
            self.assertLessEqual(abs(assets - other), D('0.05'), t)


class LifecycleApiTests(ApiBase):
    def approved_plan(self):
        self.seed_actuals()
        pid = self.make_plan()
        self.do_run(pid)
        r = self.owner.post(f'{API}plans/{pid}/approve/', {}, format='json')
        self.assertEqual((r.status_code, r.data['status']), (200, 'approved'), r.content)
        return pid

    def test_approve_needs_current_run_and_owner(self):
        self.seed_actuals()
        pid = self.make_plan()
        self.do_run(pid)
        r = self.acc.post(f'{API}plans/{pid}/approve/', {}, format='json')
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.acc.post(f'{API}plans/{pid}/lock/', {}, format='json').status_code, 403)
        self.owner.put(f'{API}plans/{pid}/assumptions/', ASSUMP, format='json')      # the run is now stale
        self.assertFalse(self.owner.get(f'{API}plans/{pid}/').data['can_approve'])
        r = self.owner.post(f'{API}plans/{pid}/approve/', {}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('errors', r.data)
        self.assertEqual(Plan.objects.get(pk=pid).status, 'draft')
        self.do_run(pid)
        self.assertTrue(self.owner.get(f'{API}plans/{pid}/').data['can_approve'])
        r = self.owner.post(f'{API}plans/{pid}/approve/', {}, format='json')
        self.assertEqual((r.status_code, r.data['status']), (200, 'approved'))
        self.assertEqual(r.data['approved_by'], self.owner_p.full_name)

    def test_writes_refused_after_approval(self):
        pid = self.approved_plan()
        ev = PlanEvent.objects.create(plan_id=pid, kind='capex', year=2027, month=2, label='م', amount=D('1'),
                                      life_months=12, note='x')
        a = PlanAssumption.objects.create(plan_id=pid, key='inflation_pct', year=2027, month=0, value=D('5'),
                                          note='x')
        counts = (PlanAssumption.objects.count(), PlanEvent.objects.count(), PlanOpening.objects.count())
        for method, path, body in (
                ('put', f'plans/{pid}/assumptions/', ASSUMP), ('post', f'plans/{pid}/events/', CAPEX),
                ('patch', f'plans/{pid}/events/{ev.id}/', {'note': 'y'}),
                ('put', f'plans/{pid}/opening/cash/', {'amount': '5'}),
                ('patch', f'plans/{pid}/', {'note': 'y'}), ('delete', f'plans/{pid}/', None),
                ('delete', f'plans/{pid}/events/{ev.id}/', None),
                ('delete', f'plans/{pid}/assumptions/{a.id}/', None)):
            kw = {} if body is None else {'data': body, 'format': 'json'}
            r = getattr(self.owner, method)(API + path, **kw)
            self.assertEqual(r.status_code, 400, (method, path))
            self.assertIn('errors', r.data)
        self.assertEqual((PlanAssumption.objects.count(), PlanEvent.objects.count(),
                          PlanOpening.objects.count()), counts)
        self.assertTrue(Plan.objects.filter(pk=pid).exists())

    def test_revise_and_lock_flow(self):
        pid = self.approved_plan()
        r = self.owner.post(f'{API}plans/{pid}/revise/', {}, format='json')
        self.assertEqual((r.status_code, r.data['version'], r.data['status'], r.data['parent']),
                         (201, 2, 'draft', pid))
        v2 = r.data['id']
        self.assertEqual(self.owner.post(f'{API}plans/{pid}/revise/', {}, format='json').status_code, 400)
        self.assertEqual(self.do_run(v2).status_code, 200)
        r = self.owner.post(f'{API}plans/{v2}/approve/', {}, format='json')
        self.assertEqual((r.status_code, r.data['status']), (200, 'approved'), r.content)
        self.assertEqual(Plan.objects.get(pk=pid).status, 'locked')
        self.assertEqual(self.owner.post(f'{API}plans/{pid}/lock/', {}, format='json').status_code, 400)
        r = self.owner.post(f'{API}plans/{v2}/lock/', {}, format='json')
        self.assertEqual((r.status_code, r.data['status']), (200, 'locked'))


OPENING = {'cash': '1000000', 'inventory': '450000', 'receivables': '300000', 'other_current_assets': '0',
           'fixed_assets_net': '500000', 'other_assets': '0', 'payables': '450000', 'short_term_debt': '0',
           'long_term_debt': '0', 'other_liabilities': '0', 'equity': '1800000'}


class ShownRunTests(ApiBase):
    def growth(self, pid, value):
        r = self.owner.put(f'{API}plans/{pid}/assumptions/', {**ASSUMP, 'value': value}, format='json')
        self.assertEqual(r.status_code, 200, r.content)

    def sales(self, data):
        return data['results']['pl']['total']['net_sales'][0]

    def test_going_back_to_an_earlier_input_shows_that_run(self):
        self.seed_actuals()
        pid = self.make_plan()
        self.growth(pid, '10')
        a = self.do_run(pid)
        self.growth(pid, '15')
        b = self.do_run(pid)
        self.growth(pid, '10')
        again = self.do_run(pid)
        self.assertTrue(again.data['reused'])
        self.assertEqual(again.data['run_id'], a.data['run_id'])
        self.assertNotEqual(a.data['run_id'], b.data['run_id'])
        res = self.owner.get(f'{API}plans/{pid}/results/')
        self.assertEqual((res.data['run_id'], res.data['is_current']), (a.data['run_id'], True))
        self.assertEqual(self.sales(res.data), '110000.00')
        d = self.owner.get(f'{API}plans/{pid}/').data
        self.assertTrue(d['is_current'])
        self.assertTrue(d['can_approve'])

    def test_stale_draft_shows_the_newest_run_and_is_not_current(self):
        self.seed_actuals()
        pid = self.make_plan()
        self.growth(pid, '10')
        self.do_run(pid)
        self.growth(pid, '15')
        res = self.owner.get(f'{API}plans/{pid}/results/')
        self.assertFalse(res.data['is_current'])
        self.assertEqual(self.sales(res.data), '110000.00')

    def test_approval_pins_the_run_and_blocks_new_runs(self):
        self.seed_actuals()
        pid = self.make_plan()
        self.growth(pid, '10')
        run = self.do_run(pid)
        r = self.owner.post(f'{API}plans/{pid}/approve/', {}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        plan = Plan.objects.get(pk=pid)
        self.assertEqual(plan.approved_run_id, run.data['run_id'])
        row = AuditLog.objects.filter(action='bi_plan_status_changed', object_id=str(pid)).order_by('-id').first()
        self.assertEqual(row.new_data['inputs_hash'], run.data['inputs_hash'])
        self.assertEqual(row.new_data['run_id'], run.data['run_id'])
        ActualMonth.objects.filter(year=2026, month=1, branch=self.branch, line__code='net_sales').update(
            amount=D('999999'))
        runs, audits = PlanRun.objects.count(), AuditLog.objects.filter(action='bi_plan_run').count()
        again = self.do_run(pid)
        self.assertEqual((again.status_code, again.data['reused'], again.data['problems']), (200, True, []))
        self.assertEqual(again.data['run_id'], run.data['run_id'])
        self.assertEqual(self.sales(again.data), '110000.00')
        self.assertEqual(PlanRun.objects.count(), runs)
        self.assertEqual(AuditLog.objects.filter(action='bi_plan_run').count(), audits)
        res = self.owner.get(f'{API}plans/{pid}/results/')
        self.assertEqual((res.data['run_id'], res.data['is_current'], self.sales(res.data)),
                         (run.data['run_id'], True, '110000.00'))
        d = self.owner.get(f'{API}plans/{pid}/').data
        self.assertEqual((d['is_current'], d['problems'], d['can_approve']), (True, [], False))


class DaysDefaultEndToEndTests(ApiBase):
    def test_base_month_days_unlock_the_balance_block(self):
        self.seed_actuals()
        for field, amount in (('inventory', '450000'), ('receivables', '300000'), ('payables', '450000')):
            WorkingCapitalFigure.objects.create(year=2026, month=12, field=field, amount=D(amount),
                                                source='entered')
        pid = self.make_plan()
        for code, amount in OPENING.items():
            self.assertEqual(self.owner.put(f'{API}plans/{pid}/opening/{code}/', {'amount': amount},
                                            format='json').status_code, 200)
        r = self.do_run(pid)
        self.assertFalse([p for p in r.data['problems'] if p['level'] == 'blocks_all'], r.data['problems'])
        res = r.data['results']
        self.assertEqual(res['locked'], [])
        self.assertIsNotNone(res['balance'])
        self.assertTrue({'stock_days', 'receivable_days', 'supplier_days'} <= {d['key'] for d in res['defaults_used']})


class OpeningToleranceApiTests(ApiBase):
    def test_off_by_forty_cents_locks_with_opening_incomplete(self):
        self.seed_actuals()
        pid = self.make_plan()
        for code, amount in {**OPENING, 'equity': '1800000.40'}.items():
            self.owner.put(f'{API}plans/{pid}/opening/{code}/', {'amount': amount}, format='json')
        d = self.owner.get(f'{API}plans/{pid}/').data
        self.assertFalse(d['opening_status']['balanced'])
        self.assertEqual(D(d['opening_status']['difference']), D('0.40'))
        r = self.do_run(pid)
        self.assertFalse([p for p in r.data['problems'] if p['code'] == 'engine_error'])
        res = r.data['results']
        self.assertIn('opening_incomplete', res['locked'])
        self.assertEqual((res['cash_flow'], res['balance'], res['ratios']), (None, None, None))


class GuardsApiTests(ApiBase):
    def test_base_year_typo_is_a_400_in_arabic(self):
        r = self.owner.post(API + 'plans/', {**DATA, 'base_year': 20266}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('2020', r.data['errors'][0])
        self.assertEqual(Plan.objects.count(), 0)

    def test_basis_change_with_children_is_a_400(self):
        pid = self.make_plan()
        self.owner.put(f'{API}plans/{pid}/assumptions/', ASSUMP, format='json')
        r = self.owner.patch(f'{API}plans/{pid}/', {'horizon_months': 24}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('errors', r.data)

    def test_non_string_note_is_a_400(self):
        pid = self.make_plan()
        r = self.owner.put(f'{API}plans/{pid}/assumptions/', {**ASSUMP, 'note': 5}, format='json')
        self.assertEqual(r.status_code, 400)
        r = self.owner.post(f'{API}plans/{pid}/events/', {**CAPEX, 'note': 5}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_child_ids_of_another_plan_are_404(self):
        a, b = self.make_plan(), self.make_plan(name='أخرى')
        self.owner.put(f'{API}plans/{a}/assumptions/', ASSUMP, format='json')
        aid = PlanAssumption.objects.get(plan_id=a).id
        eid = self.owner.post(f'{API}plans/{a}/events/', CAPEX, format='json').data['id']
        self.assertEqual(self.owner.delete(f'{API}plans/{b}/assumptions/{aid}/').status_code, 404)
        self.assertEqual(self.owner.patch(f'{API}plans/{b}/events/{eid}/', {'note': 'y'}, format='json').status_code, 404)
        self.assertEqual(self.owner.delete(f'{API}plans/{b}/events/{eid}/').status_code, 404)
        self.assertEqual((PlanAssumption.objects.count(), PlanEvent.objects.count()), (1, 1))

    def test_blocks_balance_run_returns_null_blocks(self):
        self.seed_actuals()
        pid = self.make_plan()
        res = self.do_run(pid).data['results']
        self.assertIn('opening_incomplete', res['locked'])
        self.assertEqual((res['cash_flow'], res['balance'], res['ratios']), (None, None, None))
        self.assertIsNotNone(res['pl'])


class ShiftsAndStressApiTests(ApiBase):
    """S3b Task 7: the shifts and stress endpoints."""

    def run_plan(self):
        self.seed_actuals()
        pid = self.make_plan()
        self.assertEqual(self.do_run(pid).status_code, 200)
        return pid

    def stress(self, pid, tail, client=None):
        return (client or self.owner).get(f'{API}plans/{pid}/stress/{tail}')

    def test_five_calls_need_both_locks(self):
        pid = self.make_plan()
        routes = [('get', f'plans/{pid}/shifts/', None),
                  ('put', f'plans/{pid}/shifts/', {'scenario': 'low', 'values': {'stock_days': '5'}}),
                  ('get', f'plans/{pid}/stress/scenarios/', None),
                  ('get', f'plans/{pid}/stress/sweep/?metric=net_profit', None),
                  ('get', f'plans/{pid}/stress/grid/?x=stock_days&y=rate_pct&metric=net_profit', None)]
        for method, path, body in routes:
            for who in (self.nogrant, self.ph):
                kw = {} if body is None else {'data': body, 'format': 'json'}
                self.assertEqual(getattr(who, method)(API + path, **kw).status_code, 403, (who, method, path))

    def test_shifts_round_trip_and_keys(self):
        pid = self.make_plan()
        r = self.owner.get(f'{API}plans/{pid}/shifts/')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.data['editable'])
        self.assertEqual(r.data['low']['sales_growth_pct'], '-5')
        self.assertEqual({k['key'] for k in r.data['keys']}, set(r.data['low']))
        self.assertEqual(set(r.data['keys'][0]), {'key', 'label', 'unit', 'step'})
        put_ = self.owner.put(f'{API}plans/{pid}/shifts/', {'scenario': 'high', 'values': {'stock_days': '7'}},
                              format='json')
        self.assertEqual(put_.status_code, 200, put_.content)
        again = self.owner.get(f'{API}plans/{pid}/shifts/').data
        self.assertEqual(again['high']['stock_days'], '7')
        self.assertEqual(put_.data, again)
        self.assertEqual(self.owner.get(f'{API}plans/999999/shifts/').status_code, 404)

    def test_shifts_put_cleared_field_is_zero(self):
        pid = self.make_plan()
        r = self.owner.put(f'{API}plans/{pid}/shifts/', {'scenario': 'low', 'values': {'stock_days': '', 'rate_pct': '1'}},
                           format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data['low']['stock_days'], '0')
        self.assertEqual(r.data['low']['rate_pct'], '1')

    def test_shifts_put_errors_are_arabic_400s(self):
        pid = self.make_plan()
        for body in ({'scenario': 'mid', 'values': {}}, {'scenario': 'low', 'values': {'zz': '1'}},
                     {'scenario': 'low', 'values': {'stock_days': 'abc'}}):
            r = self.owner.put(f'{API}plans/{pid}/shifts/', body, format='json')
            self.assertEqual(r.status_code, 400, body)
            self.assertFalse(any(c.isascii() and c.isalpha() for c in r.data['detail']), r.data)
        self.assertEqual(self.owner.put(f'{API}plans/{pid}/shifts/', [1], format='json').status_code, 400)

    def test_shifts_refused_on_an_approved_plan(self):
        self.seed_actuals()
        pid = self.make_plan()
        self.do_run(pid)
        self.assertEqual(self.owner.post(f'{API}plans/{pid}/approve/', {}, format='json').status_code, 200)
        self.assertFalse(self.owner.get(f'{API}plans/{pid}/shifts/').data['editable'])
        r = self.owner.put(f'{API}plans/{pid}/shifts/', {'scenario': 'low', 'values': {'stock_days': '5'}},
                           format='json')
        self.assertEqual(r.status_code, 400, r.content)
        self.assertIn('detail', r.data)

    def test_scenarios_three_rows_in_order(self):
        pid = self.run_plan()
        r = self.stress(pid, 'scenarios/')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual([x['scenario'] for x in r.data['rows']], ['low', 'base', 'high'])
        self.assertTrue(r.data['is_current'])
        self.assertIn('net_profit', r.data['metrics_available'])
        self.assertEqual(r.data['run_id'], Plan.objects.get(pk=pid).runs.get().id)

    def test_no_run_is_409(self):
        pid = self.make_plan()
        for tail in ('scenarios/', 'sweep/?metric=net_profit', 'grid/?x=stock_days&y=rate_pct&metric=net_profit'):
            r = self.stress(pid, tail)
            self.assertEqual(r.status_code, 409, tail)
            self.assertEqual(r.data['detail'], 'شغّل الخطة أولًا')
        self.assertEqual(self.stress(999999, 'scenarios/').status_code, 404)

    def test_sweep_and_grid_validation(self):
        pid = self.run_plan()
        ok = self.stress(pid, 'sweep/')                      # metric defaults to net_profit
        self.assertEqual((ok.status_code, ok.data['metric']), (200, 'net_profit'), ok.content)
        self.assertEqual(ok.data['run_id'], Plan.objects.get(pk=pid).runs.get().id)
        self.assertTrue(ok.data['is_current'])
        bad = self.stress(pid, 'sweep/?metric=nope')
        self.assertEqual(bad.status_code, 400)
        self.assertIn('detail', bad.data)
        same = self.stress(pid, 'grid/?x=stock_days&y=stock_days&metric=net_profit')
        self.assertEqual(same.status_code, 400)
        self.assertEqual(self.stress(pid, 'grid/?x=zz&y=stock_days').status_code, 400)

    def test_grid_centre_equals_the_base_metric(self):
        pid = self.run_plan()
        sc = self.stress(pid, 'scenarios/').data['rows'][1]
        g = self.stress(pid, 'grid/?x=sales_growth_pct&y=gross_margin_pct&metric=net_profit')
        self.assertEqual(g.status_code, 200, g.content)
        self.assertEqual(g.data['cells'][2][2], sc['metrics']['net_profit'])
        self.assertEqual(g.data['run_id'], Plan.objects.get(pk=pid).runs.get().id)

    def test_approved_plan_answers_from_its_pinned_run(self):
        pid = self.run_plan()
        self.assertEqual(self.owner.post(f'{API}plans/{pid}/approve/', {}, format='json').status_code, 200)
        before = self.stress(pid, 'scenarios/').data
        Facility.objects.create(code='late', lender='Bank', kind='term_loan', limit=D('900000'),
                                principal=D('900000'), rate_type='fixed', fixed_rate=D('25'),
                                start=date(2026, 6, 1), tenor_months=24, grace_months=0,
                                repayment='equal_principal', payment_day=5)
        ActualMonth.objects.filter(year=2026, month=1, line__code='net_sales').update(amount=D('999999'))
        after = self.stress(pid, 'scenarios/').data
        self.assertEqual(after, before)
        self.assertTrue(after['is_current'])

    def test_stored_engine_one_run_works_without_covenants(self):
        self.seed_actuals()
        Facility.objects.create(code='old', lender='Bank', kind='term_loan', limit=D('600000'),
                                principal=D('600000'), rate_type='fixed', fixed_rate=D('20'),
                                start=date(2026, 1, 1), tenor_months=24, grace_months=0,
                                repayment='equal_principal', payment_day=5)   # no facility = vacuously checked
        pid = self.make_plan()
        plan = Plan.objects.get(pk=pid)
        inputs, _ = plan_inputs.build(plan)
        old = {k: v for k, v in inputs.items() if k not in ('shifts', 'base_estimates', 'closed_branches')}
        old['facilities'] = [{k: v for k, v in f.items() if k not in ('covenants', 'limit')}
                             for f in old.get('facilities', [])]
        run = PlanRun.objects.create(plan=plan, inputs_hash=plan_inputs.inputs_hash(inputs), inputs=old,
                                     results={}, engine_version=1)
        plan.status = 'approved'
        plan.approved_run = run
        plan.save()
        r = self.stress(pid, 'scenarios/')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(len(r.data['rows']), 3)
        for row in r.data['rows']:
            self.assertFalse(row['breaks']['covenants_checked'])
