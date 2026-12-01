"""Owner Business Intelligence (apps/bi).

Company-level by design: nothing here is branch-scoped (finance ruling R7 / security decision B-1) —
the module is for the owners and their accountant, behind two locks (role + named grant), see access.py.
"""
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
