"""
apps/transfers/writer.py — S2 direct SOFTECH doc 125 writer (spec 2026-12-05 §6.4–6.6).

The reads (softech_125.select_rows, read-only): build a `writer_125.Doc125Plan` from the lots saved at pack
time, re-check them against live stock, find an earlier write attempt by its stamp, and decide whether the
direct path is open at all.

The one write: `write_transfer` — switch gate → pg advisory lock per transfer → status claim (→ writing) →
stamp lookup first → live re-check → ONE guarded batch (writer_125._write_tx, commit=True) → settle the
outcome under select_for_update → audit. A SOFTECH document is never written twice (lock + claim + lookup +
the batch's own vf2 guard), and a failure is never reported as a success: anything we cannot prove is
«unclear» and stays `writing` until a lookup-first retry.
"""
import logging
import re
import traceback
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from django.db import connection
from django.utils import timezone

from config.sybase import get_branch_connection, node_identity_error
from config.writers import writer_allowed
from core.errors import public_error
from core.softech_audit import audit_softech_write

from apps.transfers import softech_125 as S
from apps.transfers import writer_125
from apps.transfers.writer_125 import NEVER_STORES, WRITER_FLAG, Doc125Line, Doc125Plan

logger = logging.getLogger(__name__)

DEADLINE_SECONDS = 60
STALE_SECONDS = 120
LOCK_NS = 125

REFUSE_SWITCH_OFF = 'الإدخال المباشر غير مفعّل'
REFUSE_HQ = 'الإدخال المباشر غير متاح من المركز الرئيسي — يُرسل بطلب ISR'
REFUSE_NO_HOST = 'الفرع المصدر ليس له خادم سوفتك خاص — استخدم الإدخال اليدوي'
REFUSE_NO_USER = 'ليس لديك كود مستخدم في سوفتك — لا يمكن اختيار الإدخال المباشر'
REFUSE_110 = 'الفرع 110 مغلق — لا تحويل منه أو إليه'
REFUSE_OTHER_STORE = 'تشغيلة في مخزن غير المخزن الرئيسي للفرع — أعد التجهيز'
REFUSE_SHORT = 'الرصيد تغيّر: «{name}» — أعد التجهيز'

MSG_WRITTEN = 'تم إدخال إذن الصرف رقم {n} في سوفتك'
MSG_ADOPTED = 'الإذن موجود بالفعل — رقم {n}'
MSG_UNCLEAR = 'نتيجة الإدخال غير مؤكدة — تحقق وأعد المحاولة'
MSG_FAILED = 'تعذّر الإدخال: {reason}'
# M4: what the user sees when the batch came back «not committed» — the technical counts stay in the audit only
MSG_NOT_SAVED = 'تعذّر الإدخال في سوفتك — لم يُحفظ شيء. أعد المحاولة أو حوّل إلى يدوي.'
MSG_DUPLICATE = 'وُجد أكثر من إذن بنفس المفتاح — راجع سوفتك'
# T125-4: the cost moved between building the document and inserting it — nothing was saved
MSG_COST_CHANGED = 'تغيّرت تكلفة صنف في سوفتك أثناء الإدخال — لم يُحفظ شيء. أعد المحاولة.'
MSG_UNREACHABLE = 'تعذّر الاتصال بخادم الفرع المصدر — أعد المحاولة'
MSG_BUSY = 'جارٍ الإدخال بواسطة طلب آخر — انتظر لحظة'
MSG_DONE = 'تم الإدخال بالفعل — رقم {n}'
MSG_NOT_WRITABLE = 'حالة الطلب لا تسمح بالإدخال المباشر'


class SenderUnreachable(Exception):
    """The sender branch's own SOFTECH server cannot be reached (no host, or the connect failed)."""


def write_key(tr) -> str:
    return f'TR{tr.pk}'


def _code(b) -> str:
    return str(b.softech_branch_id).strip()


def direct_refusal(tr, approver_profile) -> str:
    """'' when the direct path is available, else the first reason that applies."""
    if not writer_allowed(WRITER_FLAG):
        return REFUSE_SWITCH_OFF
    sender, receiver = tr.supplying_branch, tr.requesting_branch
    if _code(sender) in NEVER_STORES or _code(receiver) in NEVER_STORES:
        return REFUSE_110
    from apps.branches.models import hq_code     # HQNotConfigured propagates: no HQ known → no direct write
    if _code(sender) == str(hq_code()).strip():
        return REFUSE_HQ
    if not (sender.db_host or '').strip():
        return REFUSE_NO_HOST
    if not str(getattr(approver_profile, 'softech_user_id', '') or '').strip():
        return REFUSE_NO_USER
    return ''


