"""Owner Business Intelligence (apps/bi).

Company-level by design: nothing here is branch-scoped (finance ruling R7 / security decision B-1) —
the module is for the owners and their accountant, behind two locks (role + named grant), see access.py.
"""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class BiAccess(models.Model):
    """A NAMED staff member allowed into owner BI (the second lock, on top of RBAC module `bi`).
    Grants/revokes are kept (revoked_at) and written to AuditLog. Mirrors PicAnalyticsAccess."""
    staff = models.ForeignKey('users.StaffProfile', on_delete=models.CASCADE, related_name='bi_grants')
    note = models.CharField(max_length=255, blank=True)
    granted_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True, related_name='+')
    granted_at = models.DateTimeField(auto_now_add=True)
    revoked_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-granted_at']
        constraints = [models.UniqueConstraint(fields=['staff'], condition=models.Q(revoked_at__isnull=True),
                                               name='uniq_active_bi_access')]
        verbose_name = 'صلاحية ذكاء الأعمال'
        verbose_name_plural = 'صلاحيات ذكاء الأعمال'

    def __str__(self):
        return f'{self.staff_id} {"revoked" if self.revoked_at else "active"}'


class BiLine(models.Model):
    """The line catalogue: income-statement lines, balance-sheet lines and the two drivers.
    Totals (is_total) are computed at read time and never stored in ActualMonth."""
    KIND_CHOICES = [('is', 'قائمة الدخل'), ('bs', 'الميزانية'), ('driver', 'محرك')]
    SIDE_CHOICES = [('asset', 'أصول'), ('liability', 'التزامات'), ('equity', 'حقوق ملكية')]

    code = models.CharField(max_length=40, unique=True)
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    label_ar = models.CharField(max_length=120)
    label_en = models.CharField(max_length=120)
    order = models.PositiveIntegerField(unique=True)
    is_total = models.BooleanField(default=False)
    bs_side = models.CharField(max_length=10, choices=SIDE_CHOICES, blank=True, default='')

    class Meta:
        ordering = ['order']

    def __str__(self):
        return self.code


class OfficialFigure(models.Model):
    """An accountant-entered official (audited / filed) figure for a year or its first half."""
    PERIOD_CHOICES = [('FY', 'FY'), ('H1', 'H1')]

    year = models.PositiveIntegerField()
    period = models.CharField(max_length=2, choices=PERIOD_CHOICES)
    line = models.ForeignKey(BiLine, on_delete=models.PROTECT, related_name='official_figures')
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    source_note = models.CharField(max_length=255, blank=True)
    entered_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['year', 'period', 'line'], name='uniq_bi_official')]


class TopUp(models.Model):
    """An accountant top-up on an income-statement line (month null = whole year), spread by `rule`."""
    RULE_CHOICES = [('sales_share', 'sales_share'), ('hq_only', 'hq_only'),
                    ('equal_live', 'equal_live'), ('fixed', 'fixed')]

    year = models.PositiveIntegerField()
    month = models.PositiveSmallIntegerField(null=True, blank=True)
    line = models.ForeignKey(BiLine, on_delete=models.PROTECT, related_name='top_ups',
                             limit_choices_to={'kind': 'is'})
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    rule = models.CharField(max_length=12, choices=RULE_CHOICES)
    fixed_split = models.JSONField(default=dict, blank=True)     # {branch_id: amount} for rule 'fixed'
    note = models.CharField(max_length=255, blank=True)
    entered_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')


class BranchHistory(models.Model):
    """When a branch opened/closed (first of the month) — drives live-branch counts and spreads."""
    SOURCE_CHOICES = [('derived', 'derived'), ('manual', 'manual')]

    branch = models.OneToOneField('branches.Branch', on_delete=models.PROTECT, related_name='bi_history')
    opened = models.DateField()
    closed = models.DateField(null=True, blank=True)
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default='derived')


