"""
apps/tests/test_bi_s2_api.py

Owner BI S2 — the debt & cash API (/api/bi/facilities/, facility-months/, loan-outflows/, cash/, ratios/,
debt-cash/export/). Two locks on every route (role + named grant), validation errors as 400 with a field map,
unknown keys refused, one happy path per endpoint, Ratio / Decimal serialisation, the export workbook.
"""
import io
from datetime import date
from decimal import Decimal as D

import openpyxl
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from apps.audit.models import AuditLog
from apps.bi import access, debt
from apps.bi.models import BiAccess, Facility, FacilityMonth, FacilityRate, WorkingCapitalFigure
from apps.tests.factories import make_branch, make_user

API = '/api/bi/'

TERM = {'code': 'tl-api', 'lender': 'بنك مصر', 'kind': 'term_loan', 'limit': '700000', 'principal': '700000',
        'rate_type': 'fixed', 'fixed_rate': '12', 'start': '2026-01-01', 'tenor_months': 7, 'grace_months': 0,
        'repayment': 'equal_principal', 'payment_day': 18}


def fac(code='f1', **kw):
    base = dict(code=code, lender='Bank', kind='term_loan', limit=D('700000'), principal=D('700000'),
                rate_type='fixed', fixed_rate=D('12'), start=date(2026, 1, 1), tenor_months=7, grace_months=0,
                repayment='equal_principal', payment_day=18)
    base.update(kw)
    return Facility.objects.create(**base)


def _outflow(**kw):
    from apps.finance.models import FixedOutflow
    base = dict(label='قسط بنك', category='loans', amount=D('50000'), frequency='monthly', day_of_month=5)
    base.update(kw)
    return FixedOutflow.objects.create(**base)


def _xlsx_file(rows, name='f.xlsx'):
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in rows:
        ws.append(list(r))
    buf = io.BytesIO()
    wb.save(buf)
    return SimpleUploadedFile(name, buf.getvalue())


HDR = ('code', 'year', 'month', 'drawn_balance', 'interest', 'principal_paid', 'fees', 'note')


class S2Base(TestCase):

    def setUp(self):
        self.b1 = make_branch('فرع أ', 'B01')
        _, self.admin_p, self.admin = make_user('s2_admin', role='admin', branch=self.b1)
        _, self.nogrant_p, self.nogrant = make_user('s2_nogrant', role='admin', branch=self.b1)
        _, self.ph_p, self.ph = make_user('s2_ph', role='pharmacist', branch=self.b1)
        access.grant(self.admin_p, self.admin_p)
        BiAccess.objects.create(staff=self.ph_p, granted_by=self.admin_p)


class LocksTests(S2Base):

    def test_every_s2_endpoint_needs_both_locks(self):
        f = fac('lock1', rate_type='floating', fixed_rate=None, margin=D('2'))
        rate = FacilityRate.objects.create(facility=f, effective_from=date(2026, 1, 1), reference_rate=D('18'))
        o = _outflow()
        routes = [
            ('get', 'facilities/', None),
            ('post', 'facilities/', lambda: {**TERM, 'code': 'locknew'}),
            ('get', f'facilities/{f.id}/', None),
            ('patch', f'facilities/{f.id}/', lambda: {'note': 'x'}),
            ('post', f'facilities/{f.id}/rates/', lambda: {'effective_from': '2026-03-01',
                                                          'reference_rate': '19'}),
            ('put', f'facilities/{f.id}/months/2026/2/', lambda: {'drawn_balance': '100'}),
            ('get', 'facility-months/template/?year=2026', None),
            ('post', 'facility-months/upload/', lambda: {'file': _xlsx_file([HDR])}),
            ('get', 'loan-outflows/', None),
            ('post', f'loan-outflows/{o.id}/convert/', lambda: {'facility_id': f.id}),
            ('get', 'cash/?year=2026', None),
            ('put', 'cash/2026/3/cash/', lambda: {'amount': '10', 'note': ''}),
            ('delete', 'cash/2026/3/cash/', None),
            ('get', 'ratios/?year=2026', None),
            ('get', 'debt-cash/export/?year=2026', None),
            ('delete', f'facilities/{f.id}/rates/{rate.id}/', None),      # last: it removes the rate
        ]

        def call(client, method, path, body):
            kw = {}
            if body is not None:
                kw = {'data': body(), 'format': 'multipart' if path.endswith('upload/') else 'json'}
            return getattr(client, method)(API + path, **kw)

        for method, path, body in routes:
            for who in (self.nogrant, self.ph):
                self.assertEqual(call(who, method, path, body).status_code, 403, (who, method, path))
        for method, path, body in routes:
            r = call(self.admin, method, path, body)
            self.assertIn(r.status_code, (200, 201, 204), (method, path, r.status_code, r.content[:200]))


