"""
apps/tests/test_bi_recon.py

Owner BI (apps/bi) — reconciliation of system actuals to official statements, and the official monthly view.
"""
from decimal import Decimal

from django.test import TestCase

from apps.audit.models import AuditLog
from apps.bi import recon
from apps.bi.models import ActualMonth, BiLine, OfficialFigure, ReconNote
from apps.tests.factories import make_branch, make_branch2, make_user

D = Decimal


def put(year, month, code, amount, branch=None, source='softech'):
    return ActualMonth.objects.create(year=year, month=month, branch=branch, source=source,
                                      line=BiLine.objects.get(code=code), amount=D(amount))


def official(year, code, amount, period='FY'):
    return OfficialFigure.objects.create(year=year, period=period, line=BiLine.objects.get(code=code),
                                         amount=D(amount))


def row(rows, code):
    return next(r for r in rows if r['line'] == code)


def official_amount(code):
    return OfficialFigure.objects.get(year=2024, period='FY', line__code=code).amount


class ReconTests(TestCase):
    def test_difference_official_minus_system(self):
        put(2024, 1, 'net_sales', '600')
        put(2024, 2, 'net_sales', '400')
        put(2024, 1, 'cost_of_sales', '300')
        put(2024, 2, 'cost_of_sales', '0')    # month 2 has its SOFTECH cost (zero); a SOFTECH month with no
                                              # cost row is «بلا تكلفة» and its totals are blank (FRD-1, I1)
        official(2024, 'net_sales', '1100')
        official(2024, 'gross_profit', '650')
        rows = recon.year_rows(2024)
        ns = row(rows, 'net_sales')
        self.assertEqual(ns['system'], D('1000'))
        self.assertEqual(ns['official'], D('1100'))
        self.assertEqual(ns['difference'], D('100'))
        gp = row(rows, 'gross_profit')                       # total line: system via with_totals
        self.assertEqual(gp['system'], D('700'))
        self.assertEqual(gp['difference'], D('-50'))
        cos = row(rows, 'cost_of_sales')
        self.assertIsNone(cos['official'])
        self.assertIsNone(cos['difference'])
        self.assertEqual(cos['system'], D('300'))

    def test_no_source_year_system_none_and_twelfths(self):
        official(2019, 'net_sales', '1200')
        rows = recon.year_rows(2019)
        ns = row(rows, 'net_sales')
        self.assertIsNone(ns['system'])
        self.assertIsNone(ns['difference'])
        # ruling (spec 11a / plan edge case 1): a year with no source data shows the official FY figure in
        # twelfths, exact to the cent; no reconciliation (there is no system figure to differ from)
        months = [recon.official_month(2019, m) for m in range(1, 13)]
        self.assertEqual(sum(mo['net_sales'] for mo in months), D('1200.00'))
        self.assertEqual({mo['net_sales'] for mo in months}, {D('100.00')})
        self.assertTrue(all(mo['from_official'] for mo in months))
        self.assertTrue(all('net_sales' not in mo['reconciliation'] for mo in months))
        self.assertIsNone(months[0]['cost_of_sales'])                  # no official figure: nothing invented

    def test_no_source_year_spread_exact_cents_and_h1_sixths(self):
        official(2018, 'net_sales', '1000.01')                          # not divisible by 12
        official(2018, 'cost_of_sales', '600.05', period='H1')          # H1 only → months 1–6
        official(2018, 'net_profit', '77.77')                            # a total is an official figure too
        spread = recon.official_spread(2018)
        self.assertEqual(spread['months'], list(range(1, 13)))
        self.assertEqual(sum(spread['values']['net_sales'].values()), D('1000.01'))
        self.assertEqual(sorted(spread['values']['cost_of_sales']), [1, 2, 3, 4, 5, 6])
        self.assertEqual(sum(spread['values']['cost_of_sales'].values()), D('600.05'))
        self.assertEqual(sum(spread['values']['net_profit'].values()), D('77.77'))
        self.assertIsNone(recon.official_month(2018, 9)['cost_of_sales'])
        # any ActualMonth row in the year: no official spread (system + reconciliation instead)
        put(2018, 1, 'net_sales', '5')
        self.assertIsNone(recon.official_spread(2018))

    def test_zero_sales_year_difference_in_twelfths(self):
        # the year has rows elsewhere; net_sales system is a real 0, year sales 0 -> difference / 12
        put(2024, 1, 'cost_of_sales', '10')
        official(2024, 'net_sales', '1200')
        self.assertEqual(recon.official_month(2024, 5)['reconciliation']['net_sales'], D('100.00'))

    def test_fy_beats_h1(self):
        put(2024, 1, 'net_sales', '500')
        official(2024, 'net_sales', '600', period='H1')
        r = row(recon.year_rows(2024), 'net_sales')
        self.assertIsNone(r['official'])
        self.assertEqual(r['official_h1'], D('600'))
        self.assertIsNone(r['difference'])
        official(2024, 'net_sales', '700', period='FY')
        r = row(recon.year_rows(2024), 'net_sales')
        self.assertEqual(r['official'], D('700'))
        self.assertEqual(r['official_h1'], D('600'))
        self.assertEqual(r['difference'], D('200'))

    def test_official_month_sums_to_official_year(self):
        for m in range(1, 13):
            put(2024, m, 'net_sales', str(100 + 7 * m) + '.37')
        put(2024, 1, 'cost_of_sales', '50')
        official(2024, 'net_sales', '1999.99')
        official(2024, 'cost_of_sales', '33.33')
        months = [recon.official_month(2024, m) for m in range(1, 13)]
        for code in ('net_sales', 'cost_of_sales'):
            system = sum((a.amount for a in ActualMonth.objects.filter(year=2024, line__code=code)), D(0))
            total = sum((mm['reconciliation'][code] for mm in months), D(0))
            self.assertEqual(total, official_amount(code) - system)
        # system figures are per month; reconciliation is never merged into them
        self.assertEqual(months[0]['net_sales'], D('107.37'))
        # proportional to month sales, not flat twelfths
        self.assertGreater(months[10]['reconciliation']['net_sales'], months[0]['reconciliation']['net_sales'])

    def test_zero_sales_year_spreads_twelfths_exactly(self):
        put(2024, 1, 'cost_of_sales', '1')
        official(2024, 'cost_of_sales', '101.01')
        months = [recon.official_month(2024, m) for m in range(1, 13)]
        self.assertEqual(sum((mm['reconciliation']['cost_of_sales'] for mm in months), D(0)), D('100.01'))

    def test_branch_share_of_month_reconciliation(self):
        b1, b2 = make_branch(), make_branch2()
        put(2024, 1, 'net_sales', '300', branch=b1)
        put(2024, 1, 'net_sales', '100', branch=b2)
        put(2024, 1, 'net_sales', '50')                      # company-level row
        official(2024, 'net_sales', '550')                   # system 450 -> difference 100, all in January
        self.assertEqual(recon.official_month(2024, 1)['reconciliation']['net_sales'], D('100.00'))
        one = recon.official_month(2024, 1, branch=b1)
        self.assertEqual(one['net_sales'], D('300'))
        self.assertEqual(one['reconciliation']['net_sales'], D('75.00'))
        two = recon.official_month(2024, 1, branch=b2)
        self.assertEqual(two['reconciliation']['net_sales'], D('25.00'))
        empty = recon.official_month(2024, 2, branch=b1)     # no sales that month: zero share
        self.assertEqual(empty['reconciliation']['net_sales'], D('0.00'))

    def test_note_goes_stale_when_difference_moves(self):
        _, staff, _ = make_user('bi_recon_user')
        put(2024, 1, 'net_sales', '1000')
        official(2024, 'net_sales', '1100')
        note = recon.set_note(2024, 'net_sales', 'first explanation', by=staff)
        self.assertEqual(note.difference_at_note, D('100.00'))
        r = row(recon.year_rows(2024), 'net_sales')
        self.assertEqual(r['note'], 'first explanation')
        self.assertFalse(r['note_stale'])
        put(2024, 2, 'net_sales', '0.50')                    # moved 0.50 <= 1.00: still fresh
        self.assertFalse(row(recon.year_rows(2024), 'net_sales')['note_stale'])
        put(2024, 3, 'net_sales', '5')                       # moved 5.50 > 1.00
        self.assertTrue(row(recon.year_rows(2024), 'net_sales')['note_stale'])
        recon.set_note(2024, 'net_sales', 'second explanation', by=staff)   # re-baselines
        self.assertFalse(row(recon.year_rows(2024), 'net_sales')['note_stale'])
        self.assertEqual(ReconNote.objects.filter(year=2024).count(), 1)
        log = AuditLog.objects.filter(action='bi_recon_note').order_by('-id').first()
        self.assertIsNotNone(log)
        self.assertEqual(log.old_data['explanation'], 'first explanation')
        self.assertEqual(log.new_data['explanation'], 'second explanation')

    def test_note_audit_names_the_user_and_rejects_anonymous(self):
        django_user, staff, _ = make_user('bi_recon_who')
        recon.set_note(2024, 'net_sales', 'x', by=staff)
        log = AuditLog.objects.filter(action='bi_recon_note').order_by('-id').first()
        self.assertEqual(log.user_name, staff.full_name)
        self.assertEqual(ReconNote.objects.get(year=2024).entered_by, staff)
        for bad in (None, django_user):
            with self.assertRaises(ValueError):
                recon.set_note(2024, 'net_sales', 'y', by=bad)
        self.assertEqual(AuditLog.objects.filter(action='bi_recon_note').count(), 1)

    def test_note_without_difference_is_not_stale_when_figure_arrives(self):
        _, staff, _ = make_user('bi_recon_none')
        put(2024, 1, 'net_sales', '1000')
        note = recon.set_note(2024, 'net_sales', 'no official yet', by=staff)
        self.assertIsNone(note.difference_at_note)
        official(2024, 'net_sales', '1100')
        r = row(recon.year_rows(2024), 'net_sales')
        self.assertEqual(r['difference'], D('100'))
        self.assertFalse(r['note_stale'])

    def test_total_line_gets_reconciliation_entry(self):
        for m in (1, 2):
            put(2024, m, 'net_sales', '500')
        put(2024, 1, 'cost_of_sales', '200')
        put(2024, 2, 'cost_of_sales', '0')    # month 2's SOFTECH cost is synced (zero), not missing
        official(2024, 'net_sales', '1000')
        official(2024, 'net_profit', '900')                  # system net_profit 800 -> difference 100
        months = [recon.official_month(2024, m) for m in range(1, 13)]
        self.assertEqual(sum((mm['reconciliation']['net_profit'] for mm in months), D(0)), D('100'))
        self.assertEqual(months[0]['net_profit'], D('300'))

    def test_operating_expenses_row_is_a_normal_summed_line(self):
        BiLine.objects.filter(code='operating_expenses').update(is_total=False)
        put(2024, 1, 'net_sales', '1000')
        put(2024, 1, 'operating_expenses', '120')
        put(2024, 2, 'operating_expenses', '30')
        official(2024, 'operating_expenses', '200')
        r = row(recon.year_rows(2024), 'operating_expenses')
        self.assertEqual(r['system'], D('150'))
        self.assertEqual(r['difference'], D('50'))
        self.assertEqual(recon.official_month(2024, 1)['operating_expenses'], D('120'))
