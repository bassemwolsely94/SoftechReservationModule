"""Owner BI S2 Task 5: trailing-12 bank ratios and per-facility covenant checks (ruling R9/R10).

Money logic: every figure is Decimal, quantized to 0.01; a ratio with a missing input is None
(reason 'missing'), one whose denominator is <= 0 is None (reason 'n/m'). PostgreSQL only."""
from datetime import date
from decimal import Decimal as D

from django.test import TestCase

from apps.bi import ratios
from apps.bi.models import ActualMonth, BiLine, Facility, FacilityMonth, OfficialFigure

YEAR = 2025
MISSING_NO_FAC = ratios.Ratio(None, 'missing')


def put(year, month, code, amount, source='softech'):
    return ActualMonth.objects.create(year=year, month=month, branch=None, source=source,
                                      line=BiLine.objects.get(code=code), amount=D(amount))


def actuals(year=YEAR, sales='130000', financing='20000', tax='0', dep='10000', skip=()):
    """Net profit = 130,000 - 20,000 - 10,000 = 100,000 a month -> EBITDA 130,000."""
    for m in range(1, 13):
        if m in skip:
            continue
        put(year, m, 'net_sales', sales)
        put(year, m, 'cost_of_sales', '0')   # SOFTECH cost synced (zero): a month without it has blank profit
        put(year, m, 'financing_expenses', financing)
        put(year, m, 'income_tax', tax)
        put(year, m, 'depreciation', dep)


def facility(code, limit='2000000', **kw):
    return Facility.objects.create(code=code, lender='Bank', kind='overdraft', limit=D(limit),
                                   rate_type='fixed', fixed_rate=D('20'), start=date(2024, 1, 1),
                                   repayment='revolving', **kw)


def months(fac, drawn='1500000', interest='10000', principal='25000', year=YEAR, skip=()):
    for m in range(1, 13):
        if m not in skip:
            FacilityMonth.objects.create(facility=fac, year=year, month=m, drawn_balance=D(drawn),
                                         interest=D(interest), principal_paid=D(principal))


def dec(year=YEAR):
    return ratios.year_rows(year)['months'][11]


