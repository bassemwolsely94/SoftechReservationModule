"""S2 task 4: approve with «مباشر», write on pack, cancel guard, detail flags."""
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.utils import timezone

from apps.audit.models import AuditLog
from apps.branches.models import HQNotConfigured
from apps.tests import test_transfer_workflow as wf
from apps.tests.factories import make_hq
from apps.transfers import writer as W
from apps.transfers import writer_125
from apps.transfers.models import TransferLot, TransferRequest
from apps.transfers.writer import WriteOutcome

ON = 'apps.transfers.writer.writer_allowed'
WT = 'apps.transfers.writer.write_transfer'
_url, LIVE, _live = wf._url, wf.LIVE, wf._live


class ApprovePackTests(wf.WorkflowBase):
    def setUp(self):
        super().setUp()
        make_hq('100', testcase=self)
        self.b170.db_host = '10.0.0.170'
        self.b170.save()
        self.mgr.softech_user_id = '1509'
        self.mgr.save()

    def approve(self, tr, vehicle='direct', switch=True):
        body = dict(self.all_lines(), vehicle=vehicle)
        with mock.patch(LIVE, return_value=_live()), mock.patch(ON, return_value=switch):
            return self.mgr_c.post(_url(tr.id, 'approve'), body, format='json')

    def pack_body(self, a='2', b='2'):
        return {'lines': [{'item_id': self.i1.id, 'packed_quantity': a},
                          {'item_id': self.i2.id, 'packed_quantity': b}]}

    def approved_direct(self):
        tr = self.pending()
        r = self.approve(tr)
        self.assertEqual(r.status_code, 200, r.content)
        tr.refresh_from_db()
        return tr

    # ── approve ──
    def test_approve_direct_when_available(self):
        tr = self.approved_direct()
        self.assertEqual((tr.status, tr.vehicle), ('approved', 'direct'))

    def test_approve_direct_refused_switch_off(self):
        tr = self.pending()
        r = self.approve(tr, switch=False)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['detail'], 'الإدخال المباشر غير مفعّل')
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'pending')

    def test_approve_direct_refused_no_usercode(self):
        tr = self.pending()
        self.mgr.softech_user_id = ''
        self.mgr.save()
        r = self.approve(tr)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['detail'], W.REFUSE_NO_USER)

    def test_approve_direct_refused_hq_sender(self):
        tr = self.pending()
        TransferRequest.objects.filter(pk=tr.pk).update(supplying_branch=make_hq('100'))
        self.adm.softech_user_id = '1'
        self.adm.save()
        body = dict(self.all_lines(), vehicle='direct')
        with mock.patch(LIVE, return_value=({'100': {'IT001': 10.0, 'IT002': 10.0}}, [], {})),                 mock.patch(ON, return_value=True):
            r = self.adm_c.post(_url(tr.id, 'approve'), body, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['detail'], W.REFUSE_HQ)

    def test_approve_robot_refused_while_switch_off(self):
        # S3: the robot vehicle is judged by apps.transfers.robot.robot_refusal (its own switch, off by default)
        tr = self.pending()
        r = self.approve(tr, vehicle='robot')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['detail'], 'إدخال الروبوت غير مفعّل')

    # ── pack ──
    def test_pack_direct_writes(self):
        tr = self.approved_direct()
        seen = {}

        def fake(t, profile, request=None):
            seen['status'] = TransferRequest.objects.get(pk=t.pk).status
            return WriteOutcome('written', 77, 'تم', TransferRequest.objects.get(pk=t.pk))
        with mock.patch(WT, side_effect=fake) as m:
            r = self.pk_c.post(_url(tr.id, 'pack'), self.pack_body(), format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(m.call_count, 1)
        self.assertEqual(seen['status'], 'packed')
        self.assertEqual(r.json()['write'], {'kind': 'written', 'docnumber': 77, 'detail': 'تم'})

    def test_pack_manual_no_write(self):
        tr = self.approved()
        with mock.patch(WT) as m:
            r = self.pk_c.post(_url(tr.id, 'pack'), self.pack_body(), format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIsNone(r.json()['write'])
        m.assert_not_called()

    def test_pack_direct_switch_off_stays_packed(self):
        tr = self.approved_direct()
        with mock.patch(ON, return_value=False):
            r = self.pk_c.post(_url(tr.id, 'pack'), self.pack_body(), format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['status'], 'packed')
        self.assertEqual(r.json()['write']['kind'], 'blocked')

    def test_pack_all_zero_direct_no_write(self):
        tr = self.approved_direct()
        with mock.patch(WT) as m:
            r = self.pk_c.post(_url(tr.id, 'pack'), self.pack_body('0', '0'), format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['status'], 'cancelled')
        self.assertIsNone(r.json()['write'])
        m.assert_not_called()

    # ── cancel ──
    def test_cancel_writing_refused(self):
        tr = self.draft()
        TransferRequest.objects.filter(pk=tr.pk).update(status='writing', vehicle='direct')
        r = self.sup_c.post(_url(tr.id, 'cancel'))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['detail'], 'جارٍ الإدخال — تحقق أولاً')

    # ── detail flags ──
    def test_detail_flags(self):
        tr = self.draft()
        TransferRequest.objects.filter(pk=tr.pk).update(
            status='write_failed', vehicle='direct', write_error='x', reviewed_by=self.mgr)
        r = self.pk_c.get(_url(tr.id)).json()
        self.assertTrue(r['can_retry_write'])
        self.assertFalse(r['can_resolve_write'])
        self.assertEqual(r['write_error'], 'x')
        r = self.mgr_c.get(_url(tr.id)).json()
        self.assertTrue(r['can_resolve_write'])

    def test_detail_direct_flags_pending(self):
        tr = self.pending()
        with mock.patch(ON, return_value=True):
            r = self.mgr_c.get(_url(tr.id)).json()
        self.assertTrue(r['direct_available'])
        self.assertEqual(r['direct_refusal'], '')
        with mock.patch(ON, return_value=False):
            r = self.mgr_c.get(_url(tr.id)).json()
        self.assertFalse(r['direct_available'])
        self.assertEqual(r['direct_refusal'], W.REFUSE_SWITCH_OFF)


# ── task 5: preview / retry / resolve ──────────────────────────────────────────────────────────────

CONNECT = 'apps.transfers.writer.connect_sender'
PLAN = 'apps.transfers.writer.build_plan'
RECHECK = 'apps.transfers.writer.recheck'
ADOPT = 'apps.transfers.writer.adopt_or_none'


class PreviewRetryResolveTests(ApprovePackTests):
    def packed_direct(self):
        tr = self.approved_direct()
        outcome = WriteOutcome('blocked', None, 'x', tr)
        with mock.patch(WT, return_value=outcome):
            r = self.pk_c.post(_url(tr.id, 'pack'), self.pack_body(), format='json')
        self.assertEqual(r.status_code, 200, r.content)
        tr.refresh_from_db()
        return tr

    def plan_for(self, tr):
        lines = [writer_125.Doc125Line(
            itemcode=l.line.item.softech_id, qty=l.packed_qty, unit='pack', packqty=1, expiry=l.expiry or date(2027, 1, 31),
            stock_before=Decimal('50'), cost=Decimal('3.5'), saleprice=Decimal('10'), saletax=Decimal('0'),
            listcost=Decimal('4'), batch=l.batch or '')
            for l in TransferLot.objects.filter(line__request=tr, packed_qty__gt=0).select_related('line__item')]
        return writer_125.Doc125Plan(branchcode='170', storecode='170', to_branchcode='150', to_storecode='150',
                                     usercode='1509', lines=lines, reference=f'TR{tr.pk}')

    def get_preview(self, tr, client=None):
        with mock.patch(CONNECT, return_value=mock.MagicMock()), mock.patch(PLAN, return_value=self.plan_for(tr)), \
                mock.patch(RECHECK, return_value=''):
            return (client or self.mgr_c).get(_url(tr.id, 'preview-125'))

    def stuck(self, status='write_failed', vehicle='direct'):
        tr = self.packed_direct()
        TransferRequest.objects.filter(pk=tr.pk).update(status=status, vehicle=vehicle, write_error='boom')
        tr.refresh_from_db()
        return tr

    # ── preview ──
    def test_preview_returns_rows(self):
        tr = self.packed_direct()
        r = self.get_preview(tr, self.adm_c)           # admin: the cost gate is open
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertEqual(d['header']['vf2'], f'TR{tr.pk}')
        self.assertEqual(len(d['lines']), TransferLot.objects.filter(line__request=tr, packed_qty__gt=0).count())
        self.assertEqual(d['refusal'], '')
        self.assertEqual(d['docnumber_note'], 'يُحدد عند الإدخال')
        for k in ('transprice', 'newcostprice', 'rcostprice', 'transprice_total'):
            self.assertIsNotNone(d['lines'][0][k])
        self.assertIsNotNone(d['header']['docvalue'])

    def test_preview_hides_cost_and_never_writes(self):
        tr = self.packed_direct()
        boom = mock.Mock(side_effect=AssertionError('preview must not write'))
        with mock.patch.object(writer_125, '_run_sets', boom), mock.patch.object(writer_125, '_write_tx', boom):
            r = self.get_preview(tr, self.req_c)
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertTrue(all(ln['transprice'] is None and ln['itemsaleprice_tax'] is None for ln in d['lines']))
        docvalues = [k for k in d['header'] if k.startswith('docvalue')]
        self.assertTrue(docvalues)
        self.assertTrue(all(d['header'][k] is None for k in docvalues))
        bad = ('price', 'cost', 'value', 'total')
        for row in [d['header']] + d['lines']:
            self.assertTrue(all(v is None for k, v in row.items() if any(w in k for w in bad)), row)
        for ln in d['lines']:
            for k in ('newcostprice', 'rcostprice', 'transprice_total'):
                self.assertIsNone(ln[k])
            self.assertIsNotNone(ln['transqty'])
            self.assertIsNotNone(ln['itemexpirydate'])
        boom.assert_not_called()

    def test_preview_unreachable_503(self):
        tr = self.packed_direct()
        with mock.patch(CONNECT, side_effect=W.SenderUnreachable('x')):
            r = self.mgr_c.get(_url(tr.id, 'preview-125'))
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()['detail'], W.MSG_UNREACHABLE)

    def test_preview_wrong_status_400(self):
        tr = self.pending()
        r = self.mgr_c.get(_url(tr.id, 'preview-125'))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['detail'], 'لا توجد معاينة لهذه الحالة')

    # ── retry ──
    def test_retry_write_permission_403(self):
        tr = self.stuck()
        with mock.patch(WT) as m:
            r = self.oth_c.post(_url(tr.id, 'retry-write'))
        self.assertIn(r.status_code, (403, 404))
        r = self.req_c.post(_url(tr.id, 'retry-write'))
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()['detail'], 'التجهيز للفرع المصدر أو الإدارة فقط')
        m.assert_not_called()

    def test_retry_write_runs(self):
        tr = self.stuck()
        with mock.patch(WT, return_value=WriteOutcome('written', 88, 'تم', tr)) as m:
            r = self.pk_c.post(_url(tr.id, 'retry-write'))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(m.call_count, 1)
        self.assertEqual(r.json()['write'], {'kind': 'written', 'docnumber': 88, 'detail': 'تم'})

    def test_retry_write_blocked_400(self):
        tr = self.stuck()
        with mock.patch(WT, return_value=WriteOutcome('blocked', None, 'مشغول', tr)):
            r = self.pk_c.post(_url(tr.id, 'retry-write'))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['detail'], 'مشغول')

    def test_retry_write_hq_not_configured_400(self):
        tr = self.stuck()
        with mock.patch(WT, side_effect=HQNotConfigured('x')):
            r = self.pk_c.post(_url(tr.id, 'retry-write'))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['write'], {'kind': 'blocked', 'docnumber': None, 'detail': W.REFUSE_HQ})

    def test_pack_hq_not_configured_stays_200(self):
        tr = self.approved_direct()
        with mock.patch(WT, side_effect=HQNotConfigured('x')):
            r = self.pk_c.post(_url(tr.id, 'pack'), self.pack_body(), format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['status'], 'packed')
        self.assertEqual(r.json()['write']['kind'], 'blocked')

    # ── resolve ──
    def resolve(self, tr, client=None, action='manual', reason='السبب هنا'):
        return (client or self.mgr_c).post(_url(tr.id, 'resolve-write'),
                                           {'action': action, 'reason': reason}, format='json')

    def test_resolve_manual_after_lookup(self):
        tr = self.stuck()
        with mock.patch(ADOPT, return_value=None):
            r = self.resolve(tr)
        self.assertEqual(r.status_code, 200, r.content)
        tr.refresh_from_db()
        self.assertEqual((tr.vehicle, tr.status, tr.write_error), ('manual', 'packed', ''))
        self.assertTrue(tr.can_send_to_erp)
        a = AuditLog.objects.filter(action='transfer_write_to_manual', object_id=str(tr.pk)).first()
        self.assertIsNotNone(a)
        self.assertEqual(a.note, 'السبب هنا')

    def test_resolve_found_adopts(self):
        tr = self.stuck()

        def fake(t, profile, request=None):
            TransferRequest.objects.filter(pk=t.pk).update(status='sent_to_erp', erp_reference='26188')
            return WriteOutcome('adopted', 26188, W.MSG_ADOPTED.format(n=26188), TransferRequest.objects.get(pk=t.pk))
        with mock.patch(ADOPT, side_effect=fake):
            r = self.resolve(tr)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['write']['kind'], 'adopted')
        self.assertEqual(r.json()['write']['detail'], 'الإذن موجود بالفعل — رقم 26188')
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'sent_to_erp')

    def test_resolve_unreachable_changes_nothing(self):
        tr = self.stuck()
        before = AuditLog.objects.count()
        with mock.patch(ADOPT, side_effect=W.SenderUnreachable('x')):
            r = self.resolve(tr)
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()['detail'], W.MSG_UNREACHABLE)
        tr.refresh_from_db()
        self.assertEqual((tr.status, tr.vehicle), ('write_failed', 'direct'))
        self.assertEqual(AuditLog.objects.count(), before)

    def test_resolve_cancel(self):
        tr = self.stuck()
        with mock.patch(ADOPT, return_value=None):
            r = self.resolve(tr, action='cancel', reason='لن يُرسل')
        self.assertEqual(r.status_code, 200, r.content)
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'cancelled')
        a = AuditLog.objects.filter(action='transfer_cancelled', object_id=str(tr.pk)).first()
        self.assertIsNotNone(a)
        self.assertEqual(a.note, 'لن يُرسل')

    def test_resolve_non_approver_403(self):
        tr = self.stuck()
        with mock.patch(ADOPT) as m:
            r = self.resolve(tr, client=self.req_c)
        self.assertEqual(r.status_code, 403)
        m.assert_not_called()

    def test_resolve_short_reason_400(self):
        tr = self.stuck()
        with mock.patch(ADOPT) as m:
            r = self.resolve(tr, reason=' ab ')
        self.assertEqual(r.status_code, 400)
        m.assert_not_called()

    def test_resolve_wrong_state_400(self):
        tr = self.packed_direct()           # packed + direct + switch ON (default patched? no: ON unpatched -> off)
        TransferRequest.objects.filter(pk=tr.pk).update(status='approved')
        with mock.patch(ADOPT) as m:
            r = self.resolve(tr)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['detail'], 'لا يمكن تنفيذ هذا الإجراء في حالته الحالية')
        m.assert_not_called()

    def test_resolve_fresh_writing_refused(self):
        tr = self.stuck(status='writing')
        with mock.patch(ADOPT) as m:
            r = self.resolve(tr)
        self.assertEqual(r.status_code, 400)
        m.assert_not_called()

    def test_resolve_stale_writing_allowed(self):
        tr = self.stuck(status='writing')
        TransferRequest.objects.filter(pk=tr.pk).update(updated_at=timezone.now() - timedelta(seconds=W.STALE_SECONDS + 5))
        with mock.patch(ADOPT, return_value=None):
            r = self.resolve(tr)
        self.assertEqual(r.status_code, 200, r.content)

    def test_resolve_retry_slipped_in_refused(self):
        """A retry that moved the row to a fresh `writing` between the lookup and the transition is refused."""
        tr = self.stuck()

        def slip(t, profile, request=None):
            TransferRequest.objects.filter(pk=t.pk).update(status='writing', updated_at=timezone.now())
        with mock.patch(ADOPT, side_effect=slip):
            r = self.resolve(tr)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['detail'], 'لا يمكن تنفيذ هذا الإجراء في حالته الحالية')
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'writing')
        self.assertFalse(AuditLog.objects.filter(action='transfer_write_to_manual', object_id=str(tr.pk)).exists())

    def test_preview_read_error_503(self):
        tr = self.packed_direct()
        closed = mock.MagicMock()
        with mock.patch(CONNECT, return_value=closed), mock.patch(PLAN, side_effect=RuntimeError('JZ0T3')):
            r = self.mgr_c.get(_url(tr.id, 'preview-125'))
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()['detail'], W.MSG_UNREACHABLE)
        closed.close.assert_called()

    def test_resolve_packed_direct_switch_off_allowed(self):
        tr = self.packed_direct()
        with mock.patch(ON, return_value=False), mock.patch(CONNECT) as conn:
            r = self.resolve(tr)
        self.assertEqual(r.status_code, 200, r.content)
        conn.assert_not_called()                    # R16: never claimed → no stamp lookup
        tr.refresh_from_db()
        self.assertEqual((tr.vehicle, tr.status), ('manual', 'packed'))

    def test_resolve_packed_direct_refused_gate_allowed(self):
        """R16: the real path (adopt_or_none NOT mocked) works with the sender's db_host blank — a packed
        direct transfer was never claimed, so resolve does no lookup and needs no SOFTECH host."""
        tr = self.packed_direct()
        self.b170.db_host = ''
        self.b170.save()
        with mock.patch(ON, return_value=True), \
                mock.patch('apps.transfers.writer.get_branch_connection') as gc, \
                mock.patch('apps.transfers.writer.lookup_stamp') as look:
            detail = self.mgr_c.get(_url(tr.id)).json()
            self.assertTrue(detail['can_resolve_write'])           # the serializer flag uses the same rule
            r = self.resolve(tr)
        self.assertEqual(r.status_code, 200, r.content)
        gc.assert_not_called()
        look.assert_not_called()
        tr.refresh_from_db()
        self.assertEqual((tr.vehicle, tr.status, tr.write_error), ('manual', 'packed', ''))
        a = AuditLog.objects.filter(action='transfer_write_to_manual', object_id=str(tr.pk)).first()
        self.assertEqual((a.old_data['vehicle'], a.new_data['vehicle']), ('direct', 'manual'))

    def test_resolve_packed_direct_cancel_no_lookup(self):
        tr = self.packed_direct()
        with mock.patch(ON, return_value=False), mock.patch(ADOPT) as adopt:
            r = self.resolve(tr, action='cancel', reason='لن يُرسل')
        self.assertEqual(r.status_code, 200, r.content)
        adopt.assert_not_called()
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'cancelled')

    def test_detail_can_resolve_packed_direct_switch_off(self):
        tr = self.packed_direct()
        with mock.patch(ON, return_value=False):
            self.assertTrue(self.mgr_c.get(_url(tr.id)).json()['can_resolve_write'])
            self.assertFalse(self.req_c.get(_url(tr.id)).json()['can_resolve_write'])    # not an approver
        with mock.patch(ON, return_value=True):
            self.assertFalse(self.mgr_c.get(_url(tr.id)).json()['can_resolve_write'])   # the writer goes on

    # ── a packed direct transfer whose write never started (pack-time busy/blocked): retry shows ──
    def test_detail_can_retry_packed_direct_never_started(self):
        tr = self.packed_direct()
        with mock.patch(ON, return_value=True):
            d = self.pk_c.get(_url(tr.id)).json()
            self.assertTrue(d['can_retry_write'])
            self.assertFalse(d['can_resolve_write'])                                     # never both
            self.assertFalse(self.req_c.get(_url(tr.id)).json()['can_retry_write'])      # may not pack
        with mock.patch(ON, return_value=False):                                         # gate shut: way out only
            self.assertFalse(self.pk_c.get(_url(tr.id)).json()['can_retry_write'])

    def test_detail_no_retry_for_packed_manual(self):
        tr = self.packed_direct()
        TransferRequest.objects.filter(pk=tr.pk).update(vehicle='manual')
        with mock.patch(ON, return_value=True):
            self.assertFalse(self.pk_c.get(_url(tr.id)).json()['can_retry_write'])

    def test_retry_packed_direct_runs_the_guarded_write(self):
        tr = self.packed_direct()
        with mock.patch(WT, return_value=WriteOutcome('written', 91, 'تم', tr)) as m:
            r = self.pk_c.post(_url(tr.id, 'retry-write'))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(m.call_count, 1)                    # write_transfer owns lock, claim and lookup-first
        self.assertEqual(r.json()['write']['kind'], 'written')

    def refused(self, reason='الرصيد تغيّر: «صنف» — أعد التجهيز'):
        tr = self.approved_direct()
        TransferRequest.objects.filter(pk=tr.pk).update(write_error=reason)
        tr.refresh_from_db()
        return tr

    def test_resolve_refused_to_manual_stays_approved(self):
        tr = self.refused()
        lots_before = list(TransferLot.objects.filter(line__request=tr).values_list('id', 'expiry', 'qty'))
        detail = self.mgr_c.get(_url(tr.id)).json()
        self.assertTrue(detail['can_resolve_write'])
        self.assertEqual(detail['write_error'], tr.write_error)
        with mock.patch(ADOPT) as adopt, mock.patch(CONNECT) as conn:
            r = self.resolve(tr, reason='الصنف نفد من التشغيلة')
        self.assertEqual(r.status_code, 200, r.content)
        adopt.assert_not_called()
        conn.assert_not_called()
        tr.refresh_from_db()
        self.assertEqual((tr.status, tr.vehicle, tr.write_error), ('approved', 'manual', ''))
        self.assertTrue(tr.can_pack)                                 # re-pack on the manual route
        self.assertEqual(list(TransferLot.objects.filter(line__request=tr).values_list('id', 'expiry', 'qty')),
                         lots_before)                                # lot choice untouched
        a = AuditLog.objects.filter(action='transfer_write_to_manual', object_id=str(tr.pk)).first()
        self.assertEqual(a.note, 'الصنف نفد من التشغيلة')
        self.assertEqual((a.old_data['status'], a.new_data['status'], a.new_data['vehicle']),
                         ('approved', 'approved', 'manual'))
        self.assertTrue(tr.messages.filter(message__contains='الصنف نفد من التشغيلة').exists())

    def test_resolve_refused_cancel_not_allowed(self):
        tr = self.refused()
        r = self.resolve(tr, action='cancel')
        self.assertEqual(r.status_code, 400)
        tr.refresh_from_db()
        self.assertEqual((tr.status, tr.vehicle), ('approved', 'direct'))

    def test_resolve_refused_non_approver_403(self):
        tr = self.refused()
        r = self.resolve(tr, client=self.req_c)
        self.assertEqual(r.status_code, 403)
        self.assertFalse(self.req_c.get(_url(tr.id)).json()['can_resolve_write'])

    def test_resolve_approved_without_error_400(self):
        tr = self.approved_direct()
        r = self.resolve(tr)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(self.mgr_c.get(_url(tr.id)).json()['can_resolve_write'])

    def test_resolve_packed_direct_gate_open_refused(self):
        tr = self.packed_direct()
        with mock.patch(ON, return_value=True), mock.patch(ADOPT) as m:
            r = self.resolve(tr)
        self.assertEqual(r.status_code, 400)
        m.assert_not_called()


