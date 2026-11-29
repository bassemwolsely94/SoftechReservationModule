"""Transfer screen read model: live stock, nearest-expiry lot suggestions, per-line payload."""
import datetime
from decimal import Decimal
from unittest import mock

from django.test import TestCase

from apps.batches.models import StockExpiryBalance
from apps.tests.factories import make_branch, make_branch2, make_item
from apps.transfers import stock_view
from apps.transfers.models import TransferRequest, TransferRequestItem

D = datetime.date


def _lot(code='IT001', store='150', expiry=D(2027, 1, 31), qty='2', quarantine=False, branch='150'):
    return StockExpiryBalance.objects.create(
        branch_code=branch, store_code=store, item_code=code, batch_no=f'B{expiry}',
        expiry_date=expiry, qty=Decimal(qty), is_quarantine=quarantine, store_role='live')


class SuggestLotsTests(TestCase):
    def test_suggest_lots_nearest_expiry_first_and_split(self):
        _lot(expiry=D(2028, 1, 31), qty='5')
        _lot(expiry=D(2027, 1, 31), qty='2')
        got = stock_view.suggest_lots('150', '150', 'IT001', Decimal('4'))
        self.assertEqual([(g['expiry'], g['qty']) for g in got],
                         [(D(2027, 1, 31), Decimal('2')), (D(2028, 1, 31), Decimal('2'))])
        self.assertEqual(got[0]['available'], Decimal('2'))

    def test_store_110_never_and_quarantine_only_on_request(self):
        _lot(store='110', expiry=D(2026, 12, 31), qty='9', branch='100')
        _lot(store='105', expiry=D(2027, 1, 31), qty='3', quarantine=True)
        _lot(store='150', expiry=D(2028, 1, 31), qty='3')
        got = stock_view.suggest_lots('150', '', 'IT001', Decimal('3'))
        self.assertEqual([g['storecode'] for g in got], ['150'])
        got = stock_view.suggest_lots('150', '', 'IT001', Decimal('3'), allow_quarantine=True)
        self.assertEqual([g['storecode'] for g in got], ['105'])
        with self.assertRaises(ValueError):
            stock_view.suggest_lots('100', '110', 'IT001', Decimal('1'), allow_quarantine=True)

    def test_more_than_lots_refused(self):
        _lot(qty='2')
        with self.assertRaises(ValueError) as cm:
            stock_view.suggest_lots('150', '150', 'IT001', Decimal('3'))
        self.assertEqual(str(cm.exception), 'الكمية أكبر من رصيد التشغيلات')


class UnitTests(TestCase):
    def test_to_packs_strips(self):
        self.assertEqual(stock_view.to_packs(Decimal('1'), 'strip', 3), Decimal('0.33333'))
        self.assertEqual(stock_view.to_packs(Decimal('2'), 'pack', 3), Decimal('2'))

    def test_pack_units(self):
        item = make_item()
        self.assertEqual(stock_view.pack_units(item), 1)
        item.pack_qty = 3
        self.assertEqual(stock_view.pack_units(item), 3)


class TransferViewTests(TestCase):
    def setUp(self):
        self.recv = make_branch('فرع طالب', '140')
        self.send = make_branch2('فرع مصدر', '150')
        self.item = make_item()
        self.tr = TransferRequest.objects.create(
            requesting_branch=self.recv, supplying_branch=self.send, status='approved')
        TransferRequestItem.objects.create(
            request=self.tr, item=self.item, quantity=Decimal('4'), approved_quantity=Decimal('3'))
        _lot(expiry=D(2027, 1, 31), qty='2')
        _lot(expiry=D(2028, 1, 31), qty='5')

    def test_view_uses_hq_copy_when_branch_down(self):
        live = ({'150': {'IT001': 7.0}}, [], {'150': '2026-11-29 02:00'})
        with mock.patch('apps.purchasing.isr_fulfillment._live_stock', return_value=live):
            view = stock_view.transfer_view(self.tr)
        self.assertTrue(any('2026-11-29 02:00' in n for n in view['notes']))
        line = view['lines'][0]
        self.assertEqual(line['send_stock'], 7.0)
        self.assertEqual(line['unit_options'], ['pack'])
        self.assertEqual([Decimal(lot['qty']) for lot in line['lots']], [Decimal('2'), Decimal('1')])
        self.assertEqual(line['receive_stock'], 0)
        self.assertEqual(line['receive_rate'], 0)

    def test_view_down_branch_has_no_send_stock_and_notes(self):
        live = ({}, ['سيرفر فرع 150 غير متاح'], {})
        with mock.patch('apps.purchasing.isr_fulfillment._live_stock', return_value=live):
            view = stock_view.transfer_view(self.tr)
        self.assertIsNone(view['lines'][0]['send_stock'])
        self.assertIn('سيرفر فرع 150 غير متاح', view['notes'])
