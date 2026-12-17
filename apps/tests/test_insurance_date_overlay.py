"""
Date-edit parity (spec 5.10): an applied SOFTECH date edit is mirrored on our documents as an
overlay; the revert offers SOFTECH-only / both; plus the cross-edit guard that refuses a
re-price / date revert while a line edit is applied on the same receipt.

SOFTECH is faked throughout (recording connections) — nothing opens a real node.
"""
from datetime import date
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.insurance import date_service as ds
from apps.insurance import models as m
from apps.insurance import reprice_service as rs
from apps.insurance.line_overlay import active_date_overlays
from apps.insurance.reprice_service import RepriceError
from apps.tests.test_insurance_r7 import API, InsuranceR7Base, mk_claim

ON = dict(INSURANCE_SOFTECH_WRITE_ENABLED=True, WRITER_INSTANCE=True)
DOCNO, BRANCH = '936034', '160'
OLD, NEW = date(2026, 10, 30), date(2026, 10, 28)     # within the 3-day back limit (INS-6)
CLEAN_STATE = {'docvaluepay': 0, 'returned_lines': 0, 'einv': [], 'return_links': 0,
               'cheque_links': 0, 'negsales_flags': set()}


class _Cur:
    def __init__(self, node):
        self.node, self._row, self.rowcount = node, None, 1

    def execute(self, sql, params=None):
        s = ' '.join(sql.split())
        assert 'stkbal' not in s.lower()
        if s.startswith('SELECT docdate'):
            self._row = (self.node['docdate'],)
        elif s.startswith('SELECT COUNT(*)'):
            self._row = (1,)                    # one line on the receipt
        elif s.startswith('SELECT motalbano'):
            self._row = None
        else:
            if self.node.get('fail'):
                raise RuntimeError('fake SOFTECH failure password=hunter2')
            self.node['writes'].append((s, list(params or [])))

    def fetchone(self):
        return self._row

    def fetchall(self):
        return [self._row] if self._row else []

    def close(self):
        pass


class _Conn:
    def __init__(self, node):
        self.node = node

    def cursor(self):
        return _Cur(self.node)

    def begin(self):
        pass

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


def _claim():
    c = m.InsuranceClient.objects.create(name='ج')
    sub = m.InsuranceSubClient.objects.create(client=c, name='ف')
    claim = m.InsuranceClaim.objects.create(
        claim_number='MT-DO-1', subclient=sub, period_from=date(2026, 10, 1), period_to=date(2026, 10, 31))
    m.InsuranceClaimPrescription.objects.create(
        claim=claim, softech_docnumber=DOCNO, softech_branchcode=BRANCH, softech_doccode='115',
        sequence=1, softech_docdate=OLD, patient_name='مريض')
    return claim


