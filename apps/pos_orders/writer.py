"""
apps/pos_orders/writer.py

Transactional writer for the SOFTECH Indirect-POS pending order — modeled on
apps/discount_approvals/replication.py and apps/loyalty/pic_bridge.py
(INSERT + verify-readback), per docs/architecture/14_PHASE2_INDIRECT_POS_WRITER_DESIGN.md.

⚠️ SAFETY — NO SOFTECH WRITES YET ⚠️
There is no test instance, so this module DOES NOT write to SOFTECH. Every public
entry point is guarded by settings.POS_WRITER_ENABLED (default False). With the gate
OFF, `push_order` only PREPARES (computes values from the catalog mirror) and BUILDS
the payload + the exact SQL it WOULD execute, then returns it as a dry-run plan —
nothing is sent to Sybase. The live INSERT path is intentionally a single, clearly
marked block to be implemented + validated against SOFTECH_TEST_HOST later.
"""
import logging
import math
import re
import uuid
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from config.writers import writer_allowed
from django.utils import timezone

from . import pricing
from . import points as _points
from .models import (
    SoftechSalesOrder, SoftechSalesOrderLine, SoftechSalesOrderPayment,
    PTCODE_CUSTOMER, CLAIM_CHANNELS,
)
from .platform_accounts import CREDIT_ONLY_MSG as PLATFORM_CREDIT_ONLY_MSG, is_platform_order, platform_comment

logger = logging.getLogger('elrezeiky.pos_orders')

# ── Partial-pack (strip/units) quantity — SOFTECH-exact, mirror of the frontend stripsToQty ──
# SOFTECH stores a line's qty (stktrans.transqty, "الكمية Q") in PACKS; selling K loose units of an
# N-per-pack item (items.packqty) is Q = round(K/N, 5) round-half-up. VERIFIED against real
# production stktrans across packqty 2/3/7 (e.g. 2/3→0.66667, 5/7→0.71429, 20/7→2.85714). The loose
# count SOFTECH keeps in pharmacydiscp is round(frac(Q)×packqty) — see loose_units_from_qty, which
# _line_row uses. Deterministic; keep this and the JS copy identical.
_Q5 = Decimal('0.00001')


def strips_to_qty(strips, packqty):
    """K loose units (strips/vials/amps/patches) → pack-fraction line qty = round(K/packqty, 5)."""
    n = max(1, int(packqty or 1))
    k = max(0, int(Decimal(str(strips)).to_integral_value(rounding='ROUND_HALF_UP')))
    if n <= 1:
        return Decimal(k)
    return (Decimal(k) / Decimal(n)).quantize(_Q5, rounding='ROUND_HALF_UP')


def loose_units_from_qty(qty, packqty):
    """Inverse used by SOFTECH's Pkg+Unit decomposition: loose units = round(frac(qty) × packqty).
    Identical to the calc native writes into stktrans.pharmacydiscp (verified 7822/456285)."""
    q = float(qty or 0)
    n = float(packqty or 0)
    return round((q - math.floor(q)) * n) if n else 0


# Sentinel header columns observed on real native pending rows (spec §6h golden template).
# Tuned to a contract/cash sale; refine the few unknowns (bonusqty/dblitemflag) on a test instance.
HEADER_SENTINELS = {
    'docnumber2': 0, 'origintaxp': 0, 'custdiscp': 0, 'specialdiscp': 0,
    'docvaluereturn': 0, 'saleprice_extrap': 0, 'origdoc': 5, 'mitemsys': 'AR',
    # fat* = invoice (فاتورة) status. Native POS pending sales are ALWAYS 30/90 (verified across
    # branches 130/140/150, every ptclassifcode). Our old 50/15 made the cashier classify
    # طريقة السداد as مشتركة (co-payment) instead of نقدى — the fat codes drive that column.
    'fatstatuscode': '30', 'fatcurrentstatus': '90', 'bcurrency': 1, 'bcrate': 1,
}


# Placeholder expiry SOFTECH stamps on an OOS reservation line (no real batch yet); the real
# batch is chosen later at dispense (تسليم حجز 180). Verified on native pending 7805 and goldens
# 7873/7875. POS-10 (audit 2026-12-16): the ONE placeholder date for every reservation row we write —
# the pending sale's reservation slice here AND the حجز (80) line in reservation.py import it, so the
# two can never split into separate +/- stkbalexpiry rows.
RESERVATION_PLACEHOLDER_DATE = '2012-12-12'
RESERVATION_PLACEHOLDER_EXPIRY = f'{RESERVATION_PLACEHOLDER_DATE} 00:00:00'


class WriterDisabled(RuntimeError):
    """Raised if a real SOFTECH write is attempted while the gate is off."""


def writer_enabled():
    return writer_allowed('POS_WRITER_ENABLED')


def nowqtyout_sync_enabled():
    """POS-1: add stkbal.nowqtyout for our pending order (and release it on our cancel). Default OFF."""
    return writer_allowed('POS_NOWQTYOUT_SYNC_ENABLED')


def slice_refoot_enabled():
    """POS-6: the last FEFO slice of a line absorbs the rounding remainder. Default OFF."""
    return writer_allowed('POS_SLICE_REFOOT_ENABLED')


def return_loose_units_enabled():
    """POS-7: recompute pharmacydiscp (loose units) for a partial-quantity return. Default OFF."""
    return writer_allowed('POS_RETURN_LOOSE_UNITS_ENABLED')


def require_cust_branch_enabled():
    """POS-8: refuse (instead of warn) a named-account / credit push without cust_branch_code. Default OFF."""
    return writer_allowed('POS_REQUIRE_CUST_BRANCH_ENABLED')


def pending_stock_subtract_enabled():
    """POS-3: subtract pending stktrans5 sale quantities from availability / FEFO. Default OFF."""
    return writer_allowed('POS_PENDING_STOCK_SUBTRACT_ENABLED')


def _write_charset():
    """Charset for the writeback connection. Must be 'iso_1' for the Arabic-write trick in
    _sql_literal to work: jConnect+CHARSET='cp1256' GARBLES Arabic to '?' (verified), and 'utf8' is
    rejected by the server; instead we pre-encode each string to cp1256 bytes and carry them as latin-1
    through an iso_1 connection, so they land verbatim in the cp1256 columns (verified round-trip on
    patientname/membershipno). ASCII is unaffected (cp1256≡ASCII≡latin-1)."""
    return getattr(settings, 'POS_WRITE_CHARSET', 'iso_1') or None


def _enc_arabic(s):
    """Encode a Python (Unicode) string for an iso_1 write connection: cp1256 bytes carried as latin-1
    chars → they reach the server as the exact cp1256 bytes the Arabic columns expect. No-op for ASCII."""
    try:
        return s.encode('cp1256', 'replace').decode('latin-1')
    except Exception:
        return s


_UNREACHABLE_HINTS = ('connection timed out', 'connection refused', 'jz006', 'jz0',
                      'ioexception', 'connectexception', 'no route to host',
                      'network is unreachable', 'unknownhost', 'socket')


def _is_unreachable(exc):
    """True when the failure is a branch/SOFTECH connectivity problem (→ safe to QUEUE
    and retry), vs. a real data/logic error (→ push_failed). Connectivity errors never
    allocate a serial, so queuing them cannot duplicate a document.

    N4: a gate/read-only REFUSAL is never "unreachable" - a queued order is flushed later
    with system rights, which would post an order the gate refused."""
    from config.sybase import SoftechAccessDenied, SoftechReadOnlyError
    if isinstance(exc, (SoftechAccessDenied, SoftechReadOnlyError)):
        return False
    msg = str(exc).lower()
    return any(h in msg for h in _UNREACHABLE_HINTS)


def _is_gate_refusal(exc):
    """N4: the zone gate refused this user (no connection / read-only connection)."""
    from config.sybase import SoftechAccessDenied, SoftechZoneWriteDenied
    return isinstance(exc, (SoftechAccessDenied, SoftechZoneWriteDenied))


def softech_token(order):
    """
    Short idempotency marker stashed in stktransm5.vf2 (varchar(15)) linking the
    SOFTECH row back to our PG order. The full UUID lives in PG (client_token);
    vf2 only needs to fit and be unique per order, so 'POS<pk>' is enough.
    """
    return f'POS{order.pk}'[:15]


# ── 0b. LIVE READ — per-branch item price/tax + stkbal cost (SELECT only) ───────
def read_live_pricing(order: SoftechSalesOrder) -> dict:
    """
    READ-ONLY: fetch the authoritative per-branch values the cashier will see —
    items.itemsaleprice / itemsalestaxp and stkbal.nowcostprice (the running
    weighted-avg cost, spec §6d) — for every line's itemcode, from the order's
    BRANCH database. Returns {itemcode: {item_sale_price, sale_tax_pct, new_cost_price}}.
    Raises if the branch is unreachable (caller decides whether to fall back).
    Never writes to SOFTECH.
    """
    from config.sybase import get_branch_connection

    codes = [str(l.softech_itemcode).strip() for l in order.lines.all() if l.softech_itemcode]
    codes = list(dict.fromkeys(codes))   # de-dup, keep order
    if not codes or not order.branch or not order.branch.effective_db_host:
        return {}

    conn = get_branch_connection(order.branch.effective_db_host, order.branch.effective_db_port,
                                 order.branch.db_name or 'SOFTECHDB9', charset=_write_charset())
    out = {}
    try:
        cur = conn.cursor()
        ph = ','.join('?' for _ in codes)
        cur.execute(
            f"SELECT itemcode, itemsaleprice, itemsalestaxp, itemcode_alt3 FROM items "
            f"WHERE itemcode IN ({ph})", codes)
        for r in cur.fetchall():
            out[str(r[0]).strip()] = {
                'item_sale_price': r[1], 'sale_tax_pct': r[2], 'new_cost_price': 0,
                # itemcode_alt3 = the discount/points CLASSIFICATION key (drives contract line discount
                # via custdiscounts[acct, alt3] — verified vs golden 7873; NOT itemstoreclassif).
                'alt3': (str(r[3]).strip() if r[3] is not None else None),
            }
        cur.execute(
            f"SELECT itemcode, nowcostprice FROM stkbal "
            f"WHERE branchcode=? AND storecode=? AND itemcode IN ({ph})",
            [order.softech_branchcode, order.store_code] + codes)
        for r in cur.fetchall():
            code = str(r[0]).strip()
            if code in out:
                out[code]['new_cost_price'] = r[1]
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return out


# Named-account channels whose per-line discount is DERIVED from the account's custdiscounts schedule
# (the "Items Pricing" tab) instead of being typed — verified: contract 4478 (7873), employee 4233 (7875),
# permanent 4846 (7876, 12%/5%). Insurance not yet golden-verified here; add once confirmed.
_ACCOUNT_DISCOUNT_CHANNELS = {'contract', 'employee', 'permanent'}


def read_contract_copay(order: SoftechSalesOrder) -> dict:
    """READ-ONLY: the contract account's patient co-pay rule from SOFTECH `personsdata`
    (verified vs native golden 7873 / contract 4478 «D M S 25%»: patient_paypercent=25,
    patient_paytype='1' = % of the GROSS pre-discount total «من إجمالي الإذن قبل الخصم»).
    Keyed by personsdata.personcode = order.cust_branch_code (the contract account, e.g. 4478).
    Returns {} for non-contract channels, an unnamed account, or an unreachable branch — the
    caller then keeps the default 100%-credit posture."""
    if order.channel != 'contract' or not order.cust_branch_code:
        return {}
    if not order.branch or not order.branch.effective_db_host:
        return {}
    from config.sybase import get_branch_connection
    conn = get_branch_connection(order.branch.effective_db_host, order.branch.effective_db_port,
                                 order.branch.db_name or 'SOFTECHDB9', charset=_write_charset())
    try:
        cur = conn.cursor()
        cur.execute("SELECT patient_paypercent, patient_paytype FROM personsdata WHERE personcode=?",
                    [str(order.cust_branch_code).strip()])
        row = cur.fetchone(); cur.close()
        if not row:
            return {}
        return {'patient_paypercent': float(row[0] or 0), 'patient_paytype': str(row[1] or '1').strip()}
    finally:
        try:
            conn.close()
        except Exception:
            pass


def read_contract_discounts(order: SoftechSalesOrder) -> dict:
    """READ-ONLY: the contract account's per-classification discount schedule from SOFTECH
    `custdiscounts` (the contract's "Items Pricing" tab), keyed by the item discount classification
    = items.itemcode_alt3. Verified vs golden 7873 / contract 4478: alt3 13/14→6% (imported),
    12→15% (local); alt3 22/84 → allow_sell=0 / custdiscp_nomore='1' = BLOCKED (native «هذا الصنف
    غير مسموح صرفه لهذا التعاقد»). Also drives EMPLOYEE (موظفين) line discounts — same custdiscounts
    schedule keyed on the employee-company account (verified vs golden 7875 / account 4233: 10%/15%).
    Returns {alt3: {'discp': float, 'blocked': bool}} — {} for a non-account channel, an unnamed
    account, or an unreachable branch."""
    if order.channel not in _ACCOUNT_DISCOUNT_CHANNELS or not order.cust_branch_code:
        return {}
    if not order.branch or not order.branch.effective_db_host:
        return {}
    from config.sybase import get_branch_connection
    conn = get_branch_connection(order.branch.effective_db_host, order.branch.effective_db_port,
                                 order.branch.db_name or 'SOFTECHDB9', charset=_write_charset())
    out = {}
    try:
        cur = conn.cursor()
        cur.execute("SELECT custdiscpcode, custdiscp, allow_sell, custdiscp_nomore FROM custdiscounts "
                    "WHERE personcode=?", [str(order.cust_branch_code).strip()])
        for r in cur.fetchall():
            code = str(r[0]).strip()
            allow = int(r[2] or 0)
            out[code] = {'discp': float(r[1] or 0),
                         'blocked': (allow != 1 or str(r[3] or '').strip() == '1')}
        cur.close()
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return out


def _contract_copay_tenders(order, doc_value, doc_value_gross):
    """Deterministic contract co-pay split (verified vs native golden 7873, contract 4478 = 25%):
       patient (cash, paymenttype 30) = round(patient_paypercent% × base, 2), where base = the GROSS
       pre-discount total when patient_paytype='1' (native «من إجمالي الإذن قبل الخصم»), else the net
       doc_value; company (credit, paymenttype 10) = doc_value − patient. The writer's own
       payment-mix logic then stamps fatstatuscode 50/15 (مشتركة) and emits BOTH branchesales5 rows.
       Returns a 2-tender list, or None to leave the default (100%-credit / آجل, fatstatuscode 10)
       posture — used when there is no co-pay rule, the co-pay covers the whole invoice, or the
       branch is unreachable."""
    cov = read_contract_copay(order)
    pct = Decimal(str(cov.get('patient_paypercent') or 0))
    if pct <= 0:
        return None
    base = Decimal(str(doc_value_gross if str(cov.get('patient_paytype')) == '1' else doc_value))
    patient = (pct / Decimal('100') * base).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    dv = Decimal(str(doc_value))
    if patient <= 0 or patient >= dv:
        return None
    company = (dv - patient).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    return [{'pay_type': 'cash', 'amount': str(patient)},
            {'pay_type': 'credit', 'amount': str(company)}]


