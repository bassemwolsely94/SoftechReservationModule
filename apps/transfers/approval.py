"""
apps/transfers/approval.py — who may prepare and who may approve a branch transfer.

Two people: whoever prepared a request can never approve it (enforced here, server side).
Approvers: roles flagged ``transfer_approver`` approve any branch; a SOFTECH pharmacy
manager (group in settings.TRANSFER_APPROVER_ERP_GROUPS, default 11) approves only the
transfers LEAVING their own branch, and only when their home branch in this system and
their SOFTECH branch both exist and agree.
"""
from django.conf import settings

from apps.purchasing.access import erp_group_of
from apps.users import roles

REASON_NOT_MANAGER = 'ليس ضمن مديري الصيدليات'
REASON_NO_HOME = 'لا يوجد فرع أساسي في النظام'
REASON_NO_ERP_BRANCH = 'فرع سوفتك غير محدد (−1)'
REASON_PREPARER = 'شارك في تجهيز هذا التحويل — لا يمكنه اعتماده'
REASON_OWN_BRANCH_ONLY = 'يعتمد مدير الصيدلية تحويلات فرعه الخارجة فقط'


def approver_groups() -> set:
    raw = getattr(settings, 'TRANSFER_APPROVER_ERP_GROUPS', '11')
    if isinstance(raw, (list, tuple, set)):
        return {str(g).strip() for g in raw if str(g).strip()}
    return {g.strip() for g in str(raw).split(',') if g.strip()}


def _erp_branch_code(user) -> str:
    """The SOFTECH branch code of the user's ERPUser row ('' when missing or '-1')."""
    from apps.users.models import ERPUser
    profile = getattr(user, 'staff_profile', None)
    erp = getattr(profile, 'erp_user', None) if profile else None
    if erp is None:
        codes = {str(user.username).strip()}
        if profile:
            codes |= {str(profile.softech_user_id or '').strip(), str(profile.softech_username or '').strip()}
        codes.discard('')
        erp = ERPUser.objects.filter(username__in=codes).order_by('-is_active').first()
    code = str(getattr(erp, 'branch_code', '') or '').strip()
    return '' if code == '-1' else code


def manager_branch(user):
    """(softech branch code, '') for a pharmacy manager whose home branch equals their SOFTECH
    branch; otherwise (None, Arabic reason)."""
    if erp_group_of(user) not in approver_groups():
        return None, REASON_NOT_MANAGER
    profile = getattr(user, 'staff_profile', None)
    home = getattr(profile, 'branch', None) if profile else None
    if home is None:
        return None, REASON_NO_HOME
    erp_code = _erp_branch_code(user)
    if not erp_code:
        return None, REASON_NO_ERP_BRANCH
    home_code = str(home.softech_branch_id or '').strip()
    if home_code != erp_code:
        return None, f'فرعك في النظام ({home_code}) يختلف عن فرعك في سوفتك ({erp_code})'
    return erp_code, ''


def can_prepare(profile) -> bool:
    return bool(profile and getattr(profile, 'role', None) in roles.TRANSFER_PREPARER_ROLES)


def preparer_ids(tr) -> set:
    """Everyone who took part in preparing `tr` in its CURRENT cycle (since it last entered draft /
    needs_revision): whoever saved lots, whoever submitted. `preparer_ids` is reset when a revision is
    requested; the submitter (`prepared_by`, overwritten at every submit) is always counted."""
    ids = {int(i) for i in (getattr(tr, 'preparer_ids', None) or [])}
    prepared_by_id = getattr(tr, 'prepared_by_id', None)
    if prepared_by_id is None and getattr(tr, 'prepared_by', None) is not None:
        prepared_by_id = tr.prepared_by.pk
    if prepared_by_id is not None:
        ids.add(prepared_by_id)
    return ids


def note_preparer(tr, profile) -> None:
    """Record that `profile` worked on the lots / submitted `tr` in this cycle (saves the field)."""
    if profile is None:
        return
    ids = [int(i) for i in (tr.preparer_ids or [])]
    if profile.pk not in ids:
        ids.append(profile.pk)
    tr.preparer_ids = ids
    tr.save(update_fields=['preparer_ids'])


def approve_refusal(user, tr):
    """None when `user` may approve transfer request `tr`, else the Arabic reason."""
    profile = getattr(user, 'staff_profile', None)
    if profile is not None and profile.pk in preparer_ids(tr):
        return REASON_PREPARER
    return approver_refusal(user, tr)


def approver_refusal(user, tr):
    """The approver half of approve_refusal (role / sending-branch manager), WITHOUT the two-person rule:
    who may also cancel a packed transfer (owner decision M5 2026-11-29)."""
    profile = getattr(user, 'staff_profile', None)
    if profile is not None and profile.role in roles.TRANSFER_APPROVER_ROLES:
        return None
    code, reason = manager_branch(user)
    if code is None:
        return reason
    supplying = getattr(tr, 'supplying_branch', None)
    if code != str(getattr(supplying, 'softech_branch_id', '') or '').strip():
        return REASON_OWN_BRANCH_ONLY
    return None


def may_pack(profile, tr) -> bool:
    """Who may pack (and retry a direct write): the HQ pack roles or staff of the SENDING branch."""
    return bool(profile and (profile.role in roles.TRANSFER_PACK_HQ_ROLES
                             or (profile.branch_id and profile.branch_id == tr.supplying_branch_id)))
