"""Facility repayment schedules (owner BI S2). Deterministic and read-only: Decimal 2dp ROUND_HALF_UP,
rates are percent per year (monthly interest = balance x rate / 1200). Nothing here touches SOFTECH.

Fees (upfront_fee, annual_fee_pct) are recorded terms only; they are not part of the schedule."""
import calendar
import io
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import openpyxl
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit.models import AuditLog
from core.export_safety import neutralise_formulas

from .models import Facility, FacilityMonth, FacilityRate
from .official import FigureError, _staff_audit, money

CENT = Decimal('0.01')
ZERO = Decimal('0.00')


def q2(x):
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Instalment:
    n: int
    date: date
    phase: str                       # 'grace' | 'repay' | 'interest'
    opening: Decimal
    principal: Decimal
    interest: 'Decimal | None'
    payment: 'Decimal | None'
    closing: Decimal
    rate_pct: 'Decimal | None'
    basis: str = 'schedule'          # 'limit' = interest projected on the limit (no actual balance recorded)


def _rates(facility):
    """The facility's reference-rate rows, oldest first (one query)."""
    return list(FacilityRate.objects.filter(facility=facility).order_by('effective_from'))


def rate_on(facility, day, rates=None):
    """Annual rate (percent) in force on `day`; None when a floating facility has no rate row yet.
    `rates` = the facility's rows from _rates(); loaded here when omitted (one query per call)."""
    if facility.rate_type == 'fixed':
        return facility.fixed_rate
    if rates is None:
        rates = _rates(facility)
    row = None
    for r in rates:                               # ascending: the last one on/before `day` wins
        if r.effective_from <= day:
            row = r
        else:
            break
    if row is None or facility.margin is None:
        return None
    return row.reference_rate + facility.margin


def _add_months(base, k, day):
    """The month k months after `base`'s month, on `day` clamped to the month length."""
    idx = base.year * 12 + (base.month - 1) + k
    y, m = divmod(idx, 12)
    m += 1
    return date(y, m, min(day, calendar.monthrange(y, m)[1]))


def _interest(opening, rate):
    return None if rate is None else q2(opening * rate / Decimal(1200))


def _annuity_payment(balance, rate, n):
    r = rate / Decimal(1200)
    return q2(balance * r / (1 - (1 + r) ** -n))


def _term_loan(f, rates):
    if not f.tenor_months or f.principal is None:
        return []
    tenor, grace = f.tenor_months, f.grace_months
    repay_n = tenor - grace
    balance = q2(f.principal)
    out, pmt, prev_rate, step = [], None, object(), q2(balance / repay_n) if repay_n > 0 else ZERO
    for k in range(1, tenor + 1):
        day = _add_months(f.start, k, f.payment_day)
        rate = rate_on(f, day, rates)
        interest = _interest(balance, rate)
        if k <= grace:
            principal, phase = ZERO, 'grace'
        else:
            phase, i = 'repay', k - grace            # i = 1-based repay index
            left = repay_n - i + 1
            if i == repay_n:
                principal = balance                  # the last instalment clears the remainder
            elif f.repayment == 'bullet':
                principal = ZERO
            elif f.repayment == 'annuity' and rate:
                if rate != prev_rate or pmt is None:
                    pmt = _annuity_payment(balance, rate, left)
                principal = min(max(pmt - interest, ZERO), balance)
            elif f.repayment == 'annuity':
                principal = q2(balance / left)       # zero / unknown rate: equal principal
            else:
                principal = min(step, balance)
        prev_rate = rate
        payment = principal if interest is None else q2(principal + interest)
        closing = balance - principal
        out.append(Instalment(k, day, phase, balance, principal, interest, payment, closing, rate))
        balance = closing
    return out


def _interest_only(f, rates):
    last = (FacilityMonth.objects.filter(facility=f).order_by('-year', '-month').first())
    balance = q2(last.drawn_balance if last is not None else f.limit)
    basis = 'balance' if last is not None else 'limit'
    today = timezone.localdate()
    base = max(today, f.start)
    # with a tenor the projection stops at the end of it (start + tenor); without one it runs 12 months
    end = _add_months(f.start, f.tenor_months, f.payment_day) if f.tenor_months else None
    out = []
    for k in range(1, (f.tenor_months or 12) + 1):
        day = _add_months(base, k, f.payment_day)
        if end is not None and day > end:
            break
        rate = rate_on(f, day, rates)
        interest = _interest(balance, rate)
        out.append(Instalment(k, day, 'interest', balance, ZERO, interest, interest, balance, rate, basis))
    return out


