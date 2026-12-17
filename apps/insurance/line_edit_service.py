"""
apps/insurance/line_edit_service.py

SOFTECH insurance-receipt LINE edit (replace / omit / add) — READ-ONLY compute core.

Pure over line/header dicts shaped like `reprice_service._read_receipt` output.  No
SOFTECH writes, no DB models here.  Money math reuses `reprice.recompute_line`; the
header is re-footed INCREMENTALLY (old value + summed line deltas), never as an
absolute sum, exactly like `reprice_service._compute`, and quirk lines
(`transprice_total != transprice*transqty`, i.e. partial-pack / bonus) are refused.
"""

# Bandit B608 (hardcoded SQL) findings in this module are reviewed entries in
# apps/tests/security/bandit-baseline.json, not inline nosec: every SQL string here
# interpolates only fixed constants (SOFTECHDB9 table names, the _RECEIPT where-clause,
# the _LINE_WRITE_COLS list, "?" placeholder runs) or _IDENT-validated SOFTECH column
# names; every value is a bound parameter.
import re as _re
import zlib as _zlib
from collections import Counter
from datetime import date as _date, datetime as _datetime
from decimal import Decimal
import logging

from django.utils import timezone

from .reprice import recompute_line, _d, r2
from .models import SoftechLineEditRun, SoftechWritePlan
from .reprice_service import (RepriceError, _hq_conn, _open_branch, _read_receipt,
                              _reference_prices, write_enabled, _ddp, _refuse_open_date_edit,
                              preview_state_issues, party_sync_enabled)
from . import softech_guard as guard
from . import receipt_guards as rg

_DOCCODE = '115'
logger = logging.getLogger(__name__)

_AMBIGUOUS = 'الصنف {code} مكرَّر ببنود غير قابلة للتمييز فى هذا الإيصال — عدّله يدوياً.'


def read_item_master(cur, itemcode) -> dict:
    """READ-ONLY, parameterized: the item-master columns an added/replaced line needs.
    Returns {name, packing, vat_rate, cost}; raises RepriceError when the item is unknown."""
    cur.execute("SELECT itemname, packqty, itemsalestaxp, itemcostprice "
                "FROM SOFTECHDB9.dbo.items WHERE itemcode = ?", [str(itemcode).strip()])
    r = cur.fetchone()
    if not r:
        raise RepriceError(f'الصنف {itemcode} غير موجود فى سوفتك.')
    name = r[0].strip() if isinstance(r[0], str) else r[0]
    return {'name': name, 'packing': _d(r[1], '1'), 'vat_rate': _d(r[2]), 'cost': _d(r[3])}


def _key(ln):
    return (str(ln['itemcode']).strip(), int(_d(ln.get('dblitemflag'))))


def _is_quirk(ln):
    return r2(_d(ln['transprice']) * _d(ln['transqty'])) != r2(_d(ln['transprice_total']))


def _contrib(ln):
    """(gross, net, vat) a line contributes to the header."""
    q = _d(ln['transqty'])
    return (_d(ln['itemsaleprice']) * q, _d(ln['transprice_total']),
            _d(ln['itemsalestax']) * q)


def _master(item_master, code):
    m = (item_master or {}).get(code)
    if m is None:
        raise RepriceError(f'بيانات الصنف {code} غير متاحة.')
    return m


def _fresh_flag(lines, code):
    flags = [int(_d(l.get('dblitemflag'))) for l in lines if str(l['itemcode']).strip() == code]
    return (max(flags) + 1) if flags else 1


def _bonus_for(price, packing, had_bonus):
    """Per-strip receipt price (SOFTECH keeps itemsaleprice/packing) for pack-split items."""
    if had_bonus and _d(packing) > 1:
        return r2(_d(price) / _d(packing))
    return Decimal('0')


def compute_line_edit(lines, header, ops, item_master):
    """
    Apply replace / omit / add ops to a receipt.
    ops: {'op':'replace','from':code,['dblitemflag':n],'to':code,'qty':q,'price':p}
         {'op':'omit','itemcode':code,'dblitemflag':n}
         {'op':'add','itemcode':code,'qty':q,'price':p}
    `replace` with from == to is a qty/price change.
    Returns (new_lines, header_new{docvalue1,docvalue,docvalue3}, diffs, net_delta).
    """
    working = [dict(l) for l in lines]           # never mutate the caller's rows
    template = next((l for l in working if not _is_quirk(l)), None)
    d_gross = d_net = d_vat = Decimal('0')
    diffs = []

    def locate(code, flag):
        code = str(code).strip()
        cands = [l for l in working if str(l['itemcode']).strip() == code
                 and (flag is None or int(_d(l.get('dblitemflag'))) == int(flag))]
        if not cands:
            raise RepriceError(f'الصنف {code} غير موجود فى الإيصال.')
        counts = Counter(_key(l) for l in working)     # against the CURRENT line set
        if len(cands) > 1 or counts[_key(cands[0])] > 1:
            raise RepriceError(_AMBIGUOUS.format(code=code))
        ln = cands[0]
        if _is_quirk(ln):
            raise RepriceError(f'الصنف {code} بند عبوة جزئية/بونص (إجمالى غير قياسى) — '
                               'لا يمكن تعديله بأمان.')
        return ln

    for op in ops:
        kind = op.get('op')
        if kind == 'omit':
            ln = locate(op['itemcode'], op.get('dblitemflag'))
            g, n, v = _contrib(ln)
            d_gross -= g; d_net -= n; d_vat -= v
            working.remove(ln)
            diffs.append({'op': 'omit', 'itemcode': str(ln['itemcode']).strip(),
                          'qty': str(_d(ln['transqty'])), 'net_delta': str(-n)})
        elif kind == 'replace':
            old = locate(op['from'], op.get('dblitemflag'))
            old_code = str(old['itemcode']).strip()
            to = str(op['to']).strip()
            same = (to == old_code)
            m = ((item_master or {}).get(to) or {}) if same else _master(item_master, to)
            qty, price = _d(op['qty']), _d(op['price'])
            vat = _d(m['vat_rate']) if 'vat_rate' in m else _d(old['additionaldiscp'])
            rc = recompute_line(new_price=price, transqty=qty,
                                custdiscp=old['custdiscp'], vat_rate=vat)
            new = dict(old); new.update(rc)
            new['itemcode'] = to
            if 'cost' in m:
                new['newcostprice'] = _d(m['cost'])
            if same:
                ob, oprice = _d(old.get('bonusqty')), _d(old['itemsaleprice'])
                new['bonusqty'] = r2(ob * price / oprice) if ob > 0 and oprice > 0 else ob
            else:
                new['bonusqty'] = _bonus_for(price, m.get('packing', 1),
                                             _d(old.get('bonusqty')) > 0)
                # INS-10: the line keeps its own dblitemflag — pos_negsales links a line by
                # (receipt, osdblitemflag) only, so a new flag would orphan the link.  A clash with
                # another line of the new item is refused, never renumbered.
                others = [l for l in working if l is not old]
                if any(_key(l) == (to, int(_d(old.get('dblitemflag')))) for l in others):
                    raise RepriceError(f'الصنف {to} موجود بالفعل فى الإيصال برقم البند نفسه '
                                       f'({int(_d(old.get("dblitemflag")))}) — لا يمكن الاستبدال.')
            if 'name' in m:
                new['itemname'] = m['name']
            if 'packing' in m:
                new['packing'] = m['packing']
            og, on, ov = _contrib(old)
            ng, nn, nv = _contrib(new)
            d_gross += ng - og; d_net += nn - on; d_vat += nv - ov
            working[working.index(old)] = new
            diffs.append({'op': 'replace', 'from': old_code, 'to': to,
                          'old_qty': str(_d(old['transqty'])), 'qty': str(qty),
                          'old_price': str(_d(old['itemsaleprice'])), 'price': str(r2(price)),
                          'net_delta': str(nn - on)})
        elif kind == 'add':
            code = str(op['itemcode']).strip()
            m = _master(item_master, code)
            if template is None:
                raise RepriceError('لا يوجد بند مرجعى سليم فى الإيصال لبناء بند جديد منه.')
            qty, price = _d(op['qty']), _d(op['price'])
            rc = recompute_line(new_price=price, transqty=qty,
                                custdiscp=template['custdiscp'], vat_rate=m['vat_rate'])
            new = dict(template); new.update(rc)
            new.pop('_src', None)       # apply's origin tag: an added line has no source row
            new.update({'itemcode': code, 'newcostprice': _d(m['cost']),
                        'bonusqty': Decimal('0'),
                        'dblitemflag': _fresh_flag(working, code),
                        'itemname': m.get('name'), 'packing': m.get('packing')})
            g, n, v = _contrib(new)
            d_gross += g; d_net += n; d_vat += v
            working.append(new)
            diffs.append({'op': 'add', 'itemcode': code, 'qty': str(qty),
                          'price': str(r2(price)), 'net_delta': str(n)})
        else:
            raise RepriceError(f'عملية غير معروفة: {kind}')

    h = {'docvalue1': r2(_d(header['docvalue1']) + d_gross),
         'docvalue': r2(_d(header['docvalue']) + d_net),
         'docvalue3': r2(_d(header['docvalue3']) + d_vat)}
    return working, h, diffs, r2(d_net)


