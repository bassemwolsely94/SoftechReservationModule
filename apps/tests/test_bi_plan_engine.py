"""Owner BI S3a — the plan engine's income statement (pure: SimpleTestCase, no database)."""
import json
from decimal import ROUND_HALF_UP, Decimal
from unittest import mock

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
        'engine': 2, 'base': [2026, 12], 'months': months_from(2026, 12, horizon),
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
        self.assertEqual(r['engine'], 2)
        self.assertEqual(r['months'][0], [2027, 1])
        self.assertEqual((r['cash_flow'], r['balance'], r['ratios']), (None,) * 3)
        self.assertEqual(r['locked'], ['opening_incomplete', 'days_missing'])
        self.assertIsNotNone(r['break_even'])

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
        # P5 «per live branch»: a unit with no sales that month gets no fixed amount (was 800.00 before I3)
        self.assertEqual(b['general_expenses'], ['0.00'] * 12)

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


def bs_inputs(*, opening_over=None, days=True, **over):
    """base_inputs + the Task 5 opening balance sheet (balanced), days 60 / 7 / 45 and 10 % growth for 2027."""
    op = opening(cash='50000.00', inventory='150000.00', receivables='20000.00', fixed_assets_net='100000.00',
                 payables='120000.00', equity='200000.00')
    op.update(opening_over or {})
    kw = {'opening': op, 'assumptions': [assumption('sales_growth_pct', 10)]}
    if days:
        kw['days'] = {'stock': '60', 'receivable': '7', 'supplier': '45'}
    kw.update(over)
    return base_inputs(**kw)


def term_facility(code='P1', opening_balance='0.00', draws=(), rows=(), revolving=False, covenants=None, limit=None):
    f = {'code': code, 'planned': True, 'revolving': revolving, 'opening': opening_balance,
         'draws': [list(d) for d in draws], 'rows': [list(r) for r in rows]}
    if covenants is not None:
        f['covenants'] = covenants
    if limit is not None:
        f['limit'] = limit
    return f


def covs(dscr='1.25', lev='3.00', util='85.00'):
    return {'dscr_min': dscr, 'debt_ebitda_max': lev, 'utilisation_max_pct': util}


def monthly_rows(start_year, start_month, n, principal, interest='0.00'):
    return [[y, m, principal, interest, '0.00'] for y, m in months_from(start_year, start_month - 1, n)]


