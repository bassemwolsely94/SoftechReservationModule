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

from .reprice import recompute_line, _d, r2
from .reprice_service import RepriceError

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
