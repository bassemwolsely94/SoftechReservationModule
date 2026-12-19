"""The bundled purchase / purchase-return capture specs (Stage 1 preparation)."""
import json
import os
from unittest import mock

from django.core.management.base import CommandError
from django.test import SimpleTestCase

from apps import softech_parallel
from apps.softech_parallel.capture import diff_snapshots, snapshot, translate_where

SPEC_DIR = os.path.join(os.path.dirname(softech_parallel.__file__), 'capture_specs')

# Primary keys from the recovered SOFTECH definitions (recovered/schema/schema_ddl.sql, 2026-12-16).
_DOC = ['branchcode', 'doccode', 'docnumber', 'docdate']
_LINE = _DOC + ['storecode', 'itemcode', 'dblitemflag']
PRIMARY_KEYS = {
    'stktransm': _DOC, 'stktrans': _LINE, 'r3stktransm': _DOC, 'r3stktrans': _LINE, 'temp_r_stk': _DOC,
    'stkbal': ['storecode', 'itemcode'], 'stkbalexpiry': ['storecode', 'itemcode', 'itemexpirydate'],
    'items': ['itemcode'], 'itemssuppliers': ['itemcode', 'suppcode'], 'personsdata': ['personcode'],
    'lastdocnumbers': ['branchcode'], 'accdocnumbers': ['acckey'],
    'acctrans': ['ver_branch_l1', 'accsno', 'acclineno', 'accitemcode'],
    'sacctrans': ['branchcode', 'accsno', 'acclineno', 'bybranchcode'],
    'costcenterstrans': ['ver_branchcode', 'ccsno'],
}
PARAMS = {
    'purchase': {'branch': '100', 'store': '100', 'supplier': '8800', 'item': ['5001', '5002'], 'since': '20270101'},
    'purchase_return': {'branch': '100', 'store': '100', 'supplier': '8800', 'item': '5001', 'since': '20270101',
                        'orig': '4500'},
}


def _spec(name):
    with open(os.path.join(SPEC_DIR, f'{name}.json'), encoding='utf-8') as f:
        return json.load(f)


class BundledSpecTests(SimpleTestCase):
    def test_every_table_is_keyed_by_its_real_primary_key(self):
        for name in PARAMS:
            with self.subTest(spec=name):
                self.assertEqual({t['name']: t['key'] for t in _spec(name)['tables']}, PRIMARY_KEYS)

    def test_all_other_tables_are_counted(self):
        for name in PARAMS:
            self.assertIs(_spec(name)['count_all_tables'], True)

    def test_filters_bind_every_value(self):
        for name, params in PARAMS.items():
            for t in _spec(name)['tables']:
                with self.subTest(spec=name, table=t['name']):
                    sql, args = translate_where(t.get('where') or '', params)
                    self.assertNotIn(':', sql)
                    self.assertEqual(sql.count('?'), len(args))

    def test_each_parameter_is_required(self):
        for name, params in PARAMS.items():
            for missing in params:
                given = {k: v for k, v in params.items() if k != missing}
                with self.subTest(spec=name, missing=missing), self.assertRaises(CommandError):
                    for t in _spec(name)['tables']:
                        translate_where(t.get('where') or '', given)

    def test_return_also_reads_the_original_purchase(self):
        for t in _spec('purchase_return')['tables']:
            if t['name'] in ('stktransm', 'stktrans'):
                self.assertIn(':orig', t['where'])

    def test_snapshot_only_selects(self):
        cur = mock.MagicMock()
        cur.description, cur.fetchall.return_value, cur.fetchone.return_value = [('k',)], [], (0,)
        conn = mock.MagicMock()
        conn.cursor.return_value = cur
        for name, params in PARAMS.items():
            snapshot(conn, _spec(name), params)
        for call in cur.execute.call_args_list:
            self.assertTrue(call.args[0].startswith('select '), call.args[0])


class ListParameterTests(SimpleTestCase):
    def test_a_list_fills_one_placeholder_per_value(self):
        self.assertEqual(translate_where('a = :b and i in (:item)', {'b': '1', 'item': ['7', '8']}),
                         ('a = ? and i in (?,?)', ['1', '7', '8']))

    def test_an_empty_list_is_refused(self):
        with self.assertRaises(CommandError):
            translate_where('i in (:item)', {'item': []})


class OutsideFilterTests(SimpleTestCase):
    SPEC = {'tables': [{'name': 'stktrans', 'key': ['k'], 'where': 'k = :k'}]}

    def _diff(self, rows_after, total_after):
        return diff_snapshots({'tables': {'stktrans': []}, 'counts': {'stktrans': 10}},
                              {'tables': {'stktrans': rows_after}, 'counts': {'stktrans': total_after}},
                              self.SPEC)['_unlisted_count_changes']

    def test_rows_inside_the_filter_are_not_reported_twice(self):
        self.assertEqual(self._diff([{'k': '1'}], 11), {})

    def test_a_row_added_outside_the_filter_is_reported(self):
        self.assertEqual(self._diff([{'k': '1'}], 12), {'stktrans': [10, 11]})