class PlanEngineBalanceTests(SimpleTestCase):
    def line(self, r, block, name, i):
        return Decimal(r[block][name][i])

    def test_locked_without_opening(self):
        r = plan_engine.run(bs_inputs(opening=None))
        self.assertEqual((r['balance'], r['cash_flow'], r['ratios']), (None, None, None))
        self.assertEqual(r['locked'], ['opening_incomplete'])
        self.assertEqual(len(r['pl']['total']['net_sales']), 12)
        self.assertEqual(r['break_even']['2027'], '528000.00')

    def test_locked_without_days(self):
        no_days = bs_inputs(days=False)
        r = plan_engine.run(no_days)
        self.assertEqual((r['balance'], r['cash_flow'], r['ratios']), (None, None, None))
        self.assertEqual(r['locked'], ['days_missing'])
        no_days['assumptions'].append(assumption('stock_days', 60))
        no_days['days'] = {'stock': None, 'receivable': '7', 'supplier': '45'}
        r = plan_engine.run(no_days)
        self.assertEqual(r['locked'], [])
        self.assertIsNotNone(r['balance'])

    def test_locked_is_empty_when_complete(self):
        self.assertEqual(plan_engine.run(bs_inputs())['locked'], [])

    def test_inventory_from_days(self):
        b = plan_engine.run(bs_inputs())['balance']
        self.assertEqual(b['inventory'][0], '151630.43')
        self.assertEqual(b['inventory'][2], '165000.00')

    def test_receivables_and_payables_from_days(self):
        b = plan_engine.run(bs_inputs())['balance']
        self.assertEqual(b['receivables'][2], '25666.67')
        self.assertEqual(b['payables'][2], '123750.00')

    def test_cash_flow_identity_each_month(self):
        r = plan_engine.run(bs_inputs())
        b, cf = r['balance'], r['cash_flow']
        assets = ('cash', 'inventory', 'receivables', 'other_current_assets', 'fixed_assets_net', 'other_assets')
        liabilities = ('payables', 'short_term_debt', 'long_term_debt', 'other_liabilities', 'equity')
        for i in range(12):
            self.assertEqual(Decimal(cf['cash_close'][i]) - Decimal(cf['cash_open'][i]), Decimal(cf['net_cash_flow'][i]))
            self.assertEqual(sum(Decimal(b[c][i]) for c in assets), sum(Decimal(b[c][i]) for c in liabilities), i)
            self.assertEqual(cf['cash_close'][i], b['cash'][i])
        self.assertEqual(cf['cash_open'][0], '50000.00')
        self.assertEqual(cf['cash_open'][1], cf['cash_close'][0])

    def test_first_month_cash(self):
        cf = plan_engine.run(bs_inputs())['cash_flow']
        self.assertEqual(cf['net_profit'][0], '12787.50')
        self.assertEqual(cf['depreciation'][0], '1000.00')
        self.assertEqual(cf['net_cash_flow'][0], '2292.94')
        self.assertEqual(cf['cash_close'][0], '52292.94')

    def test_planned_draw_moves_cash_and_debt(self):
        fac = term_facility(draws=[(2027, 1, '1200000.00')], rows=monthly_rows(2027, 2, 24, '50000.00'))
        r = plan_engine.run(bs_inputs(facilities=[fac]))
        cf, b = r['cash_flow'], r['balance']
        self.assertEqual(cf['draws'][0], '1200000.00')
        self.assertEqual(cf['repayments'][1], '50000.00')
        self.assertEqual((b['short_term_debt'][0], b['long_term_debt'][0]), ('600000.00', '600000.00'))
        self.assertEqual((b['short_term_debt'][11], b['long_term_debt'][11]), ('600000.00', '50000.00'))
        self.assertEqual(r['ratios'][11]['debt'], '650000.00')
        self.assertEqual(r['ratios'][0]['debt'], '1200000.00')

    def test_unexplained_opening_debt_stays_flat(self):
        r = plan_engine.run(bs_inputs(opening_over={'long_term_debt': '300000.00', 'cash': '350000.00'}))
        self.assertEqual(r['balance']['long_term_debt'], ['300000.00'] * 12)
        self.assertEqual(r['balance']['short_term_debt'], ['0.00'] * 12)
        self.assertTrue(any('300000.00' in n for n in r['notes']))

    def test_register_debt_above_opening_adds_a_note(self):
        fac = term_facility(opening_balance='100000.00', rows=monthly_rows(2027, 1, 24, '0.00'))
        r = plan_engine.run(bs_inputs(facilities=[fac], register_debt={'short': '0.00', 'long': '100000.00'},
                                      opening_over={'long_term_debt': '40000.00', 'cash': '90000.00'}))
        self.assertTrue(any('-60000.00' in n for n in r['notes']))

    def test_capex_reduces_cash_and_adds_fixed_assets(self):
        base = plan_engine.run(bs_inputs())
        ev = [event('capex', 2027, 3, amount='60000.00', life_months=60)]
        r = plan_engine.run(bs_inputs(events=ev))
        self.assertEqual(r['cash_flow']['capex'][2], '60000.00')
        self.assertEqual(r['cash_flow']['capex'][1], '0.00')
        self.assertEqual(r['balance']['fixed_assets_net'][2], '157000.00')
        self.assertEqual(Decimal(r['balance']['cash'][2]) - Decimal(base['balance']['cash'][2]), Decimal('-60000.00'))

    def test_ratios_reach_back_into_history(self):
        hist = {'ebitda': ['14000.00'] * 12, 'depreciation': ['1000.00'] * 12, 'interest': ['0.00'] * 12,
                'principal': ['0.00'] * 12}
        fac = term_facility(revolving=True, rows=monthly_rows(2027, 1, 24, '0.00'))
        r = plan_engine.run(bs_inputs(facilities=[fac], history=hist))
        self.assertEqual(r['ratios'][0]['dscr'], {'value': None, 'reason': 'n/m'})
        self.assertEqual(r['ratios'][0]['interest_ttm'], '0.00')
        t = r['pl']['total']
        month1 = sum(Decimal(t[c][0]) for c in ('net_profit', 'financing_expenses', 'income_tax', 'depreciation'))
        self.assertEqual(r['ratios'][0]['ebitda_ttm'], str(Decimal('14000.00') * 11 + month1))
        # a None history interest -> missing until the window holds no history (month 12)
        hist2 = dict(hist, interest=[None] * 12)
        fac2 = term_facility(opening_balance='1200000.00', revolving=True, rows=monthly_rows(2027, 1, 24, '0.00', '10000.00'))
        r = plan_engine.run(bs_inputs(facilities=[fac2], history=hist2, register_debt={'short': '1200000.00', 'long': '0.00'},
                                      opening_over={'short_term_debt': '1200000.00', 'cash': '1250000.00'}))
        for i in range(11):
            self.assertEqual(r['ratios'][i]['dscr'], {'value': None, 'reason': 'missing'}, i)
        self.assertIsNone(r['ratios'][11]['dscr']['reason'])
        self.assertEqual(r['ratios'][11]['interest_ttm'], '120000.00')
        self.assertEqual(r['ratios'][11]['debt_service_ttm'], '120000.00')

    def test_no_facility_ratios_missing(self):
        r = plan_engine.run(bs_inputs())
        miss = {'value': None, 'reason': 'missing'}
        for i in (0, 11):
            for k in ('dscr', 'interest_cover', 'debt_ebitda'):
                self.assertEqual(r['ratios'][i][k], miss)
            self.assertIsNotNone(r['ratios'][i]['current_ratio']['value'])
        self.assertEqual(r['ratios'][0]['stock_days'], '60.0')
        self.assertEqual(r['ratios'][0]['cash_cycle'], '22.0')

    def test_current_ratio(self):
        r = plan_engine.run(bs_inputs())
        b = r['balance']
        cur = sum(Decimal(b[c][2]) for c in ('cash', 'inventory', 'receivables', 'other_current_assets'))
        lia = sum(Decimal(b[c][2]) for c in ('payables', 'short_term_debt', 'other_liabilities'))
        want = (cur / lia).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        self.assertEqual(r['ratios'][2]['current_ratio'], {'value': str(want), 'reason': None})

    def test_break_even(self):
        self.assertEqual(plan_engine.run(bs_inputs())['break_even'], {'2027': '528000.00'})

    def test_break_even_none_on_zero_margin(self):
        r = plan_engine.run(bs_inputs(assumptions=[assumption('gross_margin_pct', 0)]))
        self.assertEqual(r['break_even'], {'2027': None})

    def test_identity_violation_raises(self):
        real = plan_engine._fixed_assets
        with mock.patch.object(plan_engine, '_fixed_assets',
                               side_effect=lambda *a: [v + Decimal('1.00') for v in real(*a)]):
            with self.assertRaises(plan_engine.EngineError) as cm:
                plan_engine.run(bs_inputs())
        self.assertIn('2027-01', str(cm.exception))