# ── preview (READ-ONLY on SOFTECH) → stored SoftechWritePlan ──────────────────

def _op_code(op):
    """The item an add/replace op introduces (`to` for replace, `itemcode` for add)."""
    return str(op.get('to' if op.get('op') == 'replace' else 'itemcode', '')).strip()


# Audit INS-1 (docs/softech-recovery/2026-12-16-SOFTECH-LOGIC-AUDIT.md): SOFTECH's tr_stktrans is
# FOR INSERT and posts every inserted stktrans row as a sale (stkbal, stkbalexpiry, and on a branch
# node the r3stktrans replication queue).  "add" needs an INSERT, and undoing an "omit" (a DELETE,
# no trigger) needs an INSERT, so both would move real stock.  Owner decision 2026-12-16: both are
# refused; replace and qty/price changes are UPDATE-only and stay allowed.
_BLOCKED_OPS = frozenset({'add', 'omit'})
_BLOCKED_OP_MSG = {
    'add': 'إضافة بند متوقفة: سوفتك يسجّل أى بند جديد كبيع ويخصمه من المخزون. استخدم الاستبدال أو تعديل الكمية/السعر.',
    'omit': 'حذف بند متوقف: استرجاعه يحتاج إعادة إدخال البند، وسوفتك يسجّله كبيع جديد ويخصمه من المخزون.',
}


def _structural_issues(lines, ops, unknown):
    """Deterministic structural guards: refuse edits that can never be a valid receipt.
    `unknown` = item codes the SOFTECH item master does not have."""
    issues = []
    keys = Counter(_key(l) for l in lines)
    # two ops targeting one item code would overwrite each other in the receipt guard
    # (new_prices is keyed by code) while compute_line_edit applies both: refuse it.
    for code, n in Counter(_op_code(op) for op in ops
                           if op.get('op') in ('add', 'replace')).items():
        if code and n > 1:
            issues.append(guard._issue('block', 'duplicate_target',
                                       f'الصنف {code} مستهدف أكثر من مرة فى نفس التعديل — اجمع التعديلات فى بند واحد.', code))
    live = len(lines)
    for op in ops:
        kind = op.get('op')
        if kind not in ('add', 'replace', 'omit'):
            issues.append(guard._issue('block', 'unknown_op', f'عملية غير معروفة: {kind}'))
            continue
        if kind in _BLOCKED_OPS:
            issues.append(guard._issue('block', 'op_posts_stock', _BLOCKED_OP_MSG[kind],
                                       _op_code(op) if kind == 'add' else str(op.get('itemcode', '')).strip()))
            continue
        if kind in ('add', 'replace'):
            code = _op_code(op)
            qty, price = guard._dec(op.get('qty')), guard._dec(op.get('price'))
            if qty is None or qty <= 0:
                issues.append(guard._issue('block', 'qty_not_positive',
                                           f'الكمية «{op.get("qty")}» للصنف {code} يجب أن تكون أكبر من صفر.', code))
            if price is None or price <= 0:
                issues.append(guard._issue('block', 'price_not_positive',
                                           f'السعر «{op.get("price")}» للصنف {code} يجب أن يكون أكبر من صفر.', code))
            if code in unknown:
                issues.append(guard._issue('block', 'unknown_item',
                                           f'الصنف {code} غير موجود فى سوفتك.', code))
            if kind == 'replace' and code and code != str(op.get('from', '')).strip():
                # INS-10: stktrans.newqty is the OLD item's running balance after this sale
                # (tr_stktrans); SOFTECH's rule for the new item is not recoverable, so it stays
                issues.append(guard._issue(
                    'warn', 'newqty_stale',
                    f'استبدال الصنف {str(op.get("from", "")).strip()} بـ {code}: رصيد ما بعد الحركة '
                    '(newqty) على البند يبقى رصيد الصنف القديم، وتقرير رصيد المخزن بتاريخ قد يختلف.', code))
        if kind == 'add':
            live += 1
            continue
        if kind == 'omit' and live <= 1:
            issues.append(guard._issue('block', 'omit_last',
                                       'لا يمكن حذف آخر بند فى الإيصال — يجب أن يبقى بند واحد على الأقل.'))
        if kind == 'omit':
            live -= 1
        # omit / replace must address exactly one line by (itemcode, dblitemflag)
        code = str(op.get('itemcode' if kind == 'omit' else 'from', '')).strip()
        flag = op.get('dblitemflag')
        cands = [l for l in lines if str(l['itemcode']).strip() == code
                 and (flag is None or int(_d(l.get('dblitemflag'))) == int(_d(flag)))]
        if not cands:
            issues.append(guard._issue('block', 'not_on_receipt',
                                       f'الصنف {code} غير موجود فى الإيصال.', code))
        elif len(cands) > 1 or keys[_key(cands[0])] > 1:
            issues.append(guard._issue('block', 'ambiguous_line', _AMBIGUOUS.format(code=code), code))
    return issues


def _replaced_flags(lines, ops):
    """dblitemflags of the lines the replace ops target (pos_negsales link check, INS-10)."""
    out = set()
    for op in ops:
        if op.get('op') != 'replace':
            continue
        code, flag = str(op.get('from', '')).strip(), op.get('dblitemflag')
        for l in lines:
            if str(l['itemcode']).strip() == code and (flag is None or _key(l)[1] == int(_d(flag))):
                out.add(_key(l)[1])
    return out


def preview_line_plan(claim, docno, branch, ops, user=None, doccode=_DOCCODE):
    """READ-ONLY on SOFTECH: read the receipt, compute the line edit in memory, run the
    structural and receipt guards, and store the result as a SoftechWritePlan
    (source='lineedit') that a later apply may use once.  No writes, no run rows."""
    docno, branch = str(docno).strip(), str(branch).strip()
    if not docno or not branch:
        raise RepriceError('أدخل رقم الإيصال والفرع.')
    ops = [dict(op) for op in (ops or [])]
    if not ops:
        raise RepriceError('لا توجد تعديلات فى البنود.')

    hq = _hq_conn(charset='cp1256'); cur = None
    try:
        cur = hq.cursor()
        lines, header = _read_receipt(cur, docno, branch, doccode)
        if not lines or not header:
            raise RepriceError(f'الإيصال #{docno} فرع {branch} غير موجود فى HQ.')
        # a same-code replace (qty/price change) needs no master: the engine keeps the line's
        # own name/packing/VAT (compute_line_edit), so only add ops and code-changing replaces look up
        need = {_op_code(op) for op in ops if op.get('op') == 'add'}
        need |= {_op_code(op) for op in ops if op.get('op') == 'replace'
                 and str(op.get('from', '')).strip() != _op_code(op)}
        item_master, unknown = {}, set()
        for code in sorted(need - {''}):
            try:
                item_master[code] = read_item_master(cur, code)
            except RepriceError:
                unknown.add(code)
        flags = _replaced_flags(lines, ops)
        state_issues = preview_state_issues(
            cur, docno, branch, doccode, header,
            more_blocks=lambda st: rg.negsales_issues(st, flags, docno))
    finally:
        if cur is not None:
            cur.close()
        hq.close()

    issues = _structural_issues(lines, ops, unknown) + state_issues
    diffs, net, new_docvalue = [], Decimal('0'), None
    if not any(i['level'] == 'block' for i in issues):
        try:
            _nl, h, diffs, net = compute_line_edit(lines, header, ops, item_master)
            new_docvalue = str(r2(h['docvalue']))
        except RepriceError as e:
            issues.append(guard._issue('block', 'engine', _safe(e, 300)))

    # receipt guard: prices typed for add/replace targets, referenced against SOFTECH's
    # price for the line being replaced (a new item has no SOFTECH line, so it is
    # self-referenced and only the claim/catalog/number checks apply to it)
    softech = {}
    for ln in lines:
        softech.setdefault(str(ln['itemcode']).strip(), _d(ln['itemsaleprice']))
    ref, new_prices = dict(softech), {}
    for op in ops:
        if op.get('op') not in ('add', 'replace'):
            continue
        code, price = _op_code(op), guard._dec(op.get('price'))
        if not code or price is None or price <= 0:
            continue                      # already refused by the structural guards
        new_prices[code] = str(price)
        if code not in ref:
            if op.get('op') == 'replace':
                ref[code] = softech.get(str(op.get('from', '')).strip(), price)
            else:
                ref[code] = price
    claim_px, catalog, numbers = _reference_prices(claim, [(docno, branch)])
    issues += guard.check_receipt(
        docno=docno, new_prices=new_prices, softech_prices=ref,
        claim_prices=claim_px.get((docno, branch), {}), catalog_prices=catalog,
        net_delta=net, known_numbers=numbers)
    issues += guard.check_plan_total(net)

    open_run = SoftechLineEditRun.objects.filter(
        docnumber=docno, branchcode=branch, doccode=doccode,
        status=SoftechLineEditRun.STATUS_APPLIED).first()
    if open_run:
        issues.append(guard._issue('block', 'line_open',
                                   f'بنود هذا الإيصال مُعدَّلة بالفعل (العملية #{open_run.pk}) — استرجعها أولاً.'))

    from .models import SoftechDateEditRun, SoftechRepriceRun
    rcpt = {'docnumber': docno, 'branchcode': branch, 'doccode': doccode}
    older = ([f'تعديل سعر #{r}' for r in SoftechRepriceRun.objects.filter(
                 status=SoftechRepriceRun.STATUS_APPLIED, **rcpt).values_list('pk', flat=True)]
             + [f'تعديل تاريخ #{r}' for r in SoftechDateEditRun.objects.filter(
                 status=SoftechDateEditRun.STATUS_APPLIED, **rcpt).values_list('pk', flat=True)])
    if older:
        issues.append(guard._issue(
            'warn', 'older_edit_open',
            f'على هذا الإيصال تعديلات سابقة مُطبَّقة ({"، ".join(older)}) — لن يمكن استرجاعها '
            'حتى يُسترجع تعديل البنود هذا أولاً.'))

    summ = guard.summarize(issues)
    return SoftechWritePlan.objects.create(
        claim=claim, source='lineedit',
        plan=[{'docno': docno, 'branch': branch, 'ops': ops}],
        preview={'docno': docno, 'branch': branch, 'doccode': doccode, 'diff': diffs,
                 'net_delta': str(r2(net)),
                 'current_docvalue': str(r2(_d(header['docvalue']))),
                 'new_docvalue': new_docvalue, 'issues': issues,
                 'user_id': getattr(user, 'pk', None)},
        blocked=summ['blocked'], needs_reason=summ['needs_reason'], receipt_count=1,
        net_delta=r2(net),
        created_by=getattr(user, 'staff_profile', None) if user else None)


