"""Owner BI S2 — facility register and the deterministic repayment schedule (Task 1).

Money logic: Decimal 2dp ROUND_HALF_UP, rates percent/year; nothing reads SOFTECH."""
import io
from datetime import date
from decimal import Decimal as D

import openpyxl
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.audit.models import AuditLog
from apps.bi import debt
from apps.bi.official import FigureError
from apps.bi.models import Facility, FacilityMonth, FacilityRate


def _fac(code='f1', **kw):
    base = dict(code=code, lender='Bank', kind='term_loan', limit=D('1000000'), principal=D('1000000'),
                rate_type='fixed', fixed_rate=D('12'), start=date(2026, 1, 1), tenor_months=7,
                grace_months=0, repayment='equal_principal', payment_day=1)
    base.update(kw)
    return Facility.objects.create(**base)


class ScheduleTests(TestCase):
    def test_equal_principal_sums_exactly(self):
        rows = debt.schedule(_fac())
        self.assertEqual(len(rows), 7)
        self.assertEqual(sum(r.principal for r in rows), D('1000000.00'))
        self.assertTrue(all(r.principal == D('142857.14') for r in rows[:-1]))
        self.assertEqual(rows[-1].principal, D('142857.16'))
        self.assertEqual(rows[0].interest, D('10000.00'))
        self.assertEqual(rows[-1].closing, D('0.00'))
        self.assertEqual(rows[0].date, date(2026, 2, 1))
        self.assertTrue(all(r.phase == 'repay' for r in rows))

    def test_grace_is_interest_only(self):
        rows = debt.schedule(_fac(tenor_months=12, grace_months=3))
        self.assertEqual(len(rows), 12)
        for r in rows[:3]:
            self.assertEqual(r.phase, 'grace')
            self.assertEqual(r.principal, D('0.00'))
            self.assertEqual(r.interest, D('10000.00'))
            self.assertEqual(r.closing, D('1000000.00'))
        self.assertEqual([r.phase for r in rows[3:]], ['repay'] * 9)
        self.assertEqual(sum(r.principal for r in rows), D('1000000.00'))

    def test_annuity_constant_payment(self):
        rows = debt.schedule(_fac(principal=D('120000'), tenor_months=12, repayment='annuity'))
        self.assertTrue(all(r.payment == D('10661.85') for r in rows[:-1]))
        # The last payment absorbs the cent-rounding of the constant payment (0.0046 x ~12.7 = 0.06).
        self.assertLessEqual(abs(rows[-1].payment - D('10661.85')), D('0.10'))
        self.assertEqual(rows[-1].closing, D('0.00'))
        self.assertEqual(sum(r.principal for r in rows), D('120000.00'))

    def test_annuity_zero_rate_falls_back(self):
        rows = debt.schedule(_fac(principal=D('120000'), tenor_months=12, repayment='annuity',
                                  fixed_rate=D('0')))
        self.assertEqual(len(rows), 12)
        self.assertTrue(all(r.payment == D('10000.00') for r in rows))
        self.assertEqual(rows[-1].closing, D('0.00'))

    def test_floating_rate_change_recalculates(self):
        f = _fac(rate_type='floating', fixed_rate=None, margin=D('2'), principal=D('120000'),
                 tenor_months=12, repayment='annuity')
        FacilityRate.objects.create(facility=f, effective_from=date(2026, 1, 1), reference_rate=D('18'))
        FacilityRate.objects.create(facility=f, effective_from=date(2026, 8, 1), reference_rate=D('20'))
        rows = debt.schedule(f)
        self.assertEqual(rows[6].date, date(2026, 8, 1))
        self.assertTrue(all(r.rate_pct == D('20') for r in rows[:6]))
        self.assertTrue(all(r.rate_pct == D('22') for r in rows[6:]))
        self.assertEqual(len({r.payment for r in rows[:6]}), 1)
        self.assertNotEqual(rows[6].payment, rows[5].payment)
        self.assertEqual(rows[-1].closing, D('0.00'))

    def test_floating_without_rate_row(self):
        f = _fac(rate_type='floating', fixed_rate=None, margin=D('2'), repayment='annuity')
        self.assertIsNone(debt.rate_on(f, date(2026, 3, 1)))
        rows = debt.schedule(f)
        self.assertTrue(all(r.interest is None for r in rows))
        self.assertTrue(all(r.payment == r.principal for r in rows))
        self.assertEqual(sum(r.principal for r in rows), D('1000000.00'))

    def test_bullet(self):
        rows = debt.schedule(_fac(repayment='bullet', tenor_months=6))
        self.assertTrue(all(r.principal == D('0.00') for r in rows[:-1]))
        self.assertEqual(rows[-1].principal, D('1000000.00'))
        self.assertEqual(rows[0].interest, D('10000.00'))
        self.assertEqual(rows[-1].closing, D('0.00'))

    def test_revolving_interest_on_latest_actual(self):
        f = _fac(kind='revolving', repayment='revolving', principal=None, fixed_rate=D('24'),
                 limit=D('900000'), tenor_months=None, start=date(2020, 1, 1))
        rows = debt.schedule(f)
        self.assertEqual(len(rows), 12)
        self.assertTrue(all(r.phase == 'interest' for r in rows))
        self.assertTrue(all(r.interest == D('18000.00') for r in rows))      # on the limit
        FacilityMonth.objects.create(facility=f, year=2026, month=1, drawn_balance=D('300000'))
        FacilityMonth.objects.create(facility=f, year=2026, month=3, drawn_balance=D('500000'))
        rows = debt.schedule(f)
        self.assertTrue(all(r.interest == D('10000.00') and r.principal == D('0.00') for r in rows))
        self.assertEqual(len(debt.schedule(f, until=rows[2].date)), 3)

    def test_payment_day_clamped(self):
        rows = debt.schedule(_fac(start=date(2026, 1, 31), payment_day=31))
        self.assertEqual(rows[0].date, date(2026, 2, 28))
        self.assertEqual(rows[1].date, date(2026, 3, 31))

    def test_due_between_skips_closed_and_proposed(self):
        _fac('a')
        _fac('b', status='closed')
        _fac('c', status='proposed')
        out = debt.due_between(date(2026, 2, 1), date(2026, 3, 1))
        self.assertEqual({d['code'] for d in out}, {'a'})
        self.assertEqual([d['n'] for d in out], [1, 2])
        self.assertEqual(out[0]['amount'], D('142857.14') + D('10000.00'))
        self.assertEqual(set(out[0]), {'facility_id', 'code', 'lender', 'n', 'date', 'amount', 'phase', 'basis'})

    def test_clean_rejects_bad_terms(self):
        with self.assertRaises(ValidationError) as c:
            _fac('x', fixed_rate=None).full_clean()
        self.assertIn('fixed_rate', c.exception.message_dict)
        with self.assertRaises(ValidationError) as c:
            _fac('y', tenor_months=None).full_clean()
        self.assertIn('tenor_months', c.exception.message_dict)
        with self.assertRaises(ValidationError) as c:
            _fac('z', grace_months=7).full_clean()
        self.assertIn('grace_months', c.exception.message_dict)
        with self.assertRaises(ValidationError) as c:
            _fac('w', rate_type='floating', fixed_rate=None, margin=None).full_clean()
        self.assertIn('margin', c.exception.message_dict)