def ramp_inputs(ramp, horizon=36, growth_2029=10, **ev):
    e = event('branch_open', 2027, 1, mature_sales='600000.00', ramp_months=ramp, label='فرع الشروق', **ev)
    rows = [assumption('sales_growth_pct', growth_2029, 2029)] if growth_2029 else []
    return base_inputs(horizon=horizon, events=[e], assumptions=rows)


class PlanEngineNewBranchRampTests(SimpleTestCase):
    def test_ramp_default_row_has_one_label_per_branch(self):
        evs = [event('branch_open', 2027, 1, mature_sales='600000.00', label='فرع الشروق'),
               event('branch_open', 2027, 2, mature_sales='600000.00', label='فرع الشروق')]
        r = plan_engine.run(base_inputs(events=evs))
        rows = [x for x in r['defaults_used'] if x['key'] == 'ramp_months']
        self.assertEqual(len(rows), 2)
        for x in rows:
            self.assertEqual(x['text'].count('فرع الشروق'), 1)

    def test_fixed_branch_zero_month_with_own_base_amount_is_noted(self):
        inputs = base_inputs(assumptions=[assumption('line', line='general_expenses', mode='fixed_branch', value=8000)])
        inputs['base_pl']['7']['net_sales'][5] = '0.00'
        inputs['base_pl']['7']['net_sales'][6] = '0.00'
        r = plan_engine.run(inputs)
        self.assertEqual(r['pl']['branches']['7']['general_expenses'][5], '0.00')
        hits = [n for n in r['notes'] if 'ثابت لكل فرع' in n and 'بلا مبيعات' in n]
        self.assertEqual(len(hits), 1, r['notes'])
        self.assertIn('الفرع 7', hits[0])

    def sales(self, inputs):
        return plan_engine.run(inputs)['pl']['branches']['new:0']['net_sales']

    def test_ramp_twelve_is_flat_then_grows_once_a_year(self):
        s = self.sales(ramp_inputs(12))
        self.assertEqual(s[0], '50000.00')
        self.assertEqual(s[11], '600000.00')
        self.assertEqual(s[12:24], ['600000.00'] * 12)          # every month of 2028
        self.assertEqual(s[24], '660000.00')                      # Jan 2029 = Jan 2028 x 1.10

    def test_blank_ramp_defaults_to_twelve_and_is_listed(self):
        r = plan_engine.run(ramp_inputs(None))
        self.assertEqual(r['pl']['branches']['new:0']['net_sales'][0], '50000.00')
        d = [x for x in r['defaults_used'] if x['key'] == 'ramp_months']
        self.assertEqual(len(d), 1)
        self.assertIn('فرع الشروق', d[0]['text'])
        self.assertIn('12', d[0]['text'])
        self.assertEqual(r['unit_labels'], {'new:0': 'فرع الشروق'})

    def test_ramp_longer_than_a_year_does_not_collapse(self):
        s = self.sales(ramp_inputs(18, growth_2029=0))
        self.assertEqual(s[11], '400000.00')
        self.assertEqual(s[12], '433333.33')
        self.assertEqual(s[17], '600000.00')
        self.assertEqual(s[18:30], ['600000.00'] * 12)


