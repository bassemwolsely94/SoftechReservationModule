"""
apps/tests/test_bi_api.py

Owner BI (apps/bi) — the /api/bi/ REST API (S1 Task 7): one happy path per endpoint, the write rules
(top-ups rebuild their months, branch history goes manual and rebuilds, official PUT is partial), the
upload's 400 shape, and the two locks on every new route (role + named grant).
"""
import io
from datetime import date
from decimal import Decimal as D

import openpyxl
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from apps.audit.models import AuditLog
from apps.bi import access, recon
from apps.bi.models import (ActualMonth, BackfillMonth, BiLine, BranchHistory, OfficialFigure, ReconNote,
                            ReferencePlan, TopUp)
from apps.tests.factories import make_branch, make_branch2, make_user

API = '/api/bi/'


def put_actual(year, month, code, amount, branch=None, source='softech', provisional=False):
    return ActualMonth.objects.create(year=year, month=month, branch=branch, source=source,
                                      provisional=provisional, line=BiLine.objects.get(code=code),
                                      amount=D(amount))


class BiApiBase(TestCase):

    def setUp(self):
        self.b1 = make_branch('فرع أ', 'B01')
        self.b2 = make_branch2('فرع ب', 'B02')
        _, self.admin_p, self.admin = make_user('bi_api_admin', role='admin', branch=self.b1)
        _, self.acc_p, self.acc = make_user('bi_api_acc', role='accountant', branch=self.b1)
        _, self.nogrant_p, self.nogrant = make_user('bi_api_nogrant', role='accountant', branch=self.b1)
        access.grant(self.admin_p, self.admin_p)
        access.grant(self.acc_p, self.admin_p)