class ScheduleExtraTests(TestCase):
    def test_schedule_query_count_is_flat(self):
        def counted(tenor):
            f = _fac(f'fl{tenor}', rate_type='floating', fixed_rate=None, margin=D('2'),
                     principal=D('120000'), tenor_months=tenor, repayment='annuity')
            for i in range(1, 6):
                FacilityRate.objects.create(facility=f, effective_from=date(2026, i, 1), reference_rate=D('18') + i)
            with CaptureQueriesContext(connection) as ctx:
                rows = debt.schedule(f)
            self.assertEqual(len(rows), tenor)
            return len(ctx)
        n60 = counted(60)
        self.assertEqual(counted(12), n60)
        self.assertLessEqual(n60, 3)

    def test_interest_only_query_count_is_flat(self):
        f = _fac('rv', kind='revolving', repayment='revolving', principal=None, rate_type='floating',
                 fixed_rate=None, margin=D('1'), tenor_months=None)
        FacilityRate.objects.create(facility=f, effective_from=date(2020, 1, 1), reference_rate=D('20'))
        with CaptureQueriesContext(connection) as ctx:
            debt.schedule(f)
        self.assertLessEqual(len(ctx), 3)

    def test_due_between_amount_none_for_floating_without_rate(self):
        _fac('rv2', kind='revolving', repayment='revolving', principal=None, rate_type='floating',
             fixed_rate=None, margin=D('1'), tenor_months=None)
        out = debt.due_between(date(2020, 1, 1), date(2099, 1, 1))
        self.assertTrue(out)
        self.assertTrue(all(d['amount'] is None for d in out))

    def test_annuity_after_grace(self):
        rows = debt.schedule(_fac(principal=D('120000'), tenor_months=12, grace_months=3,
                                  repayment='annuity'))
        self.assertEqual([r.phase for r in rows], ['grace'] * 3 + ['repay'] * 9)
        self.assertTrue(all(r.principal == D('0.00') for r in rows[:3]))
        pay = rows[3].payment
        self.assertTrue(all(r.payment == pay for r in rows[3:-1]))
        self.assertLessEqual(abs(rows[-1].payment - pay), D('0.10'))
        self.assertEqual(rows[-1].closing, D('0.00'))
        self.assertEqual(sum(r.principal for r in rows), D('120000.00'))


