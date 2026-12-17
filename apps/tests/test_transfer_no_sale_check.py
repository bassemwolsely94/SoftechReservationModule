"""check_unfulfilled_transfers: flags completed transfers whose items did not sell at the
requesting branch. Rebuilt 2026-12-17 for multi-item transfers."""
import io
from datetime import timedelta
from decimal import Decimal

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from apps.customers.models import PurchaseHistory, PurchaseHistoryLine
from apps.notifications.models import Notification
from apps.tests.factories import (make_admin, make_branch, make_branch2, make_customer,
                                  make_item, make_pharmacist)
from apps.transfers.models import TransferRequest, TransferRequestItem


class TransferNoSaleCheckTests(TestCase):
    def setUp(self):
        self.dst = make_branch()
        self.src = make_branch2()
        _, self.admin, _ = make_admin()
        _, self.creator, _ = make_pharmacist(branch=self.dst)
        self.customer = make_customer()
        self.item_a = make_item('صنف أ', 'IA')
        self.item_b = make_item('صنف ب', 'IB')
        self.inv = 0

    def transfer(self, days_ago, items, status='completed', received=None):
        tr = TransferRequest.objects.create(
            requesting_branch=self.dst, supplying_branch=self.src, created_by=self.creator,
            status=status, completed_at=timezone.now() - timedelta(days=days_ago))
        for it in items:
            TransferRequestItem.objects.create(request=tr, item=it, quantity=Decimal('5'),
                                               received_quantity=received)
        return tr

    def sale(self, item, days_ago, branch=None, doc_code='115'):
        self.inv += 1
        ph = PurchaseHistory.objects.create(
            customer=self.customer, softech_invoice_id=f'T-{self.inv}',
            branch=branch or self.dst, doc_code=doc_code,
            invoice_date=timezone.now() - timedelta(days=days_ago))
        PurchaseHistoryLine.objects.create(purchase=ph, item=item, quantity=Decimal('1'),
                                           unit_price=Decimal('10'), line_total=Decimal('10'))

    def run_check(self, *args):
        out = io.StringIO()
        call_command('check_unfulfilled_transfers', *args, stdout=out)
        return out.getvalue()

    def flags(self):
        return Notification.objects.filter(notification_type='unfulfilled_transfer_flag',
                                           recipient=self.admin)

    def test_unsold_item_is_flagged_and_named(self):
        tr = self.transfer(20, [self.item_a, self.item_b])
        self.sale(self.item_a, 10)
        self.run_check()
        n = self.flags().get()
        self.assertEqual(n.transfer_request_id_ref, tr.id)
        self.assertIn('صنف ب', n.body)
        self.assertNotIn('صنف أ', n.body)

    def test_all_items_sold_is_not_flagged(self):
        self.transfer(20, [self.item_a])
        self.sale(self.item_a, 5)
        self.run_check()
        self.assertFalse(self.flags().exists())

    def test_sale_before_completion_or_at_other_branch_or_return_does_not_count(self):
        self.transfer(20, [self.item_a])
        self.sale(self.item_a, 25)                     # before the transfer completed
        self.sale(self.item_a, 5, branch=self.src)     # another branch
        self.sale(self.item_a, 5, doc_code='30')       # a return, not a sale
        self.run_check()
        self.assertEqual(self.flags().count(), 1)

    def test_too_recent_too_old_or_not_completed_is_skipped(self):
        self.transfer(10, [self.item_a])                       # under 14 days
        self.transfer(50, [self.item_a])                       # past the 30-day window
        self.transfer(20, [self.item_a], status='sent_to_erp')  # not completed
        self.run_check()
        self.assertFalse(self.flags().exists())

    def test_nothing_received_is_skipped(self):
        self.transfer(20, [self.item_a], received=Decimal('0'))
        self.run_check()
        self.assertFalse(self.flags().exists())

    def test_daily_runs_flag_once(self):
        self.transfer(20, [self.item_a])
        self.run_check()
        self.run_check()
        self.assertEqual(self.flags().count(), 1)

    def test_dry_run_sends_nothing(self):
        self.transfer(20, [self.item_a])
        out = self.run_check('--dry-run')
        self.assertIn('1 transfers would be flagged', out)
        self.assertFalse(Notification.objects.exists())
