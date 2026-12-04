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


def flag_columns(ws, code_col):
    """(headers, {code: [text, date]}) for the two flag columns sitting right after the name column."""
    from apps.purchasing.order_file_flag import headers
    first = code_col + 2                                       # 0-based: code, name, then the flag pair
    heads = [c.value for c in ws[1]][first:first + 2]
    rows = {r[code_col].value: [r[first].value, r[first + 1].value] for r in ws.iter_rows(min_row=2)}
    assert heads == headers(), heads
    return heads, rows


def assert_flags(test, ws, code_col):
    _, rows = flag_columns(ws, code_col)
    text, when = rows[FLAGGED]
    test.assertEqual(text, f'مطلوب — بيفوت {day(-2):%d/%m} (12)')
    test.assertEqual(when.date(), day(-2))
    test.assertEqual(ws.cell(2 + list(rows).index(FLAGGED), code_col + 4).number_format, 'DD/MM/YYYY')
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
