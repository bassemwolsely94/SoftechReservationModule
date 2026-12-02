"""Stored SOFTECH payable (rx.softech_net) follows OUR SOFTECH edits by net delta, so a re-priced
receipt shows no fake patient share while a genuine co-pay is kept.  No SOFTECH I/O anywhere."""
import io
from datetime import date
from decimal import Decimal
from unittest import mock

from django.core.management import call_command
from django.test import TestCase

from apps.insurance import models as m
from apps.insurance import reprice_service as rs
from apps.insurance.portfolio import build_report
from apps.insurance.softech_net_sync import adjust_on_apply, adjust_on_revert
from apps.tests.test_insurance_portfolio import _claim, _rx, _sold, _sub

D = Decimal


class SoftechNetRefreshTests(TestCase):
    def setUp(self):
        self.claim = _claim(_sub('جهة'), date(2026, 11, 1), date(2026, 11, 30))
        # zero-copay receipt: sold 100, insurer payable 100; we re-price +20 in SOFTECH → sales 120
        self.zero = _rx(self.claim, net=100, softech_net=100, docno=945668)
        _sold(self.zero, 'A', 1, 50, 120)
        # co-pay receipt: sold 100, insurer pays 90 (patient 10); re-priced +20 → sales 120
        self.copay = _rx(self.claim, net=100, softech_net=90, docno=945669)
        _sold(self.copay, 'B', 1, 50, 120)

    def _run(self, rx, delta=20, status=m.SoftechRepriceRun.STATUS_APPLIED):
        return m.SoftechRepriceRun.objects.create(
            claim=self.claim, docnumber=rx.softech_docnumber, branchcode='160',
            status=status, net_delta=D(delta), new_prices={'A': '10'})

    def _net(self, rx):
        rx.refresh_from_db()
        return rx.softech_net

    def test_apply_moves_by_delta_and_revert_restores(self):
        run = self._run(self.zero)
        adjust_on_apply(run)
        self.assertEqual(self._net(self.zero), D('120'))
        adjust_on_revert(run)
        self.assertEqual(self._net(self.zero), D('100'))

    def test_copay_kept(self):
        adjust_on_apply(self._run(self.copay))
        self.assertEqual(self._net(self.copay), D('110'))       # 120 sales − 10 co-pay

    def test_idempotent(self):
        run = self._run(self.zero)
        adjust_on_apply(run); adjust_on_apply(run)
        adjust_on_apply(m.SoftechRepriceRun.objects.get(pk=run.pk))
        self.assertEqual(self._net(self.zero), D('120'))
        adjust_on_revert(run); adjust_on_revert(run)
        self.assertEqual(self._net(self.zero), D('100'))
        # a revert of a never-adjusted run changes nothing
        adjust_on_revert(self._run(self.zero))
        self.assertEqual(self._net(self.zero), D('100'))

    def test_null_softech_net_skipped(self):
        m.InsuranceClaimPrescription.objects.filter(pk=self.zero.pk).update(softech_net=None)
        adjust_on_apply(self._run(self.zero))
        self.assertIsNone(self._net(self.zero))

    def test_patient_share_in_portfolio(self):
        self.assertEqual(build_report([self.claim])['motalbas'][0]['patient_share'], 50.0)  # 20 fake + 30
        adjust_on_apply(self._run(self.zero)); adjust_on_apply(self._run(self.copay))
        self.assertEqual(build_report([self.claim])['motalbas'][0]['patient_share'], 10.0)  # co-pay only

    def test_revert_run_wiring_restores(self):
        run = self._run(self.zero)
        adjust_on_apply(run)
        with mock.patch.object(rs, 'write_enabled', return_value=True), \
                mock.patch.object(rs, '_hq_conn', return_value=mock.MagicMock()), \
                mock.patch.object(rs, '_refuse_under_line_edit'):
            res = rs.revert_run(run)
        self.assertEqual(res['status'], m.SoftechRepriceRun.STATUS_REVERTED)
        self.assertEqual(self._net(self.zero), D('100'))

    def test_command_dry_run_then_apply(self):
        self._run(self.zero)                     # stale: applied before this fix, never adjusted
        self._run(self.copay, status=m.SoftechRepriceRun.STATUS_REVERTED)   # untouched
        out = io.StringIO()
        call_command('fix_softech_net_after_edits', stdout=out)
        self.assertIn('DRY-RUN', out.getvalue())
        self.assertIn('100.00 → 120.00', out.getvalue())
        self.assertEqual(self._net(self.zero), D('100'))
        call_command('fix_softech_net_after_edits', '--apply', stdout=io.StringIO())
        self.assertEqual((self._net(self.zero), self._net(self.copay)), (D('120'), D('90')))
        call_command('fix_softech_net_after_edits', '--apply', stdout=io.StringIO())   # idempotent
        self.assertEqual(self._net(self.zero), D('120'))
