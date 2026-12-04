"""
apps/tests/test_order_file_flag_exports.py

«في ملفات الشراء» on the item-level /supply exports (docs/superpowers/specs/2026-12-04-order-file-flag-design.md).
One class per group of exports; the helpers below are shared by all of them. The lookup itself is covered in
test_order_file_flag.py. Nothing reads or writes SOFTECH.
"""
import io
from unittest import mock

from django.test import TestCase
from openpyxl import load_workbook

from apps.tests.test_order_file_flag import NOT_FOUND, _snap, day

FLAGGED = 'FLG01'
PLAIN = 'PLN01'


def seed_pivot(code=FLAGGED, qty=12, n=-2, sheet='pivot'):
    """One pivot (or Croston) snapshot holding `code` with a positive gap, downloaded `n` days from today."""
    return _snap([(code, qty)], n=n, sheet=sheet)


def sheet_of(data, name):
    return load_workbook(io.BytesIO(data))[name]


def flag_columns(ws, code_col, header_row=1):
    """(headers, {code: [text, date]}) for the two flag columns sitting right after the name column."""
    from apps.purchasing.order_file_flag import headers
    first = code_col + 2                                       # 0-based: code, name, then the flag pair
    heads = [c.value for c in ws[header_row]][first:first + 2]
    rows = {r[code_col].value: [r[first].value, r[first + 1].value] for r in ws.iter_rows(min_row=header_row + 1)}
    assert heads == headers(), heads
    return heads, rows


def assert_flags(test, ws, code_col, header_row=1):
    _, rows = flag_columns(ws, code_col, header_row)
    text, when = rows[FLAGGED]
    test.assertEqual(text, f'مطلوب — بيفوت {day(-2):%d/%m} (12)')
    test.assertEqual(when.date(), day(-2))
    test.assertEqual(ws.cell(header_row + 1 + list(rows).index(FLAGGED), code_col + 4).number_format, 'DD/MM/YYYY')
    test.assertEqual(rows[PLAIN], [NOT_FOUND, None])


def notes_text(wb):
    from apps.purchasing.order_file_flag import NOTE, flag_days
    return NOTE(flag_days()), [c.value for c in wb['الشرح']['A']]


class PurchasingExportsTests(TestCase):

    def _check_notes(self, data):
        wb = load_workbook(io.BytesIO(data))
        note, lines = notes_text(wb)
        self.assertIn(note, lines)

    def test_distribution_excel_flag(self):
        from apps.purchasing import supply_exports as X
        seed_pivot()
        sugs = []
        for code in (FLAGGED, PLAIN):
            sugs.append({'category': 'over_piled', 'itemcode': code, 'item_name': 'N', 'sells_at': 2, 'of_branches': 5,
                         'age_days': 40, 'from_branch': '130', 'from_position': {},
                         'to_branches': [{'code': '140', 'qty': 2}], 'network_avg': 3, 'reason': 'x'})
        with mock.patch('apps.finance.recon_labels.branch_label', side_effect=str):
            data = X.distribution_excel(sugs)
        assert_flags(self, sheet_of(data, 'التوزيعة'), 1)
        self._check_notes(data)

    def test_distribution_plan_excel_flag(self):
        from apps.purchasing import supply_exports as X
        from apps.purchasing.models import DistributionPlan, PlannedMove
        seed_pivot()
        plan = DistributionPlan.objects.create()
        for i, code in enumerate((FLAGGED, PLAIN)):
            PlannedMove.objects.create(plan=plan, itemcode=code, item_name='N', from_code='100', to_code='140',
                                       qty=2, wave=1, rank=i)
        with mock.patch('apps.finance.recon_labels.branch_label', side_effect=str):
            data = X.distribution_plan_excel(plan)
        assert_flags(self, sheet_of(data, 'الحركات'), 4)
        self._check_notes(data)

    def test_transfer_pairs_excel_flag(self):
        from apps.branches.models import Branch
        from apps.purchasing import supply_exports as X
        from apps.purchasing.models import DemandCalculationRun, TransferRecommendation, TransferRecommendationRun
        from apps.tests.factories import make_item
        from django.utils import timezone
        seed_pivot()
        run = DemandCalculationRun.objects.create(status='success', finished_at=timezone.now())
        trr = TransferRecommendationRun.objects.create(demand_run=run, status='success')
        a = Branch.objects.create(softech_branch_id='130', name='A', is_active=True)
        b = Branch.objects.create(softech_branch_id='140', name='B', is_active=True)
        for code in (FLAGGED, PLAIN):
            TransferRecommendation.objects.create(run=trr, item=make_item('N', code), from_branch=a,
                                                  to_branch=b, quantity=2)
        with mock.patch('apps.finance.recon_labels.branch_label', side_effect=str):
            data = X.transfer_pairs_excel()
        assert_flags(self, sheet_of(data, 'الأصناف'), 2)
        self._check_notes(data)

    def test_rate_push_export_flag(self):
        from apps.purchasing.models import SalesRatePush, SalesRatePushLine
        from apps.supply.tab_exports import rate_push_excel
        seed_pivot()
        p = SalesRatePush.objects.create(status='proposed')
        for code in (FLAGGED, PLAIN):
            SalesRatePushLine.objects.create(push=p, itemcode=code, item_name='N', branchcode='130',
                                             storecode='130', old_rate=0.0, new_rate=0.9, eligible=True)
        with mock.patch('apps.finance.recon_labels.branch_label', side_effect=str):
            data = rate_push_excel(p)
        assert_flags(self, sheet_of(data, 'المعدلات'), 0)
        self._check_notes(data)


