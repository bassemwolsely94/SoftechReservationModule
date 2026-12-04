"""Needy-branch proposals (ISR network plan, phase 2): read-only open-claims helpers.

PG only - no SOFTECH access. Both helpers run a fixed, small number of queries however many codes are asked.
"""
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from apps.purchasing.models import IsrPush
from apps.supply.engine.commitments import OPEN_TRANSFER_STATUSES

_OPEN_ISR = (IsrPush.STATUS_PROPOSED, IsrPush.STATUS_APPROVED)
# Once a transfer is in SOFTECH (125) the donor's stock is already lowered: counting it again would double-subtract.
_OPEN_TRANSFER = tuple(s for s in OPEN_TRANSFER_STATUSES if s != 'sent_to_erp')


def _codes_in(lines, wanted):
    for ln in lines or []:
        c = str((ln or {}).get('itemcode', '')).strip()
        if c in wanted:
            yield c, ln


def open_to_branch(branch_code: str, codes: list[str]) -> set[str]:
    """Item codes already on their way to `branch_code`: a proposed/approved ISR (any kind), a recently pushed ISR
    (no ISR-issued mirror exists, so the freshness window stands in for "not yet issued"), or an open transfer
    request/draft (not yet sent to the ERP)."""
    from apps.purchasing.in_transit import max_age_days
    from apps.transfers.models import TransferRequestItem

    wanted = {str(c) for c in codes}
    if not wanted:
        return set()
    branch_code = str(branch_code)
    cutoff = timezone.now() - timedelta(days=max_age_days())
    found = set()
    pushes = IsrPush.objects.filter(dest_branchcode=branch_code).filter(
        Q(status__in=_OPEN_ISR) | Q(status=IsrPush.STATUS_PUSHED, pushed_at__gte=cutoff)
    ).values_list('lines_snapshot', flat=True)
    for lines in pushes:
        found.update(c for c, _ in _codes_in(lines, wanted))
    found.update(
        TransferRequestItem.objects.filter(
            request__requesting_branch__softech_branch_id=branch_code,
            request__status__in=_OPEN_TRANSFER, item__softech_id__in=wanted,
        ).values_list('item__softech_id', flat=True))
    return found


def open_outgoing(branch_code: str, codes: list[str]) -> dict[str, float]:
    """Qty `branch_code` has already promised to send, per item: open transfer lines it supplies plus its
    proposed/approved branch-to-HQ ISR returns.
    Same open-transfer status set as open_to_branch (sent_to_erp is excluded)."""
    from apps.transfers.models import TransferRequestItem

    wanted = {str(c) for c in codes}
    out: dict[str, float] = {}
    if not wanted:
        return out
    branch_code = str(branch_code)
    lines = TransferRequestItem.objects.filter(
        request__supplying_branch__softech_branch_id=branch_code,
        request__status__in=_OPEN_TRANSFER, item__softech_id__in=wanted,
    ).select_related('item')
    for li in lines:
        out[li.item.softech_id] = out.get(li.item.softech_id, 0.0) + float(li.effective_qty or 0)
    pushes = IsrPush.objects.filter(
        branchcode=branch_code, kind=IsrPush.KIND_BRANCH_TO_HQ, status__in=_OPEN_ISR,
    ).values_list('lines_snapshot', flat=True)
    for snap in pushes:
        for c, ln in _codes_in(snap, wanted):
            out[c] = out.get(c, 0.0) + float(ln.get('itemqty') or 0)
    return out
