"""An empty selection never means "all" on the reconciliation SOFTECH bulk write (wave 2b, T1)."""
from unittest import mock

from django.test import TestCase

from apps.tests.factories import make_user
from apps.tests.security.fixtures import bearer_client, seed_code_matrix
from core.middleware import module_access

URL = '/api/finance/reconciliation/allocations/bulk-write-softech/'
DETAIL = 'لا توجد صفوف محددة للكتابة'


class BulkWriteSelectionGuardTests(TestCase):
    def setUp(self):
        seed_code_matrix()
        self.addCleanup(module_access.clear_cache)
        self.api = bearer_client(make_user('rw_admin', role='admin', access_all=True)[0])
        p1 = mock.patch('apps.finance.recon_writer.writer_enabled', return_value=True)
        p1.start()
        self.addCleanup(p1.stop)
        p2 = mock.patch('config.sybase.get_sybase_connection')
        self.conn = p2.start()
        self.addCleanup(p2.stop)

    def _refused(self, body):
        r = self.api.post(URL, body, format='json')
        self.assertEqual(r.status_code, 400, r.content)
        self.assertEqual(r.json()['detail'], DETAIL)
        self.conn.assert_not_called()

    def test_empty_candidate_ids_refused(self):
        self._refused({'candidate_ids': []})

    def test_non_digit_candidate_ids_refused(self):
        self._refused({'candidate_ids': ['x', 'y']})

    def test_string_candidate_ids_refused(self):
        # a string is never iterated into digits ("123" -> 1, 2, 3)
        self._refused({'candidate_ids': '123'})

    def test_int_candidate_ids_refused(self):
        self._refused({'candidate_ids': 5})

    def test_no_ids_and_no_all_refused(self):
        self._refused({})

    def test_all_false_refused(self):
        self._refused({'all': False})

    def test_all_true_keeps_scope_behaviour(self):
        r = self.api.post(URL, {'all': True}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.conn.assert_called_once()
        self.assertEqual(r.json()['written'], 0)

    def test_ticked_ids_still_work(self):
        r = self.api.post(URL, {'candidate_ids': [123456]}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