# ── RETURN (مرتجع) — mirror the original finalized sale ──────────────────────────
_SALE_LINE_COLS = ['itemcode', 'transqty', 'transprice', 'transprice_total', 'itemsaleprice',
                   'itemsalestax', 'itemsaleprice_tax', 'custdiscp', 'pharmacydiscp', 'additionaldiscp',
                   'specialdiscp', 'bonusqty', 'dblitemflag', 'itemexpirydate', 's_doccode', 'item_partno',
                   'newqty', 'newcostprice', 'personcode', 'suppliercode', 'origintaxp', 'saleprice_extrap',
                   'r_docnumber', 'retqty', 'vf4']


def read_finalized_sale(branch, branchcode, invoice):
    """READ-ONLY: the ORIGINAL finalized sale (`invoice`) from SOFTECH — its docdate (→ the return
    line's r_docdate) plus every stktrans line (mirrored verbatim into the return) plus its branchesales
    payment rows (→ the refund tenders). Reads stktransm/stktrans doccode 115 (the finalized invoice,
    verified: native sale 7044). Returns (sale_docdate:str, [line_raw:dict], [pay:dict]); itemexpirydate
    is wrapped as the {'__dt__':…} marker so _line_row_from_raw reproduces the batch. Raises if the
    invoice is missing or the branch is unreachable. Used by build_return_from_sale AND the POS return
    lookup endpoint."""
    if not invoice:
        raise ValueError('رقم الفاتورة الأصلية مطلوب للمرتجع.')
    if not branch or not branch.effective_db_host:
        raise ValueError('الفرع غير متصل بقاعدة البيانات.')
    from config.sybase import get_branch_connection
    conn = get_branch_connection(branch.effective_db_host, branch.effective_db_port,
                                 branch.db_name or 'SOFTECHDB9', charset=_write_charset())
    inv = int(invoice)
    try:
        cur = conn.cursor()
        # POS-8: the sale's customer ACCOUNT code too (stktransm.cust_branch_code) — a credit return must
        # book back to the same account; it is handed on per line as 'sale_cust_branch_code'.
        cur.execute("SELECT docdate, cust_branch_code FROM stktransm WHERE branchcode=? AND doccode='115' "
                    "AND docnumber=?", [branchcode, inv])
        h = cur.fetchone()
        if not h:
            raise ValueError(f'لم يتم العثور على الفاتورة {inv} في هذا الفرع للمرتجع.')
        sale_docdate = str(h[0])
        sale_account = (str(h[1]).strip() if len(h) > 1 and h[1] is not None else '')
        cur.execute(f"SELECT {', '.join(_SALE_LINE_COLS)} FROM stktrans WHERE branchcode=? AND "
                    f"doccode='115' AND docnumber=? ORDER BY dblitemflag", [branchcode, inv])
        lines = []
        for r in cur.fetchall():
            d = dict(zip(_SALE_LINE_COLS, r))
            if d.get('itemexpirydate'):
                d['itemexpirydate'] = {'__dt__': str(d['itemexpirydate'])}
            lines.append(d)
        if not lines:
            raise ValueError(f'الفاتورة {inv} لا تحتوي أصنافاً للمرتجع.')
        # POS-7: the item's units-per-pack (items.packqty) so a PARTIAL-qty return can recompute its loose
        # units (pharmacydiscp) instead of copying the sale's. None when the item row is missing.
        _codes = list(dict.fromkeys(str(d['itemcode']).strip() for d in lines))
        _ph = ','.join('?' for _ in _codes)
        cur.execute(f"SELECT itemcode, packqty FROM items WHERE itemcode IN ({_ph})", _codes)
        _pack = {str(r[0]).strip(): (float(r[1]) if r[1] is not None else None) for r in cur.fetchall()}
        for d in lines:
            d['packqty'] = _pack.get(str(d['itemcode']).strip())
        # «مرتجع سابق» (previously-returned qty): SOFTECH does NOT decrement the sale line's retqty when a
        # return is posted (verified: sale 7052 kept retqty=transqty after returns 540+541), so the return
        # screen recomputes it by SUMMING prior return docs (doccode 30, r_docnumber=this invoice) per
        # line. Match by (itemcode, is-reservation, expiry-date) — this disambiguates a multi-batch item's
        # lines and a dispensed vs reservation slice of the same item.
        def _d10(v):
            if isinstance(v, dict):
                v = v.get('__dt__')
            return str(v)[:10] if v else None
        cur.execute("SELECT itemcode, s_doccode, itemexpirydate, transqty FROM stktrans WHERE branchcode=? "
                    "AND doccode='30' AND r_docnumber=?", [branchcode, inv])
        returned = {}
        for r in cur.fetchall():
            key = (str(r[0]).strip(), str(r[1]).strip() == '100', _d10(r[2]))
            returned[key] = returned.get(key, 0.0) + float(r[3] or 0)
        for d in lines:
            s_dc = str(d.get('s_doccode') or '').strip()
            d['is_reservation'] = s_dc in ('100', '200')
            # a DELIVERED reservation (s_doccode 200) can't be returned here — the cashier must reverse the
            # تسليم حجز (181) first (owner rule 2026-09-07). An undelivered reservation (100) was never
            # dispensed, so it isn't returnable either. Only dispensed (000) lines are returnable.
            d['blocked'] = d['is_reservation']
            d['block_reason'] = ('صنف محجوز مُسلّم — يجب عكس تسليم الحجز أولاً' if s_dc == '200'
                                 else ('صنف محجوز غير مُسلّم — لا يُرتجع' if s_dc == '100' else ''))
            prev = returned.get((str(d['itemcode']).strip(), d['is_reservation'], _d10(d.get('itemexpirydate'))), 0.0)
            d['returned_prev'] = round(prev, 5)
            d['returnable'] = 0.0 if d['blocked'] else round(float(d.get('transqty') or 0) - prev, 5)
            d['sale_cust_branch_code'] = sale_account
        # the sale's OWN payment rows → mirrored as the refund tenders (a co-pay contract refunds BOTH
        # the company credit AND the patient cash — native return 537: type10 1318.8 + type30 500.75).
        cur.execute("SELECT paymenttype, paymentvalue FROM branchesales WHERE branchcode=? AND "
                    "doccode='115' AND docnumber=? ORDER BY paymentsno", [branchcode, inv])
        pays = [{'paymenttype': str(r[0]).strip(), 'paymentvalue': float(r[1] or 0)} for r in cur.fetchall()]
        cur.close()
        return sale_docdate, lines, pays
    finally:
        try:
            conn.close()
        except Exception:
            pass


def read_return_full_only(order: SoftechSalesOrder) -> bool:
    """Whether the named account's contract config forces a FULL-invoice return (no partial) — the
    «الإرتجاع بكامل الفاتورة» = Yes flag, DYNAMIC/per-account so it must be read live.

    ⚠ DISABLED (2026-09-08): the owner confirmed personsdata.empftime is NOT this flag (my earlier
    inference from the 4478='1'/4479='0' diff was coincidental). The correct SOFTECH column/table is not
    yet identified, so this returns False (partial always allowed) — the enforcement in
    build_return_from_sale is a no-op until the real field is found (HQ was down when this was corrected).
    TODO: locate the «الإرتجاع بكامل الفاتورة» source (contract config), then re-enable the live read."""
    return False


def read_contract_branch_blocked(order: SoftechSalesOrder) -> bool:
    """Whether the named account is BLOCKED at the order's branch — the «OUR Contracted Branches» Block
    flag, stored in SOFTECH `personsdatabranches.personbranchdel` ('1'=blocked, '0'=active). Verified:
    account 4227 blocks branches 110/120/180/190/200/210/220. Returns True to BLOCK the dispense. False
    (allow) for a walk-in channel, a '0'/missing row, or an unreachable branch (permissive — never a
    false block; an explicit '1' is the only hard block)."""
    if order.channel not in CLAIM_CHANNELS or not order.cust_branch_code:
        return False
    if not order.branch or not order.branch.effective_db_host:
        return False
    from config.sybase import get_branch_connection
    conn = get_branch_connection(order.branch.effective_db_host, order.branch.effective_db_port,
                                 order.branch.db_name or 'SOFTECHDB9', charset=_write_charset())
    try:
        cur = conn.cursor()
        cur.execute("SELECT personbranchdel FROM personsdatabranches WHERE personcode=? AND branchcode=?",
                    [str(order.cust_branch_code).strip(), order.softech_branchcode])
        row = cur.fetchone(); cur.close()
        return bool(row and str(row[0] or '').strip() == '1')
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _partial_loose_units(d, ret_qty):
    """POS-7 (audit 2026-12-16): a partial-quantity return line must carry the loose-unit count of the
    RETURNED qty in pharmacydiscp — SOFTECH's Pkg+Unit return screen checks pharmacydiscp against the qty
    («In-Consistency of Item Quantity as Pkg & Unit»), and the sale's own value belongs to the sold qty.
    The value is loose_units_from_qty (the verified native calc, see _line_row).
      switch ON  → write the recomputed value.
      switch OFF → keep the old copy, but REFUSE a line whose copied value would be wrong.
    Unknown packqty (item row missing) → refused either way: the right value cannot be computed."""
    pack = d.get('packqty')
    if pack in (None, ''):
        raise ValueError(f'لا يمكن إرجاع كمية جزئية من الصنف {d.get("itemcode")} — عدد الوحدات في العبوة '
                         'غير معروف. أرجع السطر بالكامل.')
    expected = float(loose_units_from_qty(ret_qty, pack))
    if return_loose_units_enabled():
        d['pharmacydiscp'] = expected
        return
    copied = float(d.get('pharmacydiscp') or 0)
    if abs(copied - expected) > 1e-9:
        raise ValueError(f'الكمية المرتجعة من الصنف {d.get("itemcode")} لا تتوافق مع وحدات العبوة '
                         '(عبوة + وحدات) — أرجع السطر بالكامل أو اطلب تفعيل إعادة حساب الوحدات.')


def build_return_from_sale(order: SoftechSalesOrder, selection=None):
    """Populate a RETURN order (doc_kind='return', return_of_invoice set) by MIRRORING the original
    finalized sale: one SoftechSalesOrderLine per returned sale line carrying source_raw (reproduced
    verbatim by _line_row_from_raw, with the return overrides r_docnumber/r_docdate/retqty/vf4), the
    sale's docdate stashed for r_docdate.

    Only DISPENSED lines with returnable qty left are eligible: reservation lines (delivered s_doccode
    200 OR undelivered 100) are BLOCKED (owner rule — reverse the تسليم حجز first), and each line's
    returnable qty = sold − «مرتجع سابق» (prior returns of this invoice). `selection`: None → return the
    whole returnable set; a list of {'dblitemflag', 'qty'?} DROPS lines or REDUCES qty → PARTIAL (each qty
    capped at that line's returnable). A PRISTINE full return (no blocked lines, no prior returns) refunds
    by MIRRORING the sale's exact payment rows (byte-exact — native 534/535); any partial-or-excluded
    return RECOMPUTES the refund from the chosen lines (co-pay contract splits patient-cash + company-
    credit proportional to the returned amount). Full-invoice-only accounts (empftime='1') reject partials.
    NOTE: partial-QTY scaling is best-effort, not yet golden-verified — whole-line selection is the safe path."""
    sale_docdate, lines, sale_pays = read_finalized_sale(
        order.branch, order.softech_branchcode, order.return_of_invoice)
    hdr = dict(order.source_header_raw or {})
    hdr['sale_docdate'] = sale_docdate
    order.source_header_raw = hdr
    # POS-8: the return books back to the SALE's customer account (stktransm.cust_branch_code) when the
    # return order carries none — a credit refund with no account would leave the customer debt untouched.
    # Only with POS_REQUIRE_CUST_BRANCH_ENABLED (fix round 2): the code switches on the co-pay refund split,
    # so OFF keeps the return exactly as before Task 3.
    _acct = next((str(d.get('sale_cust_branch_code') or '').strip() for d in lines
                  if str(d.get('sale_cust_branch_code') or '').strip()), '')
    if _acct and require_cust_branch_enabled() and not (order.cust_branch_code or '').strip():
        order.cust_branch_code = _acct

    # eligible = dispensed lines (reservations blocked) that still have returnable qty; `excluded` marks
    # that SOMETHING was left out (a blocked reservation or an already-returned line) → not a pristine mirror.
    blocked_msgs = {d['block_reason'] for d in lines if d.get('blocked') and d.get('block_reason')}
    returnable_lines = [d for d in lines if not d.get('blocked') and float(d.get('returnable') or 0) > 0]
    excluded = any(d.get('blocked') or float(d.get('returnable') or 0) <= 0 for d in lines)
    if not returnable_lines:
        raise ValueError('لا توجد أصناف قابلة للإرتجاع فى هذه الفاتورة'
                         + ((' — ' + '، '.join(blocked_msgs)) if blocked_msgs else ' (رُبما أُرتجعت بالكامل).'))

    partial = False
    if selection is not None:
        sel = {int(s['dblitemflag']): s for s in selection if s.get('dblitemflag') is not None}
        chosen = []
        for d in returnable_lines:
            s = sel.get(int(d.get('dblitemflag') or 0))
            if not s:
                partial = True                        # a returnable line was dropped from the return
                continue
            d = dict(d)
            cap = float(d.get('returnable') or 0)      # never return more than what is still returnable
            req = s.get('qty')
            ret_qty = min(float(req), cap) if req is not None else cap
            if ret_qty <= 0:
                partial = True
                continue
            if ret_qty < float(d.get('transqty') or 0):  # scale money + points to the returned qty
                ratio = ret_qty / float(d['transqty'])
                partial = True
                d['transprice_total'] = round(float(d.get('transprice_total') or 0) * ratio, 2)
                if d.get('vf4') not in (None, ''):
                    d['vf4'] = int(round(int(d['vf4']) * ratio))
                _partial_loose_units(d, ret_qty)          # POS-7
            d['transqty'] = ret_qty
            chosen.append(d)
        if not chosen:
            raise ValueError('لم تُحدَّد أصناف صالحة للمرتجع.')
        lines = chosen
    else:
        lines = [dict(d) for d in returnable_lines]

    # «الإرتجاع بكامل الفاتورة»=Yes (empftime='1') accounts forbid a partial return.
    if partial and read_return_full_only(order):
        raise ValueError('هذا التعاقد يسمح بالإرتجاع بكامل الفاتورة فقط — لا يُقبل مرتجع جزئى.')

    order.lines.all().delete()
    total = Decimal('0'); gross = Decimal('0')
    for d in lines:
        code = str(d['itemcode']).strip()
        SoftechSalesOrderLine.objects.create(
            order=order, softech_itemcode=code, item_name=code,
            qty=Decimal(str(d['transqty'] or 0)),
            item_sale_price=Decimal(str(d['itemsaleprice'] or 0)),
            cust_discp=Decimal(str(d['custdiscp'] or 0)),
            source_raw=d,
        )
        total += Decimal(str(d['transprice_total'] or 0))
        gross += Decimal(str(d['itemsaleprice'] or 0)) * Decimal(str(d['transqty'] or 0))
    order.save()

    order.payments.all().delete()
    _rev = {'30': 'cash', '10': 'credit', '40': 'card'}
    if not partial and not excluded and sale_pays:
        # PRISTINE full return (no prior returns, no blocked reservations) → mirror the sale's OWN payment
        # rows verbatim (byte-exact — native 534/535; a co-pay contract refunds credit + cash).
        for p in sale_pays:
            SoftechSalesOrderPayment.objects.create(
                order=order, pay_type=_rev.get(p['paymenttype'], 'cash'),
                amount=Decimal(str(p['paymentvalue'])))
    else:
        # PARTIAL (or a sale with no payment rows) → recompute the refund from the CHOSEN lines. A co-pay
        # contract splits patient-cash + company-credit; contract-0%/employee/insurance refund all credit;
        # cash/delivery/permanent refund cash — except a platform account (credit, doc 38).
        refund = []
        if order.channel == 'contract':
            try:
                pct = Decimal(str((read_contract_copay(order) or {}).get('patient_paypercent') or 0))
            except Exception:
                pct = Decimal('0')
            if pct > 0:
                patient = min((pct / Decimal('100') * gross).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP), total)
                refund = [('cash', patient), ('credit', total - patient)]
            else:
                refund = [('credit', total)]
        elif order.channel in ('employee', 'insurance') or is_platform_order(order):
            refund = [('credit', total)]   # platform accounts: the sale was آجل, so is its refund
        else:
            refund = [('cash', total)]
        for pt, amt in refund:
            if Decimal(str(amt)) > 0:
                SoftechSalesOrderPayment.objects.create(order=order, pay_type=pt, amount=Decimal(str(amt)))
    return order


