"""Transfer screen read model: live stock, nearest-expiry lot suggestions, per-line payload."""
import datetime
from decimal import Decimal
from unittest import mock

from django.test import TestCase
from django.utils import timezone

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


class TransferViewNumbersTests(TestCase):
    """receive_rate (R5: the receiver's own monthly_avg), receive_stock, in_transit, flat queries."""

    def setUp(self):
        self.recv = make_branch('فرع طالب', '140')
        self.send = make_branch2('فرع مصدر', '150')
        self.other = make_branch('فرع ثالث', '160')
        self.item = make_item()
        self.item2 = make_item('صنف ثان', 'IT002')
        self.tr = TransferRequest.objects.create(
            requesting_branch=self.recv, supplying_branch=self.send, status='approved')
        TransferRequestItem.objects.create(request=self.tr, item=self.item, quantity=Decimal('1'))
        self.live = ({'150': {'IT001': 7.0}}, [], {})

    def _view(self):
        with mock.patch('apps.purchasing.isr_fulfillment._live_stock', return_value=self.live):
            return stock_view.transfer_view(self.tr)

    def test_receive_rate_is_the_receivers_own_monthly_avg(self):
        from apps.purchasing.models import DemandCalculationRun, ItemDemandMetrics
        today = timezone.localdate()
        run = DemandCalculationRun.objects.create(status='success', finished_at=timezone.now())
        old = DemandCalculationRun.objects.create(
            status='success', finished_at=timezone.now() - datetime.timedelta(days=3))
        for r, br, it, v in [(run, self.recv, self.item, '12.5'), (run, self.other, self.item, '30'),
                             (run, self.recv, self.item2, '99'), (old, self.recv, self.item, '1')]:
            ItemDemandMetrics.objects.create(run=r, item=it, branch=br, calc_date=today,
                                             monthly_avg=Decimal(v))
        line = self._view()['lines'][0]
        self.assertEqual(line['receive_rate'], 12.5)    # not 42.5 (sum) nor 30 (other branch)

    def test_receive_stock_sums_the_receivers_item_stock_only(self):
        from apps.catalog.models import ItemStock
        for br, store, q in [(self.recv, '140', '3'), (self.recv, '141', '4'), (self.other, '160', '50')]:
            ItemStock.objects.create(item=self.item, branch=br, softech_store_code=store,
                                     quantity_on_hand=Decimal(q))
        ItemStock.objects.create(item=self.item2, branch=self.recv, softech_store_code='140',
                                 quantity_on_hand=Decimal('9'))
        self.assertEqual(self._view()['lines'][0]['receive_stock'], 7.0)

    def test_in_transit_for_the_receiver_only(self):
        from apps.transits.models import InTransitTransfer
        today = timezone.localdate()

        def mk(doc, to, status='in_transit', days=1, items=None):
            InTransitTransfer.objects.create(
                erp_doc_number=doc, erp_supplying_branch_code='150', receiving_branch=to,
                issue_date=today - datetime.timedelta(days=days), transit_status=status,
                items_snapshot=items or [{'itemcode': 'IT001', 'qty': 2}])
        mk('1', self.recv)
        mk('2', self.recv, items=[{'itemcode': 'IT001', 'qty': 3}, {'itemcode': 'IT002', 'qty': 8}])
        mk('3', self.other)                      # another receiver
        mk('4', self.recv, status='received')    # not in transit
        self.assertEqual(self._view()['lines'][0]['in_transit'], 5.0)

    def test_query_count_is_flat_in_the_number_of_lines(self):
        _lot(expiry=D(2027, 1, 31), qty='50')
        _lot(code='IT002', expiry=D(2027, 1, 31), qty='50')

        def count():
            from django.db import connection
            from django.test.utils import CaptureQueriesContext
            with CaptureQueriesContext(connection) as ctx:
                self._view()
            return len(ctx)
        count()                      # warm per-process caches / lazy singletons
        one = count()
        TransferRequestItem.objects.create(request=self.tr, item=self.item2, quantity=Decimal('2'))
        for i in range(3):
            TransferRequestItem.objects.create(
                request=self.tr, item=make_item(f'x{i}', f'IX00{i}'), quantity=Decimal('1'))
        self.assertEqual(count(), one)
