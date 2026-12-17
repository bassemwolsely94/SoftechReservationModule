"""
Table UX wave 1 (2026-12-17): audited 10-minute undo for transfer-recommendation decisions.
The server decides whether an undo is allowed; the screen only shows `undo_until`.
"""
import datetime

from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.purchasing.serializers import TransferRecommendationSerializer
from apps.users.models import RoleModuleAccess
from core.middleware import module_access

from .factories import make_branch, make_branch2, make_item, make_user
from .security.fixtures import bearer_client, seed_code_matrix


@override_settings(RBAC_ENFORCEMENT='log')
class TransferRecUndoTests(TestCase):
    def setUp(self):
        from apps.purchasing.models import DemandCalculationRun, TransferRecommendation, TransferRecommendationRun
        seed_code_matrix()
        self.addCleanup(module_access.clear_cache)
        # roles pinned explicitly so the tests do not drift with the code matrix:
        #   purchasing: approve, no finalize · supervisor: approve + finalize · pharmacist: neither
        for role, module, action, allowed in (
                ('purchasing', 'purchasing', 'approve', True), ('purchasing', 'purchasing', 'finalize', False),
                ('supervisor', 'purchasing', 'approve', True), ('supervisor', 'purchasing', 'finalize', True),
                ('pharmacist', 'purchasing', 'approve', False), ('pharmacist', 'purchasing', 'finalize', False)):
            RoleModuleAccess.objects.update_or_create(role=role, module=module, action=action,
                                                      defaults={'is_allowed': allowed})
        module_access.clear_cache()
        branch = make_branch()
        run = DemandCalculationRun.objects.create(status='success', calc_date=timezone.localdate())
        trr = TransferRecommendationRun.objects.create(demand_run=run, status='success')
        self.TR = TransferRecommendation
        self.common = dict(run=trr, item=make_item(), from_branch=branch, to_branch=make_branch2(), quantity=1)
        self.rec = self.TR.objects.create(status='pending', **self.common)
        self.actor_u, self.actor, self.actor_c = self._user('undo_actor', 'purchasing', branch)
        self.other_u, self.other, self.other_c = self._user('undo_other', 'purchasing', branch)
        self.sup_u, self.sup, self.sup_c = self._user('undo_sup', 'supervisor', branch)
        self.ph_u, self.ph, self.ph_c = self._user('undo_ph', 'pharmacist', branch)

    @staticmethod
    def _user(name, role, branch):
        user, profile, _ = make_user(name, role=role, branch=branch)
        return user, profile, bearer_client(user)

    def _decide(self, status, client=None):
        r = (client or self.actor_c).patch(f'/api/purchasing/transfer-recs/{self.rec.pk}/status/',
                                           {'status': status}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.rec.refresh_from_db()

    def _undo(self, client=None):
        return (client or self.actor_c).post(f'/api/purchasing/transfer-recs/{self.rec.pk}/undo/', {},
                                             format='json')

    def _age(self, minutes):
        self.TR.objects.filter(pk=self.rec.pk).update(reviewed_at=timezone.now() - datetime.timedelta(minutes=minutes))
        self.rec.refresh_from_db()

    def _undone_ok(self, first):
        self._decide(first)
        r = self._undo()
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['status'], 'pending')
        self.rec.refresh_from_db()
        self.assertEqual(self.rec.status, 'pending')
        self.assertIsNone(self.rec.reviewed_by)
        self.assertIsNone(self.rec.reviewed_at)
        row = AuditLog.objects.get(action='transfer_rec_status_undone')
        self.assertEqual(row.changes['status'], [first, 'pending'])
        self.assertEqual(row.extra['original_reviewed_by'], self.actor_u.pk)
        self.assertTrue(row.extra['original_reviewed_at'])

    def test_actor_undoes_approve_within_window(self):
        self._undone_ok('approved')

    def test_undo_reject_within_window(self):
        self._undone_ok('rejected')

    def test_other_approver_without_finalize_403(self):
        self._decide('approved')
        self.assertEqual(self._undo(self.other_c).status_code, 403)
        self.rec.refresh_from_db()
        self.assertEqual(self.rec.status, 'approved')
        self.assertFalse(AuditLog.objects.filter(action='transfer_rec_status_undone').exists())

    def test_supervisor_with_finalize_may_undo(self):
        self._decide('approved')
        r = self._undo(self.sup_c)
        self.assertEqual(r.status_code, 200, r.content)
        self.rec.refresh_from_db()
        self.assertEqual(self.rec.status, 'pending')

    def test_no_approve_permission_403(self):
        self._decide('approved')
        self.assertEqual(self._undo(self.ph_c).status_code, 403)
        self.rec.refresh_from_db()
        self.assertEqual(self.rec.status, 'approved')

    def test_missing_rec_404(self):
        r = self.actor_c.post('/api/purchasing/transfer-recs/987654321/undo/', {}, format='json')
        self.assertEqual(r.status_code, 404)

    def test_after_window_400(self):
        self._decide('approved')
        self._age(11)
        r = self._undo()
        self.assertEqual(r.status_code, 400)
        self.assertIn('انتهت مهلة التراجع', r.json()['detail'])
        self.rec.refresh_from_db()
        self.assertEqual(self.rec.status, 'approved')

    def test_executed_400(self):
        self._decide('approved')
        self._decide('executed')
        self.assertEqual(self._undo().status_code, 400)
        self.rec.refresh_from_db()
        self.assertEqual(self.rec.status, 'executed')

    def test_pending_400(self):
        r = self._undo()
        self.assertEqual(r.status_code, 400)
        self.assertIn('لا يوجد قرار للتراجع عنه', r.json()['detail'])

    def test_actioned_400(self):
        from apps.transfers.models import TransferRequest
        self._decide('approved')
        TransferRequest.objects.create(requesting_branch=self.rec.to_branch, supplying_branch=self.rec.from_branch,
                                       created_by=self.actor, source_recommendation=self.rec)
        r = self._undo()
        self.assertEqual(r.status_code, 400)
        self.assertIn('لا يمكن التراجع', r.json()['detail'])
        self.rec.refresh_from_db()
        self.assertEqual(self.rec.status, 'approved')

    def test_serializer_undo_until(self):
        self.assertIsNone(TransferRecommendationSerializer(self.rec).data['undo_until'])      # pending
        self._decide('approved')
        until = TransferRecommendationSerializer(self.rec).data['undo_until']
        self.assertIsNotNone(until)
        self.assertEqual(datetime.datetime.fromisoformat(until.replace('Z', '+00:00')),
                         self.rec.reviewed_at + datetime.timedelta(minutes=10))
        self._age(11)
        self.assertIsNone(TransferRecommendationSerializer(self.rec).data['undo_until'])      # window over
        self.TR.objects.filter(pk=self.rec.pk).update(status='executed', reviewed_at=timezone.now())
        self.rec.refresh_from_db()
        self.assertIsNone(TransferRecommendationSerializer(self.rec).data['undo_until'])      # executed

    def test_undo_reads_the_row_under_a_lock(self):
        """The checks and the write run on a locked row, so a concurrent approve->executed or a
        second undo cannot slip in between (race fix, 2026-12-17)."""
        self._decide('approved')
        with CaptureQueriesContext(connection) as ctx:
            self.assertEqual(self._undo().status_code, 200)
        self.assertTrue(any('FOR UPDATE' in q['sql'] and 'purchasing_transferrecommendation' in q['sql']
                            for q in ctx.captured_queries))
        # the second undo finds a pending row: refused, one audit row only
        self.assertEqual(self._undo().status_code, 400)
        self.assertEqual(AuditLog.objects.filter(action='transfer_rec_status_undone').count(), 1)
