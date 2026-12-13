"""S3 task 1: branch-paired robot devices, transfer-linked jobs, and the branch PC's token-only login.

A branch device belongs to a branch (a shared PC), not a person: its requests have no user
(request.user anonymous, request.auth = the device), it may only touch documents it claimed, and the
supplier-portal agent endpoints stay closed to it.
"""
from unittest import mock

from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.rpa import dispatch
from apps.rpa.auth import issue_branch_device, issue_device
from apps.rpa.models import RpaDevice, RpaDocument, RpaJob
from apps.tests.factories import make_branch, make_item, make_user
from apps.tests.test_rpa_agent_api import FIND, HEADER, ON, _World
from apps.transfers.models import TransferRequest


class BranchDeviceTests(_World, TestCase):

    def setUp(self):
        self.build_world('S3A')
        self.admin_user, self.admin, self.admin_client = make_user(
            's3a_admin', role='admin', branch=self.src, access_all=True)
        self.dev, self.secret = issue_branch_device(branch=self.src, label='جهاز الفرع', created_by=self.admin)
        self.client = APIClient()
        self.client.credentials(**{HEADER: self.secret})

    # ── model ────────────────────────────────────────────────────────────────────────────────

    def test_device_needs_exactly_one_owner(self):
        base = dict(created_by=self.admin, label='x')
        with self.assertRaises(IntegrityError), transaction.atomic():
            RpaDevice.objects.create(staff=self.staff, branch=self.src, token_hash='h1', **base)
        with self.assertRaises(IntegrityError), transaction.atomic():
            RpaDevice.objects.create(token_hash='h2', **base)
        self.assertTrue(self.dev.is_branch_device)
        self.assertFalse(RpaDevice.objects.create(staff=self.staff, token_hash='h3', **base).is_branch_device)

    def test_one_live_job_per_transfer(self):
        _, creator, _ = make_user('s3a_tr', role='pharmacist', branch=self.dst)
        tr = TransferRequest.objects.create(requesting_branch=self.dst, supplying_branch=self.src,
                                            created_by=creator, status='packed')
        mk = lambda **kw: RpaJob.objects.create(
            screen=self.screen, branch=self.src, target_branch=self.dst, created_by=self.staff, **kw)
        first = mk(transfer=tr)
        with self.assertRaises(IntegrityError), transaction.atomic():
            mk(transfer=tr)
        first.status = 'cancelled'
        first.save(update_fields=['status'])
        mk(transfer=tr)                                   # a cancelled one frees the transfer
        mk()
        mk()                                              # transfer=None is unconstrained

    # ── login ────────────────────────────────────────────────────────────────────────────────

    @override_settings(**ON)
    def test_branch_device_authenticates_without_person(self):
        seen = {}
        real = dispatch.claim_next

        def spy(device):
            seen['device'] = device
            return real(device)

        with mock.patch(FIND, return_value=None), mock.patch('apps.rpa.agent_views.dispatch.claim_next', spy):
            res = self.client.post('/api/rpa/agent/claim/')
        self.assertEqual(res.status_code, 204)
        self.assertEqual(seen['device'].pk, self.dev.pk)
        self.dev.refresh_from_db()
        self.assertIsNotNone(self.dev.last_seen_at)

    def test_request_user_is_anonymous(self):
        from rest_framework.request import Request
        from rest_framework.test import APIRequestFactory

        from apps.rpa.auth import RpaDeviceAuthentication
        req = APIRequestFactory().post('/x', **{HEADER: self.secret})
        user, auth = RpaDeviceAuthentication().authenticate(Request(req))
        self.assertFalse(user.is_authenticated)
        self.assertEqual(auth.pk, self.dev.pk)

    def test_branch_device_of_inactive_branch_refused(self):
        self.src.is_active = False
        self.src.save(update_fields=['is_active'])
        self.assertEqual(self.client.post('/api/rpa/agent/claim/').status_code, 401)

    def test_branch_device_cannot_use_portal_agent(self):
        res = self.client.post('/api/rpa/agent/portal/claim/')
        self.assertIn(res.status_code, (401, 403))

    def test_branch_device_touches_only_its_documents(self):
        doc = self.make_doc()
        other, _ = issue_branch_device(branch=self.dst, label='آخر', created_by=self.admin)
        RpaDocument.objects.filter(pk=doc.pk).update(
            status='in_progress', claimed_by=other, lease_until=timezone.now() + dispatch.LEASE)
        self.assertEqual(self.client.post(f'/api/rpa/agent/documents/{doc.pk}/heartbeat/').status_code, 404)
        self.assertEqual(self.client.post(f'/api/rpa/agent/documents/{doc.pk}/report/',
                                          {'outcome': 'saved'}, format='json').status_code, 404)

    @override_settings(RBAC_ENFORCEMENT='enforce')
    def test_branch_device_passes_the_access_middleware_but_not_the_portal(self):
        with override_settings(**ON), mock.patch(FIND, return_value=None):
            self.assertEqual(self.client.post('/api/rpa/agent/claim/').status_code, 204)
        self.assertIn(self.client.post('/api/rpa/agent/portal/claim/').status_code, (401, 403))
        # the /rpa staff portal stays closed to it: no session, so 401
        self.assertEqual(self.client.get('/api/rpa/devices/').status_code, 401)

    @override_settings(RBAC_ENFORCEMENT='enforce', **ON)
    def test_personal_device_unchanged(self):
        def client_for(staff):
            _, secret = issue_device(staff=staff, label='p', created_by=self.admin)
            c = APIClient()
            c.credentials(**{HEADER: secret})
            return c
        _, nurse, _ = make_user('s3a_nurse', role='call_center', branch=self.src)
        with mock.patch(FIND, return_value=None):
            self.assertEqual(client_for(nurse).post('/api/rpa/agent/claim/').status_code, 403)
            self.assertEqual(client_for(self.staff).post('/api/rpa/agent/claim/').status_code, 204)

    def test_audit_names_the_operator_for_branch_device(self):
        self.assertEqual(dispatch.actor(mock.Mock(operator=self.staff), self.dev), self.staff)
        personal = RpaDevice(staff=self.staff, created_by=self.admin, label='p')
        self.assertEqual(dispatch.actor(mock.Mock(operator=None), personal), self.staff)
        row = AuditLog.objects.filter(action='rpa_device_issued').latest('pk')
        self.assertEqual(row.new_data, {'label': 'جهاز الفرع', 'branch_id': self.src.pk})

    # ── admin API ────────────────────────────────────────────────────────────────────────────

    def test_admin_issues_branch_device(self):
        res = self.admin_client.post('/api/rpa/devices/', {'label': 'فرع جديد', 'branch': self.dst.pk}, format='json')
        self.assertEqual(res.status_code, 201, res.content)
        self.assertTrue(res.data['token'])
        self.assertEqual(res.data['device']['kind'], 'branch')
        self.assertTrue(RpaDevice.objects.get(pk=res.data['device']['id']).is_branch_device)
        data = self.admin_client.get('/api/rpa/devices/').data
        listed = {d['id']: d for d in (data['results'] if isinstance(data, dict) else data)}
        row = listed[res.data['device']['id']]
        self.assertEqual((row['branch'], row['kind']), (self.dst.pk, 'branch'))
        self.assertTrue(row['branch_name'])
        self.assertNotIn('token', row)

    def test_non_admin_cannot_issue_or_revoke_branch_device(self):
        _, _, sup = make_user('s3a_sup', role='supervisor', branch=self.src, access_all=True)
        self.assertEqual(sup.post('/api/rpa/devices/', {'label': 'x', 'branch': self.dst.pk},
                                  format='json').status_code, 403)
        self.assertEqual(sup.post(f'/api/rpa/devices/{self.dev.pk}/revoke/').status_code, 404)  # not in their list
        self.dev.refresh_from_db()
        self.assertIsNone(self.dev.revoked_at)

    def test_admin_revokes_branch_device(self):
        self.assertEqual(self.admin_client.post(f'/api/rpa/devices/{self.dev.pk}/revoke/').status_code, 200)
        self.assertEqual(self.client.post('/api/rpa/agent/claim/').status_code, 401)

    def test_personal_device_still_issued_without_branch(self):
        _, _, sup = make_user('s3a_sup2', role='supervisor', branch=self.src, access_all=True)
        res = sup.post('/api/rpa/devices/', {'label': 'جهازي'}, format='json')
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.data['device']['kind'], 'personal')