class LinesApiTests(BiApiBase):

    def test_list_lines_with_is_total(self):
        r = self.acc.get(API + 'lines/')
        self.assertEqual(r.status_code, 200)
        rows = {x['code']: x for x in r.json()['rows']}
        self.assertTrue(rows['net_profit']['is_total'])
        self.assertFalse(rows['operating_expenses']['is_total'])
        self.assertEqual(rows['cash']['kind'], 'bs')
        self.assertIn('label_ar', rows['net_sales'])

    def test_create_bs_line_and_relabel(self):
        r = self.acc.post(API + 'lines/', {'code': 'prepaid', 'kind': 'bs', 'label_ar': 'مصروفات مقدمة',
                                           'bs_side': 'asset'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        line = BiLine.objects.get(code='prepaid')
        self.assertFalse(line.is_total)
        r = self.acc.patch(f'{API}lines/{line.pk}/', {'label_ar': 'مدفوعات مقدمة'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        line.refresh_from_db()
        self.assertEqual(line.label_ar, 'مدفوعات مقدمة')
        self.assertEqual(AuditLog.objects.filter(model_name='BiLine', object_id=str(line.pk)).count(), 2)

    def test_new_is_or_total_line_refused(self):
        for body in ({'code': 'x_is', 'kind': 'is', 'label_ar': 'س'},
                     {'code': 'x_drv', 'kind': 'driver', 'label_ar': 'س'},
                     {'code': 'x_tot', 'kind': 'bs', 'label_ar': 'س', 'bs_side': 'asset', 'is_total': True}):
            self.assertEqual(self.acc.post(API + 'lines/', body, format='json').status_code, 400, body)

    def test_code_of_is_and_driver_lines_never_changes(self):
        # unused, but referenced by code in the calculations (with_totals, recon SALES, drivers)
        for code in ('net_profit', 'net_sales', 'branch_count', 'capital_gains'):
            line = BiLine.objects.get(code=code)
            r = self.acc.patch(f'{API}lines/{line.pk}/', {'code': f'{code}_x'}, format='json')
            self.assertEqual(r.status_code, 400, code)
            self.assertIn('code', r.json())
            self.assertTrue(BiLine.objects.filter(code=code).exists())
        # an unused balance-sheet line may still be recoded
        line = BiLine.objects.get(code='other_assets')
        r = self.acc.patch(f'{API}lines/{line.pk}/', {'code': 'other_assets2'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)

    def test_code_immutable_once_used(self):
        line = BiLine.objects.get(code='cash')
        OfficialFigure.objects.create(year=2024, period='FY', line=line, amount=D('5'))
        r = self.acc.patch(f'{API}lines/{line.pk}/', {'code': 'cash2'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertTrue(BiLine.objects.filter(code='cash').exists())


class ActualsApiTests(BiApiBase):

    def test_system_view_grid(self):
        put_actual(2024, 1, 'net_sales', '1000', branch=self.b1)
        put_actual(2024, 1, 'net_sales', '500', branch=self.b2)
        put_actual(2024, 1, 'cost_of_sales', '600', branch=self.b1)
        put_actual(2024, 2, 'net_sales', '200', provisional=True)
        put_actual(2024, 1, 'branch_count', '2')
        r = self.acc.get(API + 'actuals/', {'year': 2024, 'view': 'system'})
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertEqual(d['months'], list(range(1, 13)))
        self.assertEqual(d['provisional_months'], [2])
        lines = {x['code']: x for x in d['lines']}
        self.assertEqual(lines['net_sales']['values'][0], '1500.00')
        self.assertEqual(lines['net_sales']['values'][1], '200.00')
        self.assertIsNone(lines['net_sales']['values'][2])          # no data that month
        self.assertEqual(lines['net_sales']['total'], '1700.00')
        self.assertEqual(lines['gross_profit']['values'][0], '900.00')
        self.assertTrue(lines['gross_profit']['is_total'])
        self.assertFalse(lines['operating_expenses']['is_total'])
        self.assertEqual(lines['net_sales']['label'], BiLine.objects.get(code='net_sales').label_ar)
        self.assertEqual(lines['branch_count']['values'][0], '2.00')
        self.assertNotIn('reconciliation', d)

    def test_branch_filter(self):
        put_actual(2024, 1, 'net_sales', '1000', branch=self.b1)
        put_actual(2024, 1, 'net_sales', '500', branch=self.b2)
        r = self.acc.get(API + 'actuals/', {'year': 2024, 'branch': self.b2.pk})
        lines = {x['code']: x for x in r.json()['lines']}
        self.assertEqual(lines['net_sales']['values'][0], '500.00')
        self.assertEqual(self.acc.get(API + 'actuals/', {'year': 2024, 'branch': 999999}).status_code, 400)

    def test_official_view_has_reconciliation_matching_recon(self):
        put_actual(2024, 1, 'net_sales', '600', branch=self.b1)
        put_actual(2024, 2, 'net_sales', '400', branch=self.b1)
        OfficialFigure.objects.create(year=2024, period='FY', line=BiLine.objects.get(code='net_sales'),
                                      amount=D('1100'))
        r = self.acc.get(API + 'actuals/', {'year': 2024, 'view': 'official'})
        self.assertEqual(r.status_code, 200)
        rec = {x['code']: x for x in r.json()['reconciliation']}
        values = rec['net_sales']['values']
        for m in range(1, 13):
            want = recon.official_month(2024, m)['reconciliation']['net_sales']
            self.assertEqual(D(values[m - 1]), want, m)
        self.assertEqual(D(rec['net_sales']['total']), D('100.00'))

    def test_official_view_branch_matches_recon(self):
        put_actual(2024, 1, 'net_sales', '600', branch=self.b1)
        put_actual(2024, 1, 'net_sales', '200', branch=self.b2)
        put_actual(2024, 2, 'net_sales', '400', branch=self.b1)
        OfficialFigure.objects.create(year=2024, period='FY', line=BiLine.objects.get(code='net_sales'),
                                      amount=D('1300'))
        r = self.acc.get(API + 'actuals/', {'year': 2024, 'view': 'official', 'branch': self.b2.pk})
        rec = {x['code']: x for x in r.json()['reconciliation']}
        for m in range(1, 13):
            want = recon.official_month(2024, m, branch=self.b2)['reconciliation']['net_sales']
            self.assertEqual(D(rec['net_sales']['values'][m - 1]), want, m)

    def test_bad_params_400(self):
        self.assertEqual(self.acc.get(API + 'actuals/', {'year': 'x'}).status_code, 400)
        self.assertEqual(self.acc.get(API + 'actuals/', {'year': 2024, 'view': 'nope'}).status_code, 400)

    def test_export_xlsx(self):
        put_actual(2024, 1, 'net_sales', '1000', branch=self.b1)
        r = self.acc.get(API + 'actuals/export/', {'year': 2024, 'view': 'system'})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r['Content-Type'].startswith('application/vnd.openxmlformats'))
        wb = openpyxl.load_workbook(io.BytesIO(r.content))
        texts = [str(c) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for c in row if c]
        self.assertIn('B01', texts)

    def test_export_honours_branch(self):
        put_actual(2024, 1, 'net_sales', '1000', branch=self.b1)
        put_actual(2024, 1, 'net_sales', '500', branch=self.b2)
        r = self.acc.get(API + 'actuals/export/', {'year': 2024, 'view': 'system', 'branch': self.b2.pk})
        self.assertEqual(r.status_code, 200)
        wb = openpyxl.load_workbook(io.BytesIO(r.content))
        grid_rows = list(wb.worksheets[0].iter_rows(values_only=True))
        net_sales = next(row for row in grid_rows if row[0] == BiLine.objects.get(code='net_sales').label_ar)
        self.assertEqual(D(str(net_sales[1])), D('500'))
        codes = [row[0] for row in wb['الفروع'].iter_rows(min_row=2, values_only=True)]
        self.assertEqual(codes, ['B02'])
        self.assertEqual(self.acc.get(API + 'actuals/export/', {'year': 2024, 'branch': 999999}).status_code, 400)

    def test_official_view_no_source_year_uses_official_spread(self):
        OfficialFigure.objects.create(year=2019, period='FY', line=BiLine.objects.get(code='net_sales'),
                                      amount=D('1000.01'))
        OfficialFigure.objects.create(year=2019, period='FY', line=BiLine.objects.get(code='net_profit'),
                                      amount=D('120'))
        r = self.acc.get(API + 'actuals/', {'year': 2019, 'view': 'official'})
        d = r.json()
        self.assertEqual(d['official_months'], list(range(1, 13)))
        lines = {x['code']: x for x in d['lines']}
        self.assertEqual(sum(D(v) for v in lines['net_sales']['values']), D('1000.01'))
        self.assertEqual(lines['net_sales']['total'], '1000.01')
        self.assertEqual(lines['net_profit']['total'], '120.00')       # the official figure, not computed
        self.assertIsNone(lines['cost_of_sales']['values'][0])
        self.assertEqual(d['reconciliation'], [])
        # system view stays empty for such a year
        s = self.acc.get(API + 'actuals/', {'year': 2019, 'view': 'system'}).json()
        self.assertEqual(s['official_months'], [])
        self.assertTrue(all(v is None for x in s['lines'] for v in x['values']))

    def test_export_403_without_grant(self):
        self.assertEqual(self.nogrant.get(API + 'actuals/export/', {'year': 2024}).status_code, 403)
        self.assertEqual(self.nogrant.get(API + 'official/template/', {'years': '2024'}).status_code, 403)


class OfficialApiTests(BiApiBase):

    def test_get_and_partial_put(self):
        OfficialFigure.objects.create(year=2023, period='FY', line=BiLine.objects.get(code='net_sales'),
                                      amount=D('100'), source_note='مدقق')
        r = self.acc.put(API + 'official/?year=2023', {'period': 'FY', 'figures': {'cost_of_sales': '40.5'},
                                                        'note': 'مدقق'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        r = self.acc.get(API + 'official/', {'year': 2023, 'period': 'FY'})
        d = r.json()
        self.assertEqual(d['figures'], {'net_sales': '100.00', 'cost_of_sales': '40.50'})
        self.assertEqual(d['note'], 'مدقق')
        # H1 is its own period
        self.assertEqual(self.acc.get(API + 'official/', {'year': 2023, 'period': 'H1'}).json()['figures'], {})

    def test_blank_clears_and_note_only(self):
        OfficialFigure.objects.create(year=2023, period='FY', line=BiLine.objects.get(code='net_sales'),
                                      amount=D('100'))
        OfficialFigure.objects.create(year=2023, period='FY', line=BiLine.objects.get(code='cash'),
                                      amount=D('7'))
        r = self.acc.put(API + 'official/?year=2023', {'period': 'FY', 'figures': {'cash': ''}, 'note': ''},
                         format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertFalse(OfficialFigure.objects.filter(year=2023, line__code='cash').exists())
        r = self.acc.put(API + 'official/?year=2023', {'period': 'FY', 'figures': {}, 'note': 'ميزانية'},
                         format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['note'], 'ميزانية')
        self.assertEqual(OfficialFigure.objects.get(year=2023, line__code='net_sales').amount, D('100'))
        self.assertTrue(AuditLog.objects.filter(action='bi_official_set', note__contains='cash').exists())

    def test_put_without_note_keeps_period_note(self):
        OfficialFigure.objects.create(year=2023, period='FY', line=BiLine.objects.get(code='net_sales'),
                                      amount=D('100'), source_note='ميزانية مدققة')
        r = self.acc.put(API + 'official/?year=2023', {'period': 'FY', 'figures': {'cost_of_sales': '5'}},
                         format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['note'], 'ميزانية مدققة')
        self.assertEqual(set(OfficialFigure.objects.filter(year=2023).values_list('source_note', flat=True)),
                         {'ميزانية مدققة'})

    def test_put_total_line_is_an_official_figure(self):
        r = self.acc.put(API + 'official/?year=2023', {'period': 'FY', 'figures': {'net_profit': '321.5'}},
                         format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['figures']['net_profit'], '321.50')

    def test_put_huge_amount_400_not_500(self):
        for big in ('1e30', '99999999999999999', '9999999999999999.999'):
            r = self.acc.put(API + 'official/?year=2023', {'period': 'FY', 'figures': {'net_sales': big}},
                             format='json')
            self.assertEqual(r.status_code, 400, big)
        self.assertFalse(OfficialFigure.objects.exists())

    def test_upload_huge_amount_400_with_rows(self):
        r = self.acc.post(API + 'official/upload/', {'file': self._book('1e30')}, format='multipart')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['rows'][0]['row'], 2)
        self.assertFalse(OfficialFigure.objects.exists())

    def test_put_bad_amount_400(self):
        r = self.acc.put(API + 'official/?year=2023', {'period': 'FY', 'figures': {'net_sales': 'abc'}},
                         format='json')
        self.assertEqual(r.status_code, 400)
        r = self.acc.put(API + 'official/?year=2023', {'period': 'XX', 'figures': {}}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_template(self):
        r = self.acc.get(API + 'official/template/', {'years': '2020,2021'})
        self.assertEqual(r.status_code, 200)
        wb = openpyxl.load_workbook(io.BytesIO(r.content))
        self.assertEqual(list(wb['قائمة الدخل'].iter_rows(values_only=True))[0][2:], (2020, 2021))
        self.assertEqual(self.acc.get(API + 'official/template/', {'years': 'abc'}).status_code, 400)

    def _book(self, value):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = 'قائمة الدخل'
        ws.append(['code', 'البند', 2022])
        ws.append(['net_sales', 'المبيعات', value])
        buf = io.BytesIO()
        wb.save(buf)
        return SimpleUploadedFile('o.xlsx', buf.getvalue())

    def test_upload_ok(self):
        r = self.acc.post(API + 'official/upload/', {'file': self._book(1234)}, format='multipart')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['saved'], 1)
        self.assertEqual(OfficialFigure.objects.get(year=2022, line__code='net_sales').amount, D('1234'))

    def test_upload_errors_return_400_with_rows(self):
        r = self.acc.post(API + 'official/upload/', {'file': self._book('abc')}, format='multipart')
        self.assertEqual(r.status_code, 400)
        d = r.json()
        self.assertTrue(d['detail'])
        self.assertEqual(d['rows'][0]['row'], 2)
        self.assertTrue(d['rows'][0]['error'])
        self.assertFalse(OfficialFigure.objects.exists())
        self.assertEqual(self.acc.post(API + 'official/upload/', {}, format='multipart').status_code, 400)

    def test_upload_over_cap_400(self):
        from unittest import mock
        with mock.patch('apps.bi.views.BI_UPLOAD_MAX_BYTES', 10),                 mock.patch('apps.bi.official.openpyxl.load_workbook') as load:
            r = self.acc.post(API + 'official/upload/', {'file': self._book(1)}, format='multipart')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['rows'], [])
        self.assertTrue(r.json()['detail'])
        load.assert_not_called()

    def test_put_figures_must_be_a_dict(self):
        for bad in (['net_sales', '1'], 'x', 5):
            r = self.acc.put(API + 'official/?year=2023', {'period': 'FY', 'figures': bad}, format='json')
            self.assertEqual(r.status_code, 400, bad)

    def test_balance(self):
        r = self.acc.get(API + 'official/balance/', {'year': 2023})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()['balanced'])
        self.assertIn('difference', r.json())


class TopUpApiTests(BiApiBase):

    def _post(self, **kw):
        body = {'year': 2024, 'month': 3, 'line': 'general_expenses', 'amount': '900', 'rule': 'hq_only',
                'note': 'إيجار'}
        body.update(kw)
        return self.acc.post(API + 'topups/', body, format='json')

    def test_topup_change_rebuilds_month(self):
        r = self._post()
        self.assertEqual(r.status_code, 201, r.content)
        tid = r.json()['id']
        self.assertEqual(r.json()['line'], 'general_expenses')
        row = ActualMonth.objects.get(year=2024, month=3, source='topup', line__code='general_expenses')
        self.assertEqual(row.amount, D('900.00'))
        r = self.acc.patch(f'{API}topups/{tid}/', {'amount': '1000'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        row = ActualMonth.objects.get(year=2024, month=3, source='topup', line__code='general_expenses')
        self.assertEqual(row.amount, D('1000.00'))
        logs = AuditLog.objects.filter(action='bi_topup_changed', object_id=str(tid))
        self.assertEqual(logs.count(), 2)
        upd = logs.order_by('-pk').first()
        self.assertEqual(upd.old_data['amount'], '900.00')
        self.assertEqual(upd.new_data['amount'], '1000.00')
        self.assertEqual(self.acc.delete(f'{API}topups/{tid}/').status_code, 204)
        self.assertFalse(ActualMonth.objects.filter(year=2024, month=3, source='topup').exists())
        self.assertEqual(AuditLog.objects.filter(action='bi_topup_changed', object_id=str(tid)).count(), 3)

    def test_whole_year_topup_rebuilds_every_month(self):
        r = self._post(month=None, amount='1200')
        self.assertEqual(r.status_code, 201, r.content)
        months = set(ActualMonth.objects.filter(year=2024, source='topup').values_list('month', flat=True))
        self.assertEqual(months, set(range(1, 13)))
        self.assertEqual(sum(ActualMonth.objects.filter(year=2024, source='topup')
                             .values_list('amount', flat=True)), D('1200.00'))

    def test_list(self):
        self._post()
        r = self.acc.get(API + 'topups/')
        self.assertEqual(r.status_code, 200)
        row = r.json()['rows'][0]
        self.assertEqual(row['line'], 'general_expenses')
        self.assertEqual(row['amount'], '900.00')
        self.assertIn('line_label', row)

    def test_validation(self):
        self.assertEqual(self._post(line='net_profit').status_code, 400)        # a total
        self.assertEqual(self._post(line='cash').status_code, 400)              # not IS
        self.assertEqual(self._post(line='nope').status_code, 400)
        self.assertEqual(self._post(month=13).status_code, 400)
        self.assertEqual(self._post(year=1800).status_code, 400)
        self.assertEqual(self._post(amount='x').status_code, 400)
        self.assertEqual(self._post(rule='fixed', fixed_split={str(self.b1.pk): '100'}).status_code, 400)
        self.assertFalse(TopUp.objects.exists())

    def test_fixed_row_amount_alone_refused_with_clear_message(self):
        r = self._post(rule='fixed', fixed_split={str(self.b1.pk): '600', str(self.b2.pk): '300'})
        tid = r.json()['id']
        r = self.acc.patch(f'{API}topups/{tid}/', {'amount': '1000'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('fixed split: change the split together with the amount', str(r.json()))
        self.assertEqual(TopUp.objects.get(pk=tid).amount, D('900'))
        # amount and split together: accepted and rebuilt
        r = self.acc.patch(f'{API}topups/{tid}/', {'amount': '1000', 'fixed_split': {
            str(self.b1.pk): '700', str(self.b2.pk): '300'}}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(ActualMonth.objects.get(year=2024, month=3, source='topup', branch=self.b1).amount,
                         D('700.00'))

    def test_concurrent_rebuild_conflict_is_409(self):
        from unittest import mock

        from django.db import IntegrityError
        with mock.patch('apps.bi.actuals.build_month', side_effect=IntegrityError('dup key detail')):
            r = self._post()
        self.assertEqual(r.status_code, 409)
        self.assertNotIn('dup key detail', r.json()['detail'])
        self.assertFalse(TopUp.objects.exists())

    def test_fixed_split(self):
        r = self._post(rule='fixed', fixed_split={str(self.b1.pk): '600', str(self.b2.pk): '300'})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(ActualMonth.objects.get(year=2024, month=3, source='topup', branch=self.b2).amount,
                         D('300.00'))


class BranchHistoryApiTests(BiApiBase):

    def test_list_and_patch_rebuilds(self):
        h = BranchHistory.objects.create(branch=self.b1, opened=date(2024, 1, 1))
        put_actual(2024, 1, 'net_sales', '10', branch=self.b1)     # stale row: build_month replaces the month
        r = self.acc.get(API + 'branch-history/')
        self.assertEqual(r.status_code, 200)
        row = r.json()['rows'][0]
        self.assertEqual(row['branch_name'], 'فرع أ')
        self.assertEqual(row['source'], 'derived')
        r = self.acc.patch(f'{API}branch-history/{h.pk}/', {'opened': '2024-03-01'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        h.refresh_from_db()
        self.assertEqual((h.opened, h.source), (date(2024, 3, 1), 'manual'))
        self.assertFalse(ActualMonth.objects.filter(year=2024, month=1, line__code='net_sales').exists())
        log = AuditLog.objects.get(action='bi_branch_history_changed', object_id=str(h.pk))
        self.assertEqual(log.old_data['opened'], '2024-01-01')
        self.assertEqual(log.new_data['opened'], '2024-03-01')

    def test_list_hides_derived_rows_of_hq_and_call_centre(self):
        from apps.branches.models import Branch
        from apps.tests.factories import make_hq
        hq = make_hq('100', testcase=self)
        cc = Branch.objects.create(softech_branch_id='C' + 'C', code='C' + 'C', name='Call Center',
                                   kind=Branch.KIND_CLOSED, is_operational=False)
        mine = BranchHistory.objects.create(branch=self.b1, opened=date(2024, 1, 1))
        BranchHistory.objects.create(branch=hq, opened=date(2020, 1, 1))                  # derived → hidden
        BranchHistory.objects.create(branch=cc, opened=date(2020, 1, 1))                  # derived → hidden
        kept = BranchHistory.objects.create(branch=self.b2, opened=date(2021, 1, 1), source='manual')
        r = self.acc.get(API + 'branch-history/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(sorted(row['id'] for row in r.json()['rows']), sorted([mine.pk, kept.pk]))
        BranchHistory.objects.filter(branch=cc).update(source='manual')                   # manual rows stay
        ids = {row['id'] for row in self.acc.get(API + 'branch-history/').json()['rows']}
        self.assertIn(BranchHistory.objects.get(branch=cc).pk, ids)

    def test_dates_first_of_month(self):
        h = BranchHistory.objects.create(branch=self.b1, opened=date(2024, 1, 1))
        self.assertEqual(self.acc.patch(f'{API}branch-history/{h.pk}/', {'opened': '2024-03-05'},
                                        format='json').status_code, 400)
        self.assertEqual(self.acc.patch(f'{API}branch-history/{h.pk}/', {'closed': '2023-01-01'},
                                        format='json').status_code, 400)        # before opened
        r = self.acc.patch(f'{API}branch-history/{h.pk}/', {'closed': '2024-06-01'}, format='json')
        self.assertEqual(r.status_code, 200)
        r = self.acc.patch(f'{API}branch-history/{h.pk}/', {'closed': None}, format='json')
        self.assertEqual(r.status_code, 200)
        h.refresh_from_db()
        self.assertIsNone(h.closed)


class ReconBackfillPlansApiTests(BiApiBase):

    def test_recon_rows_and_note(self):
        put_actual(2024, 1, 'net_sales', '1000')
        OfficialFigure.objects.create(year=2024, period='FY', line=BiLine.objects.get(code='net_sales'),
                                      amount=D('1100'))
        r = self.acc.get(API + 'recon/', {'year': 2024})
        self.assertEqual(r.status_code, 200)
        row = next(x for x in r.json()['rows'] if x['line'] == 'net_sales')
        self.assertEqual((row['system'], row['official'], row['difference']), ('1000.00', '1100.00', '100.00'))
        self.assertIn('label', row)
        self.assertFalse(row['stale'])
        r = self.acc.put(f'{API}recon/2024/net_sales/note/', {'explanation': 'خصم موردين'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        note = ReconNote.objects.get(year=2024, line__code='net_sales')
        self.assertEqual(note.entered_by, self.acc_p)
        self.assertEqual(self.acc.put(f'{API}recon/2024/nope/note/', {'explanation': 'x'},
                                      format='json').status_code, 400)

    def test_backfill(self):
        BackfillMonth.objects.create(year=2020, month=1, status='done')
        BackfillMonth.objects.create(year=2020, month=2, status='failed', error='خطأ داخلي')
        r = self.acc.get(API + 'backfill/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['counts'], {'done': 1, 'pending': 0, 'failed': 1, 'no_source': 0})
        self.assertEqual(len(r.json()['rows']), 2)

    def test_reference_plans(self):
        ReferencePlan.objects.create(name='خطة', years={'2025': {'net_sales': '1'}})
        r = self.acc.get(API + 'reference-plans/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['rows'][0]['years'], {'2025': {'net_sales': '1'}})


class BiApiLocksTests(BiApiBase):
    """Every new route: no grant → 403; a pharmacist with a grant → 403 (role lock)."""

    ROUTES = [('get', 'lines/'), ('post', 'lines/'), ('get', 'actuals/?year=2024'),
              ('get', 'official/?year=2024'), ('put', 'official/?year=2024'), ('post', 'official/upload/'),
              ('get', 'official/balance/?year=2024'), ('get', 'topups/'), ('post', 'topups/'),
              ('get', 'branch-history/'), ('get', 'recon/?year=2024'), ('put', 'recon/2024/net_sales/note/'),
              ('get', 'backfill/'), ('get', 'reference-plans/')]

    def test_no_grant_403(self):
        _, ph_p, ph = make_user('bi_api_ph', role='pharmacist', branch=self.b1)
        from apps.bi.models import BiAccess
        BiAccess.objects.create(staff=ph_p, granted_by=self.admin_p)
        for method, path in self.ROUTES:
            self.assertEqual(getattr(self.nogrant, method)(API + path, {}, format='json').status_code, 403,
                             path)
            self.assertEqual(getattr(ph, method)(API + path, {}, format='json').status_code, 403, path)
