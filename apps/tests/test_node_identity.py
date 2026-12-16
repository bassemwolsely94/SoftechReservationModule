"""Audit PUR-1/T125-2 (docs/softech-recovery/2026-12-16-SOFTECH-LOGIC-AUDIT.md): a stock document is
only written on its own branch's SOFTECH database, identified by lastdocnumbers.ver_branch='1'."""
from unittest import mock

from django.test import SimpleTestCase

from config.sybase import node_identity_error, node_own_branch


def _conn(rows):
    cur = mock.MagicMock()
    cur.fetchall.return_value = rows
    conn = mock.MagicMock()
    conn.cursor.return_value = cur
    return conn, cur


class NodeIdentityTests(SimpleTestCase):
    def test_own_branch_is_the_single_ver_branch_row(self):
        conn, cur = _conn([('170  ',)])
        self.assertEqual(node_own_branch(conn), '170')
        self.assertIn("ver_branch = '1'", cur.execute.call_args[0][0])
        cur.close.assert_called_once()

    def test_matching_node_passes(self):
        self.assertEqual(node_identity_error(_conn([('170',)])[0], '170'), '')
        self.assertEqual(node_identity_error(_conn([('100',)])[0], ' 100 '), '')

    def test_hq_database_refused_for_a_branch_document(self):
        msg = node_identity_error(_conn([('100',)])[0], '150')
        self.assertIn('100', msg)
        self.assertIn('150', msg)

    def test_zero_or_several_identity_rows_refused(self):
        self.assertTrue(node_identity_error(_conn([])[0], '150'))
        self.assertTrue(node_identity_error(_conn([('150',), ('100',)])[0], '150'))
        self.assertTrue(node_identity_error(_conn([(None,)])[0], '150'))
