"""
apps/insurance/reprice_service.py

SOFTECH insurance-receipt re-price — preview (read-only) + gated writeback.

Safety model (highest-risk write in the system):
  * `build_preview()` is READ-ONLY — computes every field change on HQ + branch.
  * `apply_reprice()` writes, and is disabled unless ALL hold:
      - settings.INSURANCE_SOFTECH_WRITE_ENABLED is True (default False),
      - the caller passes confirm=True,
      - the claim is a DRAFT (submitted/paid are blocked),
      - the branch node is reachable (can't keep HQ/branch consistent otherwise).
  * Every field write is recorded (SoftechRepriceRun + SoftechRepriceEdit) for revert.
  * `personnewbal` is NOT touched here — it is fixed by the separate, idempotent
    `rebalance_contract_clients()` forward-rebuild after the price edits.

See docs/architecture/21_SOFTECH_INSURANCE_REPRICE_WRITEBACK.md.
"""
from decimal import Decimal

from django.conf import settings
from config.writers import writer_allowed
from django.db import transaction
from django.utils import timezone

from .reprice import recompute_line, refoot_header, _d, r2
from .models import (
    InsuranceClaim, SoftechRepriceRun, SoftechRepriceEdit, SoftechWritePlan,
)
from . import softech_guard as guard
from . import receipt_guards as rg
from apps.branches.models import Branch

_DOCCODE = '115'
_LINE_COLS = ['itemcode', 'transqty', 'itemsaleprice', 'itemsaleprice_tax', 'itemsalestax',
              'transprice', 'transprice_total', 'additionaldiscp', 'custdiscp', 'newcostprice',
              'bonusqty',      # per-strip price SOFTECH prints on the receipt for pack-split
                               # items = itemsaleprice/packing; must scale with the new price
              'dblitemflag']   # SOFTECH's duplicate-line discriminator (1,2,… per item)
_HDR_COLS = ['docvalue', 'docvalue1', 'docvalue2', 'docvalue3', 'cust_branch_code', 'trans_time',
             'docdate']    # INS-9: the document key is branch+doccode+docnumber+docdate
# INS-9 receipt key incl. docdate — literal copy of rg.RECEIPT_WHERE (the SQL guard trusts module literals)
_RECEIPT_WHERE = 'docnumber=CONVERT(numeric(6),?) AND branchcode=? AND doccode=? AND docdate=CONVERT(datetime,?)'
_PARTY_FLAG = 'INSURANCE_PARTY_BALANCE_SYNC_ENABLED'


# pg advisory lock, × 1e6 + run pk: one rebalance / revert of a run at a time (Batch 2, P-15)
LOCK_REBALANCE = 7_301_007


class RepriceError(Exception):
    pass


def _run_lock(run):
    from apps.vouchers.coupon_dashboard import pg_lock
    return pg_lock(LOCK_REBALANCE * 1_000_000 + run.pk)


def write_enabled() -> bool:
    return writer_allowed('INSURANCE_SOFTECH_WRITE_ENABLED')


def party_sync_enabled() -> bool:
    """INS-2: move personsdata.persondebit (HQ) with the receipt's net — its own switch."""
    return writer_allowed(_PARTY_FLAG)


def _hq_conn(charset=None):
    """HQ connection; charset='cp1256' for the write paths (importer._get_connection
    takes no args, so go straight to the charset-aware factory)."""
    from config.sybase import get_sybase_connection
    return get_sybase_connection(charset=charset)


def _branch_host(branch):
    m = {b.softech_branch_id: b for b in Branch.objects.all()}
    b = m.get(branch)
    return (b.effective_db_host if b else None), (b.effective_db_port if b else 5000)


def _open_branch(branch, charset=None):
    from config.sybase import get_branch_connection
    host, port = _branch_host(branch)
    return get_branch_connection(host, port, charset=charset)


def _read_receipt(cur, docno, branch, doccode):
    """(lines, header) of one receipt.  INS-9: the header is read first; two headers with the same
    number (different docdate) are refused, and the lines are read by the header's own docdate."""
    cur.execute("SELECT " + ",".join(_HDR_COLS) +
                " FROM SOFTECHDB9.dbo.stktransm WHERE docnumber=CONVERT(numeric(6),?) "
                "AND branchcode=? AND doccode=?", [docno, branch, doccode])
    hrs = cur.fetchall() or []
    if not hrs:
        return [], None
    if len(hrs) > 1:
        raise RepriceError(f'رقم الإيصال #{docno} فرع {branch} موجود بأكثر من تاريخ فى سوفتك — '
                           'لا يمكن تحديد الإيصال بأمان.')
    header = dict(zip(_HDR_COLS, hrs[0]))
    try:
        dd = rg.docdate_param(header.get('docdate'))
    except ValueError:
        raise RepriceError(f'تاريخ الإيصال #{docno} غير معروف — لا يمكن تحديده بأمان.')
    cur.execute("SELECT " + ",".join(_LINE_COLS) +
                f" FROM SOFTECHDB9.dbo.stktrans WHERE {_RECEIPT_WHERE}", [docno, branch, doccode, dd])
    lines = [dict(zip(_LINE_COLS, r)) for r in cur.fetchall()]
    return lines, header


def _ddp(header, docno):
    """The receipt's docdate as a CONVERT(datetime,?) parameter (INS-9) or a refusal."""
    try:
        return rg.docdate_param((header or {}).get('docdate'))
    except ValueError:
        raise RepriceError(f'تاريخ الإيصال #{docno} غير معروف — لا يمكن تحديده بأمان.')


def _exec_one(cur, sql, params, what='تعديل الإيصال'):
    """Execute a write that must hit exactly one row (INS-3); an unknown count fails too."""
    cur.execute(sql, params)
    rc = getattr(cur, 'rowcount', None)
    if not isinstance(rc, int) or rc != 1:
        raise RepriceError(f'{what} أصاب {rc} صفاً بدل صف واحد — أُلغى التطبيق.')


def _refuse_open_date_edit(docno, branch, doccode, what='التعديل'):
    """An applied date edit moved stktransm/stktrans/motalba to another date but not branchesales:
    keys would not line up — the date edit is reverted first (INS-9)."""
    from .models import SoftechDateEditRun
    open_date = SoftechDateEditRun.objects.filter(
        docnumber=str(docno), branchcode=str(branch), doccode=str(doccode),
        status=SoftechDateEditRun.STATUS_APPLIED).first()
    if open_date:
        raise RepriceError(f'تاريخ الإيصال #{docno} مُعدَّل حالياً (العملية #{open_date.pk}) — '
                           f'استرجع تعديل التاريخ أولاً ثم نفّذ {what}.')


def preview_state_issues(cur, docno, branch, doccode, header, more_blocks=None):
    """READ-ONLY preview blocks (audit 2026-12-16): paid / returned / e-invoiced receipt
    (INS-5/INS-8), a payment layout we cannot move exactly (INS-4), an open date edit (INS-9).
    `more_blocks(state)` adds caller-specific blocks."""
    out = []
    st, iss = rg.state_or_block(cur, docno, branch, doccode, (header or {}).get('docdate'))
    out += iss
    if st is not None:
        out += rg.edit_issues(st, docno) + (more_blocks(st) if more_blocks else [])
        try:
            rg.tender_plan(rg.read_tender_rows(cur, docno, branch, doccode, header.get('docdate')),
                           header['docvalue'], header['docvalue'], 'HQ', docno)
        except ValueError as e:
            out.append(guard._issue('block', 'tender_rows', str(e)))
        except Exception as e:
            from core.errors import redact
            out.append(guard._issue('block', 'state_unreadable',
                                    f'تعذّرت قراءة صفوف السداد للإيصال #{docno}: {redact(str(e))[:100]}'))
    try:
        _refuse_open_date_edit(docno, branch, doccode)
    except RepriceError as e:
        out.append(guard._issue('block', 'date_open', str(e)))
    return out


