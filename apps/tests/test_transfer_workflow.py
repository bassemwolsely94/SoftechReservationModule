"""Branch transfer workflow: prepare (lots) -> submit -> approve with vehicle -> pack -> send."""
import datetime
import json
from decimal import Decimal
from unittest import mock

from django.test import TestCase

from apps.audit.models import AuditLog
from apps.batches.models import StockExpiryBalance
from apps.tests.factories import make_branch, make_item, make_user
from apps.transfers.models import TransferLot, TransferRequest, TransferRequestItem
from apps.users.models import ERPUser

D = datetime.date
URL = '/api/transfers/'
LIVE = 'apps.purchasing.isr_fulfillment._live_stock'


def _url(pk, action=''):
    return f'{URL}{pk}/{action}/' if action else f'{URL}{pk}/'


def _lot(code, qty, expiry=D(2027, 1, 31), store='170', branch='170'):
    return StockExpiryBalance.objects.create(
        branch_code=branch, store_code=store, item_code=code, batch_no=f'B{expiry}',
        expiry_date=expiry, qty=Decimal(qty), store_role='live')


def _live(a=10.0, b=10.0):
    return ({'170': {'IT001': a, 'IT002': b}}, [], {})


class WorkflowBase(TestCase):
    def setUp(self):
        self.b150 = make_branch('فرع 150', '150')
        self.b170 = make_branch('فرع 170', '170')
        self.i1 = make_item('صنف أول', 'IT001')
        self.i2 = make_item('صنف ثان', 'IT002')
        _, self.req, self.req_c = make_user('wf_req', role='pharmacist', branch=self.b150)
        _, self.sup, self.sup_c = make_user('wf_sup', role='supervisor', branch=self.b150)
        self.mgr_user, self.mgr, self.mgr_c = make_user('wf_mgr', role='pharmacist', branch=self.b170)
        ERPUser.objects.create(username='wf_mgr', user_group='11', branch_code='170', is_active=True)
        _, self.pk_p, self.pk_c = make_user('wf_pack', role='pharmacist', branch=self.b170)
        _, self.oth, self.oth_c = make_user('wf_oth', role='pharmacist', branch=make_branch('فرع 140', '140'))
        _, self.adm, self.adm_c = make_user('wf_adm', role='admin', branch=self.b150, access_all=True)
        _lot('IT001', '5', D(2027, 1, 31))
        _lot('IT001', '5', D(2028, 1, 31))
        _lot('IT002', '5')

    def draft(self, qty1='3', qty2='2'):
        tr = TransferRequest.objects.create(
            requesting_branch=self.b150, supplying_branch=self.b170, created_by=self.req, status='draft')
        TransferRequestItem.objects.create(request=tr, item=self.i1, quantity=Decimal(qty1))
        TransferRequestItem.objects.create(request=tr, item=self.i2, quantity=Decimal(qty2))
        return tr

    def all_lines(self, a='3', b='2'):
        """The approve body: every line must be listed (final-fix I8)."""
        return {'vehicle': 'manual', 'items': [{'item_id': self.i1.id, 'approved_quantity': a},
                                               {'item_id': self.i2.id, 'approved_quantity': b}]}

    def pending(self, **kw):
        tr = self.draft(**kw)
        r = self.sup_c.post(_url(tr.id, 'submit'))
        self.assertEqual(r.status_code, 200, r.content)
        tr.refresh_from_db()
        return tr

    def approved(self):
        tr = self.pending()
        with mock.patch(LIVE, return_value=_live()):
            r = self.mgr_c.post(_url(tr.id, 'approve'), self.all_lines(), format='json')
        self.assertEqual(r.status_code, 200, r.content)
        tr.refresh_from_db()
        return tr