# ── 1. PREPARE — compute all numeric fields ─────────────────────────────────────
def prepare_order(order: SoftechSalesOrder, tenders=None, live=False):
    """Locked, atomic wrapper (full audit 2026-11-15, BE-2/BE-3). The order row is re-read under a row lock
    and must still be what the caller loaded: a flush job that pushed it meanwhile (PUSHED + docnumber)
    is never overwritten back to READY by this caller's stale copy, and a refused order (blocked item,
    tender mismatch) leaves its lines and payments exactly as they were."""
    from django.db import transaction
    with transaction.atomic():
        current = (SoftechSalesOrder.objects.select_for_update()
                   .only('status', 'softech_docnumber').get(pk=order.pk))
        if current.is_locked or current.status != order.status or                 current.softech_docnumber != order.softech_docnumber:
            raise ValueError('تغيّرت حالة الطلب أثناء التجهيز (أُرسل أو أُلغي من مكان آخر) — حدّث الصفحة.')
        return _prepare_order_unlocked(order, tenders=tenders, live=live)


def _prepare_order_unlocked(order: SoftechSalesOrder, tenders=None, live=False):
    """
    Compute line + header money fields and persist them. Returns the order (status
    -> 'ready').

    Source of price/tax/cost per line:
      live=False (default, offline-safe) → explicit line values, else the catalog
                 Item mirror. Used for tests, preview, and when the branch is offline.
      live=True  → read the BRANCH `items` row + `stkbal.nowcostprice` at this moment
                 (read_live_pricing). This is what the cashier will see; formulas are
                 identical. Raises if live is requested but the branch is unreachable.
    """
    if order.is_locked:
        raise ValueError('Order is locked (already pushed/settled/cancelled).')

    live_map = {}
    if live:
        live_map = read_live_pricing(order)
        if not live_map:
            raise ValueError('تعذّر قراءة الأسعار الحية من قاعدة بيانات الفرع.')

    # CONTRACT branch gate («OUR Contracted Branches» Block): a named account blocked at this branch
    # (personsdatabranches.personbranchdel='1') can't dispense here. Live sales only — a return mirrors the
    # original sale's branch, so it isn't re-gated.
    if live and order.doc_kind != 'return' and read_contract_branch_blocked(order):
        raise ValueError('هذا التعاقد غير مسموح به فى هذا الفرع (فرع محظور من التعاقد).')

    # CONTRACT coverage (live only): the account's per-classification discount + eligibility schedule
    # (custdiscounts, keyed by items.itemcode_alt3). Drives the deterministic line discount AND the
    # Blocked-item gate — an operator never types a contract discount; SOFTECH derives it. Empty schedule
    # (unreachable / not a contract) leaves the fed line.cust_discp untouched (offline / non-contract).
    disc_sched = (read_contract_discounts(order)
                  if (live and order.channel in _ACCOUNT_DISCOUNT_CHANNELS and order.doc_kind != 'return') else {})
    blocked = []

    computed_lines = []
    for line in order.lines.select_related('item').all():
        item = line.item
        src = live_map.get(str(line.softech_itemcode).strip()) if live else None
        if src:
            # authoritative live branch values (price/tax) + live stkbal cost
            item_sale_price = src['item_sale_price'] or 0
            sale_tax_pct    = src['sale_tax_pct'] or 0
            new_cost_price  = src['new_cost_price'] or 0
        else:
            # offline: prefer explicit line values, else the catalog mirror
            item_sale_price = line.item_sale_price or (item.pack_price if item else 0)
            sale_tax_pct    = line.sale_tax_pct    or (item.sale_tax_pct if item else 0)
            new_cost_price  = line.new_cost_price  or (item.cost_price if item else 0)

        cust_discp = line.cust_discp
        if disc_sched:
            # derive the contract discount from custdiscounts[acct, item.itemcode_alt3]; a missing or
            # allow_sell=0 / custdiscp_nomore='1' classification means the item is NOT dispensable
            # on this contract (native blocks it). Collect blocked items and reject after the loop.
            alt3 = (src or {}).get('alt3')
            cov = disc_sched.get(alt3) if alt3 else None
            if cov is None or cov['blocked']:
                blocked.append(str(line.softech_itemcode).strip())
                continue
            cust_discp = Decimal(str(cov['discp']))
            line.cust_discp = cust_discp

        c = pricing.compute_line(
            item_sale_price=item_sale_price, sale_tax_pct=sale_tax_pct,
            qty=line.qty, cust_discp=cust_discp, new_cost_price=new_cost_price,
        )
        line.item_sale_price     = item_sale_price
        line.sale_tax_pct        = sale_tax_pct
        line.trans_price         = c['trans_price']
        line.trans_price_total   = c['trans_price_total']
        line.item_sale_tax       = c['item_sale_tax']
        line.item_sale_price_tax = c['item_sale_price_tax']
        line.new_cost_price      = c['new_cost_price']
        if order.doc_kind == 'return' and order.return_of_invoice:
            line.return_of_invoice = order.return_of_invoice
        line.save()
        computed_lines.append(c)

    if blocked:
        raise ValueError('الأصناف التالية غير مسموح صرفها لهذا التعاقد: ' + '، '.join(blocked))

    if not computed_lines:
        raise ValueError('لا يمكن تجهيز أمر بدون أصناف.')

    hdr = pricing.compute_header(computed_lines)
    doc_value = hdr['doc_value']

    # Resolve tenders: explicit arg wins; else reuse the order's existing payment
    # rows (fixes the case where /ready is called without tenders but rows exist);
    # else split_payment() falls back to a single default tender == doc_value.
    if tenders is None:
        existing = list(order.payments.values('pay_type', 'amount'))
        tenders = existing or None

    # Fresh CONTRACT co-pay: with no operator-entered tenders, derive the patient(cash)/company(credit)
    # split from the contract's patient_paypercent (personsdata) so the writer emits fatstatuscode 50
    # + the two branchesales5 rows (native golden 7873). Any failure (unreachable / no rule) falls back
    # to the default 100%-credit posture below. Only meaningful for a live prepare (needs the branch DB).
    # PLATFORM account (doc 38, owner 2026-11-18): a marketplace platform's sale is 100% آجل on the
    # platform's account. No tenders → one credit tender; any cash/card tender is refused, never rewritten.
    if order.doc_kind != 'return' and is_platform_order(order):
        if tenders and any((t.get('pay_type') or 'cash') != 'credit' for t in tenders):
            raise ValueError(PLATFORM_CREDIT_ONLY_MSG)
        if not tenders:
            tenders = [{'pay_type': 'credit', 'amount': doc_value}]

    if tenders is None and order.channel == 'contract' and live and order.doc_kind != 'return':
        try:
            tenders = _contract_copay_tenders(order, doc_value, hdr['doc_value_gross']) or None
        except Exception:
            tenders = None

    pay, patient, norm_tenders = pricing.split_payment(order.channel, doc_value, tenders)

    # Payments MUST balance the order (within a cent) — a half-paid push would
    # leave the cashier with an inconsistent document.
    total_tenders = sum((Decimal(str(t['amount'])) for t in norm_tenders), Decimal('0'))
    due = Decimal(str(doc_value)) - Decimal(str(order.change_discount or 0))   # net of خصم فكة
    if abs(total_tenders - due) > Decimal('0.01'):
        raise ValueError(
            f'مجموع طرق السداد ({total_tenders}) لا يساوي المطلوب ({due}).'
        )

    order.doc_value       = doc_value
    order.doc_value_gross = hdr['doc_value_gross']
    order.doc_value_cogs  = hdr['doc_value_cogs']
    order.doc_value_tax   = hdr['doc_value_tax']
    order.doc_value_pay   = pay
    order.patient_payment = patient
    if not order.client_token:
        order.client_token = uuid.uuid4()
    order.status = SoftechSalesOrder.STATUS_READY
    order.save()

    # Rebuild payment rows from the resolved tenders so PG always reflects the
    # computed split (keeps doc_value_pay/patient_payment and the rows consistent).
    order.payments.all().delete()
    # carry the SOFTECH tender extras (currency/rate/cheque/card/internal serial) when the
    # caller passed full tender dicts that align 1:1 with the resolved split.
    extras = tenders if isinstance(tenders, list) and len(tenders) == len(norm_tenders) else []
    for i, t in enumerate(norm_tenders):
        src = extras[i] if i < len(extras) else {}
        card = src.get('card_brand', src.get('card_type'))
        SoftechSalesOrderPayment.objects.create(
            order=order, pay_type=t['pay_type'], amount=t['amount'],
            ref_invoice=(order.return_of_invoice or None),
            currency=(src.get('currency') or 'L.E'),
            exchange_rate=(src.get('exchange_rate') or 1),
            card_brand=(int(card) if str(card or '').isdigit() else None),
            cheque_date=(src.get('cheque_date') or src.get('due_date') or None),
            cheque_card_no=(src.get('cheque_card_no') or ''),
            internal_payserial=(str(src.get('internal_payserial') or '')),
        )
    return order


# ── 2. BUILD PAYLOAD — the exact column→value maps + SQL we WOULD send ──────────
def build_payload(order: SoftechSalesOrder):
    """
    Build (and return) the table→rows payload and the SQL statements the live writer
    would execute, WITHOUT touching SOFTECH. Used for the dry-run plan / UI preview.
    docnumber/paymentsno are shown as placeholders (allocated atomically at push).
    """
    doccode  = order.softech_doccode
    counter  = order.softech_counter_column
    branch   = order.softech_branchcode
    store    = order.store_code

    # points (personnewbal) — one live read of the channel-rep schedule (per points.py)
    _pts_total, _pts_breakdown = (_points.order_points(order) if order.softech_pic else (0, []))

    header = dict(HEADER_SENTINELS)
    header.update({
        'branchcode': branch, 'doccode': doccode, 'docnumber': '<@docnumber>',
        'docdate': '<today>', 'storecode': store,
        'ptcode': PTCODE_CUSTOMER, 'ptclassifcode': order.softech_ptclassifcode,
        'phcode': order.softech_pic, 'cust_branch_code': order.cust_branch_code,
        'usercode': order.seller_usercode, 'cashiercode': order.cashier_usercode or order.seller_usercode,
        'docvalue': str(order.doc_value), 'docvalue1': str(order.doc_value_gross),
        'docvalue2': str(order.doc_value_cogs), 'docvalue3': str(order.doc_value_tax),
        'docvaluepay': str(order.doc_value_pay), 'patientpayment': str(order.patient_payment),
        'docvaluebc': str(order.doc_value), 'docvaluepaybc': str(order.doc_value_pay),
        'personnewbal': str(_pts_total),   # points SOFTECH will award at finalization (see points.py)
        'refdoctorcode': order.referral_doctor_code or None,
        'vf2': softech_token(order),   # short idempotency marker (vf2 is varchar(15))
    })
    _comment = platform_comment(order)
    if _comment:
        header['comments'] = _comment   # platform order no. (doc 38) — same value _header_row writes
    # settlement type (طريقة السداد) is payment-mix driven — same rule as _header_row, so the DRY-RUN
    # PREVIEW shows the REAL fatstatus (co-pay 50/15, credit 10/15, cash 30/90) not the static sentinel.
    _pt = [str(p.pay_type) for p in order.payments.all()]
    if any(pt == 'credit' for pt in _pt) and any(pt != 'credit' for pt in _pt):
        header['fatstatuscode'], header['fatcurrentstatus'] = '50', '15'
    elif any(pt == 'credit' for pt in _pt):
        header['fatstatuscode'], header['fatcurrentstatus'] = '10', '15'
    else:
        header['fatstatuscode'], header['fatcurrentstatus'] = '30', '90'

    lines = []
    reservations = []
    for ln in order.lines.all():
        row = {
            'branchcode': branch, 'doccode': doccode, 'docnumber': '<@docnumber>',
            'docdate': '<today>', 'storecode': store,
            'itemcode': ln.softech_itemcode, 'transqty': str(ln.qty),
            'itemsaleprice': str(ln.item_sale_price), 'itemsaleprice_tax': str(ln.item_sale_price_tax),
            'itemsalestax': str(ln.item_sale_tax), 'transprice': str(ln.trans_price),
            'transprice_total': str(ln.trans_price_total), 'custdiscp': str(ln.cust_discp),
            'newcostprice': str(ln.new_cost_price),
            # preview annotations (not stktrans columns)
            'item_expiry': (str(ln.item_expiry) if ln.item_expiry else None),
            'batchno': ln.batchno or None, 'is_reservation': bool(ln.is_reservation),
        }
        if order.doc_kind == 'return':
            row['r_docnumber'] = str(order.return_of_invoice or 0)
        lines.append(row)
        if ln.is_reservation:
            reservations.append({'itemcode': ln.softech_itemcode, 'item_name': ln.item_name,
                                 'qty': str(ln.qty)})

    payments = []
    for p in order.payments.all():
        payments.append({
            'branchcode': branch, 'doccode': doccode, 'docnumber': '<@docnumber>',
            'paymentsno': '<@paymentsno>', 'paymenttype': p.softech_paymenttype,
            'paymentvalue': str(p.amount),
            'ref_docnumber': str(order.return_of_invoice or '<@docnumber>'),
            'creditcardtype': p.card_brand, 'cheqdate': (str(p.cheque_date) if p.cheque_date else None),
        })

    sql = _build_sql(branch, counter, len(lines), len(payments),
                     claim=bool(order.source_companies_raw or order.channel in CLAIM_CHANNELS),
                     nowqtyout=(nowqtyout_sync_enabled() and order.doc_kind == 'sale'))
    plan = {'header': header, 'lines': lines, 'payments': payments, 'sql': sql}
    # points: Σ floor(net × custdiscounts[rep, itemcode_alt3]/100), written to personnewbal, which
    # SOFTECH awards at the cashier's finalization (it copies personnewbal). Returns deduct.
    _eligible = _points.channel_earns_points(order.channel)
    _is_ret = order.doc_kind == 'return'
    plan['points'] = {
        'eligible': _eligible, 'preview': _pts_total, 'breakdown': _pts_breakdown,
        'pic': order.softech_pic or None,
        'note': (
            (f'سيُخصم من العميل {abs(_pts_total)} نقطة عند إنهاء المرتجع.' if _is_ret
             else f'سيكتسب العميل {_pts_total} نقطة عند إنهاء الكاشير (إن كان مسجلاً بنظام النقاط).')
            if _pts_total else ('هذه القناة لا تكتسب نقاطاً.'
                                if not _eligible else 'لا نقاط لهذه الأصناف.')),
    }
    if reservations:
        # out-of-stock lines settle as a separate حجز (80) document linked to the sale —
        # see reservation.py / SOFTECH_POS_RESERVATION_FLOW.md. Surfaced here so the preview
        # makes the reservation split explicit.
        plan['reservations'] = reservations
        plan['reservation_note'] = (
            f'{len(reservations)} صنف غير متوفر — سيُسجَّل كحجز (80) مرتبط بالبيع، '
            'ويُختار الباتش لاحقاً عند التسليم (180).')
    return plan


