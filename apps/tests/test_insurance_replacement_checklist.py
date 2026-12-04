"""Unit test for the SOFTECH motalba / receipt-replacement checklist export (DB-free)."""
import io
import datetime
from types import SimpleNamespace

from django.test import SimpleTestCase

from apps.insurance.export import generate_receipt_replacement_checklist_excel


def _stub_claim():
    client = SimpleNamespace(name='شركة جنوب القاهرة لتوزيع الكهرباء')
    subclient = SimpleNamespace(name='عاملين', client=client)
    return SimpleNamespace(
        claim_number='MT-2026-00121', subclient=subclient,
        period_from=datetime.date(2026, 11, 1), period_to=datetime.date(2026, 11, 30),
    )


class ReplacementChecklistExportTests(SimpleTestCase):
    def _load(self, resp):
        import openpyxl
        return openpyxl.load_workbook(io.BytesIO(resp.content))

    def test_renders_full_motalba_with_flag_and_tick_columns(self):
        # whole motalba: one flagged (re-priced) row + one plain row
        rows = [
            {'seq': 3, 'docnumber': '938437', 'branch': '160 · م. رمسيس',
             'date': '2026-11-01', 'patient': 'انصاف ردوا عبد الله ردوان',
             'needs_replacement': True, 'new_price': '4681=240.00 · 104314=450.00'},
            {'seq': 4, 'docnumber': '938438', 'branch': '160 · م. رمسيس',
             'date': '2026-11-02', 'patient': 'احمد علي محمد سعد',
             'needs_replacement': False, 'new_price': ''},
        ]
        resp = generate_receipt_replacement_checklist_excel(_stub_claim(), rows)
        self.assertEqual(
            resp['Content-Type'],
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        self.assertTrue(resp.content[:2] == b'PK')            # valid xlsx zip
        ws = self._load(resp).active
        self.assertTrue(ws.sheet_view.rightToLeft)
        self.assertEqual(ws.print_title_rows, '$7:$7')        # header repeats each page
        headers = [ws.cell(7, c).value for c in range(1, 10)]
        self.assertIn('يحتاج استبدال', headers)               # the flag column exists
        self.assertIn('تم الاستبدال', headers)                # the pen-tick column exists
        self.assertIn('رقم الإيصال', headers)
        flag_col = headers.index('يحتاج استبدال') + 1
        tick_col = headers.index('تم الاستبدال') + 1
        # row 8 = flagged re-priced receipt
        self.assertEqual(ws.cell(8, 2).value, '#938437')
        self.assertIn('نعم', str(ws.cell(8, flag_col).value))
        self.assertIn(ws.cell(8, tick_col).value, (None, ''))   # empty for the reviser's tick
        # row 9 = plain prescription, no flag
        self.assertEqual(ws.cell(9, 2).value, '#938438')
        self.assertIn(ws.cell(9, flag_col).value, (None, ''))

    def test_empty_motalba_still_renders(self):
        resp = generate_receipt_replacement_checklist_excel(_stub_claim(), [])
        self.assertTrue(resp.content[:2] == b'PK')
