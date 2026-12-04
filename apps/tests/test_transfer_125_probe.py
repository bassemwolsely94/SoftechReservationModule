"""
S0 task 1 — read-only anatomy probe for SOFTECH doc 125 «إذن صرف لفرع»
(apps/transfers/softech_125.py + manage.py probe_transfer_125).
Spec: docs/superpowers/specs/2026-11-29-branch-transfer-125-design.md · plan task 1.
No SOFTECH connection: a fake connection records every SQL statement.
"""
import io
import json
import tempfile
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase

from apps.transfers import softech_125 as S


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn
        self.description = None
        self._rows = []

    def execute(self, sql, params=None):
        self.conn.sql.append((sql, list(params or [])))
        cols, rows = self.conn.answer(sql)
        self.description = [(c, None, None, None, None, None, None) for c in cols] if cols else None
        self._rows = rows

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def close(self):
        pass


class FakeConn:
    """Answers by keyword; records (sql, params)."""

    def __init__(self, answers=None):
        self.sql = []
        self.answers = answers or []          # [(keyword, cols, rows)] — first match wins
        self.closed = False

    def answer(self, sql):
        low = sql.lower()
        for kw, cols, rows in self.answers:
            if kw in low:
                return cols, rows
        return [], []

    def cursor(self):
        return FakeCursor(self)

    def close(self):
        self.closed = True


class SelectGuardTests(SimpleTestCase):
    def test_select_rows_refuses_dml(self):
        conn = FakeConn()
        for sql in ('INSERT INTO stktrans VALUES (1)', 'UPDATE stktransm SET x=1', 'DELETE FROM stktrans',
                    '  insert into stktrans values (1)', 'select 1; delete from stktrans'):
            with self.assertRaises(ValueError, msg=sql):
                S.select_rows(conn, sql)
        self.assertEqual(conn.sql, [])                       # nothing reached the connection

    def test_select_rows_maps_description_to_lowercase_dict(self):
        conn = FakeConn([('from stktransm', ['DocNumber', 'BranchCode'], [(77, '150')])])
        self.assertEqual(S.select_rows(conn, 'SELECT * FROM stktransm'), [{'docnumber': 77, 'branchcode': '150'}])

    def test_recent_docs_scopes_branch_and_doccode(self):
        conn = FakeConn([('from stktransm', ['docnumber'], [(77,)])])
        S.recent_docs(conn, '150', limit=3)
        stmts = [s for s, _ in conn.sql]
        self.assertTrue(stmts[0].upper().startswith('SET ROWCOUNT 3'))
        self.assertTrue(stmts[-1].upper().startswith('SET ROWCOUNT 0'))
        main = next((s, p) for s, p in conn.sql if 'stktransm' in s.lower())
        self.assertIn('branchcode = ?', main[0].lower())
        self.assertIn('doccode = ?', main[0].lower())
        self.assertEqual(main[1][:2], ['150', '125'])

    def test_receipt_link_checks_number_and_issuing_branch(self):
        conn = FakeConn([('from stktransm', ['docnumber'], [(33842,)])])
        S.receipt_for(conn, '150', 26122)
        sql, params = conn.sql[-1]
        self.assertIn('docnumber2 = ?', sql.lower())
        self.assertIn('cust_branch_code = ?', sql.lower())
        self.assertEqual(params, ['25', Decimal('26122'), '150'])

    def test_to_jsonable_handles_decimal_dates_bytes(self):
        out = S.to_jsonable({'q': Decimal('1.20000'), 'd': date(2026, 11, 28),
                             't': datetime(2026, 11, 28, 22, 40, 36), 'b': b'\x01', 'l': [Decimal('2')]})
        self.assertEqual(out, {'q': '1.20000', 'd': '2026-11-28', 't': '2026-11-28T22:40:36', 'b': '01', 'l': ['2']})


def _office_answers():
    """A native 125 at branch 150 (doc 77) with two lines, one expiry table, one trigger, a receipt."""
    return [
        ('max(docnumber)', ['mx'], [(77,)]),
        ('from stktransm', ['branchcode', 'doccode', 'docnumber', 'docdate'], [('150', '125', 77, date(2026, 11, 28))]),
        ('from stktrans ', ['branchcode', 'doccode', 'docnumber', 'itemcode', 'transqty'],
         [('150', '125', 77, '130953', Decimal('1')), ('150', '125', 77, '101594', Decimal('0.33333'))]),
        ("o.type='u' and o.name like", ['name'], [('stktransexpiry',)]),
        ('syscolumns', ['name', 'typ', 'length'], [('branchcode', 'varchar', 10), ('doccode', 'varchar', 10),
                                                    ('docnumber', 'decimal', 9)]),
        ('from stktransexpiry', ['itemcode', 'expirydate', 'qty'], [('130953', date(2027, 2, 1), Decimal('1'))]),
        ("type = 'tr'", ['name', 'text'], [('stktrans_ins', 'create trigger …')]),
    ]


class CommandTests(SimpleTestCase):
    def test_command_writes_snapshot_and_never_writes_softech(self):
        conn = FakeConn(_office_answers())
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch('apps.transfers.management.commands.probe_transfer_125._connect', return_value=conn):
            call_command('probe_transfer_125', branch='150', doc=77, out=tmp, stdout=io.StringIO())
            snap = json.loads((Path(tmp) / '150_77.json').read_text(encoding='utf-8'))
        for key in ('header', 'lines', 'lot_rows', 'triggers', 'columns', 'receipt', 'max_docnumber'):
            self.assertIn(key, snap)
        self.assertEqual(len(snap['lines']), 2)
        self.assertEqual(snap['lines'][1]['transqty'], '0.33333')
        for sql, _ in conn.sql:                              # every statement passed the read-only guard
            S.assert_read_only(sql)
        self.assertTrue(conn.closed)

    def test_unreachable_branch_exits_2(self):
        with mock.patch('apps.transfers.management.commands.probe_transfer_125._connect',
                        side_effect=RuntimeError('JZ006')), self.assertRaises(SystemExit) as e:
            call_command('probe_transfer_125', branch='150', stdout=io.StringIO(), stderr=io.StringIO())
        self.assertEqual(e.exception.code, 2)