class BackfillMonth(models.Model):
    """Progress/outcome of the history backfill, one row per month."""
    STATUS_CHOICES = [('pending', 'pending'), ('done', 'done'), ('no_source', 'no_source'),
                      ('failed', 'failed')]

    year = models.PositiveIntegerField()
    month = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending')
    rows = models.PositiveIntegerField(default=0)
    error = models.TextField(blank=True)
    ran_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['year', 'month'], name='uniq_bi_backfill_month')]


class ActualMonth(models.Model):
    """One actual figure per (month, branch or company-level, line, source). Company-level rows have
    branch NULL. Postgres treats NULLs as distinct in a plain unique constraint (Django 4.2 has no
    nulls_distinct), so uniqueness is two partial constraints."""
    SOURCE_CHOICES = [('softech', 'softech'), ('gl', 'gl'), ('topup', 'topup')]

    year = models.PositiveIntegerField()
    month = models.PositiveSmallIntegerField()
    branch = models.ForeignKey('branches.Branch', on_delete=models.PROTECT, null=True, blank=True,
                               related_name='bi_actuals')
    line = models.ForeignKey(BiLine, on_delete=models.PROTECT, related_name='actuals')
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES)
    provisional = models.BooleanField(default=False)
    built_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=['year', 'month'], name='bi_actual_ym_idx')]
        constraints = [
            models.UniqueConstraint(fields=['year', 'month', 'branch', 'line', 'source'],
                                    condition=models.Q(branch__isnull=False), name='uniq_bi_actual_branch'),
            models.UniqueConstraint(fields=['year', 'month', 'line', 'source'],
                                    condition=models.Q(branch__isnull=True), name='uniq_bi_actual_company'),
        ]


class ReconNote(models.Model):
    """The accountant's explanation of a difference between our figure and the official one."""
    year = models.PositiveIntegerField()
    line = models.ForeignKey(BiLine, on_delete=models.PROTECT, related_name='recon_notes')
    explanation = models.TextField()
    difference_at_note = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    entered_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['year', 'line'], name='uniq_bi_recon_note')]


class ReferencePlan(models.Model):
    """A reference plan imported from the owner's workbook (e.g. the 20M facility plan). Read-only
    comparison data: years = {"2025": {line_code: amount}}. Never feeds actuals."""
    name = models.CharField(max_length=200, unique=True)
    source_file = models.CharField(max_length=255, blank=True)
    years = models.JSONField(default=dict)
    assumptions_text = models.TextField(blank=True)
    imported_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='+')
    imported_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name


