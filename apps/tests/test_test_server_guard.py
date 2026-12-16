"""Test-server guard (SOFTECH parallel operation, Stage 0 / Task 3).

config.sybase.test_server_error(conn) returns '' only when SOFTECH_TEST_SERVER_NAME is set AND
`select @@servername` on the connection equals it (trimmed, case-insensitive). Every other case,
including a query failure, returns the Arabic refusal. No database is touched: the connection is mocked.
"""
from unittest import mock

from django.test import SimpleTestCase, override_settings

import config.sybase as sy


def _conn(server_name=None, execute_error=None):
    cur = mock.Mock()
    cur.fetchone.return_value = (server_name,)
    if execute_error is not None:
        cur.execute.side_effect = execute_error
    conn = mock.Mock()
    conn.cursor.return_value = cur
    return conn, cur


class TestServerGuardTests(SimpleTestCase):

    @override_settings(SOFTECH_TEST_SERVER_NAME='ELZ_TEST')
    def test_matching_server_passes(self):
        conn, cur = _conn('elz_test ')
        self.assertEqual(sy.test_server_error(conn), '')
        cur.execute.assert_called_once_with('select @@servername')
        cur.close.assert_called_once()

    @override_settings(SOFTECH_TEST_SERVER_NAME='ELZ_TEST')
    def test_production_name_refused(self):
        conn, cur = _conn('SOFTECH_HQ')
        message = sy.test_server_error(conn)
        self.assertIn('ليس خادم الاختبار', message)
        cur.close.assert_called_once()

    @override_settings(SOFTECH_TEST_SERVER_NAME='')
    def test_empty_setting_refuses_everything(self):
        conn, _cur = _conn('')
        self.assertIn('ليس خادم الاختبار', sy.test_server_error(conn))

    @override_settings(SOFTECH_TEST_SERVER_NAME='ELZ_TEST')
    def test_query_failure_refuses(self):
        conn, cur = _conn(execute_error=RuntimeError('JZ0T3: Read operation timed out'))
        message = sy.test_server_error(conn)
        self.assertIn('ليس خادم الاختبار', message)
        cur.close.assert_called_once()

    @override_settings(SOFTECH_TEST_SERVER_NAME='ELZ_TEST')
    def test_no_row_refuses(self):
        conn, _cur = _conn(None)
        conn.cursor.return_value.fetchone.return_value = None
        self.assertIn('ليس خادم الاختبار', sy.test_server_error(conn))

    @override_settings(SOFTECH_TEST_SERVER_NAME='ELZ_TEST')
    def test_cursor_creation_failure_refuses(self):
        conn = mock.Mock()
        conn.cursor.side_effect = RuntimeError('connection closed')
        self.assertIn('ليس خادم الاختبار', sy.test_server_error(conn))
