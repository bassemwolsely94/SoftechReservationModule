"""Owner BI S3b — the pure stress module (SimpleTestCase, dict fixtures, no database)."""
import copy
import time
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase

from apps.bi import plan_engine, plan_stress
from apps.tests.test_bi_plan_engine import (assumption, base_inputs, bs_inputs, covs, drawings_inputs, monthly_rows,
                                            term_facility)

SEED = {'low': {'sales_growth_pct': '-5', 'gross_margin_pct': '-1', 'inflation_pct': '5', 'expenses_pct': '5',
                'receivable_days': '10', 'rate_pct': '2'},
        'high': {'sales_growth_pct': '5', 'gross_margin_pct': '1', 'rate_pct': '-2'}}


def flat(**over):
    inputs = drawings_inputs()
    inputs['base_pl']['7']['selling_expenses'] = ['1000.00'] * 12
    inputs.update(over)
    return inputs


def breach_inputs():
    def revolving(code, limit, covenants, interest='0.00'):
        f = term_facility(code, opening_balance='0.00', revolving=True, limit=limit, covenants=covenants,
                          rows=monthly_rows(2027, 1, 24, '0.00', interest))
        f['planned'] = False
        return f
    probe = plan_engine.run(bs_inputs(facilities=[revolving('A', '1000000.00', covs(dscr='1.50'))]))
    interest = (Decimal(probe['ratios'][11]['ebitda_ttm']) / Decimal('1.40') / 12).quantize(Decimal('0.01'))
    return bs_inputs(facilities=[revolving('A', '1000000.00', covs(dscr='1.50'), str(interest)),
                                 revolving('B', '1000000.00', covs(dscr='1.25'))])