@override_settings(**ON)
class DateOverlayServiceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='do1', password='x')
        self.claim = _claim()
        self.hq = {'docdate': OLD, 'writes': []}
        self.br = {'docdate': OLD, 'writes': []}
        for p in (mock.patch.object(ds, '_hq_conn', side_effect=lambda **k: _Conn(self.hq)),
                  mock.patch.object(ds, '_open_branch', side_effect=lambda *a, **k: _Conn(self.br)),
                  mock.patch.object(timezone, 'localdate', return_value=date(2026, 11, 1)),
                  mock.patch.object(ds.rg, 'read_receipt_state', return_value=dict(CLEAN_STATE))):
            p.start()
            self.addCleanup(p.stop)

    def _apply(self):
        res = ds.apply_date_edit(self.claim, DOCNO, BRANCH, NEW.isoformat(), user=self.user, confirm=True)
        return m.SoftechDateEditRun.objects.get(pk=res['run_id'])

    def test_date_apply_activates_overlay(self):
        run = self._apply()
        self.assertEqual(run.status, 'applied')
        self.assertTrue(run.overlay_active)
        self.assertEqual(active_date_overlays(self.claim), {(DOCNO, BRANCH): NEW})

    def test_date_revert_softech_only_keeps_overlay(self):
        run = self._apply()
        res = ds.revert_date_edit(run, target='softech', user=self.user)
        run.refresh_from_db()
        self.assertEqual(run.status, 'reverted')
        self.assertTrue(run.overlay_active and res['overlay_active'])
        self.assertIsNone(run.overlay_reverted_at)
        self.assertEqual(active_date_overlays(self.claim), {(DOCNO, BRANCH): NEW})
        self.assertTrue(any('20261030' in p for _s, p in self.hq['writes']))   # SOFTECH restored

    def test_date_revert_both_deactivates_overlay(self):
        run = self._apply()
        ds.revert_date_edit(run, target='both', user=self.user)
        run.refresh_from_db()
        self.assertEqual(run.status, 'reverted')
        self.assertFalse(run.overlay_active)
        self.assertIsNotNone(run.overlay_reverted_at)
        self.assertEqual(active_date_overlays(self.claim), {})

    def test_revert_overlay_standalone_after_softech_revert(self):
        run = self._apply()
        ds.revert_date_edit(run, target='softech')
        n = len(self.hq['writes'])
        ds.revert_date_overlay(run, user=self.user)
        run.refresh_from_db()
        self.assertFalse(run.overlay_active)
        self.assertEqual(len(self.hq['writes']), n)                           # no SOFTECH I/O
        with self.assertRaises(RepriceError):
            ds.revert_date_overlay(run)

    def test_reapply_retires_older_date_overlay(self):
        a = self._apply()
        ds.revert_date_edit(a, target='softech', user=self.user)
        b = self._apply()
        a.refresh_from_db()
        self.assertFalse(a.overlay_active)
        self.assertIsNotNone(a.overlay_reverted_at)
        self.assertEqual(list(m.SoftechDateEditRun.objects.filter(overlay_active=True)
                              .values_list('pk', flat=True)), [b.pk])
        ds.revert_date_edit(b, target='both', user=self.user)
        self.assertEqual(active_date_overlays(self.claim), {})

    def test_failed_apply_never_overlays(self):
        self.br['fail'] = True
        with self.assertRaises(RuntimeError):
            ds.apply_date_edit(self.claim, DOCNO, BRANCH, NEW.isoformat(), user=self.user, confirm=True)
        run = m.SoftechDateEditRun.objects.get()
        self.assertEqual(run.status, 'failed')
        self.assertFalse(run.overlay_active)
        self.assertNotIn('hunter2', run.error)
        self.assertEqual(active_date_overlays(self.claim), {})

    def test_legacy_migration_turns_overlay_off_then_new_apply_overlays(self):
        import importlib
        from django.apps import apps as global_apps
        mig = importlib.import_module('apps.insurance.migrations.0042_legacy_date_runs_overlay_off')
        mk = m.SoftechDateEditRun.objects.create
        applied = mk(claim=self.claim, docnumber='1', branchcode=BRANCH, old_date=OLD, new_date=NEW)
        rev_at = timezone.now()
        reverted = mk(claim=self.claim, docnumber='2', branchcode=BRANCH, old_date=OLD, new_date=NEW,
                      status='reverted', reverted_at=rev_at)
        failed = mk(claim=self.claim, docnumber='3', branchcode=BRANCH, old_date=OLD, new_date=NEW,
                    status='failed')
        line = m.SoftechLineEditRun.objects.create(claim=self.claim, docnumber='4', branchcode=BRANCH,
                                                   ops=[], before_image={}, status='applied')
        mig.legacy_overlay_off(global_apps, None)
        for r in (applied, reverted, failed):
            r.refresh_from_db()
            self.assertFalse(r.overlay_active)
        self.assertEqual(reverted.overlay_reverted_at, rev_at)
        self.assertIsNone(applied.overlay_reverted_at)
        line.refresh_from_db()
        self.assertTrue(line.overlay_active)                                  # date runs only
        self.assertEqual(active_date_overlays(self.claim), {})
        run = self._apply()                                                    # post-deploy apply
        self.assertTrue(run.overlay_active)
        self.assertEqual(active_date_overlays(self.claim), {(DOCNO, BRANCH): NEW})

    def test_revert_bad_target_refused(self):
        run = self._apply()
        with self.assertRaises(RepriceError):
            ds.revert_date_edit(run, target='ours')
        run.refresh_from_db()
        self.assertEqual(run.status, 'applied')

    def test_discrepancy_docdate_uses_overlay(self):
        from apps.insurance.line_overlay import effective_docdate, overlays_for
        self._apply()
        rx = self.claim.prescriptions.get()
        self.assertEqual(effective_docdate(rx, overlays_for(self.claim)[1]), NEW)

    # ── cross-edit guard ────────────────────────────────────────────────────

    def _line_run(self, status='applied'):
        return m.SoftechLineEditRun.objects.create(
            claim=self.claim, docnumber=DOCNO, branchcode=BRANCH, doccode='115',
            ops=[], before_image={}, status=status)

    def test_date_revert_refused_under_applied_line_edit(self):
        run = self._apply()
        for st in ('applied', 'applying'):
            le = self._line_run(st)
            n = len(self.hq['writes'])
            with self.assertRaisesRegex(RepriceError, f'#{le.pk}'):
                ds.revert_date_edit(run, target='both')
            self.assertEqual(len(self.hq['writes']), n)
            run.refresh_from_db()
            self.assertEqual(run.status, 'applied')
            le.delete()
        self._line_run('reverted')                                            # a reverted one does not block
        ds.revert_date_edit(run, target='both')