class PlanEngineFixedBranchTests(SimpleTestCase):
    def fixed(self, **kw):
        return base_inputs(assumptions=[assumption('line', line='general_expenses', mode='fixed_branch', value=8000)], **kw)

    def test_company_level_base_left_out_is_noted(self):
        inputs = self.fixed()
        inputs['base_pl']['company']['general_expenses'] = ['500.00'] * 12
        r = plan_engine.run(inputs)
        self.assertTrue(any('6000.00' in n for n in r['notes']), r['notes'])
        self.assertEqual(r['pl']['company']['general_expenses'], ['0.00'] * 12)
        self.assertFalse(any('6000.00' in n for n in plan_engine.run(self.fixed())['notes']))

    def test_closed_branch_gets_no_fixed_amount(self):
        r = plan_engine.run(self.fixed(events=[event('branch_close', 2027, 7, branch=7)]))
        g = r['pl']['branches']['7']['general_expenses']
        self.assertEqual(g[:6], ['8000.00'] * 6)
        self.assertEqual(g[6:], ['0.00'] * 6)

    def test_inflation_default_is_listed_when_the_index_is_used(self):
        inputs = self.fixed(horizon=24)
        inputs['assumptions'].append(assumption('line', year=2028, line='general_expenses', mode='fixed_branch', value=8000))
        r = plan_engine.run(inputs)
        self.assertIn(('inflation_pct', ''), {(d['key'], d['line']) for d in r['defaults_used']})


class PlanEngineDebtSplitTests(SimpleTestCase):
    def test_draw_in_month_six_leaves_earlier_months_at_zero(self):
        fac = term_facility(draws=[(2027, 6, '1200000.00')], rows=monthly_rows(2027, 7, 24, '50000.00'))
        r = plan_engine.run(bs_inputs(facilities=[fac]))
        b = r['balance']
        for i in range(5):
            self.assertEqual((b['short_term_debt'][i], b['long_term_debt'][i]), ('0.00', '0.00'), i)
        for i in range(12):
            self.assertGreaterEqual(Decimal(b['short_term_debt'][i]), 0)
            self.assertGreaterEqual(Decimal(b['long_term_debt'][i]), 0)

    def test_instalment_is_cut_to_the_balance(self):
        fac = term_facility(draws=[(2027, 1, '30000.00')], rows=monthly_rows(2027, 2, 24, '50000.00'))
        r = plan_engine.run(bs_inputs(facilities=[fac]))
        self.assertEqual(r['cash_flow']['repayments'][1], '30000.00')
        self.assertEqual(r['cash_flow']['repayments'][2], '0.00')
        for i in range(12):
            self.assertGreaterEqual(Decimal(r['balance']['short_term_debt'][i]), 0)
        self.assertEqual(r['balance']['short_term_debt'][11], '0.00')


class PlanEngineBaseDaysTests(SimpleTestCase):
    def test_base_month_days_are_listed_and_unlock(self):
        r = plan_engine.run(bs_inputs())
        self.assertEqual(r['locked'], [])
        keys = {d['key'] for d in r['defaults_used']}
        self.assertTrue({'stock_days', 'receivable_days', 'supplier_days'} <= keys)


def drawings_inputs(*rows):
    """The flat fixture (net profit 10,850 a month) with a balanced opening and the three days set."""
    op = opening(cash='50000.00', equity='50000.00')
    return base_inputs(opening=op, days={'stock': '60', 'receivable': '7', 'supplier': '45'},
                       assumptions=list(rows))