def _xlsx(rows, header=('code', 'year', 'month', 'drawn_balance', 'interest', 'principal_paid', 'fees', 'note')):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(list(header))
    for r in rows:
        ws.append(list(r))
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


class ActualsTests(TestCase):
    def test_save_facility_audits_before_after(self):
        data = dict(code='nf', lender='B', kind='term_loan', limit='500000', principal='500000',
                    rate_type='fixed', fixed_rate='10', start=date(2026, 1, 1), tenor_months=12,
                    grace_months=0, repayment='equal_principal', payment_day=1)
        f = debt.save_facility(data, by=None)
        debt.save_facility({'limit': '600000'}, by=None, pk=f.pk)
        rows = list(AuditLog.objects.filter(action='bi_facility_changed').order_by('id'))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1].old_data['limit'], '500000.00')
        self.assertEqual(rows[1].new_data['limit'], '600000.00')
        self.assertIsNone(rows[0].old_data)

    def test_save_facility_runs_full_clean(self):
        with self.assertRaises(Exception):
            debt.save_facility(dict(code='bad', lender='B', kind='term_loan', limit='1', rate_type='fixed',
                                    start=date(2026, 1, 1), repayment='annuity'), by=None)
        self.assertFalse(Facility.objects.filter(code='bad').exists())

    def test_rate_save_and_delete_audited(self):
        f = _fac(rate_type='floating', fixed_rate=None, margin=D('2'))
        r = debt.save_rate(f, date(2026, 1, 1), '18.5', by=None)
        debt.save_rate(f, date(2026, 1, 1), '19', by=None)
        debt.delete_rate(r, by=None)
        self.assertEqual(AuditLog.objects.filter(action='bi_facility_rate_changed').count(), 3)
        self.assertFalse(FacilityRate.objects.exists())

    def test_save_month_upsert_and_audit(self):
        f = _fac()
        debt.save_month(f, 2026, 3, {'drawn_balance': '100', 'interest': '5'}, by=None)
        debt.save_month(f, 2026, 3, {'drawn_balance': '90', 'interest': '4'}, by=None)
        self.assertEqual(FacilityMonth.objects.count(), 1)
        self.assertEqual(AuditLog.objects.filter(action='bi_facility_month_changed').count(), 2)
        last = AuditLog.objects.filter(action='bi_facility_month_changed').order_by('-id').first()
        self.assertEqual(last.old_data['drawn_balance'], '100.00')
        self.assertEqual(last.new_data['drawn_balance'], '90.00')

    def test_save_month_rejects_negative_and_bad_month(self):
        f = _fac()
        with self.assertRaises(FigureError):
            debt.save_month(f, 2026, 3, {'interest': '-1'}, by=None)
        with self.assertRaises(FigureError):
            debt.save_month(f, 2026, 13, {'interest': '1'}, by=None)
        self.assertFalse(FacilityMonth.objects.exists())

    def test_template_has_row_per_active_facility_month(self):
        _fac('a')
        _fac('b', status='closed', closed_on=date(2025, 12, 31))
        wb = openpyxl.load_workbook(io.BytesIO(debt.template_xlsx(2026)))
        rows = list(wb.active.iter_rows(values_only=True))
        self.assertEqual(rows[0], tuple(debt.TEMPLATE_COLUMNS))
        self.assertEqual(len(rows), 13)
        self.assertEqual(rows[1][:3], ('a', 2026, 1))

    def test_upload_all_or_nothing(self):
        _fac('a')
        res = debt.load_xlsx(_xlsx([('a', 2026, 1, 100, 1, 0, 0, ''),
                                    ('nope', 2026, 2, 100, 1, 0, 0, '')]), by=None)
        self.assertFalse(res['ok'])
        self.assertEqual(res['errors'][0]['row'], 3)
        self.assertEqual(FacilityMonth.objects.count(), 0)
        self.assertFalse(AuditLog.objects.filter(action='bi_facility_upload').exists())

    def test_upload_rejects_bad_month_negative_text(self):
        _fac('a')
        res = debt.load_xlsx(_xlsx([('a', 2026, 13, 1, 0, 0, 0, ''), ('a', 2026, 2, -5, 0, 0, 0, ''),
                                    ('a', 2026, 3, 'abc', 0, 0, 0, '')]), by=None)
        self.assertFalse(res['ok'])
        self.assertEqual([e['row'] for e in res['errors']], [2, 3, 4])
        self.assertEqual(FacilityMonth.objects.count(), 0)

    def test_upload_saves_and_one_audit_row(self):
        _fac('a')
        _fac('b')
        res = debt.load_xlsx(_xlsx([('a', 2026, 1, 100, 1, 0, 0, ''), ('a', 2026, 2, 90, 1, 10, 0, 'x'),
                                    ('b', 2026, 1, 50, 1, 0, 0, ''), ('b', 2026, 2, None, None, None, None, '')]),
                             by=None)
        self.assertEqual(res, {'ok': True, 'saved': 3})
        self.assertEqual(FacilityMonth.objects.filter(source='upload').count(), 3)
        self.assertEqual(AuditLog.objects.filter(action='bi_facility_upload').count(), 1)
        self.assertFalse(AuditLog.objects.filter(action='bi_facility_month_changed').exists())

    def test_upload_rejects_duplicate_key(self):
        _fac('a')
        res = debt.load_xlsx(_xlsx([('a', 2026, 1, 100, 1, 0, 0, ''), ('a', 2026, 1, 90, 1, 0, 0, '')]), by=None)
        self.assertFalse(res['ok'])
        self.assertEqual(res['errors'][0]['row'], 3)
        self.assertEqual(FacilityMonth.objects.count(), 0)

    def test_drawn_at_missing_when_one_facility_has_no_row(self):
        a, b = _fac('a'), _fac('b')
        _fac('c', status='closed', closed_on=date(2026, 2, 28))
        self.assertIsNone(debt.drawn_at(2026, 3))
        debt.save_month(a, 2026, 3, {'drawn_balance': '100'}, by=None)
        self.assertIsNone(debt.drawn_at(2026, 3))
        debt.save_month(b, 2026, 3, {'drawn_balance': '50.5'}, by=None)
        self.assertEqual(debt.drawn_at(2026, 3), D('150.50'))