def schedule(facility, *, until=None):
    rates = _rates(facility) if facility.rate_type == 'floating' else []   # loaded once per call
    rows = _term_loan(facility, rates) if facility.kind == 'term_loan' else _interest_only(facility, rates)
    return [r for r in rows if until is None or r.date <= until]


def due_between(start, end):
    """Instalments of ACTIVE facilities dated within [start, end] (and not after the facility's closed_on).
    `amount` is the payment (the interest when there is no payment); None when the interest is unknown
    (floating, no rate row yet) - a term loan's principal alone is never reported as the instalment.
    `basis` is 'limit' when the interest is projected on the limit for want of a recorded balance."""
    out = []
    for f in Facility.objects.filter(status='active').order_by('code'):
        for r in schedule(f, until=end):
            if r.date < start:
                continue
            if f.closed_on is not None and r.date > f.closed_on:
                continue
            amount = None if r.interest is None else (r.payment if r.payment is not None else r.interest)
            out.append({'facility_id': f.id, 'code': f.code, 'lender': f.lender, 'n': r.n, 'date': r.date,
                        'amount': amount, 'phase': r.phase, 'basis': r.basis})
    return out


# ── Writes (every one audited with before/after) ─────────────────────────────────────────────────

FACILITY_FIELDS = ['code', 'lender', 'kind', 'limit', 'principal', 'rate_type', 'fixed_rate', 'margin',
                   'start', 'tenor_months', 'grace_months', 'repayment', 'payment_day', 'upfront_fee',
                   'annual_fee_pct', 'collateral_note', 'status', 'closed_on', 'dscr_min', 'debt_ebitda_max',
                   'utilisation_max_pct', 'note']
MONTH_FIELDS = ['drawn_balance', 'interest', 'principal_paid', 'fees', 'note']
AMOUNT_FIELDS = ['drawn_balance', 'interest', 'principal_paid', 'fees']


def _snap(obj, fields):
    """Field dict with Decimals/dates as strings (JSON-safe audit payload)."""
    return {f: (None if getattr(obj, f) is None else str(getattr(obj, f))) for f in fields}


def save_facility(data, *, by, pk=None) -> Facility:
    """Create (pk None) or edit a facility: full_clean, save, one bi_facility_changed audit row."""
    f = Facility.objects.get(pk=pk) if pk is not None else Facility()
    before = _snap(f, FACILITY_FIELDS) if pk is not None else None
    for k, v in data.items():
        if k in FACILITY_FIELDS:
            setattr(f, k, v)
    f.entered_by = _staff_audit(by)
    f.full_clean()
    with transaction.atomic():
        f.save()
        f.refresh_from_db()                  # canonical 2dp/4dp values for the after-snapshot
        AuditLog.log('bi_facility_changed', user=_staff_audit(by), obj=f, old_data=before,
                     new_data=_snap(f, FACILITY_FIELDS), note=f.code)
    return f


def save_rate(facility, effective_from, reference_rate, *, by, note='') -> FacilityRate:
    ref = Decimal(str(reference_rate)).quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP)
    old = FacilityRate.objects.filter(facility=facility, effective_from=effective_from).first()
    before = {'reference_rate': str(old.reference_rate), 'note': old.note} if old else None
    with transaction.atomic():
        rate, _ = FacilityRate.objects.update_or_create(
            facility=facility, effective_from=effective_from,
            defaults={'reference_rate': ref, 'note': (note or '')[:255]})
        AuditLog.log('bi_facility_rate_changed', user=_staff_audit(by), obj=rate, old_data=before,
                     new_data={'reference_rate': str(ref), 'note': rate.note},
                     extra={'facility': facility.code, 'effective_from': str(effective_from)},
                     note=facility.code)
    return rate


def delete_rate(rate, *, by):
    with transaction.atomic():
        AuditLog.log('bi_facility_rate_changed', user=_staff_audit(by), obj=rate,
                     old_data={'reference_rate': str(rate.reference_rate), 'note': rate.note},
                     new_data=None,
                     extra={'facility': rate.facility.code, 'effective_from': str(rate.effective_from),
                            'deleted': True},
                     note=rate.facility.code)
        rate.delete()


def _check_period(year, month):
    year, month = int(year), int(month)
    if not 1 <= month <= 12:
        raise FigureError('الشهر يجب أن يكون من 1 إلى 12')
    if not 1990 <= year <= 2200:
        raise FigureError('السنة غير صالحة')
    return year, month


