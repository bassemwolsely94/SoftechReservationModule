from django.test import TestCase, override_settings
from django.utils import timezone

from apps.branches.models import Branch
from apps.softech_parallel.models import ParityCase, WriterBranchGate
from apps.users.models import RoleModuleAccess
from core.middleware import module_access
from apps.tests.factories import make_admin, make_branch, make_branch2, make_salesperson, make_supervisor, make_user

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
        row = next(r for r in resp.data['results'] if r['flag'] == F)
        self.assertEqual(row['flag'], F)
        self.assertEqual(row['branch_code'], '130')
        self.assertFalse(row['is_on'])
        self.assertIn('protects', row)
        with override_settings(WRITER_INSTANCE=True, INVOICE_WRITER_ENABLED=True):
            self.assertTrue(next(r for r in self.admin_c.get(GATES).data['results'] if r['flag'] == F)['global_on'])
        self.assertFalse(next(r for r in self.admin_c.get(GATES).data['results'] if r['flag'] == F)['global_on'])

    def test_unregistered_flag_rows_are_not_listed(self):
        from config.writers import WRITER_FLAGS
        WriterBranchGate.objects.create(flag='NOT_A_FLAG', branch=self.branch)
        rows = self.admin_c.get(GATES).data['results']
        self.assertNotIn('NOT_A_FLAG', [r['flag'] for r in rows])
        self.assertTrue(all(r['flag'] in WRITER_FLAGS for r in rows))

    def test_empty_table_lists_synthetic_rows_and_first_switch_on_works(self):
        from config.writers import WRITER_FLAGS
        self.assertEqual(WriterBranchGate.objects.count(), 0)
        resp = self.admin_c.get(GATES)
        rows = resp.data['results']
        self.assertEqual(len(rows), min(100, len(WRITER_FLAGS) * Branch.objects.live().count()))
        r = rows[0]
        self.assertEqual((r['flag'], r['branch_code']), (sorted(WRITER_FLAGS)[0], '130'))
        self.assertFalse(r['is_on'])
        self.assertIsNone(r['id'])
        self.assertIsNone(r['signed_off_at'])
        self.assertEqual(r['changed_by'], '')
        out = self.admin_c.post(SWITCH, {'flag': r['flag'], 'branch_code': r['branch_code'], 'on': True,
                                         'reason': 'أول تشغيل', 'owner_signed_off': True}, format='json')
        self.assertEqual(out.status_code, 200, out.data)
        after = self.admin_c.get(GATES).data['results'][0]
        self.assertTrue(after['is_on'])
        self.assertIsNotNone(after['id'])

    def test_pagination_is_stable_and_complete(self):
        from config.writers import WRITER_FLAGS
        import config.writers as w
        seen, url = [], GATES
        while url:
            d = self.admin_c.get(url).data
            seen += [(x['flag'], x['branch_code']) for x in d['results']]
            url = d['next']
        self.assertEqual(len(seen), len(set(seen)))
        self.assertEqual(len(seen), len(WRITER_FLAGS) * Branch.objects.live().count())
        self.assertEqual(seen, sorted(seen))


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

    def test_switch_off_needs_reason(self):
        self.admin_c.post(SWITCH, self._body(), format='json')
        resp = self.admin_c.post(SWITCH, {'flag': F, 'branch_code': '130', 'on': False, 'reason': ' '}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('سبب', resp.data['detail'])
        self.assertTrue(WriterBranchGate.objects.get(flag=F, branch=self.branch).is_on)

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


class BranchScopeTests(ApiBase):
    """Parity cases and gates are branch-scoped (core/branch_scope): a branch-A user sees only branch A,
    an all-branch admin sees both."""

    def setUp(self):
        super().setUp()
        self.branch_b = make_branch2(softech_id='B02')
        # a non-all-branch role with sync view: supervisor is an all-branch role, so it would see both
        _, _, self.pharm_a_c = make_user('pharm_scope_a', role='pharmacist', branch=self.branch)
        RoleModuleAccess.objects.update_or_create(
            role='pharmacist', module='sync', action='view', defaults={'is_allowed': True})
        module_access.clear_cache()
        for branch in (self.branch, self.branch_b):
            ParityCase.objects.create(workflow='purchase', flag=F, branch=branch, stamp='s-' + branch.softech_branch_id,
                                      status='different', last_checked_at=timezone.now())
            WriterBranchGate.objects.create(flag=F, branch=branch, is_on=False)

    def test_parity_cases_scoped_to_user_branch(self):
        rows = self.pharm_a_c.get(PARITY).data['results']
        self.assertEqual([r['stamp'] for r in rows], ['s-130'])
        self.assertEqual(self.admin_c.get(PARITY).status_code, 200)
        self.assertEqual(sorted(r['stamp'] for r in self.admin_c.get(PARITY).data['results']), ['s-130', 's-B02'])

    def test_gates_scoped_to_user_branch(self):
        rows = self.pharm_a_c.get(GATES).data['results']
        self.assertTrue(rows)
        self.assertEqual({r['branch_code'] for r in rows}, {'130'})
        admin_codes = {r['branch_code'] for r in self.admin_c.get(GATES).data['results']}
        self.assertTrue({'130', 'B02'} <= admin_codes)   # admin also sees its own live home branch B01