class Facility(models.Model):
    """A bank facility (overdraft, revolving line, term loan, L/C, supplier credit). Company-level.
    Terms only: fees here are recorded terms (not in the schedule); the bank's actual charges go in
    FacilityMonth.fees. Money is Decimal 2dp, rates are percent per year with 4dp."""
    KIND_CHOICES = [('overdraft', 'جاري مدين'), ('revolving', 'خط متجدد'), ('term_loan', 'قرض لأجل'),
                    ('lc', 'اعتماد مستندي'), ('supplier_credit', 'ائتمان موردين')]
    RATE_CHOICES = [('fixed', 'ثابت'), ('floating', 'متغير')]
    REPAYMENT_CHOICES = [('equal_principal', 'أقساط أصل متساوية'), ('annuity', 'قسط ثابت'),
                         ('bullet', 'دفعة واحدة'), ('revolving', 'متجدد')]
    STATUS_CHOICES = [('proposed', 'مقترح'), ('active', 'ساري'), ('closed', 'مغلق')]

    code = models.SlugField(max_length=60, unique=True)
    lender = models.CharField(max_length=200)
    kind = models.CharField(max_length=20, choices=KIND_CHOICES)
    limit = models.DecimalField(max_digits=18, decimal_places=2, validators=[MinValueValidator(0)])
    principal = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])

    rate_type = models.CharField(max_length=10, choices=RATE_CHOICES)
    fixed_rate = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True, validators=[MinValueValidator(0)])
    margin = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True, validators=[MinValueValidator(0)])

    start = models.DateField()
    tenor_months = models.PositiveSmallIntegerField(null=True, blank=True)
    grace_months = models.PositiveSmallIntegerField(default=0)
    repayment = models.CharField(max_length=20, choices=REPAYMENT_CHOICES)
    payment_day = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1),
                                                                          MaxValueValidator(31)])

    upfront_fee = models.DecimalField(max_digits=18, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    annual_fee_pct = models.DecimalField(max_digits=7, decimal_places=4, default=0, validators=[MinValueValidator(0)])

    collateral_note = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='active')
    closed_on = models.DateField(null=True, blank=True)

    dscr_min = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal('1.25'))
    debt_ebitda_max = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal('3.00'))
    utilisation_max_pct = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal('85.00'))

    note = models.CharField(max_length=255, blank=True)
    entered_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['code']
        verbose_name = 'تسهيل بنكي'
        verbose_name_plural = 'التسهيلات البنكية'

    def __str__(self):
        return self.code

    def clean(self):
        errors = {}
        if self.rate_type == 'fixed' and self.fixed_rate is None:
            errors['fixed_rate'] = 'السعر الثابت مطلوب'
        if self.rate_type == 'floating' and self.margin is None:
            errors['margin'] = 'الهامش مطلوب للسعر المتغير'
        if self.kind == 'term_loan':
            if self.principal is None:
                errors['principal'] = 'أصل القرض مطلوب'
            if self.tenor_months is None:
                errors['tenor_months'] = 'مدة القرض مطلوبة'
        if self.tenor_months is not None and self.grace_months >= self.tenor_months:
            errors['grace_months'] = 'فترة السماح يجب أن تكون أقل من المدة'
        if self.status == 'closed' and self.closed_on is None:
            errors['closed_on'] = 'تاريخ الإغلاق مطلوب للتسهيل المغلق'
        if self.closed_on is not None and self.start is not None and self.closed_on < self.start:
            errors['closed_on'] = 'تاريخ الإغلاق قبل تاريخ البداية'
        if errors:
            raise ValidationError(errors)


class FacilityRate(models.Model):
    """A reference-rate observation for a floating facility (rate = reference_rate + facility margin)."""
    facility = models.ForeignKey(Facility, on_delete=models.CASCADE, related_name='rates')
    effective_from = models.DateField()
    reference_rate = models.DecimalField(max_digits=7, decimal_places=4)
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['facility', 'effective_from']
        constraints = [models.UniqueConstraint(fields=['facility', 'effective_from'],
                                               name='uniq_bi_facility_rate')]


class FacilityMonth(models.Model):
    """What the bank actually did in a month: drawn balance, interest, principal paid, fees."""
    SOURCE_CHOICES = [('manual', 'manual'), ('upload', 'upload')]

    facility = models.ForeignKey(Facility, on_delete=models.PROTECT, related_name='months')
    year = models.PositiveIntegerField()
    month = models.PositiveSmallIntegerField()
    drawn_balance = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    interest = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    principal_paid = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    fees = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default='manual')
    note = models.CharField(max_length=255, blank=True)
    entered_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['facility', 'year', 'month']
        constraints = [models.UniqueConstraint(fields=['facility', 'year', 'month'],
                                               name='uniq_bi_facility_month')]


class WorkingCapitalFigure(models.Model):
    """A month-end balance (cash / inventory / receivables / payables) for the cash-cycle history.
    'entered' = the accountant's figure; 'captured' = the month-end job's snapshot of the live engines
    (P-41 receivables, P-42 payables, stock valuation, P-40 cash). Company-level; missing is never 0."""
    FIELD_CHOICES = [('cash', 'cash'), ('inventory', 'inventory'), ('receivables', 'receivables'),
                     ('payables', 'payables')]
    SOURCE_CHOICES = [('entered', 'entered'), ('captured', 'captured')]

    year = models.PositiveIntegerField()
    month = models.PositiveSmallIntegerField()
    field = models.CharField(max_length=12, choices=FIELD_CHOICES)
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES)
    basis = models.CharField(max_length=40, blank=True)
    note = models.CharField(max_length=255, blank=True)
    entered_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['year', 'month', 'field']
        constraints = [models.UniqueConstraint(fields=['year', 'month', 'field', 'source'],
                                               name='uniq_bi_working_capital')]