def connect_sender(tr):
    """A connection to the sending branch's OWN server. Never falls back to another host.

    M6: opened at the driver's default isolation on purpose — no isolation-0 / dirty-read option. The stamp
    lookup (lookup_stamp, adoption, the in-batch vf2 guard) must only ever see COMMITTED rows: a dirty read
    could find another session's uncommitted 125 and move this transfer to sent_to_erp for a document that is
    then rolled back."""
    b = tr.supplying_branch
    host = (b.db_host or '').strip()
    if not host:
        raise SenderUnreachable(REFUSE_NO_HOST)
    try:
        return get_branch_connection(host, b.effective_db_port, b.db_name or 'SOFTECHDB9')
    except Exception as exc:                       # message left out on purpose: it can carry host/credentials
        raise SenderUnreachable(f'تعذّر الاتصال بخادم سوفتك للفرع المصدر ({type(exc).__name__}).') from exc


def _lots(tr):
    """Lots to issue, in line order: (line, lot) for every lot with packs packed."""
    from apps.transfers.models import TransferLot
    qs = (TransferLot.objects.filter(line__request=tr, packed_qty__gt=0)
          .select_related('line__item').order_by('line_id', 'id'))
    return [(lot.line, lot) for lot in qs]


def _item_code(line) -> str:
    return str(line.item.softech_id).strip()


def _d(v) -> Decimal:
    return Decimal(str(v if v is not None else 0))


def _as_date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])


def build_plan(conn, tr) -> Doc125Plan:
    sender, receiver = _code(tr.supplying_branch), _code(tr.requesting_branch)
    lines, items, stocks = [], {}, {}
    for line, lot in _lots(tr):
        code = _item_code(line)
        if code not in items:
            it = S.select_rows(conn, 'SELECT itemsaleprice, itemsalestax, itemcostprice, packqty FROM items '
                                     'WHERE itemcode = ?', [code])
            stk = S.select_rows(conn, 'SELECT nowqty, nowcostprice FROM stkbal WHERE branchcode = ? '
                                      'AND storecode = ? AND itemcode = ?', [sender, sender, code])
            if not it or not stk:
                raise ValueError(REFUSE_SHORT.format(name=line.item.name))
            items[code], stocks[code] = it[0], stk[0]
        it, stk = items[code], stocks[code]
        lines.append(Doc125Line(
            itemcode=code, qty=_d(lot.packed_qty), unit='pack', packqty=int(it['packqty'] or 1),
            expiry=lot.expiry, stock_before=_d(stk['nowqty']), cost=_d(stk['nowcostprice']),
            saleprice=_d(it['itemsaleprice']), saletax=_d(it['itemsalestax']),
            listcost=_d(it['itemcostprice']), batch=(lot.batch or '').strip()))
    return Doc125Plan(branchcode=sender, storecode=sender, to_branchcode=receiver, to_storecode=receiver,
                      usercode=str(tr.reviewed_by.softech_user_id).strip(), lines=lines,
                      reference=write_key(tr))


def _tracks_expiry(conn, code) -> bool:
    """items.itemexpiry = '1'. tr_stktrans calls sp_expirytrans (the lot table) only then, and only for a
    line with an expiry date (recovered decrypted/trigger_tr_stktrans.sql: `if @itemexpiry='1' and
    @itemexpirydate is not null`) — audit T125-1."""
    rows = S.select_rows(conn, 'SELECT itemexpiry FROM items WHERE itemcode = ?', [code])
    return bool(rows) and str(rows[0].get('itemexpiry') or '').strip() == '1'


def recheck(conn, tr) -> str:
    """'' when the saved lots are still on the shelf of the sender's main store, else the first refusal.

    Lots are checked only where SOFTECH keeps them (T125-1): an item with items.itemexpiry = '1' and a lot
    with an expiry date. Its lot is matched on store + item + expiry only, the stkbalexpiry key — batchno is
    not part of it (T125-3, sp_expirytrans). Every item is also checked against stkbal.nowqty."""
    sender = _code(tr.supplying_branch)
    lots = _lots(tr)
    for _line, lot in lots:
        if str(lot.storecode).strip() != sender:
            return REFUSE_OTHER_STORE
    by_lot, by_item, names, expiring = {}, {}, {}, {}
    for line, lot in lots:
        code = _item_code(line)
        names[code] = line.item.name
        if code not in expiring:
            expiring[code] = _tracks_expiry(conn, code)
        by_item[code] = by_item.get(code, Decimal('0')) + _d(lot.packed_qty)
        if expiring[code] and lot.expiry is not None:
            key = (code, lot.expiry)
            by_lot[key] = by_lot.get(key, Decimal('0')) + _d(lot.packed_qty)
    live = {}
    for code in dict.fromkeys(code for code, _e in by_lot):
        live[code] = S.select_rows(conn, 'SELECT itemexpirydate, itemqty, batchno FROM stkbalexpiry '
                                         'WHERE storecode = ? AND itemcode = ?', [sender, code])
    for (code, expiry), need in by_lot.items():
        have = sum((_d(r['itemqty']) for r in live[code]
                    if r['itemexpirydate'] is not None and _as_date(r['itemexpirydate']) == expiry),
                   Decimal('0'))
        if have < need:
            return REFUSE_SHORT.format(name=names[code])
    for code, need in by_item.items():
        stk = S.select_rows(conn, 'SELECT nowqty FROM stkbal WHERE branchcode = ? AND storecode = ? '
                                  'AND itemcode = ?', [sender, sender, code])
        if not stk or _d(stk[0]['nowqty']) < need:
            return REFUSE_SHORT.format(name=names[code])
    return ''


