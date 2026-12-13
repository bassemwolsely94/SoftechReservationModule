"""Owner BI S3b — the debt and ratio groups of the plan engine (P11 debt, P15 ratios, covenant breaches), split out
of plan_engine.py to keep that file readable. Pure like the engine: no database, clock or randomness. The small
money helpers live here because the engine imports this module, never the other way round."""
from decimal import ROUND_HALF_UP, Decimal

from .ratios import MISSING, _calc, _div

CENT = Decimal('0.01')
ZERO = Decimal('0.00')
HUNDRED = Decimal(100)
YEAR = 12
ONE_DP = Decimal('0.1')
DAY_KEYS = ('stock', 'receivable', 'supplier')
CURRENT_ASSETS = ('cash', 'inventory', 'receivables', 'other_current_assets')
CURRENT_LIABILITIES = ('payables', 'short_term_debt', 'other_liabilities')


def q2(x):
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


def _d(x):
    return ZERO if x is None else Decimal(str(x))


def _stored(total, line):
    return [q2(v) for v in total[line]]


# ── P11: debt ────────────────────────────────────────────────────────────────────────────────────

def _next_months(last, count):
    out, (y, m) = [], last
    for _ in range(count):
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        out.append((y, m))
    return out


def _facility_path(f, keys, rate_shift=ZERO):
    """Month by month: balance after the draw and the (capped) principal paid. The balance never goes below 0.
    A rate shock adds rate ÷ 100 ÷ 12 × the balance BEFORE the month's draw and repayment to the month's interest
    (never taking it below 0); 'extra' is what it added. The principal path is unchanged (Q6, approximate)."""
    rows = {(r[0], r[1]): r for r in f['rows']}
    draws = {}
    for y, m, amount in f['draws']:
        draws[(y, m)] = draws.get((y, m), ZERO) + q2(_d(amount))
    bal, path = q2(_d(f['opening'])), []
    for k in keys:
        before = bal
        drawn = draws.get(k, ZERO)
        bal += drawn
        due = q2(_d(rows[k][2])) if k in rows else ZERO
        paid = max(ZERO, min(due, bal))
        bal -= paid
        interest = _d(rows[k][3]) if k in rows else ZERO
        extra = ZERO
        if rate_shift != 0:
            extra = max(q2(rate_shift / HUNDRED / YEAR * before), -interest)
            interest += extra
        path.append({'bal': bal, 'drawn': drawn, 'paid': paid, 'interest': interest, 'extra': extra})
    return path


def _other_debt(ctx, op):
    """Opening debt the register does not explain, held flat (P11)."""
    reg = ctx.inputs['register_debt']
    other = {'short': op['short_term_debt'] - q2(_d(reg['short'])), 'long': op['long_term_debt'] - q2(_d(reg['long']))}
    for part, label in (('short', 'القصير'), ('long', 'الطويل')):
        v = other[part]
        if v > 0:
            ctx.notes.append(f'دين {label} الأجل في الميزانية الافتتاحية لا يفسّره دفتر التسهيلات بمبلغ {v}: يبقى ثابتًا')
        elif v < 0:
            ctx.notes.append(f'دفتر التسهيلات يحمل دينًا {label} الأجل أكثر من الميزانية الافتتاحية بمبلغ {v}: يبقى الفرق ثابتًا')
    return other


def _started(f, key):
    """A planned draw exists (counts its limit, has its covenants checked) from its first draw month; a register
    facility always."""
    if f['draws']:
        return key >= min((y, m) for y, m, _a in f['draws'])
    return not f['planned']


def _debt(ctx, op):
    other = _other_debt(ctx, op)
    keys = ctx.months + _next_months(ctx.months[-1], 12)
    paths = [(f, _facility_path(f, keys, ctx.shift('rate_pct'))) for f in ctx.inputs['facilities']]
    out = {c: [ZERO] * ctx.n for c in ('short', 'long', 'draws', 'repay', 'interest', 'fac_balance', 'fac_limit')}
    out['started'] = [[] for _ in range(ctx.n)]
    for t in range(ctx.n):
        out['short'][t], out['long'][t] = other['short'], other['long']
        for f, path in paths:
            if _started(f, keys[t]):
                out['started'][t].append(f)
                limit = _d(f.get('limit'))
                if limit > 0:                      # no usable limit: left out of both utilisation totals
                    out['fac_limit'][t] += limit
                    out['fac_balance'][t] += path[t]['bal']
            bal = path[t]['bal']
            due = sum((x['paid'] for x in path[t + 1:t + 13]), ZERO)
            short = bal if f['revolving'] else min(bal, due)       # never more than the balance itself
            out['short'][t] += short
            out['long'][t] += bal - short
            out['draws'][t] += path[t]['drawn']
            out['repay'][t] += path[t]['paid']
            out['interest'][t] += path[t]['interest']
    return out