class InForceTests(TestCase):
    def test_closed_facility_counts_in_past_not_after_close(self):
        a = _fac('a', start=date(2023, 1, 1))
        c = _fac('c', start=date(2023, 1, 1), status='closed', closed_on=date(2025, 3, 31))
        debt.save_month(a, 2024, 6, {'drawn_balance': '100'}, by=None)
        self.assertIsNone(debt.drawn_at(2024, 6))          # c in force, no row
        debt.save_month(c, 2024, 6, {'drawn_balance': '40'}, by=None)
        self.assertEqual(debt.drawn_at(2024, 6), D('140.00'))
        debt.save_month(a, 2025, 5, {'drawn_balance': '70'}, by=None)
        self.assertEqual(debt.drawn_at(2025, 5), D('70.00'))   # c closed, not required

    def test_proposed_and_future_never_required(self):
        a = _fac('a')
        _fac('p', status='proposed')
        _fac('fut', start=date(2027, 1, 1))
        debt.save_month(a, 2026, 3, {'drawn_balance': '10'}, by=None)
        self.assertEqual(debt.drawn_at(2026, 3), D('10.00'))

    def test_none_when_nothing_in_force(self):
        self.assertIsNone(debt.drawn_at(2026, 3))

    def test_clean_rules(self):
        with self.assertRaises(ValidationError) as c:
            _fac('x', status='closed').full_clean()
        self.assertIn('closed_on', c.exception.message_dict)
        with self.assertRaises(ValidationError) as c:
            _fac('y', status='closed', closed_on=date(2025, 12, 31)).full_clean()
        self.assertIn('closed_on', c.exception.message_dict)

    def test_blank_drawn_balance_rejected(self):
        f = _fac('a')
        res = debt.load_xlsx(_xlsx([('a', 2026, 1, None, 5, 0, 0, '')]), by=None)
        self.assertFalse(res['ok'])
        self.assertEqual(res['errors'][0]['row'], 2)
        self.assertEqual(FacilityMonth.objects.count(), 0)
        with self.assertRaises(FigureError):
            debt.save_month(f, 2026, 1, {'interest': '5'}, by=None)

    def test_upload_audit_counts_overwritten(self):
        f = _fac('a')
        debt.save_month(f, 2026, 1, {'drawn_balance': '1'}, by=None)
        debt.load_xlsx(_xlsx([('a', 2026, 1, 9, 0, 0, 0, ''), ('a', 2026, 2, 9, 0, 0, 0, '')]), by=None)
        row = AuditLog.objects.get(action='bi_facility_upload')
        self.assertEqual(row.extra['overwritten'], 1)