def assert_comment_note(test, ws, code_col, header_row=1):
    """An export with no notes sheet carries the notes line as a comment on the first flag header."""
    from apps.purchasing.order_file_flag import NOTE, flag_days
    cm = ws.cell(header_row, code_col + 3).comment
    test.assertIsNotNone(cm)
    test.assertEqual(cm.text, NOTE(flag_days()))


def _two_items():
    from apps.tests.factories import make_item
    return [make_item('N', code) for code in (FLAGGED, PLAIN)]


class SupplyExportsTests(TestCase):

    def _check_notes(self, data):
        note, lines = notes_text(load_workbook(io.BytesIO(data)))
        self.assertIn(note, lines)

    def test_availability_export_flag(self):
        from types import SimpleNamespace
        from apps.supply.tab_exports import availability_excel
        seed_pivot()
        lines = [{'line_id': i, 'raw_text': 'x', 'item_id': None, 'item_softech_id': code, 'item_name': 'N',
                  'state': 'buy', 'flags': []} for i, code in enumerate((FLAGGED, PLAIN))]
        data = availability_excel(SimpleNamespace(pk=1, supplier_name='S'), {'lines': lines, 'scope': {'all': True}})
        assert_flags(self, sheet_of(data, 'الأسطر'), 1)
        self._check_notes(data)

    def test_availability_export_unmatched_line_has_no_flag(self):
        from types import SimpleNamespace
        from apps.supply.tab_exports import availability_excel
        lines = [{'line_id': 1, 'raw_text': 'x', 'item_id': None, 'item_softech_id': '', 'item_name': '',
                  'state': 'needs_match', 'flags': []}]
        data = availability_excel(SimpleNamespace(pk=1, supplier_name='S'), {'lines': lines, 'scope': {}})
        row = [c.value for c in sheet_of(data, 'الأسطر')[2]]
        self.assertEqual(row[3:5], [None, None])

    def test_cases_export_flag(self):
        from apps.branches.models import Branch
        from apps.supply.models import SupplyCase
        from apps.supply.tab_exports import cases_excel
        seed_pivot()
        b = Branch.objects.create(softech_branch_id='130', name='A', is_active=True)
        for it in _two_items():
            SupplyCase.objects.create(item=it, branch=b)
        with mock.patch('apps.finance.recon_labels.branch_label', side_effect=str):
            data = cases_excel(SupplyCase.objects.select_related('item', 'branch'))
        assert_flags(self, sheet_of(data, 'الحالات'), 0)
        self._check_notes(data)

    def test_purchase_prices_export_flag(self):
        from apps.supply.price_history import to_excel
        seed_pivot()
        base = {'name': 'N', 'producer': 'P', 'public_price': 5, 'monthly_rate': 3, 'n_suppliers': 1,
                'state_label': 'x', 'paid_pct': 10, 'last': None, 'best': None, 'best_warehouse': None,
                'gap_pct': 0, 'saving_month': 0, 'suppliers': []}
        board = {'days': 90, 'since': '2026-07-28', 'today': '2026-10-26', 'filters': None, 'stale_days': 90,
                 'better_pct': 1, 'suppliers': [], 'items': [{**base, 'code': c} for c in (FLAGGED, PLAIN)]}
        data = to_excel(board)
        assert_flags(self, sheet_of(data, 'الأصناف'), 0)
        self._check_notes(data)

    def test_supplier_comparison_export_flag(self):
        from apps.supply.comparison import to_excel
        seed_pivot()
        base = {'item_name': 'N', 'public_price': 5, 'monthly_rate': 3, 'stock': 1, 'in_transit': 0, 'need': 2,
                'state': 'buy', 'best': None, 'allocation': [], 'cells': [], 'bought_elsewhere': None, 'flags': []}
        board = {'days': 30, 'better_pct': 1, 'suppliers': [],
                 'rows': [{**base, 'item_code': c} for c in (FLAGGED, PLAIN)]}
        data = to_excel(board)
        assert_flags(self, sheet_of(data, 'مقارنة الموردين'), 0, header_row=2)
        self._check_notes(data)

    def test_supplier_comparison_best_fill_follows_its_column(self):
        from apps.supply.comparison import to_excel
        from apps.catalog.item_columns import N
        sup = {'key': 'D1', 'name': 'D1', 'tier_label': 't'}
        cell = {'supplier': 'D1', 'tier': 'distributor', 'verdict': 'best', 'supplier_name': 'D1'}
        row = {'item_code': FLAGGED, 'item_name': 'N', 'public_price': 5, 'monthly_rate': 3, 'stock': 1,
               'in_transit': 0, 'need': 2, 'state': 'buy', 'best': None, 'allocation': [], 'cells': [cell],
               'bought_elsewhere': None, 'flags': []}
        with mock.patch('apps.supply.comparison.cell_text', return_value='t'):
            data = to_excel({'days': 30, 'better_pct': 1, 'suppliers': [sup], 'rows': [row]})
        ws = sheet_of(data, 'مقارنة الموردين')
        col = 13 + N                                            # code, name, 2 flag cols, item block, 8 fixed cols
        self.assertEqual(ws.cell(2, col).value, 'D1 (t)')
        self.assertEqual(ws.cell(3, col).value, 't')
        self.assertEqual(ws.cell(3, col).fill.fgColor.rgb[-6:], 'D9F2E3')

    def test_bought_dearer_export_flag(self):
        from apps.supply.bought_dearer import to_excel
        seed_pivot()
        base = {'date': '2026-10-02', 'doc_number': '1', 'branch_name': 'B', 'branch_code': '1', 'buyer_name': 'b',
                'buyer_code': '1', 'supplier_name': 'S', 'name': 'N', 'units': 3, 'public_price': 5,
                'discount_pct': 1, 'unit_cost': 1, 'cheaper_supplier': 'T', 'cheaper_date': '', 'cheaper_discount_pct': 2,
                'gap_pct': 1, 'egp_above': 1}
        rep = {'lines': [{**base, 'code': c} for c in (FLAGGED, PLAIN)], 'by_supplier': [], 'by_buyer': []}
        ws = sheet_of(to_excel(rep), 'السطور')
        assert_flags(self, ws, 5)
        assert_comment_note(self, ws, 5)

    def test_order_list_excel_flag(self):
        from apps.supply import execution as exe
        seed_pivot()
        lines = [{'item_id': 0, 'item_name': 'N', 'item_softech_id': c, 'branch_id': None, 'qty': 3,
                  'recommended_qty': 3, 'unit_price': None, 'line_value': None} for c in (FLAGGED, PLAIN)]
        with mock.patch.object(exe, 'preview_order', return_value={'lines': lines}):
            data = exe.export_order_excel([], supplier_name='S')
        ws = sheet_of(data, 'طلب شراء')
        assert_flags(self, ws, 1, header_row=3)
        assert_comment_note(self, ws, 1, header_row=3)

    def test_missing_bonus_export_flag(self):
        from apps.procurement.missing_bonus import workbook
        seed_pivot()
        row = {'doc_date': '2026-10-02', 'branch_code': '130', 'doc_number': '1', 'supplier_name': 'S',
               'supplier_code': '1', 'item_name': 'N', 'paid_qty': 3, 'free_qty': 0, 'expected_free': 1,
               'missing_free': 1, 'deal_pct': 10, 'unit_cost': 5, 'missing_value': 5, 'kind': 'none',
               'deal_changed': False, 'refs': []}
        report = {'branches': [], 'rows': [{**row, 'item_code': c} for c in (FLAGGED, PLAIN)]}
        buf = io.BytesIO()
        from core.export_safety import neutralise_formulas
        neutralise_formulas(workbook(report)).save(buf)
        ws = sheet_of(buf.getvalue(), 'السطور')
        assert_flags(self, ws, 4)
        assert_comment_note(self, ws, 4)

    def test_out_here_export_flag(self):
        from apps.purchasing.out_here import workbook
        seed_pivot()
        row = {'branch_code': '130', 'item_name': 'N', 'abc_class': 'A', 'monthly_avg': 1, 'stock_now': 0, 'need': 2,
               'transfer_qty': 2, 'short_after': 0, 'value': 5, 'sources': []}
        report = {'branches': [], 'rows': [{**row, 'item_code': c} for c in (FLAGGED, PLAIN)]}
        buf = io.BytesIO()
        from core.export_safety import neutralise_formulas
        neutralise_formulas(workbook(report)).save(buf)
        ws = sheet_of(buf.getvalue(), 'الأصناف')
        assert_flags(self, ws, 1)
        assert_comment_note(self, ws, 1)


