"""Owner BI S3a — the plan engine: a pure function from the `inputs` dictionary (plan_inputs.build) to the
monthly projection. No database, no clock, no randomness: the same inputs give byte-identical results.
Money is Decimal, quantized to 0.01 (ROUND_HALF_UP) when stored; the previous-year figure the next year grows
from is the stored (rounded) one, so a re-run is identical. Rules P2–P10 of the S3a design, one function each.
This file holds the income statement; the cash-flow / balance block is added beside it (Task 5)."""
from decimal import ROUND_HALF_UP, Decimal

from . import actuals
from .plan_assumptions import DEFAULTS, LINE_CODES, resolve

ENGINE_VERSION = 1
CENT = Decimal('0.01')
ZERO = Decimal('0.00')
HUNDRED = Decimal(100)
DEFAULT_LIFE = 60                      # months, a new branch's set-up cost (P6)
EXPENSE_LINES = ('general_expenses', 'selling_expenses')    # default: grow with inflation (P4)
TOTAL_LINES = ('gross_profit', 'net_profit')
IS_LINES = ('net_sales', 'cost_of_sales', 'gross_profit', 'other_revenue', 'interest_income', 'capital_gains',
            'general_expenses', 'selling_expenses', 'depreciation', 'operating_expenses', 'financing_expenses',
            'unclassified', 'income_tax', 'net_profit')
COMPONENTS = tuple(c for c in IS_LINES if c not in TOTAL_LINES)

TEXT = {
    'sales_growth_pct': 'لا يوجد افتراض نمو: المبيعات كما في الشهر نفسه قبل سنة',
    'gross_margin_pct': 'لا يوجد افتراض هامش: هامش الأساس الفعلي',
    'inflation_pct': 'لا يوجد افتراض تضخم: البند ينمو بنسبة التضخم (صفر)',
    'tax_rate_pct': 'لا يوجد افتراض ضريبة: 22.5٪',
    'line': 'لا يوجد افتراض للبند: كما في الشهر نفسه قبل سنة',
    'line_zero': 'لا يوجد افتراض للبند: صفر',
}


class EngineError(Exception):
    pass


def q2(x):
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


def _d(x):
    return ZERO if x is None else Decimal(str(x))


class _Ctx:
    """What every rule group reads: the months, the assumption rows, and what the run reports back."""

    def __init__(self, inputs):
        self.inputs = inputs
        self.months = [tuple(k) for k in inputs['months']]
        self.n = len(self.months)
        self.pos = {k: i for i, k in enumerate(self.months)}
        self.rows = inputs['assumptions']
        self.base_pl = inputs['base_pl']
        self.defaults = {}
        self.notes = []

    def default(self, key, line=''):
        self.defaults.setdefault((key, line), TEXT[key if key != 'line' or line != 'capital_gains' else 'line_zero'])

    def base(self, unit, line):
        return [_d(v) for v in self.base_pl.get(unit, {}).get(line, [ZERO] * 12)]


# ── units ────────────────────────────────────────────────────────────────────────────────────────

def _units(ctx):
    """[{'key', 'bid', 'open', 'close', 'event'}]: company first, then branches by id, then new branches."""
    ev = ctx.inputs['events']
    closes = {}
    for e in ev:
        if e['kind'] == 'branch_close' and e['branch'] is not None:
            closes[str(e['branch'])] = ctx.pos.get((e['year'], e['month']))
    out = [{'key': 'company', 'bid': None, 'open': None, 'close': None, 'event': None}]
    for key in sorted((k for k in ctx.base_pl if k != 'company'), key=int):
        out.append({'key': key, 'bid': int(key), 'open': None, 'close': closes.get(key), 'event': None})
    for i, e in enumerate(ev):
        if e['kind'] == 'branch_open':
            out.append({'key': f'new:{i}', 'bid': None, 'open': ctx.pos.get((e['year'], e['month'])),
                        'close': None, 'event': e})
    return out


# ── P3 / P5: the inflation index ─────────────────────────────────────────────────────────────────

