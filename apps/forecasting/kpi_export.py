"""
KPI target-sheet Excel export  (doc 16, Phase 7)
================================================
Reproduces the owner's legacy monthly "تارجت الشهر" workbook FROM the KPI board: per-branch KPI
rows (cash / delivery / عميل دائم, credit, profit, customers, cosmetics) with achieved + target +
% + the weighted-scoring block, chain totals, the call-center section, and the management-summary
block — as LIVE Excel formulas identical to the legacy sheet.

Every number comes from ``kpi_board.board_snapshot`` — the payload the /kpi-board screen shows:
  • ACHIEVED  E/F/G (cash/delivery/عميل دائم), K (credit), Q (profit), T (customers),
              Y (cosmetics) ← KpiActualRollup through the last FULL day of data (data_through)
  • TARGETS   I (cash+del), L (credit), R (profit), U (customers), Z (cosmetics) ← the APPROVED
              SalesTargets (committed from /forecast-scenarios or edited on the board), as is
  • H1 (days elapsed) = the snapshot's days_elapsed, so the to-date target = target ÷ E1 × H1
    is the screen's «حتى تاريخه» to the piastre.
The header states «البيانات حتى <date>» and that the targets are the approved ones.

Optional reconciliation sheet(s) read the owner's own legacy workbook(s) and diff the achieved
values against our rollups. Read-only: never writes to SOFTECH. Deterministic (no LLM).
"""
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .models import KpiActualRollup as K


# ── styling ──────────────────────────────────────────────────────────────────
_THIN = Side(style='thin', color='B0B0B0')
BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
HDR_FILL = PatternFill('solid', fgColor='022871')          # brand navy
SUB_FILL = PatternFill('solid', fgColor='DCE6F1')
TGT_FILL = PatternFill('solid', fgColor='FFF2CC')           # target rows (soft gold)
TOTAL_FILL = PatternFill('solid', fgColor='E2EFDA')
CC_FILL = PatternFill('solid', fgColor='FCE4D6')
HDR_FONT = Font(bold=True, color='FFFFFF', size=10)
BOLD = Font(bold=True, size=10)
CTR = Alignment(horizontal='center', vertical='center', wrap_text=True)
RIGHT = Alignment(horizontal='right', vertical='center')
MONEY = '#,##0'
PCT = '0.0%'

# Fixed cells of the owner's OLD legacy workbooks (read by the reconciliation sheet only).
LEGACY_TARGET_ROWS = [8, 10, 12, 14, 16]     # المطلوب rows (one per branch)
LEGACY_ACH_ROWS = [9, 11, 13, 15, 17]        # المحقق rows


class KpiLayout:
    """Row geometry of the OUTPUT sheet for n branch blocks (2 rows each from row 8), then
    the totals, the call-center block and the management block. Never fewer than the legacy
    five slots, so a network of ≤5 branches keeps the legacy sheet's exact rows
    (8..17 / 18 / 19 / 21 / 22 / 23 / 24..28); a 6th branch shifts everything below by 2."""
    FIRST_ROW = 8
    MIN_SLOTS = 5

    def __init__(self, n_branches):
        self.slots = max(int(n_branches), self.MIN_SLOTS)
        end = self.FIRST_ROW + 2 * self.slots          # 18 with five slots
        self.total_tgt_row = end
        self.total_ach_row = end + 1
        self.cc_label_row = end + 3
        self.cc_tgt_row = end + 4
        self.cc_ach_row = end + 5
        self.mgmt_net_row = end + 6                    # الصافى للادارة
        self.mgmt_target_row = end + 7                 # التارجت الكلى
        self.mgmt_ratio_row = end + 8                  # نسبة التحقيق الصافى
        self.mgmt_weight_row = end + 9                 # الوزن النسبى
        self.mgmt_weighted_row = end + 10              # نسبة التحقيق بالوزن النسبى

    def target_row(self, i):
        return self.FIRST_ROW + 2 * i

    def ach_row(self, i):
        return self.FIRST_ROW + 2 * i + 1

    @property
    def target_rows(self):
        return [self.target_row(i) for i in range(self.slots)]

    @property
    def ach_rows(self):
        return [self.ach_row(i) for i in range(self.slots)]


# Weight cells (branch score): Cash .5 / Credit .1 / Profit .1 / PIC .05 / Cosm .1 / chain-cash .15
WEIGHTS = {'AC': 0.5, 'AD': 0.1, 'AE': 0.1, 'AF': 0.05, 'AG': 0.1, 'AH': 0.15}


def _roll(branch_id, year, month, metric, *, crew_id=None):
    """One rollup value — a branch's, or the call-center crew's when crew_id is given (the
    reconciliation sheet's «النظام الجديد» column)."""
    who = {'crew_id': crew_id} if crew_id is not None else {'branch_id': branch_id}
    r = K.objects.filter(year=year, month=month, metric=metric, **who).first()
    return Decimal(r.value) if r else Decimal('0')


# ── month label (Arabic) ─────────────────────────────────────────────────────
_AR_MONTHS = ['', 'يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو',
              'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر']