class WorkflowTests(WorkflowBase):
    def test_full_manual_flow(self):
        tr = self.pending()
        self.assertEqual(tr.prepared_by_id, self.sup.id)
        self.assertEqual(TransferLot.objects.filter(line__request=tr).count(), 2)
        with mock.patch(LIVE, return_value=_live()):
            r = self.mgr_c.post(_url(tr.id, 'approve'), {'vehicle': 'manual', 'items': [
                {'item_id': self.i1.id, 'approved_quantity': '3'},
                {'item_id': self.i2.id, 'approved_quantity': '2'}]}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        tr.refresh_from_db()
        self.assertEqual((tr.status, tr.vehicle, tr.reviewed_by_id), ('approved', 'manual', self.mgr.id))
        r = self.pk_c.post(_url(tr.id, 'pack'), {'lines': [
            {'item_id': self.i1.id, 'packed_quantity': '2'},
            {'item_id': self.i2.id, 'packed_quantity': '2'}]}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        tr.refresh_from_db()
        self.assertEqual((tr.status, tr.packed_by_id), ('packed', self.pk_p.id))
        self.assertIsNotNone(tr.packed_at)
        r = self.pk_c.post(_url(tr.id, 'send-to-erp'), {'erp_reference': '12345'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'sent_to_erp')

    def test_preparer_cannot_approve_own_preparation(self):
        tr = self.pending()
        tr.prepared_by = self.adm
        tr.save(update_fields=['prepared_by'])
        with mock.patch(LIVE, return_value=_live()):
            r = self.adm_c.post(_url(tr.id, 'approve'), self.all_lines(), format='json')
        self.assertEqual(r.status_code, 403)
        self.assertIn('شارك في تجهيز هذا التحويل', r.json()['detail'])

    def test_pharmacist_approve_now_forbidden(self):
        tr = self.pending()
        with mock.patch(LIVE, return_value=_live()):
            r = self.pk_c.post(_url(tr.id, 'approve'), self.all_lines(), format='json')
        self.assertEqual(r.status_code, 403)
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'pending')

    def test_vehicle_robot_refused_while_robot_off(self):   # S3: the robot gate decides (switch off by default)
        tr = self.pending()
        for v in ('robot',):
            with mock.patch(LIVE, return_value=_live()):
                r = self.mgr_c.post(_url(tr.id, 'approve'), {'vehicle': v}, format='json')
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.json()['detail'], 'إدخال الروبوت غير مفعّل')
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'pending')

    def test_approve_refused_when_live_stock_dropped(self):
        tr = self.pending()
        with mock.patch(LIVE, return_value=_live(a=1.0)):
            r = self.mgr_c.post(_url(tr.id, 'approve'), self.all_lines(), format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('صنف أول', r.json()['detail'])
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'pending')

    def test_pack_cannot_raise(self):
        tr = self.approved()
        r = self.pk_c.post(_url(tr.id, 'pack'), {'lines': [
            {'item_id': self.i1.id, 'packed_quantity': '4'},
            {'item_id': self.i2.id, 'packed_quantity': '2'}]}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('لا يمكن زيادة الكمية عند التجهيز', r.json()['detail'])
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'approved')

    def test_pack_keeps_approved_and_sets_packed(self):
        tr = self.approved()
        self.pk_c.post(_url(tr.id, 'pack'), {'lines': [
            {'item_id': self.i1.id, 'packed_quantity': '2'},
            {'item_id': self.i2.id, 'packed_quantity': '2'}]}, format='json')
        line = tr.items.get(item=self.i1)
        self.assertEqual((line.quantity, line.packed_quantity), (Decimal('3'), Decimal('2')))
        d = self.pk_c.get(_url(tr.id)).json()
        self.assertEqual([i['packed_quantity'] for i in d['items']], ['2.000', '2.000'])

    def test_pack_must_list_every_line(self):
        tr = self.approved()
        r = self.pk_c.post(_url(tr.id, 'pack'), {'lines': [
            {'item_id': self.i1.id, 'packed_quantity': '2'}]}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('يجب تأكيد كل الأصناف', r.json()['detail'])
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'approved')

    def test_create_and_submit_goes_through_the_same_rules(self):
        body = {'requesting_branch': self.b150.pk, 'supplying_branch': self.b170.pk, 'notes': '',
                'items': [{'item': self.i1.pk, 'quantity': '3', 'notes': ''}]}
        _, _, viewer_c = make_user('wf_view3', role='viewer', branch=self.b150)
        r = viewer_c.post(f'{URL}?submit=1', body, format='json')
        self.assertEqual(r.status_code, 403, r.content)
        self.assertFalse(TransferRequest.objects.exists())
        r = self.sup_c.post(f'{URL}?submit=1', body, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        tr = TransferRequest.objects.get()
        self.assertEqual((tr.status, tr.prepared_by_id), ('pending', self.sup.id))
        self.assertEqual(TransferLot.objects.filter(line__request=tr).count(), 1)
        body['items'][0]['quantity'] = '500'
        r = self.sup_c.post(f'{URL}?submit=1', body, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(TransferRequest.objects.count(), 1)       # nothing saved on refusal

    def test_manager_of_another_branch_refused(self):
        tr = self.pending()
        make_user('wf_mgr2', role='pharmacist', branch=self.b150)
        ERPUser.objects.create(username='wf_mgr2', user_group='11', branch_code='150', is_active=True)
        from django.contrib.auth import get_user_model
        from rest_framework.test import APIClient
        c = APIClient()
        c.force_authenticate(user=get_user_model().objects.get(username='wf_mgr2'))
        with mock.patch(LIVE, return_value=_live()):
            r = c.post(_url(tr.id, 'approve'), self.all_lines(), format='json')
        self.assertEqual(r.status_code, 403)
        self.assertIn('فرعه الخارجة', r.json()['detail'])

    def test_receiving_branch_pharmacist_cannot_pack(self):
        tr = self.approved()
        r = self.req_c.post(_url(tr.id, 'pack'), {'lines': [
            {'item_id': self.i1.id, 'packed_quantity': '1'},
            {'item_id': self.i2.id, 'packed_quantity': '1'}]}, format='json')
        self.assertEqual(r.status_code, 403)
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'approved')

    def test_resubmit_after_quantity_edit_refills_stale_lots(self):
        tr = self.pending()
        tr.status = 'needs_revision'
        tr.save(update_fields=['status'])
        line = tr.items.get(item=self.i1)
        self.assertEqual(sum(lt.qty for lt in line.lots.all()), Decimal('3'))
        line.quantity = Decimal('4')
        line.save()
        r = self.sup_c.post(_url(tr.id, 'submit'))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(sum(lt.qty for lt in line.lots.all()), Decimal('4'))
        # and when stock cannot cover the new quantity the resubmit is refused, naming the item
        tr.status = 'needs_revision'
        tr.save(update_fields=['status'])
        line.quantity = Decimal('50')
        line.save()
        r = self.sup_c.post(_url(tr.id, 'submit'))
        self.assertEqual(r.status_code, 400)
        self.assertIn('صنف أول', r.json()['detail'])

    def test_failed_submit_leaves_prepared_by_null(self):
        tr = self.draft(qty1='50')
        self.assertEqual(self.sup_c.post(_url(tr.id, 'submit')).status_code, 400)
        tr.refresh_from_db()
        self.assertIsNone(tr.prepared_by_id)
        self.assertIsNone(tr.prepared_at)
        self.assertEqual(tr.status, 'draft')
        self.assertFalse(TransferLot.objects.filter(line__request=tr).exists())

    def test_pack_by_other_branch_forbidden(self):
        tr = self.approved()
        r = self.oth_c.post(_url(tr.id, 'pack'), {'lines': []}, format='json')
        self.assertEqual(r.status_code, 404)    # not visible to a third branch at all
        r = self.req_c.post(_url(tr.id, 'pack'), {'lines': [
            {'item_id': self.i1.id, 'packed_quantity': '1'}]}, format='json')
        self.assertEqual(r.status_code, 403)    # the requesting side cannot pack

    def test_pack_all_zero_closes(self):
        tr = self.approved()
        r = self.pk_c.post(_url(tr.id, 'pack'), {'lines': [
            {'item_id': self.i1.id, 'packed_quantity': '0'},
            {'item_id': self.i2.id, 'packed_quantity': '0'}]}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'cancelled')
        self.assertIn('لم يُرسل شيء — أُغلق عند التجهيز', tr.notes)

    def test_pack_scales_lots_keeping_oldest(self):
        tr = self.approved()
        line = tr.items.get(item=self.i1)
        line.lots.all().delete()
        TransferLot.objects.create(line=line, expiry=D(2027, 1, 31), storecode='170', qty=Decimal('2'))
        TransferLot.objects.create(line=line, expiry=D(2028, 1, 31), storecode='170', qty=Decimal('1'))
        r = self.pk_c.post(_url(tr.id, 'pack'), {'lines': [
            {'item_id': self.i1.id, 'packed_quantity': '2'},
            {'item_id': self.i2.id, 'packed_quantity': '2'}]}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        got = [lt.packed_qty for lt in line.lots.order_by('expiry')]
        self.assertEqual(got, [Decimal('2'), Decimal('0')])

    def test_legacy_approved_still_sends(self):
        tr = self.draft()
        tr.status = 'approved'
        tr.save(update_fields=['status'])
        r = self.pk_c.post(_url(tr.id, 'send-to-erp'), {}, format='json')
        self.assertEqual(r.status_code, 200, r.content)

    def test_audit_rows_written_for_approve_and_pack(self):
        tr = self.approved()
        self.pk_c.post(_url(tr.id, 'pack'), {'lines': [
            {'item_id': self.i1.id, 'packed_quantity': '3'},
            {'item_id': self.i2.id, 'packed_quantity': '1'}]}, format='json')
        rows = AuditLog.objects.filter(model_name='TransferRequest', object_id=str(tr.id))
        self.assertTrue(rows.filter(action='transfer_approved').exists())
        pack = rows.get(action='transfer_packed')
        self.assertIn('lines', json.dumps(pack.new_data))
        self.assertTrue(pack.old_data)

    def test_submit_requires_preparer_role_and_lots_cover(self):
        _, _, viewer_c = make_user('wf_view', role='viewer', branch=self.b150)
        tr = self.draft()
        self.assertEqual(viewer_c.post(_url(tr.id, 'submit')).status_code, 403)
        tr2 = self.draft(qty1='50')
        r = self.sup_c.post(_url(tr2.id, 'submit'))
        self.assertEqual(r.status_code, 400)
        self.assertIn('صنف أول', r.json()['detail'])
        tr2.refresh_from_db()
        self.assertEqual(tr2.status, 'draft')


class LotsTests(WorkflowBase):
    def _body(self, lots1, lots2=None):
        lines = [{'item_id': self.i1.id, 'lots': lots1}]
        if lots2 is not None:
            lines.append({'item_id': self.i2.id, 'lots': lots2})
        return {'lines': lines}

    def test_lots_must_sum_and_refuse_110(self):
        tr = self.draft()
        ok = [{'expiry': '2027-01-31', 'storecode': '170', 'batch': 'B2027-01-31', 'qty': '2', 'unit': 'pack'},
              {'expiry': '2028-01-31', 'storecode': '170', 'batch': 'B2028-01-31', 'qty': '1', 'unit': 'pack'}]
        r = self.sup_c.put(_url(tr.id, 'lots'), self._body(ok), format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(tr.items.get(item=self.i1).lots.count(), 2)
        bad = [dict(ok[0], qty='1')]
        r = self.sup_c.put(_url(tr.id, 'lots'), self._body(bad), format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(tr.items.get(item=self.i1).lots.count(), 2)       # unchanged
        closed = [dict(ok[0], qty='3', storecode='110')]
        r = self.sup_c.put(_url(tr.id, 'lots'), self._body(closed), format='json')
        self.assertEqual(r.status_code, 400)
        _lot('IT001', '1', D(2029, 1, 31), store='171')
        short = [dict(ok[0], qty='3', storecode='171', expiry='2029-01-31', batch='B2029-01-31')]
        r = self.sup_c.put(_url(tr.id, 'lots'), self._body(short), format='json')
        self.assertEqual(r.status_code, 400)                                # balance 1 < 3

    def test_strip_quantities_converted(self):
        self.i1.pack_qty = 3
        self.i1.save()
        tr = self.draft()
        lot = {'expiry': '2027-01-31', 'storecode': '170', 'batch': 'B2027-01-31', 'qty': '6', 'unit': 'strip'}
        r = self.sup_c.put(_url(tr.id, 'lots'), self._body([lot, dict(lot, qty='1', unit='pack', batch='B2028-01-31',
                                                                      expiry='2028-01-31')]), format='json')
        self.assertEqual(r.status_code, 200, r.content)          # 6 strips = 2 packs + 1 pack = 3
        saved = tr.items.get(item=self.i1).lots.order_by('expiry')
        self.assertEqual([(lt.qty, lt.unit) for lt in saved], [(Decimal('6'), 'strip'), (Decimal('1'), 'pack')])

    def test_lots_only_when_editable_and_preparer(self):
        tr = self.pending()
        lot = [{'expiry': '2027-01-31', 'storecode': '170', 'batch': 'B2027-01-31', 'qty': '3', 'unit': 'pack'}]
        self.assertEqual(self.sup_c.put(_url(tr.id, 'lots'), self._body(lot), format='json').status_code, 400)
        tr2 = self.draft()
        _, _, viewer_c = make_user('wf_view2', role='viewer', branch=self.b150)
        self.assertEqual(viewer_c.put(_url(tr2.id, 'lots'), self._body(lot), format='json').status_code, 403)

    def test_quarantine_store_allowed_when_named_but_never_suggested(self):
        _lot('IT001', '5', D(2026, 6, 30), store='105')
        StockExpiryBalance.objects.filter(store_code='105').update(is_quarantine=True)
        tr = self.draft()
        lot = [{'expiry': '2026-06-30', 'storecode': '105', 'batch': 'B2026-06-30', 'qty': '3', 'unit': 'pack'}]
        r = self.sup_c.put(_url(tr.id, 'lots'), self._body(lot), format='json')
        self.assertEqual(r.status_code, 200, r.content)
        tr2 = self.draft()
        self.assertEqual(self.sup_c.post(_url(tr2.id, 'submit')).status_code, 200)
        self.assertFalse(TransferLot.objects.filter(line__request=tr2, storecode='105').exists())

    def test_lots_also_logged_in_chatter(self):
        from apps.transfers.models import TransferRequestMessage
        tr = self.draft()
        lot = [{'expiry': '2027-01-31', 'storecode': '170', 'batch': 'B2027-01-31', 'qty': '3', 'unit': 'pack'}]
        self.sup_c.put(_url(tr.id, 'lots'), self._body(lot), format='json')
        self.assertTrue(TransferRequestMessage.objects.filter(
            request=tr, message_type='system', message__contains='تشغيلات').exists())

    def test_lots_audited(self):
        tr = self.draft()
        lot = [{'expiry': '2027-01-31', 'storecode': '170', 'batch': 'B2027-01-31', 'qty': '3', 'unit': 'pack'}]
        self.sup_c.put(_url(tr.id, 'lots'), self._body(lot), format='json')
        self.assertTrue(AuditLog.objects.filter(action='transfer_lots_saved', object_id=str(tr.id)).exists())


class PrepareViewTests(WorkflowBase):
    def test_prepare_json_clean_and_uniform_lot_keys(self):
        tr = self.draft()
        line = tr.items.get(item=self.i1)
        TransferLot.objects.create(line=line, expiry=D(2027, 1, 31), storecode='170', qty=Decimal('3'))
        with mock.patch(LIVE, return_value=_live()):
            r = self.sup_c.get(_url(tr.id, 'prepare'))
        self.assertEqual(r.status_code, 200, r.content)
        json.dumps(r.json())
        keys = {tuple(sorted(lt)) for ln in r.json()['lines'] for lt in ln['lots']}
        self.assertEqual(len(keys), 1)
        self.assertIn('unit', next(iter(keys)))
        self.assertEqual(r.json()['lines'][0]['lots'][0]['expiry'], '2027-01-31')

    def test_prepare_hidden_from_third_branch(self):
        tr = self.draft()
        with mock.patch(LIVE, return_value=_live()):
            self.assertEqual(self.oth_c.get(_url(tr.id, 'prepare')).status_code, 404)

    def test_detail_flags(self):
        tr = self.approved()
        d = self.pk_c.get(_url(tr.id)).json()
        self.assertTrue(d['can_pack'])
        self.assertIn('can_prepare', d)
        self.assertIn('approve_refusal', d)
        self.assertFalse(self.req_c.get(_url(tr.id)).json()['can_pack'])
        self.assertTrue(self.adm_c.get(_url(tr.id)).json()['can_pack'])