def _state_blocks(cur, docno, branch, doccode, header, more_blocks=None):
    """INS-5/INS-8 read-only blocks on the live receipt (HQ); `more_blocks(state)` adds more."""
    st, issues = rg.state_or_block(cur, docno, branch, doccode, (header or {}).get('docdate'))
    if st is not None:
        issues = rg.edit_issues(st, docno) + (more_blocks(st) if more_blocks else [])
    return [i['message'] for i in issues]


def _compute(lines, header, new_prices):
    """
    Return (new_lines, new_header_fields, per-line diff list).

    The header is re-footed INCREMENTALLY — old header value + the edited line's
    delta — NOT as an absolute Σ of the lines.  This is essential: a receipt's
    stored docvalue can differ from Σ transprice_total (partial-pack / bonus lines
    carry an adjusted transprice_total that doesn't equal transprice×qty), so an
    absolute re-foot would silently rewrite docvalue to a wrong base.  Incremental
    deltas preserve whatever base the receipt has and touch only the edited line.

    Refuses to edit a "quirk" line whose stored transprice_total ≠ transprice×qty
    (partial-pack / bonus) — its true header contribution isn't recoverable, so a
    re-price could corrupt the total.
    """
    # Duplicate item lines on one receipt are targeted individually by SOFTECH's own
    # dblitemflag (1,2,… per item — e.g. a sale line + a reservation line).  We only
    # refuse if that STILL doesn't make a line unique — i.e. two lines share the same
    # (itemcode, dblitemflag) — which we can't safely target.
    from collections import Counter
    _keycounts = Counter((str(l['itemcode']).strip(), str(_d(l.get('dblitemflag'))))
                         for l in lines)
    for l in lines:
        code = str(l['itemcode']).strip()
        if code in new_prices and _keycounts[(code, str(_d(l.get('dblitemflag'))))] > 1:
            raise RepriceError(
                f'الصنف {code} مكرَّر ببنود غير قابلة للتمييز فى هذا الإيصال — '
                'لا يمكن إعادة تسعيره تلقائياً (عدّله يدوياً).')

    new_lines, diffs = [], []
    d_gross = d_net = d_vat = Decimal('0')
    for ln in lines:
        code = str(ln['itemcode']).strip()
        if code in new_prices:
            qty = _d(ln['transqty'])
            # guard: only edit lines whose total is the clean transprice×qty
            clean_total = r2(_d(ln['transprice']) * qty)
            if clean_total != r2(_d(ln['transprice_total'])):
                raise RepriceError(
                    f'الصنف {code} بند عبوة جزئية/بونص (إجمالى غير قياسى) — '
                    'لا يمكن إعادة تسعيره بأمان.')
            rc = recompute_line(new_price=new_prices[code], transqty=qty,
                                custdiscp=ln['custdiscp'], vat_rate=ln['additionaldiscp'])
            # bonusqty = the per-strip price the RECEIPT prints for pack-split items,
            # kept by SOFTECH at itemsaleprice/packing.  Re-pricing itemsaleprice must
            # scale it by the same ratio or the printed strip price goes stale (the
            # receipt under/over-prints while the header total is already correct).
            old_price = _d(ln['itemsaleprice'])
            old_bonus = _d(ln.get('bonusqty'))
            if old_bonus > 0 and old_price > 0:
                rc['bonusqty'] = r2(old_bonus * _d(new_prices[code]) / old_price)
            merged = dict(ln); merged.update(rc)
            new_lines.append(merged)
            d_gross += (_d(rc['itemsaleprice']) - _d(ln['itemsaleprice'])) * qty
            d_net += _d(rc['transprice_total']) - _d(ln['transprice_total'])
            d_vat += (_d(rc['itemsalestax']) - _d(ln['itemsalestax'])) * qty
            diffs.append({
                'itemcode': code, 'item_name': '',
                'changes': {f: {'old': str(_d(ln[f])), 'new': str(rc[f])}
                            for f in ('itemsaleprice', 'itemsaleprice_tax', 'itemsalestax',
                                      'transprice', 'transprice_total', 'bonusqty')
                            if f in rc and r2(_d(ln.get(f))) != r2(rc[f])},
                'transqty': str(qty),
                'vat_rate': str(_d(ln['additionaldiscp'])),
            })
        else:
            new_lines.append(ln)
    h = {'docvalue1': r2(_d(header['docvalue1']) + d_gross),   # gross
         'docvalue':  r2(_d(header['docvalue']) + d_net),      # net (tender)
         'docvalue3': r2(_d(header['docvalue3']) + d_vat)}     # VAT total
    return new_lines, h, diffs


def build_preview(docno, branch, new_prices, doccode=_DOCCODE):
    """READ-ONLY: full old→new diff on HQ (+ branch consistency + cascade footprint)."""
    from .importer import _get_connection
    new_prices = {str(k).strip(): _d(v) for k, v in new_prices.items()}
    hq = _get_connection(); hcur = hq.cursor()
    try:
        lines, header = _read_receipt(hcur, docno, branch, doccode)
        if not lines or not header:
            raise RepriceError(f'الإيصال #{docno} فرع {branch} غير موجود فى HQ')
        new_lines, h, diffs = _compute(lines, header, new_prices)
        old_net = r2(_d(header['docvalue']))
        net_delta = r2(h['docvalue']) - old_net
        ccode = str(header['cust_branch_code']).strip() if header['cust_branch_code'] else None
        # NOTE: the personnewbal cascade footprint (a slow unindexed cust_branch_code
        # scan) is intentionally NOT computed here — it is shown in rebalance_preview
        # only when the user actually opens the optional rebalance, so the price preview
        # stays fast.

        # motalba snapshot rows (HQ) — their المطلوب سداده is synced on apply
        try:
            hcur.execute("SELECT COUNT(*) FROM SOFTECHDB9.dbo.motalba "
                         "WHERE docnumber=CONVERT(numeric(6),?) AND branchcode=? AND doccode=?",
                         [docno, branch, doccode])
            motalba_rows = hcur.fetchone()[0]
        except Exception:
            motalba_rows = 0

        # branch consistency (best-effort)
        consistency = {'reachable': False, 'consistent': None}
        try:
            bconn = _open_branch(branch); bcur = bconn.cursor()
            _, bheader = _read_receipt(bcur, docno, branch, doccode)
            consistency = {'reachable': True,
                           'consistent': bool(bheader and r2(_d(bheader['docvalue'])) == old_net)}
            bcur.close(); bconn.close()
        except Exception as e:
            consistency = {'reachable': False, 'consistent': None, 'error': str(e)[:80]}

        return {
            'docnumber': docno, 'branch': branch, 'doccode': doccode,
            'cust_branch_code': ccode,
            'lines': diffs,
            'header': {f: {'old': str(_d(header[f])), 'new': str(h[f])}
                       for f in ('docvalue1', 'docvalue', 'docvalue3')},
            'docvalue2_cost': str(_d(header['docvalue2'])),
            'tender_new': str(h['docvalue']),
            'net_delta': str(net_delta),
            'branch_consistency': consistency,
            'motalba_rows': motalba_rows,
            'write_enabled': write_enabled(),
        }
    finally:
        hcur.close(); hq.close()


# ── gated write (P3) ─────────────────────────────────────────────────────────

def _guard(claim, branch, confirm):
    if not write_enabled():
        raise RepriceError('الكتابة إلى سوفتك معطّلة (INSURANCE_SOFTECH_WRITE_ENABLED=False).')
    if not confirm:
        raise RepriceError('التأكيد مطلوب (confirm=True).')
    if claim is not None and claim.status != InsuranceClaim.STATUS_DRAFT:
        raise RepriceError('المطالبة ليست مسودة — تعديل سوفتك محظور على المطالبات المُرسَلة/المدفوعة.')


_PRICE_FIELDS = ('itemsaleprice', 'itemsaleprice_tax', 'itemsalestax', 'transprice', 'transprice_total',
                 'bonusqty')