class PlanEngineOwnerDrawingsTests(SimpleTestCase):
    def test_drawings_lower_cash_and_equity_not_profit(self):
        base = plan_engine.run(drawings_inputs())
        r = plan_engine.run(drawings_inputs(assumption('owner_drawings', 2000)))
        self.assertEqual(r['cash_flow']['drawings'], ['2000.00'] * 12)
        self.assertEqual(r['pl']['total']['net_profit'], base['pl']['total']['net_profit'])
        self.assertEqual(Decimal(base['cash_flow']['cash_close'][0]) - Decimal(r['cash_flow']['cash_close'][0]),
                         Decimal('2000.00'))
        self.assertEqual(Decimal(base['balance']['equity'][11]) - Decimal(r['balance']['equity'][11]),
                         Decimal('24000.00'))
        self.assertEqual(Decimal(base['cash_flow']['net_cash_flow'][0]) - Decimal(r['cash_flow']['net_cash_flow'][0]),
                         Decimal('2000.00'))

    def test_drawings_month_row_beats_year_row(self):
        r = plan_engine.run(drawings_inputs(assumption('owner_drawings', 2000),
                                            assumption('owner_drawings', 5000, month=3)))
        want = ['2000.00'] * 12
        want[2] = '5000.00'
        self.assertEqual(r['cash_flow']['drawings'], want)

    def test_no_drawings_row_is_zero_and_not_a_default(self):
        r = plan_engine.run(drawings_inputs())
        self.assertEqual(r['cash_flow']['drawings'], ['0.00'] * 12)
        self.assertNotIn('owner_drawings', {d['key'] for d in r['defaults_used']})

    def test_drawings_above_cash_goes_negative_and_still_balances(self):
        r = plan_engine.run(drawings_inputs(assumption('owner_drawings', 1000000)))
        self.assertLess(Decimal(r['cash_flow']['cash_close'][0]), 0)
        for i in range(12):                                     # to the cent, every month: assets = liabilities + equity
            b = r['balance']
            assets = sum(Decimal(b[k][i]) for k in ('cash', 'receivables', 'inventory', 'other_current_assets',
                                                    'fixed_assets_net', 'other_assets') if k in b)
            claims = sum(Decimal(b[k][i]) for k in ('payables', 'short_term_debt', 'long_term_debt',
                                                    'other_liabilities', 'equity') if k in b)
            self.assertEqual(assets, claims, i)

    def test_drawings_leave_dscr_and_ebitda_alone(self):
        fac = term_facility(opening_balance='100000.00', rows=monthly_rows(2027, 1, 24, '1000.00', '500.00'))
        kw = {'facilities': [fac], 'register_debt': {'short': '0.00', 'long': '100000.00'}}
        op = opening(cash='150000.00', long_term_debt='100000.00', equity='50000.00')
        base = plan_engine.run(dict(drawings_inputs(), opening=op, **kw))
        r = plan_engine.run(dict(drawings_inputs(assumption('owner_drawings', 2000)), opening=op, **kw))
        for a, b in zip(base['ratios'], r['ratios']):
            self.assertEqual(a['ebitda_ttm'], b['ebitda_ttm'])
            self.assertEqual(a['dscr'], b['dscr'])

    def test_engine_version_is_two(self):
        self.assertEqual(plan_engine.ENGINE_VERSION, 2)
        self.assertEqual(plan_engine.run(drawings_inputs())['engine'], 2)


def part_year_inputs(**over):
    """Branch 7 opened inside the base year: nothing in months 1-8, then 100, 200, 300, 400."""
    inputs = base_inputs()
    inputs['base_pl']['7']['net_sales'] = ['0.00'] * 8 + ['100.00', '200.00', '300.00', '400.00']
    inputs['assumptions'] = [assumption('sales_growth_pct', 10)]
    inputs.update(over)
    return inputs


class PlanEnginePartYearTests(SimpleTestCase):
    def test_estimate_is_the_basis_of_the_first_plan_year(self):
        est = {'7': {'net_sales': ['250.00'] * 8 + ['0.00'] * 4}}
        r = plan_engine.run(part_year_inputs(base_estimates=est))
        self.assertEqual(r['pl']['branches']['7']['net_sales'],
                         ['275.00'] * 8 + ['110.00', '220.00', '330.00', '440.00'])
        self.assertTrue(any('الفرع 7' in n and 'أرقام تقديرية' in n for n in r['notes']))

    def test_without_an_estimate_the_zero_months_repeat(self):
        r = plan_engine.run(part_year_inputs())
        self.assertEqual(r['pl']['branches']['7']['net_sales'][:8], ['0.00'] * 8)
        self.assertFalse(any('أرقام تقديرية' in n for n in r['notes']))

    def test_closed_branch_is_zero_for_the_whole_plan(self):
        base = plan_engine.run(base_inputs())
        r = plan_engine.run(base_inputs(closed_branches=['7']))
        b = r['pl']['branches']['7']
        for line in IS_COMPONENTS:
            self.assertEqual(b[line], ['0.00'] * 12, line)
        for line in ('net_sales', 'cost_of_sales', 'general_expenses'):
            self.assertEqual(r['pl']['total'][line], ['0.00'] * 12)
            self.assertNotEqual(base['pl']['total'][line], r['pl']['total'][line])
        self.assertEqual(r['pl']['company']['depreciation'], ['1000.00'] * 12)
        self.assertTrue(any('الفرع 7' in n and 'أُغلق' in n for n in r['notes']))

    def test_inputs_without_the_new_keys_still_run(self):
        inputs = base_inputs()
        inputs['engine'] = 1
        self.assertNotIn('base_estimates', inputs)
        self.assertNotIn('closed_branches', inputs)
        r = plan_engine.run(inputs)
        self.assertEqual(r['pl']['branches']['7']['net_sales'], ['100000.00'] * 12)


