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

    def test_lost_transaction_is_not_success(self):
        sql = wrap_batch(["insert into a values (?)"])
        guard = "if @@trancount = 0 and @err = 0 select @err = -1"
        self.assertIn(guard, sql)
        self.assertLess(sql.index(guard), sql.index("commit tran else rollback tran"))

    def test_empty_list_rejected(self):
        with self.assertRaises(ValueError):
            wrap_batch([])

    def test_transaction_control_rejected(self):
        for bad in ("commit tran", "ROLLBACK  TRANSACTION", "begin tran", "save tran x",
                    "insert into a values (1)\ncommit transaction"):
            with self.assertRaises(ValueError, msg=bad):
                wrap_batch([bad])

    def test_go_separator_rejected(self):
        with self.assertRaises(ValueError):
            wrap_batch(["insert into a values (1)\ngo\ninsert into b values (2)"])
        with self.assertRaises(ValueError):
            wrap_batch(["  GO  "])
        wrap_batch(["select 1 from goods"])  # not a bare go line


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

    def test_os_errors_are_unknown(self):
        for exc in (
            ConnectionResetError(10054, 'An existing connection was forcibly closed by the remote host'),
            BrokenPipeError('Broken pipe'),
            OSError('reset'),
            TimeoutError('x'),
        ):
            self.assertEqual(classify_write_error(exc), 'unknown', repr(exc))

    def test_new_markers_are_unknown(self):
        for msg in ('connection reset by peer', 'broken pipe', 'EOFException', 'Connection refused',
                    'forcibly closed', 'JZ0C1 something'):
            self.assertEqual(classify_write_error(_FakeSqlException(0, msg)), 'unknown', msg)

    def test_truncated_walk_without_code_is_unknown(self):
        node = _FakeSqlException(0, 'plain')
        for _ in range(60):
            node = _FakeSqlException(0, 'plain', nxt=node)
        self.assertEqual(classify_write_error(node), 'unknown')

    def test_truncated_walk_with_code_is_definite(self):
        node = _FakeSqlException(0, 'plain')
        for _ in range(60):
            node = _FakeSqlException(0, 'plain', nxt=node)
        self.assertEqual(classify_write_error(_FakeSqlException(21225, 'x', nxt=node)), 'definite')

    def test_marker_only_in_java_cause_is_unknown(self):
        class Cause:
            def getMessage(self):
                return 'java.net.SocketException: Connection reset'

        class Top(_FakeSqlException):
            def getCause(self):
                return Cause()
        self.assertEqual(classify_write_error(Top(0, 'plain')), 'unknown')

    def test_sqlstate_and_java_class_feed_markers(self):
        class JCls:
            def getName(self):
                return 'java.io.IOException'

        class Top(_FakeSqlException):
            def getSQLState(self):
                return 'JZ0C0'

            def getClass(self):
                return JCls()
        self.assertEqual(classify_write_error(Top(0, 'plain')), 'unknown')

    def test_stale_context_refusal_does_not_win(self):
        try:
            try:
                raise _FakeSqlException(21225, 'refused')
            except _FakeSqlException:
                raise ConnectionResetError('reset')
        except ConnectionResetError as e:
            self.assertEqual(classify_write_error(e), 'unknown')

    def test_cause_refusal_is_definite(self):
        top = Exception('wrapper')
        top.__cause__ = _FakeSqlException(21225, 'refused')
        self.assertEqual(classify_write_error(top), 'definite')

    def test_oserror_errno_ignored_for_codes(self):
        self.assertEqual(classify_write_error(OSError(21225, 'x')), 'unknown')

    def test_cyclic_chain_terminates(self):
        a, b = Exception('a'), Exception('b')
        a.__cause__, b.__cause__ = b, a
        self.assertEqual(classify_write_error(a), 'definite')

    def test_range_bounds(self):
        self.assertEqual(TRIGGER_REFUSAL_RANGES, ((21100, 21240), (22100, 22160)))
        for code in (21100, 21240, 22100, 22160):
            self.assertTrue(in_refusal_range(code), code)
        for code in (21099, 21241, 22099, 22161):
            self.assertFalse(in_refusal_range(code), code)
        self.assertEqual(classify_write_error(_FakeSqlException(21100)), 'definite')
        self.assertEqual(classify_write_error(_FakeSqlException(22160)), 'definite')
        self.assertEqual(classify_write_error(_FakeSqlException(21099, 'plain')), 'definite')


class IsConnectionLossTests(SimpleTestCase):
    def test_classification(self):
        from apps.softech_parallel.contract import is_connection_loss
        self.assertTrue(is_connection_loss(ConnectionResetError('x')))
        self.assertTrue(is_connection_loss(RuntimeError('JZ006: Caught IOException')))
        self.assertFalse(is_connection_loss(RuntimeError('column nosuch not found')))
