"""SoftechLineEditRun model, its writer flag (OFF) and the date-edit overlay fields."""
from datetime import date

from django.test import TestCase

from apps.insurance import models as m


def _claim():
    c = m.InsuranceClient.objects.create(name='جهة أ')
    sub = m.InsuranceSubClient.objects.create(client=c, name='العاملين')
    return m.InsuranceClaim.objects.create(claim_number='MT-LE-1', subclient=sub,
                                           period_from=date(2026, 10, 1), period_to=date(2026, 10, 31))


class LineEditModelTests(TestCase):
    def test_line_edit_run_defaults(self):
        run = m.SoftechLineEditRun.objects.create(
            claim=_claim(), docnumber='925046', branchcode='160', ops=[], before_image={})
        self.assertEqual(run.status, 'applied')
        self.assertIs(run.overlay_active, True)
        self.assertEqual(run.doccode, '115')

    def test_flag_registered(self):
        from config.writers import WRITER_FLAGS
        self.assertIn('INSURANCE_SOFTECH_LINE_EDIT_ENABLED', WRITER_FLAGS)

    def test_date_run_has_overlay_fields(self):
        run = m.SoftechDateEditRun.objects.create(
            docnumber='925046', branchcode='160', old_date=date(2026, 10, 1), new_date=date(2026, 10, 5))
        self.assertIs(run.overlay_active, True)
        self.assertIsNone(run.overlay_reverted_at)