def _write_receipt(cur, docno, branch, doccode, new_lines, header_new, tenders, docdate_p):
    """Apply line + header + tender updates on ONE node's open (autocommit-off) cursor.
    INS-3/INS-9: every statement is keyed by the full document key (docdate included), a line by
    itemcode + isnull(dblitemflag,0) (SOFTECH stores NULL flags), and must hit exactly one row.
    INS-4: `tenders` = [(paymentsno, before, after)] — only the receipt's single payment row."""
    p = [docno, branch, doccode, docdate_p]
    for ln in new_lines:
        fields = [f for f in _PRICE_FIELDS if f in ln and isinstance(ln[f], Decimal)]   # recomputed only
        if not fields:
            continue
        code = str(ln['itemcode']).strip()
        flag = int(_d(ln.get('dblitemflag')))
        _exec_one(cur, "UPDATE SOFTECHDB9.dbo.stktrans SET " + ', '.join(f'{f}=?' for f in fields)  # nosec B608 - fields come from the _PRICE_FIELDS whitelist; key clause is the _RECEIPT_WHERE constant
                  + f" WHERE {_RECEIPT_WHERE} AND itemcode=? AND isnull(dblitemflag,0)=?",
                  [float(ln[f]) for f in fields] + p + [code, flag], 'تعديل البند')
    _exec_one(cur, "UPDATE SOFTECHDB9.dbo.stktransm SET docvalue1=?, docvalue=?, docvalue3=? "  # nosec B608 - only module-constant key clauses (_RECEIPT_WHERE) are joined; values are ? parameters
                   f"WHERE {_RECEIPT_WHERE}",
              [float(header_new['docvalue1']), float(header_new['docvalue']), float(header_new['docvalue3'])] + p,
              'تعديل رأس الإيصال')
    for sno, _before, after in tenders:
        _exec_one(cur, rg.TENDER_WRITE_SQL,
                  [float(after), branch, int(sno), docno, doccode, docdate_p], 'تعديل صف السداد')


def _tender_plans(docno, header, hq_rows, br_rows, branch, new_docvalue):
    try:
        return (rg.tender_plan(hq_rows, header['docvalue'], new_docvalue, 'HQ', docno),
                rg.tender_plan(br_rows, header['docvalue'], new_docvalue, branch, docno))
    except ValueError as e:
        raise RepriceError(str(e))


