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


# ── S3a: the planning engine's tables. Company-level like the rest of the module (R7 / B-1);
# `branch` on an assumption or event is a dimension, not a scope.

class Plan(models.Model):
    """A budget, a long-range plan or a study. draft → approved → locked; only a draft can change.
    Changing an approved plan means a revision (version + 1, parent = the approved one)."""
    KIND_CHOICES = [('budget', 'موازنة'), ('long_range', 'خطة طويلة المدى'), ('study', 'دراسة')]
    STATUS_CHOICES = [('draft', 'مسودة'), ('approved', 'معتمدة'), ('locked', 'مقفلة')]

    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=12, choices=KIND_CHOICES)
    base_year = models.PositiveIntegerField(validators=[MinValueValidator(2020), MaxValueValidator(2100)])
    base_month = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(12)])
    horizon_months = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(72)])
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='draft')
    version = models.PositiveIntegerField(default=1)
    parent = models.ForeignKey('self', on_delete=models.PROTECT, null=True, blank=True, related_name='revisions')
    note = models.TextField(blank=True)
    approved_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='+')
    approved_at = models.DateTimeField(null=True, blank=True)
    # the run this plan was approved with: an approved plan never changes, so the results it shows are this one
    approved_run = models.ForeignKey('PlanRun', on_delete=models.PROTECT, null=True, blank=True,
                                     related_name='+')
    entered_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-id']
        constraints = [models.UniqueConstraint(fields=['name', 'version'], name='uniq_bi_plan_name_version')]
        verbose_name = 'خطة'
        verbose_name_plural = 'الخطط'

    def __str__(self):
        return f'{self.name} v{self.version}'


class PlanAssumption(models.Model):
    """One driver value. `line` is a line code or '' (key takes none), `month` 0 = the whole year,
    `branch` null = the company. NULL branches are distinct in a plain unique constraint, so
    uniqueness is two partial constraints (same pattern as ActualMonth)."""
    KEY_CHOICES = [
        ('sales_growth_pct', 'نمو المبيعات %'),
        ('gross_margin_pct', 'هامش الربح الإجمالي %'),
        ('line', 'بند (نسبة من المبيعات أو مبلغ ثابت)'),
        ('stock_days', 'أيام المخزون'),
        ('receivable_days', 'أيام التحصيل'),
        ('supplier_days', 'أيام السداد للموردين'),
        ('tax_rate_pct', 'معدل الضريبة %'),
        ('inflation_pct', 'التضخم %'),
        ('owner_drawings', 'مسحوبات الملاك (شهريًا)'),
    ]
    MODE_CHOICES = [('', ''), ('growth', 'نمو'), ('pct_sales', '% من المبيعات'), ('fixed_branch', 'ثابت لكل فرع')]

    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name='assumptions')
    key = models.CharField(max_length=30, choices=KEY_CHOICES)
    line = models.CharField(max_length=40, blank=True, default='')
    mode = models.CharField(max_length=14, choices=MODE_CHOICES, blank=True, default='')
    year = models.PositiveIntegerField()
    month = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(12)])
    branch = models.ForeignKey('branches.Branch', on_delete=models.PROTECT, null=True, blank=True,
                               related_name='bi_plan_assumptions')
    value = models.DecimalField(max_digits=18, decimal_places=4)
    note = models.CharField(max_length=255)
    entered_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['plan', 'key', 'line', 'year', 'month', 'branch'],
                                    condition=models.Q(branch__isnull=False), name='uniq_bi_plan_assump_branch'),
            models.UniqueConstraint(fields=['plan', 'key', 'line', 'year', 'month'],
                                    condition=models.Q(branch__isnull=True), name='uniq_bi_plan_assump_company'),
        ]


class PlanShift(models.Model):
    """One stress-test shift of a plan's low or high scenario (ruling Q7): a delta the engine adds to
    what it resolved. No row = 0. Not a plan input (it never enters the inputs hash). Company-level."""
    SCENARIO_CHOICES = [('low', 'منخفض'), ('high', 'مرتفع')]
    KEY_CHOICES = [
        ('sales_growth_pct', 'نمو المبيعات'),
        ('gross_margin_pct', 'هامش الربح الإجمالي'),
        ('inflation_pct', 'التضخم'),
        ('expenses_pct', 'المصروفات العمومية والبيعية'),
        ('stock_days', 'أيام المخزون'),
        ('receivable_days', 'أيام التحصيل'),
        ('supplier_days', 'أيام السداد للموردين'),
        ('rate_pct', 'سعر الفائدة'),
    ]
    # points = percentage points, pct = a relative percentage, days = days (ruling Q5 / D)
    UNITS = {'sales_growth_pct': 'points', 'gross_margin_pct': 'points', 'inflation_pct': 'points',
             'expenses_pct': 'pct', 'stock_days': 'days', 'receivable_days': 'days', 'supplier_days': 'days',
             'rate_pct': 'points'}

    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name='shifts')
    scenario = models.CharField(max_length=4, choices=SCENARIO_CHOICES)
    key = models.CharField(max_length=30, choices=KEY_CHOICES)
    value = models.DecimalField(max_digits=9, decimal_places=4)
    entered_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['plan', 'scenario', 'key'], name='uniq_bi_plan_shift')]