def list_line_edit_receipt_lines(docno, branch, doccode=_DOCCODE):
    """READ-ONLY on SOFTECH: the receipt's lines for the line-edit picker, from the same
    reader the preview uses, so each line carries its dblitemflag (duplicate-item receipts
    address one physical line).  The re-price endpoint's reader is left untouched."""
    docno, branch = str(docno).strip(), str(branch).strip()
    hq = _hq_conn(charset='cp1256'); cur = None
    try:
        cur = hq.cursor()
        lines, _header = _read_receipt(cur, docno, branch, doccode)
        codes = sorted({str(l['itemcode']).strip() for l in lines})
        names = {}
        if codes:
            cur.execute("SELECT itemcode, itemname FROM SOFTECHDB9.dbo.items WHERE itemcode IN ("
                        + ",".join("?" * len(codes)) + ")", codes)
            names = {str(c).strip(): n for c, n in cur.fetchall()}
    finally:
        if cur is not None:
            cur.close()
        hq.close()
    return [{'itemcode': str(l['itemcode']).strip(),
             'dblitemflag': int(_d(l.get('dblitemflag'))),
             'item_name': str(names.get(str(l['itemcode']).strip()) or '').strip(),
             'qty': str(_d(l['transqty'])),
             'itemsaleprice': str(_d(l['itemsaleprice'])),
             'transprice_total': str(_d(l['transprice_total']))} for l in lines]


def line_plan_payload(plan):
    age = (timezone.now() - plan.created_at).total_seconds()
    item = plan.plan[0]
    return {'id': plan.pk, 'status': plan.status, 'blocked': plan.blocked,
            'needs_reason': plan.needs_reason, 'reason_min_chars': guard.REASON_MIN_CHARS,
            'expires_in': max(0, guard.PREVIEW_TTL_SECONDS - int(age)),
            'write_enabled': write_enabled(), **plan.preview,
            'docno': item['docno'], 'branch': item['branch'], 'ops': item['ops']}


# ── GATED apply (SOFTECH write, HQ + branch, full before-image) ───────────────
#
# Writes ONLY: stktrans (the receipt's lines), stktransm (docvalue/docvalue1/docvalue3),
# branchesales.paymentvalue, motalba payable/grand-total (HQ).  Never stkbal / stkbalexpiry, and
# personnewbal is NOT touched (owner decision 2026-12-02 after the dry-run: SOFTECH's balance
# formula is unconfirmed - the reprint's totals don't depend on it; revert only checks it for drift).  Gated by INSURANCE_SOFTECH_LINE_EDIT_ENABLED, NOT the re-price flag.

LOCK_LINE_EDIT = 7_301_009      # pg advisory lock (x 1e6 + receipt no.): one line apply/revert per receipt
_LOCK_LINE_EDIT = LOCK_LINE_EDIT
_LINE_FLAG = 'INSURANCE_SOFTECH_LINE_EDIT_ENABLED'

# The EXACT stktrans columns the writer sets on a replaced line and on an added line (after the
# template copy).  Kept in one list so the office dry-run can review every column written.
_LINE_WRITE_COLS = ('itemcode', 'dblitemflag', 'transqty', 'itemsaleprice', 'itemsaleprice_tax',
                    'itemsalestax', 'transprice', 'transprice_total', 'additionaldiscp',
                    'newcostprice', 'bonusqty')
_HDR_WRITE_COLS = ('docvalue1', 'docvalue', 'docvalue3')
# UNVERIFIED (spec §8): stktrans may carry its own item-name / barcode / packing columns.  Their
# real names are not confirmed on the office box, so NOTHING is written to them (an added line
# keeps the template's values in such columns, a replaced line keeps the old item's).  Fill this
# tuple only after the dry-run confirms the names.
_UNVERIFIED_STKTRANS_ITEM_COLS = ()
# An added line is first copied server-side from the template sibling (INSERT ... SELECT, so no
# datetime is ever bound through jConnect) under a temporary dblitemflag (999, 998, ... one per
# added line) BEFORE any delete (so an omitted template can still be copied), then re-keyed by an
# ordinary UPDATE after the deletes/updates.  Refused if any live line already uses one of them.
_STAGING_FLAG = 999
# INS-9: the receipt key carries docdate (stktransm PK branch+doccode+docnumber+docdate); params
# are [docno, branch, doccode, docdate_param].  motalba's own PK has no docdate (_RECEIPT_NODATE).
_RECEIPT = "docnumber=CONVERT(numeric(6),?) AND branchcode=? AND doccode=? AND docdate=CONVERT(datetime,?)"   # == rg.RECEIPT_WHERE (literal for the SQL guard)
_RECEIPT_NODATE = "docnumber=CONVERT(numeric(6),?) AND branchcode=? AND doccode=?"
_COST_FLAG = 'INSURANCE_COST_REFOOT_ENABLED'
_IDENT = _re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
_SPLIT_FIELD = {'local': 'local_before', 'imported': 'imported_before', 'tarsia': 'tarsia_before'}


def line_write_enabled() -> bool:
    from config.writers import writer_allowed
    return writer_allowed(_LINE_FLAG)


def cost_refoot_enabled() -> bool:
    """INS-5: re-foot stktransm.docvalue2 with the replaced lines' cost — its own switch."""
    from config.writers import writer_allowed
    return writer_allowed(_COST_FLAG)


def _line_lock(docno):
    from apps.vouchers.coupon_dashboard import pg_lock
    s = str(docno).strip()
    n = int(s) if s.isdigit() and len(s) <= 6 else _zlib.crc32(s.encode()) % 1_000_000
    return pg_lock(LOCK_LINE_EDIT * 1_000_000 + n)


def _enc(v):
    """JSON-safe, type-tagged value for the before-image (Task 6 decodes it for a verbatim restore)."""
    if isinstance(v, Decimal):
        return {'$d': str(v)}
    if isinstance(v, _datetime):
        return {'$dt': v.isoformat()}
    if isinstance(v, _date):
        return {'$date': v.isoformat()}
    if isinstance(v, (bytes, bytearray)):
        return {'$b': bytes(v).hex()}
    return v


def _snapshot_node(cur, docno, branch, doccode, docdate_p):
    """Every stktrans line (ALL columns, verbatim) + header money fields + personnewbal +
    branchesales rows of ONE node.  Returns (raw, encoded)."""
    p = [docno, branch, doccode, docdate_p]
    cur.execute(f"SELECT * FROM SOFTECHDB9.dbo.stktrans WHERE {_RECEIPT}", p)
    cols = [d[0] for d in cur.description]
    rows = [list(r) for r in cur.fetchall()]
    hcols = ('docvalue', 'docvalue1', 'docvalue2', 'docvalue3', 'personnewbal')
    cur.execute("SELECT docvalue, docvalue1, docvalue2, docvalue3, personnewbal "
                f"FROM SOFTECHDB9.dbo.stktransm WHERE {_RECEIPT}", p)
    h = cur.fetchone()
    header = dict(zip(hcols, h)) if h else None
    cur.execute(f"SELECT paymentvalue FROM SOFTECHDB9.dbo.branchesales WHERE {_RECEIPT}", p)
    sales = [r[0] for r in cur.fetchall()]
    raw = {'cols': cols, 'rows': rows, 'header': header, 'branchesales': sales}
    enc = {'lines': {'cols': cols, 'rows': [[_enc(v) for v in r] for r in rows]},
           'header': {k: _enc(v) for k, v in (header or {}).items()},
           'branchesales': [_enc(v) for v in sales]}
    return raw, enc