def _build_sql(branch, counter, n_lines, n_pay, *, claim=False, nowqtyout=False):
    """The statement sequence _execute_write runs (documentation/preview — NOT executed here).
    POS-13 (audit 2026-12-16): matches the real write — the counter is READ under HOLDLOCK and +1 is
    inserted (the INSERT triggers bump lastdocnumbers; we never UPDATE it), all reads come first (POS-4),
    one stktrans5 row per FEFO slice (a line can become several), claim channels add companiesitems5 +
    branchesalescc5, and the nowqtyout UPDATE appears only while POS_NOWQTYOUT_SYNC_ENABLED is ON."""
    stmts = [
        "BEGIN TRAN",
        "-- READS FIRST: points schedule, items (itemtrans/packqty/unitsaleprice), stkbalexpiry FEFO "
        "batches minus pending stktrans5",
        f"SELECT {counter} FROM lastdocnumbers HOLDLOCK WHERE branchcode='000'   -- @docnumber = value + 1",
        "INSERT INTO stktransm5 (...header columns..., vf2='POS<pk>') VALUES (...)",
    ]
    for i in range(n_lines):
        stmts.append(f"INSERT INTO stktrans5 (...line {i+1}, one row per FEFO batch / reservation slice...) "
                     "VALUES (...)")
    stmts.append("UPDATE stktrans5 SET item_partno = stkbalexpiry.batchno  -- dispensed batch slices only")
    if nowqtyout:
        stmts.append("UPDATE stkbal SET stkbal.nowqtyout = stkbal.nowqtyout + <qty> "
                     "WHERE stkbal.storecode=<store> AND stkbal.itemcode=<item>  -- per dispensed item")
    for i in range(n_pay):
        stmts += [
            "SELECT paymentsno FROM lastdocnumbers HOLDLOCK WHERE branchcode='000'   -- @paymentsno = value + 1",
            f"INSERT INTO branchesales5 (...tender {i+1}...) VALUES (..., paymentsno=@paymentsno, ...)",
        ]
    if claim:
        stmts += ["INSERT INTO companiesitems5 (...claim row...) VALUES (...)",
                  "INSERT INTO branchesalescc5 (...credit/cost-center row...) VALUES (...)"]
    stmts += ["-- VERIFY-READBACK: header (by vf2) + lines + payments + companions on the full key "
              "(branchcode, doccode, docnumber, docdate)", "COMMIT"]
    return stmts


# ── 3. PUSH — guarded; NO SOFTECH WRITE while the gate is off ────────────────────
def push_order(order: SoftechSalesOrder, *, dry_run=True, live=False, confirmed_not_landed=False):
    """
    Prepare + build the payload. With POS_WRITER_ENABLED off (current state, no test
    instance) this NEVER writes to SOFTECH — it returns the dry-run plan only.

    The live path (gate on + test instance) will, inside ONE Sybase transaction on the
    branch DB: allocate the serial (UPDATE+read = row lock), INSERT the 3 tables,
    verify-readback, COMMIT — or rollback on any mismatch. That block is intentionally
    left unimplemented until it can be validated on SOFTECH_TEST_HOST.
    """
    # Idempotency: if this order already landed in SOFTECH, NEVER write it again — return
    # the existing docnumber. This is what prevents a retry/flush from duplicating a sale.
    if order.softech_docnumber and order.status in (
            SoftechSalesOrder.STATUS_PUSHED, SoftechSalesOrder.STATUS_SETTLED):
        return {'mode': 'idempotent', 'wrote_to_softech': False, 'already_pushed': True,
                'order_id': order.pk, 'docnumber': int(order.softech_docnumber)}
    # A previous push may have committed with the reply lost. The cashier settling it moves it out of
    # stktransm5 and SOFTECH drops our vf2 tag on the final document (checked live 2026-11-16, branch 130),
    # so a retry could no longer find it and would post the sale twice (full audit S-1). Only a person who
    # checked SOFTECH re-pushes it (confirmed_not_landed=True); the pending-table vf2 check still runs.
    if (order.status == SoftechSalesOrder.STATUS_PUSH_FAILED and is_outcome_unknown(order)
            and not confirmed_not_landed):
        return {'mode': 'outcome_unknown', 'wrote_to_softech': False, 'ok': False, 'blocked': True,
                'order_id': order.pk,
                'detail': 'انقطع الاتصال بعد إرسال الطلب للكاشير ولا نعرف هل حُفظ في SOFTECH — '
                          'راجع شاشة الكاشير/SOFTECH قبل إعادة الإرسال.'}
    # Allow retry from queued / push_failed too (a transient branch outage shouldn't strand it).
    if order.status not in (SoftechSalesOrder.STATUS_DRAFT, SoftechSalesOrder.STATUS_READY,
                            SoftechSalesOrder.STATUS_QUEUED, SoftechSalesOrder.STATUS_PUSH_FAILED):
        raise ValueError(f'Cannot push from status={order.status}')
    if order.status == SoftechSalesOrder.STATUS_DRAFT:
        prepare_order(order, live=live)

    plan = build_payload(order)

    if not writer_enabled() or dry_run:
        logger.info('[pos_orders] DRY-RUN push order=%s (writer_enabled=%s) — no SOFTECH write',
                    order.pk, writer_enabled())
        return {'mode': 'dry_run', 'wrote_to_softech': False, 'order_id': order.pk, 'plan': plan}

    # ── Item-restriction guard: refuse items PROHIBITED for this doc_kind (archived, or the item card's
    # customer handling itemtrans3 blocks sale/return) — native refuses them (منع الصرف). Reject up front.
    from . import stock as _stock
    _restr = _stock.check_item_restrictions(order)
    if _restr:
        order.status = SoftechSalesOrder.STATUS_PUSH_FAILED
        order.erp_error = 'RESTRICTED — ' + '؛ '.join(e['detail'] for e in _restr)
        order.save(update_fields=['status', 'erp_error', 'updated_at'])
        logger.warning('[pos_orders] order=%s REJECTED (item restriction): %s', order.pk, _restr)
        return {'mode': 'commit', 'wrote_to_softech': False, 'ok': False,
                'order_id': order.pk, 'restriction_errors': _restr}

    # ── POS-8 account-code guard (POS_REQUIRE_CUST_BRANCH_ENABLED, default OFF): a named-account / credit
    # sale with no cust_branch_code settles with NO customer debt. The view refuses it too; this covers
    # the flush job/command and replacement legs that call push_order directly. Refuse BEFORE any write.
    from .validators import missing_cust_branch_code, CUST_BRANCH_REQUIRED_MSG
    if missing_cust_branch_code(order):
        if require_cust_branch_enabled():
            order.status = SoftechSalesOrder.STATUS_PUSH_FAILED
            order.erp_error = 'ACCOUNT — ' + CUST_BRANCH_REQUIRED_MSG
            order.save(update_fields=['status', 'erp_error', 'updated_at'])
            logger.warning('[pos_orders] order=%s REJECTED (no cust_branch_code)', order.pk)
            return {'mode': 'commit', 'wrote_to_softech': False, 'ok': False, 'order_id': order.pk,
                    'account_errors': [{'field': 'cust_branch_code', 'detail': CUST_BRANCH_REQUIRED_MSG}]}
        logger.warning('[pos_orders] order=%s live push without cust_branch_code (channel=%s) — '
                       'POS_REQUIRE_CUST_BRANCH_ENABLED is off, not refused', order.pk, order.channel)

    # ── OOS guard: refuse an order we can't finalize (we don't write حجز 80), matching native
    # منع الصرف (RAISERROR 21225 on reservation-disabled branches). Reject BEFORE any write.
    if _stock.enabled():
        oos = _stock.check_order_stock(order)
        if oos:
            order.status = SoftechSalesOrder.STATUS_PUSH_FAILED
            order.erp_error = 'OOS — ' + '؛ '.join(e['detail'] for e in oos)
            order.save(update_fields=['status', 'erp_error', 'updated_at'])
            logger.warning('[pos_orders] order=%s REJECTED (out of stock): %s', order.pk, oos)
            return {'mode': 'commit', 'wrote_to_softech': False, 'ok': False,
                    'order_id': order.pk, 'stock_errors': oos}

    # ── LIVE COMMIT PATH (gated by POS_WRITER_ENABLED; run OFF-PEAK) ─────────────
    # Same _execute_write as the validated rollback probe — but COMMIT on a clean
    # verify-readback. Allocation is the native read+1 pattern (triggers bump the
    # counters). On any mismatch/error → rollback + push_failed (never a partial row).
    if not order.branch or not order.branch.effective_db_host:
        raise ValueError('Order branch has no db_host.')
    from config.sybase import get_branch_connection

    seller = (order.seller_usercode
              or getattr(settings, 'POS_DEFAULT_SELLER_USERCODE', '') or '1')
    # Atomic claim (Batch 2, P-11): ONE conditional UPDATE in PostgreSQL — exactly one caller
    # (push button, flush job, flush command) can move this order to PUSHING; any other caller
    # holding the same order gets 0 rows and stops BEFORE touching SOFTECH. A plain save here let
    # two callers both pass the in-memory status check and both write the pending order.
    was_queued = order.status == SoftechSalesOrder.STATUS_QUEUED   # N4: see the refusal branch below
    claimable = SoftechSalesOrder.objects.filter(
        pk=order.pk,
        status__in=(SoftechSalesOrder.STATUS_DRAFT, SoftechSalesOrder.STATUS_READY,
                    SoftechSalesOrder.STATUS_QUEUED, SoftechSalesOrder.STATUS_PUSH_FAILED),
    )
    if not confirmed_not_landed:        # S-1: never claim an outcome-unknown order automatically
        claimable = claimable.exclude(erp_error__startswith=OUTCOME_UNKNOWN)
    claimed = claimable.update(status=SoftechSalesOrder.STATUS_PUSHING, updated_at=timezone.now())
    if not claimed:
        logger.warning('[pos_orders] order=%s already being pushed by another caller — skipped', order.pk)
        return {'mode': 'busy', 'wrote_to_softech': False, 'ok': False, 'busy': True,
                'order_id': order.pk,
                'detail': 'الطلب قيد الإرسال من عملية أخرى — لم يُكتب مرة ثانية'}
    order.status = SoftechSalesOrder.STATUS_PUSHING

    conn = None
    commit_sent = False
    try:
        conn = get_branch_connection(order.branch.effective_db_host, order.branch.effective_db_port,
                                     order.branch.db_name or 'SOFTECHDB9', charset=_write_charset())
        # Crash-recovery: a previous attempt may have COMMITTED before PG saved the number.
        # Adopt the existing row (by our vf2 tag) instead of writing a duplicate. Done
        # OUTSIDE the transaction so the read can't leave a ResultSet open across DML.
        recovered = _pending_docnumber_by_vf2(conn, order)
        if recovered is not None:
            order.softech_docnumber = recovered
            order.status = SoftechSalesOrder.STATUS_PUSHED
            order.save(update_fields=['softech_docnumber', 'status', 'updated_at'])
            logger.warning('[pos_orders] order=%s recovered existing SOFTECH docnumber %s (vf2) — '
                           'no re-insert', order.pk, recovered)
            return {'mode': 'idempotent_recovered', 'wrote_to_softech': False,
                    'already_pushed': True, 'order_id': order.pk, 'docnumber': recovered}
        conn.begin()
        w = _execute_write(conn, order, seller)
        if not w['ok']:
            conn.rollback()
            order.status = SoftechSalesOrder.STATUS_PUSH_FAILED
            order.erp_error = f'verify-readback mismatch: {w}'
            order.save(update_fields=['status', 'erp_error', 'updated_at'])
            logger.error('[pos_orders] order=%s push FAILED (readback mismatch) — rolled back', order.pk)
            return {'mode': 'commit', 'wrote_to_softech': False, 'ok': False,
                    'order_id': order.pk, 'readback': w}
        commit_sent = True
        conn.commit()                                 # ← the only place we persist to SOFTECH
    except Exception as exc:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        # Branch/SOFTECH unreachable → QUEUE (no serial was allocated, so no duplication
        # risk). A scheduler/flush retries it when the branch comes back. Any OTHER error
        # is a real failure → push_failed + raise.
        if conn is None and _is_unreachable(exc):
            order.status = SoftechSalesOrder.STATUS_QUEUED
            order.erp_error = f'branch unreachable, queued: {exc}'
            order.save(update_fields=['status', 'erp_error', 'updated_at'])
            logger.warning('[pos_orders] order=%s QUEUED (branch unreachable): %s', order.pk, exc)
            return {'mode': 'queued', 'wrote_to_softech': False, 'ok': False,
                    'queued': True, 'order_id': order.pk}
        # N4 (I1): a gate refusal of the CLICKER on an order an authorised push had already queued
        # puts it back to queued (the system flush job finishes it), not push_failed. Safe: the
        # refusal comes at connect or at the first statement, before any serial is allocated.
        if was_queued and _is_gate_refusal(exc):
            order.status = SoftechSalesOrder.STATUS_QUEUED
            order.erp_error = f'refused for this user, kept queued: {exc}'
            order.save(update_fields=['status', 'erp_error', 'updated_at'])
            logger.warning('[pos_orders] order=%s refused by the SOFTECH gate - kept QUEUED: %s',
                           order.pk, exc)
            raise
        order.status = SoftechSalesOrder.STATUS_PUSH_FAILED
        # Before commit() an error leaves an uncommitted transaction that SOFTECH rolls back. At or after
        # it, the sale may be on the cashier screen: mark the outcome unknown (S-1) — never auto-retried.
        order.erp_error = f'{OUTCOME_UNKNOWN}{exc}' if commit_sent else str(exc)
        order.save(update_fields=['status', 'erp_error', 'updated_at'])
        logger.error('[pos_orders] order=%s push EXCEPTION (%s): %s', order.pk,
                     'OUTCOME UNKNOWN' if commit_sent else 'rolled back', exc)
        raise
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    order.softech_docnumber = w['docnumber']
    order.softech_docdate   = timezone.localdate()   # Cairo date, as SOFTECH getdate() (audit S-13)
    order.status            = SoftechSalesOrder.STATUS_PUSHED
    order.erp_executed_at   = timezone.now()
    order.erp_payload       = plan
    order.erp_readback      = w
    order.erp_error         = ''
    order.save()
    logger.info('[pos_orders] order=%s PUSHED → softech docnumber=%s', order.pk, w['docnumber'])
    if w.get('points_rate_unread'):
        # D-11: posted with 0 points because the rate read failed → one review record (never raises)
        from .live_checks import record_gap
        from .models import PosLiveCheckGap
        record_gap(order, PosLiveCheckGap.KIND_POINTS,
                   detail='تعذّر قراءة جدول النقاط من الفرع — سُجّل البيع بدون نقاط')
    return {'mode': 'commit', 'wrote_to_softech': True, 'ok': True,
            'order_id': order.pk, 'docnumber': w['docnumber'], 'readback': w, 'plan': plan}


# ── 3b. ROLLBACK PROBE — execute the REAL inserts on prod, then ROLL BACK ────────
# Validates the live write against production with ZERO persistence: no committed
# rows, no serial gap (the counter UPDATE is rolled back too), and it can never be
# settled. The danger in the whole flow is SETTLEMENT (stock/points/e-invoice) — a
# rolled-back probe never reaches it. See spec §6h.