# ── P15: ratios ──────────────────────────────────────────────────────────────────────────────────

def _ttm(history, plan, i):
    """Plan month i (0-based): the last 11 − i history entries then plan months; None if any is unknown."""
    window = list(history[i + 1:]) + plan[max(0, i - 11):i + 1]
    if any(v is None for v in window):
        return None
    return sum((_d(v) for v in window), ZERO)


def _ratio_json(r):
    return {'value': None if r.value is None else str(r.value), 'reason': r.reason}


def _s(v):
    return None if v is None else str(q2(v))


def _covenants_checked(ctx):
    """False when a facility has no covenants (a stored engine-1 run): nothing is checked then."""
    return all(isinstance(f.get('covenants'), dict) for f in ctx.inputs['facilities'])


def _breaches(started, dscr, lev, util):
    """Covenant breaches of one month, by facility code then ratio. Each argument is (Ratio, exact quotient); the
    EXACT quotient is compared (as ratios.py does), the rounded value is shown. DSCR and debt/EBITDA are company
    figures checked against every started facility's own limit; utilisation too (total balances ÷ total limits)."""
    out = []
    for f in sorted(started, key=lambda f: f['code']):
        for name, (ratio, exact), key, worse in (('debt_ebitda', lev, 'debt_ebitda_max', lambda x, c: x > c),
                                                  ('dscr', dscr, 'dscr_min', lambda x, c: x < c),
                                                  ('utilisation', util, 'utilisation_max_pct', lambda x, c: x > c)):
            limit = f['covenants'].get(key)
            if exact is not None and limit is not None and worse(exact, _d(limit)):
                out.append({'facility': f['code'], 'ratio': name, 'value': str(ratio.value), 'limit': str(q2(_d(limit)))})
    return sorted(out, key=lambda b: (b['facility'], b['ratio']))


def _ratios(ctx, total, days, balance, cf, debt):
    hist = ctx.inputs['history']
    fin, tax = _stored(total, 'financing_expenses'), _stored(total, 'income_tax')
    ebitda = [cf['net_profit'][t] + fin[t] + tax[t] + cf['depreciation'][t] for t in range(ctx.n)]
    has_facility = bool(ctx.inputs['facilities'])
    checked = _covenants_checked(ctx)
    none = (MISSING, None)
    out = []
    for t in range(ctx.n):
        eb = _ttm(hist['ebitda'], ebitda, t)
        dep = _ttm(hist['depreciation'], cf['depreciation'], t)
        interest = _ttm(hist['interest'], debt['interest'], t)
        principal = _ttm(hist['principal'], debt['repay'], t)
        service = None if interest is None or principal is None else interest + principal
        total_debt = balance['short_term_debt'][t] + balance['long_term_debt'][t]
        if has_facility:
            dscr = _calc(eb, service, earnings_num=True)
            cover = _div(None if eb is None or dep is None else eb - dep, interest, earnings_num=True)
            lev = _calc(total_debt, eb)
        else:
            dscr, lev, cover = none, none, MISSING
        limit_total = debt['fac_limit'][t]
        util = _calc(debt['fac_balance'][t] * HUNDRED, limit_total) if limit_total > 0 else none
        breaches = _breaches(debt['started'][t], dscr, lev, util) if checked else []
        assets = sum((balance[c][t] for c in CURRENT_ASSETS), ZERO)
        liabilities = sum((balance[c][t] for c in CURRENT_LIABILITIES), ZERO)
        used = {k: days[k][t].quantize(ONE_DP, rounding=ROUND_HALF_UP) for k in DAY_KEYS}
        out.append({'ebitda_ttm': _s(eb), 'debt_service_ttm': _s(service), 'interest_ttm': _s(interest),
                    'debt': str(total_debt), 'dscr': _ratio_json(dscr[0]), 'interest_cover': _ratio_json(cover),
                    'debt_ebitda': _ratio_json(lev[0]), 'utilisation_pct': _ratio_json(util[0]), 'breaches': breaches, 'current_ratio': _ratio_json(_div(assets, liabilities)),
                    'stock_days': str(used['stock']), 'receivable_days': str(used['receivable']),
                    'supplier_days': str(used['supplier']),
                    'cash_cycle': str(used['stock'] + used['receivable'] - used['supplier'])})
    return out