class ConvertLoanOutflowTests(TestCase):
    def _outflow(self, **kw):
        from apps.finance.models import FixedOutflow
        base = dict(label='قسط بنك', category='loans', amount=D('50000'), frequency='monthly', day_of_month=5)
        base.update(kw)
        return FixedOutflow.objects.create(**base)

    def test_loan_outflows_lists_active_loans_only(self):
        a = self._outflow()
        self._outflow(label='x', category='rent')
        self._outflow(label='old', is_active=False)
        rows = debt.loan_outflows()
        self.assertEqual([r['id'] for r in rows], [a.id])
        self.assertEqual(set(rows[0]), {'id', 'label', 'amount', 'frequency', 'start', 'end'})

    def test_convert_loan_outflow_deactivates_and_audits(self):
        from apps.finance.models import ReconAuditEvent
        o = self._outflow()
        fac = _fac('conv1')
        debt.convert_loan_outflow(o.id, fac, by=None)
        o.refresh_from_db()
        self.assertFalse(o.is_active)
        a = AuditLog.objects.get(action='bi_loan_outflow_converted')
        self.assertEqual((a.old_data['is_active'], a.new_data['is_active']), (True, False))
        self.assertEqual(a.new_data['facility'], 'conv1')
        e = ReconAuditEvent.objects.get(action='cash_input_changed')
        self.assertEqual((e.before_state['is_active'], e.after_state['is_active']), (True, False))
        self.assertEqual(e.before_state['amount'], '50000.00')

    def test_convert_refuses_non_loans(self):
        o = self._outflow(category='rent')
        with self.assertRaises(FigureError):
            debt.convert_loan_outflow(o.id, _fac('conv2'), by=None)
        o.refresh_from_db()
        self.assertTrue(o.is_active)
        self.assertFalse(AuditLog.objects.filter(action='bi_loan_outflow_converted').exists())

    def test_convert_refuses_already_inactive(self):
        o = self._outflow(is_active=False)
        with self.assertRaises(FigureError):
            debt.convert_loan_outflow(o.id, _fac('conv3'), by=None)
        self.assertFalse(AuditLog.objects.filter(action='bi_loan_outflow_converted').exists())

    def test_convert_refuses_a_facility_that_is_not_active(self):
        o = self._outflow()
        for status in ('proposed', 'closed'):
            fac = _fac(f'conv-{status}', status=status, closed_on=date(2026, 3, 1) if status == 'closed' else None)
            with self.assertRaises(FigureError):
                debt.convert_loan_outflow(o.id, fac, by=None)
        o.refresh_from_db()
        self.assertTrue(o.is_active)
        self.assertFalse(AuditLog.objects.filter(action='bi_loan_outflow_converted').exists())


