"""Profit-study fix F4 — stock losses under gross profit: the stored months (apps/finance/loss_bridge.py), the
finance P&L block and the owner BI grid."""
from datetime import date, timedelta
from decimal import Decimal as D
from unittest import mock

from django.test import TestCase

from apps.batches.models import StockExpiryBalance
from apps.bi import access
from apps.bi.models import ActualMonth, BiLine
from apps.branches.models import Branch
from apps.finance import loss_bridge as LB
from apps.finance.engine.sync_engine import COGS_SOURCE
from apps.finance.models import FinancialPeriod, FinancialSnapshot, StockLossMonth
from apps.stock_audit.models import StockLedgerLine
from apps.tests.factories import make_admin, make_branch, make_branch2, make_user

TODAY = date(2026, 11, 20)


def line(doccode, day, qty='1', cost='10', total='0', branch='130', store='130', item='000001', newqty='5', n=[0]):
    n[0] += 1
    return StockLedgerLine.objects.create(
        branchcode=branch, doccode=doccode, docnumber=n[0], docdate=day, storecode=store, itemcode=item,
        transqty=D(qty), newcostprice=D(cost), transprice_total=D(total), newqty=D(newqty))


class RefreshTests(TestCase):
    def setUp(self):
        self.b = make_branch('فرع', '130')
        line('115', date(2026, 9, 15))                       # oldest day: September is only partly held
        line('170', date(2026, 10, 1), qty='100')            # 1000 out
        line('70', date(2026, 10, 2), qty='10')              # 100 back
        line('150', date(2026, 10, 3), qty='5')              # deficit 50
        line('50', date(2026, 10, 4), qty='8')               # surplus 80
        line('160', date(2026, 10, 5), qty='2')              # write-off 20
        line('120', date(2026, 10, 6), qty='3', total='36')  # cost 30, credit 36
        line('125', date(2026, 10, 7), qty='99')             # transfers and sales are not losses
        line('115', date(2026, 10, 31), qty='99')

    def test_month_amounts_and_signs(self):
        self.assertEqual(LB.refresh(today=TODAY), ['2026-10'])      # September skipped: not whole
        r = StockLossMonth.objects.get()
        self.assertEqual((r.expense_issues, r.count_deficit, r.count_surplus, r.write_offs, r.return_cost,
                          r.return_credit), (D('900'), D('50'), D('80'), D('20'), D('30'), D('36')))
        self.assertEqual(r.through, date(2026, 10, 31))
        slot = LB.year_losses(2026)[10]
        self.assertEqual([slot[c] for c, _ in LB.LINES], [D('-900'), D('30'), D('-20'), D('6')])
        self.assertEqual(LB.losses_total(slot), D('-884'))

    def test_rerun_is_idempotent_and_follows_edits(self):
        LB.refresh(today=TODAY)
        line('170', date(2026, 10, 9), qty='1', branch='140', store='140')
        LB.refresh(since=date(2026, 10, 20), today=TODAY)
        self.assertEqual(StockLossMonth.objects.count(), 2)
        self.assertEqual(LB.year_losses(2026)[10]['expense_issues'], D('-910'))
        self.assertEqual(LB.year_losses(2026, '140')[10]['expense_issues'], D('-10'))
        StockLedgerLine.objects.filter(branchcode='140').delete()
        LB.refresh(today=TODAY)
        self.assertEqual(StockLossMonth.objects.count(), 1)

    def test_pruned_month_keeps_its_stored_figures(self):
        LB.refresh(today=TODAY)
        StockLedgerLine.objects.filter(docdate__lt=date(2026, 10, 3)).delete()   # the window moved on
        line('115', date(2026, 11, 2))
        self.assertEqual(LB.refresh(today=TODAY), ['2026-11'])
        self.assertEqual(LB.year_losses(2026)[10]['expense_issues'], D('-900'))

    def test_since_is_ignored_while_nothing_is_stored(self):
        self.assertEqual(LB.refresh(since=TODAY, today=TODAY), ['2026-10'])

    def test_empty_mirror(self):
        StockLedgerLine.objects.all().delete()
        self.assertEqual(LB.refresh(today=TODAY), [])

    def test_expired_stock_is_capped_costed_and_kept_after_the_month(self):
        closed = make_branch2('فرع التجربة', 'B01')
        Branch.objects.filter(pk=closed.pk).update(kind='closed')
        line('115', date(2026, 11, 10), item='000002', cost='7', newqty='4')
        line('115', date(2026, 11, 10), item='000002', cost='7', newqty='4', branch='B01')
        past, future = TODAY - timedelta(days=5), TODAY + timedelta(days=5)
        for branch, exp, qty, extra in (('130', past, '9', {}),            # capped at the 4 on the books → 28
                                        ('130', future, '9', {}),          # not expired
                                        ('130', past, '9', {'is_untracked': True}),
                                        ('B01', past, '9', {'store_role': 'live'})):   # closed branch: out
            StockExpiryBalance.all_rows.create(branch_code=branch, store_code='130', item_code='000002',
                                               expiry_date=exp, qty=D(qty), **extra)
        LB.refresh(today=TODAY)
        nov = StockLossMonth.objects.get(month=11, branch_code='130')
        self.assertEqual(nov.expired_on_books, D('28.00'))
        self.assertIsNone(StockLossMonth.objects.get(month=10).expired_on_books)   # a balance, never back-dated
        self.assertEqual(LB.losses_total(LB.year_losses(2026)[11]), D('0'))        # and never deducted
        StockExpiryBalance.all_rows.all().delete()
        line('115', date(2026, 12, 1))
        LB.refresh(today=date(2026, 12, 2))
        nov.refresh_from_db()
        self.assertEqual(nov.expired_on_books, D('28.00'))

    def test_scheduler_refreshes_after_the_ledger_sync_and_survives_a_failure(self):
        from apps.sync import tasks
        with mock.patch('django.core.management.call_command') as cc, \
                mock.patch('apps.stock_audit.engine.run_stock_audit') as audit:
            cc.side_effect = lambda name, **kw: (_ for _ in ()).throw(RuntimeError('x')) \
                if name == 'refresh_stock_losses' else None
            tasks._run_stock_ledger_sync(days=7)
        self.assertEqual([c.args[0] for c in cc.call_args_list], ['sync_stock_ledger', 'refresh_stock_losses'])
        audit.assert_called_once()


