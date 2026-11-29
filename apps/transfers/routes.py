"""Route table lookups: how goods go between two branches (direct, or via HQ). Unset = via HQ."""
from apps.transfers.models import TransferRoute

DEFAULT_MODE = TransferRoute.MODE_VIA_HQ


def route_info(from_code: str, to_code: str) -> dict:
    """{'mode', 'is_set'} for an ordered pair of softech_branch_id codes."""
    mode = (TransferRoute.objects
            .filter(from_branch__softech_branch_id=str(from_code), to_branch__softech_branch_id=str(to_code))
            .values_list('mode', flat=True).first())
    return {'mode': mode or DEFAULT_MODE, 'is_set': mode is not None}


def route_for(from_code: str, to_code: str) -> str:
    """'direct' or 'via_hq' (the default when the pair was never set)."""
    return route_info(from_code, to_code)['mode']
