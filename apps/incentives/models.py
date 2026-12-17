"""
apps/incentives/models.py  —  v4

Item-based sales incentive engine — data models.

Flow:
  IncentiveProgram      → campaign (date range, period type)
  IncentiveRule         → per-item / per-category rules inside a program
  IncentiveRuleItem     → items belonging to a multi-item rule (CSV or manual)
  IncentiveTransaction  → one ERP line that matched a rule (immutable audit trail)
  IncentiveSettlement   → aggregated settled amount per user per period
  AdjustmentEntry       → manual +/- corrections to a settlement
  IncentiveCalculationLog → audit log of every calculate() / simulate() run
"""
from django.db import models
from decimal import Decimal


# ─────────────────────────────────────────────────────────────────────────────
# Incentive Program
# ─────────────────────────────────────────────────────────────────────────────

class IncentiveProgram(models.Model):
    PERIOD_CHOICES = [
        ('weekly',  'أسبوعي'),
        ('monthly', 'شهري'),
        ('custom',  'مخصص'),
    ]

    name               = models.CharField(max_length=200, verbose_name='اسم البرنامج')
    description        = models.TextField(blank=True, verbose_name='الوصف')
    start_date         = models.DateField(verbose_name='تاريخ البداية')
    end_date           = models.DateField(verbose_name='تاريخ النهاية')
    calculation_period = models.CharField(
        max_length=10, choices=PERIOD_CHOICES, default='monthly',
        verbose_name='دورة الاحتساب',
    )
    is_active  = models.BooleanField(default=True, verbose_name='نشط')

    # ── Supplier / sponsor ────────────────────────────────────────────────────
    sponsor_name = models.CharField(
        max_length=200, blank=True,
        verbose_name='اسم الجهة الراعية',
        help_text='اسم المورد أو الشركة التي تموّل البرنامج جزئياً أو كلياً',
    )
    sponsor_contribution_pct = models.DecimalField(
        max_digits=6, decimal_places=3,
        null=True, blank=True,
        verbose_name='نسبة مساهمة الراعي %',
        help_text='0–100. مثال: 60 = الراعي يتحمّل 60%، الصيدلية تتحمّل 40%',
    )

    created_by = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='incentive_programs',
        verbose_name='أُنشئ بواسطة',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = 'برنامج حوافز'
        verbose_name_plural = 'برامج الحوافز'
        ordering            = ['-created_at']

    def __str__(self):
        return self.name


# ─────────────────────────────────────────────────────────────────────────────
# Incentive Rule
# ─────────────────────────────────────────────────────────────────────────────