def stored(branch_code, month=10, **kw):
    from django.utils import timezone
    return StockLossMonth.objects.create(year=2026, month=month, branch_code=branch_code,
                                         through=date(2026, month, 28), computed_at=timezone.now(),
                                         **{k: D(v) for k, v in kw.items()})


class PnlLossesTests(TestCase):
    URL = '/api/finance/pnl/'

    def setUp(self):
        self.b1, self.b2 = make_branch('فرع أ', '130'), make_branch2('فرع ب', '140')
        _, _, self.admin = make_admin('loss_admin')
        self.period = FinancialPeriod.objects.create(
            year=2026, month=10, period_type='month', period_start=date(2026, 10, 1), period_end=date(2026, 10, 31))
        stored('130', expense_issues='30')
        stored('140', expense_issues='70', count_surplus='20')

    def snap(self, branch=None, sources=(COGS_SOURCE,)):
        return FinancialSnapshot.objects.create(
            period=self.period, branch=branch, net_revenue=D('1000'), cogs=D('600'), gross_profit=D('400'),
            gross_margin_pct=D('40'), net_profit=D('300'), is_complete=True, data_sources=list(sources))

    def get(self, client=None, **params):
        r = (client or self.admin).get(self.URL, {'year': 2026, 'month': 10, **params})
        self.assertEqual(r.status_code, 200, r.content)
        return r.data

    def test_company_sums_branches_and_leaves_profit_alone(self):
        self.snap()
        d = self.get()
        self.assertEqual(d['losses']['total'], D('-80'))
        self.assertEqual(d['losses']['gross_profit_after_losses'], D('320'))
        self.assertEqual(d['losses']['margin_pct'], 32.0)
        self.assertEqual((d['gross_profit'], d['net_profit']), (D('400'), D('300')))

    def test_missing_cost_keeps_the_result_blank(self):
        self.snap(sources=('stktrans',))
        losses = self.get()['losses']
        self.assertIsNone(losses['gross_profit_after_losses'])
        self.assertIsNone(losses['margin_pct'])
        self.assertEqual(losses['total'], D('-80'))

    def test_month_without_stored_losses(self):
        self.snap()
        StockLossMonth.objects.all().delete()
        self.assertIsNone(self.get()['losses'])

    def test_branch_user_sees_only_their_branch(self):
        self.snap()
        self.snap(self.b1)
        self.snap(self.b2)
        _, _, client = make_user('loss_branch', role='pharmacist', branch=self.b1)
        d = self.get(client)
        self.assertEqual(d['branch'], self.b1.name)
        self.assertEqual(d['losses']['total'], D('-30'))