def apply_reprice(claim, docno, branch, new_prices, user=None, confirm=False, doccode=_DOCCODE,
                  plan=None, reason='', expected_docvalue=None):
    """
    GATED writeback of a receipt re-price to HQ + branch (transactional, audited).
    Does NOT rebalance personnewbal — call rebalance_contract_clients() afterwards.

    Always re-runs the plausibility guard on the live receipt: a block refuses, a
    warning needs `reason`.  `expected_docvalue` (from the plan preview) refuses the
    write when the receipt changed in SOFTECH since it was previewed.
    Audit 2026-12-16: refuses a paid / returned / e-invoiced receipt (INS-5/INS-8), a receipt with
    more than one payment row (INS-4) and one whose date edit is open (INS-9); moves the contract
    client's persondebit on HQ when INSURANCE_PARTY_BALANCE_SYNC_ENABLED (INS-2).
    """
    _guard(claim, branch, confirm)
    raw_prices = {str(k).strip(): v for k, v in new_prices.items()}
    for code, v in raw_prices.items():
        if guard._dec(v) is None or guard._dec(v) <= 0:
            raise RepriceError(f'السعر «{v}» للصنف {code} غير صالح.')
    new_prices = {k: _d(v) for k, v in raw_prices.items()}

    # preview must be consistent + branch reachable before we touch anything
    pv = build_preview(docno, branch, new_prices, doccode)
    if not pv['branch_consistency'].get('reachable'):
        raise RepriceError('عُقدة الفرع غير متاحة — لا يمكن الحفاظ على تطابق HQ/الفرع؛ التطبيق محظور.')

    hq = _hq_conn(charset='cp1256')
    bconn = _open_branch(branch, charset='cp1256')
    hcur, bcur = hq.cursor(), bconn.cursor()
    try:
        lines, header = _read_receipt(hcur, docno, branch, doccode)
        if expected_docvalue is not None and r2(_d(header['docvalue'])) != r2(_d(expected_docvalue)):
            raise RepriceError(f'الإيصال #{docno} تغيّر فى سوفتك منذ المعاينة '
                               f'({expected_docvalue} → {r2(_d(header["docvalue"]))}) — أعد المعاينة.')
        new_lines, h, _diffs = _compute(lines, header, new_prices)
        issues = _receipt_issues(claim, docno, branch, raw_prices, lines,
                                 r2(h['docvalue']) - r2(_d(header['docvalue'])))
        blocks = [i['message'] for i in issues if i['level'] == 'block']
        if blocks:
            raise RepriceError('مرفوض: ' + ' · '.join(blocks))
        warns = [i for i in issues if i['level'] == 'warn']
        if warns and not guard.reason_ok(reason):
            raise RepriceError('تحذيرات تتطلب كتابة سبب: ' + ' · '.join(i['message'] for i in warns))
        _refuse_open_date_edit(docno, branch, doccode, 'تعديل السعر')
        dd = _ddp(header, docno)
        # Read the branch node's own before-values (it may differ from HQ if a prior
        # edit was one-sided) so a revert restores each node to ITS own prior state.
        bl_lines, bl_header = _read_receipt(bcur, docno, branch, doccode)
        if not bl_header or _ddp(bl_header, docno) != dd:
            raise RepriceError(f'إيصال الفرع #{docno} غير موجود أو بتاريخ مختلف عن HQ — التطبيق محظور.')
        state_blocks = _state_blocks(hcur, docno, branch, doccode, header)
        if state_blocks:
            raise RepriceError('مرفوض: ' + ' · '.join(state_blocks))
        hq_tender, br_tender = _tender_plans(
            docno, header, rg.read_tender_rows(hcur, docno, branch, doccode, header['docdate']),
            rg.read_tender_rows(bcur, docno, branch, doccode, bl_header['docdate']), branch, h['docvalue'])
        net_d = r2(_d(h['docvalue']) - _d(header['docvalue']))
        ccode = str(header.get('cust_branch_code') or '').strip()
        party = None       # INS-2: (personcode, persondebit before, Δ) on HQ, behind its own switch
        if net_d != 0 and party_sync_enabled() and rg.party_balance_applies(branch, ccode):
            hcur.execute(rg.PARTY_READ_SQL, [ccode])
            pr = hcur.fetchall() or []
            if len(pr) != 1:
                raise RepriceError(f'جهة التأمين {ccode} غير موجودة مرة واحدة فى personsdata — التطبيق محظور.')
            party = (ccode, _d(pr[0][0]), net_d)
        # motalba snapshot (HQ-ONLY): each motalba that included this receipt stored its
        # payable (docvaluerequired = المطلوب سداده) + grand total (docvalue_grandtotal)
        # when generated.  Each row moves by the receipt's own change (old + Δ) so a genuine
        # patient co-pay (payable < net) is preserved — owner 2026-12-02.  No rows = receipt
        # not yet in any motalba (skip).  motalba's key has no docdate (PK personcode+motalbano+
        # branchcode+docnumber+motalba_docorder); each row is compare-and-set below.
        hcur.execute("SELECT motalbano, docvaluerequired, docvalue_grandtotal FROM SOFTECHDB9.dbo.motalba "
                     "WHERE docnumber=CONVERT(numeric(6),?) AND branchcode=? AND doccode=?",
                     [docno, branch, doccode])
        mot_rows = [(str(r[0]).strip(), _d(r[1]), _d(r[2])) for r in hcur.fetchall()]
    except Exception:
        hcur.close(); bcur.close(); hq.close(); bconn.close()
        raise

    run = SoftechRepriceRun.objects.create(
        claim=claim, docnumber=str(docno), branchcode=branch, doccode=doccode,
        cust_branch_code=pv['cust_branch_code'] or '', new_prices={k: str(v) for k, v in new_prices.items()},
        net_delta=_d(pv['net_delta']), nodes=['HQ', branch],
        applied_by=getattr(user, 'staff_profile', None) if user else None,
        status=SoftechRepriceRun.STATUS_PREVIEW,
        plan=plan, reason=(reason or '').strip(), warnings=[i['message'] for i in warns])
    edits = []

    try:
        # Record before→after per PHYSICAL line, keyed by (itemcode, dblitemflag) so a
        # duplicated item (e.g. sale line + reservation line) is targeted individually.
        _flag = lambda l: int(_d(l.get('dblitemflag')))
        hq_line = {(str(l['itemcode']).strip(), _flag(l)): l for l in lines}
        br_line = {(str(l['itemcode']).strip(), _flag(l)): l for l in bl_lines}
        for nl in new_lines:
            code = str(nl['itemcode']).strip()
            if code not in new_prices:          # untouched line
                continue
            flag = _flag(nl)
            rk = {'docnumber': str(docno), 'branchcode': branch, 'doccode': doccode,
                  'docdate': dd, 'itemcode': code, 'dblitemflag': flag}
            hqs, brs = hq_line.get((code, flag)), br_line.get((code, flag))
            for f in _PRICE_FIELDS:
                # bonusqty is recorded only when it was actually scaled (Decimal on nl)
                if f == 'bonusqty' and not isinstance(nl.get('bonusqty'), Decimal):
                    continue
                edits.append(SoftechRepriceEdit(run=run, node='HQ', table='stktrans', row_key=rk,
                    field=f, before=str(_d(hqs[f])) if hqs else '', after=str(nl[f])))
                edits.append(SoftechRepriceEdit(run=run, node=branch, table='stktrans', row_key=rk,
                    field=f, before=str(_d(brs[f])) if brs else '', after=str(nl[f])))
        rk_h = {'docnumber': str(docno), 'branchcode': branch, 'doccode': doccode, 'docdate': dd}
        for f in ('docvalue1', 'docvalue', 'docvalue3'):
            edits.append(SoftechRepriceEdit(run=run, node='HQ', table='stktransm', row_key=rk_h,
                field=f, before=str(_d(header[f])), after=str(h[f])))
            edits.append(SoftechRepriceEdit(run=run, node=branch, table='stktransm', row_key=rk_h,
                field=f, before=str(_d(bl_header[f])) if bl_header else '', after=str(h[f])))
        # INS-4: one edit per REAL payment row, with that row's own before-value
        for node, plan_rows in (('HQ', hq_tender), (branch, br_tender)):
            for sno, before, after in plan_rows:
                edits.append(SoftechRepriceEdit(run=run, node=node, table='branchesales',
                    row_key=dict(rk_h, paymentsno=int(sno)), field='paymentvalue',
                    before=str(before), after=str(after)))
        if party:
            code, pd_before, delta = party
            edits.append(SoftechRepriceEdit(run=run, node='HQ', table='personsdata',
                row_key={'personcode': code}, field='persondebit',
                before=str(pd_before), after=str(pd_before + delta)))
        gross_d = r2(_d(h['docvalue1']) - _d(header['docvalue1']))
        mot_new = [(no, r2(req + net_d), r2(grand + gross_d), req, grand)
                   for no, req, grand in mot_rows]
        for no, req_n, grand_n, req, grand in mot_new:
            rk_m = dict(rk_h, motalbano=no)
            rk_m.pop('docdate')
            edits.append(SoftechRepriceEdit(run=run, node='HQ', table='motalba', row_key=rk_m,
                field='docvaluerequired', before=str(req), after=str(req_n)))
            edits.append(SoftechRepriceEdit(run=run, node='HQ', table='motalba', row_key=rk_m,
                field='docvalue_grandtotal', before=str(grand), after=str(grand_n)))

        # only the re-priced lines are written (a driver may return Decimals for untouched ones too)
        changed = [nl for nl in new_lines if str(nl['itemcode']).strip() in new_prices]
        hq.begin(); bconn.begin()
        _write_receipt(hcur, docno, branch, doccode, changed, h, hq_tender, dd)
        _write_receipt(bcur, docno, branch, doccode, changed, h, br_tender, dd)
        if party:                       # INS-2: HQ only, in place (+Δ), exactly one client row
            _exec_one(hcur, rg.PARTY_SHIFT_SQL, [float(party[2]), party[0]], 'تعديل رصيد جهة التأمين')
        for no, req_n, grand_n, _r, _g in mot_new:   # motalba lives on HQ only; per row
            hcur.execute("UPDATE SOFTECHDB9.dbo.motalba SET docvaluerequired=?, docvalue_grandtotal=? "
                         "WHERE docnumber=CONVERT(numeric(6),?) AND branchcode=? AND doccode=? "
                         "AND motalbano=CONVERT(int,?) AND docvaluerequired=? AND docvalue_grandtotal=?",
                         [float(req_n), float(grand_n), docno, branch, doccode, no,
                          float(_r), float(_g)])     # compare-and-set on the values read
            rc = getattr(hcur, 'rowcount', None)
            if not isinstance(rc, int) or rc != 1:
                raise RepriceError(f'تحديث المطالبة {no} أصاب {rc} صفاً بدل صف واحد (تغيّرت فى سوفتك؟) '
                                   '— أُلغى التطبيق.')
        # P-15 order (as _rebalance_locked): the PG record first, SOFTECH LAST.  If recording fails,
        # nothing reaches SOFTECH — never a committed persondebit/price shift without its edit rows.
        with transaction.atomic():
            SoftechRepriceEdit.objects.bulk_create(edits, batch_size=500)
            run.status = SoftechRepriceRun.STATUS_APPLIED
            run.save(update_fields=['status'])
            bconn.commit(); hq.commit()
    except Exception as e:
        try: hq.rollback()
        except Exception: pass
        try: bconn.rollback()
        except Exception: pass
        run.status = SoftechRepriceRun.STATUS_FAILED
        run.error = str(e)[:2000]
        run.save(update_fields=['status', 'error'])
        raise
    finally:
        hcur.close(); bcur.close(); hq.close(); bconn.close()

    from .softech_net_sync import safe_adjust
    warning = safe_adjust(run, True)        # our stored payable follows the edit (co-pay kept)
    res = {'run_id': run.pk, 'net_delta': str(run.net_delta),
           'cust_branch_code': run.cust_branch_code}
    if warning:
        res['warning'] = warning
    return res


# ── rebalance (personnewbal add-Δ shift) ─────────────────────────────────────
#
# personnewbal is the contract client's cumulative running balance, keyed on
# cust_branch_code, HQ-ONLY (branch nodes store 0 — verified).  Recurrence: sales
# (115) add docvalue, returns (30) subtract docvalue.  Its native order is the
# personnewbal VALUE ITSELF (a clean running sum), NOT trans_time — SOFTECH's HQ
# consolidation scrambles trans_time by minutes (proven live).  So the rows "after"
# an edited receipt = rows whose balance is >= the edited receipt's balance; we ADD
# the sale's net Δ to those.  This is exact for the (dominant) sales chain; a return
# that dips below the edit's balance is the only residual imperfection (a few EGP).


def _edit_balance(cur, docno, branch, doccode):
    """The edited receipt's own personnewbal (B_edit) — the balance-order cut point."""
    cur.execute("SELECT personnewbal FROM SOFTECHDB9.dbo.stktransm "
                "WHERE docnumber=CONVERT(numeric(6),?) AND branchcode=? AND doccode=?",
                [docno, branch, doccode])
    r = cur.fetchone()
    return _d(r[0]) if r else None


