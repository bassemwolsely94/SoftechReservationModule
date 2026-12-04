"""Final whole-branch review fixes for the branch-transfer Stage 1 work (I1-I7, I8 server side)."""
import datetime
from decimal import Decimal
from unittest import mock

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.tests.factories import make_item, make_user
from apps.tests.test_transfer_workflow import LIVE, WorkflowBase, _live, _lot, _url
from apps.transfers import approval
from apps.transfers.models import TransferLot, TransferRequest, TransferRequestItem

D = datetime.date


def _approve_body(*qtys, ids):
    return {'vehicle': 'manual', 'items': [{'item_id': i, 'approved_quantity': q} for i, q in zip(ids, qtys)]}


class ApproveCapAndCompleteness(WorkflowBase):
    def test_approve_above_requested_is_400_and_changes_nothing(self):          # I1
        tr = self.pending()                                       # i1 x3, i2 x2
        with mock.patch(LIVE, return_value=_live(a=50.0, b=50.0)):
            r = self.mgr_c.post(_url(tr.id, 'approve'),
                                _approve_body('15', '2', ids=(self.i1.id, self.i2.id)), format='json')
        self.assertEqual(r.status_code, 400, r.content)
        self.assertIn('صنف أول', r.json()['detail'])
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'pending')
        self.assertFalse(tr.items.filter(approved_quantity__isnull=False).exists())

    def test_approve_equal_or_lower_still_works(self):
        tr = self.pending()
        with mock.patch(LIVE, return_value=_live()):
            r = self.mgr_c.post(_url(tr.id, 'approve'),
                                _approve_body('3', '1', ids=(self.i1.id, self.i2.id)), format='json')
        self.assertEqual(r.status_code, 200, r.content)

    def test_approve_must_list_every_line(self):                                # I8 server
        tr = self.pending()
        for body in ({'vehicle': 'manual'},
                     {'vehicle': 'manual', 'items': [{'item_id': self.i1.id, 'approved_quantity': '3'}]}):
            with mock.patch(LIVE, return_value=_live()):
                r = self.mgr_c.post(_url(tr.id, 'approve'), body, format='json')
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.json()['detail'], 'يجب تأكيد كل الأصناف')
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'pending')