class IncentiveRule(models.Model):
    TYPE_CHOICES = [
        ('percent',            'نسبة مئوية % من صافي البيع'),
        ('fixed',              'مبلغ ثابت / وحدة (قديم)'),     # backward-compat alias
        ('fixed_per_unit',     'مبلغ ثابت / وحدة'),
        ('fixed_per_transaction', 'مبلغ ثابت / فاتورة'),
        ('tiered',             'متدرج (سلاب)'),
        ('target_based',       'قائم على الهدف (شرائح إنجاز)'),
    ]

    program   = models.ForeignKey(
        IncentiveProgram, on_delete=models.CASCADE,
        related_name='rules', verbose_name='البرنامج',
    )
    rule_name = models.CharField(max_length=200, blank=True, verbose_name='اسم القاعدة')

    # ── Item / category targeting ─────────────────────────────────────────────
    item_code     = models.CharField(
        max_length=50, blank=True, verbose_name='كود الصنف (صنف وحيد)',
        help_text='اتركه فارغاً عند استخدام قائمة الأصناف (IncentiveRuleItem)',
    )
    item_name     = models.CharField(
        max_length=300, blank=True, verbose_name='اسم الصنف (للعرض)',
    )
    category_code = models.CharField(
        max_length=50, blank=True, verbose_name='كود الفئة (groupcode)',
        help_text='معلوماتي فقط — لا يُطبَّق في المحرك',
    )

    # ── Incentive calculation ─────────────────────────────────────────────────
    incentive_type  = models.CharField(
        max_length=25, choices=TYPE_CHOICES, default='percent',
        verbose_name='نوع الحافز',
    )
    incentive_value = models.DecimalField(
        max_digits=10, decimal_places=4, verbose_name='قيمة الحافز',
        help_text=(
            'نسبة (0–100) لـ percent | مبلغ لكل وحدة لـ fixed* | '
            'مبلغ ثابت للفاتورة لـ fixed_per_transaction | '
            'غير مستخدم عند tiered (استخدم slab_config)'
        ),
    )

    # ── Tiered / slab config ──────────────────────────────────────────────────
    # JSON format:
    # {
    #   "type": "percent" | "fixed_per_unit",
    #   "slabs": [
    #     {"min_qty": 0,   "max_qty": 49,  "rate": 2.0},
    #     {"min_qty": 50,  "max_qty": 199, "rate": 5.0},
    #     {"min_qty": 200, "max_qty": null, "rate": 10.0}
    #   ]
    # }
    # Applied to TOTAL period qty per (user, item).  The matching slab rate
    # is applied to ALL units (not incrementally).
    slab_config = models.JSONField(
        null=True, blank=True,
        verbose_name='إعداد السلاب (للنوع المتدرج)',
    )

    # ── Standard conditions ───────────────────────────────────────────────────
    min_qty = models.DecimalField(
        max_digits=10, decimal_places=3, default=Decimal('0'),
        verbose_name='الحد الأدنى للكمية (لكل حركة)',
    )
    min_total_qty_in_period = models.DecimalField(
        max_digits=10, decimal_places=3, null=True, blank=True,
        verbose_name='الحد الأدنى لإجمالي الكمية في الفترة',
        help_text='القاعدة لا تُطبَّق إلا إذا بلغت الكمية الإجمالية للصنف هذا الحد',
    )

    # ── Person / branch / time filters ───────────────────────────────────────
    person_code_filter = models.CharField(
        max_length=50, blank=True, verbose_name='فلتر كود المندوب (phcode)',
        help_text='فارغ = يُطبَّق على جميع المندوبين',
    )
    branch_filter = models.CharField(
        max_length=50, blank=True, verbose_name='فلتر الفرع (branchcode)',
        help_text='فارغ = جميع الفروع',
    )
    # Transactions must fall within this time window (server time)
    time_window_start = models.TimeField(
        null=True, blank=True, verbose_name='بداية النافذة الزمنية',
    )
    time_window_end = models.TimeField(
        null=True, blank=True, verbose_name='نهاية النافذة الزمنية',
    )
    expiry_within_days = models.PositiveIntegerField(
        null=True, blank=True, verbose_name='أيام الصلاحية',
        help_text='تنطبق فقط على وحدات تنتهي صلاحيتها خلال N يوم',
    )

    # ── Near-expiry: origin filter ────────────────────────────────────────────
    IMPORTED_FILTER_CHOICES = [
        ('any',      'الكل (محلي + مستورد)'),
        ('local',    'محلي فقط'),
        ('imported', 'مستورد فقط'),
    ]
    is_imported_filter = models.CharField(
        max_length=10,
        choices=IMPORTED_FILTER_CHOICES,
        default='any',
        verbose_name='فلتر المصدر',
        help_text='any = لا فلترة | local = محلي فقط | imported = مستورد فقط',
    )
    origin_codes = models.JSONField(
        null=True, blank=True,
        verbose_name='كودات المصدر',
        help_text=(
            'قائمة كودات الدولة (itemorigincode) المسموح بها. '
            'فارغ = جميع المصادر.'
        ),
    )

    # ── Near-expiry: margin filter ────────────────────────────────────────────
    margin_min = models.DecimalField(
        max_digits=7, decimal_places=3,
        null=True, blank=True,
        verbose_name='الحد الأدنى لهامش الربح %',
        help_text='مثال: 15 — تُطبَّق فقط على أصناف هامش ربحها >= 15%',
    )
    margin_max = models.DecimalField(
        max_digits=7, decimal_places=3,
        null=True, blank=True,
        verbose_name='الحد الأقصى لهامش الربح %',
        help_text='مثال: 40 — تُطبَّق فقط على أصناف هامش ربحها <= 40%',
    )

    # ── Near-expiry: pack price filter ────────────────────────────────────────
    pack_price_min = models.DecimalField(
        max_digits=10, decimal_places=3,
        null=True, blank=True,
        verbose_name='الحد الأدنى لسعر العبوة',
        help_text='مثال: 50 — تُطبَّق فقط على أصناف سعرها >= 50',
    )
    pack_price_max = models.DecimalField(
        max_digits=10, decimal_places=3,
        null=True, blank=True,
        verbose_name='الحد الأقصى لسعر العبوة',
        help_text='مثال: 500 — تُطبَّق فقط على أصناف سعرها <= 500',
    )

    # ── Target-based incentive ────────────────────────────────────────────────
    target_qty = models.DecimalField(
        max_digits=12, decimal_places=3,
        null=True, blank=True,
        verbose_name='الهدف الكمي (وحدات/فترة)',
        help_text='الكمية الكاملة المستهدفة (100%) لكل مندوب. مطلوب عند نوع target_based.',
    )
    # JSON: {"tiers": [{"min_pct": 80, "max_pct": 99, "rate": 5.0, "type": "fixed_per_unit"}, ...]}
    target_tiers = models.JSONField(
        null=True, blank=True,
        verbose_name='شرائح الإنجاز (target_based)',
        help_text='شرائح نسب الإنجاز والمكافآت المقابلة لها',
    )

    # ── Priority / active ─────────────────────────────────────────────────────
    priority  = models.PositiveIntegerField(
        default=0, verbose_name='الأولوية',
        help_text='الرقم الأقل = أولوية أعلى عند التعارض (0 = الأعلى أولوية)',
    )
    is_active = models.BooleanField(default=True, verbose_name='نشطة')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = 'قاعدة حوافز'
        verbose_name_plural = 'قواعد الحوافز'
        ordering            = ['priority', 'item_code']

    def __str__(self):
        target = self.rule_name or self.item_name or self.item_code or f'فئة {self.category_code}'
        return f'{self.program.name} — {target}'


