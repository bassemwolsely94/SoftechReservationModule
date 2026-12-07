"""Owner BI S3a Task 1 — plan tables and the draft → approved → locked lifecycle."""
from decimal import Decimal as D

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.audit.models import AuditLog
from apps.bi import access, plans
from apps.bi.models import BiLine, Plan, PlanAssumption, PlanEvent, PlanOpening, PlanRun
from apps.tests.factories import make_branch, make_user

DATA = {'name': 'موازنة 2027', 'kind': 'budget', 'base_year': 2026, 'base_month': 12, 'horizon_months': 12}


class PlanBase(TestCase):
    def setUp(self):
        self.branch = make_branch('فرع أ', 'B01')
        _, self.owner, _ = make_user('bi_owner', role='admin', branch=self.branch)
        _, self.acc, _ = make_user('bi_plan_acc', role='accountant', branch=self.branch)
        access.grant(self.owner, self.owner)
        access.grant(self.acc, self.owner)

    def approved(self, **kw):
        plan = plans.create({**DATA, **kw}, by=self.owner)
        PlanRun.objects.create(plan=plan, inputs_hash='h' * 64, inputs={}, results={}, engine_version=1)
        return plans.approve(plan, by=self.owner, inputs_hash='h' * 64)

    def audits(self, action):
        return AuditLog.objects.filter(action=action).count()


class LifecycleTests(PlanBase):
    def test_create_defaults(self):
        p = plans.create(DATA, by=self.owner)
        self.assertEqual((p.status, p.version), ('draft', 1))
        self.assertEqual(self.audits('bi_plan_changed'), 1)

    def test_horizon_bounds(self):
        for bad in (0, 73):
            with self.assertRaises(plans.PlanError):
                plans.create({**DATA, 'horizon_months': bad}, by=self.owner)
        plans.create({**DATA, 'horizon_months': 1}, by=self.owner)
        plans.create({**DATA, 'name': 'x', 'horizon_months': 72}, by=self.owner)

    def test_update_refused_when_approved(self):
        p = self.approved()
        n = self.audits('bi_plan_changed')
        with self.assertRaises(plans.PlanError):
            plans.update(p, {'name': 'غيره'}, by=self.owner)
        p.refresh_from_db()
        self.assertEqual(p.name, DATA['name'])
        self.assertEqual(self.audits('bi_plan_changed'), n)

    def test_delete_refused_when_approved(self):
        p = self.approved()
        n = self.audits('bi_plan_changed')
        with self.assertRaises(plans.PlanError):
            plans.delete(p, by=self.owner)
        self.assertTrue(Plan.objects.filter(pk=p.pk).exists())
        self.assertEqual(self.audits('bi_plan_changed'), n)

    def test_approve_needs_owner(self):
        p = plans.create(DATA, by=self.owner)
        PlanRun.objects.create(plan=p, inputs_hash='h' * 64, inputs={}, results={}, engine_version=1)
        with self.assertRaises(plans.PlanError):
            plans.approve(p, by=self.acc, inputs_hash='h' * 64)
        p.refresh_from_db()
        self.assertEqual(p.status, 'draft')
        self.assertEqual(plans.approve(p, by=self.owner, inputs_hash='h' * 64).status, 'approved')

    def test_approve_needs_matching_run(self):
        p = plans.create(DATA, by=self.owner)
        PlanRun.objects.create(plan=p, inputs_hash='a' * 64, inputs={}, results={}, engine_version=1)
        for h in ('b' * 64, None):
            with self.assertRaises(plans.PlanError):
                plans.approve(p, by=self.owner, inputs_hash=h)

    def test_revise_copies_children(self):
        p = plans.create(DATA, by=self.owner)
        for i, key in enumerate(('sales_growth_pct', 'gross_margin_pct')):
            PlanAssumption.objects.create(plan=p, key=key, year=2027, value=D('5'), note='n')
        PlanEvent.objects.create(plan=p, kind='capex', year=2027, month=3, label='x', amount=D('100'),
                                 life_months=12, note='n')
        for line in BiLine.objects.filter(kind='bs')[:3]:
            PlanOpening.objects.create(plan=p, line=line, amount=D('10'), source='entered')
        PlanRun.objects.create(plan=p, inputs_hash='h' * 64, inputs={}, results={}, engine_version=1)
        plans.approve(p, by=self.owner, inputs_hash='h' * 64)
        r = plans.revise(p, by=self.owner)
        self.assertEqual((r.version, r.parent_id, r.status), (2, p.pk, 'draft'))
        self.assertEqual((r.assumptions.count(), r.events.count(), r.openings.count()), (2, 1, 3))
        self.assertEqual(p.assumptions.count(), 2)

    def test_revise_twice_refused(self):
        p = self.approved()
        plans.revise(p, by=self.owner)
        with self.assertRaises(plans.PlanError):
            plans.revise(p, by=self.owner)

    def test_approving_revision_locks_parent(self):
        p = self.approved()
        r = plans.revise(p, by=self.owner)
        PlanRun.objects.create(plan=r, inputs_hash='r' * 64, inputs={}, results={}, engine_version=1)
        r = plans.approve(r, by=self.owner, inputs_hash='r' * 64)
        p.refresh_from_db()
        self.assertEqual(p.status, 'locked')
        self.assertEqual(r.status, 'approved')

    def test_lock_owner_only_and_approved_only(self):
        p = plans.create(DATA, by=self.owner)
        with self.assertRaises(plans.PlanError):
            plans.lock(p, by=self.owner)
        p = self.approved(name='y')
        with self.assertRaises(plans.PlanError):
            plans.lock(p, by=self.acc)
        self.assertEqual(plans.lock(p, by=self.owner).status, 'locked')


class ModelTests(PlanBase):
    def test_event_clean_per_kind(self):
        p = plans.create(DATA, by=self.owner)
        capex = PlanEvent(plan=p, kind='capex', year=2027, month=1, label='x', amount=D('1'), note='n')
        with self.assertRaises(ValidationError):
            capex.full_clean()
        loan = PlanEvent(plan=p, kind='facility_draw', year=2027, month=1, label='x', amount=D('1'),
                         fac_kind='term_loan', rate_pct=D('10'), repayment='annuity', note='n')
        with self.assertRaises(ValidationError):
            loan.full_clean()
        loan.tenor_months = 12
        loan.full_clean()

    def test_assumption_unique_with_null_branch(self):
        p = plans.create(DATA, by=self.owner)
        kw = dict(plan=p, key='stock_days', line='', year=2027, month=0, value=D('30'), note='n')
        PlanAssumption.objects.create(**kw)
        with self.assertRaises(IntegrityError), transaction.atomic():
            PlanAssumption.objects.create(**kw)
        PlanAssumption.objects.create(**kw, branch=self.branch)
        with self.assertRaises(IntegrityError), transaction.atomic():
            PlanAssumption.objects.create(**kw, branch=self.branch)
        self.assertEqual(p.assumptions.count(), 2)