# ── R18: resolve-write's matrix gate is `view`; approval.approver_refusal is the real gate ──────────────
from django.core.management import call_command                        # noqa: E402  (keeps the S2 test blocks in order)
from django.test import override_settings                               # noqa: E402  (same block)
from apps.tests.factories import make_user                              # noqa: E402  (same block)


class ResolveWriteSeededMatrixTests(wf.WorkflowBase):
    # borrowed helpers only — inheriting the S2 classes would re-run all their tests
    approve = ApprovePackTests.approve
    pack_body = ApprovePackTests.pack_body
    approved_direct = ApprovePackTests.approved_direct
    packed_direct = PreviewRetryResolveTests.packed_direct
    stuck = PreviewRetryResolveTests.stuck
    resolve = PreviewRetryResolveTests.resolve

    def setUp(self):
        call_command('seed_permissions', verbosity=0)                     # the real matrix (unseeded fails open)
        super().setUp()
        make_hq('100', testcase=self)
        self.b170.db_host = '10.0.0.170'
        self.b170.save()
        self.mgr.softech_user_id = '1509'
        self.mgr.save()
        _, self.qa, self.qa_c = make_user('s2_qa', role='quality_manager', branch=self.b150, access_all=True)

    def test_quality_manager_approver_can_resolve(self):
        tr = self.stuck()
        with mock.patch(ADOPT, return_value=None):
            r = self.resolve(tr, client=self.qa_c)
        self.assertEqual(r.status_code, 200, r.content)
        tr.refresh_from_db()
        self.assertEqual((tr.vehicle, tr.status), ('manual', 'packed'))

    def test_middleware_map_gives_resolve_write_the_view_gate(self):
        # the middleware map and the view's matrix gate must agree (CI log-mode sweep, 2026-12-06)
        from core.middleware.module_access import required
        self.assertEqual(required('/api/transfers/5/resolve-write/', 'POST'), ('transfers', ('view',)))

    @override_settings(RBAC_ENFORCEMENT='enforce')
    def test_quality_manager_can_resolve_with_enforcement_on(self):
        tr = self.stuck()
        with mock.patch(ADOPT, return_value=None):
            r = self.resolve(tr, client=self.qa_c)
        self.assertEqual(r.status_code, 200, r.content)

    @override_settings(RBAC_ENFORCEMENT='enforce')
    def test_non_approver_still_refused_with_enforcement_on(self):
        _, _, viewer_c = make_user('s2_viewer', role='viewer', branch=self.b150, access_all=True)
        tr = self.stuck()
        r = self.resolve(tr, client=viewer_c)
        self.assertEqual(r.status_code, 403, r.content)
        tr.refresh_from_db()
        self.assertNotEqual(tr.vehicle, 'manual')