# ── T125-5: the same transfer keyed through the RPA robot AND the direct writer would post twice ─────────
# The robot's documents (RPA-<id>, apps/rpa) carry no link to a TransferRequest, so both sides compare what
# they would post: same sending branch, same receiving branch, same quantity per item. Reads PostgreSQL only.
RPA_SCREEN_125 = 'issue_125'
REFUSE_RPA_TWIN = 'نفس الإذن موجود في قائمة روبوت الإدخال ({ref}) — ألغه هناك أولاً، أو حوّل الطلب إلى إدخال يدوي'
REFUSE_RPA_POSTED = ('نفس الإذن حفظه الروبوت بالفعل ({ref}) — تحقق في SOFTECH، ثم ألغِ الطلب أو حوّله إلى إدخال '
                     'يدوي')
RPA_TWIN_FOR_DIRECT = 'نفس الإذن أُرسل بالإدخال المباشر ({ref}) — لن يكتبه الروبوت مرة ثانية'
RPA_TWIN_DIRECT_WAITING = ('إدخال مباشر لنفس الإذن ({ref}) ينتظر ولم يُرسل بعد — قرّر أي طريق يحفظه: ألغِ هذا '
                           'المستند، أو ألغِ الطلب/حوّله إلى إدخال يدوي ثم أعد المحاولة هنا')
# direct transfers that are, or may be, in SOFTECH: being written, failed/unclear, or written recently
# (sent_to_erp, then completed once receipt is confirmed); `packed` has sent nothing yet
_DIRECT_SENT = ('writing', 'write_failed')
_DIRECT_DONE = ('sent_to_erp', 'completed')
_DIRECT_LIVE = ('packed',) + _DIRECT_SENT
DIRECT_TWIN_DAYS = 3                 # a direct 125 written this long before the robot job counts as its twin
_RPA_OPEN = ('pending', 'approved', 'in_progress', 'dry_run_ok', 'posted', 'needs_person')
_Q5 = Decimal('0.00001')


def _per_item(pairs) -> dict:
    out = {}
    for code, qty in pairs:
        code = str(code or '').strip()
        if code:
            out[code] = out.get(code, Decimal('0')) + _d(qty)
    return {c: q.quantize(_Q5) for c, q in out.items() if q > 0}


def _transfer_items(tr) -> dict:
    return _per_item((_item_code(line), lot.packed_qty) for line, lot in _lots(tr))


def _rpa_items(doc) -> dict:
    return _per_item((ln.itemcode, ln.qty) for ln in doc.lines.filter(status='matched'))


def rpa_twin_doc(tr):
    """None or the live (not dry-run, not cancelled) robot document that would post this same transfer: same
    sender → receiver, same quantity per item, its job made after the transfer — or, when the robot already
    typed it (in_progress / posted), made up to DIRECT_TWIN_DAYS before it. A document the robot parked in
    needs_person BECAUSE of this transfer (its reason names it) is not a twin: the robot will not type it,
    and counting it would block both sides."""
    from django.db.models import Q
    from apps.rpa.models import RpaDocument
    wanted = _transfer_items(tr)
    if not wanted:
        return None
    typed_since = tr.created_at - timedelta(days=DIRECT_TWIN_DAYS)
    docs = (RpaDocument.objects
            .filter(job__screen__key=RPA_SCREEN_125, job__branch_id=tr.supplying_branch_id,
                    job__target_branch_id=tr.requesting_branch_id, job__dry_run=False, status__in=_RPA_OPEN)
            .filter(Q(job__created_at__gte=tr.created_at)
                    | Q(status__in=('in_progress', 'posted'), job__created_at__gte=typed_since))
            .exclude(job__status='cancelled')
            .exclude(status='needs_person', needs_person_reason__contains=f'({tr.request_number})')
            .order_by('pk'))
    for doc in docs:
        if _rpa_items(doc) == wanted:
            return doc
    return None


