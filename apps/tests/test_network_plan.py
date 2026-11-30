"""The network engine (apps/purchasing/network_plan.py): every live branch's need, one allocation.
Pure: no database (the HQ code is patched, labels are never read)."""
import json
from unittest import mock

from django.test import SimpleTestCase

from apps.purchasing.network_plan import ROLES, ROLE_LABELS, plan_network

_HQ = mock.patch('apps.purchasing.isr_fulfillment._hq', new=lambda: '100')

_RATES = {'130': 14.5, '140': 19.09, '150': 13.49, '160': 37.72, '170': 14.47}


def _isr(num, branch, date, qty, code='CAT'):
    return {'isr': num, 'branch': branch, 'for_branch': '100', 'date': date, 'approved': 1,
            'value': 0.0, 'user': '11',
            'lines': [{'code': code, 'qty': qty, 'nowqty_at_request': 0, 'cost': 55.9, 'price': 86}]}


def _cataflam():
    """One item (CAT), branches 130-170, HQ 20, one ISR from 170 for 10."""
    return {
        'isr_numbers': ['1'], 'isrs': [_isr('1', '170', '2026-11-01', 10.0)],
        'branches': ['130', '140', '150', '160', '170'],
        'branch_names': {},
        'stock': {'130': {'CAT': 4.5}, '140': {'CAT': 5.0}, '150': {'CAT': 8.0}, '160': {'CAT': 14.0},
                  '170': {'CAT': 5.0}, '100': {'CAT': 20.0}},
        'eng': {f'CAT|{b}': [r, 0.0] for b, r in _RATES.items()},
        'names': {'CAT': 'CATAFLAM'}, 'down': [], 'run_id': 1, 'taken_at': '2026-11-29T10:00:00',
    }


def _plan(snap, d, t, basis):
    with _HQ:
        return plan_network(snap, d, t, basis)['items'][0]


class RolesTests(SimpleTestCase):
    def test_vocabulary(self):
        self.assertEqual(ROLES, ('requester', 'needy', 'donor', 'none', 'excluded'))
        self.assertEqual(ROLE_LABELS['requester'], 'طالب')
        self.assertEqual(ROLE_LABELS['excluded'], 'رصيد غير متاح — مستبعد')


