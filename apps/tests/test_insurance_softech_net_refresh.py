"""Stored SOFTECH payable (rx.softech_net) follows OUR SOFTECH edits by net delta, so a re-priced
receipt shows no fake patient share while a genuine co-pay is kept.  No SOFTECH I/O anywhere."""
import io
from datetime import date, timedelta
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

    def _motalba_edit(self, run, before, after):
        m.SoftechRepriceEdit.objects.create(run=run, node='HQ', table='motalba', row_key={},
                                            field='docvaluerequired', before=str(before), after=str(after))

    def test_command_dry_run_then_apply(self):
        stale = self._run(self.zero)             # applied before this fix, never adjusted
        self._motalba_edit(stale, '100', '120')
        self._run(self.copay, status=m.SoftechRepriceRun.STATUS_REVERTED)   # untouched
        out = io.StringIO()
        call_command('fix_softech_net_after_edits', stdout=out)
        self.assertIn('DRY-RUN', out.getvalue())
        self.assertIn('100.00 → 120.00', out.getvalue())
        self.assertEqual(self._net(self.zero), D('100'))
        call_command('fix_softech_net_after_edits', '--apply', stdout=io.StringIO())
        self.assertEqual((self._net(self.zero), self._net(self.copay)), (D('120'), D('90')))
        self.assertTrue(m.SoftechRepriceRun.objects.get(pk=stale.pk).payable_adjusted)
        call_command('fix_softech_net_after_edits', '--apply', stdout=io.StringIO())   # idempotent
        self.assertEqual(self._net(self.zero), D('120'))

    def test_command_two_claims_only_stale_row_moves(self):
        stale = self._run(self.zero)
        self._motalba_edit(stale, '100', '120')
        other = _claim(_sub('جهة 2'), date(2026, 11, 1), date(2026, 11, 30))
        current = _rx(other, net=120, softech_net=120, docno=945668)      # already reflects the run
        call_command('fix_softech_net_after_edits', '--apply', stdout=io.StringIO())
        self.assertEqual((self._net(self.zero), self._net(current)), (D('120'), D('120')))

    def test_command_imported_after_run_is_current(self):
        stale = self._run(self.copay)            # no motalba row recorded at edit time
        m.InsuranceClaim.objects.filter(pk=self.claim.pk).update(
            imported_at=stale.applied_at + timedelta(hours=1))
        out = io.StringIO()
        call_command('fix_softech_net_after_edits', '--apply', stdout=out)
        self.assertEqual(self._net(self.copay), D('90'))
        self.assertIn('already current', out.getvalue())

    def test_command_no_motalba_compares_new_docvalue_else_manual(self):
        cur = self._run(self.zero)               # no motalba row; payable == new receipt net → current
        m.SoftechRepriceEdit.objects.create(run=cur, node='HQ', table='stktransm', row_key={},
                                            field='docvalue', before='80', after='100')
        amb = self._run(self.copay)              # no motalba row, payable ≠ new net → manual review
        m.SoftechRepriceEdit.objects.create(run=amb, node='HQ', table='stktransm', row_key={},
                                            field='docvalue', before='100', after='120')
        out = io.StringIO()
        call_command('fix_softech_net_after_edits', '--apply', stdout=out)
        self.assertIn('للمراجعة اليدوية', out.getvalue())
        self.assertEqual((self._net(self.zero), self._net(self.copay)), (D('100'), D('90')))
        self.assertTrue(m.SoftechRepriceRun.objects.get(pk=cur.pk).payable_adjusted)
        self.assertFalse(m.SoftechRepriceRun.objects.get(pk=amb.pk).payable_adjusted)


# ── SOFTECH motalba payable = own old + Δ (co-pay preserved), recording fakes only ──────────
from django.test import override_settings  # noqa: E402 - section-local imports keep the fakes together

from apps.insurance import line_edit_service as les  # noqa: E402
from apps.tests import test_insurance_line_edit_apply as le_base  # noqa: E402
from apps.tests import test_softech_reprice_guard as rg  # noqa: E402


def _mot_updates(statements):
    return [p for s, p in statements if 'UPDATE' in s and 'motalba' in s]