class PlanEngineCovenantTests(SimpleTestCase):
    def revolving(self, code, balance, limit, covenants, interest='0.00'):
        f = term_facility(code, opening_balance=balance, revolving=True, limit=limit, covenants=covenants,
                          rows=monthly_rows(2027, 1, 24, '0.00', interest))
        f['planned'] = False                                       # a register facility: in force from the start
        return f

    def test_dscr_breach_names_the_facility(self):
        probe = plan_engine.run(bs_inputs(facilities=[self.revolving('A', '0.00', '1000000.00', covs(dscr='1.50'))]))
        ebitda = Decimal(probe['ratios'][11]['ebitda_ttm'])
        interest = (ebitda / Decimal('1.40') / 12).quantize(Decimal('0.01'))
        facilities = [self.revolving('A', '0.00', '1000000.00', covs(dscr='1.50'), interest=str(interest)),
                      self.revolving('B', '0.00', '1000000.00', covs(dscr='1.25'))]
        r = plan_engine.run(bs_inputs(facilities=facilities))
        month12 = r['ratios'][11]
        self.assertTrue(Decimal('1.25') < Decimal(month12['dscr']['value']) < Decimal('1.50'))
        self.assertEqual(month12['breaches'], [{'facility': 'A', 'ratio': 'dscr', 'value': month12['dscr']['value'],
                                                'limit': '1.50'}])
        self.assertTrue(r['covenants_checked'])
        self.assertEqual(r['ratios'][0]['breaches'], [])          # DSCR is missing before month 12: never a breach

    def test_utilisation_uses_totals(self):
        opening_over = {'short_term_debt': '160.00', 'cash': '50160.00'}
        facilities = [self.revolving('A', '90.00', '100.00', covs(util='75.00')),
                      self.revolving('B', '70.00', '100.00', covs(util='85.00'))]
        r = plan_engine.run(bs_inputs(facilities=facilities, opening_over=opening_over,
                                      register_debt={'short': '160.00', 'long': '0.00'}))
        self.assertEqual(r['ratios'][0]['utilisation_pct'], {'value': '80.00', 'reason': None})
        util = [b for b in r['ratios'][0]['breaches'] if b['ratio'] == 'utilisation']
        self.assertEqual(util, [{'facility': 'A', 'ratio': 'utilisation', 'value': '80.00', 'limit': '75.00'}])

    def test_facility_without_a_usable_limit_is_left_out_of_utilisation(self):
        opening_over = {'short_term_debt': '160.00', 'cash': '50160.00'}
        facilities = [self.revolving('A', '90.00', '100.00', covs(util='75.00')),
                      self.revolving('B', '70.00', '0.00', covs(util='10.00'))]
        r = plan_engine.run(bs_inputs(facilities=facilities, opening_over=opening_over,
                                      register_debt={'short': '160.00', 'long': '0.00'}))
        self.assertEqual(r['ratios'][0]['utilisation_pct']['value'], '90.00')
        self.assertEqual([b['facility'] for b in r['ratios'][0]['breaches'] if b['ratio'] == 'utilisation'], ['A', 'B'])

    def test_planned_draw_counts_its_limit_from_its_draw_month(self):
        fac = term_facility('P', draws=[(2027, 3, '1000.00')], rows=monthly_rows(2027, 4, 22, '0.00'),
                            limit='1000.00', covenants=covs(util='85.00'))
        r = plan_engine.run(bs_inputs(facilities=[fac]))
        self.assertEqual(r['ratios'][0]['utilisation_pct'], {'value': None, 'reason': 'missing'})
        self.assertEqual(r['ratios'][1]['utilisation_pct'], {'value': None, 'reason': 'missing'})
        self.assertEqual(r['ratios'][2]['utilisation_pct'], {'value': '100.00', 'reason': None})
        self.assertEqual([b['ratio'] for b in r['ratios'][2]['breaches']], ['utilisation'])
        self.assertEqual(r['ratios'][1]['breaches'], [])

    def test_no_facility_no_breach_and_missing_ratio_no_breach(self):
        r = plan_engine.run(bs_inputs())
        self.assertTrue(r['covenants_checked'])
        self.assertTrue(all(m['breaches'] == [] for m in r['ratios']))
        fac = self.revolving('A', '0.00', '1000000.00', covs(dscr='9.00', lev='0.00', util='0.00'))
        r = plan_engine.run(bs_inputs(facilities=[fac]))
        self.assertEqual(r['ratios'][0]['dscr'], {'value': None, 'reason': 'missing'})
        self.assertEqual(r['ratios'][0]['breaches'], [])

    def test_facilities_without_covenants_are_not_checked(self):
        fac = term_facility(opening_balance='100.00', revolving=True, rows=monthly_rows(2027, 1, 24, '0.00'))
        r = plan_engine.run(bs_inputs(facilities=[fac], register_debt={'short': '100.00', 'long': '0.00'},
                                      opening_over={'short_term_debt': '100.00', 'cash': '50100.00'}))
        self.assertFalse(r['covenants_checked'])
        self.assertTrue(all(m['breaches'] == [] for m in r['ratios']))


