"""Per-document parity: after a SOFTECH write, read the document back from its own node and compare
it with what the workflow says it must look like. Any difference closes the branch gate and alerts
admins. A node that cannot be read leaves the case 'unchecked' and the gate alone.

Alerts and logs carry the workflow, branch, document key and a count only — never row values."""
import logging
from dataclasses import dataclass
from decimal import Decimal
from typing import Callable

from django.db import transaction
from django.utils import timezone

from config.sybase import SoftechNodeUnavailable, get_branch_connection

from .capture import normalise_value
from .gates import switch_off
from .golden import compare
from .models import ParityCase, WriterBranchGate

logger = logging.getLogger(__name__)

ALLOWED = {('*', 'trans_time'), ('*', 'table_dumped')}
KEY_COLS = ('branchcode', 'doccode', 'docnumber', 'docdate')


@dataclass
class ExpectedEffect:
    rows: dict  # table -> [row dict]


@dataclass
class Workflow:
    flag: str
    expected: Callable
    read: Callable


REGISTRY: dict[str, Workflow] = {}


def register(workflow, *, flag, expected, read):
    REGISTRY[workflow] = Workflow(flag=flag, expected=expected, read=read)


def _as_diff(rows_by_table):
    return {t: {'inserted': [{c: normalise_value(v) for c, v in r.items()} for r in rows],
                'deleted': [], 'updated': []}
            for t, rows in (rows_by_table or {}).items()}


def _doc_text(doc_key):
    return '/'.join(str(doc_key.get(k, '')) for k in KEY_COLS)


def _notify_admins(case, n_diff):
    from apps.notifications.models import Notification
    from apps.users.models import StaffProfile
    title = 'اختلاف تكافؤ سوفتيك — تم إغلاق بوابة الكتابة'
    body = (f'سير العمل: {case.workflow} — الفرع: {case.branch.softech_branch_id} — '
            f'المستند: {_doc_text(case.doc_key)} — عدد الاختلافات: {n_diff}')
    for staff in StaffProfile.objects.filter(is_active=True).select_related('user'):
        if staff.is_admin:
            Notification.send_to_user(staff, 'softech_parity_difference', title, body,
                                      dedup_key=f'parity:{case.pk}:{case.checks}')


def _gate_is_on(flag, branch_code):
    return WriterBranchGate.objects.filter(
        flag=flag, branch__softech_branch_id=branch_code, is_on=True).exists()


def check_document(workflow, branch_code, doc_key, stamp):
    from apps.branches.models import Branch
    wf = REGISTRY[workflow]  # KeyError when unknown
    branch = Branch.objects.get(softech_branch_id=branch_code)
    conn = None
    status, diffs = 'unchecked', []
    try:
        conn = get_branch_connection(branch.db_host, branch.db_port or 5000)
        expected = wf.expected(conn, doc_key)
        read = wf.read(conn, doc_key)
        diffs = compare(_as_diff(expected.rows), _as_diff(read),
                        allowed_columns=ALLOWED, renumber={})
        status = 'different' if diffs else 'ok'
    except SoftechNodeUnavailable:
        logger.warning('[softech_parity] %s branch %s: node unavailable - left unchecked',
                       workflow, branch_code)
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    now = timezone.now()
    with transaction.atomic():
        case, _ = ParityCase.objects.select_for_update().get_or_create(
            workflow=workflow, branch=branch, stamp=stamp,
            defaults={'flag': wf.flag, 'doc_key': doc_key})
        case.doc_key = doc_key
        case.status = status
        case.differences = diffs if status == 'different' else []
        case.checks += 1
        case.first_checked_at = case.first_checked_at or now
        case.last_checked_at = now
        case.save()
    if status == 'different':
        logger.error('[softech_parity] %s branch %s doc %s: %d difference(s)',
                     workflow, branch_code, _doc_text(doc_key), len(diffs))
        if _gate_is_on(wf.flag, branch_code):
            switch_off(wf.flag, branch_code, reason=f'parity {workflow} {doc_key}')
        _notify_admins(case, len(diffs))
    return case


# ── Built-in Stage 0 self-test workflow ──────────────────────────────────────

def _doc_args(doc_key):
    return [doc_key[k] for k in KEY_COLS]


_WHERE = 'branchcode = ? and doccode = ? and docnumber = ? and docdate = ?'


def _select(conn, sql, args):
    cur = conn.cursor()
    try:
        cur.execute(sql, args)
        cols = [d[0].lower() for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        try:
            cur.close()
        except Exception:
            pass


def _generic_read(conn, doc_key):
    return {'stktransm': _select(
        conn, f'select branchcode, doccode, docnumber, docdate, docvalue from stktransm where {_WHERE}',
        _doc_args(doc_key))}


def _generic_expected(conn, doc_key):
    lines = _select(conn, f'select transprice_total from stktrans where {_WHERE}', _doc_args(doc_key))
    total = sum((Decimal(str(r['transprice_total'])) for r in lines if r['transprice_total'] is not None),
                Decimal('0'))
    return ExpectedEffect(rows={'stktransm': [{**{k: doc_key[k] for k in KEY_COLS}, 'docvalue': total}]})


register('generic_doc', flag='INVOICE_WRITER_ENABLED', expected=_generic_expected, read=_generic_read)
