"""Owner BI S2 (Task 4) — monthly cash and working-capital history.

Source order (entered > official > GL > captured), trailing-3-month days, month-end capture.
Nothing here reads SOFTECH: the receivables and payables engines are mocked."""
from datetime import date
from decimal import Decimal as D
from unittest import mock

from django.test import TestCase

from apps.audit.models import AuditLog
from apps.bi import working_capital as wc
from apps.bi.models import BiLine, OfficialFigure, WorkingCapitalFigure
from apps.bi.official import FigureError
from apps.finance.recon_models import CashOpeningBalance
from apps.tests.factories import make_branch, make_user

GL_BS = {'cash': D('11'), 'inventory': D('22'), 'receivables': D('33'), 'suppliers': D('40'),
         'notes_payable': D('5'), 'creditors': D('999')}


def _gl(closed=True, bs=None):
    """Patch the GL leg: the month is (not) closed and financial_position returns `bs`."""
    return (mock.patch('apps.bi.actuals._gl_closed', return_value=closed),
            mock.patch('apps.finance.gl.statements.financial_position',
                       return_value={'bs': {}, **(GL_BS if bs is None else bs)}))


def _grid(cogs=None, sales=None):
    """Fake grid.year_grid: cogs/sales are {(year, month): value}."""
    cogs, sales = cogs or {}, sales or {}

    def fake(year, view='system', branch=None):
        return {'lines': [
            {'code': 'cost_of_sales', 'values': [cogs.get((year, m)) for m in range(1, 13)]},
            {'code': 'net_sales', 'values': [sales.get((year, m)) for m in range(1, 13)]}]}
    return mock.patch('apps.bi.grid.year_grid', side_effect=fake)


def _entered(y, m, field, amount):
    return WorkingCapitalFigure.objects.create(year=y, month=m, field=field, amount=D(amount), source='entered')


def _captured(y, m, field, amount):
    return WorkingCapitalFigure.objects.create(year=y, month=m, field=field, amount=D(amount),
                                               source='captured', basis='x')


class SourceOrderTests(TestCase):
    def test_source_order_entered_beats_official_beats_gl_beats_captured(self):
        _entered(2025, 12, 'inventory', '1')
        OfficialFigure.objects.create(year=2025, period='FY', line=BiLine.objects.get(code='inventory'),
                                      amount=D('2'))
        _captured(2025, 12, 'inventory', '4')
        a, b = _gl()
        with a, b:
            r = wc.month_end(2025, 12)['inventory']
            self.assertEqual((r['amount'], r['source'], r['provisional']), (D('1'), 'entered', False))
            WorkingCapitalFigure.objects.filter(source='entered').delete()
            r = wc.month_end(2025, 12)['inventory']
            self.assertEqual((r['amount'], r['source'], r['provisional']), (D('2'), 'official', False))
            OfficialFigure.objects.all().delete()
            r = wc.month_end(2025, 12)['inventory']
            self.assertEqual((r['amount'], r['source'], r['provisional']), (D('22'), 'gl', False))
        with mock.patch('apps.bi.actuals._gl_closed', return_value=False):
            r = wc.month_end(2025, 12)['inventory']
        self.assertEqual((r['amount'], r['source'], r['provisional']), (D('4'), 'captured', True))

    def test_gl_payables_is_suppliers_plus_notes_payable_positive(self):
        a, b = _gl()
        with a, b:
            r = wc.month_end(2025, 11)
        self.assertEqual(r['payables']['amount'], D('45'))          # creditors (taxes etc.) left out
        self.assertEqual(r['cash']['amount'], D('11'))
        self.assertEqual(r['receivables']['amount'], D('33'))

    def test_june_uses_h1_official(self):
        line = BiLine.objects.get(code='cash')
        OfficialFigure.objects.create(year=2025, period='H1', line=line, amount=D('77'))
        OfficialFigure.objects.create(year=2025, period='FY', line=line, amount=D('88'))
        with mock.patch('apps.bi.actuals._gl_closed', return_value=False):
            self.assertEqual(wc.month_end(2025, 6)['cash']['amount'], D('77'))
            self.assertEqual(wc.month_end(2025, 12)['cash']['amount'], D('88'))
            self.assertIsNone(wc.month_end(2025, 7)['cash'])

    def test_missing_is_none(self):
        with mock.patch('apps.bi.actuals._gl_closed', return_value=False):
            self.assertEqual(wc.month_end(2025, 3), dict.fromkeys(wc.FIELDS))


