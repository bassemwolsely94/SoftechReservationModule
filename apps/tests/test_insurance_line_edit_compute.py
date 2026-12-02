"""Pure-compute tests for the SOFTECH line-edit engine (no DB, no SOFTECH)."""
from decimal import Decimal
from django.test import SimpleTestCase

from apps.insurance.line_edit_service import compute_line_edit
from apps.insurance.reprice_service import RepriceError


def _line(code, qty, price, flag=1, cd='17', vat='0', bonus='0', total=None):
    from apps.insurance.reprice import recompute_line
    rc = recompute_line(new_price=price, transqty=qty, custdiscp=cd, vat_rate=vat)
    ln = {'itemcode': code, 'newcostprice': Decimal('5'), 'bonusqty': Decimal(bonus),
          'dblitemflag': flag}
    ln.update(rc)
    if total is not None:
        ln['transprice_total'] = Decimal(total)
    return ln


def _header(lines):
    return {'docvalue': sum(l['transprice_total'] for l in lines),
            'docvalue1': sum(l['itemsaleprice'] * l['transqty'] for l in lines),
            'docvalue2': Decimal('9'),
            'docvalue3': sum(l['itemsalestax'] * l['transqty'] for l in lines),
            'cust_branch_code': 'C1', 'trans_time': None}


MASTER = {
    'B': {'name': 'Item B', 'packing': Decimal('1'), 'vat_rate': Decimal('0'), 'cost': Decimal('7')},
    'C': {'name': 'Item C', 'packing': Decimal('1'), 'vat_rate': Decimal('14'), 'cost': Decimal('3')},
}


class LineEditComputeTests(SimpleTestCase):
    def setUp(self):
        self.lines = [_line('A', 2, '100'), _line('X', 1, '50')]
        self.header = _header(self.lines)

    def test_compute_replace_sets_item_and_refoots(self):
        ops = [{'op': 'replace', 'from': 'A', 'to': 'B', 'qty': '2', 'price': '120'}]
        nl, h, diffs, net = compute_line_edit(self.lines, self.header, ops, MASTER)
        b = [l for l in nl if l['itemcode'] == 'B'][0]
        self.assertEqual(b['itemsaleprice'], Decimal('120.00'))
        self.assertEqual(b['newcostprice'], Decimal('7'))
        self.assertEqual(b['transprice_total'], Decimal('199.20'))   # 120*.83*2
        self.assertEqual(net, Decimal('199.20') - Decimal('166.00'))
        self.assertEqual(h['docvalue'], self.header['docvalue'] + net)
        self.assertEqual(h['docvalue1'], self.header['docvalue1'] + Decimal('40'))
        self.assertEqual(len(diffs), 1)

    def test_compute_omit_drops_line_and_refoots(self):
        ops = [{'op': 'omit', 'itemcode': 'X', 'dblitemflag': 1}]
        nl, h, _d, net = compute_line_edit(self.lines, self.header, ops, MASTER)
        self.assertEqual([l['itemcode'] for l in nl], ['A'])
        self.assertEqual(net, Decimal('-41.50'))
        self.assertEqual(h['docvalue'], self.header['docvalue'] - Decimal('41.50'))
        self.assertEqual(h['docvalue1'], self.header['docvalue1'] - Decimal('50'))

    def test_compute_add_appends_line_and_refoots(self):
        ops = [{'op': 'add', 'itemcode': 'C', 'qty': '1', 'price': '114'}]
        nl, h, _d, net = compute_line_edit(self.lines, self.header, ops, MASTER)
        c = nl[-1]
        self.assertEqual(c['itemcode'], 'C')
        self.assertEqual(c['dblitemflag'], 1)
        self.assertEqual(c['custdiscp'], Decimal('17'))     # from sibling template
        self.assertEqual(c['additionaldiscp'], Decimal('14'))
        self.assertEqual(c['newcostprice'], Decimal('3'))
        self.assertEqual(net, c['transprice_total'])
        self.assertEqual(h['docvalue3'], self.header['docvalue3'] + c['itemsalestax'])
        self.assertEqual(len(nl), 3)

    def test_compute_qty_change_scales_net(self):
        ops = [{'op': 'replace', 'from': 'A', 'to': 'A', 'qty': '4', 'price': '100'}]
        nl, h, _d, net = compute_line_edit(self.lines, self.header, ops, MASTER)
        self.assertEqual(net, Decimal('166.00'))
        self.assertEqual(h['docvalue'], self.header['docvalue'] + Decimal('166.00'))

    def test_compute_refuses_quirk_line(self):
        lines = [_line('A', 2, '100', total='150.00'), _line('X', 1, '50')]
        ops = [{'op': 'omit', 'itemcode': 'A', 'dblitemflag': 1}]
        with self.assertRaises(RepriceError):
            compute_line_edit(lines, _header(lines), ops, MASTER)

    def test_compute_refuses_indistinguishable_duplicate(self):
        lines = [_line('A', 1, '100'), _line('A', 1, '100')]
        ops = [{'op': 'omit', 'itemcode': 'A', 'dblitemflag': 1}]
        with self.assertRaises(RepriceError):
            compute_line_edit(lines, _header(lines), ops, MASTER)

    def test_compute_does_not_mutate_inputs(self):
        before = [dict(l) for l in self.lines]
        compute_line_edit(self.lines, self.header,
                          [{'op': 'omit', 'itemcode': 'X', 'dblitemflag': 1}], MASTER)
        self.assertEqual(self.lines, before)

    def test_compute_replace_changes_vat_refoots_docvalue3(self):
        ops = [{'op': 'replace', 'from': 'A', 'to': 'C', 'qty': '2', 'price': '114'}]
        nl, h, _d, net = compute_line_edit(self.lines, self.header, ops, MASTER)
        c = [l for l in nl if l['itemcode'] == 'C'][0]
        self.assertEqual(c['additionaldiscp'], Decimal('14'))
        self.assertGreater(c['itemsalestax'], 0)
        self.assertEqual(h['docvalue3'],
                         self.header['docvalue3'] + c['itemsalestax'] * 2 - Decimal('0'))

    def test_compute_add_existing_item_gets_fresh_flag(self):
        ops = [{'op': 'add', 'itemcode': 'A', 'qty': '1', 'price': '100'}]
        MASTER_A = dict(MASTER, A={'name': 'A', 'packing': Decimal('1'),
                                   'vat_rate': Decimal('0'), 'cost': Decimal('5')})
        nl, _h, _d, _n = compute_line_edit(self.lines, self.header, ops, MASTER_A)
        self.assertEqual(nl[-1]['itemcode'], 'A')
        self.assertEqual(nl[-1]['dblitemflag'], 2)