class RatiosTests(TestCase):

    def _two_facilities(self, **kw_b):
        a, b = facility('a'), facility('b', **kw_b)
        months(a)
        months(b)
        return a, b

    def test_dscr_ttm(self):
        actuals()
        self._two_facilities()
        r = dec()
        self.assertEqual(r['ebitda_ttm'], D('1560000.00'))
        self.assertEqual(r['debt_service_ttm'], D('840000.00'))
        self.assertEqual(r['interest_ttm'], D('240000.00'))
        self.assertEqual(r['dscr'], ratios.Ratio(D('1.86'), None))

    def test_interest_cover(self):
        actuals()
        self._two_facilities()
        self.assertEqual(dec()['interest_cover'], ratios.Ratio(D('6.00'), None))

    def test_debt_ebitda_and_utilisation(self):
        actuals()
        self._two_facilities()
        r = dec()
        self.assertEqual(r['drawn'], D('3000000.00'))
        self.assertEqual(r['limit'], D('4000000.00'))
        self.assertEqual(r['debt_ebitda'], ratios.Ratio(D('1.92'), None))
        self.assertEqual(r['utilisation_pct'], ratios.Ratio(D('75.00'), None))

    def test_missing_month_makes_ratio_none(self):
        actuals()
        a, b = self._two_facilities()
        FacilityMonth.objects.filter(facility=a, month=3).delete()      # a bank figure is missing
        r = dec()
        self.assertEqual(r['dscr'], ratios.Ratio(None, 'missing'))
        self.assertEqual(r['interest_cover'], ratios.Ratio(None, 'missing'))
        self.assertIsNone(r['debt_service_ttm'])
        self.assertEqual(r['debt_ebitda'], ratios.Ratio(D('1.92'), None))   # December drawn is all there
        ActualMonth.objects.filter(month=5).delete()                      # and now a profit month too
        r = dec()
        self.assertIsNone(r['ebitda_ttm'])
        self.assertEqual(r['debt_ebitda'], ratios.Ratio(None, 'missing'))

    def test_negative_ebitda_is_nm(self):
        for m in range(1, 13):
            put(YEAR, m, 'cost_of_sales', '50000')
            for code in ('financing_expenses', 'income_tax', 'depreciation'):
                put(YEAR, m, code, '0')
        self._two_facilities()
        r = dec()
        self.assertEqual(r['ebitda_ttm'], D('-600000.00'))
        self.assertEqual(r['dscr'], ratios.Ratio(None, 'n/m'))
        self.assertEqual(r['debt_ebitda'], ratios.Ratio(None, 'n/m'))
        self.assertEqual(r['breaches'], [])        # a None ratio is never a breach

    def test_breach_per_facility(self):
        actuals()
        self._two_facilities(dscr_min=D('2.00'))
        breaches = dec()['breaches']
        self.assertEqual(breaches, [{'facility': 'b', 'ratio': 'dscr', 'value': D('1.86'), 'value_exact': D('1.8571'),
                                     'limit': D('2.00')}])

    def test_breach_debt_and_utilisation(self):
        actuals()
        self._two_facilities(debt_ebitda_max=D('1.50'), utilisation_max_pct=D('70.00'))
        got = {(b['facility'], b['ratio']) for b in dec()['breaches']}
        self.assertEqual(got, {('b', 'debt_ebitda'), ('b', 'utilisation')})

    def test_facility_not_in_force_is_ignored(self):
        actuals()
        self._two_facilities()
        late = facility('late', limit='9000000', dscr_min=D('9.00'))
        late.start = date(2026, 1, 1)
        late.save()
        closed = facility('old', limit='9000000', status='closed', closed_on=date(2025, 6, 30))
        months(closed, year=YEAR, skip=range(7, 13))
        r = dec()
        self.assertEqual(r['limit'], D('4000000.00'))
        self.assertEqual(r['breaches'], [])
        # in June the closed facility was still in force, so its limit counts
        self.assertEqual(ratios.year_rows(YEAR)['months'][5]['limit'], D('13000000.00'))

    def test_current_ratio_needs_full_balance_sheet(self):
        actuals()
        self._two_facilities()
        vals = {'cash': 100, 'inventory': 200, 'receivables': 150, 'other_current_assets': 50,
                'payables': 150, 'short_term_debt': 100, 'other_liabilities': 50}
        for code, amount in vals.items():
            OfficialFigure.objects.create(year=YEAR, period='FY', line=BiLine.objects.get(code=code),
                                          amount=D(amount))
        self.assertEqual(dec()['current_ratio'], ratios.Ratio(D('1.67'), None))
        OfficialFigure.objects.filter(line__code='other_liabilities').delete()
        self.assertEqual(dec()['current_ratio'], ratios.Ratio(None, 'missing'))
        self.assertEqual(ratios.year_rows(YEAR)['months'][0]['current_ratio'], ratios.Ratio(None, 'missing'))

    def test_current_ratio_entered_beats_official(self):
        from apps.bi.models import WorkingCapitalFigure
        actuals()
        self._two_facilities()
        vals = {'cash': 100, 'inventory': 200, 'receivables': 150, 'other_current_assets': 50,
                'payables': 150, 'short_term_debt': 100, 'other_liabilities': 50}
        for code, amount in vals.items():
            OfficialFigure.objects.create(year=YEAR, period='FY', line=BiLine.objects.get(code=code),
                                          amount=D(amount))
        WorkingCapitalFigure.objects.create(year=YEAR, month=12, field='cash', amount=D('300'),
                                            source='entered', basis='x')
        # assets 300+200+150+50 = 700 over liabilities 300 -> 2.33 (official cash 100 would give 1.67)
        self.assertEqual(dec()['current_ratio'], ratios.Ratio(D('2.33'), None))

    def test_no_facilities_all_missing(self):
        actuals()
        r = dec()
        for key in ('dscr', 'interest_cover', 'debt_ebitda'):
            self.assertEqual(r[key], ratios.Ratio(None, 'missing'))
        self.assertEqual(r['utilisation_pct'], ratios.Ratio(None, 'missing'))
        self.assertEqual(r['breaches'], [])
        self.assertEqual(r['ebitda_ttm'], D('1560000.00'))

    def test_cash_cycle_passes_through(self):
        actuals()
        self.assertIn('cash_cycle', dec())
        self.assertEqual(len(ratios.year_rows(YEAR)['months']), 12)

    # ── fix round 1 ──────────────────────────────────────────────────────────────────────────────
    def test_breach_uses_exact_quotient_not_rounded(self):
        # EBITDA 130,000 x 12 = 1,560,000; service 1,248,128 -> DSCR 1.24990 (rounds to 1.25, still < 1.25)
        actuals()
        f = facility('x', limit='2000000')
        months(f, drawn='4686000', interest='0', principal='104010.67')   # service = 1,248,128.04
        r = dec()
        self.assertEqual(r['dscr'].value, D('1.25'))
        self.assertEqual([b['ratio'] for b in r['breaches'] if b['ratio'] == 'dscr'], ['dscr'])
        # the breach carries the exact quotient to 4 dp: 1.2499, not the 1.25 the display rounds to
        self.assertEqual([b['value_exact'] for b in r['breaches'] if b['ratio'] == 'dscr'], [D('1.2499')])
        # debt/EBITDA 4,686,000 / 1,560,000 = 3.0038 -> 3.00 displayed, still above 3.00
        self.assertEqual(r['debt_ebitda'].value, D('3.00'))
        self.assertIn('debt_ebitda', [b['ratio'] for b in r['breaches']])

    def test_utilisation_exact_boundary(self):
        actuals()
        f = facility('u', limit='10000000')
        months(f, drawn='8500400')                                          # 85.004 %
        r = dec()
        self.assertEqual(r['utilisation_pct'], ratios.Ratio(D('85.00'), None))
        self.assertIn('utilisation', [b['ratio'] for b in r['breaches']])

    def test_facility_starting_in_october_gives_dscr_with_zero_before(self):
        actuals()
        f = facility('oct')
        f.start = date(2025, 10, 1)
        f.save()
        for m in (10, 11, 12):
            FacilityMonth.objects.create(facility=f, year=YEAR, month=m, drawn_balance=D('1000000'),
                                         interest=D('10000'), principal_paid=D('20000'))
        r = dec()
        self.assertEqual(r['debt_service_ttm'], D('90000.00'))
        self.assertEqual(r['dscr'], ratios.Ratio(D('17.33'), None))
        self.assertEqual(r['debt_ebitda'], ratios.Ratio(D('0.64'), None))
        self.assertEqual(ratios.year_rows(YEAR)['months'][8]['dscr'], MISSING_NO_FAC)

    def test_zero_drawn_month_end_is_zero_debt_ebitda(self):
        actuals()
        f = facility('z')
        months(f, drawn='0', interest='0', principal='0')
        self.assertEqual(dec()['debt_ebitda'], ratios.Ratio(D('0.00'), None))

    def test_other_in_force_facility_missing_a_row_is_missing(self):
        actuals()
        a, b = self._two_facilities()
        FacilityMonth.objects.filter(facility=b, month=7).delete()
        self.assertEqual(dec()['dscr'], ratios.Ratio(None, 'missing'))

    def test_utilisation_zero_limit_is_nm(self):
        actuals()
        f = facility('zl', limit='0')
        months(f, drawn='0')
        self.assertEqual(dec()['utilisation_pct'], ratios.Ratio(None, 'n/m'))

    def test_window_crosses_year_boundary_and_excludes_old_month(self):
        actuals(2025)
        actuals(2026, sales='130000')
        ActualMonth.objects.filter(year=2025, month=2, line__code='net_sales').update(amount=D('9000000'))
        f = facility('w')
        months(f, year=2025)
        months(f, year=2026)
        feb = ratios.year_rows(2026)['months'][1]       # Mar 2025 - Feb 2026: Feb 2025 excluded
        self.assertEqual(feb['ebitda_ttm'], D('1560000.00'))
        jan = ratios.year_rows(2026)['months'][0]       # Feb 2025 - Jan 2026: includes it
        self.assertGreater(jan['ebitda_ttm'], D('1560000.00'))

    def test_zero_interest_makes_cover_nm(self):
        actuals()
        f = facility('zi')
        months(f, interest='0', principal='25000')
        self.assertEqual(dec()['interest_cover'], ratios.Ratio(None, 'n/m'))