class _Raw:
    """Marks a value as an inline SQL expression (e.g. a date), not a bound param."""
    def __init__(self, sql):
        self.sql = sql


# A datetime literal is pasted inside  convert(datetime, '<text>')  (inline INSERTs — the
# bound INSERT path doesn't land rows on this ASE), so <text> must only ever be a real
# date / datetime: 'YYYY-MM-DD', 'YYYY-MM-DD HH:MM:SS' or with a fraction (cloned SOFTECH rows).
_DT_TEXT = re.compile(r'\d{4}-\d{2}-\d{2}( \d{2}:\d{2}:\d{2}(\.\d{1,6})?)?')


def _dt_literal(text, add_midnight=False):
    """convert(datetime, '<text>') for a validated date/datetime text; ValueError otherwise."""
    s = str(text).strip()
    if not _DT_TEXT.fullmatch(s):
        raise ValueError('تاريخ غير صالح في بيانات الفاتورة')
    datetime.strptime(s[:10], '%Y-%m-%d')            # a real calendar date (no 2026-13-45)
    if add_midnight and len(s) == 10:
        s += ' 00:00:00'
    return _Raw(f"convert(datetime, '{s}')")


_TODAY_MIDNIGHT = _Raw("convert(datetime, convert(char(8), getdate(), 112))")  # today 00:00
_NOW = _Raw("getdate()")


# Each statement runs on a FRESH cursor that is closed immediately — leaving a
# ResultSet open on the shared connection silently breaks subsequent DML inside the
# same transaction (observed in probe #1). The transaction lives on the connection,
# so per-statement cursors stay within it.
def _exec(conn, sql, params=None):
    cur = conn.cursor()
    try:
        cur.execute(sql, params or [])
    finally:
        cur.close()


def _q1(conn, sql, params=None):
    cur = conn.cursor()
    try:
        cur.execute(sql, params or [])
        return cur.fetchone()
    finally:
        cur.close()


def _sql_literal(val):
    """Render a value as an inline SQL literal. (jConnect's parameterized INSERT
    path silently fails to land rows on this ASE; inline literals work. Our values
    are controlled numbers / short ascii codes, so this is safe — strings are still
    single-quote-escaped.)"""
    if isinstance(val, _Raw):
        return val.sql
    if val is None:
        return 'NULL'
    if isinstance(val, bool):
        return '1' if val else '0'
    if isinstance(val, int):
        return str(val)
    if isinstance(val, (float, Decimal)):
        return str(float(val))
    # String literal. Pre-encode for the iso_1 write connection so Arabic (patient names, item labels)
    # lands correctly in the cp1256 columns; ASCII is unchanged. See _write_charset / _enc_arabic.
    return "'" + _enc_arabic(str(val)).replace("'", "''") + "'"


def _exec_insert(conn, table, row: dict):
    """INSERT one row using inline literals (see _sql_literal)."""
    cols = list(row.keys())
    vals = [_sql_literal(row[c]) for c in cols]
    _exec(conn, f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(vals)})")


# Channel-dependent header fields (verified native): fat* drive طريقة السداد.
#   cash 7021 / delivery 7831 → 30/90 (نقدى), cust_professional '2'
# cust_professional is CHANNEL-specific: only contract(ptclassif 10) & employee(11) → '6'; every other
# channel → '2' (including credit compensation(17)/donations(16) — native writes '2' there). fat codes are
# NOT here — they are payment-driven (see _header_row). Verified population-wide (2026, all branches).
# cust_professional: only CONTRACT (ptclassif 10) writes '6'; every other channel — including EMPLOYEE
# (ptclassif 11) — writes '2' (verified vs native: contract 7047 → 6, employee 7875 → 2, cash/delivery → 2).
_CHANNEL_CUST_PROF = {'cash': '2', 'delivery': '2', 'permanent': '2', 'contract': '6', 'employee': '2'}


def _header_row(order, docnumber, seller, personnewbal=None, earns_points=True):
    f = lambda v: float(v or 0)
    # native header fields captured from the source order (contract/patient sales need
    # cust_professional set or the RETURN is rejected — see the 452775 fix).
    h = order.source_header_raw or {}
    # cust_professional: native sets this per channel (cash=2, contract=6). LEAVING IT NULL makes the
    # cashier's finalization recompute personnewbal to 0 → a cash customer loses points (verified
    # live: our 7007 with cust_professional=None earned 0 despite personnewbal=221).
    # fat codes (طريقة السداد) are PAYMENT-COMPOSITION driven (verified population-wide, 90k+ sales, ALL
    # channels incl. compensation/donations/card): cash-only or no tender → 30/90 (نقدى); credit-only →
    # 10/15 (آجل); cash+credit → 50/15 (مشتركة co-pay). So a 100%-credit contract is 10/15, a co-pay
    # contract is 50/15, a card sale is 30/90 (card=40 is non-credit). (Branch 140's transient 50/90 on
    # cash Apr–May 2026 was a reverted config artifact.)
    _pt = [str(p.pay_type) for p in order.payments.all()]
    _has_credit = any(pt == 'credit' for pt in _pt)
    _has_cash = any(pt != 'credit' for pt in _pt)
    if _has_cash and _has_credit:
        fatstatus, fatcurrent = '50', '15'
    elif _has_credit:
        fatstatus, fatcurrent = '10', '15'
    else:
        fatstatus, fatcurrent = '30', '90'
    # cust_professional is CHANNEL-specific (NOT payment-driven): only contract(10)/employee(11) → '6';
    # EVERY other channel → '2', including credit ones — compensation(17) & donations(16) are credit
    # tenders yet native writes cust_professional='2' (verified). See _CHANNEL_CUST_PROF.
    cust_prof = (h.get('cust_professional') or _CHANNEL_CUST_PROF.get(order.channel)
                 or getattr(settings, 'POS_DEFAULT_CUST_PROFESSIONAL', '2'))
    # SOFTECH manager-override stamp (verified 2026-08-30 via `investigate_override`):
    # a Ctrl+M / OFFERS-authorized discount records the override manager's usercode in
    # stktransm5.supp_main_code (89 = OFFERS). We set it for offer-discounted orders so
    # the high discount is PRE-AUTHORIZED and the cashier's settlement accepts it —
    # exactly like a manual Ctrl+M sale. Empty otherwise (native default).
    _offer_override = ''
    if any(str(getattr(l, 'discount_source', 'manual')) == 'offer' and float(l.cust_discp or 0) > 0
           for l in order.lines.all()):
        _offer_override = str(getattr(settings, 'POS_OFFERS_OVERRIDE_USERCODE', '89'))
    return {
        'branchcode': order.softech_branchcode, 'doccode': order.softech_doccode,
        'docnumber': int(docnumber), 'docdate': _TODAY_MIDNIGHT,
        'docvalue': f(order.doc_value), 'cust_branch_code': order.cust_branch_code or None,
        'origintaxp': f(h.get('origintaxp')), 'custdiscp': f(h.get('custdiscp')),
        'cust_professional': cust_prof,
        'cust_branch_store': (h.get('cust_branch_store') or None),
        # docnumber2=0 marks a STANDALONE sale (not linked to another doc). Native sets 0 on every
        # sale; leaving it NULL made the cashier classify a CASH sale as مشتركة instead of نقدى
        # (verified: the only header field differing from native 7808). supp_main_code='' likewise.
        'docnumber2': 0, 'supp_main_code': _offer_override,
        'specialdiscp': 0.0, 'storecode': order.store_code,
        'docvaluepay': f(order.doc_value_pay), 'fatstatuscode': fatstatus,
        'ptcode': PTCODE_CUSTOMER, 'ptclassifcode': order.softech_ptclassifcode,
        'docvaluereturn': 0.0, 'fatcurrentstatus': fatcurrent, 'saleprice_extrap': 0.0,
        'usercode': seller or None, 'trans_time': _NOW, 'patientpayment': f(order.patient_payment),
        'docvalue1': f(order.doc_value_gross), 'docvalue2': f(order.doc_value_cogs),
        'docvalue3': f(order.doc_value_tax), 'phcode': order.softech_pic or None,
        # points (personnewbal): finalization RECOMPUTES header personnewbal = Σ line vf4, so this must
        # equal the sum of the per-line points. Non-points channels (contract/insurance) write NULL —
        # native 7824 had personnewbal=NULL & vf4=NULL (contract earns nothing). Cash/delivery pass the
        # computed total (reservation-inclusive; points accrue at SAVE, per user).
        'personnewbal': (None if not earns_points
                         else (float(personnewbal) if personnewbal is not None
                               else (float(_points.order_points(order)[0]) if order.softech_pic else 0.0))),
        'docvaluebc': f(order.doc_value), 'bcrate': 1.0, 'bcurrency': 1,
        'docvaluepaybc': f(order.doc_value_pay),
        'cashiercode': (order.cashier_usercode or seller) or None, 'mitemsys': 'AR', 'origdoc': 5,
        'refdoctorcode': order.referral_doctor_code or None, 'vf2': softech_token(order),
        # platform orders only: «طلبات #123» so accounts match the sale to the platform statement (doc 38).
        # Native POS leaves comments empty; every other sale still does.
        **({'comments': _c} if (_c := platform_comment(order)) else {}),
    }


def _fefo_batches(conn, store_code, itemcode):
    """FEFO batch balances for an item at a store: [(expiry 'YYYY-MM-DD', qty float, batchno str|None)],
    earliest-expiry first. SOFTECH keeps the per-batch detail in `stkbalexpiry`; for HQ the central
    store's rows are under branchcode='0' while stkbal aggregates under the branch — so we key on
    storecode (unique within the branch DB) and ignore branchcode, which returns the same batches the
    native POS shows (verified: item 3476 store 100 → 0.4 @ 2028-10-10).

    POS-3 (audit 2026-12-16): stkbalexpiry only moves when a pending order is SETTLED, so every batch
    quantity already promised to a pending sale (any terminal — native or ours) is subtracted first:
    Σ stktrans5.transqty of pending SALE lines (doccode 115) on that store/item/expiry. Reservation slices
    (s_doccode '100') hold no stock and pending returns are not counted back (conservative). Without this
    two pending orders could draw the same batch → negative stkbalexpiry or RAISERROR 21225 at the cashier.
    Behind POS_PENDING_STOCK_SUBTRACT_ENABLED (default OFF = the raw stkbalexpiry balances, as before),
    because it changes which sales pass / get reserved at checkout."""
    subtract = pending_stock_subtract_enabled()
    cur = conn.cursor()
    pending = {}
    try:
        cur.execute("SELECT itemexpirydate, itemqty, batchno FROM stkbalexpiry "
                    "WHERE storecode=? AND itemcode=? AND itemqty>0 ORDER BY itemexpirydate",
                    [str(store_code), str(itemcode)])
        rows = cur.fetchall()
        if subtract:
            cur.execute("SELECT itemexpirydate, SUM(transqty) FROM stktrans5 "
                        "WHERE storecode=? AND itemcode=? AND doccode='115' AND itemexpirydate IS NOT NULL "
                        "AND isnull(s_doccode, '') <> '100' GROUP BY itemexpirydate",
                        [str(store_code), str(itemcode)])
            for r in cur.fetchall():
                if r[0] is not None:
                    k = str(r[0])[:10]
                    pending[k] = pending.get(k, 0.0) + float(r[1] or 0)
    finally:
        cur.close()
    out = []
    for r in rows:
        if r[0] is None:
            continue
        exp = str(r[0])[:10]
        qty = float(r[1] or 0)
        if not subtract:                             # switch OFF: exactly the old tuple
            bno = (str(r[2]).strip() if r[2] is not None else '')
            out.append((exp, qty, (bno or None)))
            continue
        held = min(qty, pending.get(exp, 0.0))      # several rows on one expiry: earliest rows absorb first
        if held > 0:
            pending[exp] -= held
            qty -= held
        if qty <= 1e-9:
            continue
        bno = (str(r[2]).strip() if r[2] is not None else '')
        out.append((exp, round(qty, 5), (bno or None)))
    return out


def _coupon_serial_alloc(conn, order, line, qty):
    """Served gift coupon (118639) carrying the serial printed on the coupon (line.batchno): take
    EXACTLY that serial's stock row (its unique expiry), never FEFO — FEFO pushed some other coupon's
    serial to SOFTECH. The coupon guard has already verified the serial; if its row is not in this
    store the push is refused rather than silently selling another coupon. None = not a coupon line."""
    from apps.vouchers import coupons
    if str(line.softech_itemcode or '').strip() != coupons.served_item():
        return None
    parsed = coupons.parse_serial(line.batchno)
    if not parsed:
        return None
    serial = parsed[2]
    cur = conn.cursor()
    cur.execute("SELECT itemexpirydate, itemqty FROM stkbalexpiry "
                "WHERE storecode=? AND itemcode=? AND batchno=? AND itemqty>0",
                [str(order.store_code), str(line.softech_itemcode), serial])
    row = cur.fetchone()
    if not row or row[0] is None or float(row[1] or 0) < float(qty):
        raise ValueError(f'الكوبون {serial} غير موجود في مخزون المخزن {order.store_code} — لم يُرسل.')
    return {'qty': qty, 'expiry': str(row[0])[:10], 'batchno': serial, 's_doccode': '000',
            'reservation': False}


def _allocate_line(conn, order, line, stock_controlled):
    """Split ONE order line the way native's POS does at entry (verified against native pending 7818):
    throw the AVAILABLE qty onto dispensed line(s) — one per FEFO batch, carrying that batch's real
    expiry + batchno (item_partno) — and the remaining shortfall onto a single RESERVATION line
    (placeholder expiry 2012-12-12, s_doccode='100', item_partno='Reservation'). Native BLOCKS saving a
    single over-qty line ("رجاء توزيع كمية الصنف على سطرين حسب الرصيد المتاح"), so we must pre-split.
    Returns a list of alloc dicts: {qty:Decimal, expiry:str|None, batchno, s_doccode, reservation:bool}."""
    from decimal import Decimal as _D
    q = _D(str(line.qty or 0))
    if q <= 0 or not stock_controlled:
        # zero-qty or SERVICE/non-stocked item (items.itemtrans='0'): a single plain line, no batch,
        # never reserved (no physical stock to dispense or reserve).
        return [{'qty': q, 'expiry': None, 'batchno': None, 's_doccode': None, 'reservation': False}]
    coupon = _coupon_serial_alloc(conn, order, line, q)
    if coupon is not None:
        return [coupon]
    allocs, remaining = [], q
    for exp, bqty, bno in _fefo_batches(conn, order.store_code, line.softech_itemcode):
        if remaining <= 0:
            break
        take = min(remaining, _D(str(bqty)))
        if take <= 0:
            continue
        allocs.append({'qty': take, 'expiry': exp, 'batchno': bno, 's_doccode': '000', 'reservation': False})
        remaining -= take
    if remaining > 0:
        # shortfall → reservation line (native pre-split). On a reservation-DISABLED branch the OOS
        # guard already rejected the order, so we only reach here when reservation is enabled.
        # itemexpirydate on the reservation line is CHANNEL-driven (verified across native goldens):
        # a CLAIM channel (contract/employee/permanent/insurance) stamps the 2012-12-12 placeholder —
        # even on a fully-reserved item (golden 7875 employee: 113275/120049); a non-claim channel
        # (cash/delivery) leaves it NULL (golden 7872 delivery). `partial` kept for reference only.
        allocs.append({'qty': remaining, 'expiry': None, 'batchno': 'Reservation',
                       's_doccode': '100', 'reservation': True, 'partial': bool(allocs),
                       'placeholder': order.channel in CLAIM_CHANNELS})
    return allocs


