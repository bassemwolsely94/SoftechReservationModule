from django.test import TestCase, override_settings
from django.utils import timezone

from apps.softech_parallel.models import ParityCase, WriterBranchGate
from apps.users.models import RoleModuleAccess
from core.middleware import module_access
from apps.tests.factories import make_admin, make_branch, make_salesperson, make_supervisor

F = 'INVOICE_WRITER_ENABLED'
GATES = '/api/softech-parallel/gates/'
SWITCH = '/api/softech-parallel/gates/switch/'
PARITY = '/api/softech-parallel/parity-cases/'


class ApiBase(TestCase):
    def setUp(self):
        self.branch = make_branch(softech_id='130')
        _, self.admin, self.admin_c = make_admin()
        _, self.sup, self.sup_c = make_supervisor()
        _, self.sales, self.sales_c = make_salesperson()
        # the matrix is unseeded in tests (fails open) — seed the 'sync' module like production
        for role, allowed in (('supervisor', True), ('salesperson', False)):
            for action in ('view', 'edit'):
                RoleModuleAccess.objects.update_or_create(
                    role=role, module='sync', action=action, defaults={'is_allowed': allowed})
        module_access.clear_cache()
        self.addCleanup(module_access.clear_cache)


class GatesListTests(ApiBase):
    def test_list_requires_sync_view(self):
        WriterBranchGate.objects.create(flag=F, branch=self.branch)
        self.assertEqual(self.sales_c.get(GATES).status_code, 403)
        resp = self.admin_c.get(GATES)
        self.assertEqual(resp.status_code, 200)
        row = resp.data['results'][0]
        self.assertEqual(row['flag'], F)
        self.assertEqual(row['branch_code'], '130')
        self.assertFalse(row['is_on'])
        self.assertIn('protects', row)
        with override_settings(WRITER_INSTANCE=True, INVOICE_WRITER_ENABLED=True):
            self.assertTrue(self.admin_c.get(GATES).data['results'][0]['global_on'])
        self.assertFalse(self.admin_c.get(GATES).data['results'][0]['global_on'])

    def test_only_registered_flags_with_rows(self):
        WriterBranchGate.objects.create(flag='NOT_A_FLAG', branch=self.branch)
        self.assertEqual(self.admin_c.get(GATES).data['results'], [])


class SwitchTests(ApiBase):
    def _body(self, **kw):
        return {'flag': F, 'branch_code': '130', 'on': True, 'reason': 'تشغيل تجريبي',
                'owner_signed_off': True, **kw}

    def test_switch_on_admin_only(self):
        self.assertEqual(self.sup_c.post(SWITCH, self._body(), format='json').status_code, 403)
        self.assertFalse(WriterBranchGate.objects.filter(is_on=True).exists())
        resp = self.admin_c.post(SWITCH, self._body(), format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertTrue(WriterBranchGate.objects.get(flag=F, branch=self.branch).is_on)
        self.assertTrue(resp.data['is_on'])

    def test_switch_on_validation_is_400_with_arabic(self):
        resp = self.admin_c.post(SWITCH, self._body(owner_signed_off=False), format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('اعتماد', resp.data['detail'])
        resp = self.admin_c.post(SWITCH, self._body(reason=' '), format='json')
        self.assertEqual(resp.status_code, 400)
        resp = self.admin_c.post(SWITCH, self._body(flag='NOPE'), format='json')
        self.assertEqual(resp.status_code, 400)
        resp = self.admin_c.post(SWITCH, self._body(branch_code='zzz'), format='json')
        self.assertEqual(resp.status_code, 400)

    def test_switch_off_by_supervisor_with_edit(self):
        self.admin_c.post(SWITCH, self._body(), format='json')
        resp = self.sup_c.post(SWITCH, {'flag': F, 'branch_code': '130', 'on': False,
                                        'reason': 'إيقاف'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertFalse(WriterBranchGate.objects.get(flag=F, branch=self.branch).is_on)

    def test_switch_off_denied_without_sync_edit(self):
        resp = self.sales_c.post(SWITCH, {'flag': F, 'branch_code': '130', 'on': False,
                                          'reason': 'x'}, format='json')
        self.assertEqual(resp.status_code, 403)


class ParityTests(ApiBase):
    def _case(self, stamp, status, **kw):
        return ParityCase.objects.create(workflow='purchase', flag=F, branch=self.branch,
                                         stamp=stamp, status=status,
                                         last_checked_at=timezone.now(), **kw)

    def test_parity_cases_filter_and_order(self):
        self._case('a', 'different')
        self._case('b', 'ok')
        self._case('c', 'different')
        resp = self.admin_c.get(PARITY, {'status': 'different'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([r['stamp'] for r in resp.data['results']], ['c', 'a'])
        self.assertEqual(len(self.admin_c.get(PARITY, {'workflow': 'purchase'}).data['results']), 3)
        self.assertEqual(self.admin_c.get(PARITY, {'workflow': 'other'}).data['results'], [])
        self.assertEqual(len(self.admin_c.get(PARITY, {'branch': '130'}).data['results']), 3)
        self.assertEqual(self.sales_c.get(PARITY).status_code, 403)

    def test_parity_cases_never_leak_row_values(self):
        self._case('a', 'different', doc_key={'docno': 'SECRET-DOC'}, differences=[
            {'table': 'stktransm', 'kind': 'value', 'column': 'netvalue',
             'key': {'docno': 'SECRET-KEY'}, 'native': 'SECRET-NATIVE', 'ours': 'SECRET-OURS'}])
        resp = self.admin_c.get(PARITY)
        row = resp.data['results'][0]
        self.assertEqual(row['differences_count'], 1)
        self.assertEqual(row['differences'], [{'table': 'stktransm', 'kind': 'value', 'column': 'netvalue'}])
        self.assertNotIn('SECRET', resp.content.decode('utf-8'))
        self.assertNotIn('doc_key', row)