# ─────────────────────────────────────────────────────────────────────────────
# Rule Items (multi-item targeting)
# ─────────────────────────────────────────────────────────────────────────────

class IncentiveRuleItem(models.Model):
    """
    One item belonging to a multi-item rule.
    A rule can target either IncentiveRule.item_code (single legacy field)
    OR any number of IncentiveRuleItem records.  Engine evaluates both.

    incentive_override — overrides the rule's global incentive_value for this SKU.
    """
    rule = models.ForeignKey(
        IncentiveRule, on_delete=models.CASCADE,
        related_name='rule_items', verbose_name='القاعدة',
    )
    item_code = models.CharField(max_length=50, db_index=True, verbose_name='كود الصنف')
    item_name = models.CharField(max_length=300, blank=True, verbose_name='اسم الصنف')
    incentive_override = models.DecimalField(
        max_digits=10, decimal_places=4, null=True, blank=True,
        verbose_name='قيمة حافز خاصة (override)',
        help_text='فارغ → يُستخدم incentive_value من القاعدة الأصلية',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = 'صنف القاعدة'
        verbose_name_plural = 'أصناف القاعدة'
        unique_together     = [('rule', 'item_code')]
        ordering            = ['item_code']

    def __str__(self):
        return f'{self.item_code} — {self.item_name}'


# ─────────────────────────────────────────────────────────────────────────────
# Incentive Transaction  (immutable audit trail — written only by engine)
# ─────────────────────────────────────────────────────────────────────────────

class IncentiveTransaction(models.Model):
    DOC_TYPE_CHOICES = [
        ('sale',   'بيع'),
        ('return', 'مرتجع'),
    ]

    program = models.ForeignKey(
        IncentiveProgram, on_delete=models.PROTECT,   # D-17: archive, never cascade
        related_name='transactions', verbose_name='البرنامج',
    )
    rule = models.ForeignKey(
        IncentiveRule, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='transactions',
        verbose_name='القاعدة المطبقة',
    )
    user = models.ForeignKey(
        'users.StaffProfile', on_delete=models.CASCADE,
        related_name='incentive_transactions', verbose_name='المندوب',
    )

    # ERP mirror fields
    item_code  = models.CharField(max_length=50, db_index=True, verbose_name='كود الصنف')
    item_name  = models.CharField(max_length=300, blank=True, verbose_name='اسم الصنف')
    doc_no     = models.CharField(max_length=50, db_index=True, verbose_name='رقم الفاتورة')
    doc_type   = models.CharField(
        max_length=10, choices=DOC_TYPE_CHOICES, default='sale',
        verbose_name='نوع الحركة',
    )
    ref_doc_no = models.CharField(
        max_length=50, blank=True, db_index=True,
        verbose_name='الفاتورة المرجعية',
        help_text='للمرتجعات: رقم فاتورة البيع الأصلية',
    )
    quantity         = models.DecimalField(max_digits=12, decimal_places=3, verbose_name='الكمية')
    unit_price       = models.DecimalField(max_digits=12, decimal_places=4, verbose_name='سعر الوحدة')
    incentive_amount = models.DecimalField(
        max_digits=12, decimal_places=4, default=Decimal('0'),
        verbose_name='مبلغ الحافز',
        help_text='سالب للمرتجعات',
    )
    is_reversed = models.BooleanField(
        default=False, db_index=True, verbose_name='مُعكوس (مُسترجَع)',
        help_text='True إذا تمت إعادة هذا البيع لاحقاً',
    )

    # ── Near-expiry batch audit ───────────────────────────────────────────────
    expiry_date = models.DateField(
        null=True, blank=True, db_index=True,
        verbose_name='تاريخ انتهاء الصلاحية',
        help_text='من stktrans.itemexpirydate — تاريخ انتهاء صلاحية الدُفعة المُباعة',
    )
    expiry_days_remaining = models.IntegerField(
        null=True, blank=True,
        verbose_name='أيام الصلاحية المتبقية',
        help_text='عدد الأيام المتبقية في تاريخ البيع (سالب = انتهت الصلاحية)',
    )

    # Period & ERP metadata
    period_start  = models.DateField(verbose_name='بداية الفترة')
    period_end    = models.DateField(verbose_name='نهاية الفترة')
    erp_date      = models.DateField(null=True, blank=True, verbose_name='تاريخ الحركة')
    branch_code   = models.CharField(max_length=20, blank=True, verbose_name='كود الفرع')
    is_cross_period_return = models.BooleanField(
        default=False,
        verbose_name='مرتجع من فترة مختلفة',
        help_text='True إذا كانت حركة المرتجع تقع خارج نافذة الفترة الحالية',
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = 'حركة حافز'
        verbose_name_plural = 'حركات الحوافز'
        ordering            = ['-erp_date', 'doc_no']
        indexes = [
            models.Index(fields=['program', 'period_start', 'period_end'],
                         name='incentive_prog_period_idx'),
            models.Index(fields=['user', 'period_start'],
                         name='incentive_user_period_idx'),
            models.Index(fields=['doc_no', 'item_code'],
                         name='incentive_doc_item_idx'),
            models.Index(fields=['program', 'expiry_date'],
                         name='incentive_prog_expiry_idx'),
        ]

    def __str__(self):
        return f'{self.doc_no}/{self.item_code} → {self.incentive_amount}'


# ─────────────────────────────────────────────────────────────────────────────
# Incentive Settlement  (finalized per-user totals)
# ─────────────────────────────────────────────────────────────────────────────

class IncentiveSettlement(models.Model):
    program      = models.ForeignKey(
        IncentiveProgram, on_delete=models.PROTECT,   # D-17: archive, never cascade
        related_name='settlements', verbose_name='البرنامج',
    )
    user = models.ForeignKey(
        'users.StaffProfile', on_delete=models.CASCADE,
        related_name='incentive_settlements', verbose_name='المندوب',
    )
    period_start      = models.DateField(verbose_name='بداية الفترة')
    period_end        = models.DateField(verbose_name='نهاية الفترة')
    # Raw incentive total from transactions (before adjustments)
    total_incentive   = models.DecimalField(
        max_digits=14, decimal_places=4, default=Decimal('0'),
        verbose_name='إجمالي الحوافز (من الحركات)',
    )
    # Adjustment total (sum of AdjustmentEntry.amount)
    total_adjustments = models.DecimalField(
        max_digits=14, decimal_places=4, default=Decimal('0'),
        verbose_name='إجمالي التسويات اليدوية',
    )
    # Final payout = total_incentive + total_adjustments
    final_payout      = models.DecimalField(
        max_digits=14, decimal_places=4, default=Decimal('0'),
        verbose_name='الصافي النهائي للصرف',
    )
    transaction_count = models.PositiveIntegerField(default=0, verbose_name='عدد الحركات')
    is_finalized      = models.BooleanField(default=False, db_index=True, verbose_name='مُعتمد')
    finalized_at      = models.DateTimeField(null=True, blank=True, verbose_name='تاريخ الاعتماد')
    finalized_by      = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='finalized_settlements',
        verbose_name='اعتمد بواسطة',
    )
    notes      = models.TextField(blank=True, verbose_name='ملاحظات')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = 'تسوية حوافز'
        verbose_name_plural = 'تسويات الحوافز'
        ordering            = ['-period_end', 'user']
        unique_together     = [('program', 'user', 'period_start', 'period_end')]

    def __str__(self):
        return (f'{self.program} / {self.user.full_name} '
                f'{self.period_start}→{self.period_end}')


# ─────────────────────────────────────────────────────────────────────────────
# Adjustment Entry  (manual +/- corrections)
# ─────────────────────────────────────────────────────────────────────────────

class AdjustmentEntry(models.Model):
    """
    Manual adjustment to a user's incentive for a period.
    Can be positive (bonus) or negative (deduction).
    Created/edited only by admins; locked once settlement is finalized.
    """
    program      = models.ForeignKey(
        IncentiveProgram, on_delete=models.PROTECT,   # D-17: archive, never cascade
        related_name='adjustments', verbose_name='البرنامج',
    )
    user = models.ForeignKey(
        'users.StaffProfile', on_delete=models.CASCADE,
        related_name='incentive_adjustments', verbose_name='المندوب',
    )
    period_start = models.DateField(verbose_name='بداية الفترة')
    period_end   = models.DateField(verbose_name='نهاية الفترة')

    # Positive = bonus, Negative = deduction
    amount       = models.DecimalField(
        max_digits=12, decimal_places=4,
        verbose_name='المبلغ (+ مكافأة / - خصم)',
    )
    reason       = models.TextField(verbose_name='سبب التسوية')

    created_by   = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='created_adjustments',
        verbose_name='أُنشئ بواسطة',
    )
    created_at   = models.DateTimeField(auto_now_add=True)
    updated_at   = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = 'تسوية يدوية'
        verbose_name_plural = 'التسويات اليدوية'
        ordering            = ['-created_at']
        indexes = [
            models.Index(fields=['program', 'user', 'period_start'],
                         name='adj_prog_user_period_idx'),
        ]

    def __str__(self):
        sign = '+' if self.amount >= 0 else ''
        return f'{self.user.full_name} {sign}{self.amount} ({self.period_start}→{self.period_end})'


