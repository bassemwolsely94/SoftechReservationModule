"""
apps/insurance/line_edit_service.py

SOFTECH insurance-receipt LINE edit (replace / omit / add) — READ-ONLY compute core.

Pure over line/header dicts shaped like `reprice_service._read_receipt` output.  No
SOFTECH writes, no DB models here.  Money math reuses `reprice.recompute_line`; the
header is re-footed INCREMENTALLY (old value + summed line deltas), never as an
absolute sum, exactly like `reprice_service._compute`, and quirk lines
(`transprice_total != transprice*transqty`, i.e. partial-pack / bonus) are refused.
"""
from collections import Counter
from decimal import Decimal

from django.utils import timezone

from .reprice import recompute_line, _d, r2
from .models import SoftechLineEditRun, SoftechWritePlan
from .reprice_service import (RepriceError, _hq_conn, _read_receipt, _reference_prices,
                              write_enabled)
from . import softech_guard as guard

_DOCCODE = '115'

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
                others = [l for l in working if l is not old]
                if any(str(l['itemcode']).strip() == to for l in others):
                    new['dblitemflag'] = _fresh_flag(others, to)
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
    finally:
        if cur is not None:
            cur.close()
        hq.close()

    issues = _structural_issues(lines, ops, unknown)
    diffs, net, new_docvalue = [], Decimal('0'), None
    if not any(i['level'] == 'block' for i in issues):
        try:
            _nl, h, diffs, net = compute_line_edit(lines, header, ops, item_master)
            new_docvalue = str(r2(h['docvalue']))
        except RepriceError as e:
            issues.append(guard._issue('block', 'engine', str(e)))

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


def line_plan_payload(plan):
    age = (timezone.now() - plan.created_at).total_seconds()
    item = plan.plan[0]
    return {'id': plan.pk, 'status': plan.status, 'blocked': plan.blocked,
            'needs_reason': plan.needs_reason, 'reason_min_chars': guard.REASON_MIN_CHARS,
            'expires_in': max(0, guard.PREVIEW_TTL_SECONDS - int(age)),
            'write_enabled': write_enabled(), **plan.preview,
            'docno': item['docno'], 'branch': item['branch'], 'ops': item['ops']}