# ── one faithful replica sheet of the board snapshot ─────────────────────────
_SHEET_METRICS = {'I': K.M_CASH_DELIVERY, 'L': K.M_CREDIT, 'R': K.M_GROSS_PROFIT,
                  'U': K.M_CUSTOMERS, 'Z': K.M_BEAUTY}      # target column → board metric


def _money(v):
    """A figure exactly as the board holds it (2 dp) — the cell's #,##0 format shows the whole
    number the screen shows, and the % formulas divide the same exact values the screen does."""
    return 0 if v is None else round(float(v), 2)


def _write_model_sheet(ws, snap):
    year, month = snap['year'], snap['month']
    days = snap['days_total']
    branches = snap['branches']
    L = KpiLayout(len(branches))

    def put(coord, value, *, fmt=None, font=None, fill=None, align=None, border=True):
        c = ws[coord]
        c.value = value
        if fmt:
            c.number_format = fmt
        if font:
            c.font = font
        if fill:
            c.fill = fill
        if align:
            c.alignment = align
        if border:
            c.border = BORDER
        return c

    # row 1 — day knobs (H1 = the days the figures cover: through the last FULL day)
    put('D1', 'عدد ايام الشهر كله', font=BOLD, align=RIGHT, border=False)
    put('E1', days, font=BOLD, align=CTR)
    put('G1', 'تاريخ اليوم فى الشهر المحسوب عليه', font=BOLD, align=RIGHT, border=False)
    put('H1', snap['days_elapsed'], font=BOLD, align=CTR)

    # rows 3–4 — what the file is: the same cut-off and targets as the screen
    through = snap.get('data_through') or '—'
    put('C3', f'البيانات حتى {through} (آخر يوم مكتمل — لا يدخل اليوم الجارى)  ·  Data through {through}',
        font=BOLD, align=RIGHT, border=False)
    put('C4', 'الأهداف: المعتمدة من سيناريوهات التنبؤ / الأهداف البيعية  ·  Targets: approved',
        align=RIGHT, border=False)
    put('C5', f'تارجت مبيعات الفروع صيدليات الرزيقى عن شهر {_AR_MONTHS[month]} {year}  —  [الأهداف المعتمدة]',
        font=BOLD, align=RIGHT, border=False)
    put('AC5', 'التحقيقات بالوزن النسبى', font=BOLD, align=CTR, fill=SUB_FILL)
    put('C6', f'01-{month}-{year}/{days}-{month}-{year}', align=RIGHT, border=False)

    # row 6 weighted-score headers
    for coord, txt in [('AB6', 'تصنيف النسب'), ('AC6', 'Cash'), ('AD6', 'Credit'),
                       ('AE6', 'Profit Factor'), ('AF6', 'PIC'), ('AG6', 'Cosm+O'),
                       ('AH6', 'نقدى الفروع'), ('AI6', 'Total'), ('AK6', 'عدد الايام')]:
        put(coord, txt, font=HDR_FONT, fill=HDR_FILL, align=CTR)

    # row 7 header labels
    h7 = {'A7': 'الاجمالى الشهر', 'C7': 'الكود', 'D7': 'حجم مبيعات', 'E7': 'cash', 'F7': 'delivery',
          'G7': 'عميل دائم', 'H7': 'اجمالى cash+delivery خلال الفترة', 'I7': 'المطلوب خلال المدة cash+delivery',
          'J7': 'الاجمالى cash+delivery', 'K7': 'credit', 'L7': 'credit', 'M7': 'الاجمالى credit',
          'N7': 'التارجت المحقق لكل فرع خلال الفترة', 'O7': 'التارجت لكل فرع خلال الفترة', 'P7': 'الاجمالى التارجت',
          'Q7': 'معامل الربحية', 'R7': 'معامل الربحية', 'S7': 'الاجمالى معامل الربحية', 'T7': 'المحقق العملاء',
          'U7': 'العملاء', 'V7': 'اجمالى العملاء', 'W7': 'cosmetics', 'X7': 'others', 'Y7': 'اجمالى cos+other',
          'Z7': 'المطلوب Cosmetics+OTHERS', 'AA7': 'الاجمالى cosm+other', 'AB7': 'نسبة الوزن النسبى'}
    for coord, txt in h7.items():
        put(coord, txt, font=HDR_FONT, fill=HDR_FILL, align=CTR)
    for coord, w in WEIGHTS.items():
        put(f'{coord}7', w, font=HDR_FONT, fill=HDR_FILL, align=CTR, fmt='0.00')
    put('AI7', '=SUM(AC7:AH7)', font=HDR_FONT, fill=HDR_FILL, align=CTR, fmt='0.00')
    put('AK7', '=E1', font=BOLD, align=CTR)

    # ── branch blocks ────────────────────────────────────────────────────────
    for i, b in enumerate(branches):
        rt, ra = L.target_row(i), L.ach_row(i)
        c = b['cells']
        split = b.get('split') or {}
        # the approved full-month targets, exactly as approved (no re-rounding)
        tgt = {col: _money(c[m]['target']) for col, m in _SHEET_METRICS.items()}
        put(f'A{rt}', 'cash', align=CTR, fill=TGT_FILL)
        put(f'C{rt}', b['code'], align=CTR, font=BOLD, fill=TGT_FILL)
        put(f'D{rt}', b['name'], align=RIGHT, font=BOLD, fill=TGT_FILL)
        put(f'I{rt}', tgt['I'], fmt=MONEY, fill=TGT_FILL)
        put(f'J{rt}', f'=I{rt}/$E$1', fmt=MONEY, fill=TGT_FILL)
        put(f'L{rt}', tgt['L'], fmt=MONEY, fill=TGT_FILL)
        put(f'O{rt}', f'=I{rt}+L{rt}', fmt=MONEY, fill=TGT_FILL)
        put(f'R{rt}', tgt['R'], fmt=MONEY, fill=TGT_FILL)
        put(f'U{rt}', tgt['U'], fmt=MONEY, fill=TGT_FILL)
        put(f'Z{rt}', tgt['Z'], fmt=MONEY, fill=TGT_FILL)
        put(f'AB{rt}', b['name'], align=RIGHT, font=BOLD, fill=TGT_FILL)
        # achieved row — the board's actuals; E+F+G is the board's cash+delivery: any amount on a
        # channel outside the three sub-buckets is added to «cash» so H never differs from it
        cash_del = _money(c[K.M_CASH_DELIVERY]['actual'])
        dlv, reg = _money(split.get(K.M_DELIVERY)), _money(split.get(K.M_REGULAR))
        cash = round(cash_del - dlv - reg, 2)
        put(f'A{ra}', 'delivery', align=CTR)
        put(f'D{ra}', 'المحقق', align=CTR, font=BOLD)
        put(f'E{ra}', cash, fmt=MONEY)
        put(f'F{ra}', dlv, fmt=MONEY)
        put(f'G{ra}', reg, fmt=MONEY)
        put(f'H{ra}', f'=E{ra}+F{ra}+G{ra}', fmt=MONEY)
        put(f'I{ra}', f'=I{rt}/$E$1*$H$1', fmt=MONEY)
        put(f'J{ra}', f'=H{ra}/I{ra}', fmt=PCT)
        put(f'K{ra}', _money(c[K.M_CREDIT]['actual']), fmt=MONEY)
        put(f'L{ra}', f'=L{rt}/$E$1*$H$1', fmt=MONEY)
        put(f'M{ra}', f'=K{ra}/L{ra}', fmt=PCT)
        put(f'N{ra}', f'=H{ra}+K{ra}', fmt=MONEY)
        put(f'O{ra}', f'=I{ra}+L{ra}', fmt=MONEY)
        put(f'P{ra}', f'=N{ra}/O{ra}', fmt=PCT)
        put(f'Q{ra}', _money(c[K.M_GROSS_PROFIT]['actual']), fmt=MONEY)
        put(f'R{ra}', f'=R{rt}/$E$1*$H$1', fmt=MONEY)
        put(f'S{ra}', f'=Q{ra}/R{ra}', fmt=PCT)
        put(f'T{ra}', _money(c[K.M_CUSTOMERS]['actual']), fmt=MONEY)
        put(f'U{ra}', f'=U{rt}/$E$1*$H$1', fmt=MONEY)
        put(f'V{ra}', f'=T{ra}/U{ra}', fmt=PCT)
        put(f'Y{ra}', _money(c[K.M_BEAUTY]['actual']), fmt=MONEY)
        put(f'Z{ra}', f'=Z{rt}/$E$1*$H$1', fmt=MONEY)
        put(f'AA{ra}', f'=Y{ra}/Z{ra}', fmt=PCT)
        put(f'AB{ra}', 'المحقق', align=CTR, font=BOLD)
        put(f'AC{ra}', f'=$AC$7*$J{ra}', fmt=PCT)
        put(f'AD{ra}', f'=$AD$7*$M{ra}', fmt=PCT)
        put(f'AE{ra}', f'=$AE$7*$S{ra}', fmt=PCT)
        put(f'AF{ra}', f'=IF(($AF$7*$V{ra})>$AF$7,$AF$7,($AF$7*$V{ra}))', fmt=PCT)
        put(f'AG{ra}', f'=IF(($AG$7*$AA{ra})>$AG$7,$AG$7,($AG$7*$AA{ra}))', fmt=PCT)
        put(f'AH{ra}', f'=$AH$7*$J${L.total_ach_row}', fmt=PCT)
        put(f'AI{ra}', f'=SUM(AC{ra}:AH{ra})', fmt=PCT, font=BOLD)

    # ── totals rows ──────────────────────────────────────────────────────────
    tr, ar = L.total_tgt_row, L.total_ach_row
    tsum = lambda col: '+'.join(f'{col}{r}' for r in L.target_rows)
    asum = lambda col: '+'.join(f'{col}{r}' for r in L.ach_rows)
    put(f'B{tr}', 'اجمالى الفروع', font=BOLD, align=RIGHT, fill=TOTAL_FILL)
    chain = set(snap.get('chain_target_metrics') or [])
    for col in ('I', 'L', 'O', 'R', 'U', 'Z'):
        metric = _SHEET_METRICS.get(col)
        if metric in chain:     # a chain-scope target: the board's total uses it, not the sum
            put(f'{col}{tr}', _money(snap['totals'][metric]['target']), fmt=MONEY, font=BOLD,
                fill=TOTAL_FILL)
        else:
            put(f'{col}{tr}', f'={tsum(col)}', fmt=MONEY, font=BOLD, fill=TOTAL_FILL)
    put(f'AB{tr}', 'إجمالى الفروع', font=BOLD, align=RIGHT, fill=TOTAL_FILL)

    put(f'B{ar}', 'اجمالى المحقق', font=BOLD, align=RIGHT, fill=TOTAL_FILL)
    put(f'H{ar}', f'={asum("H")}', fmt=MONEY, font=BOLD, fill=TOTAL_FILL)
    put(f'I{ar}', (f'=I{tr}/$E$1*$H$1' if _SHEET_METRICS['I'] in chain
                       else f'={asum("I")}'), fmt=MONEY, fill=TOTAL_FILL)
    put(f'J{ar}', f'=H{ar}/I{ar}', fmt=PCT, font=BOLD, fill=TOTAL_FILL)
    put(f'K{ar}', f'={asum("K")}', fmt=MONEY, font=BOLD, fill=TOTAL_FILL)
    put(f'L{ar}', (f'=L{tr}/$E$1*$H$1' if _SHEET_METRICS['L'] in chain
                       else f'={asum("L")}'), fmt=MONEY, fill=TOTAL_FILL)
    put(f'M{ar}', f'=K{ar}/L{ar}', fmt=PCT, font=BOLD, fill=TOTAL_FILL)
    put(f'N{ar}', f'={asum("N")}', fmt=MONEY, font=BOLD, fill=TOTAL_FILL)
    put(f'O{ar}', f'={asum("O")}', fmt=MONEY, fill=TOTAL_FILL)
    put(f'P{ar}', f'=N{ar}/O{ar}', fmt=PCT, font=BOLD, fill=TOTAL_FILL)
    put(f'Q{ar}', f'={asum("Q")}', fmt=MONEY, font=BOLD, fill=TOTAL_FILL)
    put(f'R{ar}', (f'=R{tr}/$E$1*$H$1' if _SHEET_METRICS['R'] in chain
                       else f'={asum("R")}'), fmt=MONEY, fill=TOTAL_FILL)
    put(f'S{ar}', f'=Q{ar}/R{ar}', fmt=PCT, font=BOLD, fill=TOTAL_FILL)
    put(f'T{ar}', f'={asum("T")}', fmt=MONEY, font=BOLD, fill=TOTAL_FILL)
    put(f'U{ar}', (f'=U{tr}/$E$1*$H$1' if _SHEET_METRICS['U'] in chain
                       else f'={asum("U")}'), fmt=MONEY, fill=TOTAL_FILL)
    put(f'V{ar}', f'=T{ar}/U{ar}', fmt=PCT, font=BOLD, fill=TOTAL_FILL)
    put(f'Y{ar}', f'={asum("Y")}', fmt=MONEY, font=BOLD, fill=TOTAL_FILL)
    put(f'Z{ar}', (f'=Z{tr}/$E$1*$H$1' if _SHEET_METRICS['Z'] in chain
                       else f'={asum("Z")}'), fmt=MONEY, fill=TOTAL_FILL)
    put(f'AA{ar}', f'=Y{ar}/Z{ar}', fmt=PCT, font=BOLD, fill=TOTAL_FILL)
    put(f'AB{ar}', 'المحقق', font=BOLD, align=CTR, fill=TOTAL_FILL)
    put(f'AC{ar}', f'=$AC$7*$J{ar}', fmt=PCT, fill=TOTAL_FILL)
    put(f'AD{ar}', f'=$AD$7*$M{ar}', fmt=PCT, fill=TOTAL_FILL)
    put(f'AE{ar}', f'=$AE$7*$S{ar}', fmt=PCT, fill=TOTAL_FILL)
    put(f'AF{ar}', f'=IF(($AF$7*$V{ar})>$AF$7,$AF$7,($AF$7*$V{ar}))', fmt=PCT, fill=TOTAL_FILL)
    put(f'AG{ar}', f'=IF(($AG$7*$AA{ar})>$AG$7,$AG$7,($AG$7*$AA{ar}))', fmt=PCT, fill=TOTAL_FILL)
    put(f'AH{ar}', f'=$AH$7*$J${ar}', fmt=PCT, fill=TOTAL_FILL)
    put(f'AI{ar}', f'=SUM(AC{ar}:AH{ar})', fmt=PCT, font=BOLD, fill=TOTAL_FILL)

    # ── call center section ──────────────────────────────────────────────────
    _write_cc_block(put, snap, L)
    # ── management summary block ─────────────────────────────────────────────
    _write_mgmt_block(ws, put, L)

    # column widths (mirror legacy, approximately)
    widths = {'A': 11, 'B': 15, 'C': 7, 'D': 20, 'E': 14, 'F': 13, 'G': 13, 'H': 15,
              'I': 14, 'J': 9, 'K': 14, 'L': 14, 'M': 9, 'N': 15, 'O': 14, 'P': 9,
              'Q': 13, 'R': 13, 'S': 9, 'T': 11, 'U': 11, 'V': 9, 'W': 12, 'X': 11,
              'Y': 13, 'Z': 14, 'AA': 9, 'AB': 20, 'AC': 10, 'AD': 10, 'AE': 10,
              'AF': 10, 'AG': 10, 'AH': 11, 'AI': 10, 'AJ': 10, 'AK': 12}
    for col, w in widths.items():
        ws.column_dimensions[col].width = w
    ws.sheet_view.rightToLeft = True
    ws.freeze_panes = 'A8'


