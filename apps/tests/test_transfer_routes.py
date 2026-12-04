"""Route table: direct / via HQ per ordered branch pair (default via HQ), API + prepare payload."""
from django.test import TestCase

from apps.audit.models import AuditLog
from apps.branches.models import Branch
from apps.tests.factories import make_branch, make_item, make_user
from apps.transfers import routes
from apps.transfers.models import TransferRequest, TransferRequestItem, TransferRoute

URL = '/api/transfers/routes/'


def _body(*pairs):
    return {'pairs': [{'from': f, 'to': t, 'mode': m} for f, t, m in pairs]}


class RouteTests(TestCase):
    def setUp(self):
        self.b150 = make_branch('فرع 150', '150')
        self.b170 = make_branch('فرع 170', '170')
        self.b140 = make_branch('فرع 140', '140')
        self.closed = make_branch('مغلق', '999')
        Branch.objects.filter(pk=self.closed.pk).update(kind=Branch.KIND_CLOSED)
        _, self.adm, self.adm_c = make_user('rt_adm', role='admin', branch=self.b150, access_all=True)
        _, self.pur, self.pur_c = make_user('rt_pur', role='purchasing', branch=self.b150, access_all=True)
        _, self.ph, self.ph_c = make_user('rt_ph', role='pharmacist', branch=self.b150)

    def _put(self, client, *pairs):
        return client.put(URL, _body(*pairs), format='json')

    def test_default_is_via_hq_and_unset(self):
        self.assertEqual(routes.route_for('150', '170'), 'via_hq')
        r = self.ph_c.get(URL)
        self.assertEqual(r.status_code, 200)
        pairs = {(p['from'], p['to']): p for p in r.json()['pairs']}
        self.assertEqual(len(pairs), 6)   # 3 live branches, ordered pairs; closed one excluded
        self.assertNotIn(('150', '150'), pairs)
        self.assertFalse(any('999' in k for k in pairs))
        self.assertEqual(pairs[('150', '170')]['mode'], 'via_hq')
        self.assertFalse(pairs[('150', '170')]['is_set'])

    def test_get_reports_can_edit_per_role(self):
        self.assertTrue(self.pur_c.get(URL).json()['can_edit'])
        self.assertTrue(self.adm_c.get(URL).json()['can_edit'])
        self.assertFalse(self.ph_c.get(URL).json()['can_edit'])

    def test_editor_sets_direct(self):
        for client in (self.adm_c, self.pur_c):
            r = self._put(client, ('150', '170', 'direct'))
            self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(routes.route_for('150', '170'), 'direct')
        self.assertEqual(routes.route_for('170', '150'), 'via_hq')   # ordered pairs
        got = {(p['from'], p['to']): p for p in self.ph_c.get(URL).json()['pairs']}
        self.assertTrue(got[('150', '170')]['is_set'])
        # first PUT changed it; the second (purchasing, same value) is unchanged -> exactly one row
        logs = AuditLog.objects.filter(action='transfer_route_changed')
        self.assertEqual(logs.count(), 1)
        self.assertEqual(logs.get().changes, {'mode': ['via_hq', 'direct']})
        r = self._put(self.adm_c, ('150', '170', 'via_hq'))
        self.assertEqual(r.json()['changed'], 1)
        self.assertEqual(AuditLog.objects.filter(action='transfer_route_changed').count(), 2)

    def test_pharmacist_cannot_edit_routes(self):
        r = self._put(self.ph_c, ('150', '170', 'direct'))
        self.assertEqual(r.status_code, 403)
        self.assertFalse(TransferRoute.objects.exists())

    def test_invalid_pair_rejects_whole_batch(self):
        for bad in (('150', '150', 'direct'), ('150', '999', 'direct'), ('150', '404', 'direct'),
                    ('150', '170', 'teleport')):
            r = self._put(self.adm_c, ('140', '170', 'direct'), bad)
            self.assertEqual(r.status_code, 400, bad)
            self.assertIn(f'{bad[0]} → {bad[1]}', r.json()['detail'])
        self.assertFalse(TransferRoute.objects.exists())   # the valid pair was not saved either

    def test_routes_path_not_swallowed_by_router(self):
        r = self.ph_c.get(URL)
        self.assertEqual(r.status_code, 200)
        self.assertIn('pairs', r.json())

    def test_prepare_payload_has_route(self):
        item = make_item('صنف', 'IT001')
        tr = TransferRequest.objects.create(requesting_branch=self.b150, supplying_branch=self.b170,
                                            created_by=self.ph, status='draft')
        TransferRequestItem.objects.create(request=tr, item=item, quantity=1)
        from unittest import mock
        with mock.patch('apps.purchasing.isr_fulfillment._live_stock', return_value=({'170': {'IT001': 5.0}}, [], {})):
            before = self.adm_c.get(f'/api/transfers/{tr.id}/prepare/').json()['route']
            self._put(self.adm_c, ('170', '150', 'direct'))
            after = self.adm_c.get(f'/api/transfers/{tr.id}/prepare/').json()['route']
        self.assertEqual(before, {'mode': 'via_hq', 'is_set': False})
        self.assertEqual(after, {'mode': 'direct', 'is_set': True})   # sender 170 -> receiver 150
