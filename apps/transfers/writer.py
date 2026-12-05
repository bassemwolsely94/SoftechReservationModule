"""
apps/transfers/writer.py — S2 direct SOFTECH doc 125 writer: the plan, the checks, the stamp lookup.

This module only READS the sender branch's SOFTECH server (through softech_125.select_rows, which asserts
read-only). It builds a `writer_125.Doc125Plan` from the lots saved at pack time, re-checks them against live
stock, finds an earlier write attempt by its stamp, and decides whether the direct path is open at all.
Nothing here writes to SOFTECH.
"""
from datetime import date, datetime
from decimal import Decimal

from config.sybase import get_branch_connection
from config.writers import writer_allowed

from apps.transfers import softech_125 as S
from apps.transfers.writer_125 import NEVER_STORES, WRITER_FLAG, Doc125Line, Doc125Plan

HQ_CODE = '100'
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
    if _code(sender) == HQ_CODE:
        return REFUSE_HQ
    if not (sender.db_host or '').strip():
        return REFUSE_NO_HOST
    if not str(getattr(approver_profile, 'softech_user_id', '') or '').strip():
        return REFUSE_NO_USER
    return ''


def connect_sender(tr):
    """A connection to the sending branch's OWN server. Never falls back to another host."""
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


def recheck(conn, tr) -> str:
    """'' when the saved lots are still on the shelf of the sender's main store, else the first refusal."""
    sender = _code(tr.supplying_branch)
    lots = _lots(tr)
    for _line, lot in lots:
        if str(lot.storecode).strip() != sender:
            return REFUSE_OTHER_STORE
    by_lot, by_item, names = {}, {}, {}
    for line, lot in lots:
        code = _item_code(line)
        names[code] = line.item.name
        key = (code, lot.expiry, (lot.batch or '').strip())
        by_lot[key] = by_lot.get(key, Decimal('0')) + _d(lot.packed_qty)
        by_item[code] = by_item.get(code, Decimal('0')) + _d(lot.packed_qty)
    live = {}
    for code in by_item:
        live[code] = S.select_rows(conn, 'SELECT itemexpirydate, itemqty, batchno FROM stkbalexpiry '
                                         'WHERE storecode = ? AND itemcode = ?', [sender, code])
    for (code, expiry, batch), need in by_lot.items():
        have = sum((_d(r['itemqty']) for r in live[code]
                    if r['itemexpirydate'] is not None and _as_date(r['itemexpirydate']) == expiry
                    and str(r.get('batchno') or '').strip() == batch), Decimal('0'))
        if have < need:
            return REFUSE_SHORT.format(name=names[code])
    for code, need in by_item.items():
        stk = S.select_rows(conn, 'SELECT nowqty FROM stkbal WHERE branchcode = ? AND storecode = ? '
                                  'AND itemcode = ?', [sender, sender, code])
        if not stk or _d(stk[0]['nowqty']) < need:
            return REFUSE_SHORT.format(name=names[code])
    return ''


def lookup_stamp(conn, branchcode: str, key: str) -> list[int]:
    """Docnumbers of the 125 documents already stamped with this write key (vf2)."""
    rows = S.select_rows(conn, "SELECT docnumber FROM stktransm WHERE branchcode = ? AND doccode = '125' "
                               "AND vf2 = ?", [branchcode, key])
    return [int(r['docnumber']) for r in rows]