class DaysTests(TestCase):
    def _q4(self):
        for f, v in (('inventory', '900000'), ('receivables', '600000'), ('payables', '450000'),
                     ('cash', '10')):
            _entered(2025, 12, f, v)

    def test_days_trailing_three_months(self):
        self._q4()
        cogs = {(2025, m): D('300000') for m in (10, 11, 12)}
        sales = {(2025, m): D('400000') for m in (10, 11, 12)}
        with _grid(cogs, sales), mock.patch('apps.bi.actuals._gl_closed', return_value=False):
            dec = wc.year_rows(2025)['months'][11]
        self.assertEqual(dec['stock_days'], D('92.0'))
        self.assertEqual(dec['receivable_days'], D('46.0'))
        self.assertEqual(dec['supplier_days'], D('46.0'))
        self.assertEqual(dec['cash_cycle'], D('92.0'))

    def test_days_none_when_cogs_missing_or_zero(self):
        self._q4()
        sales = {(2025, m): D('400000') for m in (10, 11, 12)}
        for cogs in ({}, {(2025, 10): D('300000'), (2025, 11): D('300000')},        # December missing
                     {(2025, m): D('0') for m in (10, 11, 12)}):                    # zero
            with _grid(cogs, sales), mock.patch('apps.bi.actuals._gl_closed', return_value=False):
                dec = wc.year_rows(2025)['months'][11]
            self.assertIsNone(dec['stock_days'])
            self.assertIsNone(dec['supplier_days'])
            self.assertIsNone(dec['cash_cycle'])
        self.assertIsNotNone(dec['receivable_days'])                                 # sales still fine

    def test_january_window_crosses_into_previous_year(self):
        _entered(2026, 1, 'inventory', '900000')
        cogs = {(2025, 11): D('300000'), (2025, 12): D('300000'), (2026, 1): D('300000')}
        with _grid(cogs, {}), mock.patch('apps.bi.actuals._gl_closed', return_value=False):
            jan = wc.year_rows(2026)['months'][0]
        self.assertEqual(jan['stock_days'], D('92.0'))             # Nov 30 + Dec 31 + Jan 31

    def test_cash_open_is_previous_month_end(self):
        _entered(2025, 12, 'cash', '500')
        _entered(2026, 1, 'cash', '700')
        with _grid(), mock.patch('apps.bi.actuals._gl_closed', return_value=False):
            rows = wc.year_rows(2026)['months']
        self.assertEqual(rows[0]['cash_open']['amount'], D('500'))   # January <- December of the year before
        self.assertEqual(rows[1]['cash_open']['amount'], D('700'))
        self.assertIsNone(rows[2]['cash_open'])
        self.assertEqual(len(rows), 12)


