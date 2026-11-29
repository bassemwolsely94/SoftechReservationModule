"""
apps/tests/test_bi_access.py

Owner Business Intelligence (apps/bi) — the two locks: the role lock (RBAC module `bi`:
admin + accountant only) AND a named grant (BiAccess). Either alone is a 403.
"""
from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.audit.models import AuditLog
from apps.bi import access
from apps.bi.models import BiAccess
from apps.tests.factories import make_branch, make_user

URL = '/api/bi/access/'


class BiAccessTests(TestCase):

    def setUp(self):
        b = make_branch('فرع أ', 'B01')
        _, self.admin_p, self.admin = make_user('bi_admin', role='admin', branch=b)
        _, self.acc_p, self.acc = make_user('bi_acc', role='accountant', branch=b)
        _, self.ph_p, self.ph = make_user('bi_ph', role='pharmacist', branch=b)

    def grant(self, profile):
        return access.grant(profile, self.admin_p)

    def test_admin_without_grant_is_403(self):
        self.assertEqual(self.admin.get(URL).status_code, 403)

    def test_admin_with_grant_200(self):
        self.grant(self.admin_p)
        r = self.admin.get(URL)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {'can_open': True, 'can_manage_grants': True})

    def test_accountant_with_grant_200(self):
        self.grant(self.acc_p)
        r = self.acc.get(URL)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {'can_open': True, 'can_manage_grants': False})

    def test_pharmacist_with_grant_403(self):
        # the role lock: a grant alone is not enough
        BiAccess.objects.create(staff=self.ph_p, granted_by=self.admin_p)
        self.assertEqual(self.ph.get(URL).status_code, 403)
        self.assertFalse(access.can_open(self.ph_p.user))

    def test_revoked_grant_403_next_request(self):
        g = self.grant(self.acc_p)
        self.assertEqual(self.acc.get(URL).status_code, 200)
        access.revoke(self.acc_p, self.admin_p)
        self.assertEqual(self.acc.get(URL).status_code, 403)
        g.refresh_from_db()
        self.assertIsNotNone(g.revoked_at)

    def test_grant_and_revoke_write_auditlog(self):
        g = self.grant(self.acc_p)
        access.revoke(self.acc_p, self.admin_p)
        self.assertTrue(AuditLog.objects.filter(action='bi_access_granted', object_id=str(g.pk)).exists())
        self.assertTrue(AuditLog.objects.filter(action='bi_access_revoked', object_id=str(g.pk)).exists())

    def test_second_active_grant_refused(self):
        self.grant(self.acc_p)
        with self.assertRaises(IntegrityError), transaction.atomic():
            BiAccess.objects.create(staff=self.acc_p, granted_by=self.admin_p)

    def test_grants_endpoints_admin_holder_only(self):
        self.grant(self.admin_p)
        self.grant(self.acc_p)
        r = self.admin.post('/api/bi/grants/', {'staff_id': self.ph_p.pk}, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.admin.post('/api/bi/grants/', {'staff_id': self.ph_p.pk},
                                         format='json').status_code, 400)
        self.assertEqual(len(self.admin.get('/api/bi/grants/').json()['rows']), 3)
        # an accountant holder may not manage grants
        self.assertEqual(self.acc.get('/api/bi/grants/').status_code, 403)
        self.assertEqual(self.acc.post('/api/bi/grants/', {'staff_id': self.ph_p.pk},
                                       format='json').status_code, 403)
        gid = r.json()['id']
        self.assertEqual(self.admin.post(f'/api/bi/grants/{gid}/revoke/').status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action='bi_access_revoked').exists())
