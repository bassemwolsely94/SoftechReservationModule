"""
Non-destructive SOFTECH line-edit / date-edit overlay (read side).

An applied SOFTECH edit is mirrored here as an overlay that is substituted on READ in
invoice_builder._effective_rx_values.  Stored InsuranceClaimPrescription / Line rows
are never mutated.  With no active overlay every function is a no-op.

Overlay values are PRECOMPUTED when the edit is applied (SoftechLineEditRun.overlay_rx_values),
so nothing here classifies items or does money math beyond reading decimals.
"""
import logging
from decimal import Decimal

logger = logging.getLogger(__name__)


def rx_key(docnumber, branchcode):
    return (str(docnumber or ''), str(branchcode or ''))


def active_rx_value_overlays(claim) -> dict:
    """{(docnumber, branchcode): {'local_before','imported_before','tarsia_before','net'}} (Decimals).
    Active = overlay_active on an applied OR SOFTECH-reverted run (spec 5.4: a "SOFTECH only"
    revert keeps our overlay printing); later runs win on the same receipt."""
    from .models import SoftechLineEditRun
    out = {}
    runs = (SoftechLineEditRun.objects
            .filter(claim=claim, overlay_active=True,
                    status__in=[SoftechLineEditRun.STATUS_APPLIED, SoftechLineEditRun.STATUS_REVERTED])
            .order_by('applied_at', 'id'))
    for run in runs:
        for key, vals in (run.overlay_rx_values or {}).items():
            docno, _, branch = str(key).partition('|')
            try:
                out[rx_key(docno, branch)] = {k: Decimal(str(v)) for k, v in vals.items()}
            except Exception:
                logger.warning('ignoring malformed overlay_rx_values entry %r on SoftechLineEditRun #%s',
                               key, run.pk)
                continue   # malformed entry: ignore rather than break documents
    return out


def active_date_overlays(claim) -> dict:
    """{(docnumber, branchcode): date} from overlay_active SoftechDateEditRun rows that are applied
    OR SOFTECH-reverted (a "SOFTECH only" revert keeps our date printing); later runs win."""
    return active_date_overlays_bulk([claim.pk]).get(claim.pk, {})


def active_date_overlays_bulk(claim_ids) -> dict:
    """{claim_id: {(docnumber, branchcode): date}} for many claims in ONE query — same rule as
    active_date_overlays (cross-claim reports must not query per claim)."""
    from .models import SoftechDateEditRun
    out = {}
    runs = (SoftechDateEditRun.objects
            .filter(claim_id__in=list(claim_ids), overlay_active=True,
                    status__in=[SoftechDateEditRun.STATUS_APPLIED, SoftechDateEditRun.STATUS_REVERTED])
            .order_by('id')
            .values_list('claim_id', 'docnumber', 'branchcode', 'new_date'))
    for claim_id, docno, branch, new_date in runs:
        out.setdefault(claim_id, {})[rx_key(docno, branch)] = new_date
    return out


def effective_docdate(rx, date_overlays):
    """The overlaid printed date when present, else the stored softech_docdate."""
    if date_overlays:
        d = date_overlays.get(rx_key(rx.softech_docnumber, rx.softech_branchcode))
        if d is not None:
            return d
    return rx.softech_docdate


def overlays_for(claim) -> tuple:
    """(rx_value_overlays, date_overlays), cached on the claim instance."""
    cached = getattr(claim, '_line_overlay_cache', None)
    if cached is None:
        cached = (active_rx_value_overlays(claim), active_date_overlays(claim))
        claim._line_overlay_cache = cached
    return cached


def clear_overlay_cache(claim):
    if hasattr(claim, '_line_overlay_cache'):
        del claim._line_overlay_cache
