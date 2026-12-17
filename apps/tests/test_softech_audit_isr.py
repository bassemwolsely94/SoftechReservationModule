"""SOFTECH logic audit 2026-12-16, task 2 — ISR-1.

stockisr.suppcode / posuppcode are NOT NULL; a line with no supplier code used to be sent as NULL and
rolled the whole ISR back. No placeholder value is proven, so such a line is left out with a warning
(review) and never written (writer). SOFTECH is faked.
"""
from unittest import mock

from django.test import SimpleTestCase, TestCase

from apps.purchasing import isr_guards as G
from apps.purchasing import isr_writer as W
from apps.purchasing.models import IsrPush as P


def _line(code, supp, qty=2):
    return {'itemcode': code, 'item_name': f'صنف {code}', 'itemqty': qty, 'itemqty_cfarma': float(qty),
            'nowqty': 0.0, 'itemsaleprice': 10.0, 'itemcostprice': 5.0, 'suppcode': supp, 'gap': float(qty)}


class SplitTests(SimpleTestCase):
    def test_blank_or_missing_supplier_is_dropped(self):
        kept, dropped = G.split_supplier_lines([_line('A', '9'), _line('B', ''), _line('C', '  '),
                                                {'itemcode': 'D'}, _line('E', None)])
        self.assertEqual([l['itemcode'] for l in kept], ['A'])
        self.assertEqual([l['itemcode'] for l in dropped], ['B', 'C', 'D', 'E'])


class _Cur:
    def __init__(self, log):
        self.log, self.last = log, ''

    def execute(self, sql, params=None):
        self.log.append(sql)
        self.last = sql

    def fetchone(self):
        if 'max(isrdocnumber)' in self.last:
            return (None,)
        return (1,)                     # one stockisr line, one stockisrm header

    def close(self):
        pass


class WriteTests(SimpleTestCase):
    def _conn(self, log):
        conn = mock.MagicMock()
        conn.cursor.side_effect = lambda: _Cur(log)
        return conn

    def test_line_without_supplier_is_never_written(self):
        log = []
        conn = self._conn(log)
        res = W._write_isr(conn, '150', '150', [_line('A', '9'), _line('B', '')], '1509', do_commit=False)
        sql = '\n'.join(log)
        self.assertIn("'A'", sql)
        self.assertNotIn("'B'", sql)
        self.assertNotIn('NULL, NULL', sql)
        self.assertEqual((res['lines_expected'], res['dropped_no_supplier']), (1, ['B']))
        self.assertTrue(res['verified'])

    def test_nothing_left_refuses_before_any_sql(self):
        log = []
        conn = self._conn(log)
        with self.assertRaises(ValueError):
            W._write_isr(conn, '150', '150', [_line('B', '')], '1509', do_commit=False)
        self.assertEqual(log, [])
        conn._conn.setAutoCommit.assert_not_called()


class ReviewTests(TestCase):
    def _conn(self):
        class Cur:
            def execute(self, sql, params):
                if 'FROM items' in sql:
                    self.rows = [(c, '0', '0') for c in params]
                else:
                    self.rows = []

            def fetchall(self):
                return self.rows
        conn = mock.MagicMock()
        conn.cursor.side_effect = Cur
        return conn

    def test_review_warns_and_counts_only_written_lines(self):
        p = P.objects.create(branchcode='431', dest_branchcode='431', status=P.STATUS_APPROVED,
                             lines_snapshot=[_line('A', '9'), _line('B', '')])
        r = G.review_push(p, self._conn())
        self.assertEqual(r['line_count'], 1)
        warn = [i for i in r['issues'] if i['code'] == 'no_supplier']
        self.assertEqual([(i['level'], i['itemcode']) for i in warn], [('warn', 'B')])
        self.assertTrue(r['needs_reason'])
        with self.assertRaises(ValueError):                  # unattended never drops lines on its own
            G.enforce_review(r, unattended=True)
        G.enforce_review(r, confirm_count=1, push_reason='الصنف B بلا مورد — يُطلب لاحقاً')