def rpa_twin(tr) -> str:
    """'' or the RPA-<id> reference of rpa_twin_doc(tr)."""
    doc = rpa_twin_doc(tr)
    return doc.reference if doc is not None else ''


def rpa_twin_refusal(tr) -> str:
    """'' or the direct writer's refusal: the robot already posted it, or it is in the robot's queue."""
    doc = rpa_twin_doc(tr)
    if doc is None:
        return ''
    return (REFUSE_RPA_POSTED if doc.status == 'posted' else REFUSE_RPA_TWIN).format(ref=doc.reference)


def _direct_twin(doc):
    """None or the direct (vehicle direct) transfer that holds, may hold, or is waiting to write the same doc
    125 as this robot document: same sender → receiver, same quantity per item. A sent one stays a twin
    after receipt is confirmed (completed)."""
    from django.db.models import Q
    from apps.transfers.models import TransferRequest
    job = doc.job
    if not job.target_branch_id:
        return None
    wanted = _rpa_items(doc)
    if not wanted:
        return None
    since = job.created_at - timedelta(days=DIRECT_TWIN_DAYS)
    qs = (TransferRequest.objects
          .filter(vehicle='direct', supplying_branch_id=job.branch_id, requesting_branch_id=job.target_branch_id)
          .filter(Q(status__in=_DIRECT_LIVE) | Q(status__in=_DIRECT_DONE, sent_to_erp_at__gte=since))
          .order_by('pk'))
    for t in qs:
        if _transfer_items(t) == wanted:
            return t
    return None


def direct_twin_for_rpa(doc) -> str:
    """'' or the request number of _direct_twin(doc)."""
    t = _direct_twin(doc)
    return t.request_number if t is not None else ''


def direct_twin_reason(doc) -> str:
    """'' or the robot's needs_person reason: «already sent directly» only when the direct write was sent (or
    may have been); a packed one has sent nothing — a person decides which route posts it."""
    t = _direct_twin(doc)
    if t is None:
        return ''
    msg = RPA_TWIN_DIRECT_WAITING if t.status == 'packed' else RPA_TWIN_FOR_DIRECT
    return msg.format(ref=t.request_number)


def lookup_stamp(conn, branchcode: str, key: str) -> list[int]:
    """Docnumbers of the 125 documents already stamped with this write key (vf2)."""
    rows = S.select_rows(conn, "SELECT docnumber FROM stktransm WHERE branchcode = ? AND doccode = '125' "
                               "AND vf2 = ?", [branchcode, key])
    return [int(r['docnumber']) for r in rows]


# ── S2 task 3: the guarded write ──────────────────────────────────────────────────────────────────────

@dataclass
class WriteOutcome:
    kind: str                   # 'written' | 'adopted' | 'refused' | 'failed' | 'unclear' | 'blocked'
    docnumber: int | None
    detail: str                 # Arabic, shown to the user
    transfer: Any               # the TransferRequest, re-read


def _reread(tr):
    from apps.transfers.models import TransferRequest
    return TransferRequest.objects.get(pk=tr.pk)


def _close(conn) -> None:
    """R4: `set lock wait` is a session setting — the connection is never handed back to other code."""
    try:
        conn.close()
    except Exception:
        pass


def _try_lock(pk) -> bool:
    with connection.cursor() as cur:
        cur.execute('SELECT pg_try_advisory_lock(%s::integer, %s::integer)', [LOCK_NS, pk])
        return bool(cur.fetchone()[0])


def _unlock(pk) -> None:
    try:
        with connection.cursor() as cur:
            cur.execute('SELECT pg_advisory_unlock(%s::integer, %s::integer)', [LOCK_NS, pk])
    except Exception as exc:
        logger.error('[transfer-write] TR%s: advisory unlock failed (%s)', pk, type(exc).__name__)


def _claimable(t) -> bool:
    stale = timezone.now() - timedelta(seconds=STALE_SECONDS)
    return ((t.status == 'packed' and t.vehicle == 'direct') or t.status == 'write_failed'
            or (t.status == 'writing' and t.updated_at <= stale))


def _short_error(exc, request) -> str:
    """A short, safe error text: never a host, credential, phone or SQL fragment."""
    if exc is None:
        return ''
    if isinstance(exc, SenderUnreachable):
        return MSG_UNREACHABLE
    name = type(exc).__name__
    if request is not None:
        try:
            text = public_error(request, exc)        # logs the full (redacted) error under a reference
        except Exception:
            return name
        m = re.search(r'مرجع: ([0-9a-f]{8})', text)
        if m:                                         # keep the reference only: the admin text can carry SQL/host
            return f'{name} — مرجع: {m.group(1)}'
    return name