# One line key for every write: SOFTECH may store dblitemflag as NULL, which every reader here
# normalises to 0 (_d(None) == 0), so the WHERE must treat NULL as 0 too - a bare
# "dblitemflag=?" bound to 0 would match no row and abort the apply/revert.
_LINE_KEY_WHERE = f"WHERE {_RECEIPT} AND itemcode=? AND isnull(dblitemflag,0)=?"


def _row_keys(snap):
    ci, fi = snap['cols'].index('itemcode'), snap['cols'].index('dblitemflag')
    return [(str(r[ci]).strip(), int(_d(r[fi]))) for r in snap['rows']]


def _read_classif(cur, code):
    """READ-ONLY: (importedorigin, itemstoreclassif) - the classifier inputs, as the importer reads them."""
    cur.execute("SELECT io.importedorigin, i.itemstoreclassif FROM SOFTECHDB9.dbo.items i "
                "LEFT JOIN SOFTECHDB9.dbo.itemsorigin io ON io.itemorigincode = i.itemorigincode "
                "WHERE i.itemcode = ?", [code])
    r = cur.fetchone()

    def s(v):
        return str(v).strip() if v is not None else None
    return (s(r[0]), s(r[1])) if r else (None, None)


def _changed(old, new):
    if str(old['itemcode']).strip() != str(new['itemcode']).strip():
        return True
    return any(_d(old.get(c)) != _d(new.get(c)) for c in _LINE_WRITE_COLS if c != 'itemcode')


def _line_sql_plan(lines, new_lines):
    """From compute_line_edit's output (lines tagged `_src` = index in `lines`):
    (deletes [(code, flag)], updates [((old_code, old_flag), new_line)], inserts [new_line])."""
    seen = {nl['_src'] for nl in new_lines if '_src' in nl}
    deletes = [_key(l) for i, l in enumerate(lines) if i not in seen]
    updates = [(_key(lines[nl['_src']]), nl) for nl in new_lines
               if '_src' in nl and _changed(lines[nl['_src']], nl)]
    inserts = [nl for nl in new_lines if '_src' not in nl]
    return deletes, updates, inserts


def _amount(ln):
    """Public-price line total, exactly as the importer builds the category splits."""
    return (_d(ln['itemsaleprice']) * _d(ln['transqty'])).quantize(Decimal('0.01'))


def _overlay_values(claim, docno, branch, lines, deletes, updates, inserts, category):
    """Our-system overlay (Task 2 ruling R-A): the prescription's stored splits moved by each
    edited line's category delta; net by the Power-Query formula on the claim's rates."""
    from .classifier import powerquery_totals_from_splits
    rx = claim.prescriptions.filter(softech_docnumber=docno, softech_branchcode=branch).first() \
        if claim else None
    if rx is None:
        return {}
    sp = {f: _d(getattr(rx, f)) for f in _SPLIT_FIELD.values()}
    by_key = {_key(l): l for l in lines}
    for k in deletes:                                        # omit: -amount@cat
        old = by_key[k]
        sp[_SPLIT_FIELD[category(old['itemcode'])]] -= _amount(old)
    for k, nl in updates:                                    # replace: -old@old_cat +new@new_cat
        old = by_key[k]
        sp[_SPLIT_FIELD[category(old['itemcode'])]] -= _amount(old)
        sp[_SPLIT_FIELD[category(nl['itemcode'])]] += _amount(nl)
    for nl in inserts:                                       # add: +amount@cat
        sp[_SPLIT_FIELD[category(nl['itemcode'])]] += _amount(nl)
    t = powerquery_totals_from_splits(sp['local_before'], sp['imported_before'], sp['tarsia_before'],
                                      claim.applied_local_disc_pct, claim.applied_imported_disc_pct,
                                      claim.applied_tarsia_disc_pct)
    q = Decimal('0.01')
    vals = {f: str(v.quantize(q)) for f, v in sp.items()}
    vals['net'] = str(_d(t['net_after']).quantize(q))
    return {f'{docno}|{branch}': vals}


def _line_params(nl):
    out = []
    for c in _LINE_WRITE_COLS:
        if c == 'itemcode':
            out.append(str(nl[c]).strip())
        elif c == 'dblitemflag':
            out.append(int(_d(nl[c])))
        else:
            out.append(float(_d(nl.get(c))))
    return out


def _write_line_node(cur, docno, branch, doccode, cols, deletes, updates, inserts, template_key,
                     header_new, personnewbal_new=None, motalba=None, header_old=None, docdate_p=None,
                     tenders=(), party=None, docvalue2_new=None):
    """ALL SOFTECH writes of a line edit on ONE node's open (autocommit-off) cursor.
    personnewbal_new / motalba / party only on HQ.  Every statement must hit exactly one row.
    Audit 2026-12-16: full document key with docdate (INS-9); `tenders` = [(paymentsno, before,
    after)] for the receipt's single payment row (INS-4); `party` = (personcode, Δ) shifts
    personsdata.persondebit in place (INS-2, own switch); `docvalue2_new` re-foots the cost total
    (INS-5, own switch)."""
    p = [docno, branch, doccode, docdate_p]

    def ex(sql, params, one=True):
        cur.execute(sql, params)
        if not one:
            return
        # a driver that cannot report the count (-1/None) is a failure too: the
        # exactly-one-row protection must never silently vanish
        rc = getattr(cur, 'rowcount', None)
        if not isinstance(rc, int) or rc != 1:
            raise RepriceError(f'تعديل البنود أصاب {rc} صفاً بدل صف واحد — أُلغى التطبيق.')

    if inserts or deletes:          # INS-1: an INSERT posts stock; a DELETE can only be undone by one
        raise RepriceError('إضافة/حذف البنود متوقفة (تحرّك المخزون فى سوفتك) — أُلغى التطبيق.')
    if not docdate_p:
        raise RepriceError('تاريخ الإيصال غير معروف — أُلغى التطبيق.')
    key_where = _LINE_KEY_WHERE
    sets = ', '.join(f'{c}=?' for c in _LINE_WRITE_COLS)
    staged = []
    if inserts:                     # add, step 1: copy the template verbatim under a staging flag
        if not all(_IDENT.match(c) for c in cols) or 'dblitemflag' not in cols:
            raise RepriceError('أعمدة stktrans غير متوقعة — أُلغى التطبيق.')
        tcode, tflag = template_key
        for i, nl in enumerate(inserts):
            sflag = _STAGING_FLAG - i
            sel_list = ', '.join(str(sflag) if c == 'dblitemflag' else c for c in cols)
            ex(f"INSERT INTO SOFTECHDB9.dbo.stktrans ({', '.join(cols)}) SELECT {sel_list} "
               f"FROM SOFTECHDB9.dbo.stktrans {key_where}", p + [tcode, tflag])
            staged.append((sflag, nl))
    for code, flag in deletes:                                   # omit
        ex(f"DELETE FROM SOFTECHDB9.dbo.stktrans {key_where}", p + [code, flag])
    for (code, flag), nl in updates:                             # replace / qty-price change
        ex(f"UPDATE SOFTECHDB9.dbo.stktrans SET {sets} {key_where}", _line_params(nl) + p + [code, flag])
    for sflag, nl in staged:        # add, step 2: re-key + price the staged copy
        ex(f"UPDATE SOFTECHDB9.dbo.stktrans SET {sets} {key_where}",
           _line_params(nl) + p + [template_key[0], sflag])
    hsets = [f'{c}=?' for c in _HDR_WRITE_COLS]
    hvals = [float(header_new[c]) for c in _HDR_WRITE_COLS]
    if docvalue2_new is not None:
        hsets.append('docvalue2=?')
        hvals.append(float(docvalue2_new))
    if personnewbal_new is not None:
        hsets.append('personnewbal=?')
        hvals.append(float(personnewbal_new))
    ex(f"UPDATE SOFTECHDB9.dbo.stktransm SET {', '.join(hsets)} WHERE {_RECEIPT}", hvals + p)
    for sno, _before, after in tenders:                          # INS-4: the one payment row, by its PK
        ex(rg.TENDER_WRITE_SQL, rg.tender_write_params(after, branch, sno, docno, doccode, docdate_p))
    if party:                                                    # INS-2: HQ only, +Δ in place
        ex(rg.PARTY_SHIFT_SQL, [float(_d(party[1])), party[0]])
    if motalba:                                                  # motalba lives on HQ only
        for row, (no, req_n, grand_n) in zip(motalba, motalba_new_values(motalba, header_old, header_new)):
            # each row moves by the receipt's change (old + Δ): a genuine co-pay is preserved;
            # compare-and-set on the values read, so a row changed since fails the one-row check
            ex(f"UPDATE SOFTECHDB9.dbo.motalba SET docvaluerequired=?, docvalue_grandtotal=? "
               f"WHERE {_RECEIPT_NODATE} AND motalbano=CONVERT(int,?) AND docvaluerequired=? "
               "AND docvalue_grandtotal=?",
               [float(req_n), float(grand_n)] + p[:3] + [no, float(_d(_dec(row['docvaluerequired']))),
                                                         float(_d(_dec(row['docvalue_grandtotal'])))])


