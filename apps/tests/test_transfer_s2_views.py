"""S2 task 4: approve with «مباشر», write on pack, cancel guard, detail flags."""
from decimal import Decimal
from unittest import mock

from apps.tests import test_transfer_workflow as wf
from apps.tests.factories import make_hq
from apps.transfers import writer as W
from apps.transfers.models import TransferRequest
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

    def test_approve_robot_still_refused(self):
        tr = self.pending()
        r = self.approve(tr, vehicle='robot')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['detail'], 'غير متاح بعد — يأتي في المرحلة التالية')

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