class PlanEngineShiftTests(SimpleTestCase):
    """Task 4 (stress tests): a shift moves what the engine resolved, by a delta, entered or defaulted."""

    def flat(self, **over):
        inputs = base_inputs(**over)
        inputs['base_pl']['7']['selling_expenses'] = ['1000.00'] * 12
        return inputs

    def run_shifted(self, inputs, **shifts):
        return plan_engine.run({**inputs, 'shifts': {k: str(v) for k, v in shifts.items()}})

    def test_shift_keys_are_the_q5_keys(self):
        self.assertEqual(plan_engine.SHIFT_KEYS, ('sales_growth_pct', 'gross_margin_pct', 'inflation_pct',
                                                  'expenses_pct', 'stock_days', 'receivable_days', 'supplier_days',
                                                  'rate_pct'))

    def test_growth_shift_adds_points(self):
        r = self.run_shifted(self.flat(assumptions=[assumption('sales_growth_pct', 10)]), sales_growth_pct=5)
        self.assertEqual(r['pl']['total']['net_sales'][0], '115000.00')
        r = self.run_shifted(self.flat(), sales_growth_pct=-5)
        self.assertEqual(r['pl']['total']['net_sales'][0], '95000.00')
        self.assertEqual(r['shift_notes'], [])

    def test_margin_shift_on_the_default_margin(self):
        r = self.run_shifted(self.flat(), gross_margin_pct=-1)
        self.assertEqual(r['pl']['total']['cost_of_sales'][0], '76000.00')
        r = self.run_shifted(self.flat(assumptions=[assumption('gross_margin_pct', 30)]), gross_margin_pct=-1)
        self.assertEqual(r['pl']['total']['cost_of_sales'][0], '71000.00')

    def test_margin_shift_leaves_a_new_branch_own_margin(self):
        ev = event('branch_open', 2027, 1, mature_sales='60000.00', ramp_months=1, margin_pct='25')
        base = plan_engine.run(self.flat(events=[ev]))
        r = self.run_shifted(self.flat(events=[ev]), gross_margin_pct=-10)
        self.assertEqual(r['pl']['branches']['new:0']['cost_of_sales'], base['pl']['branches']['new:0']['cost_of_sales'])
        self.assertEqual(r['pl']['branches']['new:0']['cost_of_sales'][0], '45000.00')
        self.assertEqual(r['pl']['branches']['7']['cost_of_sales'][0], '85000.00')

    def test_expenses_shift_scales_both_expense_lines(self):
        inputs = self.flat()
        inputs['base_pl']['7']['other_revenue'] = ['500.00'] * 12
        t = self.run_shifted(inputs, expenses_pct=5)['pl']['total']
        self.assertEqual(t['general_expenses'][0], '10500.00')
        self.assertEqual(t['selling_expenses'][0], '1050.00')
        self.assertEqual(t['other_revenue'][0], '500.00')

    def test_days_shift(self):
        def inputs(days):
            return bs_inputs(assumptions=[assumption('sales_growth_pct', 10), assumption('receivable_days', days)])
        shifted = self.run_shifted(inputs(30), receivable_days=10)
        entered = plan_engine.run(inputs(40))
        self.assertEqual(shifted['balance']['receivables'], entered['balance']['receivables'])
        self.assertEqual(shifted['ratios'][0]['receivable_days'], '40.0')

    def test_days_shift_never_unlocks_a_locked_balance_sheet(self):
        r = self.run_shifted(bs_inputs(days=False), stock_days=10, receivable_days=10, supplier_days=10)
        self.assertEqual(r['locked'], ['days_missing'])
        self.assertIsNone(r['balance'])

    def test_rate_shift_adds_interest_on_the_opening_balance(self):
        fac = term_facility(opening_balance='1200000.00', revolving=True, rows=monthly_rows(2027, 1, 12, '0.00', '500.00'),
                            covenants=covs())
        inputs = bs_inputs(facilities=[fac], register_debt={'short': '1200000.00', 'long': '0.00'},
                           opening_over={'short_term_debt': '1200000.00', 'cash': '1250000.00'})
        base = plan_engine.run(inputs)
        r = self.run_shifted(inputs, rate_pct=2)
        for was, now in zip(base['pl']['total']['financing_expenses'], r['pl']['total']['financing_expenses']):
            self.assertEqual(Decimal(now) - Decimal(was), Decimal('2000.00'))
        self.assertEqual(r['cash_flow']['repayments'], base['cash_flow']['repayments'])
        self.assertEqual(r['balance']['short_term_debt'], base['balance']['short_term_debt'])
        self.assertEqual(r['ratios'][11]['interest_ttm'], str(Decimal('12') * Decimal('2500.00')))
        self.assertEqual(len(r['shift_notes']), 1)
        self.assertEqual(base['shift_notes'], [])

    def test_rate_shift_never_makes_interest_negative(self):
        fac = term_facility(opening_balance='1200000.00', revolving=True, rows=monthly_rows(2027, 1, 12, '0.00', '500.00'),
                            covenants=covs())
        inputs = bs_inputs(facilities=[fac], register_debt={'short': '1200000.00', 'long': '0.00'},
                           opening_over={'short_term_debt': '1200000.00', 'cash': '1250000.00'})
        r = self.run_shifted(inputs, rate_pct=-2)
        self.assertEqual(r['pl']['total']['financing_expenses'], ['0.00'] * 12)

    def test_inflation_shift_moves_default_expenses_from_the_second_year(self):
        # P4: a default expense line grows by the year's inflation assumption (default 0), from the same month a
        # year earlier. +5 on the default: year one = 10,000 × 1.05, year two = the STORED year one × 1.05.
        r = self.run_shifted(self.flat(horizon=24), inflation_pct=5)
        general = r['pl']['total']['general_expenses']
        self.assertEqual(general[:12], ['10500.00'] * 12)
        self.assertEqual(general[12:], ['11025.00'] * 12)

    def test_clamps(self):
        r = self.run_shifted(self.flat(assumptions=[assumption('gross_margin_pct', 25)]), gross_margin_pct=90)
        self.assertEqual(r['pl']['total']['cost_of_sales'][0], '0.00')
        self.assertEqual(len(r['shift_notes']), 1)
        self.assertIn('هامش الربح الإجمالي', r['shift_notes'][0])
        self.assertNotIn('gross_margin_pct', r['shift_notes'][0])
        inputs = bs_inputs(assumptions=[assumption('sales_growth_pct', 10), assumption('receivable_days', 30)])
        r = self.run_shifted(inputs, receivable_days=-100)
        self.assertEqual(r['balance']['receivables'], ['0.00'] * 12)
        self.assertEqual(len(r['shift_notes']), 1)
        self.assertIn('أيام التحصيل', r['shift_notes'][0])
        self.assertNotIn('receivable_days', r['shift_notes'][0])
        r = self.run_shifted(self.flat(), sales_growth_pct=-500)
        self.assertEqual(r['pl']['total']['net_sales'], ['0.00'] * 12)
        self.assertEqual(len(r['shift_notes']), 1)
        self.assertIn('نمو المبيعات', r['shift_notes'][0])
        self.assertNotIn('sales_growth_pct', r['shift_notes'][0])

    def test_shift_cannot_pull_an_out_of_range_margin_onto_the_bound(self):
        # a unit already at -3 % margin: a -1 shift gives -4 % (worse), never 0 %; no clamp note
        r = self.run_shifted(self.flat(assumptions=[assumption('gross_margin_pct', -3)]), gross_margin_pct=-1)
        self.assertEqual(r['pl']['total']['cost_of_sales'][0], '104000.00')
        self.assertEqual(r['shift_notes'], [])
        # above 100 %: +1 gives 106 %, never 100 %
        r = self.run_shifted(self.flat(assumptions=[assumption('gross_margin_pct', 105)]), gross_margin_pct=1)
        self.assertEqual(r['pl']['total']['cost_of_sales'][0], '-6000.00')
        self.assertEqual(r['shift_notes'], [])
        # a shift that brings it back inside and then crosses the far bound is still clamped, with a note
        r = self.run_shifted(self.flat(assumptions=[assumption('gross_margin_pct', -3)]), gross_margin_pct=200)
        self.assertEqual(r['pl']['total']['cost_of_sales'][0], '0.00')
        self.assertEqual(len(r['shift_notes']), 1)

    def test_shift_cannot_pull_negative_days_up_to_zero(self):
        inputs = bs_inputs(assumptions=[assumption('sales_growth_pct', 10), assumption('receivable_days', -5)])
        base = plan_engine.run(inputs)
        r = self.run_shifted(inputs, receivable_days=-10)
        self.assertEqual(r['shift_notes'], [])
        self.assertLess(Decimal(r['balance']['receivables'][0]), Decimal(base['balance']['receivables'][0]))

    def test_empty_shifts_change_nothing(self):
        inputs = bs_inputs()
        self.assertEqual(plan_engine.run(inputs), plan_engine.run({**inputs, 'shifts': {}}))
        self.assertEqual(plan_engine.run(inputs)['shift_notes'], [])

    def test_unknown_shift_key_raises_engine_error(self):
        with self.assertRaises(plan_engine.EngineError) as ctx:
            plan_engine.run({**base_inputs(), 'shifts': {'made_up_pct': '1'}})
        self.assertIn('made_up_pct', str(ctx.exception))