def motalba_new_values(motalba, header_old, header_new):
    """[(motalbano, new docvaluerequired, new docvalue_grandtotal)] — each row = its own old
    value + the receipt's net / gross change (owner 2026-12-02: co-pay preserved)."""
    net_d = r2(_d(header_new['docvalue']) - _d(header_old['docvalue']))
    gross_d = r2(_d(header_new['docvalue1']) - _d(header_old['docvalue1']))
    return [(str(row['motalbano']).strip(), r2(_d(_dec(row['docvaluerequired'])) + net_d),
             r2(_d(_dec(row['docvalue_grandtotal'])) + gross_d)) for row in motalba]


def apply_line_plan(plan, user=None, confirm_text='', reason=''):
    """GATED: apply a previewed line-edit plan once (typed receipt number, reason on warnings,
    atomic previewed->applying flip).  Returns {'run_id', 'net_delta'}."""
    from .models import InsuranceClaim
    if plan.source != 'lineedit':
        raise RepriceError('ليست معاينة تعديل بنود.')
    if not line_write_enabled():
        raise RepriceError(f'الكتابة إلى سوفتك لتعديل البنود معطّلة ({_LINE_FLAG}=False).')
    if plan.claim.status not in (InsuranceClaim.STATUS_DRAFT, InsuranceClaim.STATUS_READY):
        raise RepriceError('لا يمكن تعديل البنود إلا لمطالبة مسودة/جاهزة.')
    if plan.status != SoftechWritePlan.STATUS_PREVIEWED:
        raise RepriceError('هذه المعاينة طُبِّقت أو أُلغيت — أعد المعاينة.')
    if (timezone.now() - plan.created_at).total_seconds() > guard.PREVIEW_TTL_SECONDS:
        raise RepriceError('انتهت صلاحية المعاينة (10 دقائق) — أعد المعاينة.')
    if plan.preview.get('user_id') != getattr(user, 'pk', None):
        raise RepriceError('المعاينة أُعدّت بواسطة مستخدم آخر — أعد المعاينة بنفسك.')
    if plan.blocked:
        raise RepriceError('المعاينة بها أخطاء مانعة — صحّحها وأعد المعاينة.')
    item = plan.plan[0]
    if str(confirm_text or '').strip().lstrip('#') != item['docno']:
        raise RepriceError(f'اكتب رقم الإيصال ({item["docno"]}) للتأكيد.')
    if plan.needs_reason and not guard.reason_ok(reason):
        raise RepriceError(f'اكتب سبب التجاوز ({guard.REASON_MIN_CHARS} أحرف على الأقل).')
    if not SoftechWritePlan.objects.filter(pk=plan.pk, status=SoftechWritePlan.STATUS_PREVIEWED) \
            .update(status=SoftechWritePlan.STATUS_APPLYING, reason=(reason or '').strip()):
        raise RepriceError('هذه المعاينة قيد التطبيق أو طُبِّقت بالفعل.')
    plan.refresh_from_db()
    ok = False
    try:
        docno = item['docno']
        with _line_lock(docno) as got:
            if not got:
                raise RepriceError('تعديل بنود آخر على هذا الإيصال قيد التنفيذ — أعد المحاولة بعد لحظات.')
            # an applied run's revert restores ITS before-image: a second edit on top would be
            # silently undone (or restore the wrong state) — revert first.  An in-flight run
            # (any status but reverted/failed) refuses too.
            open_run = (SoftechLineEditRun.objects
                        .filter(docnumber=docno, branchcode=item['branch'],
                                doccode=plan.preview.get('doccode') or _DOCCODE)
                        .exclude(status__in=[SoftechLineEditRun.STATUS_REVERTED,
                                             SoftechLineEditRun.STATUS_FAILED]).first())
            if open_run:
                raise RepriceError(f'بنود هذا الإيصال مُعدَّلة بالفعل (العملية #{open_run.pk}) — '
                                   'استرجعها أولاً.')
            res = _apply_line_locked(plan, user, reason)
            ok = True
            return res
    except Exception as e:
        # refused / failed after the flip: the plan stays consumed (a fresh preview is
        # required) and records why — it is never marked APPLIED
        plan.status = SoftechWritePlan.STATUS_FAILED
        plan.preview = {**(plan.preview or {}), 'apply_error': _safe(e, 500)}
        plan.save(update_fields=['status', 'preview'])
        raise
    finally:
        if ok:
            plan.status = SoftechWritePlan.STATUS_APPLIED
            plan.applied_at = timezone.now()
            plan.save(update_fields=['status', 'applied_at'])


def retire_older_overlays(model, run, user=None):
    """A newly APPLIED run supersedes every older overlay-active run of the same kind on the
    same receipt: otherwise a softech-reverted older run would resurrect its overlay once the
    new run is reverted 'both'.  Returns the number of runs retired."""
    fields = {'overlay_active': False, 'overlay_reverted_at': timezone.now()}
    if any(f.name == 'overlay_reverted_by' for f in model._meta.get_fields()):
        fields['overlay_reverted_by'] = getattr(user, 'staff_profile', None) if user else None
    return (model.objects.filter(docnumber=run.docnumber, branchcode=run.branchcode,
                                 doccode=run.doccode, overlay_active=True, pk__lt=run.pk)
            .update(**fields))


