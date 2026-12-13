"""
Role-review follow-up (2026-12-13): PBX settings and call lists follow the matrix (decisions 5 and 6),
but while their module has no matrix rows — a database where seed_permissions never ran — the
pre-review rule decides: PBX settings for the PBX managers, call lists for admin / supervisor /
call center. An unseeded matrix must never open them to every role. /auth/me reports both answers
so the screens show exactly what the server allows.
"""
from django.test import TestCase, override_settings

from apps.followups.call_list_views import can_create_call_list
from apps.pbx.access import can_configure_pbx
from apps.tests.factories import make_user
from apps.users.models import RoleModuleAccess
from core.middleware import module_access

from .fixtures import seed_code_matrix


def _unseed(module):
    RoleModuleAccess.objects.filter(module=module).delete()
    module_access.clear_cache()


@override_settings(RBAC_ENFORCEMENT='log')
class UnseededCallCenterRulesTests(TestCase):

    def setUp(self):
        seed_code_matrix()

    def tearDown(self):
        module_access.clear_cache()

    def _profile(self, role):
        return make_user(f'ucc_{role}', role=role)[1]

    # ── PBX settings ──────────────────────────────────────────────────────────
    def test_seeded_pbx_settings_follow_the_matrix(self):
        self.assertTrue(can_configure_pbx(self._profile('call_center'), 'edit'))    # seed: callcenter edit
        self.assertFalse(can_configure_pbx(self._profile('pharmacist'), 'edit'))

    def test_unseeded_pbx_settings_are_for_pbx_managers_only(self):
        _unseed('callcenter')
        self.assertTrue(can_configure_pbx(self._profile('supervisor'), 'edit'))
        self.assertTrue(can_configure_pbx(self._profile('admin'), 'edit'))
        for role in ('call_center', 'pharmacist', 'salesperson', 'viewer'):
            with self.subTest(role=role):
                self.assertFalse(can_configure_pbx(self._profile(role), 'edit'))
                self.assertFalse(can_configure_pbx(self._profile(role), 'view'))

    def test_unseeded_pbx_settings_endpoint_refuses_other_roles(self):
        _unseed('callcenter')
        _, _, client = make_user('ucc_ep_cc', role='call_center')
        self.assertEqual(client.get('/api/pbx/staff-choices/').status_code, 403)
        _, _, sup = make_user('ucc_ep_sup', role='supervisor')
        self.assertNotEqual(sup.get('/api/pbx/staff-choices/').status_code, 403)

    # ── call lists ────────────────────────────────────────────────────────────
    def test_seeded_call_lists_follow_the_matrix(self):
        self.assertTrue(can_create_call_list(self._profile('pharmacist')))          # seed: followups create
        self.assertFalse(can_create_call_list(self._profile('viewer')))

    def test_unseeded_call_lists_keep_the_pre_review_creators(self):
        _unseed('followups')
        for role, expected in (('admin', True), ('supervisor', True), ('call_center', True),
                               ('pharmacist', False), ('salesperson', False), ('viewer', False)):
            with self.subTest(role=role):
                self.assertEqual(can_create_call_list(self._profile(role)), expected)

    def test_unseeded_call_list_create_refused_for_pharmacist(self):
        _unseed('followups')
        _, _, client = make_user('ucc_cl_ph', role='pharmacist')
        r = client.post('/api/followups/call-lists/', {'name': 'x', 'criteria': {}}, format='json')
        self.assertEqual(r.status_code, 403)

    # ── /auth/me ──────────────────────────────────────────────────────────────
    def test_me_reports_both_answers(self):
        _, _, client = make_user('ucc_me_cc', role='call_center')
        body = client.get('/api/auth/me/').json()
        self.assertIs(body['can_configure_pbx'], True)
        self.assertIs(body['can_create_call_list'], True)
        _unseed('callcenter')
        body = client.get('/api/auth/me/').json()
        self.assertIs(body['can_configure_pbx'], False)
