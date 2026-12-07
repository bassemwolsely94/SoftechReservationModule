"""Owner BI S3a — the plan engine's income statement (pure: SimpleTestCase, no database)."""
import json

from django.test import SimpleTestCase

from apps.bi import plan_engine

BS_LINES = ('cash', 'inventory', 'receivables', 'other_current_assets', 'fixed_assets_net', 'other_assets',
            'payables', 'short_term_debt', 'long_term_debt', 'other_liabilities', 'equity')
IS_COMPONENTS = ('net_sales', 'cost_of_sales', 'other_revenue', 'interest_income', 'capital_gains',
                 'general_expenses', 'selling_expenses', 'depreciation', 'operating_expenses',
                 'financing_expenses', 'unclassified', 'income_tax')


def zeros():
    return ['0.00'] * 12


def months_from(y, m, n):
    out = []
    for _ in range(n):
        m += 1
        if m == 13:
            y, m = y + 1, 1
        out.append([y, m])
    return out


def assumption(key, value, year=2027, month=0, *, line='', mode='', branch=None):
    return {'key': key, 'line': line, 'mode': mode, 'year': year, 'month': month, 'branch': branch,
            'value': str(value)}


def event(kind, year, month, **kw):
    row = {'kind': kind, 'year': year, 'month': month, 'label': kind, 'branch': None, 'amount': None,
           'life_months': None, 'mature_sales': None, 'ramp_months': None, 'monthly_cost': None,
           'margin_pct': None}
    row.update(kw)
    return row


def base_inputs(horizon=12, **over):
    """The Task 3 inputs by hand: base 2026-12; branch '7' sells 100,000, costs 75,000 and spends 10,000 on
    general expenses a month; company depreciation 1,000 a month; no facilities; no opening balance sheet."""
    def lines(**given):
        out = {c: zeros() for c in IS_COMPONENTS}
        out.update({k: [v] * 12 if isinstance(v, str) else v for k, v in given.items()})
        return out

    inputs = {
        'engine': 1, 'base': [2026, 12], 'months': months_from(2026, 12, horizon),
        'window': [[2026, m] for m in range(1, 13)],
        'base_pl': {'company': lines(depreciation='1000.00'),
                    '7': lines(net_sales='100000.00', cost_of_sales='75000.00', general_expenses='10000.00')},
        'assumptions': [], 'events': [], 'facilities': [], 'opening': None,
        'days': {'stock': None, 'receivable': None, 'supplier': None},
        'history': {'ebitda': [None] * 12, 'depreciation': [None] * 12, 'interest': [None] * 12,
                    'principal': [None] * 12},
        'register_debt': {'short': '0.00', 'long': '0.00'},
    }
    inputs.update(over)
    return inputs


def opening(**given):
    out = {c: '0.00' for c in BS_LINES}
    out.update(given)
    return out