def _write_cc_block(put, snap, L):
    """The call-center block from the snapshot's call_center (approved crew targets, the crew
    rows' actuals). Its to-date targets use H1 — or the crew rows' own day count when those were
    built through a different day than the branches (the board paces each block to its rows)."""
    lr, t_r, a_r = L.cc_label_row, L.cc_tgt_row, L.cc_ach_row     # 21 / 22 / 23 with ≤5 branches
    cc = snap.get('call_center')
    cells = (cc or {}).get('cells') or {}
    for col, txt in [('W', 'المبيعات'), ('X', 'الربحية'), ('Y', 'التجميل'),
                     ('Z', 'عدد العملاء'), ('AA', 'عدد المكالمات'), ('AC', 'الاجمالى'),
                     ('AG', 'Cash'), ('AH', 'Credit'), ('AI', 'Profit Factor'),
                     ('AJ', 'PIC'), ('AK', 'Cosm+O')]:
        put(f'{col}{lr}', txt, font=HDR_FONT, fill=HDR_FILL, align=CTR)

    def tgt(metric):
        return _money((cells.get(metric) or {}).get('target'))

    def act(metric):
        return _money((cells.get(metric) or {}).get('actual'))

    days = '$H$1'
    if cc and cc.get('days_elapsed') != snap['days_elapsed']:
        days = str(cc.get('days_elapsed') or 0)
    put(f'C{t_r}', 1, align=CTR, fill=CC_FILL)
    put(f'D{t_r}', 'call center', font=BOLD, align=CTR, fill=CC_FILL)
    put(f'E{t_r}', 'الاجمالى المبيعات', align=RIGHT, fill=CC_FILL)
    put(f'F{t_r}', tgt(K.M_CASH_DELIVERY), fmt=MONEY, fill=CC_FILL)
    put(f'H{t_r}', 'الربحية', align=RIGHT, fill=CC_FILL)
    put(f'I{t_r}', tgt(K.M_GROSS_PROFIT), fmt=MONEY, fill=CC_FILL)
    put(f'K{t_r}', 'التجميل', align=RIGHT, fill=CC_FILL)
    put(f'L{t_r}', tgt(K.M_BEAUTY), fmt=MONEY, fill=CC_FILL)
    put(f'N{t_r}', 'عدد العملاء', align=RIGHT, fill=CC_FILL)
    put(f'O{t_r}', tgt(K.M_CUSTOMERS), fmt=MONEY, fill=CC_FILL)
    put(f'Q{t_r}', 'عدد المكالمات', align=RIGHT, fill=CC_FILL)
    put(f'R{t_r}', tgt(K.M_CALL_COUNT), fmt=MONEY, fill=CC_FILL)
    put(f'U{t_r}', 0, align=CTR, fill=CC_FILL)
    for col, w in [('W', 0.5), ('X', 0.1), ('Y', 0.15), ('Z', 0.1), ('AA', 0.15)]:
        put(f'{col}{t_r}', w, align=CTR, fmt='0.00', fill=CC_FILL)
    # management achievers (targets row, AG..AK)
    put(f'AF{t_r}', 'إجمالى الفروع المحققة', font=BOLD, align=RIGHT, fill=SUB_FILL)
    _mgmt_branch_formula(put, t_r, L, achieved=True)
    a, g = a_r, t_r
    put(f'D{a}', 'المحقق', align=CTR, font=BOLD)
    put(f'E{a}', act(K.M_CASH_DELIVERY), fmt=MONEY)
    put(f'F{a}', f'=F{g}/$E$1*{days}', fmt=MONEY)
    put(f'G{a}', f'=E{a}/F{a}', fmt=PCT)
    put(f'H{a}', act(K.M_GROSS_PROFIT), fmt=MONEY)
    put(f'I{a}', f'=I{g}/$E$1*{days}', fmt=MONEY)
    put(f'J{a}', f'=H{a}/I{a}', fmt=PCT)
    put(f'K{a}', act(K.M_BEAUTY), fmt=MONEY)
    put(f'L{a}', f'=L{g}/$E$1*{days}', fmt=MONEY)
    put(f'M{a}', f'=K{a}/L{a}', fmt=PCT)
    put(f'N{a}', act(K.M_CUSTOMERS), fmt=MONEY)
    put(f'O{a}', f'=O{g}/$E$1*{days}', fmt=MONEY)
    put(f'P{a}', f'=N{a}/O{a}', fmt=PCT)
    put(f'Q{a}', act(K.M_CALL_COUNT), fmt=MONEY)                # calls achieved (0 w/o CDR)
    put(f'R{a}', f'=R{g}/$E$1*{days}', fmt=MONEY)
    put(f'S{a}', f'=IF(R{a}=0,0,Q{a}/R{a})', fmt=PCT)
    put(f'U{a}', f'=U{g}/$E$1*{days}', fmt=MONEY)
    put(f'W{a}', f'=$G{a}*$W{g}', fmt=PCT)
    put(f'X{a}', f'=$J${a}*$X${g}', fmt=PCT)
    put(f'Y{a}', f'=$M${a}*$Y${g}', fmt=PCT)
    put(f'Z{a}', f'=$P${a}*$Z${g}', fmt=PCT)
    put(f'AA{a}', f'=$S${a}*$AA${g}', fmt=PCT)
    put(f'AC{a}', f'=SUM(W{a}:AB{a})', fmt=PCT, font=BOLD)
    put(f'AF{a}', 'إجمالى الفرق للفروع الغير محققة', font=BOLD, align=RIGHT, fill=SUB_FILL)
    _mgmt_branch_formula(put, a, L, achieved=False)


