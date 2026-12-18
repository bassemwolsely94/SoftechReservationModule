import datetime as dt
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.notifications.models import Notification
from apps.softech_parallel import parity
from apps.softech_parallel.gates import branch_writer_allowed, switch_on
from apps.softech_parallel.models import ParityCase
from apps.tests.factories import make_admin, make_branch
from config.sybase import SoftechNodeUnavailable

F = 'INVOICE_WRITER_ENABLED'
ON = dict(WRITER_INSTANCE=True, INVOICE_WRITER_ENABLED=True)
DOC = {'branchcode': '130', 'doccode': 'INV', 'docnumber': '55', 'docdate': '2026-12-15'}
FAKE = 'fake_wf'
PIC = '29801010101234'


class _Base(TestCase):
    def setUp(self):
        self.branch = make_branch(softech_id='130')
        self.admin = make_admin()[1]
        switch_on(F, '130', by=self.admin, reason='pilot', owner_signed_off=True)
        self.expected_rows = {'t1': [{'a': 1, 'b': Decimal('2.50')}]}
        self.read_rows = {'t1': [{'a': '1', 'b': '2.5'}]}
        self.read_exc = None

        def expected(conn, doc):
            return parity.ExpectedEffect(rows=self.expected_rows)

        def read(conn, doc):
            if self.read_exc:
                raise self.read_exc
            return self.read_rows
        parity.register(FAKE, flag=F, expected=expected, read=read)
        self.addCleanup(parity.REGISTRY.pop, FAKE, None)
        p = mock.patch('apps.softech_parallel.parity.get_branch_connection')
        self.conn = p.start().return_value
        self.addCleanup(p.stop)

    def check(self, stamp='s1'):
        return parity.check_document(FAKE, '130', dict(DOC), stamp)


@override_settings(**ON)
class ParityTests(_Base):
    def test_match_records_ok(self):
        c = self.check()
        self.assertEqual(c.status, 'ok')
        self.assertEqual(c.checks, 1)
        self.assertTrue(branch_writer_allowed(F, '130'))
        self.conn.close.assert_called()

    def test_difference_switches_gate_off(self):
        self.read_rows = {'t1': [{'a': '1', 'b': '9'}]}
        c = self.check()
        self.assertEqual(c.status, 'different')
        self.assertTrue(c.differences)
        self.assertFalse(branch_writer_allowed(F, '130'))
        self.assertTrue(AuditLog.objects.filter(action='writer_gate_off').exists())
        self.assertTrue(Notification.objects.filter(
            notification_type='softech_parity_difference', recipient=self.admin).exists())

    def test_unreachable_node_is_unchecked(self):
        self.read_exc = SoftechNodeUnavailable('down')
        c = self.check()
        self.assertEqual(c.status, 'unchecked')
        self.assertTrue(branch_writer_allowed(F, '130'))
        self.assertFalse(Notification.objects.filter(
            notification_type='softech_parity_difference').exists())

    def test_connect_failure_is_unchecked(self):
        with mock.patch('apps.softech_parallel.parity.get_branch_connection',
                        side_effect=SoftechNodeUnavailable('down')):
            c = self.check()
        self.assertEqual(c.status, 'unchecked')
        self.assertTrue(branch_writer_allowed(F, '130'))

    def test_plain_connect_error_is_unchecked(self):
        with mock.patch('apps.softech_parallel.parity.get_branch_connection',
                        side_effect=RuntimeError('driver boom')):
            c = self.check()
        self.assertEqual(c.status, 'unchecked')
        self.assertTrue(branch_writer_allowed(F, '130'))

    def test_plain_sql_error_after_connect_propagates(self):
        self.read_exc = RuntimeError('column nosuch not found')
        with self.assertRaises(RuntimeError):
            self.check()
        self.assertFalse(ParityCase.objects.exists())

    def test_connection_loss_marker_after_connect_is_unchecked(self):
        self.read_exc = RuntimeError('JZ006: Caught IOException: connection reset')
        self.assertEqual(self.check().status, 'unchecked')

    def test_oserror_after_connect_is_unchecked(self):
        self.read_exc = ConnectionResetError('reset')
        self.assertEqual(self.check().status, 'unchecked')

    def test_different_then_unreachable_stays_different(self):
        self.read_rows = {'t1': [{'a': '1', 'b': '9'}]}
        first = self.check()
        diffs = list(first.differences)
        self.assertTrue(diffs)
        self.read_exc = SoftechNodeUnavailable('down')
        again = self.check()
        self.assertEqual((again.status, again.checks), ('different', 2))
        self.assertEqual(again.differences, diffs)
        self.assertEqual(again.last_result, 'unchecked')
        self.assertGreater(again.last_checked_at, first.last_checked_at)

    def test_different_then_ok_stays_different_with_last_result_ok(self):
        self.read_rows = {'t1': [{'a': '1', 'b': '9'}]}
        first = self.check()
        diffs = list(first.differences)
        self.read_rows = {'t1': [{'a': '1', 'b': '2.5'}]}
        again = self.check()
        self.assertEqual(again.status, 'different')
        self.assertEqual(again.differences, diffs)
        self.assertEqual(again.last_result, 'ok')
        self.assertEqual(again.checks, 2)
        self.assertFalse(branch_writer_allowed(F, '130'))

    def test_last_result_tracks_first_outcome(self):
        self.assertEqual(self.check().last_result, 'ok')

    def test_non_connection_bug_in_read_propagates(self):
        self.read_exc = ValueError('bug')
        with self.assertRaises(ValueError):
            self.check()

    def test_recheck_continues_after_a_failing_case(self):
        now = timezone.now()
        for stamp in ('a', 'b'):
            ParityCase.objects.create(workflow=FAKE, flag=F, branch=self.branch, doc_key=DOC,
                                      stamp=stamp, status='unchecked', checks=1,
                                      first_checked_at=now, last_checked_at=now)
        real = parity.check_document
        calls = []

        def flaky(wf, br, dk, stamp):
            calls.append(stamp)
            if len(calls) == 1:
                raise ValueError('boom')
            return real(wf, br, dk, stamp)
        with mock.patch('apps.softech_parallel.parity.check_document', side_effect=flaky):
            from apps.softech_parallel.management.commands.softech_parity_recheck import run
            counts = run()
        self.assertEqual(len(calls), 2)
        self.assertEqual((counts['failed'], counts['ok']), (1, 1))

    def test_same_stamp_updates_one_case(self):
        self.read_exc = SoftechNodeUnavailable('down')
        first = self.check()
        self.read_exc = None
        again = self.check()
        self.assertEqual(first.pk, again.pk)
        self.assertEqual((again.status, again.checks), ('ok', 2))
        self.assertEqual(again.first_checked_at, first.first_checked_at)
        self.assertEqual(ParityCase.objects.count(), 1)

    def test_difference_with_gate_never_on_creates_no_gate_row(self):
        from apps.softech_parallel.models import WriterBranchGate
        WriterBranchGate.objects.all().delete()
        self.read_rows = {'t1': []}
        self.assertEqual(self.check().status, 'different')
        self.assertFalse(WriterBranchGate.objects.exists())

    def test_unknown_workflow(self):
        with self.assertRaises(KeyError):
            parity.check_document('nope', '130', dict(DOC), 's')

    def test_recheck_command_revisits_unchecked_and_yesterday(self):
        cairo = ZoneInfo('Africa/Cairo')
        now = timezone.now().astimezone(cairo)
        yday = now - dt.timedelta(days=1)
        old = now - dt.timedelta(days=3)
        mk = lambda stamp, status, first: ParityCase.objects.create(
            workflow=FAKE, flag=F, branch=self.branch, doc_key=DOC, stamp=stamp,
            status=status, checks=1, first_checked_at=first, last_checked_at=first)
        un = mk('u', 'unchecked', old)
        ok_y = mk('y', 'ok', yday)
        ok_today = mk('t', 'ok', now)
        ok_old = mk('o', 'ok', old)
        call_command('softech_parity_recheck')
        for c in (un, ok_y, ok_today, ok_old):
            c.refresh_from_db()
        self.assertEqual((un.checks, ok_y.checks, ok_today.checks, ok_old.checks), (2, 2, 1, 1))
        self.assertEqual(un.status, 'ok')

    def test_notification_has_no_personal_data(self):
        self.read_rows = {'t1': [{'a': '1', 'b': '9', 'phone': '01001234567', 'pic': PIC}]}
        self.check()
        n = Notification.objects.get(notification_type='softech_parity_difference')
        text = n.title + n.body
        for needle in ('phone', PIC, '01001234567'):
            self.assertNotIn(needle, text)
        for part in ('fake_wf', '130', 'INV', '55', '2026-12-15'):
            self.assertIn(part, text)


