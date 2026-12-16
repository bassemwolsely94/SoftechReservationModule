from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from apps.audit.models import AuditLog
from apps.softech_parallel.gates import (
    GateClosed, assert_gate_open, branch_writer_allowed, switch_off, switch_on)
from apps.tests.factories import make_admin, make_branch, make_supervisor

F = 'INVOICE_WRITER_ENABLED'
ON = dict(WRITER_INSTANCE=True, INVOICE_WRITER_ENABLED=True)


class GateTests(TestCase):
    def setUp(self):
        make_branch(softech_id='130')
        self.admin = make_admin()[1]
        self.supervisor = make_supervisor()[1]

    def _on(self):
        return switch_on(F, '130', by=self.admin, reason='stage 1 pilot', owner_signed_off=True)

    def test_closed_by_default(self):
        with override_settings(**ON):
            self.assertFalse(branch_writer_allowed(F, '130'))

    def test_open_after_switch_on(self):
        self._on()
        with override_settings(**ON):
            self.assertTrue(branch_writer_allowed(F, '130'))
            assert_gate_open(F, '130')

    def test_global_flag_is_master(self):
        self._on()
        with override_settings(WRITER_INSTANCE=True, INVOICE_WRITER_ENABLED=False):
            self.assertFalse(branch_writer_allowed(F, '130'))

    def test_first_switch_on_needs_owner_sign_off(self):
        with self.assertRaises(ValidationError):
            switch_on(F, '130', by=self.admin, reason='x')

    def test_switch_on_needs_admin_and_reason(self):
        with self.assertRaises(PermissionDenied):
            switch_on(F, '130', by=self.supervisor, reason='x', owner_signed_off=True)
        with self.assertRaises(ValidationError):
            switch_on(F, '130', by=self.admin, reason='  ', owner_signed_off=True)

    def test_switch_off_without_user_is_allowed_and_audited(self):
        self._on()
        switch_off(F, '130', reason='parity difference DOC 10/130/55')
        self.assertTrue(AuditLog.objects.filter(action='writer_gate_off').exists())
        self.assertTrue(AuditLog.objects.filter(action='writer_gate_on').exists())

    def test_assert_gate_open_raises_after_switch_off(self):
        self._on()
        switch_off(F, '130', reason='r')
        with override_settings(**ON), self.assertRaises(GateClosed):
            assert_gate_open(F, '130')

    def test_second_switch_on_needs_no_new_sign_off(self):
        self._on()
        switch_off(F, '130', reason='r')
        switch_on(F, '130', by=self.admin, reason='again')

    def test_unknown_flag_refused(self):
        with self.assertRaises(KeyError):
            branch_writer_allowed('NOPE', '130')

    def test_concurrent_switch_rows_locked(self):
        with CaptureQueriesContext(connection) as q:
            switch_off(F, '130', reason='r')
        self.assertTrue(any('FOR UPDATE' in x['sql'] for x in q.captured_queries))


class GateAuditPayloadTests(TestCase):
    def setUp(self):
        make_branch(softech_id='130')
        self.admin = make_admin()[1]

    def test_switch_on_audit_carries_sign_off(self):
        gate = switch_on(F, '130', by=self.admin, reason='stage 1 pilot', owner_signed_off=True)
        row = AuditLog.objects.get(action='writer_gate_on')
        self.assertEqual(row.changes['is_on'], [False, True])
        self.assertEqual(row.changes['signed_off_at'], [None, gate.signed_off_at.isoformat()])
        self.assertEqual(row.extra['owner_signed_off'], True)
        self.assertEqual(row.extra['flag'], F)
        self.assertEqual(row.extra['branch_code'], '130')
        self.assertEqual(row.note, 'stage 1 pilot')
        self.assertEqual(row.user_id, self.admin.pk)

    def test_second_switch_on_records_unchanged_sign_off(self):
        gate = switch_on(F, '130', by=self.admin, reason='first', owner_signed_off=True)
        switch_off(F, '130', reason='r')
        switch_on(F, '130', by=self.admin, reason='again')
        row = AuditLog.objects.filter(action='writer_gate_on').order_by('-id').first()
        iso = gate.signed_off_at.isoformat()
        self.assertEqual(row.changes['signed_off_at'], [iso, iso])
        self.assertEqual(row.extra['owner_signed_off'], False)
        self.assertEqual(row.changes['is_on'], [False, True])

    def test_switch_off_audit_payload(self):
        switch_on(F, '130', by=self.admin, reason='first', owner_signed_off=True)
        switch_off(F, '130', reason='parity difference')
        row = AuditLog.objects.get(action='writer_gate_off')
        self.assertEqual(row.changes, {'is_on': [True, False]})
        self.assertEqual(row.extra['flag'], F)
        self.assertEqual(row.extra['branch_code'], '130')
        self.assertEqual(row.note, 'parity difference')
        self.assertIsNone(row.user_id)
