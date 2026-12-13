"""Owner BI S3a — the assumption catalogue, dated events and opening balances of a plan.

Pure `resolve` (used by the engine, no database); every write needs a draft plan, runs in one
transaction on a re-read (locked) plan row and writes an AuditLog row with before/after.
Company-level data (R7 / B-1); nothing here reads SOFTECH."""
import re
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.audit.models import AuditLog
from apps.branches.models import Branch

from . import official
from .models import BiLine, OfficialFigure, PlanAssumption, PlanEvent, PlanOpening
from .plans import PlanError, _locked, plan_months, require_draft

KEYS = tuple(k for k, _ in PlanAssumption.KEY_CHOICES)
KEY_LABELS = dict(PlanAssumption.KEY_CHOICES)
LINE_CODES = ('general_expenses', 'selling_expenses', 'other_revenue', 'interest_income', 'capital_gains')
BRANCH_KEYS = ('sales_growth_pct', 'gross_margin_pct', 'line')
DEFAULTS = {'sales_growth_pct': Decimal('0'), 'tax_rate_pct': Decimal('22.5'), 'inflation_pct': Decimal('0')}
PCT_KEYS = ('sales_growth_pct', 'gross_margin_pct', 'tax_rate_pct', 'inflation_pct')
DAYS_KEYS = ('stock_days', 'receivable_days', 'supplier_days')
LINE_MODES = ('growth', 'pct_sales', 'fixed_branch')
PLAN_BALANCE_TOLERANCE = Decimal('0.05')   # a plan's opening must balance to the engine's own identity check
MAX_VALUE = Decimal('99999999999999.9999')   # DecimalField(18, 4)
ASSUMPTION_FIELDS = ['key', 'line', 'mode', 'year', 'month', 'branch_id', 'value', 'note']
EVENT_FIELDS = ['kind', 'year', 'month', 'label', 'branch_id', 'amount', 'life_months', 'mature_sales',
                'ramp_months', 'monthly_cost', 'margin_pct', 'fac_kind', 'rate_pct', 'tenor_months',
                'grace_months', 'repayment', 'upfront_fee', 'note']
_AR = re.compile('[؀-ۿ]')


def resolve(rows, key, year, month, *, line='', branch=None):
    """The winning assumption row (ruling P3): branch+month, branch+year, company+month, company+year;
    `None` when none applies. A company row is the fallback for a branch query. Pure."""
    want = [(branch, month), (branch, 0), (None, month), (None, 0)] if branch is not None \
        else [(None, month), (None, 0)]
    cand = {(r['branch'], r['month']): r for r in rows
            if r['key'] == key and r['year'] == year and (r.get('line') or '') == (line or '')}
    for k in want:
        if k in cand:
            return cand[k]
    return None


def _snap(obj, fields):
    return {f: (None if getattr(obj, f) is None else str(getattr(obj, f))) for f in fields}


def _dec(v, what):
    try:
        d = v if isinstance(v, Decimal) else Decimal(str(v).strip().replace(',', ''))
    except (InvalidOperation, AttributeError):
        raise PlanError(f'{what}: ليس رقمًا')
    if not d.is_finite() or abs(d) > MAX_VALUE:
        raise PlanError(f'{what}: ليس رقمًا صالحًا')
    return d


def _int(v, what):
    try:
        return int(v)
    except (TypeError, ValueError):
        raise PlanError(f'{what}: ليس رقمًا صحيحًا')


def _branch_id(v):
    if v in (None, ''):
        return None
    bid = _int(v, 'الفرع')
    if not Branch.objects.filter(pk=bid).exists():
        raise PlanError('فرع غير معروف')
    return bid


def _check(data):
    key = data.get('key')
    if key not in KEYS:
        raise PlanError('نوع الافتراض غير معروف')
    line, mode = data.get('line') or '', data.get('mode') or ''
    if key == 'line':
        if line not in LINE_CODES:
            raise PlanError('البند غير مسموح به في الافتراضات')
        if mode not in LINE_MODES:
            raise PlanError('طريقة احتساب البند مطلوبة')
    elif line or mode:
        raise PlanError('البند والطريقة للافتراض من نوع «بند» فقط')
    bid = _branch_id(data.get('branch'))
    if bid is not None and key not in BRANCH_KEYS:
        raise PlanError('هذا الافتراض على مستوى الشركة فقط — لا يقبل فرعًا')
    if not isinstance(data.get('note') or '', str):
        raise PlanError('الملاحظة يجب أن تكون نصًا')
    note = (data.get('note') or '').strip()
    if not note:
        raise PlanError('سبب الافتراض (الملاحظة) مطلوب')
    value = _dec(data.get('value'), 'القيمة').quantize(Decimal('0.0001'))
    if key in PCT_KEYS or (key == 'line' and mode in ('growth', 'pct_sales')):
        if not Decimal('-100') <= value <= Decimal('1000'):
            raise PlanError('النسبة يجب أن تكون بين -100 و 1000')
        if key == 'tax_rate_pct' and not Decimal('0') <= value <= Decimal('100'):
            raise PlanError('معدل الضريبة يجب أن يكون بين 0 و 100')
    elif key == 'owner_drawings' and value < 0:
        raise PlanError('المسحوبات يجب ألا تكون سالبة')
    elif key in DAYS_KEYS and not Decimal('0') <= value <= Decimal('720'):
        raise PlanError('عدد الأيام يجب أن يكون بين 0 و 720')
    month = _int(data.get('month', 0), 'الشهر')
    if not 0 <= month <= 12:
        raise PlanError('الشهر يجب أن يكون من 0 (السنة كلها) إلى 12')
    return key, line, mode, _int(data.get('year'), 'السنة'), month, bid, value, note


