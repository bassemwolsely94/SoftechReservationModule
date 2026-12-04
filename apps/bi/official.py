"""Owner BI — official (audited / filed) figures: entry, Excel template + upload, workbook import,
balance check. Company-level. Deterministic Decimal money only (quantize 0.01 ROUND_HALF_UP, Excel
numbers via Decimal(str(value)), never float arithmetic).

Audit: every saved figure is one `bi_official_set` row with before/after (via set_figure); a whole upload
or workbook import adds ONE summary row (`bi_official_upload` / `bi_workbook_import`) with the counts."""
import io
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import openpyxl
from django.db import transaction

from apps.audit.models import AuditLog
from core.export_safety import neutralise_formulas

from .models import BiLine, OfficialFigure, ReferencePlan

TWO = Decimal('0.01')
MAX_ABS = Decimal('9999999999999999.99')          # DecimalField(18, 2)
BALANCE_TOLERANCE = Decimal('1.00')
SHEET_IS, SHEET_BS = 'قائمة الدخل', 'الميزانية'
SHEET_NABIL = 'نبيل'
NOTE_ROW = 'source_note'
PLAN_NAME = 'خطة تسهيل 20 مليون (2024)'
PLAN_ASSUMPTIONS = ('sales +30% (2025), +25% (2026), +20% (2027–2030); cost of sales 75%; '
                    'overheads = previous ÷ branches × new branches × 1.15 (1.10 from 2029); '
                    'financing costs typed; tax 22.5%; branches 6→12')

LABEL_TO_CODE = {
    'المبيعات': 'net_sales', 'تكلفة المبيعات': 'cost_of_sales', 'مجمل الربح': 'gross_profit',
    'الايرادات': 'other_revenue', 'فوائد': 'interest_income', 'ارباح وخسائر راسمالية': 'capital_gains',
    'المصاريف العمومية': 'general_expenses', 'مصاريف البيع والتوزيع': 'selling_expenses',
    'الاهلاكات': 'depreciation', 'مصاريف التشغيل': 'operating_expenses',
    'المصاريف التمويلية': 'financing_expenses', 'ضريبة دخل': 'income_tax', 'صافى الربح': 'net_profit',
}


class FigureError(ValueError):
    pass