def _inflation(ctx, y, m):
    row = resolve(ctx.rows, 'inflation_pct', y, m)
    return None if row is None else _d(row['value']), row


def _inflation_index(ctx):
    """1 in the first plan calendar year, × (1 + inflation/100) at each later January."""
    idx, cur, first_year = [], Decimal(1), ctx.months[0][0]
    for y, m in ctx.months:
        if m == 1 and y > first_year:
            v, _ = _inflation(ctx, y, 1)
            cur = cur * (1 + (DEFAULTS['inflation_pct'] if v is None else v) / HUNDRED)
        idx.append(cur)
    return idx


# ── P2 / P9: sales ───────────────────────────────────────────────────────────────────────────────

def _grown(ctx, unit, series, t, y, m):
    """prev × (1 + g/100), prev = the same unit 12 months earlier (series = 12 base months + plan months)."""
    prev = series[t]
    row = resolve(ctx.rows, 'sales_growth_pct', y, m, branch=unit['bid'])
    if row is None:
        if prev != 0:
            ctx.default('sales_growth_pct')
        g = DEFAULTS['sales_growth_pct']
    else:
        g = _d(row['value'])
    return q2(prev * (1 + g / HUNDRED))


def _ramped(unit, t):
    e, k = unit['event'], t - unit['open'] + 1
    ramp = max(1, e['ramp_months'] or 1)
    return q2(_d(e['mature_sales']) * min(k, ramp) / ramp)


def _sales(ctx, unit):
    series = ctx.base(unit['key'], 'net_sales')
    for t, (y, m) in enumerate(ctx.months):
        closed = unit['close'] is not None and t >= unit['close']
        if unit['event'] is not None:
            if unit['open'] is None or t < unit['open']:
                v = ZERO
            elif t - unit['open'] + 1 <= 12:
                v = _ramped(unit, t)
            else:
                v = _grown(ctx, unit, series, t, y, m)
        else:
            v = ZERO if closed else _grown(ctx, unit, series, t, y, m)
        series.append(v)
    return series


# ── P4: cost of sales ────────────────────────────────────────────────────────────────────────────

def _company_base_factor(ctx):
    """Cost ÷ sales over the whole base window, all units; None when there were no sales."""
    sales = sum((sum(ctx.base(u, 'net_sales'), ZERO) for u in ctx.base_pl), ZERO)
    cost = sum((sum(ctx.base(u, 'cost_of_sales'), ZERO) for u in ctx.base_pl), ZERO)
    return None if sales == 0 else cost / sales


def _own_factor(ctx, unit, company_factor):
    if unit['event'] is not None:
        return None
    sales = sum(ctx.base(unit['key'], 'net_sales'), ZERO)
    if sales == 0:
        return company_factor
    return sum(ctx.base(unit['key'], 'cost_of_sales'), ZERO) / sales


def _cost(ctx, unit, sales):
    company_factor = _company_base_factor(ctx)
    own = _own_factor(ctx, unit, company_factor)
    out = []
    for t, (y, m) in enumerate(ctx.months):
        s = sales[12 + t]
        if unit['event'] is not None and unit['event']['margin_pct'] is not None:
            out.append(q2(s * (1 - _d(unit['event']['margin_pct']) / HUNDRED)))
            continue
        row = resolve(ctx.rows, 'gross_margin_pct', y, m, branch=unit['bid'])
        if row is not None:
            factor = 1 - _d(row['value']) / HUNDRED
        else:
            factor = own if own is not None else company_factor
            if factor is None:
                factor = Decimal(1)
                if s != 0:
                    ctx.notes.append('لا توجد مبيعات في فترة الأساس ولا افتراض هامش: التكلفة = المبيعات')
            if s != 0:
                ctx.default('gross_margin_pct')
        out.append(q2(s * factor))
    return out


# ── P5 / P9: planned lines ───────────────────────────────────────────────────────────────────────