def set_assumption(plan, data, *, by) -> PlanAssumption:
    key, line, mode, year, month, bid, value, note = _check(data)
    with transaction.atomic():
        plan = _locked(plan)
        require_draft(plan)
        if year not in {y for y, _ in plan_months(plan)}:
            raise PlanError('السنة خارج أشهر الخطة')
        row = PlanAssumption.objects.filter(plan=plan, key=key, line=line, year=year, month=month,
                                            branch_id=bid).first()
        before = _snap(row, ASSUMPTION_FIELDS) if row else None
        if row is None:
            row = PlanAssumption(plan=plan, key=key, line=line, year=year, month=month, branch_id=bid)
        row.mode, row.value, row.note = mode, value, note
        row.entered_by = official._staff_audit(by)
        row.save()
        AuditLog.log('bi_plan_assumption_changed', user=official._staff_audit(by), obj=row, old_data=before,
                     new_data=_snap(row, ASSUMPTION_FIELDS), note=note)
    return row


def delete_assumption(row, *, by) -> None:
    with transaction.atomic():
        plan = _locked(row.plan)
        require_draft(plan)
        row = PlanAssumption.objects.select_for_update().filter(pk=row.pk, plan=plan).first()
        if row is None:
            raise PlanError('الافتراض غير موجود')
        AuditLog.log('bi_plan_assumption_changed', user=official._staff_audit(by), obj=row,
                     old_data=_snap(row, ASSUMPTION_FIELDS), new_data=None, note=f'delete {row.key}')
        row.delete()


def _event_error(e: ValidationError) -> PlanError:
    msgs = []
    for field, errs in e.message_dict.items():
        for m in errs:
            msgs.append(m if _AR.search(m) else f'قيمة غير صالحة في الحقل: {field}')
    return PlanError('؛ '.join(msgs))


_EVENT_INTS = ('life_months', 'ramp_months', 'tenor_months', 'grace_months')
_EVENT_DECIMALS = ('amount', 'mature_sales', 'monthly_cost', 'margin_pct', 'rate_pct', 'upfront_fee')


_EVENT_MAX = Decimal(10) ** 12


def _event_number(field, value):
    """A numeric event field as the number it is, or an Arabic PlanError (text, NaN, Infinity, huge values and
    booleans never reach the model)."""
    if value is None or value == '':
        return None
    bad = PlanError(f'قيمة غير رقمية في الحقل: {field}')
    if isinstance(value, bool):
        raise bad
    try:
        number = Decimal(str(value))
        if not number.is_finite() or abs(number) > _EVENT_MAX:
            raise bad
        if field in _EVENT_INTS:
            if number != number.to_integral_value():
                raise bad
            return int(number)
    except (ArithmeticError, ValueError):   # InvalidOperation and decimal.Overflow are ArithmeticErrors
        raise bad from None
    return number