def _month_values(values):
    out = {}
    if any(values.get(k) not in (None, '') for k in AMOUNT_FIELDS) and values.get('drawn_balance') in (None, ''):
        raise FigureError('الرصيد المسحوب مطلوب')
    for k in AMOUNT_FIELDS:
        if k in values and values[k] not in (None, ''):
            v = money(values[k])
            if v < 0:
                raise FigureError('لا يمكن إدخال رقم سالب')
            out[k] = v
    if 'note' in values:
        out['note'] = (values['note'] or '')[:255]
    return out


def _upsert_month(facility, year, month, vals, by, source):
    """Upsert one FacilityMonth. Returns (row, before_snapshot_or_None)."""
    old = FacilityMonth.objects.filter(facility=facility, year=year, month=month).first()
    before = _snap(old, MONTH_FIELDS) if old else None
    row, _ = FacilityMonth.objects.update_or_create(
        facility=facility, year=year, month=month,
        defaults={**vals, 'source': source, 'entered_by': _staff_audit(by)})
    return row, before


def save_month(facility, year, month, values, *, by, source='manual') -> FacilityMonth:
    year, month = _check_period(year, month)
    vals = _month_values(values)
    with transaction.atomic():
        row, before = _upsert_month(facility, year, month, vals, by, source)
        AuditLog.log('bi_facility_month_changed', user=_staff_audit(by), obj=row, old_data=before,
                     new_data=_snap(row, MONTH_FIELDS),
                     extra={'facility': facility.code, 'year': year, 'month': month, 'source': source},
                     note=f'{facility.code} {year}-{month:02d}')
    return row


# ── Excel template + upload ──────────────────────────────────────────────────────────────────────

TEMPLATE_COLUMNS = ['code', 'year', 'month', 'drawn_balance', 'interest', 'principal_paid', 'fees', 'note']


def template_xlsx(year) -> bytes:
    year = int(year)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'facility_months'
    ws.append(TEMPLATE_COLUMNS)
    for f in Facility.objects.order_by('code'):
        for m in range(1, 13):
            if in_force(f, year, m):
                ws.append([f.code, year, m])
    ws.column_dimensions['A'].width = 24
    buf = io.BytesIO()
    neutralise_formulas(wb).save(buf)
    return buf.getvalue()


def _int_cell(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, str):
        v = v.strip()
        return int(v) if v.isdigit() else None
    if isinstance(v, (int, float)) and int(v) == v:
        return int(v)
    return None


def load_xlsx(file, *, by) -> dict:
    """Validate the whole file first; save (source 'upload') in one transaction only when it is clean.
    One bi_facility_upload audit row, no per-row rows."""
    try:
        wb = openpyxl.load_workbook(file, data_only=True)
    except Exception:
        return {'ok': False, 'errors': [{'row': 0, 'message': 'الملف ليس ملف إكسل صالحاً'}]}
    rows = list(wb.worksheets[0].iter_rows())
    hdr = next((i for i, r in enumerate(rows) if r and r[0].value == 'code'), None)
    if hdr is None:
        return {'ok': False, 'errors': [{'row': 1, 'message': 'صف العناوين (code) غير موجود'}]}
    cols = {str(c.value).strip(): c.column - 1 for c in rows[hdr] if c.value is not None}
    missing = [c for c in TEMPLATE_COLUMNS if c not in cols]
    if missing:
        return {'ok': False, 'errors': [{'row': hdr + 1, 'message': 'أعمدة ناقصة: ' + ', '.join(missing)}]}
    known = {f.code: f for f in Facility.objects.all()}
    errors, items, seen = [], [], set()

    def cell(r, name):
        i = cols[name]
        return r[i].value if i < len(r) else None

    for r in rows[hdr + 1:]:
        rown = r[0].row if r else 0
        code = cell(r, 'code')
        if code is None or str(code).strip() == '':
            continue
        amounts = {k: cell(r, k) for k in AMOUNT_FIELDS}
        if all(v is None or str(v).strip() == '' for v in amounts.values()):
            continue                                   # a template row nobody filled in
        code = str(code).strip()
        if code not in known:
            errors.append({'row': rown, 'message': f'تسهيل غير معروف: {code}'})
            continue
        year, month = _int_cell(cell(r, 'year')), _int_cell(cell(r, 'month'))
        if year is None or month is None or not 1990 <= year <= 2200:
            errors.append({'row': rown, 'message': 'السنة أو الشهر غير صالح'})
            continue
        if not 1 <= month <= 12:
            errors.append({'row': rown, 'message': 'الشهر يجب أن يكون من 1 إلى 12'})
            continue
        if (code, year, month) in seen:
            errors.append({'row': rown, 'message': f'تكرار: {code} {year}-{month:02d}'})
            continue
        seen.add((code, year, month))
        try:
            # the upload replaces the whole row exactly like the PUT: a blank amount is 0, a blank note is ''
            vals = _month_values({**{k: (v if v is not None and str(v).strip() != '' or k == 'drawn_balance' else '0')
                                     for k, v in amounts.items()},
                                  'note': str(cell(r, 'note') or '')})
        except FigureError as e:
            errors.append({'row': rown, 'message': str(e)})
            continue
        items.append((known[code], year, month, vals))
    if errors:
        return {'ok': False, 'errors': errors}
    with transaction.atomic():
        overwritten = 0
        for fac, year, month, vals in items:
            _, before = _upsert_month(fac, year, month, vals, by, 'upload')
            overwritten += before is not None
        AuditLog.log('bi_facility_upload', user=_staff_audit(by), note=f'{len(items)} facility months',
                     extra={'saved': len(items), 'overwritten': overwritten, 'years': sorted({i[1] for i in items})})
    return {'ok': True, 'saved': len(items)}