@override_settings(**ON)
class GenericDocTests(_Base):
    def _wf(self, header_value, lines):
        test = self

        class Cur:
            def execute(self, sql, args=None):
                self.sql = sql.lower()
                self.args = args
                if 'stktransm' in self.sql:
                    self.description = [(c,) for c in
                                        ('branchcode', 'doccode', 'docnumber', 'docdate', 'docvalue')]
                else:
                    self.description = [('transprice_total',)]

            def fetchall(self):
                if 'stktransm' in self.sql:
                    return [(DOC['branchcode'], DOC['doccode'], DOC['docnumber'],
                             dt.datetime(2026, 12, 15), Decimal(header_value))]
                return [(Decimal(x),) for x in lines]

            def close(self):
                pass
        self.conn.cursor.return_value = Cur()

    def test_generic_doc_ok(self):
        self._wf('100', ['60', '40'])
        c = parity.check_document('generic_doc', '130', dict(DOC), 'g1')
        self.assertEqual(c.status, 'ok')

    def test_generic_doc_ok_when_read_side_returns_floats(self):
        self._wf('100', ['60', '40'])
        real = parity._select

        def floaty(conn, sql, args):
            rows = real(conn, sql, args)
            for r in rows:
                for k, v in r.items():
                    if isinstance(v, Decimal):
                        r[k] = float(v)
            return rows
        with mock.patch('apps.softech_parallel.parity._select', side_effect=floaty):
            c = parity.check_document('generic_doc', '130', dict(DOC), 'g3')
        self.assertEqual(c.status, 'ok')

    def test_generic_doc_mismatch_never_touches_a_gate(self):
        self._wf('100', ['50', '40'])
        c = parity.check_document('generic_doc', '130', dict(DOC), 'g2')
        self.assertEqual(c.status, 'different')
        self.assertTrue(branch_writer_allowed(F, '130'))
        self.assertFalse(AuditLog.objects.filter(action='writer_gate_off').exists())
        self.assertTrue(Notification.objects.filter(
            notification_type='softech_parity_difference').exists())
