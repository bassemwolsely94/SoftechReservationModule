"""Per-branch writer gates under the global writer flags (config/writers.py).

The global flag is the master: a branch gate can only narrow it, never widen it.
Switching on is an admin act with a reason (the first one also needs the owner's
sign-off); switching off is open to the system itself (parity difference found).
"""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.models import AuditLog
from config.writers import writer_allowed

from .models import WriterBranchGate


class GateClosed(Exception):
    pass


def branch_writer_allowed(flag: str, branch_code: str) -> bool:
    """Global flag (KeyError if unregistered) AND the branch gate row is on."""
    if not writer_allowed(flag):
        return False
    return WriterBranchGate.objects.filter(
        flag=flag, branch__softech_branch_id=branch_code, is_on=True).exists()


def assert_gate_open(flag: str, branch_code: str) -> None:
    if not branch_writer_allowed(flag, branch_code):
        raise GateClosed(f'بوابة الكتابة مغلقة للفرع {branch_code} ({flag}) — لا يمكن الترحيل إلى SOFTECH.')


def _locked_gate(flag, branch_code):
    from apps.branches.models import Branch
    try:
        branch = Branch.objects.get(softech_branch_id=branch_code)
    except Branch.DoesNotExist:
        raise ValidationError(f'الفرع {branch_code} غير موجود.')
    WriterBranchGate.objects.get_or_create(flag=flag, branch=branch)
    return WriterBranchGate.objects.select_for_update().get(flag=flag, branch=branch)


def _iso(dt):
    return dt.isoformat() if dt else None


def _apply(gate, new_on, by, reason, action, *, old_signed_off=None, owner_signed_off=None):
    old = gate.is_on
    gate.is_on = new_on
    gate.reason = reason
    gate.changed_by = by
    gate.save()
    changes = {'is_on': [old, new_on]}
    extra = {'flag': gate.flag, 'branch_code': gate.branch.softech_branch_id}
    if owner_signed_off is not None:  # switch-on only: record the owner's sign-off on the audit row
        changes['signed_off_at'] = [_iso(old_signed_off), _iso(gate.signed_off_at)]
        extra['owner_signed_off'] = owner_signed_off
    AuditLog.log(action, user=by, obj=gate, changes=changes, extra=extra, note=reason)
    return gate


def switch_on(flag, branch_code, *, by, reason, owner_signed_off=False):
    from config.writers import WRITER_FLAGS
    if flag not in WRITER_FLAGS:
        raise KeyError(f'{flag} is not a registered SOFTECH writer flag')
    if by is None or not by.is_admin:
        raise PermissionDenied('تشغيل بوابة الكتابة للمدير فقط.')
    if not (reason or '').strip():
        raise ValidationError('سبب التشغيل مطلوب.')
    with transaction.atomic():
        gate = _locked_gate(flag, branch_code)
        old_signed_off = gate.signed_off_at
        if gate.signed_off_at is None:
            if not owner_signed_off:
                raise ValidationError('أول تشغيل لهذه البوابة يحتاج اعتماد المالك.')
            gate.signed_off_at = timezone.now()
        return _apply(gate, True, by, reason.strip(), 'writer_gate_on',
                      old_signed_off=old_signed_off, owner_signed_off=bool(owner_signed_off))


def switch_off(flag, branch_code, *, reason, by=None):
    from config.writers import WRITER_FLAGS
    if flag not in WRITER_FLAGS:
        raise KeyError(f'{flag} is not a registered SOFTECH writer flag')
    with transaction.atomic():
        gate = _locked_gate(flag, branch_code)
        return _apply(gate, False, by, (reason or '').strip(), 'writer_gate_off')