class SeededMatrixTests(WorkflowBase):
    """I2 - the real seeded matrix (unseeded tests fail open and hid the disagreement)."""

    def setUp(self):
        call_command('seed_permissions', verbosity=0)
        super().setUp()
        _, self.qa, self.qa_c = make_user('wf_qa', role='quality_manager', branch=self.b150, access_all=True)
        _, self.sales, self.sales_c = make_user('wf_sales', role='salesperson', branch=self.b150)

    def _lots_body(self, tr):
        out = []
        for ln in tr.items.select_related('item'):
            code = ln.item.softech_id
            out.append({'item_id': ln.item_id, 'lots': [{
                'expiry': '2027-01-31', 'storecode': '170', 'batch': 'B2027-01-31', 'qty': str(ln.quantity),
                'unit': 'pack'}]})
        return {'lines': out}

    def test_quality_manager_approves_via_approval_py_with_view_only_matrix(self):     # F5
        tr = self.pending()
        with mock.patch(LIVE, return_value=_live()):
            r = self.qa_c.post(_url(tr.id, 'approve'),
                               _approve_body('3', '2', ids=(self.i1.id, self.i2.id)), format='json')
        self.assertEqual(r.status_code, 200, r.content)

    def test_quality_manager_still_refused_on_transits(self):                          # F5
        import datetime as dt
        from apps.transits.models import InTransitTransfer
        t = InTransitTransfer.objects.create(
            erp_doc_number='900001', erp_supplying_branch_code='170', erp_receiving_branch_code='150',
            supplying_branch=self.b170, receiving_branch=self.b150, issue_date=dt.date(2026, 11, 1))
        for action in ('add-note', 'mark-received', 'force-close'):
            r = self.qa_c.post(f'/api/transits/{t.pk}/{action}/', {'body': 'x'}, format='json')
            self.assertEqual(r.status_code, 403, (action, r.content[:120]))

    def test_pharmacist_refused_approve_by_approval_py_with_its_reason(self):          # F5
        tr = self.pending()
        with mock.patch(LIVE, return_value=_live()):
            r = self.pk_c.post(_url(tr.id, 'approve'),
                               _approve_body('3', '2', ids=(self.i1.id, self.i2.id)), format='json')
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()['detail'], approval.REASON_NOT_MANAGER)

    def test_quality_manager_cancels_a_packed_transfer(self):                          # F5 + M5
        tr = self.approved()
        r = self.pk_c.post(_url(tr.id, 'pack'), {'lines': [
            {'item_id': self.i1.id, 'packed_quantity': '3'}, {'item_id': self.i2.id, 'packed_quantity': '2'}]},
            format='json')
        self.assertEqual(r.status_code, 200, r.content)
        r = self.qa_c.post(_url(tr.id, 'cancel-packed'), {'reason': 'خطأ في التجهيز'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)

    def test_salesperson_can_put_lots(self):
        tr = self.draft()
        r = self.sales_c.put(_url(tr.id, 'lots'), self._lots_body(tr), format='json')
        self.assertEqual(r.status_code, 200, r.content)

    def test_supervisor_can_put_lots(self):
        tr = self.draft()
        r = self.sup_c.put(_url(tr.id, 'lots'), self._lots_body(tr), format='json')
        self.assertEqual(r.status_code, 200, r.content)

    def test_pharmacist_is_still_refused_approve(self):
        tr = self.pending()
        with mock.patch(LIVE, return_value=_live()):
            r = self.pk_c.post(_url(tr.id, 'approve'),
                               _approve_body('3', '2', ids=(self.i1.id, self.i2.id)), format='json')
        self.assertEqual(r.status_code, 403)

    def _salesperson_manager(self, name, erp_branch, home):
        from apps.users.models import ERPUser
        _, prof, c = make_user(name, role='salesperson', branch=home)
        ERPUser.objects.create(username=name, user_group='11', branch_code=erp_branch, is_active=True)
        return prof, c

    def test_salesperson_group11_manager_of_the_sending_branch_approves(self):     # owner decision D5
        tr = self.pending()
        _, c = self._salesperson_manager('wf_sales_mgr', '170', self.b170)
        with mock.patch(LIVE, return_value=_live()):
            r = c.post(_url(tr.id, 'approve'), _approve_body('3', '2', ids=(self.i1.id, self.i2.id)),
                       format='json')
        self.assertEqual(r.status_code, 200, r.content)

    def test_plain_salesperson_is_refused_by_approval_py(self):
        tr = self.pending()
        with mock.patch(LIVE, return_value=_live()):
            r = self.sales_c.post(_url(tr.id, 'approve'), _approve_body('3', '2', ids=(self.i1.id, self.i2.id)),
                                  format='json')
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()['detail'], approval.REASON_NOT_MANAGER)

    def test_middleware_maps_put_lots_to_the_preparer_grants(self):
        from core.middleware import module_access
        self.assertEqual(module_access.required('/api/transfers/5/lots/', 'PUT'),
                         ('transfers', ('create', 'edit', 'approve')))


