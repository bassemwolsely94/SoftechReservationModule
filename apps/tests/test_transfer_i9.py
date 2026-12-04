"""I9: locked + audited transitions for the older transfer actions."""
from django.test import TestCase

from apps.audit.models import AuditLog
from apps.tests.factories import make_branch, make_user
from apps.transfers.models import TransferRequest
from apps.transfers.transitions import TransitionRefused, transition


class TransitionHelperTests(TestCase):
    def setUp(self):
        b1 = make_branch('فرع 150', '150')
        b2 = make_branch('فرع 170', '170')
        _, self.profile, _ = make_user('i9_req', role='pharmacist', branch=b1)
        self.tr = TransferRequest.objects.create(
            requesting_branch=b1, supplying_branch=b2, created_by=self.profile, status='pending')

    def _db_status(self):
        return TransferRequest.objects.get(pk=self.tr.pk).status

    @staticmethod
    def _reject(t):
        t.status = 'rejected'
        return ['status'], {'status': 'pending'}, {'status': 'rejected'}

    def test_transition_applies_and_audits(self):
        out = transition(self.tr, allowed=lambda t: t.can_reject, refusal='no',
                         action='transfer_rejected', profile=self.profile, request=None,
                         apply=self._reject)
        self.assertEqual(out.status, 'rejected')
        self.assertEqual(self._db_status(), 'rejected')
        logs = AuditLog.objects.filter(action='transfer_rejected')
        self.assertEqual(logs.count(), 1)
        self.assertEqual(logs[0].old_data, {'status': 'pending'})
        self.assertEqual(logs[0].new_data, {'status': 'rejected'})

    def test_transition_stale_refuses_and_writes_nothing(self):
        TransferRequest.objects.filter(pk=self.tr.pk).update(status='approved')
        self.tr.status = 'pending'  # the in-memory copy is stale
        with self.assertRaises(TransitionRefused) as cm:
            transition(self.tr, allowed=lambda t: t.can_reject, refusal='stale msg',
                       action='transfer_rejected', profile=self.profile, request=None,
                       apply=self._reject)
        self.assertEqual(cm.exception.status_code, 400)
        self.assertEqual(cm.exception.detail, 'stale msg')
        self.assertEqual(self._db_status(), 'approved')
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_transition_apply_error_rolls_back(self):
        def boom(t):
            t.status = 'rejected'
            t.save(update_fields=['status'])
            raise RuntimeError('mid-way')
        with self.assertRaises(RuntimeError):
            transition(self.tr, allowed=lambda t: t.can_reject, refusal='no',
                       action='transfer_rejected', profile=self.profile, request=None, apply=boom)
        self.assertEqual(self._db_status(), 'pending')
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_new_audit_choices(self):
        labels = dict(AuditLog._meta.get_field('action').choices)
        self.assertEqual(labels['transfer_revision_requested'], 'تحويل — طلب تعديل')
        self.assertEqual(labels['transfer_completed'], 'تحويل — استلام وإغلاق')
        self.assertEqual(labels['transfer_dispatched'], 'تحويل — تسجيل الإرسال')
        self.assertEqual(labels['transfer_cancelled'], 'تحويل — إلغاء')
