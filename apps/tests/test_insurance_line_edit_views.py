"""
Insurance temporary receipt line-edit API (/api/insurance/claims/<id>/softech-lineedit/…).

The service layer (apps/insurance/line_edit_service.py) is monkeypatched throughout — no SOFTECH I/O.
"""
from decimal import Decimal
from unittest import mock

from apps.insurance import models as m
from apps.insurance.models import SoftechLineEditRun, SoftechWritePlan
from apps.insurance.reprice_service import RepriceError
from apps.tests.factories import make_user
from apps.tests.security.fixtures import bearer_client
from apps.tests.perf.budget import assert_budget
from apps.tests.test_insurance_r7 import API, InsuranceR7Base, mk_claim

SVC = 'apps.insurance.line_edit_service'


class LineEditViewTests(InsuranceR7Base):

    def setUp(self):
        super().setUp()
        self.claim = mk_claim(self.sub)
        self.base = f'{API}claims/{self.claim.pk}/softech-lineedit/'

    def _plan(self, claim=None, source='lineedit'):
        return SoftechWritePlan.objects.create(claim=claim or self.claim, source=source,
                                               plan=[{'docno': '9001', 'branch': '160', 'ops': []}])

    def _run(self, **kw):
        kw.setdefault('docnumber', '9001')
        kw.setdefault('branchcode', '160')
        return SoftechLineEditRun.objects.create(claim=self.claim, ops=[{'op': 'omit', 'itemcode': 'A'}],
                                                 net_delta=Decimal('-12.50'), **kw)

    def test_plan_endpoint_read_only(self):
        plan = self._plan()
        with mock.patch(f'{SVC}.preview_line_plan', return_value=plan) as prev, \
                mock.patch(f'{SVC}.line_plan_payload', return_value={'id': plan.pk, 'blocked': False}):
            r = self.api.post(f'{self.base}plan/', {'docno': '9001', 'branch': '160',
                                                    'ops': [{'op': 'omit', 'itemcode': 'A'}]}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json(), {'id': plan.pk, 'blocked': False})
        self.assertEqual(prev.call_args.args[1:4], ('9001', '160', [{'op': 'omit', 'itemcode': 'A'}]))
        self.assertFalse(SoftechLineEditRun.objects.exists())
        with mock.patch(f'{SVC}.preview_line_plan', side_effect=RepriceError('bad')):
            self.assertEqual(self.api.post(f'{self.base}plan/', {}, format='json').status_code, 400)
        with mock.patch(f'{SVC}.preview_line_plan', side_effect=RuntimeError('boom')):
            self.assertEqual(self.api.post(f'{self.base}plan/', {}, format='json').status_code, 502)

    def test_receipt_lines_endpoint(self):
        with mock.patch('apps.insurance.reprice_service.list_receipt_lines', return_value=[{'itemcode': 'A'}]):
            r = self.api.get(f'{self.base}receipt-lines/', {'docno': '9001', 'branch': '160'})
        self.assertEqual(r.json(), {'lines': [{'itemcode': 'A'}]})
        self.assertEqual(self.api.get(f'{self.base}receipt-lines/').status_code, 400)

    def test_apply_endpoint_requires_confirm(self):
        plan = self._plan()
        with mock.patch(f'{SVC}.apply_line_plan', side_effect=RepriceError('اكتب رقم الإيصال')):
            r = self.api.post(f'{self.base}plan/{plan.pk}/apply/', {'confirm_text': ''}, format='json')
        self.assertEqual(r.status_code, 400)
        with mock.patch(f'{SVC}.apply_line_plan', return_value={'run_id': 1, 'net_delta': '-12.50'}) as ap:
            r = self.api.post(f'{self.base}plan/{plan.pk}/apply/', {'confirm_text': '9001', 'reason': 'x'},
                              format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(ap.call_args.kwargs['confirm_text'], '9001')
        self.assertEqual(ap.call_args.kwargs['user'], self.admin_user)
        self.assertTrue(m.InsuranceAuditEvent.objects.filter(claim=self.claim,
                                                             action='softech_line_edit').exists())

    def test_apply_plan_must_belong_to_claim(self):
        other = mk_claim(self.sub, number='R7-OTHER')
        with mock.patch(f'{SVC}.apply_line_plan') as ap:
            r1 = self.api.post(f'{self.base}plan/{self._plan(claim=other).pk}/apply/',
                               {'confirm_text': '9001'}, format='json')
            r2 = self.api.post(f'{self.base}plan/{self._plan(source="date").pk}/apply/',
                               {'confirm_text': '9001'}, format='json')
        self.assertEqual((r1.status_code, r2.status_code), (404, 404))
        ap.assert_not_called()

    def test_runs_endpoint_lists(self):
        run = self._run()
        body = self.api.get(f'{self.base}runs/').json()
        self.assertEqual(len(body), 1)
        self.assertEqual(body[0]['id'], run.pk)
        self.assertEqual(body[0]['net_delta'], '-12.50')
        for k in ('docnumber', 'branch', 'status', 'overlay_active', 'ops', 'applied_at',
                  'softech_reverted_at', 'overlay_reverted_at', 'error', 'sequence'):
            self.assertIn(k, body[0])

    def test_revert_endpoint_target_softech(self):
        run = self._run()
        with mock.patch(f'{SVC}.revert_line_edit', return_value={'ok': True}) as rv:
            r = self.api.post(f'{self.base}runs/{run.pk}/revert/', {'target': 'softech'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(rv.call_args.kwargs['target'], 'softech')
        self.assertEqual(rv.call_args.kwargs['user'], self.admin_user)
        with mock.patch(f'{SVC}.revert_line_edit', return_value={'ok': True}) as rv:
            self.api.post(f'{self.base}runs/{run.pk}/revert/', {}, format='json')
        self.assertEqual(rv.call_args.kwargs['target'], 'both')
        self.assertEqual(self.api.post(f'{self.base}runs/999999/revert/', {}, format='json').status_code, 404)

    def test_revert_endpoint_rejects_bad_target(self):
        run = self._run()
        with mock.patch(f'{SVC}.revert_line_edit') as rv:
            r = self.api.post(f'{self.base}runs/{run.pk}/revert/', {'target': 'overlay'}, format='json')
        self.assertEqual(r.status_code, 400)
        rv.assert_not_called()

    def test_revert_overlay_endpoint(self):
        run = self._run()
        with mock.patch(f'{SVC}.revert_overlay', return_value={'ok': True}) as rv:
            r = self.api.post(f'{self.base}runs/{run.pk}/revert-overlay/', {}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        rv.assert_called_once()
        self.assertEqual(rv.call_args.kwargs['user'], self.admin_user)
        with mock.patch(f'{SVC}.revert_overlay', side_effect=RepriceError('no')):
            r = self.api.post(f'{self.base}runs/{run.pk}/revert-overlay/', {}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_endpoints_require_insurance_permission(self):
        user, _, _ = make_user('ln_pharm', role='pharmacist')
        api = bearer_client(user)
        api.raise_request_exception = False
        run = self._run()
        with mock.patch(f'{SVC}.preview_line_plan') as prev, mock.patch(f'{SVC}.revert_line_edit') as rv:
            codes = [api.post(f'{self.base}plan/', {}, format='json').status_code,
                     api.get(f'{self.base}runs/').status_code,
                     api.post(f'{self.base}runs/{run.pk}/revert/', {}, format='json').status_code]
        self.assertTrue(all(c in (403, 404) for c in codes), codes)
        self.assertIn(403, codes)
        prev.assert_not_called(); rv.assert_not_called()


class LineEditRunsBudgetTests(InsuranceR7Base):

    def test_runs_budget(self):
        claim = mk_claim(self.sub)
        n = [0]

        def grow(k=12):
            for _ in range(k):
                n[0] += 1
                SoftechLineEditRun.objects.create(claim=claim, docnumber=str(9000 + n[0]), branchcode='160')
        grow(2)
        assert_budget(self, 'insurance/claims/softech-lineedit/runs', self.api,
                      f'{API}claims/{claim.pk}/softech-lineedit/runs/', grow=grow, min_rows=12,
                      rows_of=lambda r: len(r.json()))
