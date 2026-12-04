"""I9: locked + audited transitions for the older transfer actions."""
from decimal import Decimal
from unittest import mock

from django.test import TestCase

from apps.audit.models import AuditLog
from apps.tests import test_transfer_workflow as wf
from apps.tests.factories import make_branch, make_user
from apps.transfers.models import TransferRequest, TransferRequestItem, TransferRequestMessage
from apps.transfers.views import TransferRequestViewSet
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

    def test_transition_audit_failure_rolls_back(self):
        with mock.patch('apps.transfers.transitions.AuditLog.log', return_value=None):
            with self.assertRaises(RuntimeError):
                transition(self.tr, allowed=lambda t: t.can_reject, refusal='no',
                           action='transfer_rejected', profile=self.profile, request=None,
                           apply=self._reject)
        self.assertEqual(self._db_status(), 'pending')


class OlderTransitionTests(wf.WorkflowBase):
    """reject / revision / send-to-ERP / dispatch / complete / cancel: locked, audited, no side effects
    when refused or stale; submit audits."""

    def make(self, status, **kw):
        tr = self.draft()
        TransferRequest.objects.filter(pk=tr.pk).update(status=status, **kw)
        tr.refresh_from_db()
        return tr

    def one_log(self, action, tr):
        logs = AuditLog.objects.filter(action=action, object_id=str(tr.pk))
        self.assertEqual(logs.count(), 1, list(AuditLog.objects.values_list('action', flat=True)))
        return logs[0]

    def test_reject_audits(self):
        tr = self.make('pending')
        r = self.adm_c.post(wf._url(tr.id, 'reject'), {'rejection_reason': 'لا يوجد'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        tr.refresh_from_db()
        self.assertEqual((tr.status, tr.rejection_reason), ('rejected', 'لا يوجد'))
        log = self.one_log('transfer_rejected', tr)
        self.assertEqual(log.old_data, {'status': 'pending'})
        self.assertEqual(log.new_data, {'status': 'rejected', 'rejection_reason': 'لا يوجد'})

    def test_revision_clears_preparers_and_audits(self):
        tr = self.make('pending', preparer_ids=[1, 2])
        r = self.adm_c.post(wf._url(tr.id, 'revision'), {'revision_notes': 'عدل المطلوب'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        tr.refresh_from_db()
        self.assertEqual((tr.status, tr.preparer_ids, tr.revision_notes), ('needs_revision', [], 'عدل المطلوب'))
        log = self.one_log('transfer_revision_requested', tr)
        self.assertEqual(log.old_data, {'status': 'pending', 'preparer_ids': [1, 2]})
        self.assertEqual(log.new_data, {'status': 'needs_revision', 'preparer_ids': [],
                                        'revision_notes': 'عدل المطلوب'})

    def test_send_to_erp_audits(self):
        tr = self.make('packed', vehicle='manual')
        r = self.adm_c.post(wf._url(tr.id, 'send-to-erp'), {'erp_reference': 'D77'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        tr.refresh_from_db()
        self.assertEqual((tr.status, tr.erp_reference, tr.erp_match_status), ('sent_to_erp', 'D77', 'pending'))
        log = self.one_log('transfer_sent_to_erp', tr)
        self.assertEqual(log.old_data, {'status': 'packed', 'erp_reference': ''})
        self.assertEqual(log.new_data, {'status': 'sent_to_erp', 'erp_reference': 'D77'})

    def test_dispatch_audits(self):
        tr = self.make('sent_to_erp')
        r = self.adm_c.post(wf._url(tr.id, 'record-dispatch'), {'delivery_person_name': 'علي'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        tr.refresh_from_db()
        self.assertEqual(tr.delivery_person_name, 'علي')
        self.assertIsNotNone(tr.dispatched_at)
        log = self.one_log('transfer_dispatched', tr)
        self.assertEqual(log.old_data, {'dispatched_at': None, 'delivery_person_name': ''})
        self.assertEqual(log.new_data, {'dispatched_at': tr.dispatched_at.isoformat(),
                                        'delivery_person_name': 'علي'})

    def test_dispatch_twice_records_once(self):
        tr = self.make('sent_to_erp')
        body = {'delivery_person_name': 'علي'}
        self.assertEqual(self.adm_c.post(wf._url(tr.id, 'record-dispatch'), body, format='json').status_code, 200)
        r = self.adm_c.post(wf._url(tr.id, 'record-dispatch'), {'delivery_person_name': 'سعيد'}, format='json')
        self.assertEqual(r.status_code, 400)
        tr.refresh_from_db()
        self.assertEqual(tr.delivery_person_name, 'علي')
        self.one_log('transfer_dispatched', tr)

    def test_dispatch_stale_refused_under_lock(self):
        tr = self.make('sent_to_erp')
        stale = TransferRequest.objects.get(pk=tr.pk)
        r = self.adm_c.post(wf._url(tr.id, 'record-dispatch'), {'delivery_person_name': 'علي'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        with mock.patch.object(TransferRequestViewSet, 'get_object', return_value=stale):
            r = self.adm_c.post(wf._url(tr.id, 'record-dispatch'), {'delivery_person_name': 'سعيد'},
                                format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['detail'], 'لا يمكن تسجيل الإرسال في الحالة الحالية أو تم الإرسال مسبقاً')
        tr.refresh_from_db()
        self.assertEqual(tr.delivery_person_name, 'علي')
        self.one_log('transfer_dispatched', tr)

    def test_complete_audits_received(self):
        tr = self.make('sent_to_erp')
        line = tr.items.first()
        r = self.adm_c.post(wf._url(tr.id, 'complete'),
                            {'items': [{'item_id': line.item_id, 'received_quantity': '2'}]}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        tr.refresh_from_db()
        line.refresh_from_db()
        self.assertEqual(tr.status, 'completed')
        self.assertEqual(line.received_quantity, Decimal('2'))
        log = self.one_log('transfer_completed', tr)
        self.assertEqual(log.old_data, {'status': 'sent_to_erp'})
        self.assertEqual(log.new_data['status'], 'completed')
        self.assertEqual(log.new_data['received'], {str(line.item_id): '2.000'})

    def test_complete_failure_leaves_nothing(self):
        tr = self.make('sent_to_erp')
        lines = list(tr.items.order_by('id'))
        self.assertGreaterEqual(len(lines), 2)
        body = {'items': [{'item_id': ln.item_id, 'received_quantity': '2'} for ln in lines]}
        real_save = TransferRequestItem.save
        calls = []

        def flaky(self_, *a, **kw):
            calls.append(self_.pk)
            if len(calls) == 2:
                raise RuntimeError('db')
            return real_save(self_, *a, **kw)

        with mock.patch('apps.transfers.views.TransferRequestItem.save', flaky):
            with self.assertRaises(RuntimeError):
                self.adm_c.post(wf._url(tr.id, 'complete'), body, format='json')
        self.assertEqual(len(calls), 2)  # the first line really was saved before the failure
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'sent_to_erp')
        self.assertIsNone(TransferRequestItem.objects.get(pk=lines[0].pk).received_quantity)
        self.assertEqual(AuditLog.objects.filter(action='transfer_completed').count(), 0)

    def test_cancel_audits(self):
        tr = self.make('pending')
        r = self.adm_c.post(wf._url(tr.id, 'cancel'))
        self.assertEqual(r.status_code, 200, r.content)
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'cancelled')
        log = self.one_log('transfer_cancelled', tr)
        self.assertEqual(log.old_data, {'status': 'pending'})
        self.assertEqual(log.new_data, {'status': 'cancelled'})

    def test_cancel_packed_still_needs_approver(self):
        tr = self.make('packed', vehicle='manual')
        r = self.req_c.post(wf._url(tr.id, 'cancel'), {'reason': 'x'}, format='json')
        self.assertEqual(r.status_code, 403)
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'packed')
        self.assertEqual(AuditLog.objects.filter(action='transfer_cancelled').count(), 0)

    def test_submit_audits(self):
        tr = self.draft()
        r = self.sup_c.post(wf._url(tr.id, 'submit'))
        self.assertEqual(r.status_code, 200, r.content)
        log = self.one_log('transfer_submitted', tr)
        self.assertEqual(log.old_data, {'status': 'draft'})
        self.assertEqual(log.new_data, {'status': 'pending'})

    def test_submit_audit_failure_rolls_back(self):
        tr = self.draft()
        with mock.patch('apps.transfers.views.AuditLog.log', return_value=None),                 mock.patch('apps.transfers.views._notify') as notify,                 mock.patch('apps.transfers.views._system_log') as chatter:
            with self.assertRaises(RuntimeError):
                self.sup_c.post(wf._url(tr.id, 'submit'))
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'draft')
        notify.assert_not_called()
        chatter.assert_not_called()

    def test_reject_stale_after_approve(self):
        tr = self.make('pending')
        stale = TransferRequest.objects.get(pk=tr.pk)
        TransferRequest.objects.filter(pk=tr.pk).update(status='approved')
        msgs = TransferRequestMessage.objects.count()
        with mock.patch.object(TransferRequestViewSet, 'get_object', return_value=stale), \
                mock.patch('apps.transfers.views._notify') as notify:
            r = self.adm_c.post(wf._url(tr.id, 'reject'), {'rejection_reason': 'سبب الرفض'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['detail'], 'هذا الطلب لا يمكن رفضه في حالته الحالية')
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'approved')
        self.assertEqual(AuditLog.objects.filter(action='transfer_rejected').count(), 0)
        self.assertEqual(TransferRequestMessage.objects.count(), msgs)
        notify.assert_not_called()

    def test_reject_forbidden_writes_nothing(self):
        tr = self.make('pending')
        r = self.req_c.post(wf._url(tr.id, 'reject'), {'rejection_reason': 'سبب الرفض'}, format='json')
        self.assertEqual(r.status_code, 403)
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'pending')
        self.assertEqual(AuditLog.objects.filter(action='transfer_rejected').count(), 0)