def verify_running_balance(cur, cust_branch_code, b_edit, span=Decimal('20000')):
    """
    Self-validating guard: is this client's personnewbal a genuine running Σdocvalue?

    Model-FREE discriminator (personnewbal is moved by several doc types — sales,
    returns, payments — so we do NOT assume a sales-only recurrence): a genuine
    running-balance ledger has MANY rows whose personnewbal accumulates across a WIDE
    range around b_edit, and b_edit itself is a large accumulated figure.  A non-ledger
    account (e.g. one whose personnewbal holds tiny local values) has few rows and a
    tiny balance span, and fails.  Deliberately conservative — only clearly-accumulating
    accounts pass; the human still confirms in the preview.
    Returns (ok: bool, checked: int).
    """
    cur.execute("SELECT COUNT(*), MIN(personnewbal), MAX(personnewbal) "
                "FROM SOFTECHDB9.dbo.stktransm "
                "WHERE cust_branch_code=? AND personnewbal >= ? AND personnewbal <= ?",
                [cust_branch_code, float(b_edit - span), float(b_edit + span)], timeout=180)
    cnt, mn, mx = cur.fetchone()
    cnt = int(cnt or 0)
    balspan = _d(mx) - _d(mn)
    ok = (cnt >= 10 and balspan >= (span / 4) and b_edit >= span)
    return ok, cnt


def rebalance_preview(run):
    """READ-ONLY: rows the balance-order add-Δ shift would touch + ledger-guard result."""
    from .importer import _get_connection
    hq = _get_connection(); cur = hq.cursor()
    try:
        b_edit = _edit_balance(cur, run.docnumber, run.branchcode, run.doccode)
        if not run.cust_branch_code or _d(run.net_delta) == 0 or b_edit is None:
            return {'affected': 0, 'net_delta': str(run.net_delta), 'is_ledger': None}
        is_ledger, checked = verify_running_balance(cur, run.cust_branch_code, b_edit)
        cur.execute("SELECT COUNT(*) FROM SOFTECHDB9.dbo.stktransm "
                    "WHERE cust_branch_code=? AND personnewbal >= ?",
                    [run.cust_branch_code, float(b_edit)], timeout=180)
        n = cur.fetchone()[0]
        return {'affected': n, 'net_delta': str(run.net_delta),
                'is_ledger': is_ledger, 'ledger_checked': checked,
                'edit_balance': str(b_edit)}
    finally:
        cur.close(); hq.close()


def rebalance_run(run, user=None, confirm=False):
    """
    Shift `personnewbal` by the run's net Δ on the edited receipt and every LATER row
    of the same contract client (all doc types), across HQ + each branch node.
    Records each change onto the run so revert undoes the rebalance too.  Idempotent
    only in the sense that it is applied once per run (guarded by run.rebalanced).
    """
    if not write_enabled():
        raise RepriceError('الكتابة إلى سوفتك معطّلة.')
    if not confirm:
        raise RepriceError('التأكيد مطلوب.')
    with _run_lock(run) as got:      # Batch 2, P-15: a stale copy / a second click never shifts twice
        if not got:
            raise RepriceError('هذه العملية قيد التنفيذ من طلب آخر — أعد المحاولة بعد لحظات.')
        run.refresh_from_db()
        return _rebalance_locked(run)


def _rebalance_locked(run):
    if run.status != SoftechRepriceRun.STATUS_APPLIED:
        raise RepriceError('إعادة الضبط تتم فقط بعد تطبيق ناجح.')
    if run.rebalanced:
        raise RepriceError('سبق إعادة ضبط رصيد هذه العملية.')
    delta = _d(run.net_delta)
    if delta == 0 or not run.cust_branch_code:
        run.rebalanced = True; run.save(update_fields=['rebalanced'])
        return {'updated': 0, 'note': 'لا حاجة (Δ=0)'}

    # personnewbal (contract running balance) lives ONLY on HQ — branch nodes store
    # 0 for it (verified live). So the rebalance is a pure HQ operation: no branch
    # connections, no flaky-link dependency.  Rows "after" the edit are selected by
    # BALANCE order (personnewbal >= b_edit), the ledger's true order — not trans_time.
    hq = _hq_conn(charset='cp1256'); cur = hq.cursor()
    b_edit = _edit_balance(cur, run.docnumber, run.branchcode, run.doccode)
    if b_edit is None:
        cur.close(); hq.close()
        raise RepriceError('تعذّر تحديد رصيد الإيصال.')
    ok, checked = verify_running_balance(cur, run.cust_branch_code, b_edit)
    if not ok:
        cur.close(); hq.close()
        raise RepriceError(f'هذا الحساب لا يحمل رصيداً تراكمياً صالحاً (فحص {checked} عملية) — '
                           'أُلغيت إعادة الضبط لتجنّب إفساد رصيد غير دفتري.')
    cur.execute("SELECT branchcode,docnumber,doccode,personnewbal,docdate FROM SOFTECHDB9.dbo.stktransm "
                "WHERE cust_branch_code=? AND personnewbal >= ? ORDER BY personnewbal",
                [run.cust_branch_code, float(b_edit)], timeout=180)
    rows = [(str(r[0]), str(int(_d(r[1]))), str(r[2]).strip(), _d(r[3]), r[4]) for r in cur.fetchall()]

    edits, updated = [], 0
    hq.begin()
    try:
        with transaction.atomic():
            for br, dn, dc, oldbal, ddate in rows:
                newbal = oldbal + delta
                dd = _ddp({'docdate': ddate}, dn)          # INS-9: full document key, one row each
                _exec_one(cur, "UPDATE SOFTECHDB9.dbo.stktransm SET personnewbal=? "  # nosec B608 - only module-constant key clauses (_RECEIPT_WHERE) are joined; values are ? parameters
                               f"WHERE {_RECEIPT_WHERE}", [float(newbal), dn, br, dc, dd],
                          'إعادة ضبط الرصيد')
                edits.append(SoftechRepriceEdit(run=run, node='HQ', table='stktransm',
                             row_key={'docnumber': dn, 'branchcode': br, 'doccode': dc, 'docdate': dd},
                             field='personnewbal', before=str(oldbal), after=str(newbal)))
                updated += 1
            SoftechRepriceEdit.objects.bulk_create(edits, batch_size=500)
            run.rebalanced = True; run.rebalance_count = updated
            run.save(update_fields=['rebalanced', 'rebalance_count'])
            # SOFTECH LAST (P-15): when recording the shift fails nothing reaches SOFTECH; before,
            # SOFTECH committed first and a failed save let a retry shift the balances again.
            hq.commit()
    except Exception:
        try: hq.rollback()
        except Exception: pass
        raise
    finally:
        cur.close(); hq.close()
    return {'updated': updated, 'net_delta': str(delta)}


# ── revert ───────────────────────────────────────────────────────────────────

def revert_run(run, user=None):
    """Restore every field this run changed, on each node, to its recorded `before`.
    Under the run's lock, re-read — never alongside its rebalance (Batch 2, P-15)."""
    with _run_lock(run) as got:
        if not got:
            raise RepriceError('هذه العملية قيد التنفيذ من طلب آخر — أعد المحاولة بعد لحظات.')
        run.refresh_from_db()
        _refuse_under_line_edit(run)
        _refuse_open_date_edit(run.docnumber, run.branchcode, run.doccode, 'استرجاع تعديل السعر')
        return _revert_locked(run, user)


def _refuse_under_line_edit(run):
    """A line edit applied on this receipt AFTER the re-price replaced/omitted lines — putting
    this run's `before` values back would corrupt the receipt (cross-edit guard)."""
    from .date_service import line_edit_blocking, line_edit_block_message
    le = line_edit_blocking(run.docnumber, run.branchcode, run.doccode)
    if le is not None:
        raise RepriceError(line_edit_block_message(le, 'تعديل السعر'))


_REVERT_TABLES = ('stktrans', 'stktransm', 'branchesales', 'motalba', 'personsdata')
_REVERT_FIELDS = set(_PRICE_FIELDS) | {'docvalue1', 'docvalue', 'docvalue3', 'personnewbal', 'paymentvalue',
                                       'docvaluerequired', 'docvalue_grandtotal', 'persondebit'}