class BiLossesTests(TestCase):
    URL = '/api/bi/losses/'

    def setUp(self):
        self.b1, self.b2 = make_branch('فرع أ', '130'), make_branch2('فرع ب', '140')
        _, p, self.acc = make_user('loss_bi', role='accountant', branch=self.b1)
        access.grant(p, p)
        _, _, self.nogrant = make_user('loss_bi_no', role='accountant', branch=self.b1)
        self.month(10)

    def month(self, m, source='softech', cost='600'):
        for b in (self.b1, self.b2):
            for code, amount in (('net_sales', '1000'), ('cost_of_sales', cost)):
                if amount is not None:
                    ActualMonth.objects.create(year=2026, month=m, branch=b, source=source, amount=D(amount),
                                               line=BiLine.objects.get(code=code))

    def get(self, **params):
        r = self.acc.get(self.URL, {'year': 2026, **params})
        self.assertEqual(r.status_code, 200, r.content)
        return r.json(), {x['code']: x for x in r.json()['rows']}

    def test_company_and_branch(self):
        stored('130', expense_issues='30', expired_on_books='11')
        stored('100', expense_issues='70')          # HQ's issues belong to the company figure only
        d, rows = self.get()
        self.assertEqual(d['shown_months'], [10])
        self.assertEqual(rows['gross_profit']['values'][9], '800.00')
        self.assertEqual(rows['expense_issues']['values'][9], '-100.00')
        self.assertEqual(rows['gross_profit_after_losses']['values'][9], '700.00')
        self.assertEqual(rows['gross_profit_after_losses']['total'], '700.00')
        self.assertIsNone(rows['gross_profit_after_losses']['values'][0])
        self.assertEqual((d['expired_on_books'], d['expired_month']), ('11.00', 10))
        _, rows = self.get(branch=self.b1.pk)
        self.assertEqual(rows['gross_profit_after_losses']['values'][9], '370.00')

    def test_closed_books_month_is_never_deducted_twice(self):
        self.month(9, source='gl')
        stored('130', month=9, expense_issues='30')
        stored('130', expense_issues='30')
        d, rows = self.get()
        self.assertEqual((d['book_months'], d['shown_months']), ([9], [10]))
        self.assertIsNone(rows['gross_profit']['values'][8])
        self.assertEqual(rows['gross_profit_after_losses']['total'], '770.00')

    def test_month_without_cost_is_blank(self):
        self.month(8, cost=None)
        stored('130', month=8, expense_issues='30')
        d, _ = self.get()
        self.assertEqual(d['shown_months'], [])

    def test_hq_filter_has_no_figures(self):
        hq = Branch.objects.create(name='HQ', softech_branch_id='100', kind='hq')
        stored('100', expense_issues='70')
        d, _ = self.get(branch=hq.pk)
        self.assertTrue(d['company_level_branch'])
        self.assertEqual(d['shown_months'], [])

    def test_locks_and_bad_params(self):
        self.assertEqual(self.nogrant.get(self.URL, {'year': 2026}).status_code, 403)
        self.assertEqual(self.acc.get(self.URL, {'year': 'x'}).status_code, 400)
        self.assertEqual(self.acc.get(self.URL, {'year': 2026, 'branch': '99999'}).status_code, 400)
