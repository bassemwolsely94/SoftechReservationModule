"""One-off backfill: bring our stored SOFTECH payable (InsuranceClaimPrescription.softech_net) in
step with every still-APPLIED re-price / line-edit run not yet reflected (payable_adjusted=False).
Our Postgres only — no SOFTECH I/O.  Dry-run by default; --apply writes exactly what it prints.

Per prescription row, per run (oldest first):
  * claim imported AFTER the run            -> already includes the run's delta;
  * run recorded the motalba payable it wrote and the row equals it -> already current;
  * run recorded motalba rows               -> shift by delta (own old + delta, co-pay kept);
  * run recorded NO motalba rows: row equals the run's new receipt net -> current; otherwise
    AMBIGUOUS -> listed under «للمراجعة اليدوية», and its whole receipt is left untouched.
A receipt is applied (rows set + its runs flagged) only when none of its rows is ambiguous, so
re-running never shifts twice.
"""
from collections import defaultdict
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.insurance.models import (InsuranceClaimPrescription, SoftechLineEditRun,
                                   SoftechRepriceEdit, SoftechRepriceRun)


def _dec(v):
    try:
        return Decimal(str(v)).quantize(Decimal('0.01'))
    except Exception:
        return None


def _after_required(run):
    """Set of SOFTECH motalba payables this run wrote (empty = no motalba row at edit time).
    Since 2026-12-02 each row = its own old + delta; older runs wrote the full docvalue."""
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


def _new_docvalue(run):
    """The receipt's net after the run, as recorded (None when unknown)."""
    if isinstance(run, SoftechRepriceRun):
        a = (SoftechRepriceEdit.objects.filter(run=run, node='HQ', table='stktransm', field='docvalue')
             .values_list('after', flat=True).first())
        return _dec(a) if a else None
    hdr = (run.before_image or {}).get('header_new') or {}
    return _dec(hdr['docvalue']) if 'docvalue' in hdr else None


def plan_row(old, imported_at, runs):
    """(new value, ambiguous reason or None) for one prescription row."""
    new = Decimal(str(old))
    for r in runs:
        if imported_at and r.applied_at and imported_at > r.applied_at:
            continue
        after = _after_required(r)
        if after:
            if new not in after:
                new += Decimal(str(r.net_delta or 0))
            continue
        if _new_docvalue(r) == new:
            continue
        return new, f'{type(r).__name__}#{r.pk}: no motalba row recorded and payable != new net'
    return new, None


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

        shifted, manual, total = 0, [], Decimal('0')
        for (doc, br), rs in sorted(by_receipt.items()):
            rows = list(InsuranceClaimPrescription.objects.filter(
                softech_docnumber=doc, softech_branchcode=br, softech_net__isnull=False)
                .values_list('id', 'claim_id', 'softech_net', 'claim__imported_at'))
            labels = [f'{type(r).__name__[7:11]}#{r.pk}' for r in rs]
            planned, ambiguous = [], False
            for rid, cid, old, imp in rows:
                new, why = plan_row(old, imp, rs)
                if why:
                    ambiguous = True
                    manual.append(f'{doc}/{br} claim {cid} rx {rid}: {old}  - {why}')
                    continue
                planned.append((rid, cid, old, new))
            held = '  [held: receipt has a row for manual review]' if ambiguous else ''
            for rid, cid, old, new in planned:
                tag = '' if new != old else '  (already current)'
                self.stdout.write(f'{doc}/{br} claim {cid} rx {rid}: {old} → {new}{tag}  runs {labels}{held}')
            if ambiguous:
                continue
            total += sum((Decimal(str(n)) - Decimal(str(o)) for _r, _c, o, n in planned), Decimal('0'))
            if do:
                with transaction.atomic():
                    flips = sum(type(r).objects.filter(pk=r.pk, payable_adjusted=False)
                                .update(payable_adjusted=True) for r in rs)
                    if flips != len(rs):        # another process got here first - leave it
                        transaction.set_rollback(True)
                        continue
                    for rid, _c, old, new in planned:
                        if new != old:
                            InsuranceClaimPrescription.objects.filter(pk=rid, softech_net=old).update(
                                softech_net=new)
                            shifted += 1
        if manual:
            self.stdout.write('للمراجعة اليدوية (not applied):')
            for line in manual:
                self.stdout.write('  ' + line)
        mode = 'APPLIED' if do else 'DRY-RUN (nothing written; use --apply)'
        self.stdout.write(f'{mode}: {len(by_receipt)} receipt(s), {len(runs)} run(s), '
                          f'total payable shift {total}; rows shifted {shifted}, '
                          f'manual review {len(manual)}')