def _default_line(ctx, code, prev, y, m):
    if code in EXPENSE_LINES:
        v, _ = _inflation(ctx, y, m)
        if v is None:
            if prev != 0:
                ctx.default('inflation_pct', code)
            v = DEFAULTS['inflation_pct']
        return prev * (1 + v / HUNDRED)
    if code == 'capital_gains':
        if prev != 0:
            ctx.default('line', code)
        return ZERO
    if prev != 0:
        ctx.default('line', code)
    return prev


def _line_value(ctx, unit, code, series, sales_t, t, y, m, index):
    prev = series[t]
    row = resolve(ctx.rows, 'line', y, m, line=code, branch=unit['bid'])
    if row is None:
        return _default_line(ctx, code, prev, y, m)
    value = _d(row['value'])
    if row['mode'] == 'growth':
        return prev * (1 + value / HUNDRED)
    if row['mode'] == 'pct_sales':
        return sales_t * value / HUNDRED
    if row['mode'] == 'fixed_branch':
        return value * index[t] if unit['key'] != 'company' else ZERO
    raise EngineError(f'طريقة بند غير معروفة: {row["mode"]}')


def _lines(ctx, unit, sales, index):
    """{code: [plan values]} for the five planned lines, plus a new branch's running cost (rule 4)."""
    out = {}
    for code in LINE_CODES:
        series = ctx.base(unit['key'], code)      # what `prev` reads: never includes the running cost
        stored = []
        for t, (y, m) in enumerate(ctx.months):
            running = ZERO
            if unit['event'] is not None and (unit['open'] is None or t < unit['open']):
                v = ZERO
            elif unit['close'] is not None and t >= unit['close']:
                v = ZERO
            else:
                v = _line_value(ctx, unit, code, series, sales[12 + t], t, y, m, index)
                if unit['event'] is not None and code == 'general_expenses':
                    running = _d(unit['event']['monthly_cost']) * index[t]
            series.append(q2(v))
            stored.append(q2(v + running))
        out[code] = stored
    return out


# ── P6: depreciation (company level) ─────────────────────────────────────────────────────────────

def _spread(amount, life, start, n):
    """amount ÷ life from month index `start` for `life` months; the last month takes the rounding."""
    out = [ZERO] * n
    each = q2(amount / life)
    for k in range(life):
        t = start + k
        if 0 <= t < n:
            out[t] = amount - each * (life - 1) if k == life - 1 else each
    return out


def _depreciation(ctx):
    existing = sum((sum(ctx.base(u, 'depreciation'), ZERO) for u in ctx.base_pl), ZERO) / 12
    opening = ctx.inputs['opening']
    remaining = None
    if opening is None:
        ctx.notes.append('الميزانية الافتتاحية غير متوفرة: إهلاك الأصول القائمة بلا سقف')
    else:
        remaining = _d(opening['fixed_assets_net'])
    dep = []
    for _ in range(ctx.n):
        v = q2(existing)
        if remaining is not None:
            v = max(ZERO, min(v, remaining))
            remaining -= v
        dep.append(v)
    for e in ctx.inputs['events']:
        amount = _d(e['amount'])
        if e['kind'] not in ('capex', 'branch_open') or amount <= 0:
            continue
        t0 = ctx.pos.get((e['year'], e['month']))
        if t0 is None:
            continue
        life = e['life_months'] or DEFAULT_LIFE
        for t, v in enumerate(_spread(amount, life, t0 + 1, ctx.n)):
            dep[t] += v
    return [q2(v) for v in dep]


# ── P7: financing (company level) ────────────────────────────────────────────────────────────────

def _financing(ctx):
    out = [ZERO] * ctx.n
    for f in ctx.inputs['facilities']:
        for y, m, _principal, interest, fees in f['rows']:
            t = ctx.pos.get((y, m))
            if t is None:
                continue
            if interest is None:
                raise EngineError(f'فائدة التسهيل {f["code"]} غير متوفرة')
            out[t] += _d(interest) + _d(fees)
    return [q2(v) for v in out]


# ── rule 7: lines the plan does not project ──────────────────────────────────────────────────────

