"""
apps/tests/test_bi_official.py

Owner BI (apps/bi) — official figures: entry, Excel template/upload, workbook import, balance check.
The workbook fixture is built here with openpyxl (same layout as the «نبيل» sheet); no real file is read.
"""
import io
import os
import tempfile
from decimal import Decimal

import openpyxl
from django.test import TestCase

from apps.audit.models import AuditLog
from apps.bi import official
from apps.bi.models import BiLine, OfficialFigure, ReferencePlan
from apps.tests.factories import make_branch, make_user

IS_CODES = ['net_sales', 'cost_of_sales', 'gross_profit', 'other_revenue', 'interest_income', 'capital_gains',
            'general_expenses', 'selling_expenses', 'depreciation', 'operating_expenses',
            'financing_expenses', 'income_tax', 'net_profit']
BS_CODES = ['cash', 'inventory', 'receivables', 'other_current_assets', 'fixed_assets_net', 'other_assets',
            'payables', 'short_term_debt', 'long_term_debt', 'other_liabilities', 'equity']

LABELS = [('المبيعات', 'net_sales'), ('تكلفة المبيعات', 'cost_of_sales'), ('مجمل الربح', 'gross_profit'),
          ('الايرادات', 'other_revenue'), ('فوائد', 'interest_income'),
          ('ارباح وخسائر راسمالية', 'capital_gains'), ('المصاريف العمومية', 'general_expenses'),
          ('مصاريف البيع والتوزيع', 'selling_expenses'), ('الاهلاكات', 'depreciation'),
          ('مصاريف التشغيل', 'operating_expenses'), ('المصاريف التمويلية', 'financing_expenses'),
          ('ضريبة دخل', 'income_tax'), ('صافى الربح', 'net_profit')]


def workbook_bytes(extra_label=None, plan_sales_2025=1300.5):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'نبيل'
    ws.append([None, None])                                      # blank title row
    header = ['البند', 2020, 2021, 2022, 2023, 'النصف الاول 2024'] + [f'*{y}' for y in range(2024, 2031)]
    ws.append(header)
    for i, (label, code) in enumerate(LABELS, start=1):
        row = [label, 1000 * i, 1100 * i, 1200 * i, 1300 * i, 600 * i]
        row += [plan_sales_2025 if (code == 'net_sales' and y == 2025) else 10 * i + y - 2024
                for y in range(2024, 2031)]
        ws.append(row)
    if extra_label:
        ws.append([extra_label] + [5] * 12)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def write_wb(data):
    fd, path = tempfile.mkstemp(suffix='.xlsx')
    os.close(fd)
    with open(path, 'wb') as fh:
        fh.write(data)
    return path


class OfficialBase(TestCase):
    def setUp(self):
        b = make_branch('فرع أ', 'B01')
        _, self.prof, _ = make_user('bi_off', role='accountant', branch=b)


class SetFigureTests(OfficialBase):
    def test_set_figure_audits_before_after(self):
        f = official.set_figure(2023, 'FY', 'net_sales', '100.005', by=self.prof, note='n1')
        self.assertEqual(f.amount, Decimal('100.01'))
        official.set_figure(2023, 'FY', 'net_sales', 200, by=self.prof, note='n2')
        self.assertEqual(OfficialFigure.objects.count(), 1)
        row = AuditLog.objects.filter(action='bi_official_set').order_by('-id').first()
        blob = str(row.old_data) + str(row.new_data) + str(row.extra) + str(row.changes)
        self.assertIn('100.01', blob)
        self.assertIn('200', blob)


class TemplateUploadTests(OfficialBase):
    def test_template_has_all_lines_and_years(self):
        wb = openpyxl.load_workbook(io.BytesIO(official.template_xlsx([2022, 2023])))
        self.assertEqual(set(wb.sheetnames), {'قائمة الدخل', 'الميزانية'})
        for name, codes in (('قائمة الدخل', IS_CODES), ('الميزانية', BS_CODES)):
            ws = wb[name]
            cells = [c for r in ws.iter_rows(values_only=True) for c in r if c is not None]
            for code in codes:
                self.assertIn(code, cells)
            self.assertIn(2022, cells)
            self.assertIn(2023, cells)
            self.assertIn('source_note', cells)

    def test_upload_roundtrip_saves(self):
        wb = openpyxl.load_workbook(io.BytesIO(official.template_xlsx([2023])))
        ws = wb['الميزانية']
        for row in ws.iter_rows():
            if any(c.value == 'cash' for c in row):
                row[-1].value = 1234.5
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        res = official.load_xlsx(buf, by=self.prof)
        self.assertEqual(res['errors'], [])
        self.assertEqual(res['saved'], 1)
        self.assertEqual(OfficialFigure.objects.get(line__code='cash').amount, Decimal('1234.50'))

    def test_upload_all_or_nothing_on_bad_number(self):
        wb = openpyxl.load_workbook(io.BytesIO(official.template_xlsx([2023])))
        ws = wb['قائمة الدخل']
        n = 0
        for row in ws.iter_rows():
            if any(c.value == 'net_sales' for c in row):
                row[-1].value = 500
                n += 1
            if any(c.value == 'cost_of_sales' for c in row):
                row[-1].value = 'abc'
                n += 1
        self.assertEqual(n, 2)
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        res = official.load_xlsx(buf, by=self.prof)
        self.assertEqual(res['saved'], 0)
        self.assertEqual(len(res['errors']), 1)
        self.assertIn('row', res['errors'][0])
        self.assertEqual(OfficialFigure.objects.count(), 0)


