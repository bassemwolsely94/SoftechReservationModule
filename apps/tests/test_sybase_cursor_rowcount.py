"""CursorWrapper exposes DB-API rowcount from JDBC getUpdateCount (writers' one-row guards rely on it)."""
from django.test import SimpleTestCase

from config.sybase import CursorWrapper


class _Stmt:
    def __init__(self, has_rs, count):
        self._has_rs, self._count = has_rs, count
    def setQueryTimeout(self, *a): pass
    def setInt(self, *a): pass
    def setString(self, *a): pass
    def setDouble(self, *a): pass
    def setLong(self, *a): pass
    def setObject(self, *a): pass
    def execute(self, *a): return self._has_rs
    def getUpdateCount(self): return self._count
    def getResultSet(self): return object()
    def setFetchSize(self, *a): pass


class _Conn:
    def __init__(self, stmt): self._s = stmt
    def prepareStatement(self, sql): return self._s
    def createStatement(self): return self._s


class CursorRowcountTests(SimpleTestCase):
    def _run(self, has_rs, count, params=('x',)):
        c = CursorWrapper(_Conn(_Stmt(has_rs, count)), node='HQ')
        c.execute('UPDATE t SET a=? WHERE b=?' if not has_rs else 'SELECT 1', list(params) if params else None)
        return c.rowcount

    def test_update_reports_rows_changed(self):
        self.assertEqual(self._run(False, 1), 1)
        self.assertEqual(self._run(False, 0), 0)
        self.assertEqual(self._run(False, 2, params=None), 2)

    def test_select_reports_minus_one(self):
        self.assertEqual(self._run(True, -1), -1)

    def test_default_before_execute(self):
        self.assertEqual(CursorWrapper(_Conn(_Stmt(False, 1))).rowcount, -1)