@override_settings(**ON)
class RepriceRevertGuardTests(TestCase):
    def setUp(self):
        self.claim = _claim()
        self.run = m.SoftechRepriceRun.objects.create(
            claim=self.claim, docnumber=DOCNO, branchcode=BRANCH, status='applied')

    def test_revert_run_refused_under_applied_line_edit(self):
        le = m.SoftechLineEditRun.objects.create(
            claim=self.claim, docnumber=DOCNO, branchcode=BRANCH, doccode='115',
            ops=[], before_image={}, status='applied')
        with mock.patch.object(rs, '_hq_conn') as hq:
            with self.assertRaisesRegex(RepriceError, f'#{le.pk}'):
                rs.revert_run(self.run)
            hq.assert_not_called()
        self.run.refresh_from_db()
        self.assertEqual(self.run.status, 'applied')

    def test_revert_plan_reports_refusal(self):
        plan = m.SoftechWritePlan.objects.create(claim=self.claim, source='receipt', plan=[],
                                                 status=m.SoftechWritePlan.STATUS_APPLIED)
        self.run.plan = plan
        self.run.save(update_fields=['plan'])
        m.SoftechLineEditRun.objects.create(
            claim=self.claim, docnumber=DOCNO, branchcode=BRANCH, doccode='115',
            ops=[], before_image={}, status='applying')
        with mock.patch.object(rs, '_hq_conn') as hq:
            res = rs.revert_plan(plan)
            hq.assert_not_called()
        self.assertEqual(res['reverted'], 0)
        self.assertEqual(res['failed'], 1)
        self.assertIn('#', res['results'][0]['error'])
        plan.refresh_from_db()
        self.assertEqual(plan.status, m.SoftechWritePlan.STATUS_APPLIED)

    def test_other_receipt_line_edit_does_not_block(self):
        m.SoftechLineEditRun.objects.create(
            claim=self.claim, docnumber='999999', branchcode=BRANCH, doccode='115',
            ops=[], before_image={}, status='applied')
        with mock.patch.object(rs, '_revert_locked', return_value={'ok': True}) as rl:
            rs.revert_run(self.run)
        rl.assert_called_once()


class DateOverlayViewTests(InsuranceR7Base):
    def setUp(self):
        super().setUp()
        self.claim = mk_claim(self.sub)
        self.run = m.SoftechDateEditRun.objects.create(
            claim=self.claim, docnumber='9001', branchcode='160', old_date=OLD, new_date=NEW)
        self.base = f'{API}claims/{self.claim.pk}/softech-date/runs/'

    def test_runs_list_exposes_overlay_active(self):
        r = self.api.get(self.base)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIs(r.json()[0]['overlay_active'], True)

    def test_revert_passes_target_and_user(self):
        with mock.patch('apps.insurance.date_service.revert_date_edit',
                        return_value={'reverted': True, 'restored_date': OLD.isoformat()}) as rv:
            r = self.api.post(f'{self.base}{self.run.pk}/revert/', {'target': 'softech'}, format='json')
            self.assertEqual(r.status_code, 200, r.content)
            self.assertEqual(rv.call_args.kwargs['target'], 'softech')
            self.assertIsNotNone(rv.call_args.kwargs['user'])
            r = self.api.post(f'{self.base}{self.run.pk}/revert/', {}, format='json')
            self.assertEqual(rv.call_args.kwargs['target'], 'both')

    def test_revert_bad_target_and_body(self):
        with mock.patch('apps.insurance.date_service.revert_date_edit') as rv:
            r = self.api.post(f'{self.base}{self.run.pk}/revert/', {'target': 'ours'}, format='json')
            self.assertEqual(r.status_code, 400)
            r = self.api.post(f'{self.base}{self.run.pk}/revert/', ['x'], format='json')
            self.assertEqual(r.status_code, 400)
            rv.assert_not_called()

    def test_revert_error_redacted(self):
        with mock.patch('apps.insurance.date_service.revert_date_edit',
                        side_effect=RepriceError('fail password=hunter2')):
            r = self.api.post(f'{self.base}{self.run.pk}/revert/', {'target': 'both'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertNotIn('hunter2', r.json()['error'])

    def test_revert_overlay_endpoint(self):
        self.run.status = 'reverted'
        self.run.save(update_fields=['status'])
        r = self.api.post(f'{self.base}{self.run.pk}/revert-overlay/', {}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.run.refresh_from_db()
        self.assertFalse(self.run.overlay_active)
        r = self.api.post(f'{self.base}{self.run.pk}/revert-overlay/', {}, format='json')
        self.assertEqual(r.status_code, 400)
        r = self.api.post(f'{self.base}999999/revert-overlay/', {}, format='json')
        self.assertEqual(r.status_code, 404)
