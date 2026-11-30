"""The ISR fulfilment NETWORK plan (spec 2026-11-29-isr-network-plan-design.md §3).

One pure engine: for every requested item, every live branch gets exactly one role and one
allocation, instead of only the branches that raised a request.

  requester  in a selected request              plan_qty(basis) at the target coverage T
  needy      not asking, sells it, short of T   ROUNDUP(T x rate - stock - transit)
  donor      not asking, not needy, holds more  ROUNDDOWN(stock - ceiling(D)), shelf stock only
             than ceiling(D)
  none       anything else (no sales, nothing to give)
  excluded   the branch's stock could not be read at all (absent from snap['stock']), or the
             branch is outside the live list (snap['branches']) and did not ask for this item

The branch list = the live list + every requesting branch (ruling Q1, final review 2026-11-29):
a request from a branch outside the live list is still planned and gets its own column; on the
items it did not ask for it is excluded (its stock was never read).

A requester never gives; a needy branch never gives (matters when D < T); an excluded branch
neither receives nor gives. Allocation order: requesters (lowest cover, oldest request, code),
then the other receivers (lowest cover, code). For each in turn today's HQ rule applies: HQ alone
when what is left there (whole packs) covers the whole quantity, else the donors' remaining
excess first, then HQ; the rest is shortage (= buy). Donors hand over most-excess-first, so they
serve the requesters' total first and the needy total after it.

Read-only, deterministic, JSON-safe (floats / ints / str / None, no Decimal, no set). The helpers
(ceiling, coverage_need, ...) are the same ones the workbook formulas mirror."""
from apps.purchasing import isr_fulfillment as F

ROLES = ('requester', 'needy', 'donor', 'none', 'excluded')
ROLE_LABELS = {'requester': 'طالب', 'needy': 'محتاج', 'donor': 'مانح', 'none': '—',
               'excluded': 'رصيد غير متاح — مستبعد'}

_SUM_KEYS = ('requested', 'planned', 'need_unrequested', 'pool', 'from_branches', 'from_hq', 'shortage',
             'value_branches', 'value_shortage', 'hq_left')


def _request_isrs(snap, code, branch):
    """[(date, isr, qty)] of this branch's requests for the item, oldest first (ISR number breaks ties)."""
    per = {}
    for isr in snap['isrs']:
        if isr['branch'] != branch:
            continue
        for ln in isr['lines']:
            if ln['code'] == code:
                e = per.setdefault(isr['isr'], [str(isr['date']), 0.0])
                e[1] += float(ln['qty'] or 0)
    return sorted(((d, n, q) for n, (d, q) in per.items()), key=lambda x: (x[0], str(x[1])))


def _split_by_isr(row, isr_list):
    """The branch's plan and sources split back per ISR, oldest first.
    share_k = min(req_k, plan - sum(previous)); the last ISR takes what is left. Sources are
    consumed in order: each donor (from_donors order), then HQ, then shortage."""
    sources = [['donor', d, q] for d, q in row['from_donors'].items()]
    sources += [['hq', None, row['from_hq']], ['short', None, row['shortage']]]
    out, used = {}, 0.0
    for k, (_date, num, req) in enumerate(isr_list):
        left = max(0.0, row['plan'] - used)
        share = left if k == len(isr_list) - 1 else min(req, left)
        used += share
        piece = {'plan': share, 'from_branches': 0.0, 'from_hq': 0.0, 'shortage': 0.0, 'from_donors': {}}
        need = share
        for src in sources:
            if need <= 0:
                break
            take = min(src[2], need)
            if take <= 0:
                continue
            src[2] -= take
            need -= take
            if src[0] == 'donor':
                piece['from_donors'][src[1]] = piece['from_donors'].get(src[1], 0.0) + take
                piece['from_branches'] += take
            elif src[0] == 'hq':
                piece['from_hq'] += take
            else:
                piece['shortage'] += take
        out[num] = piece
    return out