class PlanStressTests(SimpleTestCase):
    def test_steps_come_from_plan_shifts(self):
        self.assertEqual(plan_stress.STEPS['rate_pct'], Decimal('2'))
        self.assertEqual(set(plan_stress.STEPS), set(plan_engine.SHIFT_KEYS))

    def test_apply_does_not_mutate_and_drops_zeros(self):
        inputs = flat()
        before = copy.deepcopy(inputs)
        out = plan_stress.apply(inputs, {'sales_growth_pct': '-5', 'rate_pct': '0', 'stock_days': Decimal('0.00')})
        self.assertEqual(inputs, before)
        self.assertEqual(out['shifts'], {'sales_growth_pct': '-5'})
        self.assertIsNot(out, inputs)

    def test_metrics_on_a_known_run(self):
        m = plan_stress.metrics(plan_engine.run(flat()))
        self.assertEqual(m['net_profit'], '130200.00')
        r = plan_engine.run(flat())
        self.assertEqual(m['closing_cash'], r['cash_flow']['cash_close'][-1])
        self.assertEqual(m['min_cash']['month'], r['months'][0])          # cash only grows: the first month is lowest
        self.assertEqual(m['min_cash']['value'], r['cash_flow']['cash_close'][0])
        self.assertIsNone(m['min_dscr'])

    def test_metrics_no_cover_month_is_the_first_month_with_ebitda_at_or_below_zero(self):
        self.assertIsNone(plan_stress.metrics(plan_engine.run(flat()))['no_cover_month'])
        losing = flat()
        losing['base_pl']['7']['cost_of_sales'] = ['150000.00'] * 12
        r = plan_engine.run(losing)
        self.assertLessEqual(Decimal(r['ratios'][11]['ebitda_ttm']), 0)
        self.assertEqual(plan_stress.metrics(r)['no_cover_month'], list(r['months'][11]))
        self.assertIsNone(plan_stress.metrics(plan_engine.run(bs_inputs(days=False)))['no_cover_month'])

    def test_metrics_min_dscr_first_occurrence(self):
        r = plan_engine.run(breach_inputs())
        m = plan_stress.metrics(r)
        values = [(Decimal(x['dscr']['value']), mo) for x, mo in zip(r['ratios'], r['months']) if x['dscr']['value']]
        low = min(v for v, _ in values)
        self.assertEqual(m['min_dscr']['value'], str(low))
        self.assertEqual(m['min_dscr']['month'], next(list(mo) for v, mo in values if v == low))

    def test_breaks_first_negative_cash_month(self):
        r = plan_engine.run(drawings_inputs(assumption('owner_drawings', 50000, month=4)))
        cash = [Decimal(v) for v in r['cash_flow']['cash_close']]
        self.assertTrue(cash[2] >= 0 > cash[3])
        self.assertEqual(plan_stress.breaks(r)['cash'], r['months'][3])
        self.assertIsNone(plan_stress.breaks(plan_engine.run(flat()))['cash'])

    def test_breaks_first_covenant(self):
        b = plan_stress.breaks(plan_engine.run(breach_inputs()))
        self.assertTrue(b['covenants_checked'])
        self.assertEqual(b['covenant']['month'], [2027, 12])
        self.assertEqual((b['covenant']['facility'], b['covenant']['ratio'], b['covenant']['limit']),
                         ('A', 'dscr', '1.50'))
        self.assertIsNone(b['cash'])

    def test_breaks_on_engine_one_results(self):
        r = plan_engine.run(flat())
        r.pop('covenants_checked')
        for m in r['ratios']:
            m.pop('breaches')
        self.assertEqual(plan_stress.breaks(r)['covenant'], None)
        self.assertIs(plan_stress.breaks(r)['covenants_checked'], False)

    def test_scenarios_order_and_base_equals_plain_run(self):
        inputs = bs_inputs()
        out = plan_stress.scenarios(inputs, SEED)
        self.assertEqual([s['scenario'] for s in out], ['low', 'base', 'high'])
        self.assertEqual(out[1]['metrics'], plan_stress.metrics(plan_engine.run(inputs)))
        self.assertEqual(out[1]['shifts'], {})
        self.assertEqual(out[0]['shifts']['sales_growth_pct'], '-5')
        low, base, high = (Decimal(s['metrics']['net_profit']) for s in out)
        self.assertTrue(low < base < high)
        for s in out:
            self.assertEqual(set(s), {'scenario', 'shifts', 'metrics', 'breaks', 'years', 'notes'})
        self.assertEqual(out[1]['years'], plan_engine.run(inputs)['years'])

    def test_scenario_notes_are_the_runs_shift_notes(self):
        out = plan_stress.scenarios(flat(), {'low': {'sales_growth_pct': '-500'}, 'high': {}})
        self.assertEqual(len(out[0]['notes']), 1)
        self.assertEqual(out[1]['notes'], [])

    def test_sweep_ranks_by_swing(self):
        s = plan_stress.sweep(flat(), 'net_profit')
        self.assertEqual(s['base'], '130200.00')
        keys = [r['key'] for r in s['rows']]
        self.assertEqual(len(keys), 8)
        self.assertLess(keys.index('gross_margin_pct'), keys.index('stock_days'))
        swings = [Decimal(r['swing']) for r in s['rows']]
        self.assertEqual(swings, sorted(swings, reverse=True))
        margin = s['rows'][keys.index('gross_margin_pct')]
        self.assertEqual((margin['step'], margin['down'], margin['up']), ('1', '120900.00', '139500.00'))
        self.assertEqual(margin['swing'], '9300.00')      # 12,000 before tax, 9,300 after
        for r in s['rows']:
            self.assertTrue({'key', 'step', 'down', 'up', 'swing'} <= set(r))

    def test_sweep_missing_values_swing_zero(self):
        s = plan_stress.sweep(flat(), 'min_dscr')
        self.assertIsNone(s['base'])
        self.assertTrue(all(r['down'] is None and r['up'] is None and r['swing'] == '0.00' for r in s['rows']))

    def test_grid_centre_is_base_and_corners_are_ordered(self):
        inputs = flat()
        g = plan_stress.grid(inputs, 'sales_growth_pct', 'gross_margin_pct', 'net_profit')
        self.assertEqual(g['x']['values'], ['-10', '-5', '0', '5', '10'])
        self.assertEqual(g['y']['values'], ['-2', '-1', '0', '1', '2'])
        self.assertEqual(len(g['cells']), 5)
        self.assertTrue(all(len(row) == 5 for row in g['cells']))
        self.assertEqual(g['cells'][2][2], plan_stress.metrics(plan_engine.run(inputs))['net_profit'])
        self.assertLess(Decimal(g['cells'][0][0]), Decimal(g['cells'][4][4]))
        # cells[i][j]: y value i, x value j
        self.assertLess(Decimal(g['cells'][0][2]), Decimal(g['cells'][4][2]))

    def test_grid_same_key_twice_refused(self):
        with self.assertRaises(plan_stress.StressError):
            plan_stress.grid(flat(), 'rate_pct', 'rate_pct', 'net_profit')

    def test_unknown_key_or_metric_refused(self):
        with self.assertRaises(plan_stress.StressError):
            plan_stress.apply(flat(), {'made_up': '1'})
        with self.assertRaises(plan_stress.StressError):
            plan_stress.grid(flat(), 'made_up', 'rate_pct', 'net_profit')
        with self.assertRaises(plan_stress.StressError):
            plan_stress.sweep(flat(), 'made_up')
        with self.assertRaises(plan_stress.StressError):
            plan_stress.grid(flat(), 'rate_pct', 'stock_days', 'made_up')

    def test_engine_error_becomes_stress_error(self):
        with mock.patch.object(plan_engine, 'run', side_effect=plan_engine.EngineError('خطأ في المدخلات')):
            with self.assertRaises(plan_stress.StressError) as ctx:
                plan_stress.sweep(flat(), 'net_profit')
        self.assertEqual(str(ctx.exception), 'خطأ في المدخلات')

    def test_locked_results_offer_only_net_profit(self):
        locked = bs_inputs(days=False)
        r = plan_engine.run(locked)
        self.assertEqual(plan_stress.available_metrics(r), ['net_profit'])
        self.assertEqual(plan_stress.available_metrics(plan_engine.run(flat())), list(plan_stress.METRICS))
        m = plan_stress.metrics(r)
        self.assertEqual((m['closing_cash'], m['min_cash'], m['min_dscr']), (None, None, None))
        self.assertEqual(plan_stress.breaks(r)['cash'], None)
        self.assertEqual(len(plan_stress.sweep(locked, 'net_profit')['rows']), 8)
        with self.assertRaises(plan_stress.StressError):
            plan_stress.sweep(locked, 'min_cash')
        with self.assertRaises(plan_stress.StressError):
            plan_stress.grid(locked, 'rate_pct', 'stock_days', 'min_cash')

    def test_grid_timing_72_months_30_branches(self):
        inputs = bs_inputs(horizon=72)
        base = inputs['base_pl']['7']
        for n in range(8, 38):
            inputs['base_pl'][str(n)] = copy.deepcopy(base)
        start = time.perf_counter()
        g = plan_stress.grid(inputs, 'sales_growth_pct', 'gross_margin_pct', 'net_profit')
        print(f'\ngrid 72 months x 30 branches: {time.perf_counter() - start:.2f} s')
        self.assertEqual(len(g['cells']), 5)
        self.assertTrue(all(c is not None for row in g['cells'] for c in row))