class NetworkPlanTests(SimpleTestCase):
    def test_cataflam_target_0_8(self):
        p = _plan(_cataflam(), 1.25, 0.8, 'recommended')
        r = p['rows']
        self.assertEqual({b: r[b]['role'] for b in r},
                         {'130': 'needy', '140': 'needy', '150': 'needy', '160': 'needy', '170': 'requester'})
        self.assertEqual({b: r[b]['need'] for b in r}, {'130': 8, '140': 11, '150': 3, '160': 17, '170': 7})
        self.assertEqual(p['order'], ['170', '140', '130', '160', '150'])
        self.assertEqual((r['170']['from_hq'], r['140']['from_hq'], r['130']['from_hq']), (7, 11, 2))
        self.assertEqual((r['130']['shortage'], r['160']['shortage'], r['150']['shortage']), (6, 17, 3))
        self.assertEqual((p['shortage'], p['from_hq'], p['hq_left'], p['need_unrequested'], p['planned']),
                         (26, 20, 0, 39, 7))
        self.assertEqual([r[b]['priority'] for b in p['order']], [1, 2, 3, 4, 5])
        json.dumps(p)                                             # JSON-safe (Task 2 sends it)

    def test_cataflam_target_1_25(self):
        p = _plan(_cataflam(), 1.25, 1.25, 'recommended')
        self.assertEqual(p['rows']['170']['plan'], 14)
        self.assertEqual(p['shortage'], 70)

    def test_totals(self):
        with _HQ:
            res = plan_network(_cataflam(), 1.25, 0.8, 'recommended')
        t = res['totals']
        self.assertEqual((t['requested'], t['planned'], t['need_unrequested'], t['shortage'], t['from_hq'],
                          t['items'], t['needy_rows'], t['excluded_rows']), (10, 7, 39, 26, 20, 1, 4, 0))
        self.assertEqual(t['value_shortage'], round(55.9 * 26, 2))
        self.assertEqual(res['branches'], ['130', '140', '150', '160', '170'])

    def test_requester_with_excess_never_gives(self):
        s = _cataflam()
        s['stock']['170']['CAT'] = 100.0
        p = _plan(s, 1.25, 0.8, 'requested')
        r = p['rows']['170']
        self.assertEqual((r['role'], r['excess'], r['give_requesters'], r['give_needy']), ('requester', 0, 0, 0))
        self.assertEqual((p['pool'], p['from_branches']), (0, 0))

    def test_donor_split_requesters_first_then_needy(self):
        s = _cataflam()
        s['stock']['150']['CAT'] = 60.0
        s['stock']['100']['CAT'] = 0.0
        p = _plan(s, 1.0, 0.8, 'requested')
        r = p['rows']
        self.assertEqual((r['150']['role'], r['150']['excess']), ('donor', 46))
        self.assertEqual((r['150']['give_requesters'], r['150']['give_needy']), (10, 36))
        self.assertEqual(r['170']['from_donors'], {'150': 10})
        self.assertEqual((r['140']['from_donors'], r['130']['from_donors'], r['160']['from_donors']),
                         ({'150': 11}, {'150': 8}, {'150': 17}))
        self.assertEqual((p['pool'], p['from_branches'], p['shortage']), (46, 46, 0))
        self.assertEqual(p['donors'], ['150'])

    def test_donors_hand_over_most_excess_first(self):
        s = _cataflam()
        s['stock']['150']['CAT'] = 30.0        # excess int(30 - 13.5) = 16
        s['stock']['160']['CAT'] = 100.0       # excess int(100 - 37.7) = 62
        s['stock']['100']['CAT'] = 0.0
        p = _plan(s, 1.0, 0.8, 'requested')
        r = p['rows']
        self.assertEqual((r['160']['excess'], r['150']['excess']), (62, 16))
        self.assertEqual(r['170']['from_donors'], {'160': 10})
        self.assertEqual((r['160']['give_requesters'], r['160']['give_needy']), (10, 19))   # 130 8 + 140 11
        self.assertEqual((r['150']['give_requesters'], r['150']['give_needy']), (0, 0))

    def test_d_below_t_branch_between_is_needy_not_donor(self):
        s = _cataflam()
        s['stock']['130']['CAT'] = 10.15       # cover 0.7: between D=0.5 and T=1
        s['stock']['100']['CAT'] = 0.0
        p = _plan(s, 0.5, 1.0, 'requested')
        r = p['rows']['130']
        self.assertEqual((r['role'], r['excess'], r['need']), ('needy', 0, 5))
        self.assertGreater(r['ceiling'], 0)
        self.assertEqual((r['give_requesters'], r['give_needy']), (0, 0))
        self.assertEqual((p['pool'], p['rows']['170']['from_branches']), (0, 0))

    def test_no_sales_non_requester_gets_nothing(self):
        s = _cataflam()
        s['eng']['CAT|150'] = [0.0, 0.0]
        s['stock']['150']['CAT'] = 0.0
        p = _plan(s, 1.25, 0.8, 'recommended')
        r = p['rows']['150']
        self.assertEqual((r['role'], r['plan'], r['shortage'], r['from_hq'], r['cover']),
                         ('none', 0, 0, 0, None))
        self.assertNotIn('150', p['order'])
        self.assertEqual(p['shortage'], 23)    # 26 minus 150's 3
        # a no-sales branch that still holds stock is a donor (ceiling 0), never a receiver
        s['stock']['150']['CAT'] = 3.0
        r = _plan(s, 1.25, 0.8, 'recommended')['rows']['150']
        self.assertEqual((r['role'], r['excess'], r['plan']), ('donor', 3, 0))

    def test_no_sales_requester_keeps_network_rate_rule(self):
        s = _cataflam()
        s['eng']['CAT|170'] = [0.0, 0.0]
        r = _plan(s, 1.25, 0.8, 'recommended')['rows']['170']
        self.assertEqual((r['role'], r['no_sales_basis']), ('requester', 'network'))
        self.assertAlmostEqual(r['network_rate'], (14.5 + 19.09 + 13.49 + 37.72) / 4)
        self.assertEqual((r['recommended'], r['plan']), (10, 10))   # 0.8 x 21.2 - 5 = 12 -> capped by the ask

    def test_unread_branch_is_excluded_not_needy(self):
        s = _cataflam()
        del s['stock']['140']
        with _HQ:
            res = plan_network(s, 1.25, 0.8, 'recommended')
        p = res['items'][0]
        r = p['rows']['140']
        self.assertEqual((r['role'], r['plan'], r['stock']), ('excluded', 0, None))
        self.assertEqual(r['need'], 0)                  # an unread branch has no need at all
        self.assertEqual(p['excluded'], ['140'])
        self.assertNotIn('140', p['order'])
        self.assertEqual((p['need_unrequested'], p['shortage'], p['from_hq']), (28, 15, 20))
        self.assertEqual(res['totals']['excluded_rows'], 1)

    def test_present_branch_without_row_counts_as_zero_stock(self):
        s = _cataflam()
        s['stock']['140'] = {}                 # read fine, no stkbal row for the item
        r = _plan(s, 1.25, 0.8, 'recommended')['rows']['140']
        self.assertEqual((r['role'], r['stock'], r['need']), ('needy', None, 16))   # ceil(19.09 x 0.8)

    def test_two_isrs_same_branch_split_oldest_first(self):
        s = _cataflam()
        s['isrs'] = [_isr('B', '170', '2026-11-05', 6.0), _isr('A', '170', '2026-11-01', 4.0)]
        s['isr_numbers'] = ['B', 'A']
        s['stock']['100']['CAT'] = 5.0
        p = _plan(s, 1.25, 0.8, 'recommended')
        r = p['rows']['170']
        self.assertEqual((r['requested'], r['plan'], r['need'], p['planned']), (10, 7, 7, 7))
        self.assertEqual(r['isrs'], ['A', 'B'])
        self.assertEqual(r['isr_split']['A'], {'plan': 4, 'from_branches': 0, 'from_hq': 4, 'shortage': 0,
                                               'from_donors': {}})
        self.assertEqual(r['isr_split']['B'], {'plan': 3, 'from_branches': 0, 'from_hq': 1, 'shortage': 2,
                                               'from_donors': {}})

    def test_isr_split_walks_donors_then_hq_then_shortage(self):
        s = _cataflam()
        s['isrs'] = [_isr('A', '170', '2026-11-01', 4.0), _isr('B', '170', '2026-11-05', 6.0)]
        s['stock']['150']['CAT'] = 17.0         # excess int(17 - 13.5) = 3 at D=1
        s['stock']['100']['CAT'] = 2.0
        p = _plan(s, 1.0, 1.0, 'requested')     # plan 10 = 3 donor + 2 HQ + 5 short
        r = p['rows']['170']
        self.assertEqual((r['from_branches'], r['from_hq'], r['shortage']), (3, 2, 5))
        a, b = r['isr_split']['A'], r['isr_split']['B']
        self.assertEqual((a['plan'], a['from_donors'], a['from_hq'], a['shortage']), (4, {'150': 3}, 1, 0))
        self.assertEqual((b['plan'], b['from_donors'], b['from_hq'], b['shortage']), (6, {}, 1, 5))
        for k in ('plan', 'from_branches', 'from_hq', 'shortage'):
            self.assertEqual(a[k] + b[k], r[k])

    def test_hq_covers_all_hq_alone(self):
        s = _cataflam()
        s['stock']['100']['CAT'] = 500.0
        p = _plan(s, 1.25, 0.8, 'recommended')
        self.assertTrue(all(p['rows'][b]['hq_first'] for b in p['order']))
        self.assertEqual((p['shortage'], p['from_hq'], p['hq_left']), (0, 46, 454))
        self.assertTrue(p['full'])

    def test_two_requesters_lowest_cover_first(self):
        s = _cataflam()
        # 160 asked earlier but 170's cover is lower (0.346 vs 0.371): cover wins over date
        s['isrs'].append(_isr('2', '160', '2026-10-01', 5.0))
        p = _plan(s, 1.25, 0.8, 'requested')
        self.assertEqual(p['requesters'], ['170', '160'])
        self.assertEqual((p['rows']['170']['priority'], p['rows']['160']['priority']), (1, 2))
        self.assertEqual((p['requested'], p['planned'], p['n_branches']), (15, 15, 2))
        self.assertEqual(p['order'], ['170', '160', '140', '130', '150'])   # then needy, lowest cover first


    def test_pool_smaller_than_demand_requester_served_in_full_first(self):
        s = _cataflam()
        s['stock']['150']['CAT'] = 25.5        # excess int(25.5 - 13.49) = 12 at D=1
        s['stock']['100']['CAT'] = 0.0
        p = _plan(s, 1.0, 0.8, 'requested')    # requester 10 + needy 140 11 + 130 8 + 160 17 > pool 12
        r = p['rows']
        self.assertEqual((r['150']['role'], r['150']['excess']), ('donor', 12))
        self.assertEqual((r['170']['from_donors'], r['170']['shortage']), ({'150': 10}, 0))
        self.assertEqual((r['140']['from_donors'], r['140']['shortage']), ({'150': 2}, 9))
        self.assertEqual((r['130']['from_branches'], r['130']['shortage']), (0, 8))
        self.assertEqual((r['150']['give_requesters'], r['150']['give_needy']), (10, 2))
        self.assertEqual((p['pool'], p['from_branches']), (12, 12))

    def test_fractional_request_split_sums_to_the_branch_row(self):
        s = _cataflam()
        s['isrs'] = [_isr('A', '170', '2026-11-01', 2.5), _isr('B', '170', '2026-11-05', 4.0)]
        s['stock']['150']['CAT'] = 17.0        # excess 3
        s['stock']['100']['CAT'] = 0.0
        p = _plan(s, 1.0, 1.0, 'requested')
        r = p['rows']['170']
        self.assertEqual((r['plan'], r['from_branches'], r['shortage']), (6.5, 3, 3.5))
        a, b = r['isr_split']['A'], r['isr_split']['B']
        self.assertEqual((a['plan'], a['from_donors'], a['shortage']), (2.5, {'150': 2.5}, 0))
        self.assertEqual((b['plan'], b['from_donors'], b['shortage']), (4.0, {'150': 0.5}, 3.5))
        for k in ('plan', 'from_branches', 'from_hq', 'shortage'):
            self.assertAlmostEqual(a[k] + b[k], r[k], places=9)

    def test_requester_outside_the_live_list_is_planned(self):
        """Ruling Q1: a request from a branch outside snap['branches'] still gets a row and a plan;
        on an item it did not ask for it is excluded (its stock was never read)."""
        s = _cataflam()
        s['isrs'].append(_isr('9', '190', '2026-11-02', 4.0))
        s['isrs'].append(_isr('8', '170', '2026-11-01', 2.0, code='VOL'))
        s['eng']['VOL|170'] = [3.0, 0.0]
        s['names']['VOL'] = 'VOLTAREN'
        with _HQ:
            res = plan_network(s, 1.25, 0.8, 'requested')
        self.assertEqual(res['branches'], ['130', '140', '150', '160', '170', '190'])
        cat, vol = (next(it for it in res['items'] if it['code'] == c) for c in ('CAT', 'VOL'))
        r = cat['rows']['190']
        self.assertEqual((r['role'], r['plan'], r['stock']), ('requester', 4.0, None))
        self.assertIn('190', cat['requesters'])
        self.assertEqual((vol['rows']['190']['role'], vol['rows']['190']['plan']), ('excluded', 0))
        self.assertNotIn('190', vol['order'])
