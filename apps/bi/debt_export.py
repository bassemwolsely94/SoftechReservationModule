"""The owner BI debt & cash workbook (S2): facility register + repayment schedule, the cash / working-capital
history, and the bank ratios with their breaches. Read-only; built from the same functions as the screens
(debt, working_capital, ratios), written through core/export_safety (formula-neutralised)."""
import io

import openpyxl
from openpyxl.styles import Font

from core.export_safety import neutralise_formulas

from . import debt, ratios, working_capital
from .models import Facility

SCHEDULE_CAP = 120
MISSING = '—'
REGISTER_COLUMNS = [('code', 'الكود'), ('lender', 'الجهة'), ('kind', 'النوع'), ('status', 'الحالة'),
                    ('limit', 'الحد'), ('principal', 'أصل القرض'), ('rate_type', 'نوع السعر'),
                    ('fixed_rate', 'السعر الثابت %'), ('margin', 'الهامش %'), ('start', 'البداية'),
                    ('tenor_months', 'المدة (شهر)'), ('grace_months', 'السماح (شهر)'),
                    ('repayment', 'السداد'), ('payment_day', 'يوم السداد'), ('closed_on', 'تاريخ الإغلاق'),
                    ('dscr_min', 'حد تغطية خدمة الدين'), ('debt_ebitda_max', 'حد الدين/EBITDA'),
                    ('utilisation_max_pct', 'حد الاستخدام %'), ('note', 'ملاحظة')]
SCHEDULE_COLUMNS = ['الكود', 'القسط', 'التاريخ', 'المرحلة', 'الرصيد الافتتاحي', 'الأصل', 'الفائدة', 'الدفعة',
                    'الرصيد الختامي', 'السعر %']
MONTH_NAMES = ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو', 'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر',
               'نوفمبر', 'ديسمبر']


def _bold(ws):
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)


def _register(ws):
    ws.append([label for _, label in REGISTER_COLUMNS])
    _bold(ws)
    facilities = list(Facility.objects.order_by('code'))
    for f in facilities:
        ws.append([getattr(f, 'get_%s_display' % k)() if k in ('kind', 'status', 'rate_type', 'repayment')
                   else getattr(f, k) for k, _ in REGISTER_COLUMNS])
    ws.append([])
    ws.append(['جدول السداد المتوقع (تقدير من الشروط — ليس أرقام البنك)'])
    _bold(ws)
    ws.append(SCHEDULE_COLUMNS)
    _bold(ws)
    for f in facilities:
        for i in debt.schedule(f)[:SCHEDULE_CAP]:
            ws.append([f.code, i.n, i.date, i.phase, i.opening, i.principal, i.interest, i.payment, i.closing,
                       i.rate_pct])
    ws.column_dimensions['A'].width = 24
    ws.column_dimensions['B'].width = 24


def _entry(e):
    return (None, '') if e is None else (e['amount'], e['source'] + (' (مبدئي)' if e['provisional'] else ''))


def _cash(ws, year):
    cols = ['الشهر', 'النقدية أول الشهر', 'النقدية', 'المصدر', 'المخزون', 'المصدر', 'العملاء', 'المصدر',
            'الموردون', 'المصدر', 'أيام المخزون', 'أيام التحصيل', 'أيام السداد', 'دورة النقد']
    ws.append(cols)
    _bold(ws)
    for m in working_capital.year_rows(year)['months']:
        opening = m['cash_open']['amount'] if m['cash_open'] else None
        row = [MONTH_NAMES[m['month'] - 1], opening]
        for f in working_capital.FIELDS:
            row += list(_entry(m[f]))
        row += [m['stock_days'], m['receivable_days'], m['supplier_days'], m['cash_cycle']]
        ws.append(row)
    ws.column_dimensions['A'].width = 14


def _cell(r):
    """A Ratio as a number; a missing one as «—», a not-meaningful one as «n/m»."""
    if r.value is not None:
        return r.value
    return 'n/m' if r.reason == 'n/m' else MISSING


def _ratios(ws, year):
    cols = ['الشهر', 'EBITDA (12 شهراً)', 'خدمة الدين (12 شهراً)', 'الفوائد (12 شهراً)', 'المسحوب', 'الحدود',
            'تغطية خدمة الدين', 'تغطية الفوائد', 'الدين/EBITDA', 'الاستخدام %', 'دورة النقد', 'النسبة الجارية',
            'مخالفات']
    ws.append(cols)
    _bold(ws)
    for m in ratios.year_rows(year)['months']:
        breaches = '؛ '.join(f"{b['facility']} {b['ratio']} {b['value_exact']} / {b['limit']}"
                             for b in m['breaches'])
        ws.append([MONTH_NAMES[m['month'] - 1], m['ebitda_ttm'], m['debt_service_ttm'], m['interest_ttm'],
                   m['drawn'], m['limit'], _cell(m['dscr']), _cell(m['interest_cover']), _cell(m['debt_ebitda']),
                   _cell(m['utilisation_pct']), m['cash_cycle'], _cell(m['current_ratio']), breaches])
    ws.column_dimensions['A'].width = 14


def export_xlsx(year: int) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'التسهيلات'
    ws.sheet_view.rightToLeft = True
    _register(ws)
    for title, build in (('النقدية ورأس المال العامل', _cash), ('النسب البنكية', _ratios)):
        sheet = wb.create_sheet(title)
        sheet.sheet_view.rightToLeft = True
        build(sheet, year)
    buf = io.BytesIO()
    neutralise_formulas(wb).save(buf)
    return buf.getvalue()