class BalanceTests(OfficialBase):
    def _fill(self, assets, liab, eq, year=2023):
        official.set_figure(year, 'FY', 'cash', assets, by=self.prof, note='')
        official.set_figure(year, 'FY', 'payables', liab, by=self.prof, note='')
        official.set_figure(year, 'FY', 'equity', eq, by=self.prof, note='')

    def test_balance_status_balanced_within_one_pound(self):
        self._fill(1000, 400, '599.50')
        for code in BS_CODES:
            if code not in ('cash', 'payables', 'equity'):
                official.set_figure(2023, 'FY', code, 0, by=self.prof, note='')
        st = official.balance_status(2023)
        self.assertTrue(st['balanced'])
        self.assertEqual(st['difference'], Decimal('0.50'))
        official.set_figure(2023, 'FY', 'equity', 597, by=self.prof, note='')
        self.assertFalse(official.balance_status(2023)['balanced'])

    def test_balance_status_reports_missing_codes(self):
        self._fill(1000, 400, 600)
        st = official.balance_status(2023)
        self.assertIn('inventory', st['missing'])
        self.assertNotIn('cash', st['missing'])
        self.assertEqual(st['assets'], Decimal('1000.00'))
        self.assertEqual(st['liabilities'], Decimal('400.00'))
        self.assertEqual(st['equity'], Decimal('600.00'))
        self.assertFalse(st['balanced'])
        empty = official.balance_status(2019)
        self.assertFalse(empty['balanced'])
        self.assertEqual(len(empty['missing']), 11)


class ImportWorkbookTests(OfficialBase):
    def test_import_workbook_maps_years_and_h1(self):
        res = official.import_workbook(write_wb(workbook_bytes()), by=self.prof)
        self.assertEqual(res['unknown_labels'], [])
        self.assertEqual(OfficialFigure.objects.get(year=2021, period='FY', line__code='net_sales').amount,
                         Decimal('1100.00'))
        self.assertEqual(OfficialFigure.objects.get(year=2024, period='H1', line__code='cost_of_sales').amount,
                         Decimal('1200.00'))
        self.assertFalse(OfficialFigure.objects.filter(year=2024, period='FY').exists())
        self.assertEqual(OfficialFigure.objects.filter(period='FY').count(), 4 * 13)

    def test_import_workbook_reference_plan_created_once(self):
        official.import_workbook(write_wb(workbook_bytes()), by=self.prof)
        plan = ReferencePlan.objects.get()
        self.assertEqual(plan.name, 'خطة تسهيل 20 مليون (2024)')
        self.assertEqual(sorted(plan.years), [str(y) for y in range(2024, 2031)])
        self.assertEqual(plan.years['2025']['net_sales'], '1300.50')
        self.assertIn('tax 22.5%', plan.assumptions_text)
        official.import_workbook(write_wb(workbook_bytes(plan_sales_2025=2000)), by=self.prof)
        self.assertEqual(ReferencePlan.objects.count(), 1)
        self.assertEqual(ReferencePlan.objects.get().years['2025']['net_sales'], '2000.00')
        self.assertEqual(OfficialFigure.objects.filter(year=2020).count(), 13)

    def test_import_reports_unknown_label(self):
        res = official.import_workbook(write_wb(workbook_bytes(extra_label='بند غريب')), by=self.prof)
        self.assertEqual([u['label'] for u in res['unknown_labels']], ['بند غريب'])
        self.assertEqual(BiLine.objects.filter(label_ar='بند غريب').count(), 0)
        self.assertEqual(OfficialFigure.objects.filter(year=2020).count(), 13)
        self.assertTrue(AuditLog.objects.filter(action='bi_workbook_import').exists())
