"""Non-destructive SOFTECH line/date edit overlay substituted on read."""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from apps.insurance import models as m
from apps.insurance.invoice_builder import _effective_rx_values, build_invoice_dataset
from apps.insurance.line_overlay import (
    active_date_overlays, active_rx_value_overlays, effective_docdate)


def _claim():
    c = m.InsuranceClient.objects.create(name='جهة أ')
    sub = m.InsuranceSubClient.objects.create(client=c, name='العاملين')
    return m.InsuranceClaim.objects.create(
        claim_number='MT-OV-1', subclient=sub,
        period_from=date(2026, 10, 1), period_to=date(2026, 10, 31),
        applied_local_disc_pct=Decimal('10'), applied_imported_disc_pct=Decimal('10'),
        applied_tarsia_disc_pct=Decimal('10'))


def _rx(claim, docno='925046', branch='160', d=date(2026, 10, 2)):
    return m.InsuranceClaimPrescription.objects.create(
        claim=claim, softech_docnumber=docno, softech_branchcode=branch, softech_doccode='115',
        softech_docdate=d, sequence=1, local_before=Decimal('100'), gross_before=Decimal('100'),
        total_discount=Decimal('10'), local_discount=Decimal('10'), net_after=Decimal('90'))


def _line_run(claim, values, **kw):
    return m.SoftechLineEditRun.objects.create(
        claim=claim, docnumber='925046', branchcode='160', ops=[], before_image={},
        overlay_rx_values=values, **kw)


OV = {'925046|160': {'local_before': '150.00', 'imported_before': '0', 'tarsia_before': '0', 'net': '135.00'}}


class OverlayTests(TestCase):
    def test_active_rx_value_overlays_reads_runs(self):
        c = _claim()
        _line_run(c, OV)
        _line_run(c, {'1|2': {'local_before': '1', 'net': '1'}}, overlay_active=False)
        _line_run(c, {'3|4': {'local_before': '1', 'net': '1'}}, status='reverted')
        out = active_rx_value_overlays(c)
        self.assertEqual(list(out), [('925046', '160')])
        self.assertEqual(out[('925046', '160')]['net'], Decimal('135.00'))

    def test_effective_docdate_prefers_overlay(self):
        c = _claim()
        rx = _rx(c)
        self.assertEqual(effective_docdate(rx, {}), date(2026, 10, 2))
        m.SoftechDateEditRun.objects.create(
            claim=c, docnumber='925046', branchcode='160',
            old_date=date(2026, 10, 2), new_date=date(2026, 10, 9))
        ov = active_date_overlays(c)
        self.assertEqual(effective_docdate(rx, ov), date(2026, 10, 9))

    def test_effective_rx_values_substitutes_overlay(self):
        c = _claim()
        rx = _rx(c)
        base = _effective_rx_values(rx, c)
        self.assertEqual(Decimal(str(base['net_after'])), Decimal('90'))
        _line_run(c, OV)
        c = m.InsuranceClaim.objects.get(pk=c.pk)
        rx = c.prescriptions.get()
        eff = _effective_rx_values(rx, c)
        self.assertEqual(Decimal(str(eff['net_after'])), Decimal('135.00'))
        self.assertEqual(Decimal(str(eff['local_before'])), Decimal('150.00'))
        rx.refresh_from_db()
        self.assertEqual(rx.net_after, Decimal('90'))          # stored row untouched
        m.SoftechLineEditRun.objects.update(overlay_active=False)
        c = m.InsuranceClaim.objects.get(pk=c.pk)
        self.assertEqual(Decimal(str(_effective_rx_values(c.prescriptions.get(), c)['net_after'])), Decimal('90'))

    def test_effective_rx_values_overlay_ignored_when_adjustment_present(self):
        c = _claim()
        rx = _rx(c)
        m.InsuranceClaimAdjustment.objects.create(prescription=rx, net_override=Decimal('77'), reason='x')
        _line_run(c, OV)
        c = m.InsuranceClaim.objects.get(pk=c.pk)
        eff = _effective_rx_values(c.prescriptions.get(), c)
        self.assertEqual(Decimal(str(eff['net_after'])), Decimal('77'))

    def test_day_grouping_uses_effective_date(self):
        c = _claim()
        _rx(c)
        m.SoftechDateEditRun.objects.create(
            claim=c, docnumber='925046', branchcode='160',
            old_date=date(2026, 10, 2), new_date=date(2026, 10, 9))
        ds = build_invoice_dataset(c)
        self.assertEqual([d['date'] for d in ds['days']], ['2026-10-09'])
        self.assertEqual(ds['days'][0]['prescriptions'][0]['date'], '2026-10-09')