def _line_row(order, line, docnumber, seller, alloc, line_points=None, first=True, dblflag=1,
              packqty=0.0, unitprice=0.0):
    """Build ONE stktrans5 row for a single allocation slice of an order line (see _allocate_line).
    `dblflag` is the document-wide running slice counter (1,2,3…) — SOFTECH's UNIQUE index
    stktrans5_x is (branchcode,doccode,docnumber,docdate,storecode,itemcode,dblitemflag), so two
    slices of the SAME item must carry distinct dblitemflag; native uses a global 1-based sequence
    in entry order (verified 7818: 3476→1/2, 99589→3/4, 127917→5/6, 34062→7).
    Pkg+Unit fields (verified native 7822 on HQ + 456285 on branch 130, universal): native decomposes
    each qty into whole packages + loose units and stores the LOOSE-UNIT count in `pharmacydiscp`
    (= frac(transqty)×packqty) and the unit price in `bonusqty`. HQ runs "Items Quantities AS
    Pkg+Unit", whose RETURN screen reads pharmacydiscp for the unit column — a 0 there makes a
    sub-package line fail with "In-Consistency of Item Quantity as Pkg & Unit"."""
    f = lambda v: float(v or 0)
    is_return = order.doc_kind == 'return' and order.return_of_invoice
    sub_qty = float(alloc['qty'])
    unit_price = f(line.trans_price)                 # per-UNIT net trans price (unchanged across slices)
    loose_units = loose_units_from_qty(sub_qty, packqty)   # pharmacydiscp — SOFTECH-exact (see helper)
    row = {
        'branchcode': order.softech_branchcode, 'doccode': order.softech_doccode,
        'docnumber': int(docnumber), 'docdate': _TODAY_MIDNIGHT, 'storecode': order.store_code,
        'itemcode': line.softech_itemcode, 'transqty': sub_qty,
        'transprice': unit_price, 'newcostprice': f(line.new_cost_price),
        'itemsaleprice': f(line.item_sale_price), 'itemsalestax': f(line.item_sale_tax),
        'itemsaleprice_tax': f(line.item_sale_price_tax),
        # Pkg+Unit decomposition native writes on EVERY line: loose units in pharmacydiscp, unit price
        # in bonusqty (both required for HQ's Pkg+Unit return screen to reconcile the qty).
        # additionaldiscp stores the LINE VAT RATE (verified taxed golden 7879/7880: 14 on a 14%-VAT item,
        # 0 on a 0-VAT item), NOT an extra discount — the discount is % on the tax-inclusive price, and the
        # %-disc/%-VAT order is commutative so pricing.compute_line already matches SOFTECH's method-3.
        'pharmacydiscp': float(loose_units), 'additionaldiscp': f(getattr(line, 'sale_tax_pct', 0)),
        # only qty + qty×price scale per slice; the per-unit prices/taxes/cost stay the same (native 7818).
        # 2 dp — SOFTECH stores transprice_total rounded to 2 (golden 7871: 0.33333×54.6 → 18.20, not 18.1998).
        'transprice_total': round(sub_qty * unit_price, 2), 'custdiscp': f(line.cust_discp),
        'specialdiscp': 0.0, 'bonusqty': f(unitprice), 'dblitemflag': int(dblflag),
        'usercode': seller or None, 'trans_time': _NOW, 'personcode': order.cust_branch_code or None,
        # r_docnumber: NULL by default; the batch-dispensed slice below stamps 0 (native writes 0 ONLY
        # on a real-batch SALE line — verified vs golden 7870/7872; no-batch & reservation slices stay
        # NULL). A real return carries the original invoice number here.
        'r_docnumber': (int(order.return_of_invoice) if is_return else None),
        'retqty': 0.0,   # native pending = 0; settlement sets it to transqty. NEVER leave NULL
                         # (a NULL retqty makes the settled sale un-returnable — observed on 452775).
    }
    # Slice kind (from _allocate_line, verified field-by-field against native cashier golden 7872):
    #  • reservation slice (shortfall): item_partno='Reservation', s_doccode='100', r_docnumber NULL,
    #    r_docdate NULL. itemexpirydate is CHANNEL-driven (verified across goldens 7872/7873/7875): a CLAIM
    #    channel (contract/employee/permanent/insurance) stamps the 2012-12-12 placeholder (alloc['placeholder'])
    #    even on a FULLY-reserved item (7875 employee 113275/120049); cash/delivery leave it NULL (7872).
    #    The cashier's finalization later creates the حجز (80) and picks the real batch at dispense.
    #  • dispensed slice (real batch): item_partno = the batch's stkbalexpiry.batchno (e.g. 'تحت
    #    التصريف' for a clearance batch, else NULL), the batch's real itemexpirydate, s_doccode='000',
    #    r_docnumber 0, r_docdate 1900-01-01.
    #  • service / no-batch slice: s_doccode='000', item_partno='' (EMPTY string, not NULL),
    #    itemexpirydate NULL, r_docnumber NULL, r_docdate NULL.
    if alloc.get('reservation'):
        row['item_partno'] = 'Reservation'
        row['s_doccode'] = '100'
        if alloc.get('placeholder'):   # claim-channel reservation → native stamps placeholder expiry
            row['itemexpirydate'] = _raw_value({'__dt__': RESERVATION_PLACEHOLDER_EXPIRY})
    elif alloc.get('expiry'):
        # item_partno = the batch's stkbalexpiry.batchno (a clearance status like 'تحت التصريف').
        # NOT written here — jConnect cannot send Arabic in a statement (cp1256 garbles it to '?',
        # utf8 is rejected by the server), so the caller copies it SERVER-SIDE after the INSERT.
        row['itemexpirydate'] = _raw_value({'__dt__': f"{alloc['expiry']} 00:00:00"})
        row['s_doccode'] = '000'
        if not is_return:
            row['r_docnumber'] = 0
        row['r_docdate'] = _raw_value({'__dt__': '1900-01-01 00:00:00'})
    else:
        # service / non-stockable / no-batch dispensed slice — native writes s_doccode '000' + an
        # EMPTY item_partno (not NULL); expiry / r_docnumber / r_docdate stay NULL.
        row['s_doccode'] = '000'
        row['item_partno'] = ''
    # vf4 = this slice's loyalty POINTS (SMALLINT). SOFTECH sums the line vf4 → header personnewbal →
    # the picpoints award at finalization. Points channels (cash/delivery): per-slice floor — native 7818
    # split 127917 → 117+58=175, NOT the single-line floor 176; a NULL vf4 on ANY line zeros the whole
    # award (7015), so write 0 (never NULL) for a 0-rate item. Non-points channels (contract/insurance):
    # line_points is None → write vf4 NULL, matching native 7824 (contract earns nothing).
    row['vf4'] = (None if line_points is None else int(line_points))
    return row


# Columns we OVERRIDE when copying a cloned native line (new identity / fresh stamps);
# everything else in source_raw is reproduced verbatim (itemexpirydate, newqty,
# bonusqty, dblitemflag, suppliercode, custdiscp, prices, …).
_LINE_OVERRIDE = {'docnumber', 'docdate', 'trans_time', 'table_dumped', 'usercode'}


def _raw_value(v):
    """Render a stored source_raw value into an inline SQL literal (handles the
    {'__dt__': 'YYYY-MM-DD HH:MM:SS'} datetime marker)."""
    if isinstance(v, dict) and '__dt__' in v:
        return _dt_literal(v['__dt__'])
    return _sql_literal(v)


def _line_row_from_raw(order, raw, docnumber, seller):
    """Build a stktrans5 line from a cloned native row — keeping the CRITICAL batch
    field (itemexpirydate) and the native-set fields (newqty, bonusqty, dblitemflag,
    suppliercode…) so the duplicate is returnable. Curated + type-coerced (a blind
    SELECT* copy hit VARCHAR→DECIMAL coercion on this ASE)."""
    def num(k):
        v = raw.get(k)
        return None if v in (None, '') else float(v)

    is_return = order.doc_kind == 'return' and order.return_of_invoice
    exp = raw.get('itemexpirydate')   # {'__dt__': 'YYYY-MM-DD HH:MM:SS'} or None
    # A RETURN links each mirrored line to the ORIGINAL SALE (verified vs native 534 ← sale 7044):
    #   r_docnumber = the sale invoice, r_docdate = the sale's docdate, retqty = 0 (the sale's own
    #   retqty is NOT copied), vf4 = the sale line's points NEGATED (return deducts). A plain clone
    #   keeps the source values (r_docnumber 0, r_docdate 1900-01-01, retqty as-is, no vf4 set).
    if is_return:
        r_docnum = int(order.return_of_invoice)
        _sale_dt = (order.source_header_raw or {}).get('sale_docdate')
        r_docdate = _raw_value({'__dt__': str(_sale_dt)}) if _sale_dt else _Raw("convert(datetime, '1900-01-01')")
        retqty = 0.0
    else:
        r_docnum = num('r_docnumber') or 0
        r_docdate = _Raw("convert(datetime, '1900-01-01')")
        retqty = (num('retqty') or 0)
    # s_doccode: a RETURN reverts a settled reservation line (finalized sale s_doccode='200') back to
    # the reservation code '100' (native return 536/537); dispensed '000' is unchanged.
    s_dc = str(raw.get('s_doccode') or '000')
    if is_return and s_dc == '200':
        s_dc = '100'
    # item_partno (''=service, 'Reservation', or the Arabic clearance label 'تحت التصريف') is written
    # verbatim — the iso_1/cp1256 write path carries Arabic intact (same as patientname).
    _partno = raw.get('item_partno')
    row = {
        'branchcode': order.softech_branchcode, 'doccode': order.softech_doccode,
        'docnumber': int(docnumber), 'docdate': _TODAY_MIDNIGHT, 'storecode': order.store_code,
        'itemcode': str(raw.get('itemcode') or ''),
        'transqty': num('transqty'), 'transprice': num('transprice'),
        'newqty': num('newqty'), 'newcostprice': num('newcostprice'),
        'itemexpirydate': (_raw_value(exp) if exp else None),     # ← the batch (was the bug)
        'itemsaleprice': num('itemsaleprice'), 'itemsalestax': num('itemsalestax'),
        'itemsaleprice_tax': num('itemsaleprice_tax'), 'pharmacydiscp': num('pharmacydiscp'),
        'additionaldiscp': num('additionaldiscp'), 'transprice_total': num('transprice_total'),
        'origintaxp': num('origintaxp'), 'custdiscp': num('custdiscp'), 'specialdiscp': num('specialdiscp'),
        'bonusqty': num('bonusqty'), 'dblitemflag': int(raw.get('dblitemflag') or 1),
        'r_docnumber': r_docnum, 'r_docdate': r_docdate,
        'saleprice_extrap': (num('saleprice_extrap') or 0),
        'suppliercode': str(raw.get('suppliercode') or '0'),
        's_doccode': s_dc,
        'item_partno': (str(_partno) if _partno is not None else None),
        'usercode': seller or None, 'trans_time': _NOW,
        'personcode': (str(raw.get('personcode')).strip() or None) if raw.get('personcode') is not None else None,
        'retqty': retqty,
    }
    if is_return:   # points reverse on a return (native 534 vf4 = −15 vs sale 7044 vf4 = +15)
        _v = raw.get('vf4')
        row['vf4'] = (-int(_v) if _v not in (None, '') else None)
    return row


def _payment_row(order, p, docnumber, pno, seller):
    is_return = order.doc_kind == 'return' and order.return_of_invoice
    rate = float(p.exchange_rate or 1) or 1.0
    amt = float(p.amount or 0)
    # currency label → bcurrency code (1 = local L.E); foreign currencies keep code 0 until
    # the per-install currency table is mapped — value still recorded in paymentvaluebc.
    bcurrency = 1 if (p.currency or 'L.E').upper() in ('L.E', 'LE', 'EGP', '') else 0
    row = {
        'branchcode': order.softech_branchcode, 'doccode': order.softech_doccode,
        'docnumber': int(docnumber), 'docdate': _TODAY_MIDNIGHT, 'paymentsno': int(pno),
        'paymenttype': p.softech_paymenttype, 'paymentvalue': amt,
        'ref_docnumber': int(order.return_of_invoice) if is_return else int(docnumber),
        'usercode': seller or '1', 'trans_time': _NOW,
        'personcode': order.cust_branch_code or None,   # native stamps the channel-rep personcode (golden 7870)
        'bcurrency': bcurrency, 'bcrate': rate, 'paymentvaluebc': round(amt / rate, 4),
    }
    if p.card_brand is not None:
        row['creditcardtype'] = int(p.card_brand)
    if p.cheque_date:
        row['cheqdate'] = _raw_value({'__dt__': f'{p.cheque_date:%Y-%m-%d} 00:00:00'})
    if (p.cheque_card_no or '').strip():
        row['comment'] = p.cheque_card_no.strip()          # cheque/card/points number
    if (p.internal_payserial or '').strip():
        row['localpayment_sno'] = int(p.internal_payserial) if p.internal_payserial.isdigit() else None
    return row


def _claim_dt(v):
    """Datetime literal for a companiesitems5 claim date. Accepts the {'__dt__':...} marker
    (cloned native rows), a Python date/datetime, or a plain 'YYYY-MM-DD[ HH:MM:SS]' string
    (a FRESH contract order from the POS Contract-Emp-Data tab). Returns None for empty."""
    if not v:
        return None
    if isinstance(v, dict) and '__dt__' in v:
        return _raw_value(v)
    if isinstance(v, datetime):
        v = v.strftime('%Y-%m-%d %H:%M:%S')
    elif isinstance(v, date):
        v = v.isoformat()
    return _dt_literal(v, add_midnight=True)   # date only → midnight


def _companies_row(order, raw, docnumber):
    """companiesitems5 (insurance/patient claim) built from the source order's row.
    Keeps patient IDs + claim fields; overrides identity/stamps. (patientname is
    Arabic — jConnect may garble it on write; the return keys on patientno/
    membershipno so it still works. cp1256 write-encoding is a separate TODO.)"""
    g = raw.get
    return {
        'branchcode': order.softech_branchcode, 'docnumber': int(docnumber),
        'docdate': _TODAY_MIDNIGHT, 'doccode': order.softech_doccode,
        'cdate': (_claim_dt(g('cdate')) or _TODAY_MIDNIGHT),
        'patientname': g('patientname'), 'patientno': g('patientno'),
        'financialno': g('financialno'), 'fileno': g('fileno'),
        'roshettano': g('roshettano'), 'membershipno': g('membershipno'),
        'deptname': g('deptname'), 'patientnationality': g('patientnationality'),
        'relativedegree': g('relativedegree'), 'comment': g('comment'),
        'examdate': _claim_dt(g('examdate')),
        'hi_typecode': g('hi_typecode'), 'table_dumped': _NOW, 'vf1': g('vf1'),
    }


def _cc_row(order, raw, docnumber, credit_pno, seller):
    """branchesalescc5 (cost-center / credit record) — paymentsno points at the
    credit tender's allocated serial in THIS order."""
    return {
        'branchcode': order.softech_branchcode, 'doccode': order.softech_doccode,
        'docnumber': int(docnumber), 'docdate': _TODAY_MIDNIGHT,
        'costcentercode': (raw.get('costcentercode') or '00/000'),
        'paymentsno': int(credit_pno) if credit_pno else 0,
        'usercode': seller or '1', 'moneyvalue': float(raw.get('moneyvalue') or 0),
    }