def _audit_batch(tr, profile, key, kind, docnumber, capture, note='') -> None:
    """audit_softech_write for every batch sent, committed or not (CLAUDE.md rule 8)."""
    capture = capture or {}
    audit_softech_write(
        'transfer_125_write', actor=profile, obj=tr,
        before={'stkbal': capture.get('stkbal_before', []), 'expiry': capture.get('expiry_before', [])},
        after={'stkbal': capture.get('stkbal_after', []), 'expiry': capture.get('expiry_after', [])},
        note=f'إذن صرف لفرع {key} — {kind}' + (f' ({note})' if note else ''),
        docnumber=docnumber, write_key=key, outcome=kind)


def _classify(res: dict) -> tuple:
    """(kind, docnumber, reason) from the batch's status row. `failed` only from a complete, returned status
    row; anything we cannot prove is `unclear`."""
    if not res.get('capture'):           # not every result set + the status row came back
        return 'unclear', None, 'لم تصل نتيجة نهائية من سوفتك'
    if res.get('committed'):
        if int(res.get('docnumber') or 0) > 0:
            return 'written', int(res['docnumber']), ''
        return 'unclear', None, 'رقم المستند غير معروف'
    count, existing = int(res.get('existing_count') or 0), int(res.get('existing') or 0)
    if count == 1:
        if existing > 0:
            return 'adopted', existing, ''
        return 'unclear', None, 'رقم المستند الموجود غير معروف'
    if count > 1:
        return 'failed', None, MSG_DUPLICATE
    if int(res.get('cost_drift') or 0) > 0:
        return 'failed', None, MSG_COST_CHANGED
    return 'failed', None, MSG_NOT_SAVED


def _technical(res: dict) -> str:
    """The batch's counts for the audit detail only (M4) — never shown to the user."""
    return f"err {res.get('err')}, header {res.get('hdr')}, lines {res.get('lines')}"


def _attempt_on(conn, tr, profile, key) -> tuple:
    """Lookup → re-check → plan → ONE guarded batch. Returns (kind, docnumber, reason, exc). Postgres untouched."""
    try:                                          # audit T125-2: the server must BE the sender's own database
        wrong_node = node_identity_error(conn, _code(tr.supplying_branch))
    except Exception as exc:
        return 'unclear', None, '', exc
    if wrong_node:
        return 'refused', None, wrong_node, None
    try:
        hits = lookup_stamp(conn, _code(tr.supplying_branch), key)
    except Exception as exc:
        return 'unclear', None, '', exc
    if len(hits) == 1:
        return 'adopted', hits[0], '', None
    if len(hits) > 1:
        return 'failed', None, MSG_DUPLICATE, None
    try:
        reason = recheck(conn, tr)
    except Exception as exc:
        return 'unclear', None, '', exc
    if reason:
        return 'refused', None, reason, None
    try:
        plan = build_plan(conn, tr)
        writer_125.build_rows(plan, docnumber=0)      # pure: a plan SOFTECH would refuse is refused before sending
    except ValueError as exc:
        return 'refused', None, str(exc), None
    except Exception as exc:
        return 'unclear', None, '', exc
    # From here the batch may reach SOFTECH: any exception (timeout, dropped connection, 3903, a trigger
    # aborting the batch) is unclear — never failed. The one exception is WriterDisabled (raised before sending).
    try:
        res = writer_125._write_tx(conn, plan, commit=True, timeout=DEADLINE_SECONDS)
    except writer_125.WriterDisabled:
        # batch_sql refused before sending (switch / WRITER_INSTANCE flipped after the gate): nothing reached
        # SOFTECH, so this is a clean, retryable failure — and not an audited batch
        return 'failed', None, REFUSE_SWITCH_OFF, None
    except Exception as exc:
        _audit_batch(tr, profile, key, 'unclear', None, {}, note=type(exc).__name__)
        return 'unclear', None, '', exc
    kind, docnumber, reason = _classify(res)
    note = f'{reason} — {_technical(res)}' if kind == 'failed' and reason == MSG_NOT_SAVED else reason
    _audit_batch(tr, profile, key, kind, docnumber, res.get('capture'), note=note)
    return kind, docnumber, reason, None


def _attempt(tr, profile, key) -> tuple:
    try:
        conn = connect_sender(tr)
    except SenderUnreachable as exc:            # the claim already happened: unclear, retry looks up first
        return 'unclear', None, '', exc
    try:
        return _attempt_on(conn, tr, profile, key)
    finally:
        _close(conn)


