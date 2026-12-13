"""Owner BI S3b — pure stress tests over the plan engine: low/base/high scenarios, a one-key sweep, a two-key grid
and "what breaks first" (rulings Q5–Q12). No database, clock or randomness: same inputs, same outputs.
Nothing is stored; every function re-runs the engine on the inputs it is given."""
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from . import plan_engine
from .plan_engine import SHIFT_KEYS, EngineError
from .plan_shifts import STEPS as _STEPS

STEPS = {k: Decimal(str(v)) for k, v in _STEPS.items()}
METRICS = ('net_profit', 'closing_cash', 'min_cash', 'min_dscr')
GRID_STEPS = (-2, -1, 0, 1, 2)
CENT = Decimal('0.01')
ZERO = Decimal('0')


class StressError(Exception):
    pass


def _q(v: Decimal) -> str:
    return str(v.quantize(CENT, rounding=ROUND_HALF_UP))


def _decimal(raw) -> Decimal:
    try:
        d = raw if isinstance(raw, Decimal) else Decimal(str(raw).strip())
    except (InvalidOperation, AttributeError):
        raise StressError('قيمة الإزاحة ليست رقمًا')
    if not d.is_finite():
        raise StressError('قيمة الإزاحة ليست رقمًا')
    return d


def _check_key(key):
    if key not in SHIFT_KEYS:
        raise StressError('نوع الانحراف غير معروف')


def _check_metric(metric):
    if metric not in METRICS:
        raise StressError('المقياس غير معروف')


def apply(inputs: dict, shifts: dict) -> dict:
    """A copy of inputs carrying `shifts` (zero values dropped). The argument is never changed."""
    clean = {}
    for key, raw in (shifts or {}).items():
        _check_key(key)
        d = _decimal(raw)
        if d != 0:
            clean[key] = str(d)
    out = dict(inputs)
    out['shifts'] = clean
    return out


def _run(inputs: dict, shifts: dict) -> dict:
    try:
        return plan_engine.run(apply(inputs, shifts))
    except EngineError as exc:
        raise StressError(str(exc))


def available_metrics(results: dict) -> list:
    return ['net_profit'] if results['locked'] else list(METRICS)


def _lowest(values, months):
    """(value, month) of the lowest entry that has a value; the first one wins a tie."""
    best = None
    for v, month in zip(values, months):
        if v is not None and (best is None or v < best[0]):
            best = (v, month)
    return best


def metrics(results: dict) -> dict:
    total = sum((Decimal(v) for v in results['pl']['total']['net_profit']), ZERO)
    out = {'net_profit': _q(total), 'closing_cash': None, 'min_cash': None, 'min_dscr': None, 'no_cover_month': None}
    if results['locked']:
        return out
    cash = [Decimal(v) for v in results['cash_flow']['cash_close']]
    months = results['months']
    out['closing_cash'] = _q(cash[-1])
    low = _lowest(cash, months)
    out['min_cash'] = {'value': _q(low[0]), 'month': list(low[1])}
    dscr = [Decimal(m['dscr']['value']) if m['dscr']['value'] is not None else None for m in results['ratios']]
    low = _lowest(dscr, months)
    if low is not None:
        out['min_dscr'] = {'value': str(low[0]), 'month': list(low[1])}
    # Ruling M: DSCR / debt-EBITDA stay "not meaningful" when TTM EBITDA <= 0 (as S2); the first such month is shown
    for r, month in zip(results['ratios'], months):
        if r.get('ebitda_ttm') is not None and Decimal(r['ebitda_ttm']) <= 0:
            out['no_cover_month'] = list(month)
            break
    return out


def breaks(results: dict) -> dict:
    """The first month closing cash is below zero, and the first covenant breach (first month, then facility
    code, then ratio). An engine-1 run has no covenant data: covenant None, covenants_checked False."""
    out = {'cash': None, 'covenant': None, 'covenants_checked': bool(results.get('covenants_checked', False))}
    if results['locked']:
        return out
    months = results['months']
    for month, v in zip(months, results['cash_flow']['cash_close']):
        if Decimal(v) < 0:
            out['cash'] = list(month)
            break
    for month, ratios in zip(months, results['ratios']):
        found = sorted(ratios.get('breaches') or [], key=lambda b: (b['facility'], b['ratio']))
        if found:
            b = found[0]
            out['covenant'] = {'month': list(month), 'facility': b['facility'], 'ratio': b['ratio'],
                               'value': b['value'], 'limit': b['limit']}
            break
    return out


def _scenario(name, inputs, shifts):
    results = _run(inputs, shifts)
    return {'scenario': name, 'shifts': apply(inputs, shifts)['shifts'], 'metrics': metrics(results),
            'breaks': breaks(results), 'years': results['years'], 'notes': list(results['shift_notes'])}


def scenarios(inputs: dict, shifts: dict) -> list:
    """Low, base, high. `shifts` is shaped like plan_shifts.get: {'low': {key: str}, 'high': {key: str}}."""
    return [_scenario('low', inputs, shifts.get('low') or {}), _scenario('base', inputs, {}),
            _scenario('high', inputs, shifts.get('high') or {})]


def _value(results: dict, metric: str):
    m = metrics(results)[metric]
    return m['value'] if isinstance(m, dict) else m


def _guard(inputs: dict, metric: str) -> dict:
    _check_metric(metric)
    base = _run(inputs, {})
    if metric not in available_metrics(base):
        raise StressError('هذا المقياس غير متاح: الأرصدة الافتتاحية أو أيام المخزون ناقصة')
    return base


def sweep(inputs: dict, metric: str) -> dict:
    base_results = _guard(inputs, metric)
    base = _value(base_results, metric)
    rows = []
    for key in SHIFT_KEYS:
        step = STEPS[key]
        down = _value(_run(inputs, {key: -step}), metric)
        up = _value(_run(inputs, {key: step}), metric)
        deltas = [abs(Decimal(v) - Decimal(base)) for v in (down, up) if v is not None and base is not None]
        rows.append({'key': key, 'step': str(step), 'down': down, 'up': up,
                     'swing': _q(max(deltas, default=ZERO))})
    rows.sort(key=lambda r: (-Decimal(r['swing']), r['key']))
    return {'metric': metric, 'base': base, 'rows': rows}


def grid(inputs: dict, x: str, y: str, metric: str) -> dict:
    _check_key(x)
    _check_key(y)
    if x == y:
        raise StressError('اختر مفتاحين مختلفين')
    _guard(inputs, metric)
    xs = [STEPS[x] * n for n in GRID_STEPS]
    ys = [STEPS[y] * n for n in GRID_STEPS]
    cells = [[_value(_run(inputs, {x: dx, y: dy}), metric) for dx in xs] for dy in ys]
    return {'metric': metric, 'x': {'key': x, 'values': [str(v) for v in xs]},
            'y': {'key': y, 'values': [str(v) for v in ys]}, 'cells': cells}
