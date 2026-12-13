"""Owner BI S3b — a plan's low and high shifts (ruling Q7): two editable sets of stress-test deltas.

A shift is not a plan input: it never enters the inputs hash. No row = 0. Every write needs a draft plan,
runs in one transaction on a re-read (locked) plan row and writes one AuditLog row with before/after.
Company-level data (R7 / B-1); nothing here reads SOFTECH."""
from decimal import Decimal, InvalidOperation

from django.db import transaction

from apps.audit.models import AuditLog

from . import official
from .models import PlanShift
from .plan_engine import SHIFT_KEYS
from .plans import PlanError, _locked, require_draft

SCENARIOS = tuple(k for k, _ in PlanShift.SCENARIO_CHOICES)
LABELS = dict(PlanShift.KEY_CHOICES)
# Sweep step per key (ruling Q8); Task 6's sweep imports this table.
STEPS = {'sales_growth_pct': 5, 'gross_margin_pct': 1, 'inflation_pct': 5, 'expenses_pct': 5,
         'stock_days': 10, 'receivable_days': 10, 'supplier_days': 10, 'rate_pct': 2}
KEY_META = [{'key': k, 'label': LABELS[k], 'unit': PlanShift.UNITS[k], 'step': STEPS[k]} for k in SHIFT_KEYS]

SEED = {
    'low': {'sales_growth_pct': Decimal('-5'), 'gross_margin_pct': Decimal('-1'), 'inflation_pct': Decimal('5'),
            'expenses_pct': Decimal('5'), 'receivable_days': Decimal('10'), 'rate_pct': Decimal('2')},
    'high': {'sales_growth_pct': Decimal('5'), 'gross_margin_pct': Decimal('1'), 'rate_pct': Decimal('-2')},
}
ZERO = Decimal('0')
FOUR_DP = Decimal('0.0001')


def _fmt(v: Decimal) -> str:
    return '0' if v == 0 else format(v.quantize(FOUR_DP).normalize(), 'f')


def _limit(key) -> Decimal:
    return Decimal('365') if PlanShift.UNITS[key] == 'days' else Decimal('100')


def _snapshot(plan, scenario) -> dict:
    rows = {r.key: r.value for r in PlanShift.objects.filter(plan=plan, scenario=scenario)}
    return {k: _fmt(rows.get(k, ZERO)) for k in SHIFT_KEYS}


def get(plan) -> dict:
    """{'low': {key: str}, 'high': {key: str}} — every key present, '0' when no row."""
    return {s: _snapshot(plan, s) for s in SCENARIOS}


def _clean(values) -> dict:
    if not isinstance(values, dict):
        raise PlanError('قيم السيناريو غير صالحة')
    out = {}
    for key, raw in values.items():
        if key not in SHIFT_KEYS:
            raise PlanError('نوع الانحراف غير معروف')
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            raw = 0                                    # a cleared field means no shift
        if isinstance(raw, bool):
            raise PlanError(f'{LABELS[key]}: ليس رقمًا')
        try:
            d = raw if isinstance(raw, Decimal) else Decimal(str(raw).strip().replace(',', ''))
        except (InvalidOperation, AttributeError):
            raise PlanError(f'{LABELS[key]}: ليس رقمًا')
        if not d.is_finite():
            raise PlanError(f'{LABELS[key]}: ليس رقمًا صالحًا')
        lim = _limit(key)
        if not -lim <= d <= lim:
            raise PlanError(f'{LABELS[key]}: القيمة يجب أن تكون بين {-lim} و {lim}')
        out[key] = d.quantize(FOUR_DP)
    return out


def set(plan, scenario, values, *, by) -> dict:    # noqa: A001 — the brief's public name; shadows the builtin only here
    if scenario not in SCENARIOS:
        raise PlanError('سيناريو غير معروف')
    clean = _clean(values)
    staff = official._staff_audit(by)
    with transaction.atomic():
        plan = _locked(plan)
        require_draft(plan)
        before = _snapshot(plan, scenario)
        PlanShift.objects.filter(plan=plan, scenario=scenario).delete()
        PlanShift.objects.bulk_create([PlanShift(plan=plan, scenario=scenario, key=k, value=v, entered_by=staff)
                                       for k, v in clean.items() if v != 0])
        after = _snapshot(plan, scenario)
        AuditLog.log('bi_plan_shift_changed', user=staff, obj=plan, old_data=before, new_data=after,
                     note=f'{scenario} {plan.name}')
    return after


def seed(plan, by) -> int:
    """The owner-approved defaults (Q7), on a new plan."""
    staff = official._staff_audit(by)
    rows = [PlanShift(plan=plan, scenario=s, key=k, value=v, entered_by=staff)
            for s, vals in SEED.items() for k, v in vals.items()]
    PlanShift.objects.bulk_create(rows)
    return len(rows)


def copy(src, dst) -> int:
    """A revision starts with its parent's shifts."""
    rows = list(PlanShift.objects.filter(plan=src))
    for r in rows:
        r.pk = None
        r.plan = dst
    PlanShift.objects.bulk_create(rows)
    return len(rows)
