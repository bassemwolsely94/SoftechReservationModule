"""Task 10: shared writer-contract helpers (batch wrapper + write-error classifier)."""
from unittest import mock

from django.test import SimpleTestCase

from apps.softech_parallel.contract import (
    TRIGGER_REFUSAL_RANGES, classify_write_error, in_refusal_range, wrap_batch,
)


class _FakeSqlException(Exception):
    """Mimics a jConnect SQLException: getErrorCode / getNextException / getMessage."""

    def __init__(self, code, message='boom', nxt=None):
        super().__init__(message)
        self._code, self._msg, self._next = code, message, nxt

    def getErrorCode(self):
        return self._code

    def getNextException(self):
        return self._next

    def getMessage(self):
        return self._msg


class WrapBatchTests(SimpleTestCase):
    def test_batch_accumulates_every_error(self):
        sql = wrap_batch(["insert into a values (?)", "insert into b values (?)"])
        self.assertEqual(sql.count("select @err = @err + abs(@@error)"), 2)
        self.assertIn("if @err = 0 and @@trancount > 0 commit tran else rollback tran", sql)
        self.assertIn("declare @err int select @err = 0", sql)
        self.assertIn("begin tran", sql)
        self.assertTrue(sql.rstrip().endswith("select @err"))


class ClassifyWriteErrorTests(SimpleTestCase):
    def test_trigger_refusal_is_definite(self):
        self.assertEqual(classify_write_error(_FakeSqlException(21225)), 'definite')

    def test_duplicate_key_is_definite(self):
        self.assertEqual(classify_write_error(_FakeSqlException(2601)), 'definite')
        self.assertEqual(classify_write_error(_FakeSqlException(2627)), 'definite')

    def test_timeout_is_unknown(self):
        with mock.patch('apps.softech_parallel.contract.is_timeout_error', return_value=True):
            self.assertEqual(classify_write_error(_FakeSqlException(0, 'x')), 'unknown')

    def test_other_error_is_definite(self):
        self.assertEqual(classify_write_error(_FakeSqlException(207, 'Invalid column')), 'definite')

    def test_connection_reset_is_unknown(self):
        exc = _FakeSqlException(0, 'JZ006: Caught IOException: java.net.SocketException')
        self.assertEqual(classify_write_error(exc), 'unknown')

    def test_oserror_is_unknown(self):
        self.assertEqual(classify_write_error(OSError('Connection is already closed')), 'unknown')

    def test_refusal_beats_connection_text(self):
        exc = _FakeSqlException(21193, 'trigger refused; socket mentioned')
        self.assertEqual(classify_write_error(exc), 'definite')

    def test_chained_code_is_found(self):
        exc = _FakeSqlException(0, 'JZ006 IOException', nxt=_FakeSqlException(21225, 'refused'))
        self.assertEqual(classify_write_error(exc), 'definite')

    def test_errno_attribute_on_plain_exception(self):
        exc = Exception('plain')
        exc.error_code = 2627
        self.assertEqual(classify_write_error(exc), 'definite')

    def test_range_bounds(self):
        self.assertEqual(TRIGGER_REFUSAL_RANGES, ((21100, 21240), (22100, 22160)))
        for code in (21100, 21240, 22100, 22160):
            self.assertTrue(in_refusal_range(code), code)
        for code in (21099, 21241, 22099, 22161):
            self.assertFalse(in_refusal_range(code), code)
        self.assertEqual(classify_write_error(_FakeSqlException(21100)), 'definite')
        self.assertEqual(classify_write_error(_FakeSqlException(22160)), 'definite')
        self.assertEqual(classify_write_error(_FakeSqlException(21099, 'plain')), 'definite')