def _revert_edit(cur, e):
    """Put ONE recorded field back.  INS-3/INS-9: the full document key (docdate when the run
    recorded it), isnull(dblitemflag,0) for a line, the payment row's own paymentsno (INS-4), and
    every statement must hit exactly one row — except a legacy motalba edit with no motalbano."""
    if e.table not in _REVERT_TABLES or e.field not in _REVERT_FIELDS:
        raise RepriceError(f'تعديل غير متوقع فى سجل العملية ({e.table}.{e.field}) — أُلغى التراجع.')
    rk = e.row_key
    if e.table == 'personsdata':        # INS-2: undo the in-place shift (−Δ), never a stale absolute
        delta = _d(e.after) - _d(e.before)
        _exec_one(cur, "UPDATE SOFTECHDB9.dbo.personsdata SET persondebit=persondebit-? WHERE personcode=?",
                  [float(delta), rk['personcode']], 'استرجاع رصيد جهة التأمين')
        return
    where = "docnumber=CONVERT(numeric(6),?) AND branchcode=? AND doccode=?"
    params = [float(e.before), rk['docnumber'], rk['branchcode'], rk['doccode']]
    if rk.get('docdate') and e.table != 'motalba':
        where += " AND docdate=CONVERT(datetime,?)"; params.append(rk['docdate'])
    one = True
    if e.table == 'stktrans':
        where += " AND itemcode=?"; params.append(rk['itemcode'])
        if 'dblitemflag' in rk:      # target the exact duplicate line (NULL flag = 0)
            where += " AND isnull(dblitemflag,0)=?"; params.append(int(rk['dblitemflag']))
    elif e.table == 'branchesales' and 'paymentsno' in rk:
        where += " AND paymentsno=?"; params.append(int(rk['paymentsno']))
    elif e.table == 'motalba':
        if 'motalbano' in rk:        # per-motalba row (older runs: all rows)
            where += " AND motalbano=CONVERT(int,?)"; params.append(str(rk['motalbano']))
        else:
            one = False
    sql = f"UPDATE SOFTECHDB9.dbo.{e.table} SET {e.field}=? WHERE {where}"  # nosec B608 - table/field checked against _REVERT_TABLES/_REVERT_FIELDS above; where is built from literals, values are ? parameters
    if one:
        _exec_one(cur, sql, params, 'التراجع')
    else:
        cur.execute(sql, params)


def _party_revert_state(hcur, run, edits):
    """I-2 (INS-2): the persondebit revert is relative (−Δ), so it must run exactly once.  When the
    run moved persondebit, read the HQ receipt's live docvalue first:
      = the applied value  → not reverted yet (False, go on);
      = the before value   → SOFTECH is already reverted (True: record the status, write nothing);
      anything else        → the receipt changed since — refuse."""
    if not any(e.table == 'personsdata' for e in edits):
        return False
    hd = [e for e in edits if e.node == 'HQ' and e.table == 'stktransm' and e.field == 'docvalue']
    if len(hd) != 1:
        raise RepriceError('سجل العملية لا يحوى صافى الإيصال فى الرئيسى — لا يمكن استرجاع رصيد جهة التأمين بأمان.')
    rk = hd[0].row_key
    where = "docnumber=CONVERT(numeric(6),?) AND branchcode=? AND doccode=?"
    params = [rk['docnumber'], rk['branchcode'], rk['doccode']]
    if rk.get('docdate'):
        where += " AND docdate=CONVERT(datetime,?)"; params.append(rk['docdate'])
    hcur.execute("SELECT docvalue FROM SOFTECHDB9.dbo.stktransm WHERE " + where, params)
    rows = hcur.fetchall() or []
    if len(rows) != 1:
        raise RepriceError(f'الإيصال #{rk["docnumber"]} غير موجود مرة واحدة فى الرئيسى — أُلغى التراجع.')
    live = r2(_d(rows[0][0]))
    if live == r2(_d(hd[0].after)):
        return False
    if live == r2(_d(hd[0].before)):
        return True
    raise RepriceError(f'صافى الإيصال #{rk["docnumber"]} فى الرئيسى ({live}) لا يطابق قيمة التطبيق '
                       f'({r2(_d(hd[0].after))}) — تغيّر بعد التعديل؛ استرجاع رصيد جهة التأمين محظور.')


def _revert_locked(run, user=None):
    if run.status != SoftechRepriceRun.STATUS_APPLIED:
        raise RepriceError('لا يمكن التراجع إلا عن عملية مُطبَّقة.')
    if not write_enabled():
        raise RepriceError('الكتابة إلى سوفتك معطّلة.')

    edits = list(run.edits.all())
    branch_codes = {e.node for e in edits if e.node != 'HQ'}   # rebalance can span branches
    hq = _hq_conn(charset='cp1256'); hcur = hq.cursor()
    try:
        already = _party_revert_state(hcur, run, edits)
    except Exception:
        hcur.close(); hq.close()
        raise
    if already:
        # SOFTECH already holds the before-values (an earlier revert committed there but its
        # status was not recorded): writing again would subtract the persondebit Δ twice.
        hcur.close(); hq.close()
        run.status = SoftechRepriceRun.STATUS_REVERTED
        run.reverted_at = timezone.now()
        run.save(update_fields=['status', 'reverted_at'])
        from .softech_net_sync import safe_adjust
        warning = safe_adjust(run, False)
        res = {'run_id': run.pk, 'status': run.status, 'note': 'سوفتك مُسترجَع بالفعل — سُجّلت الحالة فقط.'}
        if warning:
            res['warning'] = warning
        return res
    bconns = {}
    for br in branch_codes:
        bc = _open_branch(br, charset='cp1256'); bc.begin(); bconns[br] = bc
    try:
        hq.begin()
        for e in edits:
            if e.before == '':
                continue
            conn = hq if e.node == 'HQ' else bconns[e.node]
            cur = hcur if e.node == 'HQ' else conn.cursor()
            try:
                _revert_edit(cur, e)
            finally:
                if e.node != 'HQ':
                    cur.close()
        # P-15 order: the REVERTED status is recorded first and SOFTECH commits last, so a failed
        # status save leaves SOFTECH untouched and a retry reverts exactly once.
        with transaction.atomic():
            run.status = SoftechRepriceRun.STATUS_REVERTED
            run.reverted_at = timezone.now()
            run.save(update_fields=['status', 'reverted_at'])
            for bc in bconns.values():
                bc.commit()
            hq.commit()
    except Exception:
        try: run.refresh_from_db()          # the atomic block rolled the status back
        except Exception: pass
        try: hq.rollback()
        except Exception: pass
        for bc in bconns.values():
            try: bc.rollback()
            except Exception: pass
        raise
    finally:
        hcur.close(); hq.close()
        for bc in bconns.values():
            try: bc.close()
            except Exception: pass
    from .softech_net_sync import safe_adjust
    warning = safe_adjust(run, False)
    res = {'run_id': run.pk, 'status': run.status}
    if warning:
        res['warning'] = warning
    return res


# ── receipt-driven & item-driven helpers (UI automation) ─────────────────────

def list_receipt_lines(docno, branch, doccode=_DOCCODE):
    """READ-ONLY: the item lines on a receipt so the UI can offer them to pick from
    (itemcode, name, qty, current public price, current net)."""
    from .importer import _get_connection, _safe
    from .sybase_queries import QUERY_PRESCRIPTION_LINES_CLASSIFIED
    hq = _get_connection(); cur = hq.cursor()
    try:
        cur.execute(QUERY_PRESCRIPTION_LINES_CLASSIFIED, [str(docno), str(branch), doccode])
        out = []
        for r in cur.fetchall():
            out.append({
                'itemcode':          _safe(r[0]),
                'item_name':         _safe(r[1]),
                'qty':               str(_d(r[2])),
                'itemsaleprice':     str(_d(r[10])),   # current public price
                'transprice_total':  str(_d(r[4])),    # current SOFTECH net
            })
        return out
    finally:
        cur.close(); hq.close()