def _bounds(year, month):
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def in_force(facility, year, month) -> bool:
    """In force in month M: not merely proposed, started by M's last day, not closed before M's first day."""
    first, last = _bounds(year, month)
    return (facility.status != 'proposed' and facility.start <= last
            and (facility.closed_on is None or facility.closed_on >= first))


def in_force_qs(year, month):
    first, last = _bounds(year, month)
    return (Facility.objects.exclude(status='proposed').filter(start__lte=last)
            .filter(Q(closed_on__isnull=True) | Q(closed_on__gte=first)))


def drawn_at(year, month):
    """Total drawn balance at a month end over the facilities in force that month. None when none is in
    force, or when any in-force facility has no FacilityMonth row for it (never estimated)."""
    year, month = _check_period(year, month)
    force = list(in_force_qs(year, month))
    if not force:
        return None
    rows = {m.facility_id: m.drawn_balance
            for m in FacilityMonth.objects.filter(year=year, month=month, facility__in=force)}
    if any(f.id not in rows for f in force):
        return None
    return sum((rows[f.id] for f in force), ZERO)


# ── Hand-typed "loans" rows in P-40's fixed outflows → facilities ────────────────────────────────

_OUTFLOW_FIELDS = ['label', 'category', 'amount', 'frequency', 'day_of_month', 'date', 'start', 'end', 'is_active']


def _outflow_snap(o):
    """Like _snap, but keeps the boolean (finance's cash_input_changed rows keep it as a JSON bool)."""
    snap = _snap(o, _OUTFLOW_FIELDS)
    snap['is_active'] = o.is_active
    return snap


def loan_outflows() -> list:
    """The active FixedOutflow rows of category 'loans' (candidates to convert to a facility)."""
    from apps.finance.models import FixedOutflow
    return [{'id': o.id, 'label': o.label, 'amount': o.amount, 'frequency': o.frequency,
             'start': o.start, 'end': o.end}
            for o in FixedOutflow.objects.filter(category='loans', is_active=True).order_by('label', 'id')]


def convert_loan_outflow(outflow_id, facility, *, by) -> None:
    """Retire a hand-typed loans row now that `facility` carries its schedule: is_active=False, audited twice
    (our bi_loan_outflow_converted + finance's own cash_input_changed, as P-40's edit does)."""
    from apps.finance.models import FixedOutflow, ReconAuditEvent
    if facility.status != 'active':
        raise FigureError('لا يمكن التحويل إلى تسهيل غير ساري — the facility must be active')
    with transaction.atomic():
        o = FixedOutflow.objects.select_for_update().filter(pk=outflow_id).first()
        if o is None:
            raise FigureError('البند غير موجود')
        if o.category != 'loans':
            raise FigureError('البند ليس من فئة القروض')
        if not o.is_active:
            raise FigureError('البند غير مفعّل بالفعل')
        before = _outflow_snap(o)
        o.is_active = False
        o.save(update_fields=['is_active', 'updated_at'])
        after = _outflow_snap(o)
        AuditLog.log('bi_loan_outflow_converted', user=_staff_audit(by), obj=o, old_data=before,
                     new_data={**after, 'facility': facility.code}, extra={'facility': facility.code},
                     note=f'{o.label} → {facility.code}')
        ReconAuditEvent.objects.create(
            action='cash_input_changed', before_state=before, after_state=after,
            detail=f'تحويل بند قروض إلى تسهيل {facility.code}: {o.label}', performed_by=_staff_audit(by))