# ─────────────────────────────────────────────────────────────────────────────
# Incentive Calculation Log  (audit trail of every engine run)
# ─────────────────────────────────────────────────────────────────────────────

class IncentiveCalculationLog(models.Model):
    MODE_CHOICES   = [('calculate', 'احتساب فعلي'), ('simulate', 'محاكاة')]
    STATUS_CHOICES = [('done', 'مكتمل'), ('failed', 'فشل')]

    program      = models.ForeignKey(
        IncentiveProgram, on_delete=models.PROTECT,   # D-17: archive, never cascade
        related_name='calculation_logs', verbose_name='البرنامج',
    )
    triggered_by = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='triggered_calculations',
        verbose_name='شُغِّل بواسطة',
    )
    period_start = models.DateField(verbose_name='بداية الفترة')
    period_end   = models.DateField(verbose_name='نهاية الفترة')
    mode         = models.CharField(
        max_length=12, choices=MODE_CHOICES, default='calculate',
        verbose_name='النوع',
    )
    status       = models.CharField(
        max_length=10, choices=STATUS_CHOICES, default='done',
        verbose_name='الحالة',
    )
    transactions_created  = models.IntegerField(default=0, verbose_name='حركات أُنشئت')
    skipped_person_codes  = models.JSONField(default=list, verbose_name='كودات غير مربوطة')
    # {str(user_id): {"name": "...", "person_code": "...", "total": 0.0}}
    user_summaries        = models.JSONField(default=dict, verbose_name='ملخص المستخدمين')
    error_detail          = models.TextField(blank=True, verbose_name='تفاصيل الخطأ')
    started_at            = models.DateTimeField(auto_now_add=True, verbose_name='وقت البدء')
    finished_at           = models.DateTimeField(null=True, blank=True, verbose_name='وقت الانتهاء')
    duration_seconds      = models.FloatField(null=True, blank=True, verbose_name='المدة (ثانية)')

    class Meta:
        verbose_name        = 'سجل احتساب'
        verbose_name_plural = 'سجلات الاحتساب'
        ordering            = ['-started_at']
        indexes = [
            models.Index(fields=['program', 'period_start'],
                         name='calclog_prog_period_idx'),
        ]

    def __str__(self):
        return (f'[{self.get_mode_display()}] {self.program.name} '
                f'{self.period_start}→{self.period_end} '
                f'({self.get_status_display()})')