def find_item_receipts(claim, itemcode):
    """The claim's receipts (prescriptions) that contain `itemcode` — the candidate
    set for a batch re-price of that item across many receipts.  Uses our stored
    frozen lines (fast, no SOFTECH round-trip)."""
    from .models import InsuranceClaimLine
    code = str(itemcode).strip()
    lines = (InsuranceClaimLine.objects
             .filter(prescription__claim=claim, softech_itemcode=code)
             .select_related('prescription'))
    seen, out = set(), []
    for ln in lines:
        rx = ln.prescription
        key = (rx.softech_docnumber, rx.softech_branchcode)
        if key in seen:
            continue
        seen.add(key)
        out.append({
            'sequence':   rx.sequence,
            'docno':      rx.softech_docnumber,
            'branch':     rx.softech_branchcode,
            'patient':    rx.patient_name,
            'docdate':    rx.softech_docdate.isoformat() if rx.softech_docdate else None,
            'item_name':  ln.item_name,
            'unit_price': str(_d(ln.unit_price)),
            'quantity':   str(_d(ln.quantity)),
        })
    out.sort(key=lambda r: (r['sequence'] or 0, r['branch'] or '', str(r['docno'])))   # م order
    return {'itemcode': code, 'receipts': out}


def _reference_prices(claim, receipts):
    """Our own price references for the guard: the claim's frozen unit price per
    (receipt, item), the catalog pack price per item, and every receipt number of the
    claim (a price must never equal one)."""
    from apps.catalog.models import Item
    from .models import InsuranceClaimLine
    if claim is None:
        return {}, {}, set()
    keys = {(str(d), str(b)) for d, b in receipts}
    claim_px, codes = {}, set()
    qs = (InsuranceClaimLine.objects.filter(prescription__claim=claim)
          .values_list('prescription__softech_docnumber', 'prescription__softech_branchcode',
                       'softech_itemcode', 'unit_price'))
    for d, b, code, price in qs:
        if (str(d), str(b)) in keys and code:
            claim_px.setdefault((str(d), str(b)), {})[str(code).strip()] = _d(price)
            codes.add(str(code).strip())
    catalog = {str(i.softech_id): _d(i.pack_price)
               for i in Item.objects.filter(softech_id__in=codes).only('softech_id', 'pack_price')}
    numbers = set(claim.prescriptions.values_list('softech_docnumber', flat=True))
    return claim_px, catalog, numbers


def _receipt_issues(claim, docno, branch, raw_prices, lines, net_delta):
    claim_px, catalog, numbers = _reference_prices(claim, [(docno, branch)])
    softech = {}
    for ln in lines:
        softech.setdefault(str(ln['itemcode']).strip(), _d(ln['itemsaleprice']))
    return guard.check_receipt(
        docno=docno, new_prices=raw_prices, softech_prices=softech,
        claim_prices=claim_px.get((str(docno), str(branch)), {}),
        catalog_prices=catalog, net_delta=net_delta, known_numbers=numbers)


def preview_plan(claim, plan, user=None, source='receipt', doccode=_DOCCODE,
                 skip_matching=False, info=None):
    """READ-ONLY on SOFTECH: preview every receipt of a plan on one HQ connection,
    run the guard, and store the result as a SoftechWritePlan the user may apply.

    plan = [{docno, branch, prices: {itemcode: price}}]  (one entry per receipt;
    several items of one receipt go together in ONE run).
    skip_matching drops items SOFTECH already has at the new price (and receipts
    left with nothing to change) — used by the catalog sync, which re-offers its
    whole plan however much of it was already written."""
    from .importer import _get_connection
    merged = {}
    for p in plan or []:
        key = (str(p.get('docno', '')).strip(), str(p.get('branch', '')).strip())
        if not key[0] or not key[1]:
            raise RepriceError('كل إيصال يحتاج رقم الإيصال والفرع.')
        prices = {str(k).strip(): str(v).strip() for k, v in (p.get('prices') or {}).items()
                  if str(k).strip()}
        if not prices:
            raise RepriceError(f'لا يوجد سعر للإيصال #{key[0]}.')
        merged.setdefault(key, {}).update(prices)
    if not merged:
        raise RepriceError('لا توجد إيصالات فى الخطة.')

    claim_px, catalog, numbers = _reference_prices(claim, list(merged))
    rx_meta = {(str(d), str(b)): (n, dt, q) for d, b, n, dt, q in claim.prescriptions.values_list(
        'softech_docnumber', 'softech_branchcode', 'patient_name', 'softech_docdate', 'sequence')}
    names = {}
    for d, b, code, nm in claim.prescriptions.values_list(
            'softech_docnumber', 'softech_branchcode', 'lines__softech_itemcode', 'lines__item_name'):
        if code:
            names[(str(d), str(b), str(code).strip())] = nm or ''
    hq = _get_connection(); hcur = hq.cursor()
    receipts, total = [], Decimal('0')
    already = {'receipts': 0, 'items': 0}
    try:
        for (docno, branch), prices in merged.items():
            name, ddate, seq = rx_meta.get((docno, branch), ('', None, None))
            entry = {'docno': docno, 'branch': branch, 'patient': name or '', 'sequence': seq,
                     'docdate': ddate.isoformat() if ddate else None,
                     'prices': prices, 'items': [], 'issues': [], 'net_delta': '0',
                     'old_docvalue': None, 'new_docvalue': None}
            try:
                lines, header = _read_receipt(hcur, docno, branch, doccode)
                if not lines or not header:
                    raise RepriceError(f'الإيصال #{docno} فرع {branch} غير موجود فى سوفتك.')
                softech = {}
                for ln in lines:
                    softech.setdefault(str(ln['itemcode']).strip(), _d(ln['itemsaleprice']))
                if skip_matching:
                    same = [c for c, v in prices.items()
                            if c in softech and guard._dec(v) is not None and r2(softech[c]) == r2(guard._dec(v))]
                    already['items'] += len(same)
                    prices = {c: v for c, v in prices.items() if c not in same}
                    if not prices:
                        already['receipts'] += 1
                        continue
                    entry['prices'] = prices
                parsed = {k: guard._dec(v) for k, v in prices.items()}
                delta = Decimal('0')
                if all(v is not None and v > 0 for v in parsed.values()):
                    try:
                        _nl, h, _ = _compute(lines, header, {k: v for k, v in parsed.items()
                                                              if k in softech})
                        delta = r2(h['docvalue']) - r2(_d(header['docvalue']))
                        entry['new_docvalue'] = str(r2(h['docvalue']))
                    except RepriceError as e:
                        entry['issues'].append({'level': 'block', 'code': 'engine',
                                                'message': str(e), 'itemcode': None})
                entry['old_docvalue'] = str(r2(_d(header['docvalue'])))
                entry['net_delta'] = str(delta)
                total += delta
                entry['issues'] += guard.check_receipt(
                    docno=docno, new_prices=prices, softech_prices=softech,
                    claim_prices=claim_px.get((docno, branch), {}), catalog_prices=catalog,
                    net_delta=delta, known_numbers=numbers)
                entry['issues'] += preview_state_issues(hcur, docno, branch, doccode, header)
                for code, price in prices.items():
                    cp = claim_px.get((docno, branch), {}).get(code)
                    entry['items'].append({
                        'itemcode': code, 'item_name': names.get((docno, branch, code), ''),
                        'softech_price': str(softech[code]) if code in softech else None,
                        'new_price': price,
                        'claim_price': str(cp) if cp is not None else None,
                        'catalog_price': str(catalog[code]) if code in catalog else None,
                    })
            except RepriceError as e:
                entry['issues'].append({'level': 'block', 'code': 'read', 'message': str(e), 'itemcode': None})
            except Exception as e:
                entry['issues'].append({'level': 'block', 'code': 'read',
                                        'message': f'تعذّرت قراءة الإيصال من سوفتك: {str(e)[:100]}',
                                        'itemcode': None})
            entry.update(guard.summarize(entry['issues']))
            receipts.append(entry)
    finally:
        hcur.close(); hq.close()

    receipts.sort(key=lambda r: (r['sequence'] or 0, r['branch'], r['docno']))   # م order
    plan_issues = guard.check_plan_total(total)
    summ = guard.summarize(plan_issues + [i for r in receipts for i in r['issues']])
    return SoftechWritePlan.objects.create(
        claim=claim, source=source,
        plan=[{'docno': r['docno'], 'branch': r['branch'], 'prices': r['prices']} for r in receipts],
        preview={'receipts': receipts, 'plan_issues': plan_issues,
                 'user_id': getattr(user, 'pk', None),
                 'already_in_softech': already, 'info': info or {}},
        blocked=summ['blocked'], needs_reason=summ['needs_reason'],
        receipt_count=len(receipts), net_delta=r2(total),
        created_by=getattr(user, 'staff_profile', None) if user else None)