# erp_error prefix: commit() was sent but its reply was lost — the sale may be in SOFTECH (full audit S-1).
OUTCOME_UNKNOWN = 'outcome-unknown: '


def is_outcome_unknown(order) -> bool:
    """A push whose commit may have landed without us recording the docnumber: push_failed with the
    outcome-unknown marker, or stuck in PUSHING without a number (the save after commit failed)."""
    if order.softech_docnumber:
        return False
    return ((order.status == SoftechSalesOrder.STATUS_PUSH_FAILED
             and str(order.erp_error or '').startswith(OUTCOME_UNKNOWN))
            or order.status == SoftechSalesOrder.STATUS_PUSHING)


def _find_pending_for_cancel(order):
    """vf2 lookup in stktransm5 for an outcome-unknown order (read only). None when not pending or unreachable."""
    if not order.branch or not order.branch.effective_db_host:
        return None
    from config.sybase import get_branch_connection
    try:
        conn = get_branch_connection(order.branch.effective_db_host, order.branch.effective_db_port,
                                     order.branch.db_name or 'SOFTECHDB9', charset=_write_charset())
    except Exception:
        return None
    try:
        return _pending_docnumber_by_vf2(conn, order)
    finally:
        try:
            conn.close()
        except Exception:
            pass

def _pending_docnumber_by_vf2(conn, order):
    """
    Crash-recovery idempotency. If a PRIOR push committed the SOFTECH row but the
    process died before we saved softech_docnumber, the order still carries our unique
    vf2 tag ('POS<pk>') in stktransm5. Finding it here lets us ADOPT that docnumber
    instead of inserting a second pending row (a duplicate with a fresh serial).
    Param SELECT is safe on this ASE; the tag never collides with native rows.
    """
    cur = conn.cursor()
    try:
        cur.execute(
            "SELECT docnumber FROM stktransm5 WHERE branchcode=? AND doccode=? AND vf2=?",
            [order.softech_branchcode, order.softech_doccode, softech_token(order)])
        rows = cur.fetchall()
    finally:
        cur.close()
    return int(rows[0][0]) if rows else None