class CaptureTests(TestCase):
    def setUp(self):
        self.patches = [
            mock.patch('apps.finance.receivables.summary',
                       return_value={'totals': {'net_receivable': D('1234.50')}}),
            mock.patch('apps.finance.supplier_terms.open_total', return_value=D('999.00')),
            mock.patch('django.utils.timezone.localdate', return_value=date(2026, 11, 5)),
        ]
        self.mocks = [p.start() for p in self.patches]
        self.addCleanup(mock.patch.stopall)
        CashOpeningBalance.objects.create(as_of=date(2026, 11, 1), amount=D('321.00'))

    def test_capture_idempotent(self):
        r1 = wc.capture(2026, 10)
        n1 = WorkingCapitalFigure.objects.count()
        s1 = sorted(WorkingCapitalFigure.objects.values_list('field', 'amount', 'basis'))
        r2 = wc.capture(2026, 10)
        self.assertEqual(WorkingCapitalFigure.objects.count(), n1)
        self.assertEqual(sorted(WorkingCapitalFigure.objects.values_list('field', 'amount', 'basis')), s1)
        self.assertEqual(n1, 3)
        self.assertEqual(r1['skipped'], {})
        self.assertEqual((len(r1['saved']), r2['saved']), (3, []))     # the retry writes nothing new
        got = {f: a for f, a in WorkingCapitalFigure.objects.values_list('field', 'amount')}
        self.assertEqual(got, {'receivables': D('1234.50'), 'payables': D('999.00'),
                               'cash': D('321.00')})
        self.assertTrue(all(s == 'captured' for s in WorkingCapitalFigure.objects.values_list('source', flat=True)))
        self.assertEqual(AuditLog.objects.filter(action='bi_wc_captured').count(), 2)   # one per run
        self.mocks[0].assert_called_with(date(2026, 10, 31))

    def test_retry_fills_only_the_gap_and_keeps_day_one_figures(self):
        CashOpeningBalance.objects.all().delete()
        r1 = wc.capture(2026, 10)
        self.assertIn('cash', r1['skipped'])
        self.mocks[1].return_value = D('5000.00')                       # payables moved on day 2
        CashOpeningBalance.objects.create(as_of=date(2026, 11, 1), amount=D('321.00'))
        r2 = wc.capture(2026, 10)
        got = {f: a for f, a in WorkingCapitalFigure.objects.values_list('field', 'amount')}
        self.assertEqual(got, {'receivables': D('1234.50'), 'payables': D('999.00'), 'cash': D('321.00')})
        self.assertEqual([x['field'] for x in r2['saved']], ['cash'])

    def test_capture_never_touches_softech_stock_and_saves_no_inventory(self):
        # Patch the module as loaded: dropping it from sys.modules would leave every later test's
        # patch on a second copy that apps.finance.gl.close never calls.
        with mock.patch('apps.finance.gl.softech_stock.valuation', side_effect=AssertionError) as v:
            wc.capture(2026, 10)
        v.assert_not_called()
        self.assertFalse(WorkingCapitalFigure.objects.filter(field='inventory').exists())

    def test_capture_refuses_other_than_the_month_just_ended(self):
        for ym in ((2026, 9), (2026, 11), (2025, 10)):
            with self.assertRaises(ValueError):
                wc.capture(*ym)
        self.assertFalse(WorkingCapitalFigure.objects.exists())
        self.assertFalse(AuditLog.objects.filter(action='bi_wc_captured').exists())

    def test_capture_skips_cash_without_exact_next_month_entry(self):
        CashOpeningBalance.objects.all().delete()
        CashOpeningBalance.objects.create(as_of=date(2026, 10, 25), amount=D('9'))   # not the 1st
        r = wc.capture(2026, 10)
        self.assertIn('cash', r['skipped'])
        self.assertFalse(WorkingCapitalFigure.objects.filter(field='cash').exists())

    def test_capture_december_looks_at_next_january(self):
        CashOpeningBalance.objects.create(as_of=date(2027, 1, 1), amount=D('42'))
        with mock.patch("django.utils.timezone.localdate", return_value=date(2027, 1, 1)):
            wc.capture(2026, 12)
        self.assertEqual(WorkingCapitalFigure.objects.get(year=2026, month=12, field='cash').amount, D('42'))

    def test_capture_leaves_entered_rows_alone(self):
        _entered(2026, 10, 'cash', '1')
        wc.capture(2026, 10)
        self.assertTrue(WorkingCapitalFigure.objects.filter(source='entered', field='cash').exists())

    def test_capture_due_only_the_month_just_ended(self):
        # today 2026-12-01: only November; an older missed month (October) is NOT returned
        self.assertEqual(wc.capture_due(date(2026, 12, 1)), [(2026, 11)])
        for f in wc.CAPTURE_FIELDS:
            _captured(2026, 11, f, '1')
        self.assertEqual(wc.capture_due(date(2026, 12, 2)), [])
        self.assertEqual(wc.capture_due(date(2026, 1, 1)), [(2025, 12)])

    def test_day_two_reruns_when_day_one_saved_only_some_fields(self):
        CashOpeningBalance.objects.all().delete()                     # cash not entered yet on day 1
        with mock.patch('django.utils.timezone.localdate', return_value=date(2026, 11, 1)):
            r1 = wc.capture(2026, 10)
        self.assertIn('cash', r1['skipped'])
        self.assertEqual(wc.capture_due(date(2026, 11, 2)), [(2026, 10)])
        CashOpeningBalance.objects.create(as_of=date(2026, 11, 1), amount=D('50'))
        with mock.patch('django.utils.timezone.localdate', return_value=date(2026, 11, 2)):
            wc.capture(2026, 10)
        self.assertEqual(WorkingCapitalFigure.objects.filter(source='captured').count(), 3)
        self.assertEqual(wc.capture_due(date(2026, 11, 3)), [])


class EnteredTests(TestCase):
    def setUp(self):
        _, self.prof, _ = make_user('wc_acc', role='accountant', branch=make_branch())

    def test_set_entered_audited(self):
        wc.set_entered(2026, 3, 'cash', '1,000.50', by=self.prof, note='bank stmt')
        row = WorkingCapitalFigure.objects.get(year=2026, month=3, field='cash', source='entered')
        self.assertEqual((row.amount, row.note, row.entered_by), (D('1000.50'), 'bank stmt', self.prof))
        wc.set_entered(2026, 3, 'cash', '2000', by=self.prof)
        self.assertEqual(WorkingCapitalFigure.objects.filter(field='cash').count(), 1)
        logs = list(AuditLog.objects.filter(action='bi_wc_changed').order_by('pk'))
        self.assertEqual(len(logs), 2)
        self.assertIsNone(logs[0].old_data)
        self.assertEqual(logs[0].new_data['amount'], '1000.50')
        self.assertEqual(logs[1].old_data['amount'], '1000.50')
        self.assertEqual(logs[1].new_data['amount'], '2000.00')
        wc.clear_entered(2026, 3, 'cash', by=self.prof)
        self.assertFalse(WorkingCapitalFigure.objects.exists())
        last = AuditLog.objects.filter(action='bi_wc_changed').order_by('-pk').first()
        self.assertEqual(last.old_data['amount'], '2000.00')
        self.assertIsNone(last.new_data)

    def test_rejects_bad_field_month_amount(self):
        for args in ((2026, 3, 'bogus', '1'), (2026, 13, 'cash', '1'), (2026, 3, 'cash', 'abc')):
            with self.assertRaises(FigureError):
                wc.set_entered(*args, by=self.prof)
        self.assertFalse(WorkingCapitalFigure.objects.exists())