def plan_payload(plan):
    age = (timezone.now() - plan.created_at).total_seconds()
    return {
        'id': plan.pk, 'status': plan.status, 'source': plan.source,
        'receipt_count': plan.receipt_count, 'net_delta': str(plan.net_delta),
        'blocked': plan.blocked, 'needs_reason': plan.needs_reason, 'reason': plan.reason,
        'reason_min_chars': guard.REASON_MIN_CHARS,
        'expires_in': max(0, guard.PREVIEW_TTL_SECONDS - int(age)),
        'write_enabled': write_enabled(),
        'created_at': plan.created_at.isoformat(),
        **plan.preview,
        'runs': [{'id': r.pk, 'docno': r.docnumber, 'branch': r.branchcode, 'status': r.status,
                  'net_delta': str(r.net_delta), 'error': r.error}
                 for r in plan.runs.all().order_by('id')],
    }


# A flaky branch VPN link drops the connection mid-write (JZ0C0 "Connection is
# already closed" / SybConnectionDeadException).  That failure is SAFE — the
# transaction rolls back, both nodes stay unchanged (verified) — so a single
# fresh-connection retry is a legitimate way to ride out the flap.
_TRANSIENT = ('JZ0C0', 'ConnectionDead', 'Connection is already closed',
              'JZ006', 'IOException', 'socket', 'timed out', 'timeout')


def _is_transient(msg):
    # N4: a refusal (gate or global read-only) is never a flaky link - never retried
    from config.sybase import SoftechAccessDenied, SoftechReadOnlyError
    if isinstance(msg, (SoftechAccessDenied, SoftechReadOnlyError)):
        return False
    return any(t.lower() in str(msg).lower() for t in _TRANSIENT)


def apply_plan(plan, user=None, confirm_count=None, reason=''):
    """GATED: write a previewed plan.  Refuses unless the plan is fresh, unblocked,
    previewed by this user, the typed count equals its receipts, and a reason is given
    when it carries warnings.  previewed → applying is one atomic UPDATE, so a double
    submit cannot write twice.  Each receipt is its own revertible run."""
    if not write_enabled():
        raise RepriceError('الكتابة إلى سوفتك معطّلة.')
    claim = plan.claim
    if claim.status != InsuranceClaim.STATUS_DRAFT:
        raise RepriceError('المطالبة ليست مسودة — تعديل سوفتك محظور.')
    if plan.status != SoftechWritePlan.STATUS_PREVIEWED:
        raise RepriceError('هذه المعاينة طُبِّقت أو أُلغيت — أعد المعاينة.')
    if (timezone.now() - plan.created_at).total_seconds() > guard.PREVIEW_TTL_SECONDS:
        raise RepriceError('انتهت صلاحية المعاينة (10 دقائق) — أعد المعاينة.')
    staff = getattr(user, 'staff_profile', None) if user else None
    if plan.preview.get('user_id') != getattr(user, 'pk', None):
        raise RepriceError('المعاينة أُعدّت بواسطة مستخدم آخر — أعد المعاينة بنفسك.')
    if plan.blocked:
        raise RepriceError('الخطة بها أخطاء مانعة — صحّحها وأعد المعاينة.')
    try:
        typed = int(str(confirm_count).strip())
    except (TypeError, ValueError):
        typed = None
    if typed != plan.receipt_count:
        raise RepriceError(f'اكتب عدد الإيصالات ({plan.receipt_count}) للتأكيد.')
    if plan.needs_reason and not guard.reason_ok(reason):
        raise RepriceError(f'اكتب سبب التجاوز ({guard.REASON_MIN_CHARS} أحرف على الأقل).')

    flipped = SoftechWritePlan.objects.filter(pk=plan.pk, status=SoftechWritePlan.STATUS_PREVIEWED) \
        .update(status=SoftechWritePlan.STATUS_APPLYING, reason=(reason or '').strip())
    if not flipped:
        raise RepriceError('هذه المعاينة قيد التطبيق أو طُبِّقت بالفعل.')
    plan.refresh_from_db()

    expected = {(r['docno'], r['branch']): r.get('old_docvalue') for r in plan.preview.get('receipts', [])}
    results = []
    for item in plan.plan:
        docno, branch, prices = item['docno'], item['branch'], item['prices']
        kw = dict(user=user, confirm=True, plan=plan, reason=reason,
                  expected_docvalue=expected.get((docno, branch)))
        try:
            try:
                res = apply_reprice(claim, docno, branch, prices, **kw)
            except Exception as first:
                if not _is_transient(first):
                    raise
                res = apply_reprice(claim, docno, branch, prices, **kw)
            results.append({'docno': docno, 'branch': branch, 'ok': True,
                            'run_id': res['run_id'], 'net_delta': res['net_delta']})
        except Exception as e:
            err = str(e)[:300]
            # apply_reprice logs failures after its run row exists; log the earlier ones
            if not SoftechRepriceRun.objects.filter(plan=plan, docnumber=str(docno),
                                                    branchcode=str(branch)).exists():
                SoftechRepriceRun.objects.create(
                    claim=claim, docnumber=str(docno), branchcode=str(branch),
                    new_prices={k: str(v) for k, v in prices.items()}, nodes=['HQ', str(branch)],
                    applied_by=staff, status=SoftechRepriceRun.STATUS_FAILED, error=err,
                    plan=plan, reason=(reason or '').strip())
            results.append({'docno': docno, 'branch': branch, 'ok': False, 'error': err})
    plan.status = SoftechWritePlan.STATUS_APPLIED
    plan.applied_at = timezone.now()
    plan.save(update_fields=['status', 'applied_at'])
    return {'plan_id': plan.pk, 'applied': sum(1 for r in results if r['ok']),
            'failed': sum(1 for r in results if not r['ok']), 'results': results}


def revert_plan(plan, user=None):
    """Undo every still-applied run of a plan (each under its own run lock)."""
    if not write_enabled():
        raise RepriceError('الكتابة إلى سوفتك معطّلة.')
    out = []
    for run in plan.runs.filter(status=SoftechRepriceRun.STATUS_APPLIED).order_by('id'):
        try:
            revert_run(run, user=user)
            out.append({'run_id': run.pk, 'docno': run.docnumber, 'ok': True})
        except Exception as e:
            from core.errors import redact
            out.append({'run_id': run.pk, 'docno': run.docnumber, 'ok': False, 'error': redact(str(e))[:200]})
    if not plan.runs.filter(status=SoftechRepriceRun.STATUS_APPLIED).exists():
        plan.status = SoftechWritePlan.STATUS_REVERTED
        plan.save(update_fields=['status'])
    return {'plan_id': plan.pk, 'reverted': sum(1 for r in out if r['ok']),
            'failed': sum(1 for r in out if not r['ok']), 'results': out}