def _after_save(tr, kind, docnumber, detail, profile) -> None:
    """Chatter, phone alert and notification — only after the settle committed (R2: lazy view import)."""
    from apps.transfers.views import _notify, _system_log, phone_alert_hooks
    try:
        _system_log(tr, MSG_UNCLEAR if kind == 'unclear' else detail)
    except Exception as exc:
        logger.error('[transfer-write] TR%s: chatter failed (%s)', tr.pk, type(exc).__name__)
    if kind in ('written', 'adopted'):
        try:
            phone_alert_hooks.on_transfer_status(tr, profile)
            # D1: its own dedup key — the approve notice (transfer_response_<id>) must not swallow this one
            _notify(tr, f'تم إدخال إذن الصرف — {tr.request_number}', detail, 'transfer_response',
                    branch=tr.requesting_branch, dedup_key=f'transfer_written_{tr.id}')
        except Exception as exc:
            logger.error('[transfer-write] TR%s: alert failed (%s)', tr.pk, type(exc).__name__)


_SETTLE_ACTIONS = {
    'written': 'transfer_125_written', 'adopted': 'transfer_125_adopted', 'failed': 'transfer_125_write_failed',
    'unclear': 'transfer_125_write_unclear', 'refused': 'transfer_125_write_refused',
}


def _settle(tr, profile, request, kind, docnumber, reason, exc, *, from_statuses=('writing',)) -> WriteOutcome:
    """One atomic under select_for_update (transitions.transition): status + audit; then chatter/alerts."""
    from apps.transfers.transitions import TransitionRefused, transition
    now = timezone.now()
    if kind in ('written', 'adopted'):
        detail = (MSG_WRITTEN if kind == 'written' else MSG_ADOPTED).format(n=docnumber)

        def apply(t):
            before = {'status': t.status, 'erp_reference': t.erp_reference, 'write_error': t.write_error}
            t.status, t.erp_reference = 'sent_to_erp', str(docnumber)
            t.sent_to_erp_at, t.sent_to_erp_by = now, profile
            t.erp_match_status, t.erp_check_attempts, t.write_error = 'pending', 0, ''
            return (['status', 'erp_reference', 'sent_to_erp_at', 'sent_to_erp_by', 'erp_match_status',
                     'erp_check_attempts', 'write_error'], before,
                    {'status': 'sent_to_erp', 'erp_reference': str(docnumber), 'write_key': write_key(t)})
    elif kind in ('failed', 'refused'):
        if kind == 'refused':
            detail = reason
        else:                                   # M4: the plain «nothing saved» text is shown as it is
            detail = reason if reason == MSG_NOT_SAVED else MSG_FAILED.format(reason=reason)
        new_status = 'write_failed' if kind == 'failed' else 'approved'

        def apply(t):
            before = {'status': t.status, 'write_error': t.write_error}
            t.status, t.write_error = new_status, reason
            return ['status', 'write_error'], before, {'status': new_status, 'write_error': reason}
    else:                                                    # unclear: stays `writing`
        kind = 'unclear'
        short = _short_error(exc, request) or reason
        detail = MSG_UNREACHABLE if isinstance(exc, SenderUnreachable) else MSG_UNCLEAR
        error = f'{MSG_UNCLEAR} ({short})' if short else MSG_UNCLEAR

        def apply(t):
            before = {'status': t.status, 'write_error': t.write_error}
            t.write_error = error
            return ['write_error'], before, {'status': t.status, 'write_error': error}
    try:
        tr = transition(tr, allowed=lambda t: t.status in from_statuses, refusal=MSG_UNCLEAR,
                        action=_SETTLE_ACTIONS[kind], profile=profile, request=request, apply=apply,
                        note=f'{write_key(tr)} — {kind}' + (f' {docnumber}' if docnumber else ''))
    except TransitionRefused:
        # the status moved under us (should be impossible while we hold the lock): claim nothing
        logger.error('[transfer-write] TR%s: outcome %s (doc %s) not settled — status moved', tr.pk, kind, docnumber)
        return WriteOutcome('unclear', docnumber, MSG_UNCLEAR, _reread(tr))
    _after_save(tr, kind, docnumber, detail, profile)
    return WriteOutcome(kind, docnumber, detail, tr)


