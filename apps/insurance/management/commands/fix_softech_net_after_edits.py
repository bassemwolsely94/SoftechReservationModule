"""One-off backfill: shift our stored SOFTECH payable (InsuranceClaimPrescription.softech_net) by
the net change of every still-APPLIED re-price / line-edit run that has not yet been reflected
(payable_adjusted=False).  Our Postgres only — no SOFTECH I/O.  Dry-run by default.

Idempotent: each run is adjusted once (flag), so re-running does nothing.  A receipt whose stored
payable already equals the run's recorded new motalba payable (e.g. re-imported after the edit)
is only marked, not shifted.
"""
from collections import defaultdict
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.insurance.models import (InsuranceClaimPrescription, SoftechLineEditRun,
                                   SoftechRepriceEdit, SoftechRepriceRun)
from apps.insurance.softech_net_sync import adjust_on_apply


def _dec(v):
    try:
        return Decimal(str(v)).quantize(Decimal('0.01'))
    except Exception:
        return None


def _after_required(run):
    """Set of SOFTECH motalba payables this run wrote, when recorded (else empty).  Since
    2026-12-02 each row = its own old + Δ; older line-edit runs wrote the full docvalue."""
    if isinstance(run, SoftechRepriceRun):
        return {_dec(a) for a in SoftechRepriceEdit.objects.filter(
            run=run, table='motalba', field='docvaluerequired').values_list('after', flat=True) if a}
    img = run.before_image or {}
    if not img.get('motalba'):
        return set()
    if img.get('motalba_rule') == 'old_plus_delta':
        from apps.insurance.line_edit_service import motalba_new_values
        return {req for _no, req, _g in motalba_new_values(img['motalba'], img['header_old'],
                                                           img['header_new'])}
    hdr = img.get('header_new') or {}
    return {_dec(hdr['docvalue'])} if 'docvalue' in hdr else set()


class Command(BaseCommand):
    help = 'Shift stored softech_net by the net delta of applied SOFTECH edits (dry-run default).'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='write the changes (default: dry-run)')

    def handle(self, *args, **opts):
        do = opts['apply']
        runs = list(SoftechRepriceRun.objects.filter(status=SoftechRepriceRun.STATUS_APPLIED,
                                                     payable_adjusted=False)
                    .exclude(new_prices__has_key='_bonusqty_backfill'))
        runs += list(SoftechLineEditRun.objects.filter(status=SoftechLineEditRun.STATUS_APPLIED,
                                                       payable_adjusted=False))
        runs.sort(key=lambda r: (r.applied_at, r.pk))
        by_receipt = defaultdict(list)
        for r in runs:
            by_receipt[(str(r.docnumber).strip(), str(r.branchcode).strip())].append(r)

        changed = marked = 0
        total = Decimal('0')
        for (doc, br), rs in sorted(by_receipt.items()):
            rows = list(InsuranceClaimPrescription.objects.filter(
                softech_docnumber=doc, softech_branchcode=br, softech_net__isnull=False)
                .values_list('id', 'claim_id', 'softech_net'))
            if not rows:
                continue
            for rid, cid, old in rows:
                new = Decimal(str(old))
                for r in rs:
                    after = _after_required(r)
                    if new in after:
                        continue                      # already reflects this run
                    new += Decimal(str(r.net_delta or 0))
                tag = '' if new != old else '  (already current)'
                self.stdout.write(f'{doc}/{br} claim {cid} rx {rid}: {old} → {new}{tag}  '
                                  f'runs {[f"{type(r).__name__[7:11]}#{r.pk}" for r in rs]}')
                total += new - Decimal(str(old))
            if do:
                with transaction.atomic():
                    for r in rs:
                        after = _after_required(r)
                        current = {Decimal(str(x)) for x in InsuranceClaimPrescription.objects.filter(
                            softech_docnumber=doc, softech_branchcode=br, softech_net__isnull=False)
                            .values_list('softech_net', flat=True)}
                        if after and current <= after:
                            type(r).objects.filter(pk=r.pk).update(payable_adjusted=True)
                            marked += 1
                        else:
                            adjust_on_apply(r)
                            changed += 1
        mode = 'APPLIED' if do else 'DRY-RUN (nothing written; use --apply)'
        self.stdout.write(f'{mode}: {len(by_receipt)} receipt(s), {len(runs)} run(s), '
                          f'total payable shift {total}; shifted {changed}, marked-current {marked}')