def money(value) -> Decimal:
    """Parse an amount to Decimal(0.01). Raises FigureError on anything that is not a finite number."""
    if value is None or isinstance(value, bool):
        raise FigureError('ليس رقماً')
    try:
        d = Decimal(str(value).strip().replace(',', '')) if not isinstance(value, Decimal) else value
    except InvalidOperation:
        raise FigureError('ليس رقماً')
    if not d.is_finite():
        raise FigureError('ليس رقماً')
    # check the size BEFORE quantize: 1e30 quantized to cents overflows the context precision
    # (InvalidOperation → a 500); the model field is DecimalField(18, 2)
    if abs(d) > MAX_ABS:
        raise FigureError('الرقم كبير جداً')
    try:
        d = d.quantize(TWO, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        raise FigureError('الرقم كبير جداً')
    if abs(d) > MAX_ABS:     # 9999999999999999.995 rounds up past the field
        raise FigureError('الرقم كبير جداً')
    return d


def _staff_audit(by):
    return by if by is not None and hasattr(by, 'full_name') else None


def _line(code):
    line = BiLine.objects.filter(code=code).exclude(kind='driver').first()
    if line is None:
        raise FigureError(f'بند غير معروف: {code}')
    return line


def _write(year, period, line, amount, by, note):
    """Upsert one figure + its audit row. `amount` is already a Decimal."""
    before = OfficialFigure.objects.filter(year=year, period=period, line=line).first()
    old = str(before.amount) if before else None
    fig, _ = OfficialFigure.objects.update_or_create(
        year=year, period=period, line=line,
        defaults={'amount': amount, 'source_note': (note or '')[:255], 'entered_by': by})
    AuditLog.log('bi_official_set', user=_staff_audit(by), obj=fig,
                 old_data={'amount': old} if old is not None else None,
                 new_data={'amount': str(amount)},
                 extra={'year': year, 'period': period, 'line': line.code},
                 note=f'{line.code} {year} {period}')
    return fig


def set_figure(year, period, line_code, amount, *, by, note='') -> OfficialFigure:
    if period not in ('FY', 'H1'):
        raise FigureError('الفترة يجب أن تكون FY أو H1')
    year = int(year)
    return _write(year, period, _line(line_code), money(amount), by, note)


def clear_figure(year, period, line_code, *, by) -> bool:
    """Remove one figure (audited, before/after). False when there was nothing to remove."""
    if period not in ('FY', 'H1'):
        raise FigureError('الفترة يجب أن تكون FY أو H1')
    year, line = int(year), _line(line_code)
    fig = OfficialFigure.objects.filter(year=year, period=period, line=line).first()
    if fig is None:
        return False
    AuditLog.log('bi_official_set', user=_staff_audit(by), obj=fig,
                 old_data={'amount': str(fig.amount)}, new_data={'amount': None},
                 extra={'year': year, 'period': period, 'line': line.code, 'cleared': True},
                 note=f'{line.code} {year} {period}')
    fig.delete()
    return True


def period_note(year, period) -> str:
    """The source note of a year/period = the note of its most recently saved figure."""
    fig = (OfficialFigure.objects.filter(year=year, period=period).order_by('-updated_at', '-pk')
           .only('source_note').first())
    return fig.source_note if fig else ''


def set_period_note(year, period, note, *, by) -> int:
    """Set the source note on every figure of the year/period (one audit row). Returns how many."""
    note = (note or '')[:255]
    old = period_note(year, period)
    n = OfficialFigure.objects.filter(year=year, period=period).exclude(source_note=note).update(source_note=note)
    if n:
        AuditLog.log('bi_official_set', user=_staff_audit(by), old_data={'note': old}, new_data={'note': note},
                     extra={'year': int(year), 'period': period, 'field': 'source_note', 'figures': n},
                     note=f'note {year} {period}')
    return n


# ── Excel template + upload ──────────────────────────────────────────────────────────────────────

def template_xlsx(years) -> bytes:
    years = sorted({int(y) for y in years})
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for sheet, kind in ((SHEET_IS, 'is'), (SHEET_BS, 'bs')):
        ws = wb.create_sheet(sheet)
        ws.append(['code', 'البند'] + years)
        for line in BiLine.objects.filter(kind=kind).order_by('order'):
            ws.append([line.code, line.label_ar])
        ws.append([NOTE_ROW, 'مصدر الأرقام / ملاحظة'])
        ws.column_dimensions['A'].width = 24
        ws.column_dimensions['B'].width = 30
    buf = io.BytesIO()
    neutralise_formulas(wb).save(buf)   # line labels are typed by the accountant (lines/ API)
    return buf.getvalue()


def _year_cell(v):
    try:
        if isinstance(v, bool):
            return None
        if isinstance(v, str):
            v = v.strip()
            return int(v) if v.isdigit() else None
        if isinstance(v, (int, float)) and int(v) == v:
            return int(v)
    except (TypeError, ValueError):
        pass
    return None


def load_xlsx(file, *, by) -> dict:
    """Validate the whole file first; save (FY figures) inside one transaction only if there are no errors."""
    errors, items = [], []
    try:
        wb = openpyxl.load_workbook(file, data_only=True)
    except Exception:
        return {'saved': 0, 'errors': [{'row': 0, 'col': 0, 'message': 'الملف ليس ملف إكسل صالحاً'}]}
    known = {l.code: l for l in BiLine.objects.exclude(kind='driver')}
    found_sheet = False
    for sheet in (SHEET_IS, SHEET_BS):
        if sheet not in wb.sheetnames:
            continue
        found_sheet = True
        rows = list(wb[sheet].iter_rows())
        hdr = next((i for i, r in enumerate(rows) if r and r[0].value == 'code'), None)
        if hdr is None:
            errors.append({'row': 1, 'col': 1, 'message': f'{sheet}: صف العناوين (code) غير موجود'})
            continue
        ycols = {}
        for c in rows[hdr][2:]:
            if c.value is None:
                continue
            y = _year_cell(c.value)
            if y is None:
                errors.append({'row': c.row, 'col': c.column, 'message': 'عنوان سنة غير صالح'})
            else:
                ycols[c.column] = y
        notes = {}
        data_rows = rows[hdr + 1:]
        for r in data_rows:
            if r and r[0].value == NOTE_ROW:
                for c in r[2:]:
                    if c.column in ycols and c.value is not None:
                        notes[c.column] = str(c.value)[:255]
        for r in data_rows:
            code = r[0].value if r else None
            if code is None or code == NOTE_ROW:
                continue
            if code not in known:
                errors.append({'row': r[0].row, 'col': 1, 'message': f'بند غير معروف: {code}'})
                continue
            for c in r[2:]:
                if c.column not in ycols or c.value is None or str(c.value).strip() == '':
                    continue
                try:
                    items.append((ycols[c.column], known[code], money(c.value), notes.get(c.column, '')))
                except FigureError as e:
                    errors.append({'row': c.row, 'col': c.column, 'message': str(e)})
    if not found_sheet:
        errors.append({'row': 0, 'col': 0, 'message': f'لا يوجد ورقة «{SHEET_IS}» أو «{SHEET_BS}»'})
    if errors:
        return {'saved': 0, 'errors': errors}
    with transaction.atomic():
        for year, line, amount, note in items:
            _write(year, 'FY', line, amount, by, note)
        AuditLog.log('bi_official_upload', user=_staff_audit(by), note=f'{len(items)} figures',
                     extra={'saved': len(items), 'years': sorted({i[0] for i in items})})
    return {'saved': len(items), 'errors': []}


# ── Balance check ────────────────────────────────────────────────────────────────────────────────

def balance_status(year, period='FY') -> dict:
    lines = list(BiLine.objects.filter(kind='bs').order_by('order'))
    amounts = {f.line_id: f.amount for f in OfficialFigure.objects.filter(year=year, period=period,
                                                                          line__kind='bs')}
    tot = {'asset': Decimal('0.00'), 'liability': Decimal('0.00'), 'equity': Decimal('0.00')}
    missing = []
    for l in lines:
        if l.id in amounts:
            tot[l.bs_side] += amounts[l.id]
        else:
            missing.append(l.code)
    diff = abs(tot['asset'] - (tot['liability'] + tot['equity']))
    return {'balanced': diff <= BALANCE_TOLERANCE and not missing, 'assets': tot['asset'], 'liabilities': tot['liability'],
            'equity': tot['equity'], 'difference': diff, 'missing': missing}


# ── Owner workbook import («نبيل» sheet) ─────────────────────────────────────────────────────────

def _norm(s):
    s = re.sub(r'\s+', ' ', str(s or '')).strip()
    return s.translate(str.maketrans({'ى': 'ي', 'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ة': 'ه'}))


_NORM_LABELS = {_norm(k): v for k, v in LABEL_TO_CODE.items()}


def _header(v):
    """-> ('FY', y) | ('H1', y) | ('PLAN', y) | None"""
    if v is None:
        return None
    y = _year_cell(v)
    if y is not None:
        return ('FY', y)
    s = _norm(v)
    m = re.fullmatch(r'\*\s*(\d{4})', s)
    if m:
        return ('PLAN', int(m.group(1)))
    m = re.fullmatch(r'النصف الاول\s*(\d{4})', s)
    if m:
        return ('H1', int(m.group(1)))
    return None


def import_workbook(path, *, by) -> dict:
    """Read the cached (data_only) values of sheet «نبيل». All-or-nothing on number errors; unknown row
    labels are reported (never guessed) and skipped. Re-running updates figures and the one reference plan."""
    try:
        wb = openpyxl.load_workbook(path, data_only=True, read_only=False)
    except Exception:
        return {'saved': 0, 'plan_years': [], 'unknown_labels': [],
                'errors': [{'row': 0, 'col': 0, 'message': 'الملف ليس ملف إكسل صالحاً'}]}
    if SHEET_NABIL not in wb.sheetnames:
        return {'saved': 0, 'plan_years': [], 'unknown_labels': [],
                'errors': [{'row': 0, 'col': 0, 'message': f'الورقة «{SHEET_NABIL}» غير موجودة'}]}
    rows = list(wb[SHEET_NABIL].iter_rows())
    hdr, cols = None, {}
    for i, r in enumerate(rows[:15]):
        found = {c.column: _header(c.value) for c in r if _header(c.value)}
        if found:
            hdr, cols = i, found
            break
    if hdr is None:
        return {'saved': 0, 'plan_years': [], 'unknown_labels': [],
                'errors': [{'row': 0, 'col': 0, 'message': 'صف السنوات غير موجود'}]}
    lines = {l.code: l for l in BiLine.objects.exclude(kind='driver')}
    figs, plan, unknown, errors = [], {}, [], []
    for r in rows[hdr + 1:]:
        label = r[0].value if r else None
        if label is None or str(label).strip() == '':
            continue
        cells = [c for c in r[1:] if c.column in cols and c.value is not None and str(c.value).strip() != '']
        code = _NORM_LABELS.get(_norm(label))
        if code is None:
            if cells:
                unknown.append({'row': r[0].row, 'label': str(label).strip()})
            continue
        for c in cells:
            kind, year = cols[c.column]
            try:
                amount = money(c.value)
            except FigureError as e:
                errors.append({'row': c.row, 'col': c.column, 'message': str(e)})
                continue
            if kind == 'PLAN':
                plan.setdefault(str(year), {})[code] = str(amount)
            else:
                figs.append((year, 'FY' if kind == 'FY' else 'H1', lines[code], amount))
    if errors:
        return {'saved': 0, 'plan_years': [], 'unknown_labels': unknown, 'errors': errors}
    note = 'workbook «نبيل»'
    with transaction.atomic():
        for year, period, line, amount in figs:
            _write(year, period, line, amount, by, note)
        if plan:
            ReferencePlan.objects.update_or_create(
                name=PLAN_NAME,
                defaults={'source_file': str(path).replace('\\', '/').rsplit('/', 1)[-1][:255],
                          'years': plan, 'assumptions_text': PLAN_ASSUMPTIONS, 'imported_by': by})
        AuditLog.log('bi_workbook_import', user=_staff_audit(by), note=f'{len(figs)} figures',
                     extra={'saved': len(figs), 'plan_years': sorted(plan),
                            'years': sorted({f[0] for f in figs}), 'unknown_labels': len(unknown)})
    return {'saved': len(figs), 'plan_years': sorted(plan), 'unknown_labels': unknown, 'errors': []}