def write_transfer(tr, profile, request=None) -> WriteOutcome:
    """The direct doc-125 write for one transfer (spec §6.4). Never writes the same document twice; never
    reports an unproven write as success. Call it OUTSIDE any transaction.atomic: the claim (→ writing) must
    be committed before the batch is sent, and the settle right after it."""
    from apps.transfers.transitions import TransitionRefused, transition
    if not writer_allowed(WRITER_FLAG):
        return WriteOutcome('blocked', None, REFUSE_SWITCH_OFF, _reread(tr))
    # defence in depth: the static direct conditions again (HQ sender, 110, no own host, no SOFTECH user),
    # so no caller can bring such a transfer to a batch
    if tr.reviewed_by is None:
        return WriteOutcome('blocked', None, REFUSE_NO_USER, _reread(tr))
    refusal = direct_refusal(tr, tr.reviewed_by)
    if refusal:
        return WriteOutcome('blocked', None, refusal, _reread(tr))
    twin = rpa_twin_refusal(tr)                # T125-5: never posted by the robot and directly both
    if twin:
        return WriteOutcome('blocked', None, twin, _reread(tr))
    if not _try_lock(tr.pk):
        return WriteOutcome('blocked', None, MSG_BUSY, _reread(tr))
    try:
        key = write_key(tr)

        def claim(t):
            before = {'status': t.status, 'write_key': t.write_key, 'write_error': t.write_error}
            t.status, t.write_key, t.write_error = 'writing', key, ''
            return ['status', 'write_key', 'write_error'], before, {'status': 'writing', 'write_key': key}
        try:
            tr = transition(tr, allowed=_claimable, refusal=MSG_NOT_WRITABLE, action='transfer_write_claimed',
                            profile=profile, request=request, apply=claim, note=f'{key} — بدء الإدخال المباشر')
        except TransitionRefused as exc:
            cur = _reread(tr)
            if cur.status == 'sent_to_erp':
                detail = MSG_DONE.format(n=cur.erp_reference)
            elif cur.status == 'writing':
                detail = MSG_BUSY
            else:
                detail = exc.detail
            return WriteOutcome('blocked', None, detail, cur)
        # committed: from here a crash leaves `writing`, which only a lookup-first retry can move
        kind, docnumber, reason, exc = _attempt(tr, profile, key)
        if exc is not None:
            logger.warning('[transfer-write] %s unclear: %s', key, type(exc).__name__)
        return _settle(tr, profile, request, kind, docnumber, reason, exc)
    finally:
        _unlock(tr.pk)


# ── resolve-write: which way out applies (shared by views.resolve_write and the serializer flag) ───────

RESOLVE_STUCK = 'stuck'        # write_failed / stale writing: a batch may have been sent → look the stamp up first
RESOLVE_PACKED = 'packed'      # packed + direct that cannot be written (switch off / gate refuses): never claimed
RESOLVE_REFUSED = 'refused'    # approved + direct after a refused write (R15): never claimed since the refusal


def resolve_case(t) -> str:
    """'' when resolve-write does not apply to this transfer's state, else one of the RESOLVE_* cases.
    Checked on the entry copy AND on the locked row (transitions.transition).

    R16 (verified 2026-12-06): a batch is only ever sent after the claim (→ writing); no transition brings a
    claimed transfer back to `packed` with vehicle direct (writing → sent_to_erp / write_failed / approved
    (refused, before sending, after a lookup that found nothing) / packed+manual / cancelled). So the packed
    and refused cases need no stamp lookup — and no reachable sender host."""
    if t.status == 'write_failed':
        return RESOLVE_STUCK
    if t.status == 'writing':
        return RESOLVE_STUCK if t.updated_at <= timezone.now() - timedelta(seconds=STALE_SECONDS) else ''
    if t.vehicle != 'direct':
        return ''
    if t.status == 'approved':
        return RESOLVE_REFUSED if (t.write_error or '').strip() else ''
    if t.status != 'packed':
        return ''
    if not writer_allowed(WRITER_FLAG) or t.reviewed_by is None:
        return RESOLVE_PACKED
    if rpa_twin_doc(t) is not None:          # T125-5: the robot holds the same issue — manual / cancel only
        return RESOLVE_PACKED
    from apps.branches.models import HQNotConfigured
    try:                                    # the switch is on but the direct gate refuses: no other way out
        return RESOLVE_PACKED if direct_refusal(t, t.reviewed_by) else ''
    except HQNotConfigured:
        return RESOLVE_PACKED


def retry_case(t) -> bool:
    """True when «تحقق وأعد المحاولة» applies (the serializer's can_retry_write): a write that failed or went
    stale, or a packed direct transfer the writer MAY write but never claimed — the pack-time attempt answered
    busy / blocked, so nothing was sent. The retry is write_transfer itself: same lock, claim and lookup-first.
    A packed direct transfer the gate refuses is resolve_case's (way out), never both."""
    if t.status == 'write_failed':
        return True
    if t.status == 'writing':
        return t.updated_at <= timezone.now() - timedelta(seconds=STALE_SECONDS)
    return t.status == 'packed' and t.vehicle == 'direct' and not resolve_case(t)


