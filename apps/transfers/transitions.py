"""One locked, audited status transition for branch transfers (I9).

lock the row -> re-check the guard on the locked copy -> apply the change -> save -> audit,
all in one transaction. A refused or stale call changes nothing and writes no audit row;
anything `apply` raises rolls the whole transition back. Callers send chatter / alerts /
notifications only after this returns.
"""
from typing import Callable

from django.db import transaction

from apps.audit.models import AuditLog

from .models import TransferRequest


class TransitionRefused(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def transition(tr, *, allowed: Callable[[TransferRequest], bool], refusal: str, action: str,
               profile, request, apply: Callable[[TransferRequest], tuple], note: str = ''):
    with transaction.atomic():
        locked = TransferRequest.objects.select_for_update().get(pk=tr.pk)
        if not allowed(locked):
            raise TransitionRefused(400, refusal)
        update_fields, before, after = apply(locked)
        locked.save(update_fields=list(update_fields) + ['updated_at'])
        # AuditLog.log swallows its own errors and returns None: never commit an unaudited change.
        if AuditLog.log(action, user=profile, obj=locked, old_data=before, new_data=after,
                        note=note, request=request) is None:
            raise RuntimeError('audit write failed')
    return locked
