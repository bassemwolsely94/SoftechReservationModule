"""Resolve the SOFTECH user code a staff member posts under.

Indirect POS postings to SOFTECH are attributed to the staff member's own SOFTECH
user code (StaffProfile.softech_user_id). A missing or blank code, or a linked
SOFTECH ERP user that is deactivated, must stop the posting rather than fall back
to someone else's code.
"""
from apps.users.models import StaffProfile


_MISSING_CODE_MESSAGE = (
    'لا يوجد كود مستخدم سوفتك مربوط بحسابك — اطلب من المسؤول إنشاءه وربطه قبل الترحيل.'
)


class NoSoftechUser(Exception):
    pass


def softech_user_code(profile: StaffProfile) -> str:
    code = (profile.softech_user_id or '').strip()
    if not code:
        raise NoSoftechUser(_MISSING_CODE_MESSAGE)
    erp_user = profile.erp_user
    if erp_user is not None and not erp_user.is_active:
        raise NoSoftechUser(_MISSING_CODE_MESSAGE)
    return code
