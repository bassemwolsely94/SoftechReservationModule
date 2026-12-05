"""Owner BI S2 — facility register and the deterministic repayment schedule (Task 1).

Money logic: Decimal 2dp ROUND_HALF_UP, rates percent/year; nothing reads SOFTECH."""
from datetime import date
from decimal import Decimal as D

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.bi import debt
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
        self.assertEqual(set(out[0]), {'facility_id', 'code', 'lender', 'n', 'date', 'amount', 'phase'})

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