class TwoPersonRuleTests(WorkflowBase):
    """I6 - anyone who saved lots or submitted in this cycle is refused approval."""

    def _lots_body(self, tr):
        return {'lines': [{'item_id': ln.item_id, 'lots': [{
            'expiry': '2027-01-31', 'storecode': '170', 'batch': 'B2027-01-31', 'qty': str(ln.quantity),
            'unit': 'pack'}]} for ln in tr.items.all()]}

    def test_lots_saver_is_refused_even_when_someone_else_submitted(self):
        tr = self.draft()
        r = self.adm_c.put(_url(tr.id, 'lots'), self._lots_body(tr), format='json')      # admin saves lots
        self.assertEqual(r.status_code, 200, r.content)
        r = self.sup_c.post(_url(tr.id, 'submit'))                                        # a colleague submits
        self.assertEqual(r.status_code, 200, r.content)
        tr.refresh_from_db()
        self.assertEqual(tr.prepared_by_id, self.sup.id)
        with mock.patch(LIVE, return_value=_live()):
            r = self.adm_c.post(_url(tr.id, 'approve'),
                                _approve_body('3', '2', ids=(self.i1.id, self.i2.id)), format='json')
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()['detail'], approval.REASON_PREPARER)
        self.assertEqual(approval.REASON_PREPARER, 'شارك في تجهيز هذا التحويل — لا يمكنه اعتماده')

    def test_earlier_cycle_preparer_allowed_after_revision_unless_in_current_cycle(self):
        tr = self.draft()
        self.adm_c.put(_url(tr.id, 'lots'), self._lots_body(tr), format='json')          # cycle 1: admin
        self.assertEqual(self.sup_c.post(_url(tr.id, 'submit')).status_code, 200)
        r = self.mgr_c.post(_url(tr.id, 'revision'), {'revision_notes': 'عدّل الكميات'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        tr.refresh_from_db()
        self.assertEqual((tr.status, tr.preparer_ids), ('needs_revision', []))
        self.assertEqual(self.sup_c.post(_url(tr.id, 'submit')).status_code, 200)        # cycle 2: only sup
        with mock.patch(LIVE, return_value=_live()):
            r = self.adm_c.post(_url(tr.id, 'approve'),
                                _approve_body('3', '2', ids=(self.i1.id, self.i2.id)), format='json')
        self.assertEqual(r.status_code, 200, r.content)                                  # admin: earlier cycle only

    def test_earlier_cycle_preparer_who_prepares_again_is_refused(self):
        tr = self.draft()
        self.adm_c.put(_url(tr.id, 'lots'), self._lots_body(tr), format='json')
        self.sup_c.post(_url(tr.id, 'submit'))
        self.mgr_c.post(_url(tr.id, 'revision'), {'revision_notes': 'عدّل الكميات'}, format='json')
        self.adm_c.put(_url(tr.id, 'lots'), self._lots_body(tr), format='json')          # cycle 2: admin again
        self.sup_c.post(_url(tr.id, 'submit'))
        with mock.patch(LIVE, return_value=_live()):
            r = self.adm_c.post(_url(tr.id, 'approve'),
                                _approve_body('3', '2', ids=(self.i1.id, self.i2.id)), format='json')
        self.assertEqual(r.status_code, 403)

    def test_legacy_pending_request_falls_back_to_prepared_by(self):
        tr = self.pending()
        TransferRequest.objects.filter(pk=tr.pk).update(preparer_ids=None, prepared_by=self.adm)
        tr.refresh_from_db()
        self.assertIn(self.adm.pk, approval.preparer_ids(tr))


class StaleLotRefillAudit(WorkflowBase):
    def test_stale_refill_at_submit_is_audited_and_logged(self):                # I7
        tr = self.draft(qty1='3', qty2='2')
        # lots saved for i1 = 3, then the requested quantity is edited to 4 -> stale at submit
        r = self.sup_c.post(_url(tr.id, 'submit'))
        self.assertEqual(r.status_code, 200)
        TransferRequest.objects.filter(pk=tr.pk).update(status='draft')
        TransferRequestItem.objects.filter(request=tr, item=self.i1).update(quantity=Decimal('4'))
        AuditLog.objects.all().delete()
        r = self.sup_c.post(_url(tr.id, 'submit'))
        self.assertEqual(r.status_code, 200, r.content)
        rows = AuditLog.objects.filter(action='transfer_lots_saved')
        self.assertEqual(rows.count(), 1)
        row = rows.first()
        self.assertEqual(row.note, 'أُعيد اقتراح التشغيلات عند التقديم')
        self.assertEqual(list(row.old_data['lots']), [str(self.i1.id)])
        self.assertEqual(list(row.new_data['lots']), [str(self.i1.id)])
        self.assertNotEqual(row.old_data['lots'][str(self.i1.id)], row.new_data['lots'][str(self.i1.id)])
        msgs = [m.message for m in tr.messages.filter(message_type='system')]
        self.assertTrue(any('أُعيد اقتراح التشغيلات' in m and 'صنف أول' in m for m in msgs), msgs)

    def test_untouched_lots_write_no_refill_audit(self):
        self.pending()
        self.assertFalse(AuditLog.objects.filter(action='transfer_lots_saved',
                                                 note='أُعيد اقتراح التشغيلات عند التقديم').exists())


class PackedInOtherListsTests(WorkflowBase):
    """I4 - a packed (and writing / write_failed) transfer counts wherever approved counts as open."""

    def _tr(self, status='packed', qty='3', **kw):
        tr = TransferRequest.objects.create(requesting_branch=self.b150, supplying_branch=self.b170,
                                            created_by=self.req, status=status, **kw)
        TransferRequestItem.objects.create(request=tr, item=self.i1, quantity=Decimal(qty))
        return tr

    def test_commitments_count_packed(self):
        from apps.supply.engine import commitments
        for st in ('packed', 'writing', 'write_failed'):
            tr = self._tr(st)
            self.assertIn(self.b170.pk, commitments.committed_outbound_by_branch(self.i1.pk), st)
            tr.delete()

    def test_commitments_use_the_packed_quantity(self):                          # I5
        from apps.supply.engine import commitments
        tr = self._tr('packed', qty='5')
        TransferRequestItem.objects.filter(request=tr).update(approved_quantity=4, packed_quantity=2)
        self.assertEqual(commitments.committed_outbound_by_branch(self.i1.pk)[self.b170.pk], 2.0)

    def test_rebalance_open_transfers_count_packed(self):
        from apps.batches import rebalance
        tr = self._tr('packed')
        out = rebalance._open_transfers([{'item': 'IT001'}], {})
        self.assertEqual(out.get(('IT001', '170', '150')), tr.request_number)

    def test_brief_followups_count_stuck_packed(self):
        from apps.insights import brief
        tr = self._tr('packed')
        old = timezone.now() - datetime.timedelta(days=10)
        TransferRequest.objects.filter(pk=tr.pk).update(updated_at=old)
        lines = brief._followups_section(self.b170, timezone.localdate())
        self.assertTrue(any(tr.request_number in ln for ln in lines), lines)

    def test_dashboard_inbound_counts_packed_for_the_sending_branch(self):
        self._tr('packed')
        r = self.pk_c.get('/api/dashboard/summary/')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['transfers']['incoming_to_my_branch'], 1)

    def test_supply_kpis_realized_counts_packed(self):
        from apps.supply.kpis import supply_kpis
        from apps.supply.models import SupplyDecision
        tr = self._tr('packed', qty='5')
        TransferRequestItem.objects.filter(request=tr).update(approved_quantity=4, packed_quantity=2)
        SupplyDecision.objects.create(kind=SupplyDecision.KIND_INTERNAL_TRANSFER, item=self.i1,
                                      branch=self.b150, recommended_qty=5, decided_qty=5,
                                      result_refs={'transfer_requests': [tr.pk]}, idempotency_key='fx-packed')
        s = supply_kpis(days=30)['sourcing']
        self.assertEqual(s['internal_realized_qty'], 2.0)       # packed = realised, at the packed figure


class EffectiveQtyDownstream(WorkflowBase):
    """I5 - packed lower than approved is what reports and the matcher use."""

    def _completed(self, approved='4', packed='2', received='2'):
        tr = TransferRequest.objects.create(requesting_branch=self.b150, supplying_branch=self.b170,
                                            created_by=self.req, status='completed',
                                            completed_at=timezone.now())
        TransferRequestItem.objects.create(request=tr, item=self.i1, quantity=Decimal('5'),
                                           approved_quantity=Decimal(approved), packed_quantity=Decimal(packed),
                                           received_quantity=Decimal(received))
        return tr

    def test_effective_qty_chain(self):
        ln = TransferRequestItem(quantity=Decimal('5'))
        self.assertEqual(ln.effective_qty, Decimal('5'))
        ln.approved_quantity = Decimal('4')
        self.assertEqual(ln.effective_qty, Decimal('4'))
        ln.packed_quantity = Decimal('0')
        self.assertEqual(ln.effective_qty, Decimal('0'))

    def test_discrepancy_report_compares_received_with_packed(self):
        self._completed(approved='4', packed='2', received='2')        # packed 2, received 2 = no gap
        r = self.adm_c.get('/api/transfers/discrepancy-report/')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['total'], 0)
        TransferRequest.objects.all().delete()
        self._completed(approved='4', packed='3', received='2')
        d = self.adm_c.get('/api/transfers/discrepancy-report/').json()['discrepancies']
        self.assertEqual(len(d), 1)
        self.assertEqual((d[0]['expected_quantity'], d[0]['approved_quantity'], d[0]['received_quantity'],
                          d[0]['discrepancy']), (3.0, 4.0, 2.0, 1.0))

    def test_print_receipt_gives_the_effective_figure(self):
        tr = self._completed(approved='4', packed='2', received='2')
        d = self.adm_c.get(_url(tr.id, 'print')).json()
        line = (d.get('items') or d.get('lines'))[0]
        self.assertEqual((line['packed_quantity'], line['effective_quantity']), (2.0, 2.0))

    def test_matcher_matches_the_packed_quantity(self):
        from apps.transfers.erp_matcher import ERPMatcher
        tr = self._completed(approved='4', packed='2', received='2')
        m = ERPMatcher.__new__(ERPMatcher)
        m.transfer = tr
        rows = [['IT001', 2, 10, '170']]            # SOFTECH issued the 2 packed packs
        result, status = m._match_items(rows)
        self.assertEqual(status, 'matched')
        self.assertEqual(result[0]['requested_qty'], 2.0)