def _execute_write(conn, order, seller):
    """
    Run the full pending-order write INSIDE an already-open transaction (caller owns
    begin/commit/rollback): native serial allocation → stktransm5 + stktrans5 +
    branchesales5 INSERTs → verify-readback. Returns a result dict (docnumber, ok,
    readback fields). Used identically by probe_order (always rolls back) and the
    committed push path — so the rollback probe is a true rehearsal of the commit.

    POS-4 (audit 2026-12-16): EVERY read (points schedule on its own connection, item master, FEFO
    batches) happens FIRST; the HOLDLOCK on the lastdocnumbers counter is taken only right before the
    INSERTs, so native saves on the same branch never wait on our reads.
    """
    counter = order.softech_counter_column

    # ── Loyalty-points rate per item (points% = custdiscounts[channel-rep, items.itemcode_alt3]).
    # Read once from the LIVE schedule (same one SOFTECH's POS uses); applied per SLICE below so the
    # dispensed and reserved slices each floor independently — native 7818: 127917 → 117 + 58 = 175
    # (NOT the single-line floor 176). Points accrue on the FULL basket at SAVE time — reserved slices
    # earn too (user-confirmed: points accrue at save, not at تسليم حجز; native 705993/549391/549892
    # carry vf4 on the s_doccode=100 line exactly like the dispensed line).
    _rate_by_item, _rep = {}, None
    _points_unread = False        # D-11: the rate read failed → posted with 0 points, flagged for review
    _pic_earns = bool(order.softech_pic) and _points.channel_earns_points(order.channel)
    if _pic_earns:
        try:
            from .discount_authority import DiscountAuthorityReader
            _rdr = DiscountAuthorityReader(order.branch.effective_db_host, order.branch.effective_db_port,
                                           order.branch.db_name or 'SOFTECHDB9')
            try:
                _rep = _rdr.customer_personcode(order.channel)
                for code in {str(l.softech_itemcode).strip() for l in order.lines.all() if l.softech_itemcode}:
                    rate, alt3 = 0.0, _rdr.item_alt3(code)
                    if alt3 and _rep:
                        c = _rdr.contracted(_rep, alt3)
                        if c is not None:
                            rate = float(c[0])
                    _rate_by_item[code] = rate
            finally:
                _rdr.close()
        except Exception as exc:
            # D-11 «Allow + flag» (owner 2026-11-19): the sale still posts exactly as before (0 points);
            # push_order records a review record so the points are credited once later (live_checks).
            _rate_by_item, _rep = {}, None
            _points_unread = order.doc_kind == 'sale'
            logger.warning('[pos_orders] order=%s points rate read failed (%s) - posting with 0 points, '
                           'flagged for review', order.pk, type(exc).__name__)
    _sign = -1 if order.doc_kind == 'return' else 1

    def _slice_points(code, sub_qty, unit_net):
        rate = _rate_by_item.get(str(code).strip(), 0.0)
        if not rate:
            return 0
        return int(math.floor(float(sub_qty) * float(unit_net) * rate / 100.0)) * _sign

    # per-item master info: itemtrans (stock-controlled?), packqty (units per package) and
    # unitsaleprice — needed to write the Pkg+Unit fields native sets on EVERY line (see _line_row:
    # pharmacydiscp = loose-unit count, bonusqty = unit price). Verified on branches 100 & 130.
    _tracked, _packqty, _unitprice = {}, {}, {}
    for code in {str(l.softech_itemcode).strip() for l in order.lines.all() if l.softech_itemcode}:
        r = _q1(conn, "SELECT itemtrans, packqty, unitsaleprice FROM items WHERE itemcode=?", [code])
        _tracked[code] = (str(r[0]).strip() == '1') if (r and r[0] is not None) else True
        _packqty[code] = float(r[1]) if (r and r[1] is not None) else 0.0
        _unitprice[code] = float(r[2]) if (r and r[2] is not None) else 0.0

    # Expand each order line into native-style slices (dispensed FEFO batches + a reservation shortfall
    # line), compute each slice's points, and sum for the header (personnewbal = Σ slice vf4).
    _plan = []                    # [(line, alloc|None, points, first_flag)]
    _header_points = 0
    for ln in order.lines.all():
        if ln.source_raw:
            # cloned line → reproduced verbatim below. For a RETURN the header must reverse the sale's
            # RECORDED points (source vf4 negated) so personnewbal = Σ line vf4 (native 534: −15), NOT a
            # live recompute — the rate may have drifted since the sale (here to 0).
            _sp = 0
            if order.doc_kind == 'return':
                _v = ln.source_raw.get('vf4')
                _sp = (-int(_v) if _v not in (None, '') else 0)
            _header_points += _sp
            _plan.append((ln, None, _sp, True))
            continue
        code = str(ln.softech_itemcode).strip()
        unit_net = float(ln.trans_price or 0)             # per-unit net sale value (points basis)
        # DISCOUNT ⊻ POINTS: native NEVER awards points on a discounted line — points and discounts are
        # mutually exclusive (verified across 33k+ points-eligible lines on branches 130/150/140: ZERO
        # lines with custdiscp>0 AND vf4>0). A PIC is either a points customer (localcustomers.picpoints)
        # or a discount customer (picdiscounts). So a line carrying ANY custdiscp earns 0 points. (This
        # also makes net-vs-gross moot — points only ever accrue on undiscounted lines, where net=gross.)
        line_discounted = float(ln.cust_discp or 0) > 0
        for j, alloc in enumerate(_allocate_line(conn, order, ln, _tracked.get(code, True))):
            # non-points channels (contract/insurance) → vf4 NULL (native 7824); a discounted line → 0;
            # else cash/delivery → floor(net × rate).
            if not _pic_earns:
                pts = None
            elif line_discounted:
                pts = 0
            else:
                pts = _slice_points(code, alloc['qty'], unit_net)
            _header_points += (pts or 0)
            _plan.append((ln, alloc, pts, j == 0))

    # ── POS-6 (audit 2026-12-16): each FEFO slice rounds its own transprice_total to 2 dp, while the
    # header docvalue and the payments carry the LINE total rounded once → a split line can be 0.01 off.
    # Switch ON: the line's last slice takes  line total − Σ earlier slices, so Σ slices == line total ==
    # header == payments (the customer's money is unchanged). Switch OFF: values as before, the gap is
    # only reported in the readback (slice_total_gaps).
    _refoot = slice_refoot_enabled()
    _slice_gaps = []
    _by_line = {}
    for ln, alloc, _pts, _first in _plan:
        if alloc is not None:
            _by_line.setdefault(ln.pk, (ln, []))[1].append(alloc)
    for ln, allocs in _by_line.values():
        line_total = Decimal(str(ln.trans_price_total or 0)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        unit = float(ln.trans_price or 0)
        totals = [Decimal(str(round(float(a['qty']) * unit, 2))) for a in allocs]
        gap = line_total - sum(totals, Decimal('0'))
        if _refoot:
            allocs[-1]['total'] = float(totals[-1] + gap)
        elif gap != 0:
            _slice_gaps.append({'itemcode': str(ln.softech_itemcode).strip(), 'gap': str(gap)})

    # ── POS-1 (audit 2026-12-16): what native POS reserves on save — stkbal.nowqtyout + qty for every
    # DISPENSED slice of a stock-tracked item on a SALE. Reservation slices (stock not there) and returns
    # wait for a native capture. Collected here; the UPDATE runs after the INSERTs, same transaction.
    _nowqtyout = {}
    if nowqtyout_sync_enabled() and order.doc_kind == 'sale':
        for ln, alloc, _pts, _first in _plan:
            code = str(ln.softech_itemcode).strip()
            if alloc is None or alloc.get('reservation') or not _tracked.get(code, True):
                continue
            if Decimal(str(alloc['qty'])) > 0:
                _nowqtyout[code] = _nowqtyout.get(code, Decimal('0')) + Decimal(str(alloc['qty']))

    # ── POS-4: reads done — only NOW lock the counter. NATIVE allocation: read current (HOLDLOCK) +
    # insert current+1; the INSERT triggers bump the counters.
    docnumber = int(_q1(conn, f"SELECT {counter} FROM lastdocnumbers HOLDLOCK WHERE branchcode='000'")[0]) + 1

    _exec_insert(conn, 'stktransm5',
                 _header_row(order, docnumber, seller, earns_points=_pic_earns,
                             personnewbal=(float(_header_points) if _pic_earns else None)))
    _expected_lines = 0
    _dblflag = 0                  # document-wide 1-based slice counter (native dblitemflag sequence)
    for ln, alloc, pts, first in _plan:
        if alloc is None:
            # cloned line → reproduce the native row VERBATIM (keeps itemexpirydate, newqty, bonusqty,
            # dblitemflag, suppliercode…) so it is returnable.
            row = _line_row_from_raw(order, ln.source_raw, docnumber, seller)
        else:
            _dblflag += 1
            _code = str(ln.softech_itemcode).strip()
            row = _line_row(order, ln, docnumber, seller, alloc,
                            line_points=pts, first=first, dblflag=_dblflag,
                            packqty=_packqty.get(_code, 0.0), unitprice=_unitprice.get(_code, 0.0))
            if 'total' in alloc:                          # POS-6 re-footed slice (switch ON only)
                row['transprice_total'] = alloc['total']
        _exec_insert(conn, 'stktrans5', row)
        _expected_lines += 1
        # Copy the dispensed batch's label (stkbalexpiry.batchno, e.g. 'تحت التصريف') into item_partno
        # SERVER-SIDE — jConnect can't carry Arabic in a statement, so this preserves it exactly. Only
        # for dispensed slices that actually have a batch (reservation/service slices skip this).
        if alloc is not None and not alloc.get('reservation') and alloc.get('batchno') and alloc.get('expiry'):
            _exec(conn,
                  "UPDATE stktrans5 SET item_partno = (SELECT MAX(batchno) FROM stkbalexpiry "
                  f"WHERE storecode='{order.store_code}' AND itemcode='{ln.softech_itemcode}' "
                  f"AND itemexpirydate=convert(datetime,'{alloc['expiry']} 00:00:00')) "
                  f"WHERE branchcode='{order.softech_branchcode}' AND doccode='{order.softech_doccode}' "
                  f"AND docnumber={int(docnumber)} AND dblitemflag={int(_dblflag)}")
    # POS-1 (switch POS_NOWQTYOUT_SYNC_ENABLED, default OFF): the native POS statement, verbatim shape
    # (embedded_sql.txt:2858/3323 — keyed on storecode + itemcode only, like native), one per item.
    for _code, _q in sorted(_nowqtyout.items()):
        _exec(conn, f"UPDATE stkbal SET stkbal.nowqtyout = stkbal.nowqtyout + {_q.quantize(_Q5)} "
                    f"WHERE stkbal.storecode = {_sql_literal(order.store_code)} "
                    f"AND stkbal.itemcode = {_sql_literal(_code)}")
    pnos = []
    tender_pnos = []   # (pay_type, paymentsno) — used to link branchesalescc5 to the credit tender
    for p in order.payments.all():
        pno = int(_q1(conn, "SELECT paymentsno FROM lastdocnumbers HOLDLOCK WHERE branchcode='000'")[0]) + 1
        pnos.append(pno)
        tender_pnos.append((p.pay_type, pno))
        _exec_insert(conn, 'branchesales5', _payment_row(order, p, docnumber, pno, seller))

    # Contract/insurance companions. Cloned orders carry source_companies_raw/source_cc_raw verbatim;
    # a FRESH contract order (channel='contract') builds them from the order + the resolved credit tender.
    _wrote_companies = 0
    _wrote_cc = 0
    credit_pno = next((pno for pt, pno in tender_pnos if pt == 'credit'),
                      (tender_pnos[0][1] if tender_pnos else None))
    # A CLAIM channel ALWAYS gets a companiesitems5 row (native creates one even with NO patient data —
    # golden 7875 employee = an empty row: just the keys + stamps). Populate it from source_companies_raw
    # when the Contract-Emp-Data tab was filled, else write the empty keyed row.
    if order.source_companies_raw or order.channel in CLAIM_CHANNELS:
        _exec_insert(conn, 'companiesitems5', _companies_row(order, order.source_companies_raw or {}, docnumber))
        _wrote_companies = 1
    if order.source_cc_raw:                                # cloned credit/cost-center record(s)
        for ccraw in order.source_cc_raw:
            _exec_insert(conn, 'branchesalescc5', _cc_row(order, ccraw, docnumber, credit_pno, seller))
            _wrote_cc += 1
    elif order.channel in CLAIM_CHANNELS and credit_pno is not None:
        # FRESH named-account sale → build the credit/cost-center record. Native gives a branchesalescc row
        # to contract/employee/permanent alike (verified: contract 7824, employee 457836, permanent 457795),
        # linked to whichever tender exists (credit for contract/employee, cash for permanent — credit_pno
        # falls back to the sole tender). costcentercode='00/000'. moneyvalue is a SofTech running-balance
        # snapshot we can't reproduce statically — best-effort (net−cogs) placeholder (finalization COPIES it).
        _exec_insert(conn, 'branchesalescc5', {
            'branchcode': order.softech_branchcode, 'doccode': order.softech_doccode,
            'docnumber': int(docnumber), 'docdate': _TODAY_MIDNIGHT, 'costcentercode': '00/000',
            'paymentsno': int(credit_pno), 'usercode': seller or None,
            'moneyvalue': round(float(order.doc_value or 0) - float(order.doc_value_cogs or 0), 2),
        })
        _wrote_cc = 1

    # Verify-readback. POS-12 (audit 2026-12-16): every count uses the FULL document key — branchcode,
    # doccode, docnumber AND docdate. The docdate is the one OUR header carries (found by our vf2 tag), so
    # a same-number row of another day or another doccode can never be counted as ours.
    _key = [order.softech_branchcode, order.softech_doccode, docnumber]
    _ours = _key + [softech_token(order)]
    _dd = ("AND docdate = (SELECT docdate FROM stktransm5 "
           "WHERE branchcode=? AND doccode=? AND docnumber=? AND vf2=?)")
    hdr = _q1(conn, "SELECT branchcode, doccode, docnumber, docvalue, docvaluepay, "
                    "ptclassifcode, trans_time FROM stktransm5 "
                    "WHERE branchcode=? AND doccode=? AND docnumber=? AND vf2=?", _ours)
    nlines = int(_q1(conn, "SELECT COUNT(*) FROM stktrans5 WHERE branchcode=? AND doccode=? AND docnumber=? "
                           + _dd, _key + _ours)[0])
    npay = int(_q1(conn, "SELECT COUNT(*) FROM branchesales5 WHERE branchcode=? AND doccode=? AND docnumber=? "
                         + _dd, _key + _ours)[0])
    # dispensed + reservation slices carry an expiry; service/no-batch slices are NULL by design.
    lines_exp = int(_q1(conn, "SELECT COUNT(*) FROM stktrans5 WHERE branchcode=? AND doccode=? "
                              "AND docnumber=? AND itemexpirydate IS NOT NULL " + _dd, _key + _ours)[0])
    # contract companions — verify against what we actually wrote (cloned OR freshly built)
    ncomp = int(_q1(conn, "SELECT COUNT(*) FROM companiesitems5 WHERE branchcode=? AND doccode=? "
                          "AND docnumber=? " + _dd, _key + _ours)[0]) if _wrote_companies else 0
    ncc = int(_q1(conn, "SELECT COUNT(*) FROM branchesalescc5 WHERE branchcode=? AND doccode=? "
                        "AND docnumber=? " + _dd, _key + _ours)[0]) if _wrote_cc else 0
    companions_ok = (ncomp == _wrote_companies and ncc == _wrote_cc)
    ok = bool(hdr is not None and nlines == _expected_lines
              and npay == order.payments.count() and companions_ok)
    return {
        'docnumber': docnumber, 'paymentsnos': pnos, 'ok': ok,
        'lines_found': nlines, 'lines_expected': _expected_lines,
        'lines_with_expiry': lines_exp,                       # ← must equal lines_found for returnability
        'payments_found': npay, 'payments_expected': order.payments.count(),
        'companiesitems5_found': ncomp, 'branchesalescc5_found': ncc,
        'header': [str(x) for x in hdr] if hdr else None,
        'trans_time_stamped': bool(hdr and hdr[6] is not None),
        'points_rate_unread': _points_unread,                 # D-11 (not a readback check)
        # POS-1: exactly what this push added to stkbal.nowqtyout ({itemcode: qty}); cancel releases it.
        'nowqtyout_added': {k: str(v.quantize(_Q5)) for k, v in _nowqtyout.items()},
        'slice_total_gaps': _slice_gaps,                      # POS-6 (switch OFF: reported only)
    }


def probe_order(order: SoftechSalesOrder, *, confirm=False, live=True):
    """
    ROLLBACK PROBE against the order's BRANCH DB. Executes the real serial
    allocation + stktransm5/stktrans5/branchesales5 INSERTs + a verify-readback,
    then ALWAYS rolls back. Nothing is committed. Requires confirm=True.
    Returns a result dict (ok, allocated_docnumber, readback, error).
    """
    from core.softech_switches import require_probes
    require_probes('pos_orders.writer.probe_order')    # real DML on SOFTECH (Batch 2, P-7)
    if not confirm:
        raise ValueError('probe_order requires confirm=True (executes real prod DML, then rolls back).')
    if not order.branch or not order.branch.effective_db_host:
        raise ValueError('Order branch has no db_host.')
    if order.status == SoftechSalesOrder.STATUS_DRAFT:
        prepare_order(order, live=live)
    if not order.lines.exists():
        raise ValueError('Order has no lines.')

    from config.sybase import get_branch_connection

    seller = (order.seller_usercode
              or getattr(settings, 'POS_DEFAULT_SELLER_USERCODE', '') or '1')
    counter = order.softech_counter_column
    res = {'mode': 'rollback_probe', 'committed': False, 'ok': False,
           'branch': order.softech_branchcode}

    conn = get_branch_connection(order.branch.effective_db_host, order.branch.effective_db_port,
                                 order.branch.db_name or 'SOFTECHDB9', charset=_write_charset())
    try:
        conn.begin()                                  # autocommit OFF — one transaction
        w = _execute_write(conn, order, seller)       # identical to the commit path
        res['allocated_docnumber'] = w['docnumber']
        res['readback'] = w
        res['ok'] = w['ok']
        logger.info('[pos_orders] PROBE ok=%s order=%s docnumber=%s lines=%s/%s pay=%s/%s — ROLLING BACK',
                    w['ok'], order.pk, w['docnumber'], w['lines_found'], w['lines_expected'],
                    w['payments_found'], w['payments_expected'])
    except Exception as exc:
        res['error'] = str(exc)
        logger.warning('[pos_orders] PROBE error order=%s: %s', order.pk, exc)
    finally:
        try:
            conn.rollback()                            # ALWAYS — discard everything
            res['rolled_back'] = True
        except Exception as exc:
            res['rollback_error'] = str(exc)
        try:
            conn.close()
        except Exception:
            pass
    return res


# ── 4. CANCEL / cleanup (mirrors the cashier Delete — spec §6k) ──────────────────
def _norm_docdate(v):
    """A docdate read back from SOFTECH → 'YYYY-MM-DD HH:MM:SS' (fraction dropped), or None."""
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.strftime('%Y-%m-%d %H:%M:%S')
    if isinstance(v, date):
        return f'{v:%Y-%m-%d} 00:00:00'
    t = str(v).strip()[:19]
    return t + ' 00:00:00' if len(t) == 10 else t


def _pending_docdates(conn, order):
    """Every docdate stktransm5 holds for this order's (branchcode, doccode, docnumber)."""
    cur = conn.cursor()
    try:
        cur.execute("SELECT docdate FROM stktransm5 WHERE branchcode=? AND doccode=? AND docnumber=?",
                    [order.softech_branchcode, order.softech_doccode, int(order.softech_docnumber)])
        return [_norm_docdate(r[0]) for r in cur.fetchall()]
    finally:
        cur.close()


def _choose_pending_docdate(order, dates):
    """POS-11: the docdate of OUR pending header. The date recorded at push wins; with no recorded date
    (an adopted / found-by-tag order) the header must be the only one with that number. Else refuse."""
    if not dates:
        raise ValueError('الأمر لم يعد معلّقاً في SOFTECH (تم تحصيله أو حذفه) — شغّل التسوية.')
    if order.softech_docdate:
        want = f'{order.softech_docdate:%Y-%m-%d}'
        match = [d for d in dates if d and d[:10] == want]
        if len(match) == 1:
            return match[0]
        if not match:
            raise ValueError('المستند المعلّق بهذا الرقم في SOFTECH بتاريخ غير تاريخ الإرسال — '
                             'لم يُحذف شيء، راجع الكاشير.')
    elif len(dates) == 1 and dates[0]:
        return dates[0]
    raise ValueError('يوجد أكثر من مستند معلّق بنفس الرقم في SOFTECH — لم يُحذف شيء، راجع الكاشير.')


def _delete_pending_from_softech(order):
    """
    DELETE the pending rows (branchesalescc5 → companiesitems5 → branchesales5 → stktrans5 →
    stktransm5) — the same operation as the cashier's Delete button. No triggers fire on delete and
    there is no archive (§6k), so it is side-effect-free. Inline literals (param DML is unreliable
    on this ASE).

    POS-11 (audit 2026-12-16): the key is the FULL document key — branchcode, doccode, docnumber AND
    docdate (the date our header carries; see _choose_pending_docdate) — so a same-number pending of
    another day can never be deleted with ours.
    POS-1: if this push added stkbal.nowqtyout (readback 'nowqtyout_added', only when
    POS_NOWQTYOUT_SYNC_ENABLED was ON at push), exactly that is released in the SAME transaction —
    what the cashier's own Delete does for a native pending. Nothing recorded → nothing released.

    Guards: the header must STILL be present in stktransm5 (else it was settled or already deleted —
    we must not relabel a settled order as cancelled, and the cashier already released nowqtyout);
    after the deletes our header must be gone, or we rollback. Commits on success.
    """
    if not order.branch or not order.branch.effective_db_host:
        raise ValueError('Order branch has no db_host.')
    from config.sybase import get_branch_connection

    bcl  = _sql_literal(order.softech_branchcode)
    dcl  = _sql_literal(order.softech_doccode)
    docn = int(order.softech_docnumber)
    release = {}
    for code, q in ((order.erp_readback or {}).get('nowqtyout_added') or {}).items():
        qd = Decimal(str(q or 0)).quantize(_Q5)
        if qd > 0:
            release[str(code).strip()] = qd

    conn = get_branch_connection(order.branch.effective_db_host, order.branch.effective_db_port,
                                 order.branch.db_name or 'SOFTECHDB9', charset=_write_charset())
    try:
        conn.begin()
        try:
            docdate = _choose_pending_docdate(order, _pending_docdates(conn, order))
        except ValueError:
            conn.rollback()
            raise
        where = (f"WHERE branchcode={bcl} AND doccode={dcl} AND docnumber={docn} "
                 f"AND docdate={_dt_literal(docdate).sql}")
        # Delete EVERY companion the pending can carry — a contract/insurance order also has
        # branchesalescc5 (cost-center/credit) and companiesitems5 (claim); missing them orphans rows
        # (observed once on 7818). Children first, then the header.
        for tbl in ('branchesalescc5', 'companiesitems5', 'branchesales5', 'stktrans5', 'stktransm5'):
            _exec(conn, f"DELETE FROM {tbl} {where}")
        # verify on the number alone, so a fraction-of-a-second docdate we could not match shows up as
        # "still present" (rollback) instead of a silent no-op
        if docdate in _pending_docdates(conn, order):
            conn.rollback()
            raise RuntimeError('فشل حذف الأمر المعلّق من SOFTECH (still present after delete).')
        for code, qd in sorted(release.items()):
            _exec(conn, f"UPDATE stkbal SET stkbal.nowqtyout = stkbal.nowqtyout - {qd} "
                        f"WHERE stkbal.storecode = {_sql_literal(order.store_code)} "
                        f"AND stkbal.itemcode = {_sql_literal(code)}")
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        try:
            conn.close()
        except Exception:
            pass


def probe_cancel(host, port, dbname, branchcode, doccode, docnumber, *, confirm=False):
    """
    ROLLBACK PROBE of the cancel/delete: DELETE the pending rows for an EXISTING
    order then ROLL BACK — proves the delete works (rows would go to 0) WITHOUT
    actually removing the live row. Zero persistence. Requires confirm=True.
    Returns a result dict (before_counts, after_counts_in_txn, ok).
    """
    from core.softech_switches import require_probes
    require_probes('pos_orders.writer.probe_cancel')    # real DML on SOFTECH (Batch 2, P-7)
    if not confirm:
        raise ValueError('probe_cancel requires confirm=True (executes a real DELETE, then rolls back).')
    from config.sybase import get_branch_connection

    where = f"WHERE branchcode={_sql_literal(branchcode)} AND doccode={_sql_literal(doccode)} AND docnumber={int(docnumber)}"
    tables = ('stktransm5', 'stktrans5', 'branchesales5')
    res = {'mode': 'cancel_rollback_probe', 'committed': False, 'ok': False,
           'branchcode': branchcode, 'doccode': doccode, 'docnumber': int(docnumber)}

    conn = get_branch_connection(host, port or 5000, dbname or 'SOFTECHDB9')
    try:
        conn.begin()
        before = {t: int(_q1(conn, f"SELECT COUNT(*) FROM {t} {where}")[0]) for t in tables}
        res['before_counts'] = before
        # delete order + ALL companions (no FKs/triggers anyway) — cc/companies for contract orders
        for t in ('branchesalescc5', 'companiesitems5', 'branchesales5', 'stktrans5', 'stktransm5'):
            _exec(conn, f"DELETE FROM {t} {where}")
        after = {t: int(_q1(conn, f"SELECT COUNT(*) FROM {t} {where}")[0]) for t in tables}
        res['after_counts_in_txn'] = after
        # valid only if the header existed and all rows are gone within the txn
        res['ok'] = bool(before['stktransm5'] > 0 and after['stktransm5'] == 0
                         and after['stktrans5'] == 0 and after['branchesales5'] == 0)
        logger.info('[pos_orders] CANCEL-PROBE ok=%s doc=%s before=%s after=%s — ROLLING BACK',
                    res['ok'], docnumber, before, after)
    except Exception as exc:
        res['error'] = str(exc)
        logger.warning('[pos_orders] CANCEL-PROBE error doc=%s: %s', docnumber, exc)
    finally:
        try:
            conn.rollback()
            res['rolled_back'] = True
        except Exception as exc:
            res['rollback_error'] = str(exc)
        try:
            conn.close()
        except Exception:
            pass
    return res


def cancel_order(order: SoftechSalesOrder, *, confirmed_not_landed=False):
    """
    Cancel an order. If it was pushed to SOFTECH (has a docnumber and is still
    pending), DELETE its pending rows there first (cashier-style Delete, §6k) — this
    requires POS_WRITER_ENABLED. Orders never pushed just flip PG status. Settled
    orders cannot be cancelled (issue a return instead).
    """
    if order.status == SoftechSalesOrder.STATUS_SETTLED:
        raise ValueError('Settled orders cannot be cancelled — issue a return instead.')
    if order.status == SoftechSalesOrder.STATUS_CANCELLED:
        return order  # idempotent

    if is_outcome_unknown(order) and not order.softech_docnumber:
        # The sale may be pending at the cashier without our number (S-6): find it by our vf2 tag and
        # delete it like any pushed order; if it isn't pending, only a person who checked SOFTECH cancels.
        found = _find_pending_for_cancel(order)
        if found is not None:
            order.softech_docnumber = found
            order.save(update_fields=['softech_docnumber', 'updated_at'])
        elif not confirmed_not_landed:
            raise ValueError('لا نعرف هل وصل هذا الطلب إلى SOFTECH (انقطع الاتصال أثناء الإرسال) — '
                             'راجع الكاشير/SOFTECH قبل الإلغاء.')

    was_pushed = bool(order.softech_docnumber) and order.status in (
        SoftechSalesOrder.STATUS_PUSHING,
        SoftechSalesOrder.STATUS_PUSHED,
        SoftechSalesOrder.STATUS_PUSH_FAILED,
    )
    if was_pushed:
        if not writer_enabled():
            raise WriterDisabled(
                'Order exists in SOFTECH — enable POS_WRITER_ENABLED to delete its pending rows.')
        _delete_pending_from_softech(order)
        logger.info('[pos_orders] order=%s pending rows DELETED from SOFTECH (docnumber=%s)',
                    order.pk, order.softech_docnumber)

    order.status = SoftechSalesOrder.STATUS_CANCELLED
    order.save(update_fields=['status', 'updated_at'])
    return order