def plan_network(snap, months, fill=None, basis='requested'):
    """months = D (what a donor keeps); fill = T (target coverage, defaults to D);
    basis applies to requesters only. Returns {'branches', 'items', 'totals'}."""
    months = float(months)
    fill = float(fill if fill is not None else months)
    reqs, costs = F._requests_by_item(snap)
    prices = {}                                      # public price per item (the seed rule)
    for isr in snap['isrs']:
        for ln in isr['lines']:
            prices[ln['code']] = max(prices.get(ln['code'], 0.0), float(ln.get('price') or 0))
    stock_map = snap['stock']
    live = set(snap['branches'])
    all_branches = F.branch_column_order(live | {isr['branch'] for isr in snap['isrs']})
    hq_code = F._hq()
    items = []
    tot = {k: 0.0 for k in _SUM_KEYS}
    tot.update(items=0, shared=0, contested=0, needy_rows=0, excluded_rows=0)
    for code in F.compiled_order(snap):
        rq = reqs[code]
        branches = all_branches
        rows = {}
        for b in branches:
            rate, _gap = F._rate_gap(snap, code, b)
            s, t = F._stock(snap, b, code), F._transit(snap, b, code)
            have = (s or 0.0) + t
            cap = F.ceiling(rate, months)
            row = {'role': 'none', 'stock': s, 'transit': t, 'rate': rate, 'cover': F._cover(s, t, rate),
                   'requested': None, 'need': F.coverage_need(rate, have, fill), 'ceiling': cap,
                   'recommended': 0.0, 'plan': 0, 'excess': 0, 'give_requesters': 0.0, 'give_needy': 0.0,
                   'from_donors': {}, 'from_branches': 0.0, 'from_hq': 0.0, 'shortage': 0.0,
                   'hq_first': False, 'priority': None, 'isrs': [], 'no_sales_basis': None,
                   'network_rate': 0.0}
            if b in rq:                              # a request always wins, even if the read failed
                asked = rq[b]['qty']
                net_r = F.network_rate(snap, code, b)
                rec = F.recommended_qty(rate, have, asked, fill, network=net_r, price=prices.get(code))
                isr_list = _request_isrs(snap, code, b)
                row.update(role='requester', requested=asked, recommended=rec,
                           plan=F.plan_qty(asked, rec, basis), isrs=[n for _d, n, _q in isr_list],
                           network_rate=net_r, no_sales_basis=F.no_sales_basis(rate, net_r))
            elif b not in stock_map or b not in live:   # unread / outside the live list: neither needy nor donor
                row.update(role='excluded', need=0)
            elif rate and rate > 0 and row['need'] > 0:
                row.update(role='needy', recommended=row['need'], plan=row['need'])
            else:
                ex = F._excess(s, cap)
                if ex > 0:
                    row.update(role='donor', excess=ex)
            rows[b] = row

        def cover_key(b):
            c = rows[b]['cover']
            return (c is None, c or 0.0)
        requesters = sorted((b for b in branches if rows[b]['role'] == 'requester'),
                            key=lambda b: (*cover_key(b), str(min(d for d, _n, _q in _request_isrs(snap, code, b))), b))
        needy = sorted((b for b in branches if rows[b]['role'] == 'needy'), key=lambda b: (*cover_key(b), b))
        donors = sorted((b for b in branches if rows[b]['role'] == 'donor'), key=lambda b: (-rows[b]['excess'], b))
        excluded = [b for b in branches if rows[b]['role'] == 'excluded']
        order = requesters + needy

        hq = stock_map.get(hq_code, {}).get(code)
        hq_whole = int(max(0.0, hq or 0.0))
        pool = sum(rows[b]['excess'] for b in donors)
        donor_left = {d: float(rows[d]['excess']) for d in donors}
        used_hq = used_pool = 0.0
        for k, b in enumerate(order, start=1):
            r = rows[b]
            P = r['plan']
            hq_rem = hq_whole - used_hq
            hq_first = P > 0 and hq_rem >= P
            fb = 0.0 if hq_first else max(0.0, min(pool - used_pool, P))
            fh = P if hq_first else max(0.0, min(hq_rem, P - fb))
            want = fb
            for d in donors:                         # most excess first; requesters drain first
                if want <= 0:
                    break
                take = min(donor_left[d], want)
                if take > 0:
                    donor_left[d] -= take
                    want -= take
                    r['from_donors'][d] = take
                    rows[d]['give_requesters' if r['role'] == 'requester' else 'give_needy'] += take
            r.update(priority=k, hq_first=hq_first, from_branches=fb, from_hq=fh,
                     shortage=max(0.0, P - fb - fh))
            used_hq += fh
            used_pool += fb
        for b in requesters:
            rows[b]['isr_split'] = _split_by_isr(rows[b], _request_isrs(snap, code, b))

        planned = sum(rows[b]['plan'] for b in requesters)
        shortage = sum(rows[b]['shortage'] for b in order)
        cost = costs.get(code, 0.0)
        it = {'code': code, 'name': snap['names'].get(code, ''), 'cost': cost, 'price': prices.get(code, 0.0),
              'hq_stock': hq, 'requesters': requesters, 'needy': needy, 'donors': donors,
              'excluded': excluded, 'order': order, 'rows': rows,
              'requested': sum(rq[b]['qty'] for b in requesters), 'planned': planned,
              'need_unrequested': sum(rows[b]['plan'] for b in needy), 'pool': pool,
              'from_branches': used_pool, 'from_hq': used_hq, 'shortage': shortage,
              'hq_left': hq_whole - used_hq,
              'value_branches': round(cost * used_pool, 2), 'value_shortage': round(cost * shortage, 2),
              'n_branches': len(requesters), 'isrs': [i for b in requesters for i in rows[b]['isrs']],
              'full': shortage <= 0, 'contested': len(requesters) >= 2 and shortage > 0}
        items.append(it)
        for k in _SUM_KEYS:
            tot[k] += it[k]
        tot['items'] += 1
        tot['shared'] += len(requesters) >= 2
        tot['contested'] += it['contested']
        tot['needy_rows'] += len(needy)
        tot['excluded_rows'] += len(excluded)
    tot['value_branches'] = round(tot['value_branches'], 2)
    tot['value_shortage'] = round(tot['value_shortage'], 2)
    return {'branches': all_branches, 'items': items, 'totals': tot}