def _apply_line_locked(plan, user, reason):
    from .classifier import classify_item, load_classification_overrides
    from .importer import recalculate_claim_final_totals
    from .line_overlay import clear_overlay_cache
    item, claim = plan.plan[0], plan.claim
    docno, branch = item['docno'], item['branch']
    doccode = plan.preview.get('doccode') or _DOCCODE
    ops = [dict(op) for op in item['ops']]

    hq = _hq_conn(charset='cp1256')
    hcur = hq.cursor()
    bconn = bcur = None

    def close_all():
        for x in (hcur, bcur, hq, bconn):
            if x is not None:
                try:
                    x.close()
                except Exception:
                    pass

    try:
        lines, header = _read_receipt(hcur, docno, branch, doccode)
        if not lines or not header:
            raise RepriceError(f'الإيصال #{docno} فرع {branch} غير موجود فى HQ.')
        expected = plan.preview.get('current_docvalue')
        if expected is None or r2(_d(header['docvalue'])) != r2(_d(expected)):
            raise RepriceError(f'الإيصال #{docno} تغيّر فى سوفتك منذ المعاينة '
                               f'({expected} → {r2(_d(header["docvalue"]))}) — أعد المعاينة.')
        try:
            bconn = _open_branch(branch, charset='cp1256')
        except Exception as e:
            raise RepriceError(f'عُقدة الفرع غير متاحة — التطبيق محظور: {_safe(e, 80)}')
        bcur = bconn.cursor()
        _bl, b_header = _read_receipt(bcur, docno, branch, doccode)
        if not b_header or r2(_d(b_header['docvalue'])) != r2(_d(header['docvalue'])):
            raise RepriceError(f'إيصال الفرع #{docno} لا يطابق HQ — التطبيق محظور.')
        _refuse_open_date_edit(docno, branch, doccode, 'تعديل البنود')
        dd = _ddp(header, docno)                                    # INS-9: full document key
        if _ddp(b_header, docno) != dd:
            raise RepriceError(f'تاريخ إيصال الفرع #{docno} يختلف عن HQ — التطبيق محظور.')

        # recompute on the LIVE receipt (never trust the stored preview for money)
        need = {_op_code(op) for op in ops if op.get('op') == 'add'}
        need |= {_op_code(op) for op in ops if op.get('op') == 'replace'
                 and str(op.get('from', '')).strip() != _op_code(op)}
        item_master, unknown = {}, set()
        for code in sorted(need - {''}):
            try:
                item_master[code] = read_item_master(hcur, code)
            except RepriceError:
                unknown.add(code)
        blocks = [i['message'] for i in _structural_issues(lines, ops, unknown) if i['level'] == 'block']
        if blocks:
            raise RepriceError('مرفوض: ' + ' · '.join(blocks))
        tagged = [dict(l, _src=i) for i, l in enumerate(lines)]
        new_lines, h, _diffs, net = compute_line_edit(tagged, header, ops, item_master)
        if r2(net) != r2(_d(plan.net_delta)):
            raise RepriceError(f'فرق الصافى تغيّر منذ المعاينة ({plan.net_delta} → {r2(net)}) — أعد المعاينة.')
        deletes, updates, inserts = _line_sql_plan(lines, new_lines)
        template_key = next((_key(l) for l in lines if not _is_quirk(l)), None)
        # INS-5/INS-8/INS-10: paid / returned / e-invoiced receipt, reservation-linked line
        from .reprice_service import _state_blocks
        rflags = {k[1] for k, _nl in updates}
        sblocks = _state_blocks(hcur, docno, branch, doccode, header,
                                more_blocks=lambda st: rg.negsales_issues(st, rflags, docno))
        if sblocks:
            raise RepriceError('مرفوض: ' + ' · '.join(sblocks))

        # full before-image, each node read separately
        hq_raw, hq_enc = _snapshot_node(hcur, docno, branch, doccode, dd)
        br_raw, br_enc = _snapshot_node(bcur, docno, branch, doccode, dd)
        if not hq_raw['header'] or not br_raw['header']:
            raise RepriceError(f'تعذّرت قراءة رأس الإيصال #{docno} — التطبيق محظور.')
        # INS-4: the single payment row of each node, by its own key and before-value
        try:
            hq_tender = rg.tender_plan(rg.read_tender_rows(hcur, docno, branch, doccode, dd),
                                       header['docvalue'], h['docvalue'], 'HQ', docno)
            br_tender = rg.tender_plan(rg.read_tender_rows(bcur, docno, branch, doccode, dd),
                                       b_header['docvalue'], h['docvalue'], branch, docno)
        except ValueError as e:
            raise RepriceError(str(e))
        # INS-2: contract client's persondebit on HQ moves by the net change (own switch)
        party = None
        ccode = str(header.get('cust_branch_code') or '').strip()
        if r2(net) != 0 and party_sync_enabled() and rg.party_balance_applies(branch, ccode):
            hcur.execute(rg.PARTY_READ_SQL, [ccode])
            pr = hcur.fetchall() or []
            if len(pr) != 1:
                raise RepriceError(f'جهة التأمين {ccode} غير موجودة مرة واحدة فى personsdata — التطبيق محظور.')
            party = {'personcode': ccode, 'before': str(_d(pr[0][0])), 'delta': str(r2(net))}
        # INS-5: cost total re-footed by the native rule only — lines whose newcostprice changed,
        # round(old transqty × (new − old cost), 4).  While the switch is on, a quantity change is
        # REFUSED (no native rule recovered; leaving docvalue2 silently stale is the riskier choice).
        docvalue2_new = None
        if cost_refoot_enabled():
            try:
                d2 = sum((rg.cost_delta(lines[nl['_src']], nl) for _k, nl in updates), Decimal('0'))
            except ValueError:
                raise RepriceError('تعديل الكمية غير متاح أثناء تشغيل إعادة حساب التكلفة '
                                   '(INSURANCE_COST_REFOOT_ENABLED) — قاعدة سوفتك لتكلفة الكمية غير مؤكَّدة.')
            if d2 != 0:
                docvalue2_new = {'HQ': str(_d(hq_raw['header']['docvalue2']) + d2),
                                 branch: str(_d(br_raw['header']['docvalue2']) + d2)}
        targets = list(deletes) + [k for k, _nl in updates] + ([template_key] if inserts else [])
        added_keys = [_key(nl) for nl in inserts]
        for raw, node in ((hq_raw, 'HQ'), (br_raw, branch)):
            keys = _row_keys(raw)
            # an added line's final key must be free on THIS node once the deletes and the
            # re-keyed updates are applied (live keys − deleted − update sources + update targets)
            final = [k for k in keys if k not in set(deletes) | {k0 for k0, _nl in updates}]
            final += [_key(nl) for _k0, nl in updates]
            clash = [k for k in added_keys if k in final or added_keys.count(k) > 1]
            if clash:
                raise RepriceError(f'رقم البند الجديد {clash[0][0]}/{clash[0][1]} مستخدم فى العقدة {node} '
                                   '— التطبيق محظور.')
            missing = [k for k in targets if keys.count(k) != 1]
            if missing:
                raise RepriceError(f'بنود العقدة {node} لا تطابق HQ ({missing[0][0]}) — التطبيق محظور.')
            staging = {_STAGING_FLAG - i for i in range(len(inserts))}
            if any(f in staging for _c, f in keys):
                raise RepriceError(f'رقم البند المؤقت ({_STAGING_FLAG}…) مستخدم فى الإيصال — التطبيق محظور.')
        if inserts and hq_raw['cols'] != br_raw['cols']:
            raise RepriceError('أعمدة stktrans تختلف بين HQ والفرع — التطبيق محظور.')
        hcur.execute("SELECT motalbano, docvaluerequired, docvalue_grandtotal FROM SOFTECHDB9.dbo.motalba "
                     f"WHERE {_RECEIPT_NODATE}", [docno, branch, doccode])
        motalba = [{'motalbano': str(r[0]).strip(), 'docvaluerequired': _enc(r[1]),
                    'docvalue_grandtotal': _enc(r[2])} for r in hcur.fetchall()]

        # our-system overlay values (classifier on the SOFTECH itemcodes)
        overrides, cache = load_classification_overrides(), {}

        def category(code):
            code = str(code).strip()
            if code not in cache:
                origin, classif = _read_classif(hcur, code)
                cache[code] = classify_item(imported_origin=origin, store_classif=classif,
                                            item_code=code, overrides=overrides)
            return cache[code]
        overlay = _overlay_values(claim, docno, branch, lines, deletes, updates, inserts, category)
    except Exception:
        close_all()
        raise

    try:
        pnb_new = r2(_d(hq_raw['header']['personnewbal']))   # unchanged - never written (owner 2026-12-02)
        before_image = {
            'nodes': {'HQ': hq_enc, branch: br_enc},
            'motalba': motalba,
            'motalba_rule': 'old_plus_delta',     # payable written = own old + Δ (co-pay kept)
            'header_old': {k: str(_d(hq_raw['header'][k])) for k in ('docvalue', 'docvalue1')},
            'deleted': [list(k) for k in deletes],
            'updated': [{'from': list(k), 'to': list(_key(nl))} for k, nl in updates],
            'added': [list(_key(nl)) for nl in inserts],
            'template': list(template_key) if template_key else None,
            'written_cols': list(_LINE_WRITE_COLS),
            'header_new': {k: str(v) for k, v in h.items()},
            'personnewbal_new': str(pnb_new),
            'docdate': dd,
            'tenders': {'HQ': [[sno, str(b), str(a)] for sno, b, a in hq_tender],
                        branch: [[sno, str(b), str(a)] for sno, b, a in br_tender]},
            'party': party,
            'docvalue2_new': docvalue2_new,
            # the after-state apply writes on each updated/added line (revert drift check)
            'written_lines': [[_key(nl)[0], _key(nl)[1],
                               dict(zip(_LINE_WRITE_COLS, [str(v) for v in _line_params(nl)]))]
                              for nl in [nl for _k, nl in updates] + list(inserts)],
        }
    except Exception as e:
        # SOFTECH untouched: close the connections and record the attempt as FAILED
        close_all()
        SoftechLineEditRun.objects.create(
            claim=claim, docnumber=docno, branchcode=branch, doccode=doccode, nodes=['HQ', branch],
            ops=ops, before_image={}, net_delta=r2(net), status=SoftechLineEditRun.STATUS_FAILED,
            overlay_active=False, plan=plan, reason=(reason or '').strip(), error=_safe(e, 2000),
            applied_by=getattr(user, 'staff_profile', None) if user else None)
        raise
    # the audit row (with the full before-image) is saved BEFORE SOFTECH is touched
    run = SoftechLineEditRun.objects.create(
        claim=claim, docnumber=docno, branchcode=branch, doccode=doccode, nodes=['HQ', branch],
        ops=ops, before_image=before_image, net_delta=r2(net),
        status=SoftechLineEditRun.STATUS_APPLYING, overlay_active=False, plan=plan,
        reason=(reason or '').strip(),
        applied_by=getattr(user, 'staff_profile', None) if user else None)
    try:
        hq.begin()
        bconn.begin()
        _write_line_node(hcur, docno, branch, doccode, hq_raw['cols'], deletes, updates, inserts,
                         template_key, h, personnewbal_new=None, motalba=motalba,
                         header_old=hq_raw['header'], docdate_p=dd, tenders=hq_tender,
                         party=(party['personcode'], party['delta']) if party else None,
                         docvalue2_new=(docvalue2_new or {}).get('HQ'))
        # branch nodes keep personnewbal at 0 (HQ-only ledger, reprice_service) — not written there;
        # personsdata.persondebit is moved by SOFTECH's trigger on HQ only (tr_stktransm block 90)
        _write_line_node(bcur, docno, branch, doccode, br_raw['cols'], deletes, updates, inserts,
                         template_key, h, docdate_p=dd, tenders=br_tender,
                         docvalue2_new=(docvalue2_new or {}).get(branch))
        bconn.commit()
        hq.commit()
        run.status = SoftechLineEditRun.STATUS_APPLIED
        run.save(update_fields=['status'])
    except Exception as e:
        try:
            hq.rollback()
        except Exception:
            pass
        try:
            bconn.rollback()
        except Exception:
            pass
        run.status = SoftechLineEditRun.STATUS_FAILED
        run.error = _safe(e, 2000)
        run.save(update_fields=['status', 'error'])
        raise
    finally:
        close_all()

    # SOFTECH is committed: from here a failure is a warning on an APPLIED run, never a failed apply
    from .softech_net_sync import safe_adjust
    warning = safe_adjust(run, True)        # our stored payable follows the edit (co-pay kept)
    try:
        run.overlay_rx_values = overlay
        run.overlay_active = True
        run.save(update_fields=['overlay_rx_values', 'overlay_active'])
        retire_older_overlays(SoftechLineEditRun, run, user)
        if claim is not None:
            clear_overlay_cache(claim)
            recalculate_claim_final_totals(claim)      # overlay-aware: header = printed motalba
    except Exception as e:
        warning = f'post-commit: {_safe(e, 500)}'
        logger.exception('line-edit run #%s: SOFTECH committed but overlay/totals step failed', run.pk)
        SoftechLineEditRun.objects.filter(pk=run.pk).update(error=warning)
    finally:
        if claim is not None:
            clear_overlay_cache(claim)
    res = {'run_id': run.pk, 'net_delta': str(r2(net))}
    if warning:
        res['warning'] = warning
    return res