def save_event(plan, data, *, by, pk=None) -> PlanEvent:
    with transaction.atomic():
        plan = _locked(plan)
        require_draft(plan)
        if pk is None:
            ev = PlanEvent(plan=plan)
            before = None
        else:
            ev = PlanEvent.objects.select_for_update().filter(pk=pk, plan=plan).first()
            if ev is None:
                raise PlanError('الحدث غير موجود')
            before = _snap(ev, EVENT_FIELDS)
        for f in ('note', 'label'):
            if f in data and not isinstance(data[f], str):
                raise PlanError('الملاحظة والتسمية يجب أن تكونا نصًا')
        for f in EVENT_FIELDS:
            k = 'branch' if f == 'branch_id' else f
            if k in data:
                v = data[k]
                if f in _EVENT_INTS or f in _EVENT_DECIMALS:
                    v = _event_number(f, v)
                setattr(ev, f, _branch_id(v) if f == 'branch_id' else v)
        if not (ev.note or '').strip():
            raise PlanError('سبب الحدث (الملاحظة) مطلوب')
        try:
            ev.year, ev.month = int(ev.year), int(ev.month)
        except (TypeError, ValueError):
            raise PlanError('تاريخ الحدث غير صالح')
        if (ev.year, ev.month) not in plan_months(plan):
            raise PlanError('تاريخ الحدث خارج أشهر الخطة')
        ev.entered_by = official._staff_audit(by)
        try:
            ev.full_clean(exclude=['plan', 'entered_by'])
        except ValidationError as e:
            raise _event_error(e)
        ev.save()
        AuditLog.log('bi_plan_event_changed', user=official._staff_audit(by), obj=ev, old_data=before,
                     new_data=_snap(ev, EVENT_FIELDS), note=ev.note)
    return ev


def delete_event(event, *, by) -> None:
    with transaction.atomic():
        plan = _locked(event.plan)
        require_draft(plan)
        ev = PlanEvent.objects.select_for_update().filter(pk=event.pk, plan=plan).first()
        if ev is None:
            raise PlanError('الحدث غير موجود')
        AuditLog.log('bi_plan_event_changed', user=official._staff_audit(by), obj=ev,
                     old_data=_snap(ev, EVENT_FIELDS), new_data=None, note=f'delete {ev.kind}')
        ev.delete()


# ── Opening balance sheet ────────────────────────────────────────────────────────────────────────

def seed_opening(plan, *, by) -> int:
    """Ruling P13: base month 12 → the FY balance sheet, 6 → H1, when it balances; copied as `official`."""
    period = {12: 'FY', 6: 'H1'}.get(plan.base_month)
    if period is None or not official.balance_status(plan.base_year, period)['balanced']:
        return 0
    staff = official._staff_audit(by)
    n = 0
    with transaction.atomic():
        for fig in OfficialFigure.objects.filter(year=plan.base_year, period=period,
                                                 line__kind='bs').select_related('line'):
            row, _ = PlanOpening.objects.update_or_create(
                plan=plan, line=fig.line,
                defaults={'amount': fig.amount, 'source': 'official', 'entered_by': staff})
            AuditLog.log('bi_plan_opening_changed', user=staff, obj=row, old_data=None,
                         new_data={'line': fig.line.code, 'amount': str(fig.amount), 'source': 'official'},
                         note=f'{period} {plan.base_year}')
            n += 1
    return n


def set_opening(plan, line_code, amount, *, by) -> PlanOpening | None:
    """Type one opening line (`entered`); a blank amount deletes it (returns None)."""
    line = BiLine.objects.filter(code=line_code, kind='bs').first()
    if line is None:
        raise PlanError('بند ميزانية غير معروف')
    blank = amount is None or (isinstance(amount, str) and not amount.strip())
    if not blank:
        try:
            amount = official.money(amount)
        except official.FigureError:
            raise PlanError('المبلغ ليس رقمًا صالحًا')
    staff = official._staff_audit(by)
    with transaction.atomic():
        plan = _locked(plan)
        require_draft(plan)
        row = PlanOpening.objects.filter(plan=plan, line=line).first()
        before = {'amount': str(row.amount), 'source': row.source} if row else None
        if blank:
            if row is not None:
                AuditLog.log('bi_plan_opening_changed', user=staff, obj=row, old_data=before,
                             new_data=None, note=f'clear {line_code}')
                row.delete()
            return None
        if row is None:
            row = PlanOpening(plan=plan, line=line)
        row.amount, row.source, row.entered_by = amount, 'entered', staff
        row.save()
        AuditLog.log('bi_plan_opening_changed', user=staff, obj=row, old_data=before,
                     new_data={'amount': str(amount), 'source': 'entered'}, note=line_code)
    return row


def opening_status(plan) -> dict:
    """Same shape as `official.balance_status`, over the plan's own opening lines."""
    amounts = {o.line_id: o.amount for o in PlanOpening.objects.filter(plan=plan)}
    tot = {'asset': Decimal('0.00'), 'liability': Decimal('0.00'), 'equity': Decimal('0.00')}
    missing = []
    for l in BiLine.objects.filter(kind='bs').order_by('order'):
        if l.id in amounts:
            tot[l.bs_side] += amounts[l.id]
        else:
            missing.append(l.code)
    diff = abs(tot['asset'] - (tot['liability'] + tot['equity']))
    return {'balanced': diff <= PLAN_BALANCE_TOLERANCE and not missing, 'assets': tot['asset'],
            'liabilities': tot['liability'], 'equity': tot['equity'], 'difference': diff,
            'missing': missing}
