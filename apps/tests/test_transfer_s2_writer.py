"""S2 task 2: plan from saved lots, live re-check, stamp lookup, direct availability. No SOFTECH contact."""
import datetime
from decimal import Decimal
from unittest import mock

from apps.tests import test_transfer_workflow as wf
from apps.transfers import writer as W
from apps.transfers.models import TransferLot, TransferRequest, TransferRequestItem

D = datetime.date
ON = 'apps.transfers.writer.writer_allowed'
SEL = 'apps.transfers.softech_125.select_rows'


class FakeRows:
    """select_rows stand-in: answers by table name; records every (sql, params)."""

    def __init__(self, items=None, stkbal=None, expiry=None, stktransm=None):
        self.tables = {'items': items or [], 'stkbalexpiry': expiry or [], 'stkbal': stkbal or [],
                       'stktransm': stktransm or []}
        self.calls = []

    def __call__(self, conn, sql, params=None):
        self.calls.append((sql, list(params or [])))
        low = sql.lower()
        for name in ('stkbalexpiry', 'stkbal', 'stktransm', 'items'):    # longest-first: stkbal is a prefix
            if f'from {name}' in low:
                return list(self.tables[name])
        raise AssertionError(sql)


class PlanAndChecksTests(wf.WorkflowBase):
    def setUp(self):
        super().setUp()
        self.b170.db_host = '10.0.0.170'
        self.tr =TransferRequest.objects.create(
            requesting_branch=self.b150, supplying_branch=self.b170, created_by=self.req,
            reviewed_by=self.mgr, status='packed')
        self.mgr.softech_user_id = '1509'
        self.mgr.save()
        self.line1 = TransferRequestItem.objects.create(request=self.tr, item=self.i1, quantity=Decimal('3'))
        self.line2 = TransferRequestItem.objects.create(request=self.tr, item=self.i2, quantity=Decimal('1'))

    def lot(self, line, packed, expiry=D(2027, 1, 31), store='170', batch='', unit='pack', qty=None):
        return TransferLot.objects.create(line=line, expiry=expiry, storecode=store, batch=batch,
                                          qty=Decimal(qty if qty is not None else packed), unit=unit,
                                          packed_qty=Decimal(packed))

    def live_rows(self, nowqty='10', lots=(('2027-01-31', '5', ''),)):
        return FakeRows(
            items=[{'itemsaleprice': 12, 'itemsalestax': 0, 'itemcostprice': 8, 'packqty': 3}],
            stkbal=[{'nowqty': nowqty, 'nowcostprice': '7.5'}],
            expiry=[{'itemexpirydate': datetime.datetime.fromisoformat(d), 'itemqty': q, 'batchno': b}
                    for d, q, b in lots])

    # ── direct_refusal ──
    def test_direct_refusal_order(self):
        sw = {'sw': True}
        with mock.patch(ON, side_effect=lambda f: sw['sw']):
            self.assertEqual(W.direct_refusal(self.tr, self.mgr), '')
            sw['sw'] = False
            self.assertEqual(W.direct_refusal(self.tr, self.mgr), 'الإدخال المباشر غير مفعّل')
            sw['sw'] = True
            # 110 beats HQ / host / user
            b110 = wf.make_branch('فرع 110', '110')
            self.tr.requesting_branch = b110
            self.assertEqual(W.direct_refusal(self.tr, self.mgr), 'الفرع 110 مغلق — لا تحويل منه أو إليه')
            self.tr.requesting_branch = self.b150
            self.tr.supplying_branch = b110
            self.assertEqual(W.direct_refusal(self.tr, self.mgr), 'الفرع 110 مغلق — لا تحويل منه أو إليه')
            hq = wf.make_branch('المركز', '100')
            self.tr.supplying_branch = hq
            self.assertEqual(W.direct_refusal(self.tr, self.mgr),
                             'الإدخال المباشر غير متاح من المركز الرئيسي — يُرسل بطلب ISR')
            self.tr.supplying_branch = self.b170
            self.b170.db_host = ''
            self.assertEqual(W.direct_refusal(self.tr, self.mgr),
                             'الفرع المصدر ليس له خادم سوفتك خاص — استخدم الإدخال اليدوي')
            self.b170.db_host = '10.0.0.170'
            self.mgr.softech_user_id = ''
            self.assertEqual(W.direct_refusal(self.tr, self.mgr),
                             'ليس لديك كود مستخدم في سوفتك — لا يمكن اختيار الإدخال المباشر')
            self.mgr.softech_user_id = '1509'
            self.assertEqual(W.direct_refusal(self.tr, self.mgr), '')

    # ── build_plan ──
    def test_build_plan_from_packed_lots(self):
        self.lot(self.line1, '2', D(2027, 1, 31), batch='B1')
        self.lot(self.line1, '0', D(2028, 1, 31))                       # nothing packed: no line
        self.lot(self.line2, '0.33333', D(2027, 1, 31), unit='strip', qty='1')
        fake = self.live_rows()
        with mock.patch(SEL, fake):
            plan = W.build_plan(object(), self.tr)
        self.assertEqual(len(plan.lines), 2)
        a, b = plan.lines
        self.assertEqual((a.itemcode, a.qty, a.unit, a.expiry, a.batch), ('IT001', Decimal('2'), 'pack',
                                                                         D(2027, 1, 31), 'B1'))
        self.assertEqual((b.itemcode, b.qty, b.unit), ('IT002', Decimal('0.33333'), 'pack'))
        self.assertEqual((a.packqty, a.stock_before, a.cost, a.saleprice, a.listcost),
                         (3, Decimal('10'), Decimal('7.5'), Decimal('12'), Decimal('8')))
        self.assertEqual((plan.branchcode, plan.storecode, plan.to_branchcode, plan.to_storecode),
                         ('170', '170', '150', '150'))
        self.assertEqual((plan.usercode, plan.reference), ('1509', f'TR{self.tr.pk}'))

    # ── recheck ──
    def test_recheck_other_store_refused(self):
        self.lot(self.line1, '2', store='171')
        with mock.patch(SEL, self.live_rows()):
            self.assertEqual(W.recheck(object(), self.tr), 'تشغيلة في مخزن غير المخزن الرئيسي للفرع — أعد التجهيز')

    def test_recheck_lot_short_refused(self):
        self.lot(self.line1, '3')
        with mock.patch(SEL, self.live_rows(lots=(('2027-01-31', '2', ''),))):
            self.assertEqual(W.recheck(object(), self.tr), 'الرصيد تغيّر: «صنف أول» — أعد التجهيز')

    def test_recheck_item_total_short_refused(self):
        self.lot(self.line1, '3')
        with mock.patch(SEL, self.live_rows(nowqty='2')):
            self.assertEqual(W.recheck(object(), self.tr), 'الرصيد تغيّر: «صنف أول» — أعد التجهيز')

    def test_recheck_ok_returns_empty(self):
        self.lot(self.line1, '3')
        self.lot(self.line1, '0.5', D(2027, 1, 31))                     # same lot twice: summed to 3.5
        with mock.patch(SEL, self.live_rows(lots=(('2027-01-31', '4', ''),))):
            self.assertEqual(W.recheck(object(), self.tr), '')

    # ── lookup_stamp ──
    def test_lookup_stamp_queries_vf2(self):
        fake = FakeRows(stktransm=[{'docnumber': 26200}, {'docnumber': 26201}])
        with mock.patch(SEL, fake):
            got = W.lookup_stamp(object(), '170', 'TR7')
        self.assertEqual(got, [26200, 26201])
        sql, params = fake.calls[0]
        self.assertIn('vf2 = ?', sql)
        self.assertIn("doccode = '125'", sql)
        self.assertEqual(params, ['170', 'TR7'])

    # ── connect_sender ──
    def test_connect_sender_never_falls_back(self):
        self.b170.db_host = ''
        with mock.patch('apps.transfers.writer.get_branch_connection') as gc:
            with self.assertRaises(W.SenderUnreachable):
                W.connect_sender(self.tr)
        gc.assert_not_called()

    def test_connect_sender_wraps_errors_without_host(self):
        self.b170.db_host = '10.9.9.9'
        with mock.patch('apps.transfers.writer.get_branch_connection', side_effect=OSError('10.9.9.9 secret')):
            with self.assertRaises(W.SenderUnreachable) as cm:
                W.connect_sender(self.tr)
        self.assertNotIn('10.9.9.9', str(cm.exception))
        self.assertNotIn('secret', str(cm.exception))
