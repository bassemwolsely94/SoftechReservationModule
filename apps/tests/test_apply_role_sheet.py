"""UAT D4 (owner 2026-12-14): the owner's real-roles sheet is applied by apply_role_sheet — preview by
default, a bad row stops the whole run, every change is one role_changed audit row."""
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from openpyxl import Workbook

from apps.tests.factories import make_user
from apps.users.models import UserActivityLog


class ApplyRoleSheetTests(TestCase):
    def setUp(self):
        self.admin = make_user('d4_admin', role='admin')[1]
        self.a = make_user('d4_a', role='salesperson')[1]
        self.b = make_user('d4_b', role='salesperson')[1]
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def _sheet(self, rows):
        wb = Workbook(); ws = wb.active
        ws.append(['id', 'username', 'name', 'branch', 'current', 'su', 'last', 'sug', 'why', 'NEW ROLE', 'note'])
        for pid, username, new in rows:
            ws.append([pid, username, '', '', '', '', '', '', '', new, ''])
        path = Path(self.dir.name) / 'sheet.xlsx'
        wb.save(path)
        return str(path)

    def _run(self, *args):
        out = StringIO()
        call_command('apply_role_sheet', *args, stdout=out)
        return out.getvalue()

    def test_preview_writes_nothing(self):
        path = self._sheet([(self.a.pk, 'd4_a', 'pharmacist')])
        out = self._run(path)
        self.assertIn('salesperson -> pharmacist', out)
        self.a.refresh_from_db()
        self.assertEqual(self.a.role, 'salesperson')
        self.assertFalse(UserActivityLog.objects.filter(action='role_changed').exists())

    def test_apply_changes_and_audits_each(self):
        path = self._sheet([(self.a.pk, 'd4_a', 'pharmacist'), (self.b.pk, 'd4_b', ''),
                            (self.admin.pk, 'd4_admin', 'admin')])
        self._run(path, '--apply', '--by', 'd4_admin')
        self.a.refresh_from_db(); self.b.refresh_from_db()
        self.assertEqual(self.a.role, 'pharmacist')
        self.assertEqual(self.b.role, 'salesperson')            # blank = unchanged
        logs = UserActivityLog.objects.filter(action='role_changed')
        self.assertEqual(logs.count(), 1)
        log = logs.get()
        self.assertEqual((log.target_user_id, log.changed_by_id), (self.a.pk, self.admin.pk))
        self.assertEqual((log.old_value, log.new_value), ({'role': 'salesperson'}, {'role': 'pharmacist'}))

    def test_bad_row_stops_everything(self):
        for rows in ([(self.a.pk, 'd4_a', 'pharmacist'), (self.b.pk, 'd4_b', 'manager')],
                     [(self.a.pk, 'd4_a', 'pharmacist'), (self.b.pk, 'someone_else', 'viewer')]):
            with self.subTest(rows=rows), self.assertRaises(CommandError):
                self._run(self._sheet(rows), '--apply', '--by', 'd4_admin')
        self.a.refresh_from_db()
        self.assertEqual(self.a.role, 'salesperson')

    def test_apply_needs_an_admin(self):
        path = self._sheet([(self.a.pk, 'd4_a', 'pharmacist')])
        for by in ('', 'd4_b'):
            with self.subTest(by=by), self.assertRaises(CommandError):
                self._run(path, '--apply', '--by', by)