# columns in the branch grid feeding each management category (achieved, target, ratio)
_MGMT_CATS = [
    ('AG', 'H', 'I', 'J'),   # Cash   (achieved H, target I, ratio J)
    ('AH', 'K', 'L', 'M'),   # Credit
    ('AI', 'Q', 'R', 'S'),   # Profit
    ('AJ', 'T', 'U', 'V'),   # PIC
    ('AK', 'Y', 'Z', 'AA'),  # Cosm
]


def _mgmt_branch_formula(put, row, L, *, achieved):
    """CC targets row (22) = Σ achieved value for branches ≥90%; CC achieved row (23) =
    Σ shortfall for branches <90% (rows as with ≤5 branches; they shift with KpiLayout)."""
    for outcol, ach, tgt, ratio in _MGMT_CATS:
        parts = []
        for r in L.ach_rows:
            if achieved:
                parts.append(f'(IF({ratio}${r}>=90%,{ach}${r},0))')
            else:
                parts.append(f'(IF({ratio}${r}<90%,{tgt}${r}-{ach}${r},0))')
        put(f'{outcol}{row}', '=SUM(' + ','.join(parts) + ')', fmt=MONEY)


def _write_mgmt_block(ws, put, L):
    net, tot, rat, wgt, wtd = (L.mgmt_net_row, L.mgmt_target_row, L.mgmt_ratio_row,
                               L.mgmt_weight_row, L.mgmt_weighted_row)     # 24..28 with ≤5 branches
    g, a, ar = L.cc_tgt_row, L.cc_ach_row, L.total_ach_row                 # 22 / 23 / 19
    put(f'Y{net}', 'غير محقق', align=CTR, font=BOLD, fill=SUB_FILL)
    put(f'AB{net}', 'الصافى للادارة', font=BOLD, align=RIGHT, fill=SUB_FILL)
    # الصافى = محققة − غير محققة  (AC..AG ← AG..AK)
    for dst, src in zip(['AC', 'AD', 'AE', 'AF', 'AG'], ['AG', 'AH', 'AI', 'AJ', 'AK']):
        put(f'{dst}{net}', f'={src}{g}-{src}{a}', fmt=MONEY)
    put(f'AB{tot}', 'التارجت الكلى', font=BOLD, align=RIGHT, fill=SUB_FILL)
    for dst, src in zip(['AC', 'AD', 'AE', 'AF', 'AG'], ['I', 'L', 'R', 'U', 'Z']):
        put(f'{dst}{tot}', f'={src}{ar}', fmt=MONEY)
    put(f'AB{rat}', 'نسبة التحقيق الصافى للادارة', font=BOLD, align=RIGHT, fill=SUB_FILL)
    # IF chain weighted-score < 0.9×weight → net/total, else the plain chain ratio.
    # NB: AE26 references P19 verbatim from the legacy sheet (owner formula).
    chain_ratio = {'AC': f'J${ar}', 'AD': f'M${ar}', 'AE': f'P${ar}', 'AF': f'V${ar}', 'AG': f'AA${ar}'}
    for col in ['AC', 'AD', 'AE', 'AF', 'AG']:
        put(f'{col}{rat}', f'=(IF({col}${ar}<(0.9*{col}$7),{col}${net}/{col}${tot},{chain_ratio[col]}))',
            fmt=PCT)
    put(f'AB{wgt}', 'الوزن النسبى', font=BOLD, align=RIGHT, fill=SUB_FILL)
    for col, w in [('AC', 0.55), ('AD', 0.15), ('AE', 0.15), ('AF', 0.05), ('AG', 0.1)]:
        put(f'{col}{wgt}', w, align=CTR, fmt='0.00')
    put(f'AH{wgt}', f'=SUM(AC{wgt}:AG{wgt})', fmt='0.00', font=BOLD)
    put(f'AB{wtd}', 'نسبة التحقيق بالوزن النسبى', font=BOLD, align=RIGHT, fill=SUB_FILL)
    for col in ['AC', 'AD', 'AE', 'AF', 'AG']:
        put(f'{col}{wtd}', f'={col}{rat}*{col}{wgt}', fmt=PCT)
    put(f'AH{wtd}', f'=SUM(AC{wtd}:AG{wtd})', fmt=PCT, font=BOLD)


