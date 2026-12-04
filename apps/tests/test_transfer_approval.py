"""Two-person approval rules for branch transfers (apps/transfers/approval.py)."""
from types import SimpleNamespace

from django.test import TestCase, override_settings

from apps.tests.factories import make_branch, make_user
from apps.transfers import approval
from apps.users import roles
from apps.users.models import ERPUser


def _tr(supplying, prepared_by=None):
    return SimpleNamespace(
        supplying_branch=supplying, supplying_branch_id=supplying.id,
        prepared_by=prepared_by, prepared_by_id=getattr(prepared_by, 'id', None))


class TransferApprovalTests(TestCase):
    def setUp(self):
        self.b150 = make_branch('فرع 150', '150')
        self.b140 = make_branch('فرع 140', '140')
        self.b170 = make_branch('فرع 170', '170')

    def _manager(self, username='m1', role='salesperson', home='150', erp_branch='150', group='11'):
        branch = make_branch('فرع %s' % home, home) if home else self.b150
        user, profile, _ = make_user(username, role=role, branch=branch)
        if not home:
            profile.branch = None
            profile.save()
        ERPUser.objects.create(username=username, user_group=group, branch_code=erp_branch, is_active=True)
        return user, profile

    def test_role_flags(self):
        self.assertEqual(roles.TRANSFER_APPROVER_ROLES, {'admin', 'purchasing', 'quality_manager'})
        self.assertLessEqual({'supervisor', 'pharmacist', 'salesperson'}, roles.TRANSFER_PREPARER_ROLES)
        self.assertLessEqual(roles.TRANSFER_APPROVER_ROLES, roles.TRANSFER_PREPARER_ROLES)
        self.assertNotIn('delivery', roles.TRANSFER_APPROVER_ROLES)
        self.assertNotIn('delivery', roles.TRANSFER_PREPARER_ROLES)
        self.assertEqual(roles.TRANSFER_PACK_HQ_ROLES, {'admin', 'purchasing'})
        self.assertEqual(roles.TRANSFER_ROUTE_EDITOR_ROLES, {'admin', 'purchasing'})

    def test_manager_of_own_branch_may_approve_outgoing(self):
        user, _ = self._manager()
        self.assertIsNone(approval.approve_refusal(user, _tr(self.b150)))

    def test_manager_cannot_approve_other_branch(self):
        user, _ = self._manager()
        self.assertIn('فرعه الخارجة', approval.approve_refusal(user, _tr(self.b140)))

    def test_manager_branch_missing_or_minus_one(self):
        user, _ = self._manager('m_minus', erp_branch='-1')
        code, reason = approval.manager_branch(user)
        self.assertIsNone(code)
        self.assertIn('(−1)', reason)
        user, _ = self._manager('m_nohome', home=None)
        code, reason = approval.manager_branch(user)
        self.assertIsNone(code)
        self.assertIn('لا يوجد فرع أساسي', reason)
        user, _ = self._manager('m_diff', home='140', erp_branch='150')
        code, reason = approval.manager_branch(user)
        self.assertIsNone(code)
        self.assertIn('يختلف', reason)
        user, _ = self._manager('m_ok')
        self.assertEqual(approval.manager_branch(user), ('150', ''))

    def test_pharmacist_and_supervisor_cannot_approve(self):
        for i, role in enumerate(('pharmacist', 'supervisor')):
            user, _ = self._manager('p%d' % i, role=role, group='5')
            self.assertIn('ليس ضمن مديري الصيدليات', approval.approve_refusal(user, _tr(self.b150)))

    def test_quality_manager_approves_any(self):
        user, _, _ = make_user('qm', role='quality_manager', branch=self.b150)
        self.assertIsNone(approval.approve_refusal(user, _tr(self.b170)))

    def test_preparer_never_approves_but_requester_may_differ(self):
        a, pa, _ = make_user('adm_a', role='admin', branch=self.b150)
        b, pb, _ = make_user('adm_b', role='admin', branch=self.b150)
        tr = _tr(self.b170, prepared_by=pa)
        self.assertIn('شارك في تجهيز هذا التحويل', approval.approve_refusal(a, tr))
        self.assertIsNone(approval.approve_refusal(b, tr))
        tr.created_by = pb
        self.assertIsNone(approval.approve_refusal(b, tr))

    def test_can_prepare(self):
        _, p_sales, _ = make_user('s1', role='salesperson', branch=self.b150)
        _, p_deliv, _ = make_user('d1', role='delivery', branch=self.b150)
        self.assertTrue(approval.can_prepare(p_sales))
        self.assertFalse(approval.can_prepare(p_deliv))

    def test_groups_setting(self):
        with override_settings(TRANSFER_APPROVER_ERP_GROUPS='11,12'):
            self.assertEqual(approval.approver_groups(), {'11', '12'})
        self.assertEqual(approval.approver_groups(), {'11'})

    def test_preparer_refused_on_real_transfer_request(self):
        from apps.transfers.models import TransferRequest
        preparer, prof, _ = make_user('adm_real_a', role='admin', branch=self.b150)
        other, _, _ = make_user('adm_real_b', role='admin', branch=self.b150)
        tr = TransferRequest.objects.create(
            requesting_branch=self.b140, supplying_branch=self.b170, prepared_by=prof)
        self.assertIsNotNone(approval.approve_refusal(preparer, tr))
        self.assertIsNone(approval.approve_refusal(other, tr))