def _left_out(ctx):
    for code, name in (('operating_expenses', 'operating_expenses'), ('unclassified', 'unclassified')):
        total = sum((sum(ctx.base(u, code), ZERO) for u in ctx.base_pl), ZERO)
        if total != 0:
            ctx.notes.append(f'البند {name} لا يُسقَط في الخطة: مبلغ {q2(total)} في فترة الأساس غير مُدرَج')


# ── P10 and totals ───────────────────────────────────────────────────────────────────────────────

def _unit_lines(sales, cost, lines, extra=None):
    """Component lines of one unit as {code: [N Decimal]}; `extra` fills depreciation etc. (company only)."""
    n = len(sales) - 12
    out = {c: [ZERO] * n for c in COMPONENTS}
    out['net_sales'], out['cost_of_sales'] = sales[12:], cost
    out.update(lines)
    if extra:
        out.update(extra)
    return out


def _with_totals(comp):
    n = len(comp['net_sales'])
    rows = [actuals.with_totals({c: comp[c][t] for c in COMPONENTS}) for t in range(n)]
    out = dict(comp)
    for c in TOTAL_LINES:
        out[c] = [q2(r[c]) for r in rows]
    return out


def _sum_units(units):
    n = len(units[0]['net_sales'])
    return {c: [sum((u[c][t] for u in units), ZERO) for t in range(n)] for c in COMPONENTS}


def _tax(ctx, company, others):
    """rate × max(0, profit before tax), company-wide; stored on the company unit."""
    pre = _with_totals(_sum_units([company] + others))['net_profit']
    out = []
    for t, (y, m) in enumerate(ctx.months):
        row = resolve(ctx.rows, 'tax_rate_pct', y, m)
        if row is None:
            ctx.default('tax_rate_pct')
        rate = DEFAULTS['tax_rate_pct'] if row is None else _d(row['value'])
        out.append(q2(max(ZERO, pre[t]) * rate / HUNDRED))
    return out


def _strings(lines):
    return {c: [str(q2(v)) for v in lines[c]] for c in IS_LINES}


def _years(ctx, total):
    sums, counts = {}, {}
    for t, (y, _m) in enumerate(ctx.months):
        counts[y] = counts.get(y, 0) + 1
        acc = sums.setdefault(y, {c: ZERO for c in IS_LINES})
        for c in IS_LINES:
            acc[c] += total[c][t]
    years = {str(y): {c: str(q2(v)) for c, v in acc.items()} for y, acc in sorted(sums.items())}
    return years, [str(y) for y in sorted(counts) if counts[y] < 12]


def _income_statement(ctx):
    index = _inflation_index(ctx)
    units, built = _units(ctx), {}
    for u in units:
        sales = _sales(ctx, u)
        built[u['key']] = _unit_lines(sales, _cost(ctx, u, sales), _lines(ctx, u, sales, index))
    others = [built[u['key']] for u in units if u['key'] != 'company']
    company = built['company']
    company.update({'depreciation': _depreciation(ctx), 'financing_expenses': _financing(ctx)})
    company['income_tax'] = _tax(ctx, company, others)
    _left_out(ctx)
    full = {k: _with_totals(v) for k, v in built.items()}
    total = _with_totals(_sum_units(list(built.values())))
    return units, full, total


def run(inputs: dict) -> dict:
    ctx = _Ctx(inputs)
    units, full, total = _income_statement(ctx)
    years, partial = _years(ctx, total)
    return {
        'engine': ENGINE_VERSION,
        'months': [list(k) for k in ctx.months],
        'pl': {'total': _strings(total), 'company': _strings(full['company']),
               'branches': {u['key']: _strings(full[u['key']]) for u in units if u['key'] != 'company'}},
        'years': years,
        'partial_years': partial,
        'defaults_used': [{'key': k, 'line': ln, 'text': t} for (k, ln), t in sorted(ctx.defaults.items())],
        'notes': sorted(set(ctx.notes)),
        'cash_flow': None, 'balance': None, 'ratios': None, 'break_even': None,
    }
