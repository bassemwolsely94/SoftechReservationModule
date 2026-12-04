"""
S0 task 3 — the doc-125 row builder reproduces a native SOFTECH 125 (apps/transfers/writer_125.py).
Golden: native 125 #26122 @150 → 170 (apps/tests/fixtures/softech_125_native.json, doc 42).
Pure: no connection, no database.
"""
import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from django.test import SimpleTestCase

from apps.transfers import writer_125 as W

FIXTURE = json.loads((Path(__file__).parent / 'fixtures' / 'softech_125_native.json').read_text(encoding='utf-8'))


def _norm(v):
    """Compare like with like: numbers to 5 decimals, dates to their day, '' and None kept apart."""
    if v is None or isinstance(v, bool):
        return v
    if isinstance(v, (int, float, Decimal)):
        return Decimal(str(v)).quantize(Decimal('0.00001'))
    if isinstance(v, (date, datetime)):
        return v.isoformat()[:10]
    s = str(v)
    if len(s) >= 10 and s[4] == '-' and s[7] == '-':              # ISO date / datetime text
        return s[:10]
    try:
        return Decimal(s).quantize(Decimal('0.00001'))
    except Exception:
        return s


def _plan_from_fixture():
    inp = FIXTURE['inputs']
    lines = []
    for ln in sorted(inp['lines'], key=lambda x: x['dblitemflag']):    # native line order = dblitemflag
        it, st = inp['items'][ln['itemcode']], inp['stock_before'][ln['itemcode']]
        lines.append(W.Doc125Line(
            itemcode=ln['itemcode'], qty=Decimal(ln['transqty']), unit='pack', packqty=it['packqty'],
            expiry=date.fromisoformat(ln['expiry']), stock_before=Decimal(st['nowqty']),
            cost=Decimal(st['nowcostprice']), saleprice=Decimal(it['itemsaleprice']), saletax=Decimal('0'),
            listcost=Decimal(it['itemcostprice'])))
    return W.Doc125Plan(branchcode=inp['branchcode'], storecode=inp['storecode'],
                        to_branchcode=inp['to_branchcode'], to_storecode=inp['to_storecode'],
                        usercode=inp['usercode'], lines=lines)


class GoldenTests(SimpleTestCase):
    def test_build_rows_reproduces_native_document(self):
        rows = W.build_rows(_plan_from_fixture(), docnumber=26122)
        native = {'stktransm': [FIXTURE['header']],
                  'stktrans': sorted(FIXTURE['lines'], key=lambda x: x['dblitemflag'])}
        self.assertEqual(list(rows), ['stktransm', 'stktrans'])          # header first
        for table, want_rows in native.items():
            self.assertEqual(len(rows[table]), len(want_rows), table)
            for got, want in zip(rows[table], want_rows):
                for col, val in want.items():
                    if col in W.ALLOCATED_OR_TIME:
                        continue
                    self.assertIn(col, got, f'{table}.{col} missing')
                    self.assertEqual(_norm(got[col]), _norm(val), f'{table}.{col}: {got[col]!r} vs native {val!r}')

    def test_docnumber_is_the_given_one(self):
        rows = W.build_rows(_plan_from_fixture(), docnumber=26162)
        self.assertEqual({r['docnumber'] for r in rows['stktransm'] + rows['stktrans']}, {26162})


class RuleTests(SimpleTestCase):
    def _line(self, **kw):
        base = dict(itemcode='93933', qty=Decimal('1'), unit='pack', packqty=3, expiry=date(2029, 5, 5),
                    stock_before=Decimal('20.66668'), cost=Decimal('55.6765'), saleprice=Decimal('81'),
                    saletax=Decimal('0'), listcost=Decimal('60.75'))
        base.update(kw)
        return W.Doc125Line(**base)

    def _plan(self, *lines, store='150'):
        return W.Doc125Plan(branchcode='150', storecode=store, to_branchcode='170', to_storecode='170',
                            usercode='9999', lines=list(lines))

    def test_transqty_strips_round_half_up(self):
        self.assertEqual(W.transqty(self._line(qty=Decimal('1'), unit='strip')), Decimal('0.33333'))
        self.assertEqual(W.transqty(self._line(qty=Decimal('2'), unit='strip')), Decimal('0.66667'))
        self.assertEqual(W.transqty(self._line(qty=Decimal('2'), unit='pack')), Decimal('2'))

    def test_strip_line_lowers_the_running_balance_by_the_pack_fraction(self):
        rows = W.build_rows(self._plan(self._line(qty=Decimal('1'), unit='strip')), docnumber=1)
        self.assertEqual(_norm(rows['stktrans'][0]['newqty']), _norm('20.33335'))

    def test_multi_lot_item_gives_one_line_per_lot_with_a_running_balance(self):
        rows = W.build_rows(self._plan(self._line(qty=Decimal('2'), expiry=date(2029, 5, 5)),
                                       self._line(qty=Decimal('1'), expiry=date(2029, 10, 10))), docnumber=1)
        lines = rows['stktrans']
        self.assertEqual([l['dblitemflag'] for l in lines], [1, 2])
        self.assertEqual([_norm(l['itemexpirydate']) for l in lines], ['2029-05-05', '2029-10-10'])
        self.assertEqual([_norm(l['newqty']) for l in lines], [_norm('18.66668'), _norm('17.66668')])

    def test_build_rows_refuses_store_110(self):
        with self.assertRaises(ValueError):
            W.build_rows(self._plan(self._line(), store='110'), docnumber=1)

    def test_build_rows_refuses_qty_zero_or_negative(self):
        for q in (Decimal('0'), Decimal('-1')):
            with self.assertRaises(ValueError):
                W.build_rows(self._plan(self._line(qty=q)), docnumber=1)

    def test_strips_refused_when_the_item_has_no_strips(self):
        with self.assertRaises(ValueError):
            W.build_rows(self._plan(self._line(unit='strip', packqty=1)), docnumber=1)

    def test_more_than_stock_is_refused(self):
        with self.assertRaises(ValueError):
            W.build_rows(self._plan(self._line(qty=Decimal('21'))), docnumber=1)

    def test_same_branch_is_refused(self):
        plan = self._plan(self._line())
        plan.to_branchcode = '150'
        with self.assertRaises(ValueError):
            W.build_rows(plan, docnumber=1)


class ReferenceStampTests(SimpleTestCase):
    def test_vf2_stamp_on_header_only(self):
        plan = _plan_from_fixture()
        plan.reference = 'TR42'
        rows = W.build_rows(plan, docnumber=26200)
        self.assertEqual(rows['stktransm'][0]['vf2'], 'TR42')
        self.assertTrue(all(r['vf2'] is None for r in rows['stktrans']))

    def test_no_reference_leaves_vf2_none(self):
        self.assertIsNone(W.build_rows(_plan_from_fixture(), docnumber=1)['stktransm'][0]['vf2'])

    def test_reference_rejected(self):
        for bad in ('X;drop', 'TR' + '1' * 14, 'tr5', 'TR'):
            plan = _plan_from_fixture()
            plan.reference = bad
            with self.assertRaises(ValueError, msg=bad):
                W.build_rows(plan, docnumber=1)