class CancelPackedTests(WorkflowBase):
    """M5 (owner 2026-11-29) - an approver cancels a packed transfer, with a required reason."""

    def packed(self):
        tr = self.approved()
        r = self.pk_c.post(_url(tr.id, 'pack'), {'lines': [
            {'item_id': self.i1.id, 'packed_quantity': '3'},
            {'item_id': self.i2.id, 'packed_quantity': '2'}]}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        tr.refresh_from_db()
        return tr

    def test_approver_cancels_with_reason_audited_and_logged(self):
        tr = self.packed()
        r = self.mgr_c.post(_url(tr.id, 'cancel-packed'), {'reason': 'الشحنة لم تخرج'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'cancelled')
        row = AuditLog.objects.get(action='transfer_cancelled')
        self.assertEqual((row.old_data['status'], row.new_data['status'], row.new_data['reason']),
                         ('packed', 'cancelled', 'الشحنة لم تخرج'))
        self.assertTrue(tr.messages.filter(message__contains='الشحنة لم تخرج').exists())

    def test_the_preparer_may_cancel_two_person_rule_does_not_apply(self):
        tr = self.packed()
        r = self.adm_c.post(_url(tr.id, 'cancel-packed'), {'reason': 'خطأ'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)

    def test_empty_reason_is_400(self):
        tr = self.packed()
        for body in ({}, {'reason': '   '}):
            r = self.mgr_c.post(_url(tr.id, 'cancel-packed'), body, format='json')
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.json()['detail'], 'سبب الإلغاء مطلوب')
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'packed')

    def test_pharmacist_is_403_and_can_cancel_flag_follows_the_rule(self):
        tr = self.packed()
        r = self.pk_c.post(_url(tr.id, 'cancel-packed'), {'reason': 'x'}, format='json')
        self.assertEqual(r.status_code, 403)
        self.assertFalse(self.pk_c.get(_url(tr.id)).json()['can_cancel'])
        self.assertTrue(self.mgr_c.get(_url(tr.id)).json()['can_cancel'])
