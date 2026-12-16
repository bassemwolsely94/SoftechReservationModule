"""Duplicated sale lines (profit study §4.7, 2026-12-16): two overlapping sync_sales runs on 9 Oct 2026 each
deleted then inserted the lines of 1–7 Oct 2026, so every document there carried its lines twice.
Covers the serialised batch writer, the line-vs-header check and the provable-duplicate repair."""
import datetime as dt
import io
from decimal import Decimal

from django.core.management import CommandError, call_command
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.customers.models import PurchaseHistory, PurchaseHistoryLine
from apps.sync import sales_line_integrity as sli
from apps.sync import tasks
from apps.tests.factories import make_branch, make_customer, make_item

DAY = timezone.make_aware(dt.datetime(2026, 10, 3, 12, 0))
START, END = timezone.make_aware(dt.datetime(2026, 10, 1)), timezone.make_aware(dt.datetime(2026, 11, 1))


class _Base(TestCase):
    def setUp(self):
        self.branch, self.customer = make_branch(), make_customer()
        self.a, self.b = make_item(softech_id='SLI1'), make_item(name='ب', softech_id='SLI2')

    def doc(self, inv_id, lines, total=None, times=1, day=DAY):
        """lines: [(item, qty, total)], written `times` times; header total = one copy unless given."""
        total = sum((t for _, _, t in lines), Decimal('0')) if total is None else total
        p = PurchaseHistory.objects.create(customer=self.customer, branch=self.branch, softech_invoice_id=inv_id,
                                           doc_code='115', docnumber=inv_id, total_amount=total, invoice_date=day)
        for _ in range(times):
            for item, qty, t in lines:
                PurchaseHistoryLine.objects.create(purchase=p, item=item, quantity=qty, unit_price=t / qty,
                                                   line_total=t, cost_at_sale=t * Decimal('0.8'))
        return p


class CheckTests(_Base):
    def test_clean_documents_report_nothing(self):
        self.doc('1', [(self.a, Decimal('1'), Decimal('10'))])
        self.assertEqual(sli.header_mismatches(START, END), [])

    def test_doubled_document_is_reported_by_local_month(self):
        # 00:30 Cairo on 1 Oct is still 30 Sep in UTC — the report must say October
        self.doc('2', [(self.a, Decimal('1'), Decimal('10'))], times=2,
                 day=timezone.make_aware(dt.datetime(2026, 10, 1, 0, 30)))
        rows = sli.header_mismatches(START, END)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['diff'], Decimal('10'))
        self.assertEqual(list(sli.summarise(rows)), [('2026-10', self.branch.id)])


class RepairPlanTests(_Base):
    def test_doubled_lines_lose_exactly_the_second_copy(self):
        p = self.doc('3', [(self.a, Decimal('1'), Decimal('10')), (self.b, Decimal('2'), Decimal('6'))], times=2)
        first = list(PurchaseHistoryLine.objects.filter(purchase=p).order_by('id').values_list('id', flat=True))[:2]
        ids, provable, unprovable = sli.plan_duplicate_repair(START, END)
        self.assertEqual((len(ids), len(provable), unprovable), (2, 1, []))
        self.assertTrue(set(ids).isdisjoint(first))

    def test_a_genuinely_repeated_line_keeps_its_own_repeat(self):
        # the sale really had the same line twice; doubled → 4 copies → 2 removed, 2 kept
        self.doc('4', [(self.a, Decimal('1'), Decimal('5')), (self.a, Decimal('1'), Decimal('5'))], times=2)
        ids, provable, _ = sli.plan_duplicate_repair(START, END)
        self.assertEqual((len(ids), len(provable)), (2, 1))

    def test_other_mismatches_are_never_touched(self):
        self.doc('5', [(self.a, Decimal('1'), Decimal('10'))], total=Decimal('7'))            # not 2×
        p = self.doc('6', [(self.a, Decimal('1'), Decimal('10'))], total=Decimal('15'))       # 2× by value…
        PurchaseHistoryLine.objects.create(purchase=p, item=self.b, quantity=1, unit_price=20, line_total=20)
        ids, provable, unprovable = sli.plan_duplicate_repair(START, END)                     # …but odd lines
        self.assertEqual((ids, provable), ([], []))
        self.assertEqual({r['softech_invoice_id'] for r in unprovable}, {'5', '6'})


class CommandTests(_Base):
    def run_cmd(self, *args):
        out = io.StringIO()
        call_command('sales_lines_check', '--start', '2026-10', '--end', '2026-10', *args, stdout=out)
        return out.getvalue()

    def test_dry_run_deletes_nothing(self):
        self.doc('7', [(self.a, Decimal('1'), Decimal('10'))], times=2)
        out = self.run_cmd('--repair')
        self.assertIn('Dry run', out)
        self.assertEqual(PurchaseHistoryLine.objects.count(), 2)
        self.assertFalse(AuditLog.objects.filter(action='sales_lines_duplicates_removed').exists())

    def test_apply_repairs_and_audits(self):
        self.doc('8', [(self.a, Decimal('1'), Decimal('10')), (self.b, Decimal('1'), Decimal('4'))], times=2)
        out = self.run_cmd('--repair', '--apply')
        self.assertIn('Mismatches left: 0', out)
        self.assertEqual(PurchaseHistoryLine.objects.count(), 2)
        self.assertEqual(sli.header_mismatches(START, END), [])
        log = AuditLog.objects.get(action='sales_lines_duplicates_removed')
        self.assertEqual(log.new_data['lines_removed'], 2)

    def test_apply_needs_repair(self):
        with self.assertRaises(CommandError):
            self.run_cmd('--apply')

    def test_clean_range_says_so(self):
        self.doc('9', [(self.a, Decimal('1'), Decimal('10'))])
        self.assertIn('add up', self.run_cmd())


class SerialisedWriterTests(_Base):
    def _batch(self, inv_id, qty):
        h = PurchaseHistory(customer=self.customer, branch=self.branch, softech_invoice_id=inv_id, doc_code='115',
                            docnumber=inv_id, total_amount=Decimal('10'), invoice_date=DAY)
        line = (self.a.id, qty, Decimal('10') / qty, Decimal('10'), Decimal('8'),
                Decimal('0'), Decimal('0'), Decimal('0'), Decimal('0'), Decimal('0'))
        return [h], {inv_id: [line]}

    def test_batch_takes_the_sales_lock_inside_one_transaction(self):
        with CaptureQueriesContext(connection) as ctx:
            tasks._write_sales_batch(*self._batch('W1', Decimal('1')))
        sqls = [q['sql'] for q in ctx.captured_queries]
        lock = next(i for i, s in enumerate(sqls) if 'pg_advisory_xact_lock' in s)
        first_write = next(i for i, s in enumerate(sqls) if 'customers_purchasehistory' in s and 'INSERT' in s)
        self.assertLess(lock, first_write)
        self.assertIn(str(tasks.SALES_LINES_LOCK_KEY), sqls[lock] + str(ctx.captured_queries[lock]))

    def test_rewriting_a_batch_replaces_lines(self):
        tasks._write_sales_batch(*self._batch('W2', Decimal('1')))
        tasks._write_sales_batch(*self._batch('W2', Decimal('2')))
        lines = PurchaseHistoryLine.objects.filter(purchase__softech_invoice_id='W2')
        self.assertEqual([l.quantity for l in lines], [Decimal('2')])