def adopt_or_none(tr, profile, request=None) -> WriteOutcome | None:
    """Task 5's resolve: adopt the stamped 125 if it exists. None when the lookup finds nothing.
    Raises SenderUnreachable when the sender cannot be read. Two or more stamped documents → a `failed`
    outcome with no status change (never None: nothing may move on a guess). Another write/resolve
    holding the transfer's lock → `blocked`."""
    if not _try_lock(tr.pk):
        return WriteOutcome('blocked', None, MSG_BUSY, _reread(tr))
    try:
        conn = connect_sender(tr)
        try:
            hits = lookup_stamp(conn, _code(tr.supplying_branch), write_key(tr))
        except Exception as exc:
            raise SenderUnreachable(MSG_UNREACHABLE) from exc
        finally:
            _close(conn)
        if len(hits) > 1:
            return WriteOutcome('failed', None, MSG_DUPLICATE, _reread(tr))
        if not hits:
            return None
        return _settle(tr, profile, request, 'adopted', hits[0], '', None,
                       from_statuses=('packed', 'writing', 'write_failed'))
    finally:
        _unlock(tr.pk)


# ── S2 task 5: read-only preview of the document that would be written ───────────────────────────────

PREVIEW_DOCNUMBER_NOTE = 'يُحدد عند الإدخال'
# Allow-lists: without the money gate every other key is blanked, so a future cost column cannot leak.
_SAFE_LINE_KEYS = frozenset({
    'branchcode', 'doccode', 'docnumber', 'docdate', 'storecode', 'itemcode', 'transqty', 'newqty',
    'itemexpirydate', 'dblitemflag', 'usercode', 'trans_time', 'personcode', 'storecode2', 'retqty',
    'item_partno', 'vf1', 'vf2', 'vf3', 'vf4', 'r_docnumber', 'r_docdate', 'r_doccode', 's_doccode',
    's_docnumber', 's_docdate', 'bonusqty', 'suppliercode', 'table_dumped', 'promsno', 'promtype'})
_SAFE_HEADER_KEYS = frozenset({
    'branchcode', 'doccode', 'docnumber', 'docdate', 'supp_main_code', 'docnumber2', 'comments',
    'cust_branch_code', 'storecode', 'cust_branch_store', 'fatstatuscode', 'fatcurrentstatus', 'ptcode',
    'ptclassifcode', 'docwritedate', 'cust_professional', 'usercode', 'trans_time', 'table_dumped', 'phcode',
    'mitemsys', 'cashiercode', 'origdoc', 'refdoctorcode', 'docpaydue', 'vf1', 'vf2'})


def _text(v):
    """Dates, Decimals and write-time markers shown as strings; None stays None."""
    return None if v is None else str(v)


def preview(tr, user) -> dict:
    """{header, lines, refusal, docnumber_note}: the rows build_rows would give, plus the live re-check.
    Reads only (select_rows through connect_sender): never reaches batch_sql / _run_sets. Cost columns are
    blanked unless the user may see cost. Raises SenderUnreachable."""
    from apps.users.erp_permissions import user_can    # StaffProfile has no cost flag: the SOFTECH-group one
    try:
        can_cost = bool(user_can(user, 'transfers', 'see_cost'))
    except Exception:                                  # cannot tell → blank (fail closed)
        can_cost = False
    conn = connect_sender(tr)
    try:
        try:
            plan = build_plan(conn, tr)
            rows = writer_125.build_rows(plan, docnumber=0)
            refusal = recheck(conn, tr)
        except ValueError as exc:                      # a plan SOFTECH would refuse: say why, no rows
            return {'header': {}, 'lines': [], 'refusal': str(exc), 'docnumber_note': PREVIEW_DOCNUMBER_NOTE}
        except Exception as exc:                       # read timeout, reviewed_by None …: like adopt_or_none
            # D2: logged — the transfer key, the exception TYPE and where it was raised (frames only). Never
            # the exception text: a driver error can carry a host or an SQL fragment (as _short_error).
            logger.error('[transfer-preview] %s: preview read failed (%s) at:\n%s', write_key(tr),
                         type(exc).__name__, ''.join(traceback.format_tb(exc.__traceback__)))
            raise SenderUnreachable(MSG_UNREACHABLE) from exc
    finally:
        _close(conn)
    header = {k: _text(v) for k, v in rows['stktransm'][0].items()}
    lines = [{k: _text(v) for k, v in ln.items()} for ln in rows['stktrans']]
    if not can_cost:
        header = {k: (v if k in _SAFE_HEADER_KEYS else None) for k, v in header.items()}
        lines = [{k: (v if k in _SAFE_LINE_KEYS else None) for k, v in ln.items()} for ln in lines]
    return {'header': header, 'lines': lines, 'refusal': refusal, 'docnumber_note': PREVIEW_DOCNUMBER_NOTE}