# ── revert (Task 6, spec §5.4 / §5.9) ─────────────────────────────────────────
# Wholesale restore of ONE receipt from the run's before_image on HQ + branch, under the same
# per-receipt lock as apply.  Values go back as SQL literals for exact numerics (no float
# rounding), CONVERT(datetime, <string>) for dates (jConnect cannot bind a datetime) and 0x..
# for binary; strings / ints are bound.  Never stkbal / stkbalexpiry; personnewbal never written; motalba on
# HQ only (branch nodes keep personnewbal 0, exactly as apply leaves them).

_REVERT_TARGETS = ('softech', 'both')
_NUM_LIT = _re.compile(r'^-?\d+(\.\d+)?$')


def _dec(v):
    """Inverse of _enc."""
    if isinstance(v, dict) and len(v) == 1:
        k, x = next(iter(v.items()))
        if k == '$d':
            return Decimal(x)
        if k == '$dt':
            return _datetime.fromisoformat(x)
        if k == '$date':
            return _date.fromisoformat(x)
        if k == '$b':
            return bytes.fromhex(x)
    return v


def _sql_val(v):
    """(SQL expression, bound params) restoring `v` exactly."""
    if v is None:
        return 'NULL', []
    if isinstance(v, bool):
        return '?', [int(v)]
    if isinstance(v, Decimal):
        lit = format(v, 'f')
        if not _NUM_LIT.match(lit):
            raise RepriceError(f'قيمة رقمية غير صالحة فى صورة الإيصال ({lit}) — أُلغى الاسترجاع.')
        return lit, []
    if isinstance(v, _datetime):
        return 'CONVERT(datetime,?)', [v.strftime('%Y%m%d %H:%M:%S:') + f'{v.microsecond // 1000:03d}']
    if isinstance(v, _date):
        return 'CONVERT(datetime,?)', [v.strftime('%Y%m%d')]
    if isinstance(v, (bytes, bytearray)):
        return '0x' + bytes(v).hex(), []
    if isinstance(v, (int, float, str)):
        return '?', [v]
    raise RepriceError(f'نوع قيمة غير متوقع فى صورة الإيصال ({type(v).__name__}) — أُلغى الاسترجاع.')


def _sets(pairs):
    exprs, params = [], []
    for c, v in pairs:
        if not _IDENT.match(c):
            raise RepriceError('أعمدة غير متوقعة فى صورة الإيصال — أُلغى الاسترجاع.')
        e, p = _sql_val(v)
        exprs.append(f'{c}={e}')
        params += p
    return ', '.join(exprs), params


def _node_image(img, node):
    snap = (img.get('nodes') or {}).get(node)
    if not snap or 'lines' not in snap or 'header' not in snap or 'branchesales' not in snap:
        raise RepriceError(f'صورة الإيصال قبل التعديل ناقصة للعقدة {node} — لا يمكن الاسترجاع.')
    cols = snap['lines']['cols']
    rows = [[_dec(v) for v in r] for r in snap['lines']['rows']]
    by_key = {}
    ci, fi = cols.index('itemcode'), cols.index('dblitemflag')
    for r in rows:
        by_key.setdefault((str(r[ci]).strip(), int(_d(r[fi]))), []).append(r)
    header = {k: _dec(v) for k, v in snap['header'].items()}
    sales = [_dec(v) for v in snap['branchesales']]
    return cols, by_key, header, sales


def _revert_check_node(cur, run, node, img):
    """Refuse on drift: the receipt must still be exactly as apply left it.  Returns
    (header, docdate parameter) — the date apply recorded (INS-9), else the live one (older runs)."""
    docno, branch, doccode = run.docnumber, run.branchcode, run.doccode
    lines, header = _read_receipt(cur, docno, branch, doccode)
    if not header:
        raise RepriceError(f'الإيصال #{docno} غير موجود فى العقدة {node} — الاسترجاع محظور.')
    dd = _ddp(header, docno)
    if img.get('docdate') and img['docdate'] != dd:
        raise RepriceError(f'تاريخ الإيصال #{docno} فى العقدة {node} تغيّر بعد التعديل — الاسترجاع محظور.')
    applied = _d(img['header_new']['docvalue'])
    if r2(_d(header['docvalue'])) != r2(applied):
        raise RepriceError(f'الإيصال #{docno} تغيّر فى العقدة {node} بعد التعديل '
                           f'({r2(applied)} → {r2(_d(header["docvalue"]))}) — الاسترجاع محظور.')
    keys = [_key(l) for l in (lines or [])]
    must = [(str(k[0]).strip(), int(k[1])) for k in img['added']] + \
           [(str(u['to'][0]).strip(), int(u['to'][1])) for u in img['updated']]
    gone = [k for k in must if keys.count(k) != 1]
    if gone:
        raise RepriceError(f'البند {gone[0][0]}/{gone[0][1]} لم يعد كما تركه التعديل فى العقدة {node} '
                           '— الاسترجاع محظور.')
    written = img.get('written_lines') or []
    if written:
        wcols = [c for c in _LINE_WRITE_COLS if c not in ('itemcode', 'dblitemflag')]
        cur.execute(f"SELECT itemcode, dblitemflag, {', '.join(wcols)} FROM SOFTECHDB9.dbo.stktrans "
                    f"WHERE {_RECEIPT}", [docno, branch, doccode, dd])
        live = {(str(r[0]).strip(), int(_d(r[1]))): dict(zip(wcols, r[2:])) for r in cur.fetchall()}
        q = Decimal('0.0001')
        for code, flag, vals in written:
            now = live.get((str(code).strip(), int(flag)))
            bad = now is None or any(_d(now[c]).quantize(q) != _d(vals[c]).quantize(q) for c in wcols)
            if bad:
                raise RepriceError(f'البند {code}/{flag} تغيّر فى العقدة {node} بعد التعديل — الاسترجاع محظور.')
    final_keys = set(keys) - set(must)
    clash = [k for k in img['deleted'] if (str(k[0]).strip(), int(k[1])) in final_keys]
    if clash:
        raise RepriceError(f'البند المحذوف {clash[0][0]}/{clash[0][1]} موجود حالياً فى العقدة {node} '
                           '— الاسترجاع محظور.')
    return header, dd