class FinalReviewTests(TestCase):
    def test_floating_term_loan_without_rate_has_no_amount(self):
        _fac('fl', rate_type='floating', fixed_rate=None, margin=D('1'), grace_months=2)
        out = debt.due_between(date(2026, 1, 1), date(2026, 12, 31))
        self.assertTrue(out)
        self.assertTrue(all(d['amount'] is None for d in out))        # grace rows too: never principal-only / 0.00

    def test_interest_on_limit_is_flagged_and_balance_is_not(self):
        a = _fac('a', kind='revolving', repayment='revolving', principal=None, tenor_months=None)
        b = _fac('b', kind='revolving', repayment='revolving', principal=None, tenor_months=None)
        FacilityMonth.objects.create(facility=b, year=2026, month=1, drawn_balance=D('500'))
        out = debt.due_between(date(2020, 1, 1), date(2099, 1, 1))
        self.assertEqual({d['basis'] for d in out if d['code'] == 'a'}, {'limit'})
        self.assertEqual({d['basis'] for d in out if d['code'] == 'b'}, {'balance'})
        self.assertEqual(a.limit, D('1000000'))

    def test_due_between_stops_at_closed_on(self):
        _fac('c', closed_on=date(2026, 3, 15))
        out = debt.due_between(date(2026, 1, 1), date(2026, 12, 31))
        self.assertEqual(max(d['date'] for d in out), date(2026, 3, 1))
        self.assertEqual(len(out), 2)          # Feb 1 and Mar 1; Apr 1 is after closed_on

    def test_interest_only_stops_at_end_of_tenor(self):
        _fac('lc', kind='lc', repayment='bullet', principal=None, start=date(2020, 1, 1), tenor_months=6)
        self.assertEqual(debt.due_between(date(2020, 1, 1), date(2099, 1, 1)), [])

    def test_interest_only_without_tenor_runs_12_months(self):
        _fac('od', kind='overdraft', repayment='revolving', principal=None, tenor_months=None)
        self.assertEqual(len(debt.due_between(date(2020, 1, 1), date(2099, 1, 1))), 12)

    def test_upload_replaces_whole_row_like_put(self):
        f = _fac('a')
        debt.save_month(f, 2026, 1, {'drawn_balance': '100', 'interest': '5', 'principal_paid': '7', 'fees': '2',
                                     'note': 'old'}, by=None)
        res = debt.load_xlsx(_xlsx([('a', 2026, 1, 90, None, None, 1, None)]), by=None)
        self.assertTrue(res['ok'])
        m = FacilityMonth.objects.get(facility=f, year=2026, month=1)
        self.assertEqual((m.drawn_balance, m.interest, m.principal_paid, m.fees, m.note),
                         (D('90'), D('0'), D('0'), D('1'), ''))

    def test_upload_blank_drawn_balance_still_rejected(self):
        _fac('a')
        res = debt.load_xlsx(_xlsx([('a', 2026, 1, None, 5, None, None, '')]), by=None)
        self.assertFalse(res['ok'])

    def test_negative_terms_rejected(self):
        for field, val in [('limit', D('-1')), ('principal', D('-1')), ('fixed_rate', D('-1')),
                           ('upfront_fee', D('-1')), ('annual_fee_pct', D('-1'))]:
            body = dict(code='n' + field.replace('_', ''), lender='B', kind='term_loan', limit=D('10'),
                        principal=D('10'), rate_type='fixed', fixed_rate=D('1'), start=date(2026, 1, 1),
                        tenor_months=5, repayment='bullet')
            body[field] = val
            with self.assertRaises(ValidationError, msg=field):
                debt.save_facility(body, by=None)
        with self.assertRaises(ValidationError):
            debt.save_facility(dict(code='nm', lender='B', kind='overdraft', limit=D('10'), rate_type='floating',
                                    margin=D('-1'), start=date(2026, 1, 1), repayment='revolving'), by=None)