# ─────────────────────────────────────────────────────────────────────────────
# Incentive Audit Event  (D-16 / D-17 — admin unlocks, program archives)
# ─────────────────────────────────────────────────────────────────────────────

class IncentiveAuditEvent(models.Model):
    """
    Who / what / when / why / before-after for the incentive actions that change a locked or
    audited record: an admin unlocking a finalized settlement (D-16) and archiving a program
    instead of deleting it (D-17). Append-only; protected from its program and settlement.
    """
    ACTION_CHOICES = [
        ('settlement_unlocked', 'فتح اعتماد تسوية'),
        ('program_archived',    'أرشفة برنامج'),
    ]

    action     = models.CharField(max_length=30, choices=ACTION_CHOICES, db_index=True,
                                  verbose_name='الإجراء')
    program    = models.ForeignKey(
        IncentiveProgram, on_delete=models.PROTECT,
        related_name='audit_events', verbose_name='البرنامج',
    )
    settlement = models.ForeignKey(
        IncentiveSettlement, on_delete=models.PROTECT, null=True, blank=True,
        related_name='audit_events', verbose_name='التسوية',
    )
    actor      = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='بواسطة',
    )
    actor_name = models.CharField(max_length=150, blank=True, verbose_name='اسم المنفذ')
    reason     = models.TextField(blank=True, verbose_name='السبب')
    before     = models.JSONField(default=dict, verbose_name='قبل')
    after      = models.JSONField(default=dict, verbose_name='بعد')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name        = 'سجل تدقيق الحوافز'
        verbose_name_plural = 'سجلات تدقيق الحوافز'
        ordering            = ['-created_at']

    def __str__(self):
        return f'{self.get_action_display()} — {self.program_id} ({self.actor_name or "system"})'


