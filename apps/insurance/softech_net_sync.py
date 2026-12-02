"""Keep InsuranceClaimPrescription.softech_net (SOFTECH's motalba payable captured at import) in
step with OUR OWN SOFTECH edits (re-price runs + line-edit runs).  Our DB only — no SOFTECH I/O.

The payable moves by the edit's net change (apply: += net_delta, revert: -= net_delta), so a
genuine patient co-pay (payable < sales net) is preserved exactly, and a zero-copay receipt ends
at the new sales net.  Each run carries `payable_adjusted`: the flip and the row update happen in
one transaction, guarded on the flag, so a retry never adjusts twice and a revert only undoes an
adjustment that was actually made.
"""
import logging
from decimal import Decimal

from django.db import transaction
from django.db.models import F

logger = logging.getLogger(__name__)


def _rows(run):
    from .models import InsuranceClaimPrescription
    return InsuranceClaimPrescription.objects.filter(
        softech_docnumber=str(run.docnumber).strip(),
        softech_branchcode=str(run.branchcode).strip(),
        softech_net__isnull=False)


def _shift(run, apply):
    delta = Decimal(str(run.net_delta or 0))
    if '_bonusqty_backfill' in (getattr(run, 'new_prices', None) or {}):
        delta = Decimal('0')      # display-only fix, no net change
    model = type(run)
    with transaction.atomic():
        flipped = model.objects.filter(pk=run.pk, payable_adjusted=not apply).update(
            payable_adjusted=apply)
        if not flipped:
            return 0
        run.payable_adjusted = apply
        if delta == 0:
            return 0
        return _rows(run).update(softech_net=F('softech_net') + (delta if apply else -delta))


def adjust_on_apply(run):
    """softech_net += net_delta, once per run.  Returns rows touched."""
    return _shift(run, True)


def adjust_on_revert(run):
    """softech_net -= net_delta, only if this run's apply adjustment was made."""
    return _shift(run, False)


def safe_adjust(run, apply):
    """Post-commit wrapper: never raises; returns a warning string or None."""
    try:
        _shift(run, apply)
        return None
    except Exception as e:  # SOFTECH is already committed — a warning, never a failed write
        logger.exception('run #%s: stored SOFTECH payable adjust failed', run.pk)
        return f'post-commit payable: {str(e)[:300]}'