class IsrWorkbookFlagTests(TestCase):
    """«تجميعي» of the ISR fulfilment workbook (and so the WhatsApp analysis, which uses the same builder)."""

    def setUp(self):
        super().setUp()
        from apps.tests.factories import make_hq
        make_hq('100', self)
        self.patches = [mock.patch('apps.finance.recon_labels._maps',
                                   new=lambda: {'at': 0.0, 'branches': {}, 'users': {}})]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def _build(self):
        from apps.purchasing import isr_fulfillment as F
        from apps.tests.test_isr_fulfillment import _cataflam_snap
        return F.build_workbook(_cataflam_snap(), 1.25, 0.8, 'recommended')

    def _reloaded(self):
        buf = io.BytesIO()
        self._build().save(buf)
        return load_workbook(io.BytesIO(buf.getvalue()))

    def test_compiled_sheet_has_flag_columns(self):
        from apps.purchasing import isr_fulfillment as F
        seed_pivot('CAT', qty=40, n=-2)
        wb = self._reloaded()
        ws = wb[F.COMPILED_TITLE]
        last = max(c.column for c in ws[5] if c.value is not None)
        self.assertEqual([ws.cell(5, last - 1).value, ws.cell(5, last).value],
                         ['في ملفات الشراء (آخر 7 يوم)', 'تاريخ آخر ملف'])
        row = next(r for r in range(6, ws.max_row + 1) if ws.cell(r, 1).value == 'CAT')
        self.assertEqual(ws.cell(row, last - 1).value, f'مطلوب — بيفوت {day(-2):%d/%m} (40)')
        self.assertEqual(ws.cell(row, last).value.date(), day(-2))
        self.assertEqual(ws.cell(row, last).number_format, 'DD/MM/YYYY')
        for col in (last - 1, last):                          # no formulas, and the total row stays empty
            self.assertFalse(any(str(ws.cell(r, col).value).startswith('=') for r in range(6, ws.max_row + 1)))
            self.assertIsNone(ws.cell(row + 1, col).value)
        self.assertTrue(ws.auto_filter.ref.startswith('A5:'))
        self.assertEqual(ws.cell(5, last).column_letter, ws.auto_filter.ref.split(':')[1].rstrip('0123456789'))
        self.assertIn(wb['الشرح']['A'][-1].value, ['• ' + notes_text(wb)[0]])

    def test_not_on_a_file_says_so(self):
        from apps.purchasing import isr_fulfillment as F
        ws = self._reloaded()[F.COMPILED_TITLE]
        last = max(c.column for c in ws[5] if c.value is not None)
        row = next(r for r in range(6, ws.max_row + 1) if ws.cell(r, 1).value == 'CAT')
        self.assertEqual([ws.cell(row, last - 1).value, ws.cell(row, last).value], [NOT_FOUND, None])

    def test_compiled_formulas_unchanged_by_flag(self):
        """Every formula of every sheet is identical with the flag columns stubbed out."""
        seed_pivot('CAT', qty=40, n=-2)

        class NoFlags:                                        # yields no columns at all
            headers, note = [], ''

            def __init__(self, codes):
                pass

            @staticmethod
            def cells(code):
                return []

        def formulas(wb):
            return {(ws.title, c.coordinate): c.value for ws in wb.worksheets for row in ws.iter_rows()
                    for c in row if isinstance(c.value, str) and c.value.startswith('=')}
        with mock.patch('apps.purchasing.order_file_flag.OrderFlags', NoFlags):
            plain = formulas(self._build())
        flagged = formulas(self._build())
        self.assertTrue(plain)
        self.assertEqual(plain, flagged)