# the legacy workbook's call-center row (23) in _read_legacy_achieved's result
LEGACY_CALL_CENTER_KEY = 'call_center'


# ── reconciliation sheet (legacy workbook vs our rollups) ────────────────────
def _read_legacy_achieved(path):
    """Read achieved values from an owner legacy target workbook (data_only)."""
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.active
    out = {}
    for rt, ra in zip(LEGACY_TARGET_ROWS, LEGACY_ACH_ROWS):
        code = ws[f'C{rt}'].value
        if code is None:
            continue
        code = str(int(code)) if isinstance(code, (int, float)) else str(code).strip()
        out[code] = {
            'cash_delivery': ws[f'H{ra}'].value, 'credit': ws[f'K{ra}'].value,
            'gross_profit': ws[f'Q{ra}'].value, 'customer_count': ws[f'T{ra}'].value,
            'beauty': ws[f'Y{ra}'].value,
        }
    # call center (row 23): E23 sales, H23 profit, K23 beauty, N23 orders
    out[LEGACY_CALL_CENTER_KEY] = {'cash_delivery': ws['E23'].value, 'gross_profit': ws['H23'].value,
                 'beauty': ws['K23'].value, 'customer_count': ws['N23'].value}
    return out


def _write_recon_sheet(ws, year, month, legacy_path):
    legacy = _read_legacy_achieved(legacy_path)
    from apps.branches.models import Branch, order_codes
    ws.sheet_view.rightToLeft = True
    hdr = ['الكود', 'الفرع', 'المؤشر', 'النظام الجديد', 'ملف الإكسل', 'الفرق', 'الفرق %', 'ملاحظة']
    ws.append([f'مطابقة {_AR_MONTHS[month]} {year} — النظام الجديد مقابل ملف الإكسل'])
    ws['A1'].font = BOLD
    ws.append(hdr)
    for c in range(1, len(hdr) + 1):
        cell = ws.cell(row=2, column=c)
        cell.font = HDR_FONT
        cell.fill = HDR_FILL
        cell.alignment = CTR
    MLAB = {'cash_delivery': 'نقدى+توصيل', 'credit': 'آجل', 'gross_profit': 'معامل الربحية',
            'customer_count': 'عدد العملاء', 'beauty': 'التجميل'}
    metrics = ['cash_delivery', 'credit', 'gross_profit', 'customer_count', 'beauty']
    codes = [c for c in legacy if c != LEGACY_CALL_CENTER_KEY]
    branches = {b.code: b for b in Branch.objects.filter(code__in=codes)}
    from apps.forecasting.call_center import call_center_crew
    crew = call_center_crew()

    def emit(code, name, bid, legvals, crew_id=None):
        for m in metrics:
            new = (float(_roll(bid, year, month, m, crew_id=crew_id)) if (bid or crew_id)
                   else 0.0)
            old = legvals.get(m)
            old = float(old) if old is not None else None
            diff = (new - old) if old is not None else None
            pct = (diff / old) if (old not in (None, 0)) else None
            note = ''
            if pct is not None and m != 'customer_count' and abs(pct) > 0.03:
                note = '⚠️ فرق جوهري'
            if m == 'customer_count' and old is not None and abs(new - old) > 10:
                note = '⚠️ فرق جوهري'
            r = ws.max_row + 1
            ws.cell(row=r, column=1, value=code)
            ws.cell(row=r, column=2, value=name)
            ws.cell(row=r, column=3, value=MLAB[m])
            ws.cell(row=r, column=4, value=round(new, 2)).number_format = MONEY
            ws.cell(row=r, column=5, value=(round(old, 2) if old is not None else '—')).number_format = MONEY
            ws.cell(row=r, column=6, value=(round(diff, 2) if diff is not None else '—')).number_format = MONEY
            ws.cell(row=r, column=7, value=(round(pct, 4) if pct is not None else '—')).number_format = PCT
            ws.cell(row=r, column=8, value=note)

    for code in order_codes(codes):
        if code in branches:
            b = branches[code]
            emit(code, getattr(b, 'name_ar', '') or b.name, b.id, legacy[code])
    if LEGACY_CALL_CENTER_KEY in legacy and crew:
        emit('', crew.name, None, legacy[LEGACY_CALL_CENTER_KEY], crew_id=crew.id)
    widths = [8, 24, 14, 16, 16, 14, 10, 16]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w