class PlanEngineIncomeStatementTests(SimpleTestCase):
    def total(self, inputs, line):
        return plan_engine.run(inputs)['pl']['total'][line]

    def test_flat_with_defaults(self):
        r = plan_engine.run(base_inputs())
        t = r['pl']['total']
        for line, want in (('net_sales', '100000.00'), ('cost_of_sales', '75000.00'),
                           ('general_expenses', '10000.00'), ('depreciation', '1000.00'),
                           ('income_tax', '3150.00'), ('net_profit', '10850.00')):
            self.assertEqual(t[line], [want] * 12, line)
        keys = {d['key'] for d in r['defaults_used']}
        self.assertTrue({'sales_growth_pct', 'gross_margin_pct', 'inflation_pct', 'tax_rate_pct'} <= keys)
        self.assertEqual(r['defaults_used'], sorted(r['defaults_used'], key=lambda d: (d['key'], d['line'])))
        self.assertEqual(len({(d['key'], d['line']) for d in r['defaults_used']}), len(r['defaults_used']))
        self.assertEqual(r['engine'], 1)
        self.assertEqual(r['months'][0], [2027, 1])
        self.assertEqual((r['cash_flow'], r['balance'], r['ratios'], r['break_even']), (None,) * 4)

    def test_growth_ten_percent(self):
        r = plan_engine.run(base_inputs(assumptions=[assumption('sales_growth_pct', 10)]))
        t = r['pl']['total']
        self.assertEqual(t['net_sales'], ['110000.00'] * 12)
        self.assertEqual(t['cost_of_sales'], ['82500.00'] * 12)
        self.assertEqual(t['income_tax'], ['3712.50'] * 12)
        self.assertEqual(t['net_profit'], ['12787.50'] * 12)

    def test_growth_keeps_the_season(self):
        inputs = base_inputs(assumptions=[assumption('sales_growth_pct', 10)])
        inputs['base_pl']['7']['net_sales'] = ['200000.00'] + ['100000.00'] * 11
        sales = plan_engine.run(inputs)['pl']['branches']['7']['net_sales']
        self.assertEqual(sales[0], '220000.00')
        self.assertEqual(sales[1], '110000.00')

    def test_second_year_compounds(self):
        inputs = base_inputs(horizon=24, assumptions=[assumption('sales_growth_pct', 10, 2027),
                                                      assumption('sales_growth_pct', 20, 2028)])
        sales = plan_engine.run(inputs)['pl']['total']['net_sales']
        self.assertEqual(sales[0], '110000.00')
        self.assertEqual(sales[12], '132000.00')

    def test_month_override_beats_year(self):
        inputs = base_inputs(assumptions=[assumption('sales_growth_pct', 10), assumption('sales_growth_pct', 0, month=3)])
        sales = self.total(inputs, 'net_sales')
        self.assertEqual(sales[2], '100000.00')
        self.assertEqual(sales[0], '110000.00')

    def test_margin_assumption(self):
        inputs = base_inputs(assumptions=[assumption('gross_margin_pct', 30)])
        self.assertEqual(self.total(inputs, 'cost_of_sales'), ['70000.00'] * 12)

    def test_line_modes(self):
        def gx(**kw):
            return assumption('line', line='general_expenses', **kw)

        pct = base_inputs(assumptions=[gx(value=12, mode='pct_sales')])
        self.assertEqual(self.total(pct, 'general_expenses'), ['12000.00'] * 12)
        fixed = base_inputs(horizon=24, assumptions=[
            gx(value=8000, mode='fixed_branch'), gx(value=8000, mode='fixed_branch', year=2028),
            assumption('inflation_pct', 10, 2028)])
        g = plan_engine.run(fixed)['pl']['total']['general_expenses']
        self.assertEqual(g[0], '8000.00')
        self.assertEqual(g[11], '8000.00')
        self.assertEqual(g[12], '8800.00')
        growth = base_inputs(assumptions=[gx(value=5, mode='growth')])
        self.assertEqual(self.total(growth, 'general_expenses'), ['10500.00'] * 12)

    def test_fixed_branch_is_zero_at_company_level(self):
        inputs = base_inputs(assumptions=[assumption('line', line='general_expenses', mode='fixed_branch', value=8000)])
        self.assertEqual(plan_engine.run(inputs)['pl']['company']['general_expenses'], ['0.00'] * 12)

    def test_inflation_default_for_expenses(self):
        inputs = base_inputs(assumptions=[assumption('inflation_pct', 10)])
        inputs['base_pl']['7']['other_revenue'] = ['500.00'] * 12
        t = plan_engine.run(inputs)['pl']['total']
        self.assertEqual(t['general_expenses'], ['11000.00'] * 12)
        self.assertEqual(t['other_revenue'], ['500.00'] * 12)

    def test_capital_gains_default_zero(self):
        inputs = base_inputs()
        inputs['base_pl']['company']['capital_gains'] = ['700.00'] * 12
        r = plan_engine.run(inputs)
        self.assertEqual(r['pl']['total']['capital_gains'], ['0.00'] * 12)
        self.assertIn(('line', 'capital_gains'), {(d['key'], d['line']) for d in r['defaults_used']})

    def test_new_branch_ramp(self):
        ev = event('branch_open', 2027, 3, mature_sales='60000.00', ramp_months=3, margin_pct='25',
                   monthly_cost='5000.00', amount='120000.00', life_months=60)
        r = plan_engine.run(base_inputs(events=[ev]))
        new = r['pl']['branches']['new:0']
        self.assertEqual(new['net_sales'], ['0.00', '0.00', '20000.00', '40000.00'] + ['60000.00'] * 8)
        self.assertEqual(new['cost_of_sales'][2], '15000.00')
        self.assertEqual(new['general_expenses'], ['0.00', '0.00'] + ['5000.00'] * 10)
        dep = r['pl']['company']['depreciation']
        self.assertEqual(dep[:3], ['1000.00'] * 3)
        self.assertEqual(dep[3:], ['3000.00'] * 9)

    def test_new_branch_grows_from_month_13(self):
        ev = event('branch_open', 2027, 1, mature_sales='60000.00', ramp_months=1)
        inputs = base_inputs(horizon=24, events=[ev], assumptions=[assumption('sales_growth_pct', 10, 2028)])
        sales = plan_engine.run(inputs)['pl']['branches']['new:0']['net_sales']
        self.assertEqual(sales[11], '60000.00')
        self.assertEqual(sales[12], '66000.00')

    def test_branch_close_zeroes_its_lines(self):
        r = plan_engine.run(base_inputs(events=[event('branch_close', 2027, 7, branch=7)]))
        b = r['pl']['branches']['7']
        for line in ('net_sales', 'cost_of_sales', 'general_expenses'):
            self.assertEqual(b[line][:6], [{'net_sales': '100000.00', 'cost_of_sales': '75000.00',
                                            'general_expenses': '10000.00'}[line]] * 6)
            self.assertEqual(b[line][6:], ['0.00'] * 6)
        self.assertEqual(r['pl']['company']['depreciation'], ['1000.00'] * 12)

    def test_capex_depreciation_and_last_month_rounding(self):
        ev = event('capex', 2027, 1, amount='100000.00', life_months=3)
        dep = plan_engine.run(base_inputs(events=[ev]))['pl']['company']['depreciation']
        self.assertEqual(dep[:6], ['1000.00', '34333.33', '34333.33', '34333.34', '1000.00', '1000.00'])

    def test_existing_depreciation_stops_at_net_fixed_assets(self):
        inputs = base_inputs(opening=opening(fixed_assets_net='2500.00', equity='2500.00'))
        dep = plan_engine.run(inputs)['pl']['company']['depreciation']
        self.assertEqual(dep[:5], ['1000.00', '1000.00', '500.00', '0.00', '0.00'])

    def test_uncapped_depreciation_without_opening_adds_a_note(self):
        r = plan_engine.run(base_inputs())
        self.assertIn('الميزانية الافتتاحية غير متوفرة: إهلاك الأصول القائمة بلا سقف', r['notes'])

    def test_new_branch_running_cost_does_not_compound(self):
        ev = event('branch_open', 2027, 1, mature_sales='60000.00', ramp_months=1, monthly_cost='5000.00')
        inputs = base_inputs(horizon=24, events=[ev], assumptions=[assumption('inflation_pct', 10, 2028)])
        g = plan_engine.run(inputs)['pl']['branches']['new:0']['general_expenses']
        self.assertEqual(g[11], '5000.00')
        self.assertEqual(g[12], '5500.00')
        self.assertEqual(g[23], '5500.00')

    def test_financing_from_facility_rows(self):
        fac = {'code': 'L1', 'planned': False, 'revolving': False, 'opening': '500000.00', 'draws': [],
               'rows': [[2027, 1, '50000.00', '10833.33', '0.00'], [2026, 12, '1.00', '99.00', '0.00'],
                        [2028, 1, '1.00', '99.00', '0.00']]}
        fin = plan_engine.run(base_inputs(facilities=[fac]))['pl']['total']['financing_expenses']
        self.assertEqual(fin[0], '10833.33')
        self.assertEqual(fin[1:], ['0.00'] * 11)

    def test_loss_pays_no_tax(self):
        # -50 % would still leave a profit of 1,500 a month, so the loss case uses -80 %.
        inputs = base_inputs(assumptions=[assumption('sales_growth_pct', -80)])
        t = plan_engine.run(inputs)['pl']['total']
        self.assertEqual(t['net_sales'], ['20000.00'] * 12)
        self.assertEqual(t['cost_of_sales'], ['15000.00'] * 12)
        self.assertEqual(t['income_tax'], ['0.00'] * 12)
        self.assertEqual(t['net_profit'], ['-6000.00'] * 12)

    def test_zero_sales_branch_uses_company_margin(self):
        inputs = base_inputs(assumptions=[assumption('line', line='general_expenses', mode='fixed_branch', value=800)])
        inputs['base_pl']['9'] = {c: zeros() for c in IS_COMPONENTS}
        r = plan_engine.run(inputs)
        b = r['pl']['branches']['9']
        self.assertEqual(b['cost_of_sales'], ['0.00'] * 12)
        self.assertEqual(b['general_expenses'], ['800.00'] * 12)

    def test_unprojected_lines_are_left_out_with_a_note(self):
        inputs = base_inputs()
        inputs['base_pl']['company']['operating_expenses'] = ['100.00'] * 12
        r = plan_engine.run(inputs)
        self.assertEqual(r['pl']['total']['operating_expenses'], ['0.00'] * 12)
        self.assertTrue(any('1200.00' in n for n in r['notes']))

    def test_deterministic(self):
        inputs = base_inputs(assumptions=[assumption('sales_growth_pct', 7)])
        a = json.dumps(plan_engine.run(inputs), sort_keys=True)
        b = json.dumps(plan_engine.run(inputs), sort_keys=True)
        self.assertEqual(a, b)

    def test_year_sums_and_partial_year(self):
        r = plan_engine.run(base_inputs(horizon=18))
        self.assertEqual(r['years']['2027']['net_sales'], '1200000.00')
        self.assertEqual(r['years']['2028']['net_sales'], '600000.00')
        self.assertEqual(r['partial_years'], ['2028'])