class PlanEvent(models.Model):
    """A dated event inside a plan: a branch opening or closing, a capex purchase, a facility draw."""
    KIND_CHOICES = [('branch_open', 'فتح فرع'), ('branch_close', 'إغلاق فرع'), ('capex', 'إنفاق رأسمالي'),
                    ('facility_draw', 'سحب تسهيل')]

    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name='events')
    kind = models.CharField(max_length=14, choices=KIND_CHOICES)
    year = models.PositiveIntegerField()
    month = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(12)])
    label = models.CharField(max_length=200)
    branch = models.ForeignKey('branches.Branch', on_delete=models.PROTECT, null=True, blank=True,
                               related_name='bi_plan_events')
    amount = models.DecimalField(max_digits=18, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    life_months = models.PositiveSmallIntegerField(null=True, blank=True)
    mature_sales = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    ramp_months = models.PositiveSmallIntegerField(null=True, blank=True)
    monthly_cost = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    margin_pct = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True)
    fac_kind = models.CharField(max_length=20, blank=True, default='', choices=Facility.KIND_CHOICES)
    rate_pct = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True)
    tenor_months = models.PositiveSmallIntegerField(null=True, blank=True)
    grace_months = models.PositiveSmallIntegerField(default=0)
    repayment = models.CharField(max_length=20, blank=True, default='', choices=Facility.REPAYMENT_CHOICES)
    upfront_fee = models.DecimalField(max_digits=18, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    note = models.CharField(max_length=255)
    entered_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['year', 'month', 'id']

    def clean(self):
        errors = {}
        if self.kind == 'branch_open':
            if self.mature_sales is None:
                errors['mature_sales'] = 'المبيعات عند النضج مطلوبة'
            if self.monthly_cost is None:
                errors['monthly_cost'] = 'التكلفة الشهرية مطلوبة'
        elif self.kind == 'branch_close':
            if self.branch_id is None:
                errors['branch'] = 'الفرع مطلوب'
        elif self.kind == 'capex':
            if not self.life_months or self.life_months < 1:
                errors['life_months'] = 'العمر الإنتاجي بالأشهر مطلوب'
        elif self.kind == 'facility_draw':
            if not self.fac_kind:
                errors['fac_kind'] = 'نوع التسهيل مطلوب'
            if self.rate_pct is None:
                errors['rate_pct'] = 'سعر الفائدة مطلوب'
            if not self.repayment:
                errors['repayment'] = 'طريقة السداد مطلوبة'
            if self.fac_kind == 'term_loan' and not self.tenor_months:
                errors['tenor_months'] = 'مدة القرض مطلوبة'
        if self.ramp_months is not None and not 1 <= self.ramp_months <= 36:
            errors['ramp_months'] = 'مدة النمو حتى النضج بين 1 و 36 شهرًا'
        for field, text in (('rate_pct', 'سعر الفائدة'), ('mature_sales', 'المبيعات عند النضج'),
                            ('monthly_cost', 'التكلفة الشهرية'), ('upfront_fee', 'الرسوم المقدّمة')):
            v = getattr(self, field)
            if v is not None and v < 0:
                errors.setdefault(field, f'{text} لا يكون سالبًا')
        if self.tenor_months and (self.grace_months or 0) >= self.tenor_months:
            errors['grace_months'] = 'مدة السماح يجب أن تكون أقل من مدة القرض'
        if errors:
            raise ValidationError(errors)


class PlanOpening(models.Model):
    """An opening balance-sheet line for a plan: `official` = copied from the official figures,
    `entered` = typed by the owner."""
    SOURCE_CHOICES = [('official', 'official'), ('entered', 'entered')]

    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name='openings')
    line = models.ForeignKey(BiLine, on_delete=models.PROTECT, related_name='plan_openings',
                             limit_choices_to={'kind': 'bs'})
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES)
    entered_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['plan', 'line'], name='uniq_bi_plan_opening')]


class PlanRun(models.Model):
    """A stored engine run, keyed by the hash of its inputs and the engine version."""
    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name='runs')
    inputs_hash = models.CharField(max_length=64)
    inputs = models.JSONField()
    results = models.JSONField()
    engine_version = models.PositiveIntegerField()
    ran_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True, blank=True,
                               related_name='+')
    ran_at = models.DateTimeField(auto_now_add=True)
    entered_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['plan', 'inputs_hash', 'engine_version'],
                                               name='uniq_bi_plan_run')]