# ── scenario detail export (all forecast data: per-KPI branch rows + totals) ──
def build_scenario_workbook(scenario):
    """Export every ForecastResult of a scenario: per metric, branch rows then total,
    with base / LM / PM / Model A / Model B / forecast / target + the scenario knobs."""
    from .models import ForecastResult
    wb = Workbook()
    ws = wb.active
    ws.title = 'التنبؤ'
    ws.sheet_view.rightToLeft = True
    model_lbl = dict(scenario.MODEL_CHOICES).get(scenario.model, scenario.model)
    scope_lbl = dict(scenario.SCOPE_CHOICES).get(scenario.scope_type, scenario.scope_type)

    r = 1

    def row(cells, *, bold=False, fill=None, fmts=None):
        nonlocal r
        for i, v in enumerate(cells, start=1):
            c = ws.cell(row=r, column=i, value=v)
            if bold:
                c.font = BOLD
            if fill:
                c.fill = fill
            if fmts and i - 1 < len(fmts) and fmts[i - 1]:
                c.number_format = fmts[i - 1]
            c.border = BORDER
        r += 1

    # header / meta
    ws.cell(row=r, column=1, value=f'سيناريو التنبؤ — {scenario.name}').font = Font(bold=True, size=13)
    r += 1
    ws.cell(row=r, column=1,
            value=f'{_AR_MONTHS[scenario.month]} {scenario.year} · {scope_lbl} · {model_lbl} · '
                  f'حد الحافز {scenario.incentive_threshold} · نمو مرجعي {scenario.benchmark_growth}'
                  f' · تضخم {scenario.inflation} · عروض {scenario.promotion_lift}')
    r += 2

    rows = list(ForecastResult.objects.filter(scenario=scenario))
    metrics = []
    for x in rows:
        if x.metric not in metrics:
            metrics.append(x.metric)
    HDR = ['النطاق', 'الأساس (العام السابق)', 'الشهر السابق', 'قبل السابق',
           'Model A', 'Model B', 'التنبؤ', 'الهدف', 'الحصة']
    MFMT = [None, MONEY, MONEY, MONEY, MONEY, MONEY, MONEY, MONEY, '0.0%']

    for m in metrics:
        label = K.METRIC_LABELS.get(m, m)
        row([label], bold=True, fill=HDR_FILL)
        ws.cell(row=r - 1, column=1).font = HDR_FONT
        row(HDR, bold=True, fill=SUB_FILL)
        members = [x for x in rows if x.metric == m and x.scope_key != 'chain']
        members.sort(key=lambda x: float(x.target_value), reverse=True)
        chain = next((x for x in rows if x.metric == m and x.scope_key == 'chain'), None)
        for x in members:
            row([x.scope_label or '', float(x.base_value), float(x.lm_value), float(x.pm_value),
                 float(x.model_a), float(x.model_b), float(x.forecast_value), float(x.target_value),
                 float(x.branch_share)], fmts=MFMT)
        if chain:
            row(['الإجمالى', float(chain.base_value), float(chain.lm_value), float(chain.pm_value),
                 float(chain.model_a), float(chain.model_b), float(chain.forecast_value),
                 float(chain.target_value), 1.0], bold=True, fill=TOTAL_FILL, fmts=MFMT)
        r += 1   # spacer

    # factors sheet
    fs = wb.create_sheet('العوامل')
    fs.sheet_view.rightToLeft = True
    fs.append(['المؤشر', 'هدف النمو (A)', 'وزن الشهر السابق', 'وزن قبل السابق',
               'وزن العام السابق', 'مؤشر موسمي'])
    for c in range(1, 7):
        fs.cell(row=1, column=c).font = HDR_FONT
        fs.cell(row=1, column=c).fill = HDR_FILL
    for f in scenario.factors.all():
        fs.append([K.METRIC_LABELS.get(f.metric, f.metric), float(f.growth_goal),
                   float(f.w_lm), float(f.w_pm), float(f.w_yoy), float(f.seasonality_index)])

    for col, w in {'A': 24, 'B': 18, 'C': 14, 'D': 13, 'E': 12, 'F': 12, 'G': 13, 'H': 13, 'I': 9}.items():
        ws.column_dimensions[col].width = w
    for col in ['A', 'B', 'C', 'D', 'E', 'F']:
        fs.column_dimensions[col].width = 16
    return wb


# ── public entry point ───────────────────────────────────────────────────────
def build_target_workbook(snap, *, recon_legacy=None):
    """
    Build the faithful target workbook from a ``kpi_board.board_snapshot(year, month)`` — the
    same payload the /kpi-board screen renders, so the file and the screen hold the same numbers.
    `recon_legacy` → list of legacy xlsx paths (same month) to append reconciliation sheets.
    Returns an openpyxl Workbook.
    """
    year, month = snap['year'], snap['month']
    wb = Workbook()
    wb.remove(wb.active)
    ws = wb.create_sheet(title=f'المعتمد {_AR_MONTHS[month]}')
    _write_model_sheet(ws, snap)
    for path in (recon_legacy or []):
        ws = wb.create_sheet(title='مطابقة')
        _write_recon_sheet(ws, year, month, path)
    return wb