def _revert_write_node(cur, run, img, node, hq=False, docdate_p=None):
    """ALL SOFTECH writes of a revert on ONE node's open (autocommit-off) cursor.  Every statement
    is keyed by the full document key and must hit exactly one row (INS-3/INS-9); payment rows go
    back by their own paymentsno and before-value (INS-4); a persondebit shift is undone −Δ
    (INS-2); a re-footed docvalue2 goes back to the node's snapshot (INS-5)."""
    if not docdate_p:
        raise RepriceError('تاريخ الإيصال غير معروف — أُلغى الاسترجاع.')
    p = [run.docnumber, run.branchcode, run.doccode, docdate_p]
    cols, by_key, header, sales = _node_image(img, node)
    if not all(_IDENT.match(c) for c in cols):
        raise RepriceError('أعمدة stktrans غير متوقعة فى صورة الإيصال — أُلغى الاسترجاع.')

    def ex(sql, params, one=True):
        cur.execute(sql, params)
        if not one:
            return
        rc = getattr(cur, 'rowcount', None)
        if not isinstance(rc, int) or rc != 1:
            raise RepriceError(f'استرجاع البنود أصاب {rc} صفاً بدل صف واحد — أُلغى الاسترجاع.')

    def orig(k):
        rows = by_key.get((str(k[0]).strip(), int(k[1]))) or []
        if len(rows) != 1:
            raise RepriceError(f'البند {k[0]}/{k[1]} غير موجود مرة واحدة فى صورة العقدة {node} — '
                               'لا يمكن الاسترجاع.')
        return dict(zip(cols, rows[0]))

    if img['deleted']:              # INS-1: undo-omit would INSERT, which tr_stktrans posts as a sale
        raise RepriceError('استرجاع بند محذوف يعيد إدخاله، وسوفتك يسجّله كبيع ويخصمه من المخزون — '
                           'الاسترجاع محظور. أعد إدخال البند يدوياً فى سوفتك.')
    key_where = _LINE_KEY_WHERE
    for code, flag in img['added']:                                  # undo add
        ex(f"DELETE FROM SOFTECHDB9.dbo.stktrans {key_where}", p + [code, int(flag)])
    wcols = img.get('written_cols') or list(_LINE_WRITE_COLS)
    if not all(c in cols for c in wcols):                            # stored names must be live, checked cols
        raise RepriceError(f'أعمدة صورة التعديل لا تطابق العقدة {node} — لا يمكن الاسترجاع.')
    for u in img['updated']:                                         # undo replace / qty change
        o = orig(u['from'])
        sets, sp = _sets([(c, o[c]) for c in wcols])
        ex(f"UPDATE SOFTECHDB9.dbo.stktrans SET {sets} {key_where}",
           sp + p + [u['to'][0], int(u['to'][1])])
    for k in img['deleted']:                                         # undo omit: verbatim row
        o = orig(k)
        exprs, vp = [], []
        for c in cols:
            e, pp = _sql_val(o[c])
            exprs.append(e)
            vp += pp
        ex(f"INSERT INTO SOFTECHDB9.dbo.stktrans ({', '.join(cols)}) VALUES ({', '.join(exprs)})", vp)
    hpairs = [(c, header[c]) for c in _HDR_WRITE_COLS]
    if (img.get('docvalue2_new') or {}).get(node) is not None:          # INS-5 re-foot undone
        if 'docvalue2' not in header:
            raise RepriceError(f'صورة الإيصال لا تحمل docvalue2 للعقدة {node} — لا يمكن الاسترجاع.')
        hpairs.append(('docvalue2', header['docvalue2']))
    sets, sp = _sets(hpairs)
    ex(f"UPDATE SOFTECHDB9.dbo.stktransm SET {sets} WHERE {_RECEIPT}", sp + p)
    if 'tenders' in img:                                             # INS-4: each row by its own key
        for sno, before, _after in (img['tenders'] or {}).get(node) or []:
            sets, sp = _sets([('paymentvalue', Decimal(str(before)))])
            ex(f"UPDATE SOFTECHDB9.dbo.branchesales SET {sets} WHERE branchcode=? AND paymentsno=? "
               "AND docnumber=CONVERT(numeric(6),?) AND doccode=? AND docdate=CONVERT(datetime,?)",
               sp + [run.branchcode, int(sno), run.docnumber, run.doccode, docdate_p])
    elif sales:                                                      # older runs: all rows, same value
        if len({_d(v) for v in sales}) != 1:
            raise RepriceError(f'صفوف branchesales فى العقدة {node} كانت بقيم مختلفة — لا يمكن '
                               'استرجاعها بدقة، أُلغى الاسترجاع.')
        sets, sp = _sets([('paymentvalue', sales[0])])
        cur.execute(f"UPDATE SOFTECHDB9.dbo.branchesales SET {sets} WHERE {_RECEIPT}", sp + p)
        rc = getattr(cur, 'rowcount', None)
        if not isinstance(rc, int) or rc != len(sales):
            raise RepriceError(f'استرجاع صفوف السداد أصاب {rc} صفاً بدل {len(sales)} — أُلغى الاسترجاع.')
    if hq and img.get('party'):                                      # INS-2: −Δ in place, HQ only
        party = img['party']
        ex("UPDATE SOFTECHDB9.dbo.personsdata SET persondebit=persondebit-? WHERE personcode=?",
           [float(_d(party['delta'])), str(party['personcode'])])
    if hq:                                                           # motalba lives on HQ only
        for row in img.get('motalba') or []:
            sets, sp = _sets([('docvaluerequired', _dec(row['docvaluerequired'])),
                              ('docvalue_grandtotal', _dec(row['docvalue_grandtotal']))])
            ex(f"UPDATE SOFTECHDB9.dbo.motalba SET {sets} WHERE {_RECEIPT_NODATE} AND motalbano=CONVERT(int,?)",
               sp + p[:3] + [str(row['motalbano']).strip()])


def _recompute_after(run):
    """Overlay-aware claim totals + cache clear after an overlay/SOFTECH change.  A failure is a
    logged + recorded warning, never a failed revert."""
    from .importer import recalculate_claim_final_totals
    from .line_overlay import clear_overlay_cache
    claim = run.claim
    if claim is None:
        return None
    try:
        clear_overlay_cache(claim)
        recalculate_claim_final_totals(claim)
        return None
    except Exception as e:
        warning = f'post-commit: {_safe(e, 500)}'
        logger.exception('line-edit run #%s: overlay/totals step failed after revert', run.pk)
        SoftechLineEditRun.objects.filter(pk=run.pk).update(error=warning)
        return warning
    finally:
        clear_overlay_cache(claim)


def _overlay_off(run, user=None):
    run.overlay_active = False
    run.overlay_reverted_at = timezone.now()
    run.overlay_reverted_by = getattr(user, 'staff_profile', None) if user else None
    run.save(update_fields=['overlay_active', 'overlay_reverted_at', 'overlay_reverted_by'])
    return _recompute_after(run)


def revert_line_edit(run, target='both', user=None):
    """GATED: restore the receipt EXACTLY to its before-image on HQ + branch.  target='softech'
    keeps our overlay active; 'both' also deactivates it."""
    if target not in _REVERT_TARGETS:
        raise RepriceError('اختر: سوفتك فقط أو النظامين معاً.')
    if not line_write_enabled():
        raise RepriceError(f'الكتابة إلى سوفتك لتعديل البنود معطّلة ({_LINE_FLAG}=False).')
    with _line_lock(run.docnumber) as got:
        if not got:
            raise RepriceError('تعديل بنود آخر على هذا الإيصال قيد التنفيذ — أعد المحاولة بعد لحظات.')
        run.refresh_from_db()
        if run.status != SoftechLineEditRun.STATUS_APPLIED:
            raise RepriceError('لا يمكن استرجاع سوفتك إلا لعملية مُطبَّقة.')
        _revert_softech_locked(run, user)
    # SOFTECH is committed: from here a failure is a warning on a REVERTED run
    from .softech_net_sync import safe_adjust
    pw = safe_adjust(run, False)
    if target == 'both' and run.overlay_active:
        warning = _overlay_off(run, user)
    else:
        warning = _recompute_after(run)
    warning = warning or pw
    res = {'run_id': run.pk, 'reverted': True, 'target': target, 'overlay_active': run.overlay_active}
    if warning:
        res['warning'] = warning
    return res


def _revert_softech_locked(run, user=None):
    img = run.before_image or {}
    for k in ('nodes', 'header_new', 'personnewbal_new', 'added', 'updated', 'deleted'):
        if k not in img:
            raise RepriceError('صورة الإيصال قبل التعديل ناقصة — لا يمكن الاسترجاع.')
    branch = run.branchcode
    _node_image(img, 'HQ')
    _node_image(img, branch)
    _refuse_open_date_edit(run.docnumber, branch, run.doccode, 'استرجاع تعديل البنود')
    hq = _hq_conn(charset='cp1256')
    hcur = hq.cursor()
    bconn = bcur = None
    try:
        _h, hq_dd = _revert_check_node(hcur, run, 'HQ', img)
        hcur.execute(f"SELECT personnewbal FROM SOFTECHDB9.dbo.stktransm WHERE {_RECEIPT}",
                     [run.docnumber, branch, run.doccode, hq_dd])
        pr = hcur.fetchone()
        if not pr or r2(_d(pr[0])) != r2(_d(img['personnewbal_new'])):
            raise RepriceError('رصيد الإيصال (personnewbal) تغيّر بعد التعديل — الاسترجاع محظور.')
        try:
            bconn = _open_branch(branch, charset='cp1256')
        except Exception as e:
            raise RepriceError(f'عُقدة الفرع غير متاحة — الاسترجاع محظور: {_safe(e, 80)}')
        bcur = bconn.cursor()
        _bh, br_dd = _revert_check_node(bcur, run, branch, img)
        try:
            hq.begin()
            bconn.begin()
            _revert_write_node(hcur, run, img, 'HQ', hq=True, docdate_p=hq_dd)
            # branch nodes keep personnewbal at 0 and carry no motalba — not written there
            _revert_write_node(bcur, run, img, branch, docdate_p=br_dd)
            bconn.commit()
            hq.commit()
        except Exception as e:
            for c in (hq, bconn):
                try:
                    c.rollback()
                except Exception:
                    pass
            SoftechLineEditRun.objects.filter(pk=run.pk).update(error=f'revert: {_safe(e, 1900)}')
            run.refresh_from_db()
            raise
        run.status = SoftechLineEditRun.STATUS_REVERTED
        run.softech_reverted_at = timezone.now()
        run.softech_reverted_by = getattr(user, 'staff_profile', None) if user else None
        run.save(update_fields=['status', 'softech_reverted_at', 'softech_reverted_by'])
    finally:
        for x in (hcur, bcur, hq, bconn):
            if x is not None:
                try:
                    x.close()
                except Exception:
                    pass


def revert_overlay(run, user=None):
    """Deactivate the our-system overlay only (no SOFTECH I/O) — for an applied or an already
    SOFTECH-reverted run whose overlay is still on."""
    run.refresh_from_db()
    if run.status not in (SoftechLineEditRun.STATUS_APPLIED, SoftechLineEditRun.STATUS_REVERTED):
        raise RepriceError('لا يمكن إلغاء العرض إلا لعملية مُطبَّقة أو مُسترجعة فى سوفتك.')
    if not run.overlay_active:
        raise RepriceError('عرض التعديل غير مفعّل بالفعل.')
    warning = _overlay_off(run, user)
    res = {'run_id': run.pk, 'overlay_active': False}
    if warning:
        res['warning'] = warning
    return res


def _safe(e, n):
    """Error text safe to store / show: credentials masked (core.errors.redact), capped."""
    from core.errors import redact
    return redact(str(e))[:n]