# ════════════════════════════════════════════════════════════════════════════
# Sales Targets & Goals — set a number per scope/period, track live attainment.
# Actuals are computed from customers.PurchaseHistory (mirrored SOFTECH sales):
#   net_revenue = Σ(total_amount where doc_code='115') − Σ(doc_code='30')
# ════════════════════════════════════════════════════════════════════════════

class SalesTarget(models.Model):
    SCOPE_CHAIN = 'chain'; SCOPE_BRANCH = 'branch'
    SCOPE_SALESPERSON = 'salesperson'; SCOPE_CATEGORY = 'category'
    SCOPE_CREW = 'crew'     # the call-center crew (crews piece 2b Part B)
    SCOPE_CHOICES = [
        (SCOPE_CHAIN, 'الشبكة كاملة'), (SCOPE_BRANCH, 'فرع'),
        (SCOPE_SALESPERSON, 'مندوب'), (SCOPE_CATEGORY, 'فئة'),
        (SCOPE_CREW, 'طاقم'),
    ]
    METRIC_REVENUE = 'net_revenue'; METRIC_ORDERS = 'orders'
    # Branch-KPI metrics (doc 16) — actuals resolved via forecasting.KpiResolver.
    METRIC_CHOICES = [
        (METRIC_REVENUE, 'صافي المبيعات (ج.م)'),
        (METRIC_ORDERS,  'عدد الفواتير'),
        ('cash_delivery', 'نقدى + توصيل (ج.م)'),
        ('cash',          'نقدى (ج.م)'),
        ('delivery',      'توصيل (ج.م)'),
        ('credit',        'آجل (ج.م)'),
        ('gross_profit',  'معامل الربحية (ج.م)'),
        ('beauty',        'التجميل (ج.م)'),
        ('customer_count', 'عدد العملاء'),
        ('pic_count',     'عدد العملاء (PIC)'),
        ('call_count',    'عدد المكالمات'),
    ]
    # Metrics whose actuals come from the KPI channel-bucket resolver (doc 16).
    KPI_RESOLVER_METRICS = {
        'cash_delivery', 'cash', 'delivery', 'regular', 'credit',
        'insurance', 'gross_profit', 'customer_count', 'beauty', 'pic_count',
    }
    # Metrics with no PurchaseHistory source — actuals read from KpiActualRollup (CDR).
    ROLLUP_ONLY_METRICS = {'call_count'}
    # The call-center crew's board metrics (build_crew_rollups) — a crew target may only name
    # one of these; any other metric would read 0 forever (crews piece 2b Part B).
    CREW_METRICS = ('cash_delivery', 'gross_profit', 'beauty', 'customer_count', 'pic_count',
                    'call_count')

    label        = models.CharField(max_length=120, blank=True, verbose_name='الاسم')
    scope_type   = models.CharField(max_length=12, choices=SCOPE_CHOICES, default=SCOPE_BRANCH)
    branch       = models.ForeignKey('branches.Branch', on_delete=models.CASCADE, null=True, blank=True)
    softech_user = models.CharField(max_length=20, blank=True, db_index=True,
                                    verbose_name='كود المندوب (SOFTECH)')
    category     = models.ForeignKey('catalog.Category', on_delete=models.CASCADE, null=True, blank=True)
    crew         = models.ForeignKey('crews.Crew', on_delete=models.PROTECT, null=True, blank=True,
                                     related_name='sales_targets', verbose_name='الطاقم')
    metric       = models.CharField(max_length=20, choices=METRIC_CHOICES, default=METRIC_REVENUE)
    period_start = models.DateField(verbose_name='من')
    period_end   = models.DateField(verbose_name='إلى')
    target_value = models.DecimalField(max_digits=14, decimal_places=2, verbose_name='القيمة المستهدفة')
    created_by   = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True, blank=True)
    created_at   = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-period_end', 'scope_type']
        verbose_name        = 'هدف بيعي'
        verbose_name_plural = 'الأهداف البيعية'

    def __str__(self):
        return f'{self.get_scope_type_display()} | {self.label or self.metric} | {self.period_start}→{self.period_end}'

    @staticmethod
    def cutoff():
        """The KPI board's last full day of sales data (kpi_board.last_full_day): actuals and the
        to-date pacing stop there, never at a partial today. Read once per request and pass it on."""
        from apps.forecasting.kpi_board import last_full_day
        return last_full_day()

    def data_through(self, cutoff=None):
        """Last day of the period with full data: period_end once the cut-off has passed it, the
        cut-off while it runs, None when the period has no full day yet."""
        cutoff = self.cutoff() if cutoff is None else cutoff
        if cutoff < self.period_start:
            return None
        return min(self.period_end, cutoff)

    def _actuals_qs(self, end=None):
        from apps.customers.models import PurchaseHistory
        qs = PurchaseHistory.objects.filter(
            invoice_date__date__gte=self.period_start,
            invoice_date__date__lte=end or self.period_end,
        )
        if self.scope_type == self.SCOPE_BRANCH and self.branch_id:
            qs = qs.filter(branch_id=self.branch_id)
        elif self.scope_type == self.SCOPE_SALESPERSON and self.softech_user:
            qs = qs.filter(softech_user=self.softech_user)
        return qs

    def actual_value(self, resolver=None, cutoff=None):
        """`resolver`: a KpiResolver to reuse (a list of targets shares one; see batch_actuals).
        `cutoff`: kpi_board.last_full_day() already read. Live reads stop at the last full day
        (data_through); the rollup-based figures (crew, call_count) already stop there."""
        from django.db.models import Sum
        from apps.customers.models import PurchaseHistoryLine

        # A crew target (the call center) reads the KPI board's rollup figure for the crew —
        # owner ruling D (crews piece 2b Part B): incentives use the board's number, every metric.
        if self.scope_type == self.SCOPE_CREW:
            if not self.crew_id:
                return 0.0
            from apps.crews.kpi import crew_actual
            return crew_actual(self.crew, self.metric, self.period_start, self.period_end)

        # Branch-KPI metrics (doc 16) resolve via the channel-bucket engine.
        # Scopes: branch (branch_ids), salesperson (softech_user), category (category_id).
        through = self.data_through(cutoff)
        if self.metric in self.KPI_RESOLVER_METRICS:
            if through is None:
                return 0.0
            from apps.forecasting.kpi import KpiResolver
            branch_ids = [self.branch_id] if (self.scope_type == self.SCOPE_BRANCH and self.branch_id) else None
            softech_user = self.softech_user if (self.scope_type == self.SCOPE_SALESPERSON and self.softech_user) else None
            category_id = self.category_id if (self.scope_type == self.SCOPE_CATEGORY and self.category_id) else None
            return float((resolver or KpiResolver()).resolve(
                self.metric, branch_ids=branch_ids,
                start=self.period_start, end=through,
                softech_user=softech_user, category_id=category_id,
            ))
        if self.metric in self.ROLLUP_ONLY_METRICS:
            from django.db.models import Q
            from apps.forecasting.models import KpiActualRollup
            qs = KpiActualRollup.objects.filter(metric=self.metric).filter(
                year__gte=self.period_start.year, year__lte=self.period_end.year)
            if self.scope_type == self.SCOPE_BRANCH and self.branch_id:
                qs = qs.filter(branch_id=self.branch_id)
            else:
                # chain (and any other non-branch scope): the analytics branches' rows plus each
                # live call-center crew's rows, each once (Review Focus 2). call_count exists only
                # for the call center, so a chain call_count target = the call-center crew; a
                # legacy call-center / closed branch row is never added on top of its crew row.
                from apps.forecasting.call_center import call_center_crew_ids
                from apps.forecasting.kpi import analytics_branches
                qs = qs.filter(Q(branch__in=analytics_branches())
                               | Q(crew_id__in=call_center_crew_ids()))
            lo = (self.period_start.year, self.period_start.month)
            hi = (self.period_end.year, self.period_end.month)
            return float(sum(r.value for r in qs if lo <= (r.year, r.month) <= hi))

        if through is None:
            return 0
        ph = self._actuals_qs(end=through)
        if self.metric == self.METRIC_ORDERS:
            return ph.filter(doc_code='115').count()
        if self.scope_type == self.SCOPE_CATEGORY and self.category_id:
            lines = PurchaseHistoryLine.objects.filter(purchase__in=ph, item__category_id=self.category_id)
            sales = lines.filter(purchase__doc_code='115').aggregate(s=Sum('line_total'))['s'] or 0
            rets  = lines.filter(purchase__doc_code='30').aggregate(s=Sum('line_total'))['s'] or 0
            return float(sales) - float(rets)
        sales = ph.filter(doc_code='115').aggregate(s=Sum('total_amount'))['s'] or 0
        rets  = ph.filter(doc_code='30').aggregate(s=Sum('total_amount'))['s'] or 0
        return float(sales) - float(rets)

    @classmethod
    def batch_actuals(cls, targets, cutoff=None):
        """{target.id: actual_value()} for a list of targets (perf Stage 3: the targets list ran 4–6
        queries per target). One KpiResolver serves them all, and branch targets on a resolver metric
        are summed per branch in one grouped query per (metric, period). Same numbers as calling
        actual_value() on each target; anything without a grouped form still goes target by target."""
        from collections import defaultdict
        targets = list(targets)
        if cutoff is None:
            cutoff = cls.cutoff()
        resolver = None
        if any(t.scope_type != cls.SCOPE_CREW and t.metric in cls.KPI_RESOLVER_METRICS for t in targets):
            from apps.forecasting.kpi import KpiResolver
            resolver = KpiResolver()
        groups, legacy = defaultdict(list), defaultdict(list)
        for t in targets:
            if t.scope_type != cls.SCOPE_BRANCH or not t.branch_id:
                continue
            through = t.data_through(cutoff)
            if through is None:
                continue                      # no full day yet: actual_value() answers 0
            if t.metric in cls.KPI_RESOLVER_METRICS:
                groups[(t.metric, t.period_start, through)].append(t)
            elif t.metric in (cls.METRIC_REVENUE, cls.METRIC_ORDERS):
                legacy[(t.period_start, through)].append(t)
        out = {}
        for (metric, start, end), group in groups.items():
            by_branch = resolver.resolve_by_branch(metric, sorted({t.branch_id for t in group}), start, end)
            if by_branch is not None:
                out.update({t.id: float(by_branch[t.branch_id]) for t in group})
        for (start, end), group in legacy.items():
            out.update(cls._legacy_branch_actuals(group, start, end))
        for t in targets:
            if t.id not in out:
                out[t.id] = t.actual_value(resolver=resolver, cutoff=cutoff)
        return out

    @classmethod
    def _legacy_branch_actuals(cls, group, start, end):
        """actual_value() of branch targets on net_revenue / orders over one period, in one query
        grouped by branch: the same sums and count as _actuals_qs per target."""
        from django.db.models import Count, Q, Sum
        from apps.customers.models import PurchaseHistory
        rows = {r['branch_id']: r for r in (
            PurchaseHistory.objects.filter(invoice_date__date__gte=start, invoice_date__date__lte=end,
                                           branch_id__in={t.branch_id for t in group})
            .values('branch_id')
            .annotate(sale=Sum('total_amount', filter=Q(doc_code='115')),
                      ret=Sum('total_amount', filter=Q(doc_code='30')),
                      orders=Count('id', filter=Q(doc_code='115')))
            .order_by())}
        out = {}
        for t in group:
            r = rows.get(t.branch_id) or {}
            if t.metric == cls.METRIC_ORDERS:
                out[t.id] = r.get('orders') or 0
            else:
                out[t.id] = float(r.get('sale') or 0) - float(r.get('ret') or 0)
        return out

    def attainment(self, actual=None, cutoff=None):
        """Returns {actual, target, pct, expected_to_date, pace, days_total, days_left, data_through}.
        `actual`: an already computed actual_value() (batch_actuals), else it is computed here.
        Like the KPI board, the actual and the to-date target both run to the last FULL day of data
        (data_through), never to a partial today; days_left counts from the day after it."""
        cutoff = self.cutoff() if cutoff is None else cutoff
        actual = self.actual_value(cutoff=cutoff) if actual is None else actual
        target = float(self.target_value or 0)
        through = self.data_through(cutoff)
        days_total = max((self.period_end - self.period_start).days + 1, 1)
        elapsed    = min(((through - self.period_start).days + 1) if through else 0, days_total)
        frac       = elapsed / days_total
        expected   = target * frac
        pct        = (actual / target * 100) if target else 0
        if through is not None and through >= self.period_end:
            pace = 'met' if actual >= target else 'missed'
        elif actual >= expected:
            pace = 'ahead'
        else:
            pace = 'behind'
        return {
            'actual': round(actual, 2), 'target': round(target, 2),
            'pct': round(pct, 1), 'expected_to_date': round(expected, 2),
            'pace': pace, 'days_total': days_total, 'days_left': max(days_total - elapsed, 0),
            'data_through': through.isoformat() if through else None,
        }