class FacilityTests(S2Base):

    def test_create_facility_and_detail_has_schedule(self):
        r = self.admin.post(API + 'facilities/', TERM, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        fid = r.json()['id']
        self.assertEqual(r.json()['code'], 'tl-api')
        self.assertEqual(r.json()['limit'], '700000.00')
        self.assertEqual(AuditLog.objects.filter(action='bi_facility_changed').count(), 1)
        FacilityMonth.objects.create(facility_id=fid, year=2026, month=1, drawn_balance=D('650000'))
        FacilityMonth.objects.create(facility_id=fid, year=2026, month=2, drawn_balance=D('600000'))
        rows = self.admin.get(API + 'facilities/').json()['rows']
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['latest_drawn_balance'], rows[0]['latest_month']), ('600000.00', '2026-02'))
        d = self.admin.get(f'{API}facilities/{fid}/').json()
        self.assertEqual(len(d['schedule']), 7)
        first = d['schedule'][0]
        self.assertEqual((first['n'], first['date'], first['principal'], first['interest']),
                         (1, '2026-02-18', '100000.00', '7000.00'))
        self.assertEqual([m['month'] for m in d['months']], [2, 1])          # newest first
        self.assertEqual(d['rates'], [])
        r = self.admin.patch(f'{API}facilities/{fid}/', {'note': 'مراجعة'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['note'], 'مراجعة')

    def test_detail_months_scoped_to_a_year(self):
        f = fac('yr')
        for m in range(1, 13):
            FacilityMonth.objects.create(facility=f, year=2023, month=m, drawn_balance=D('100') + m)
        for y in (2025, 2026):
            for m in range(1, 13):
                FacilityMonth.objects.create(facility=f, year=y, month=m, drawn_balance=D('200'))
        d = self.admin.get(f'{API}facilities/{f.id}/').json()
        self.assertEqual(len(d['months']), 24)                                # default: newest 24
        d = self.admin.get(f'{API}facilities/{f.id}/?year=2023').json()
        self.assertEqual(sorted(m['month'] for m in d['months']), list(range(1, 13)))
        self.assertTrue(all(m['year'] == 2023 for m in d['months']))
        self.assertEqual(self.admin.get(f'{API}facilities/{f.id}/?year=abc').status_code, 400)

    def test_notes_can_be_cleared(self):
        f = fac('nt', note='x', collateral_note='y')
        r = self.admin.patch(f'{API}facilities/{f.id}/', {'note': '', 'collateral_note': ''}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        f.refresh_from_db()
        self.assertEqual((f.note, f.collateral_note), ('', ''))

    def test_schedule_is_capped_at_120(self):
        f = fac('long', tenor_months=240, grace_months=0)
        d = self.admin.get(f'{API}facilities/{f.id}/').json()
        self.assertEqual(len(d['schedule']), 120)

    def test_negative_principal_is_a_400_with_field_errors(self):
        r = self.admin.post(API + 'facilities/', {**TERM, 'code': 'negp', 'principal': '-5'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('principal', str(r.json()))
        self.assertFalse(Facility.objects.filter(code='negp').exists())

    def test_bad_terms_400(self):
        # a term loan without principal / tenor: the model's own checks, as {errors: {field: [messages]}}
        body = {k: v for k, v in TERM.items() if k not in ('principal', 'tenor_months')}
        r = self.admin.post(API + 'facilities/', body, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('principal', r.json()['errors'])
        self.assertIsInstance(r.json()['errors']['principal'], list)
        self.assertIn('tenor_months', r.json()['errors'])
        # garbage amount, duplicate code
        r = self.admin.post(API + 'facilities/', {**TERM, 'limit': 'abc'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('limit', r.json()['errors'])
        fac('dup')
        r = self.admin.post(API + 'facilities/', {**TERM, 'code': 'dup'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('code', r.json()['errors'])
        self.assertEqual(Facility.objects.count(), 1)

    def test_unknown_keys_refused_on_post_and_patch(self):
        r = self.admin.post(API + 'facilities/', {**TERM, 'limitt': '5'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('limitt', r.json()['errors'])
        self.assertFalse(Facility.objects.exists())
        f = fac('p1')
        r = self.admin.patch(f'{API}facilities/{f.id}/', {'statuss': 'closed'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('statuss', r.json()['errors'])
        # entered_by / id are not client-settable either
        r = self.admin.patch(f'{API}facilities/{f.id}/', {'entered_by': 1}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_patch_validates_and_404(self):
        f = fac('p2')
        r = self.admin.patch(f'{API}facilities/{f.id}/', {'status': 'closed'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('closed_on', r.json()['errors'])
        f.refresh_from_db()
        self.assertEqual(f.status, 'active')
        self.assertEqual(self.admin.patch(f'{API}facilities/99999/', {'note': 'x'}, format='json').status_code, 404)
        self.assertEqual(self.admin.get(f'{API}facilities/99999/').status_code, 404)

    def test_rates_add_update_delete(self):
        f = fac('fl', rate_type='floating', fixed_rate=None, margin=D('2'))
        r = self.admin.post(f'{API}facilities/{f.id}/rates/',
                            {'effective_from': '2026-01-01', 'reference_rate': '18.5', 'note': 'CBE'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['reference_rate'], '18.5000')
        self.admin.post(f'{API}facilities/{f.id}/rates/',
                        {'effective_from': '2026-01-01', 'reference_rate': '19'}, format='json')
        self.assertEqual(FacilityRate.objects.filter(facility=f).count(), 1)
        rid = FacilityRate.objects.get(facility=f).id
        d = self.admin.get(f'{API}facilities/{f.id}/').json()
        self.assertEqual([x['reference_rate'] for x in d['rates']], ['19.0000'])
        for bad in ({'effective_from': 'x', 'reference_rate': '1'}, {'effective_from': '2026-02-01'},
                    {'effective_from': '2026-02-01', 'reference_rate': 'zz'}):
            self.assertEqual(self.admin.post(f'{API}facilities/{f.id}/rates/', bad, format='json').status_code, 400)
        other = fac('other')
        self.assertEqual(self.admin.delete(f'{API}facilities/{other.id}/rates/{rid}/').status_code, 404)
        self.assertEqual(self.admin.delete(f'{API}facilities/{f.id}/rates/{rid}/').status_code, 204)
        self.assertFalse(FacilityRate.objects.exists())
        self.assertEqual(AuditLog.objects.filter(action='bi_facility_rate_changed').count(), 3)


class MonthTests(S2Base):

    def test_month_put_upserts(self):
        f = fac('m1')
        url = f'{API}facilities/{f.id}/months/2026/3/'
        r = self.admin.put(url, {'drawn_balance': '500000', 'interest': '5000', 'principal_paid': '100000',
                                 'fees': '10', 'note': 'أول'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.json()['drawn_balance'], r.json()['interest']), ('500000.00', '5000.00'))
        r = self.admin.put(url, {'drawn_balance': '400000', 'note': 'تصحيح'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        row = FacilityMonth.objects.get(facility=f, year=2026, month=3)
        self.assertEqual(FacilityMonth.objects.count(), 1)
        # the PUT replaces the whole row: what was left out is zero, not the old value
        self.assertEqual((row.drawn_balance, row.interest, row.principal_paid, row.fees),
                         (D('400000'), D('0'), D('0'), D('0')))
        self.assertEqual(row.note, 'تصحيح')
        self.assertEqual(AuditLog.objects.filter(action='bi_facility_month_changed').count(), 2)

    def test_month_put_rejects_bad_rows(self):
        f = fac('m2')
        url = f'{API}facilities/{f.id}/months/2026/3/'
        for body in ({}, {'interest': '5'}, {'note': 'x'}, {'drawn_balance': '-1'}, {'drawn_balance': 'abc'},
                     {'drawn_balance': '1', 'interest': '-2'}):
            r = self.admin.put(url, body, format='json')
            self.assertEqual(r.status_code, 400, body)
            self.assertIn('detail', r.json())
        self.assertEqual(self.admin.put(f'{API}facilities/{f.id}/months/2026/13/', {'drawn_balance': '1'},
                                        format='json').status_code, 400)
        self.assertEqual(self.admin.put(f'{API}facilities/99999/months/2026/3/', {'drawn_balance': '1'},
                                        format='json').status_code, 404)
        self.assertFalse(FacilityMonth.objects.exists())

    def test_template_download(self):
        fac('t1')
        r = self.admin.get(API + 'facility-months/template/', {'year': 2026})
        self.assertEqual(r.status_code, 200)
        wb = openpyxl.load_workbook(io.BytesIO(r.content))
        self.assertEqual(wb.worksheets[0]['A2'].value, 't1')
        self.assertEqual(self.admin.get(API + 'facility-months/template/', {'year': 'x'}).status_code, 400)

    def test_upload_errors_400_nothing_saved(self):
        fac('u1')
        bad = _xlsx_file([HDR, ('u1', 2026, 1, 100, 0, 0, 0, ''), ('nope', 2026, 1, 100, 0, 0, 0, '')])
        r = self.admin.post(API + 'facility-months/upload/', {'file': bad}, format='multipart')
        self.assertEqual(r.status_code, 400, r.content)
        body = r.json()
        self.assertIn('detail', body)
        self.assertEqual(body['rows'][0]['row'], 3)
        self.assertIn('error', body['rows'][0])
        self.assertFalse(FacilityMonth.objects.exists())
        self.assertFalse(AuditLog.objects.filter(action='bi_facility_upload').exists())
        good = _xlsx_file([HDR, ('u1', 2026, 1, 100, 5, 0, 0, '')])
        r = self.admin.post(API + 'facility-months/upload/', {'file': good}, format='multipart')
        self.assertEqual((r.status_code, r.json()), (200, {'saved': 1}))
        self.assertEqual(FacilityMonth.objects.get().source, 'upload')
        # no file / not a workbook
        self.assertEqual(self.admin.post(API + 'facility-months/upload/', {}, format='multipart').status_code, 400)
        junk = SimpleUploadedFile('x.xlsx', b'not a workbook')
        self.assertEqual(self.admin.post(API + 'facility-months/upload/', {'file': junk},
                                         format='multipart').status_code, 400)


class LoanOutflowTests(S2Base):

    def test_convert_loan_outflow(self):
        f = fac('c1')
        o = _outflow()
        _outflow(label='إيجار', category='rent')
        rows = self.admin.get(API + 'loan-outflows/').json()['rows']
        self.assertEqual([x['id'] for x in rows], [o.id])
        self.assertEqual(rows[0]['amount'], '50000.00')
        r = self.admin.post(f'{API}loan-outflows/{o.id}/convert/', {'facility_id': f.id}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        o.refresh_from_db()
        self.assertFalse(o.is_active)
        self.assertEqual(AuditLog.objects.filter(action='bi_loan_outflow_converted').count(), 1)
        self.assertEqual(self.admin.get(API + 'loan-outflows/').json()['rows'], [])
        # a second conversion of the same row is refused
        r = self.admin.post(f'{API}loan-outflows/{o.id}/convert/', {'facility_id': f.id}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_convert_refusals(self):
        closed = fac('c2', status='closed', closed_on=date(2026, 3, 1))
        proposed = fac('c3', status='proposed')
        active = fac('c4')
        o = _outflow()
        for target in (closed, proposed):
            r = self.admin.post(f'{API}loan-outflows/{o.id}/convert/', {'facility_id': target.id}, format='json')
            self.assertEqual(r.status_code, 400, target.status)
        for body in ({}, {'facility_id': 'x'}, {'facility_id': 99999}):
            r = self.admin.post(f'{API}loan-outflows/{o.id}/convert/', body, format='json')
            self.assertEqual(r.status_code, 400, body)
        self.assertEqual(self.admin.post(f'{API}loan-outflows/99999/convert/', {'facility_id': active.id},
                                         format='json').status_code, 400)
        o.refresh_from_db()
        self.assertTrue(o.is_active)
        self.assertFalse(AuditLog.objects.filter(action='bi_loan_outflow_converted').exists())


class BodyShapeTests(S2Base):

    def test_non_object_body_is_400_not_500(self):
        f = fac('bs1')
        o = _outflow()
        for method, path in (('put', f'facilities/{f.id}/months/2026/3/'), ('post', f'facilities/{f.id}/rates/'),
                             ('put', 'cash/2026/3/cash/'), ('post', f'loan-outflows/{o.id}/convert/')):
            r = getattr(self.admin, method)(API + path, [1, 2], format='json')
            self.assertEqual(r.status_code, 400, path)
            self.assertIn('detail', r.json())

    def test_facility_id_must_be_a_real_integer(self):
        f = fac('bs2')
        o = _outflow()
        for bad in (True, 'true', '1.5', '-1', ' 1', [1]):
            r = self.admin.post(f'{API}loan-outflows/{o.id}/convert/', {'facility_id': bad}, format='json')
            self.assertEqual(r.status_code, 400, bad)
        o.refresh_from_db()
        self.assertTrue(o.is_active)
        r = self.admin.post(f'{API}loan-outflows/{o.id}/convert/', {'facility_id': str(f.id)}, format='json')
        self.assertEqual(r.status_code, 200, r.content)


class ExportAuditTests(S2Base):

    def test_exports_write_the_same_audit_row_as_the_s1_export(self):
        def taken():
            return AuditLog.objects.filter(action='export_taken').count()
        n = taken()
        self.assertEqual(self.admin.get(API + 'actuals/export/', {'year': 2026}).status_code, 200)
        s1 = taken() - n
        self.assertGreaterEqual(s1, 1)
        for path in ('debt-cash/export/?year=2026', 'facility-months/template/?year=2026'):
            before = taken()
            self.assertEqual(self.admin.get(API + path).status_code, 200, path)
            self.assertEqual(taken() - before, s1, path)


class CashTests(S2Base):

    def test_cash_put_and_delete(self):
        url = API + 'cash/2026/10/cash/'
        r = self.admin.put(url, {'amount': '1234.5', 'note': 'من الكشف'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['amount'], '1234.50')
        row = next(m for m in self.admin.get(API + 'cash/', {'year': 2026}).json()['months'] if m['month'] == 10)
        self.assertEqual(row['cash']['amount'], '1234.50')
        self.assertEqual((row['cash']['source'], row['cash']['provisional']), ('entered', False))
        self.assertIsNone(row['inventory'])
        self.assertEqual(AuditLog.objects.filter(action='bi_wc_changed').count(), 1)
        self.assertEqual(self.admin.delete(url).status_code, 204)
        self.assertFalse(WorkingCapitalFigure.objects.exists())
        row = next(m for m in self.admin.get(API + 'cash/', {'year': 2026}).json()['months'] if m['month'] == 10)
        self.assertIsNone(row['cash'])
        self.assertEqual(AuditLog.objects.filter(action='bi_wc_changed').count(), 2)

    def test_cash_put_rejects_bad_input(self):
        for url, body in ((API + 'cash/2026/10/gold/', {'amount': '1'}), (API + 'cash/2026/13/cash/', {'amount': '1'}),
                          (API + 'cash/2026/10/cash/', {'amount': 'abc'}), (API + 'cash/2026/10/cash/', {}),
                          (API + 'cash/2026/10/cash/', {'amount': '1e30'})):
            self.assertEqual(self.admin.put(url, body, format='json').status_code, 400, (url, body))
        self.assertFalse(WorkingCapitalFigure.objects.exists())
        self.assertEqual(self.admin.delete(API + 'cash/2026/10/gold/').status_code, 400)
        self.assertEqual(self.admin.get(API + 'cash/', {'year': 'x'}).status_code, 400)

    def test_decimals_are_strings(self):
        self.admin.put(API + 'cash/2026/10/cash/', {'amount': '10'}, format='json')
        for m in self.admin.get(API + 'cash/', {'year': 2026}).json()['months']:
            for k in ('stock_days', 'receivable_days', 'supplier_days', 'cash_cycle'):
                self.assertTrue(m[k] is None or isinstance(m[k], str), (k, m[k]))


class RatiosTests(S2Base):

    def test_ratios_shape(self):
        r = self.admin.get(API + 'ratios/', {'year': 2026})
        self.assertEqual(r.status_code, 200, r.content)
        months = r.json()['months']
        self.assertEqual(len(months), 12)
        for m in months:
            for k in ('dscr', 'interest_cover', 'debt_ebitda', 'utilisation_pct', 'current_ratio'):
                self.assertEqual(set(m[k]), {'value', 'reason'}, k)
                self.assertTrue(m[k]['value'] is None or isinstance(m[k]['value'], str))
                self.assertIn(m[k]['reason'], (None, 'missing', 'n/m'))
            for k in ('ebitda_ttm', 'debt_service_ttm', 'interest_ttm', 'drawn', 'limit', 'cash_cycle'):
                self.assertTrue(m[k] is None or isinstance(m[k], str), k)
            self.assertEqual(m['breaches'], [])
        # no facility, no data: everything is missing, never a made-up number
        self.assertEqual(months[0]['dscr'], {'value': None, 'reason': 'missing'})
        self.assertEqual(self.admin.get(API + 'ratios/', {'year': 'x'}).status_code, 400)

    def test_utilisation_breach_carries_four_dp_value(self):
        f = fac('b1', kind='overdraft', repayment='revolving', limit=D('1000000'), principal=None,
                tenor_months=None, start=date(2025, 1, 1), utilisation_max_pct=D('85.00'))
        for m in range(1, 13):
            FacilityMonth.objects.create(facility=f, year=2026, month=m, drawn_balance=D('850041'))
        m12 = self.admin.get(API + 'ratios/', {'year': 2026}).json()['months'][11]
        self.assertEqual(m12['utilisation_pct'], {'value': '85.00', 'reason': None})   # 85.0041 shows as 85.00
        b = [x for x in m12['breaches'] if x['ratio'] == 'utilisation']
        self.assertEqual(b, [{'facility': 'b1', 'ratio': 'utilisation', 'value': '85.0041', 'limit': '85.00'}])


class ExportTests(S2Base):

    def test_export_xlsx_has_three_sheets(self):
        f = fac('x1')
        FacilityMonth.objects.create(facility=f, year=2026, month=2, drawn_balance=D('600000'))
        self.admin.put(API + 'cash/2026/10/cash/', {'amount': '999'}, format='json')
        r = self.admin.get(API + 'debt-cash/export/', {'year': 2026})
        self.assertEqual(r.status_code, 200)
        self.assertIn('attachment', r['Content-Disposition'])
        wb = openpyxl.load_workbook(io.BytesIO(r.content))
        self.assertEqual(wb.sheetnames, ['التسهيلات', 'النقدية ورأس المال العامل', 'النسب البنكية'])
        cells = [str(c) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for c in row
                 if c is not None]
        self.assertIn('x1', cells)
        # the register and its schedule are on the first sheet, one schedule row per instalment
        self.assertEqual(sum(1 for row in wb.worksheets[0].iter_rows(values_only=True) if 'x1' in row), 1 + 7)
        self.assertEqual(wb.worksheets[1].max_row, 1 + 12)
        self.assertEqual(wb.worksheets[2].max_row, 1 + 12)
        self.assertEqual(self.admin.get(API + 'debt-cash/export/', {'year': 'x'}).status_code, 400)