@override_settings(INSURANCE_SOFTECH_WRITE_ENABLED=True, WRITER_INSTANCE=True)
class RepriceMotalbaCopayTests(TestCase):
    def setUp(self):
        rg.ApplyRepriceLastLineTests.setUp(self)
        # receipt state / payment rows are covered in test_insurance_audit_t1; here: motalba only
        for p in (mock.patch.object(rs, '_state_blocks', return_value=[]),
                  mock.patch.object(rs.rg, 'read_tender_rows', return_value=[])):
            p.start(); self.addCleanup(p.stop)
        self.br.cursor.return_value.rowcount = 1        # every statement hits exactly one row (INS-3)

    def _apply(self, rows):
        self.hq.cursor.return_value.fetchall.return_value = rows
        self.hq.cursor.return_value.rowcount = 1
        rs.apply_reprice(self.claim, '931120', '160', {'111062': '240'}, confirm=True,
                         reason='تصحيح السعر للمرجع المعتمد')
        calls = self.hq.cursor.return_value.execute.call_args_list
        return _mot_updates([(str(c.args[0]), list(c.args[1])) for c in calls])

    def test_two_rows_each_from_own_old_value_copay_kept(self):
        # header docvalue 2435.63 / docvalue1 2851 (rg.RECEIPTS); copay row 2000 < 2435.63
        ups = self._apply([('5', D('2000'), D('2851')), ('6', D('2435.63'), D('2851'))])
        run = m.SoftechRepriceRun.objects.get()
        hdr = run.edits.get(node='HQ', table='stktransm', field='docvalue')
        nd = D(hdr.after) - D(hdr.before)          # the receipt's own net change
        self.assertNotEqual(nd, 0)
        self.assertEqual(len(ups), 2)
        by_no = {p[-3]: p for p in ups}
        self.assertAlmostEqual(by_no['5'][0], float(D('2000') + nd), places=2)   # co-pay kept
        self.assertAlmostEqual(by_no['6'][0], float(D('2435.63') + nd), places=2)  # == new docvalue
        edits = run.edits.filter(table='motalba', field='docvaluerequired')
        self.assertEqual({(e.row_key['motalbano'], e.before) for e in edits},
                         {('5', '2000'), ('6', '2435.63')})

    def test_compare_and_set_params_and_refusal(self):
        ups = self._apply([('5', D('2000'), D('2851'))])
        self.assertEqual(ups[0][-2:], [2000.0, 2851.0])          # values read, in the WHERE
        m.SoftechRepriceRun.objects.all().delete()
        self.hq.cursor.return_value.fetchall.return_value = [('5', D('2000'), D('2851'))]

        def ex(sql, params=None):                # the row changed in SOFTECH since it was read
            self.hq.cursor.return_value.rowcount = 0 if 'UPDATE SOFTECHDB9.dbo.motalba' in sql else 1
        self.hq.cursor.return_value.execute.side_effect = ex
        with self.assertRaises(rs.RepriceError):
            rs.apply_reprice(self.claim, '931120', '160', {'111062': '240'}, confirm=True,
                             reason='تصحيح السعر للمرجع المعتمد')
        self.assertTrue(self.hq.rollback.called)
        self.assertEqual(m.SoftechRepriceRun.objects.get().status, m.SoftechRepriceRun.STATUS_FAILED)

    def test_revert_restores_each_row(self):
        self._apply([('5', D('2000'), D('2851')), ('6', D('2435.63'), D('2851'))])
        run = m.SoftechRepriceRun.objects.get()
        self.hq.cursor.return_value.execute.reset_mock()
        with mock.patch.object(rs, '_refuse_under_line_edit'), \
                mock.patch.object(rs, '_open_branch', return_value=self.br):
            rs.revert_run(run)
        calls = [(str(c.args[0]), list(c.args[1]))
                 for c in self.hq.cursor.return_value.execute.call_args_list]
        req = {p[-1]: p[0] for s, p in calls if 'motalba' in s and 'docvaluerequired' in s}
        self.assertEqual(req, {'5': 2000.0, '6': 2435.63})
        self.assertTrue(all('motalbano=CONVERT(int,?)' in s for s, p in calls if 'motalba' in s))


class LineEditMotalbaCopayTests(TestCase):
    setUp = le_base.LineApplyTests.setUp
    tearDown = le_base.LineApplyTests.tearDown
    _plan = le_base.LineApplyTests._plan
    _apply = le_base.LineApplyTests._apply
    REPLACE = le_base.LineApplyTests.REPLACE

    @override_settings(**le_base.ON)
    def test_copay_and_zero_copay_rows(self):
        h = self.hq.header
        self.hq.motalba = [{'motalbano': '77', 'docvaluerequired': h['docvalue'] - 10,
                            'docvalue_grandtotal': h['docvalue1']},
                           {'motalbano': '78', 'docvaluerequired': h['docvalue'],
                            'docvalue_grandtotal': h['docvalue1']}]
        res = self._apply(self._plan(self.REPLACE), confirm='#' + le_base.DOCNO)
        run = m.SoftechLineEditRun.objects.get(pk=res['run_id'])
        nd = run.net_delta
        ups = {p[-3]: p for p in _mot_updates(self.hq.statements)}
        self.assertEqual(set(ups), {'77', '78'})
        new_dv = float(D(run.before_image['header_new']['docvalue']))
        self.assertAlmostEqual(ups['78'][0], new_dv, places=2)                 # zero co-pay
        self.assertAlmostEqual(ups['77'][0], new_dv - 10, places=2)            # co-pay of 10 kept
        self.assertAlmostEqual(ups['77'][0], float(h['docvalue'] - 10 + nd), places=2)
        self.assertEqual(run.before_image['motalba_rule'], 'old_plus_delta')
        self.assertTrue(all('motalbano=CONVERT(int,?) AND docvaluerequired=?' in s
                            for s, p in self.hq.statements if 'UPDATE' in s and 'motalba' in s))
        self.assertEqual(ups['77'][-2:], [float(h['docvalue'] - 10), float(h['docvalue1'])])  # CAS
        self.assertIsNotNone(les.motalba_new_values)
