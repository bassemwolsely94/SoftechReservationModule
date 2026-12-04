"""Role registry: the single source for permission-role keys, labels and attributes.

Must not import Django models (core.branch_scope imports this module).
Derived constants are computed once at import time from ROLES.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Role:
    key: str
    label_ar: str
    label_en: str
    description: str                   # the text shown in ROLE_CHOICES
    all_branches: bool = False         # sees every branch (core.branch_scope)
    mfa_required: bool = True          # new roles default to 2FA (fail closed)
    legacy_rbac_mode: bool = False     # True = follows RBAC_ENFORCEMENT (log/enforce);
                                       # False = matrix always enforced (new roles)
    hq_digest: bool = False            # gets the weekly HQ exception digest when the SystemSetting
                                       # hq_exception_digest_recipients names nobody (C32)
    qa_inspections: bool = False       # works branch QA inspections (/api/qa/, /m/qa) on top of the
                                       # hr grant every role holds for self-service (UAT W2, 2026-11-19)
    branch_lead: bool = False          # default owner of a branch's stock-audit finding tasks when no
                                       # named branch manager exists (C13, apps/stock_audit/assignment.py)
    ap_review: bool = False            # decides A/P reconciliation exceptions and gets the weekly A/P
                                       # review digest (C15, owner 2026-11-19); admin / pharmacist decide
                                       # through the finance approve grant as before
    transfer_approver: bool = False    # approves any branch's inter-branch transfer (apps/transfers/approval.py);
                                       # a SOFTECH «مدير صيدلية» approves only their own branch's outgoing ones
    transfer_preparer: bool = False    # prepares transfer requests (approvers prepare too, derived set)
    transfer_pack_hq: bool = False     # may confirm packing on a branch's behalf
    transfer_route_editor: bool = False  # edits the transfer route / lane settings


ROLES: tuple[Role, ...] = (
    Role('admin', 'مدير النظام', 'Admin', 'Admin — Full Access',
         all_branches=True, mfa_required=True, legacy_rbac_mode=True, qa_inspections=True, hq_digest=True, transfer_approver=True, transfer_pack_hq=True, transfer_route_editor=True),
    Role('call_center', 'كول سنتر', 'Call center', 'Call Center — All Branches',
         all_branches=True, mfa_required=False, legacy_rbac_mode=True),
    Role('pharmacist', 'صيدلاني', 'Pharmacist', 'Pharmacist — Own Branch',
         all_branches=False, mfa_required=False, legacy_rbac_mode=True, qa_inspections=True,
         branch_lead=True, transfer_preparer=True),
    Role('salesperson', 'مندوب مبيعات', 'Salesperson', 'Sales Person — Own Branch',
         all_branches=False, mfa_required=False, legacy_rbac_mode=True, transfer_preparer=True),
    Role('purchasing', 'مشتريات', 'Purchasing', 'Purchasing — HQ Only',
         all_branches=True, mfa_required=True, legacy_rbac_mode=True, transfer_approver=True, transfer_pack_hq=True, transfer_route_editor=True),
    Role('delivery', 'توصيل', 'Delivery', 'Delivery',
         all_branches=False, mfa_required=False, legacy_rbac_mode=True),
    Role('viewer', 'مشاهد فقط', 'Viewer', 'Viewer — Read Only',
         all_branches=False, mfa_required=False, legacy_rbac_mode=True),
    Role('supervisor', 'مشرف', 'Supervisor', 'Supervisor — Call Center Supervisor',
         all_branches=True, mfa_required=True, legacy_rbac_mode=True, qa_inspections=True, transfer_preparer=True),
    Role('quality_manager', 'مدير الجودة', 'Quality manager', 'Quality Manager — QA & Scoring',
         all_branches=True, mfa_required=False, legacy_rbac_mode=True, qa_inspections=True, transfer_approver=True),
    # finance data is company-level (ruling R7, security decision B-1)
    Role('accountant', 'محاسب', 'Accountant', 'Accountant — General Ledger',
         all_branches=True, mfa_required=False, legacy_rbac_mode=True, ap_review=True),
)

ROLE_KEYS: tuple[str, ...] = tuple(r.key for r in ROLES)
ROLE_CHOICES: list[tuple[str, str]] = [(r.key, r.description) for r in ROLES]
ROLE_BY_KEY: dict[str, Role] = {r.key: r for r in ROLES}
ALL_BRANCH_ROLES: tuple[str, ...] = tuple(r.key for r in ROLES if r.all_branches)
MFA_REQUIRED_ROLES: frozenset[str] = frozenset(r.key for r in ROLES if r.mfa_required)
LEGACY_RBAC_ROLES: frozenset[str] = frozenset(r.key for r in ROLES if r.legacy_rbac_mode)
HQ_DIGEST_ROLES: frozenset[str] = frozenset(r.key for r in ROLES if r.hq_digest)
QA_INSPECTION_ROLES: frozenset[str] = frozenset(r.key for r in ROLES if r.qa_inspections)
BRANCH_LEAD_ROLES: frozenset[str] = frozenset(r.key for r in ROLES if r.branch_lead)
AP_REVIEW_ROLES: frozenset[str] = frozenset(r.key for r in ROLES if r.ap_review)
TRANSFER_APPROVER_ROLES: frozenset[str] = frozenset(r.key for r in ROLES if r.transfer_approver)
TRANSFER_PREPARER_ROLES: frozenset[str] = frozenset(
    r.key for r in ROLES if r.transfer_preparer or r.transfer_approver)
TRANSFER_PACK_HQ_ROLES: frozenset[str] = frozenset(r.key for r in ROLES if r.transfer_pack_hq)
TRANSFER_ROUTE_EDITOR_ROLES: frozenset[str] = frozenset(r.key for r in ROLES if r.transfer_route_editor)


def role_label(key: str, lang: str = 'ar') -> str:
    role = ROLE_BY_KEY.get(key)
    if role is None:
        return key
    return role.label_en if lang == 'en' else role.label_ar


def is_known(key: str) -> bool:
    return key in ROLE_BY_KEY


def as_api() -> list[dict]:
    return [{'value': r.key, 'label_ar': r.label_ar, 'label_en': r.label_en,
             'description': r.description} for r in ROLES]
