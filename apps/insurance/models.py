"""
apps/insurance/models.py

Insurance Claims Processing & Invoicing Module (مطالبات التأمين)

Design rules:
  1. Softech creates the Motalba — this module only imports and processes it.
  2. InsuranceClaimPrescription + InsuranceClaimLine are FROZEN at import time.
     Never recalculated from live Softech data.
  3. Adjustments (InsuranceClaimAdjustment) store DELTAS over the frozen snapshot.
  4. Final invoice dataset = snapshot + adjustments + manual_rx - exclusions + supplements.

Layer map:
  Contract Setup  → InsuranceClient, InsuranceSubClient, InsuranceContract
  Import          → InsuranceClaim, InsuranceClaimPrescription, InsuranceClaimLine
  Adjustments     → InsuranceClaimAdjustment, InsuranceClaimManualRx,
                     InsuranceClaimExclusion, InsuranceClaimSupplement
  Collections     → InsurancePayment, InsuranceDeduction
"""
from decimal import Decimal
from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.db import models


# ── ITEM ORIGIN CLASSIFICATION ─────────────────────────────────────────────────

ITEM_CATEGORY_LOCAL    = 'local'
ITEM_CATEGORY_IMPORTED = 'imported'
ITEM_CATEGORY_TARSIA   = 'tarsia'

ITEM_CATEGORY_CHOICES = [
    (ITEM_CATEGORY_LOCAL,    'محلى'),
    (ITEM_CATEGORY_IMPORTED, 'مستورد'),
    (ITEM_CATEGORY_TARSIA,   'ترسية'),
]


# ═══════════════════════════════════════════════════════════════════════════════
# CONTRACT SETUP LAYER
# ═══════════════════════════════════════════════════════════════════════════════

class InsuranceClient(models.Model):
    """
    Top-level insurance entity (e.g. شركة جنوب القاهرة لتوزيع الكهرباء).
    Maps to a personcode / personsdata entry in Softech.
    """
    name              = models.CharField(max_length=200, verbose_name='اسم جهة التأمين')
    name_short        = models.CharField(max_length=60, blank=True, verbose_name='الاسم المختصر')
    softech_personcode = models.CharField(
        max_length=20, blank=True, db_index=True,
        verbose_name='كود العميل في سوفتك',
        help_text='personcode في stktransm لتصفية المعاملات'
    )
    address           = models.TextField(blank=True, verbose_name='العنوان')
    contact_name      = models.CharField(max_length=100, blank=True, verbose_name='اسم المسؤول')
    contact_phone     = models.CharField(max_length=30, blank=True, verbose_name='هاتف التواصل')
    notes             = models.TextField(blank=True, verbose_name='ملاحظات')
    is_active         = models.BooleanField(default=True, verbose_name='نشط')
    created_at        = models.DateTimeField(auto_now_add=True)
    updated_at        = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = 'جهة تأمين'
        verbose_name_plural = 'جهات التأمين'
        ordering            = ['name']

    def __str__(self):
        return self.name_short or self.name


class InsuranceSubClient(models.Model):
    """
    Subdivision of an insurance client (e.g. العاملين, المعاشات, الأسر).
    Each sub-client has its own personcode (or shares the parent's) and its own contract.
    """
    client            = models.ForeignKey(
        InsuranceClient, on_delete=models.CASCADE,
        related_name='subclients', verbose_name='جهة التأمين'
    )
    name              = models.CharField(max_length=200, verbose_name='اسم الفئة')
    softech_personcode = models.CharField(
        max_length=20, blank=True, db_index=True,
        verbose_name='كود الفئة في سوفتك',
        help_text='إذا كان مختلفاً عن كود جهة التأمين الرئيسية'
    )
    # Additional Softech person codes for this sub-client (comma-separated)
    additional_personcodes = models.TextField(
        blank=True, verbose_name='أكواد إضافية في سوفتك',
        help_text='أكواد personcode إضافية مفصولة بفاصلة'
    )
    notes             = models.TextField(blank=True, verbose_name='ملاحظات')
    is_active         = models.BooleanField(default=True, verbose_name='نشط')
    created_at        = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = 'فئة عملاء'
        verbose_name_plural = 'فئات العملاء'
        ordering            = ['client', 'name']
        unique_together     = [['client', 'name']]

    def __str__(self):
        return f'{self.client} — {self.name}'

    def get_all_personcodes(self):
        """Return list of all Softech person codes for this sub-client."""
        codes = []
        if self.softech_personcode:
            codes.append(self.softech_personcode.strip())
        elif self.client.softech_personcode:
            codes.append(self.client.softech_personcode.strip())
        if self.additional_personcodes:
            codes.extend(
                c.strip() for c in self.additional_personcodes.split(',')
                if c.strip()
            )
        return list(dict.fromkeys(codes))  # deduplicate preserving order


class InsuranceContract(models.Model):
    """
    Discount rules for a sub-client during a specific period.
    One contract = one set of discount rates applicable to one Motalba period.

    Discount formula per prescription:
        net = (local_total × (1 − local_discount_pct/100))
            + (imported_total × (1 − imported_discount_pct/100))
            + (tarsia_total × (1 − tarsia_discount_pct/100))
    """
    subclient             = models.ForeignKey(
        InsuranceSubClient, on_delete=models.CASCADE,
        related_name='contracts', verbose_name='فئة العملاء'
    )
    name                  = models.CharField(
        max_length=100, blank=True, verbose_name='اسم العقد',
        help_text='مثال: عقد 2026 — العاملين'
    )
    effective_from        = models.DateField(verbose_name='تاريخ بداية العقد')
    effective_to          = models.DateField(null=True, blank=True, verbose_name='تاريخ نهاية العقد')

    local_discount_pct    = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal('17.00'),
        verbose_name='نسبة خصم المحلى %'
    )
    imported_discount_pct = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal('6.00'),
        verbose_name='نسبة خصم المستورد %'
    )
    tarsia_discount_pct   = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal('0.00'),
        verbose_name='نسبة خصم الترسية %'
    )

    # Softech ptclassifcode values to include (default: '15'=insurance, '10'=contract)
    softech_ptclassifcodes = models.CharField(
        max_length=100, default='15,10',
        verbose_name='أكواد التصنيف في سوفتك',
        help_text='ptclassifcode مفصولة بفاصلة — 15=تأمين صحي، 10=تعاقدات'
    )

    notes                 = models.TextField(blank=True, verbose_name='ملاحظات')
    created_at            = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = 'عقد تأمين'
        verbose_name_plural = 'عقود التأمين'
        ordering            = ['-effective_from']

    def __str__(self):
        return (
            self.name or
            f'{self.subclient} — {self.effective_from.strftime("%m/%Y")}'
        )

    def get_ptclassifcodes(self):
        return [c.strip() for c in self.softech_ptclassifcodes.split(',') if c.strip()]


# ═══════════════════════════════════════════════════════════════════════════════
# CLAIM (MOTALBA) — MASTER RECORD
# ═══════════════════════════════════════════════════════════════════════════════

class InsuranceClaim(models.Model):

    STATUS_DRAFT          = 'draft'
    STATUS_READY          = 'ready'
    STATUS_SUBMITTED      = 'submitted'
    STATUS_UNDER_REVIEW   = 'under_review'
    STATUS_PARTIALLY_PAID = 'partially_paid'
    STATUS_PAID           = 'paid'
    STATUS_REJECTED       = 'rejected'
    STATUS_CANCELLED      = 'cancelled'

    STATUS_CHOICES = [
        (STATUS_DRAFT,          'مسودة'),
        (STATUS_READY,          'جاهزة للطباعة'),
        (STATUS_SUBMITTED,      'مُقدَّمة'),
        (STATUS_UNDER_REVIEW,   'قيد المراجعة'),
        (STATUS_PARTIALLY_PAID, 'مدفوعة جزئياً'),
        (STATUS_PAID,           'مدفوعة'),
        (STATUS_REJECTED,       'مرفوضة'),
        (STATUS_CANCELLED,      'ملغاة'),
    ]

    # ── Identity ───────────────────────────────────────────────────────────────
    claim_number   = models.CharField(
        max_length=30, unique=True, verbose_name='رقم المطالبة',
        help_text='مثال: MT-2026-00001'
    )
    subclient      = models.ForeignKey(
        InsuranceSubClient, on_delete=models.PROTECT,
        related_name='claims', verbose_name='فئة العملاء'
    )
    contract       = models.ForeignKey(
        InsuranceContract, on_delete=models.PROTECT,
        null=True, blank=True,
        related_name='claims', verbose_name='العقد المُطبَّق'
    )

    # ── Period ─────────────────────────────────────────────────────────────────
    period_from    = models.DateField(verbose_name='من تاريخ')
    period_to      = models.DateField(verbose_name='إلى تاريخ')

    # ── Softech Import Info ─────────────────────────────────────────────────────
    softech_motalba_no = models.CharField(
        max_length=30, blank=True, verbose_name='رقم المطالبة في سوفتك'
    )
    imported_personcodes = models.TextField(
        blank=True, verbose_name='أكواد سوفتك المستخدمة',
        help_text='personcode values used for import — comma separated'
    )
    imported_branches    = models.TextField(
        blank=True, verbose_name='الفروع المُدرجة',
        help_text='branchcodes comma separated — empty = all branches'
    )
    imported_at          = models.DateTimeField(null=True, blank=True, verbose_name='تاريخ الاستيراد')
    imported_by          = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='imported_claims',
        verbose_name='استُورد بواسطة'
    )

    # ── Frozen Snapshot Totals (calculated at import, never recalculated) ──────
    snapshot_rx_count         = models.PositiveIntegerField(default=0, verbose_name='عدد الروشتات (snapshot)')
    snapshot_local_before     = models.DecimalField(max_digits=14, decimal_places=2, default=0, verbose_name='المحلى قبل الخصم (snapshot)')
    snapshot_imported_before  = models.DecimalField(max_digits=14, decimal_places=2, default=0, verbose_name='المستورد قبل الخصم (snapshot)')
    snapshot_tarsia_before    = models.DecimalField(max_digits=14, decimal_places=2, default=0, verbose_name='الترسية قبل الخصم (snapshot)')
    snapshot_gross_before     = models.DecimalField(max_digits=14, decimal_places=2, default=0, verbose_name='الإجمالى قبل الخصم (snapshot)')
    snapshot_total_discount   = models.DecimalField(max_digits=14, decimal_places=2, default=0, verbose_name='إجمالى الخصم (snapshot)')
    snapshot_net_after        = models.DecimalField(max_digits=14, decimal_places=2, default=0, verbose_name='صافى الفاتورة (snapshot)')

    # ── Final Totals (recalculated after adjustments) ─────────────────────────
    final_rx_count         = models.PositiveIntegerField(default=0, verbose_name='عدد الروشتات النهائي')
    final_local_before     = models.DecimalField(max_digits=14, decimal_places=2, default=0, verbose_name='المحلى قبل الخصم')
    final_imported_before  = models.DecimalField(max_digits=14, decimal_places=2, default=0, verbose_name='المستورد قبل الخصم')
    final_tarsia_before    = models.DecimalField(max_digits=14, decimal_places=2, default=0, verbose_name='الترسية قبل الخصم')
    final_gross_before     = models.DecimalField(max_digits=14, decimal_places=2, default=0, verbose_name='الإجمالى قبل الخصم')
    final_total_discount   = models.DecimalField(max_digits=14, decimal_places=2, default=0, verbose_name='إجمالى الخصم')
    final_net_after        = models.DecimalField(max_digits=14, decimal_places=2, default=0, verbose_name='صافى الفاتورة')

    # ── Discount rates frozen at claim creation ────────────────────────────────
    applied_local_disc_pct    = models.DecimalField(max_digits=5, decimal_places=2, default=0, verbose_name='نسبة خصم المحلى المُطبَّقة %')
    applied_imported_disc_pct = models.DecimalField(max_digits=5, decimal_places=2, default=0, verbose_name='نسبة خصم المستورد المُطبَّقة %')
    applied_tarsia_disc_pct   = models.DecimalField(max_digits=5, decimal_places=2, default=0, verbose_name='نسبة خصم الترسية المُطبَّقة %')

    # ── Status & workflow ──────────────────────────────────────────────────────
    status         = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT, verbose_name='الحالة')
    submitted_at   = models.DateTimeField(null=True, blank=True, verbose_name='تاريخ التقديم')
    expected_payment_date = models.DateField(null=True, blank=True, verbose_name='تاريخ التحصيل المتوقع')

    notes          = models.TextField(blank=True, verbose_name='ملاحظات')
    created_at     = models.DateTimeField(auto_now_add=True)
    updated_at     = models.DateTimeField(auto_now=True)
    created_by     = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='created_claims',
        verbose_name='أُنشئت بواسطة'
    )

    class Meta:
        verbose_name        = 'مطالبة تأمين'
        verbose_name_plural = 'مطالبات التأمين'
        ordering            = ['-period_from', '-claim_number']

    def __str__(self):
        return f'{self.claim_number} — {self.subclient}'

    @property
    def client(self):
        return self.subclient.client

    # Once a claim is submitted (or beyond), its content is locked: no edits to
    # prescriptions / adjustments / exclusions / manual-rx / re-import.  Further
    # changes must be made through a supplement (ملحق) to preserve the submitted
    # record.  Draft / ready / rejected / cancelled remain editable.
    LOCKED_STATUSES = ('submitted', 'under_review', 'partially_paid', 'paid')

    @property
    def is_locked(self):
        return self.status in self.LOCKED_STATUSES


# ═══════════════════════════════════════════════════════════════════════════════
# FROZEN SNAPSHOT — IMPORTED FROM SOFTECH
# ═══════════════════════════════════════════════════════════════════════════════

class InsuranceClaimPrescription(models.Model):
    """
    One prescription (روشتة / فاتورة) imported from Softech.
    Values are FROZEN at import time. Never updated from live Softech data.

    sequence: display order (م) in the invoice — 1-based per claim day.
    """
    claim             = models.ForeignKey(
        InsuranceClaim, on_delete=models.CASCADE,
        related_name='prescriptions', verbose_name='المطالبة'
    )
    # Softech reference
    softech_docnumber = models.CharField(max_length=30, verbose_name='رقم الفاتورة في سوفتك')
    softech_docdate   = models.DateField(verbose_name='تاريخ الصرف')
    softech_branchcode = models.CharField(max_length=10, blank=True, verbose_name='كود الفرع')
    # SOFTECH numbers each document type separately per branch, so a receipt is
    # (branch, doccode, docnumber) — 115 sale / 30 return. Blank = a legacy row whose
    # doccode could not be resolved; guards treat blank as "any doccode".
    softech_doccode    = models.CharField(max_length=3, blank=True, default='', db_default='', verbose_name='كود المستند')
    softech_personcode = models.CharField(max_length=20, blank=True, verbose_name='كود العميل')

    # Patient info (from Softech — frozen at import)
    patient_name      = models.CharField(max_length=200, blank=True, verbose_name='اسم المريض')
    # The ORIGINAL Softech name at import — never touched by name edits, so the UI
    # can revert a corrected name back to exactly what Softech had.
    softech_patient_name = models.CharField(max_length=200, blank=True, verbose_name='اسم المريض (سوفتك الأصلي)')

    # Display sequence within the claim (م)
    sequence          = models.PositiveIntegerField(default=0, verbose_name='م')

    # ── Frozen financial snapshot ──────────────────────────────────────────────
    local_before      = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='المحلى قبل الخصم')
    imported_before   = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='المستورد قبل الخصم')
    tarsia_before     = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='الترسية قبل الخصم')
    gross_before      = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='الإجمالى قبل الخصم')
    local_discount    = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='خصم المحلى')
    imported_discount = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='خصم المستورد')
    tarsia_discount   = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='خصم الترسية')
    total_discount    = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='إجمالى الخصم')
    net_after         = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='صافى الفاتورة')
    # SOFTECH's own stored net (docvaluerequired) — REFERENCE ONLY, for flagging.
    # net_after uses the Power-Query formula; if it differs from softech_net the
    # prescription is highlighted for review (possible item misclassification).
    softech_net       = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True,
                                            verbose_name='صافى سوفتك (مرجعي)')

    # Name-separation review flag: marks that staff manually checked this
    # prescription against the separation lists (even if kept, not excluded).
    separation_reviewed = models.BooleanField(default=False, verbose_name='روجعت (فصل الأسماء)')

    # FRD-16 (audit 2026-12-16): SOFTECH stktransm.fatcurrentstatus of the receipt at import/resync.
    # '15' = open (what SOFTECH's own open-motalba print shows), '90' = settled, '?' = NULL,
    # '' = not read (imported before FRD-16).  A value other than '' / '15' is flagged, never dropped.
    softech_status = models.CharField(max_length=4, blank=True, default='', db_default='',
                                      verbose_name='حالة الفاتورة فى سوفتك')

    # ── Manually-added prescriptions (detailed مod) ────────────────────────────
    # A detailed manual addition is a REAL prescription (with lines) so it flows
    # through أصناف المطالبة / فحص الفروقات / فصل الأسماء and the per-line editor
    # — unlike the totals-only InsuranceClaimManualRx.  These fields carry the
    # manual-addition metadata (print placement + audit) on such a prescription.
    is_manual         = models.BooleanField(default=False, verbose_name='مضافة يدوياً (تفصيلية)')
    manual_position   = models.CharField(max_length=10, blank=True, verbose_name='موضع الطباعة (يدوي)')
    manual_print_date = models.DateField(null=True, blank=True, verbose_name='تاريخ الطباعة (يدوي)')
    manual_reason     = models.TextField(blank=True, verbose_name='سبب الإضافة اليدوية')
    added_by          = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+', verbose_name='أُضيفت بواسطة'
    )

    class Meta:
        verbose_name        = 'روشتة مطالبة'
        verbose_name_plural = 'روشتات المطالبة'
        ordering            = ['softech_docdate', 'sequence']
        unique_together     = [['claim', 'softech_branchcode', 'softech_doccode', 'softech_docnumber']]
        indexes             = [GinIndex(fields=['patient_name'], name='ins_rx_pname_trgm',
                                        opclasses=['gin_trgm_ops'])]

    @property
    def softech_net_diff(self):
        """net_after − softech_net (None when no reference). Non-zero ⇒ review."""
        if self.softech_net is None:
            return None
        from decimal import Decimal
        return (Decimal(str(self.net_after or 0)) - Decimal(str(self.softech_net))).quantize(Decimal('0.01'))

    @property
    def softech_not_open(self):
        """FRD-16 flag: SOFTECH no longer shows the receipt as open (settled / missing / other)."""
        return (self.softech_status or '') not in ('', '15')

    @property
    def softech_mismatch(self):
        d = self.softech_net_diff
        from decimal import Decimal
        return d is not None and abs(d) > Decimal('0.01')

    def __str__(self):
        return f'فاتورة {self.softech_docnumber} — {self.patient_name}'


class InsuranceClaimLine(models.Model):
    """
    One item line within a prescription. FROZEN at import.
    Used for audit drill-down: Claim → Prescription → Items → Discount calc.
    """
    prescription      = models.ForeignKey(
        InsuranceClaimPrescription, on_delete=models.CASCADE,
        related_name='lines', verbose_name='الروشتة'
    )
    softech_itemcode  = models.CharField(max_length=10, verbose_name='كود الصنف')
    item_name         = models.CharField(max_length=200, blank=True, verbose_name='اسم الصنف')
    item_category     = models.CharField(
        max_length=10, choices=ITEM_CATEGORY_CHOICES,
        default=ITEM_CATEGORY_LOCAL, verbose_name='تصنيف الصنف'
    )
    # Raw Softech classification fields (for audit)
    softech_origin_code    = models.CharField(max_length=10, blank=True, verbose_name='كود الأصل')
    softech_imported_flag  = models.BooleanField(default=False, verbose_name='مستورد في سوفتك')
    softech_store_classif  = models.CharField(max_length=10, blank=True, verbose_name='تصنيف التعاقد')

    quantity          = models.DecimalField(max_digits=10, decimal_places=3, default=1, verbose_name='الكمية')
    unit_price        = models.DecimalField(max_digits=10, decimal_places=3, default=0, verbose_name='السعر')
    line_total        = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='الإجمالى')

    # Calculated discount for this line
    discount_pct      = models.DecimalField(max_digits=5, decimal_places=2, default=0, verbose_name='نسبة الخصم %')
    discount_amt      = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='قيمة الخصم')
    net_amount        = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='الصافى')

    # SOFTECH's OWN authoritative net for this line (stktrans.transprice_total),
    # captured at import.  Our net_amount applies the uniform category discount
    # rate; when SOFTECH charged a different (per-item contract) discount, the two
    # differ and Σ over the rx explains softech_net_diff.  NULL for pre-2026-09
    # imports until backfilled (manage.py backfill_softech_line_net) or re-imported.
    softech_line_net  = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True,
                                            verbose_name='صافى سوفتك للبند')

    # Manual line edit (item swap / qty / price) — gated behind an unlock button
    # in the UI.  original_json snapshots the pre-edit line so it can be reset.
    is_manually_edited = models.BooleanField(default=False, verbose_name='عُدِّل يدوياً')
    original_json      = models.JSONField(null=True, blank=True, verbose_name='القيم الأصلية')

    # Manual revision/sign-off of a FLAGGED discrepancy (value mismatch vs SOFTECH,
    # catalog drift, or a تصنيف خصم التعاقد adjustment).  Workflow/display only —
    # it never mutates the frozen financial values; it records that a human
    # reviewed the flagged line and approved (or annotated) the discrepancy so the
    # motalba can be delivered with a clear audit of what was checked.
    review_approved = models.BooleanField(default=False, verbose_name='روجِعت/اعتُمدت')
    review_note     = models.CharField(max_length=300, blank=True, verbose_name='ملاحظة المراجعة')
    reviewed_by     = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='+', verbose_name='روجِعت بواسطة')
    reviewed_at     = models.DateTimeField(null=True, blank=True, verbose_name='تاريخ المراجعة')

    class Meta:
        verbose_name        = 'بند روشتة'
        verbose_name_plural = 'بنود الروشتة'
        ordering            = ['id']

    def __str__(self):
        return f'{self.item_name} × {self.quantity}'


# ═══════════════════════════════════════════════════════════════════════════════
# ADJUSTMENT LAYER — USER OVERRIDES (never mutates snapshot)
# ═══════════════════════════════════════════════════════════════════════════════

class InsuranceClaimAdjustment(models.Model):
    """
    User override for one prescription's financial values.
    The final invoice uses adjusted values when present; snapshot otherwise.

    Stores full override values (not deltas) — simpler to reason about.
    Original snapshot values are always recoverable from InsuranceClaimPrescription.
    """
    prescription       = models.OneToOneField(
        InsuranceClaimPrescription, on_delete=models.CASCADE,
        related_name='adjustment', verbose_name='الروشتة'
    )
    # Override amounts — None means "use snapshot value"
    local_before       = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, verbose_name='المحلى قبل الخصم (معدَّل)')
    imported_before    = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, verbose_name='المستورد قبل الخصم (معدَّل)')
    tarsia_before      = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, verbose_name='الترسية قبل الخصم (معدَّل)')
    # Override net directly (for cases where user knows the final value)
    net_override       = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, verbose_name='صافى الفاتورة (تجاوز مباشر)')

    reason             = models.TextField(verbose_name='سبب التعديل')
    adjusted_by        = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL,
        null=True, related_name='+', verbose_name='عُدِّل بواسطة'
    )
    adjusted_at        = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = 'تعديل روشتة'
        verbose_name_plural = 'تعديلات الروشتات'

    def __str__(self):
        return f'تعديل — {self.prescription}'


class InsuranceClaimManualRx(models.Model):
    """
    Manually added prescription — fetched from Softech by receipt number.
    May belong to a different customer / date range than the claim.
    """
    POSITION_BEFORE = 'before'
    POSITION_AFTER  = 'after'
    POSITION_DATE   = 'date'

    POSITION_CHOICES = [
        (POSITION_BEFORE, 'قبل الفترة (ملحق سابق)'),
        (POSITION_AFTER,  'بعد الفترة (ملحق لاحق)'),
        (POSITION_DATE,   'يوم محدد'),
    ]

    claim              = models.ForeignKey(
        InsuranceClaim, on_delete=models.CASCADE,
        related_name='manual_rx', verbose_name='المطالبة'
    )
    softech_docnumber  = models.CharField(max_length=30, verbose_name='رقم الفاتورة في سوفتك')
    softech_docdate    = models.DateField(verbose_name='تاريخ الصرف الفعلي')
    softech_branchcode = models.CharField(max_length=10, blank=True, verbose_name='الفرع')
    softech_personcode = models.CharField(max_length=20, blank=True, verbose_name='كود العميل الأصلي')
    patient_name       = models.CharField(max_length=200, blank=True, verbose_name='اسم المريض')
    softech_patient_name = models.CharField(max_length=200, blank=True, verbose_name='اسم المريض (سوفتك الأصلي)')
    original_client_warning = models.TextField(
        blank=True, verbose_name='تحذير',
        help_text='Populated if the Rx belongs to a different client or date range'
    )

    local_before       = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    imported_before    = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tarsia_before      = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    gross_before       = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    local_discount     = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    imported_discount  = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tarsia_discount    = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_discount     = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    net_after          = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    # Print position
    position           = models.CharField(max_length=10, choices=POSITION_CHOICES, default=POSITION_BEFORE, verbose_name='موضع الطباعة')
    print_date         = models.DateField(
        null=True, blank=True, verbose_name='تاريخ الطباعة',
        help_text='Used when position=date — the invoice date this Rx prints under'
    )
    sequence           = models.PositiveIntegerField(default=0, verbose_name='ترتيب')

    is_excluded        = models.BooleanField(default=False, verbose_name='مُستثناة')
    is_manually_edited = models.BooleanField(default=False, verbose_name='عُدِّلت يدوياً')

    added_by           = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL,
        null=True, related_name='+', verbose_name='أُضيف بواسطة'
    )
    reason             = models.TextField(blank=True, verbose_name='سبب الإضافة')
    added_at           = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = 'روشتة مضافة يدوياً'
        verbose_name_plural = 'الروشتات المضافة يدوياً'
        ordering            = ['position', 'print_date', 'sequence']
        indexes             = [GinIndex(fields=['patient_name'], name='ins_mrx_pname_trgm',
                                        opclasses=['gin_trgm_ops'])]

    def __str__(self):
        return f'إضافة يدوية — {self.softech_docnumber}'


class InsuranceClaimExclusion(models.Model):
    """
    Soft-exclude a prescription from print output without deleting the snapshot.
    The prescription remains in the database for audit purposes.
    """
    prescription  = models.OneToOneField(
        InsuranceClaimPrescription, on_delete=models.CASCADE,
        related_name='exclusion', verbose_name='الروشتة'
    )
    reason        = models.TextField(verbose_name='سبب الاستثناء')
    excluded_by   = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL,
        null=True, related_name='+', verbose_name='استُثني بواسطة'
    )
    excluded_at   = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = 'روشتة مستثناة'
        verbose_name_plural = 'الروشتات المستثناة'

    def __str__(self):
        return f'استثناء — {self.prescription}'


class InsuranceClaimSupplement(models.Model):
    """
    ملحق — a supplement block attached to the claim.

    Types:
      before_claim  → ملحق سابق: prints before the first day of the claim
      within_claim  → ملحق يوم: prints under a specific date inside the claim
      after_claim   → ملحق لاحق: prints after the last day
      standalone    → ملحق مستقل: separate printout with its own number

    A supplement is a pre-aggregated row (not individual Rx lines) that gets
    inserted into the يوميات output at the specified position.
    """
    SUPPLEMENT_BEFORE     = 'before_claim'
    SUPPLEMENT_WITHIN     = 'within_claim'
    SUPPLEMENT_AFTER      = 'after_claim'
    SUPPLEMENT_STANDALONE = 'standalone'

    SUPPLEMENT_CHOICES = [
        (SUPPLEMENT_BEFORE,     'ملحق سابق'),
        (SUPPLEMENT_WITHIN,     'ملحق يوم'),
        (SUPPLEMENT_AFTER,      'ملحق لاحق'),
        (SUPPLEMENT_STANDALONE, 'ملحق مستقل'),
    ]

    claim              = models.ForeignKey(
        InsuranceClaim, on_delete=models.CASCADE,
        related_name='supplements', verbose_name='المطالبة'
    )
    supplement_type    = models.CharField(max_length=20, choices=SUPPLEMENT_CHOICES, verbose_name='نوع الملحق')
    supplement_number  = models.CharField(
        max_length=10, blank=True, verbose_name='رقم الملحق',
        help_text='مثال: ملحق 1، ملحق 2'
    )
    label              = models.CharField(
        max_length=200, default='ملحق يوميات', verbose_name='التسمية',
        help_text='يظهر في عمود اسم المريض بالفاتورة'
    )

    # Which date to print under (for within_claim) or the actual date for before/after
    print_date         = models.DateField(null=True, blank=True, verbose_name='تاريخ الطباعة')

    # Aggregate financial values for this supplement
    local_before       = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='المحلى قبل الخصم')
    imported_before    = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='المستورد قبل الخصم')
    tarsia_before      = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='الترسية قبل الخصم')
    gross_before       = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='الإجمالى قبل الخصم')
    local_discount     = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='خصم المحلى')
    imported_discount  = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='خصم المستورد')
    tarsia_discount    = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='خصم الترسية')
    total_discount     = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='إجمالى الخصم')
    net_after          = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='صافى الفاتورة')

    # Linked manual Rx that make up this supplement (for audit)
    # M2M to InsuranceClaimManualRx (optional — supplement can also be entered as a lump sum)
    rx_count           = models.PositiveIntegerField(default=1, verbose_name='عدد الروشتات')
    notes              = models.TextField(blank=True, verbose_name='ملاحظات')

    is_excluded        = models.BooleanField(default=False, verbose_name='مُستثنى')
    is_manually_edited = models.BooleanField(default=False, verbose_name='عُدِّل يدوياً')

    sort_order         = models.PositiveSmallIntegerField(default=0, verbose_name='ترتيب')
    created_by         = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL,
        null=True, related_name='+', verbose_name='أُنشئ بواسطة'
    )
    created_at         = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = 'ملحق'
        verbose_name_plural = 'ملاحق المطالبات'
        ordering            = ['sort_order', 'print_date']

    def __str__(self):
        return f'{self.get_supplement_type_display()} — {self.claim}'


# ═══════════════════════════════════════════════════════════════════════════════
# COLLECTIONS LAYER
# ═══════════════════════════════════════════════════════════════════════════════

class InsurancePayment(models.Model):
    """Payment received against a claim (Insurance Receivable tracking)."""
    claim          = models.ForeignKey(
        InsuranceClaim, on_delete=models.CASCADE,
        related_name='payments', verbose_name='المطالبة'
    )
    payment_date   = models.DateField(verbose_name='تاريخ الدفع')
    amount         = models.DecimalField(max_digits=14, decimal_places=2, verbose_name='المبلغ المُحصَّل')
    reference      = models.CharField(max_length=100, blank=True, verbose_name='رقم التحويل / الشيك')
    notes          = models.TextField(blank=True, verbose_name='ملاحظات')
    recorded_by    = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL,
        null=True, related_name='+', verbose_name='سُجِّل بواسطة'
    )
    recorded_at    = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = 'دفعة تحصيل'
        verbose_name_plural = 'دفعات التحصيل'
        ordering            = ['-payment_date']

    def __str__(self):
        return f'{self.amount} EGP — {self.claim}'


class InsuranceDeduction(models.Model):
    """
    A deduction made by the insurance company on a submitted claim.
    Insurance companies rarely pay 100% — this tracks rejected items / prescriptions.
    """
    REASON_NOT_COVERED    = 'not_covered'
    REASON_DUPLICATE      = 'duplicate'
    REASON_OVER_LIMIT     = 'over_limit'
    REASON_MISSING_DOCS   = 'missing_docs'
    REASON_CLASSIFICATION = 'classification'
    REASON_NOT_MEMBER     = 'not_member'    # patient billed to the wrong جهة/فئة — feeds the roster
    REASON_OTHER          = 'other'

    REASON_CHOICES = [
        (REASON_NOT_COVERED,    'صنف غير مشمول'),
        (REASON_DUPLICATE,      'روشتة مكررة'),
        (REASON_OVER_LIMIT,     'تجاوز الحد المسموح'),
        (REASON_MISSING_DOCS,   'وثائق ناقصة'),
        (REASON_CLASSIFICATION, 'خطأ في التصنيف'),
        (REASON_NOT_MEMBER,     'المريض لا يتبع الجهة'),
        (REASON_OTHER,          'أخرى'),
    ]

    claim           = models.ForeignKey(
        InsuranceClaim, on_delete=models.CASCADE,
        related_name='deductions', verbose_name='المطالبة'
    )
    prescription    = models.ForeignKey(
        InsuranceClaimPrescription, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='deductions',
        verbose_name='الروشتة المتعلقة'
    )
    item_name       = models.CharField(max_length=200, blank=True, verbose_name='الصنف المرفوض')
    reason_code     = models.CharField(max_length=20, choices=REASON_CHOICES, default=REASON_OTHER, verbose_name='سبب الخصم')
    reason_detail   = models.TextField(blank=True, verbose_name='تفاصيل السبب')
    amount          = models.DecimalField(max_digits=12, decimal_places=2, verbose_name='قيمة الخصم')
    recorded_by     = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL,
        null=True, related_name='+', verbose_name='سُجِّل بواسطة'
    )
    recorded_at     = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = 'خصم / رفض'
        verbose_name_plural = 'الخصومات والمرفوضات'
        ordering            = ['-recorded_at']

    def __str__(self):
        return f'{self.amount} EGP — {self.reason_detail or self.get_reason_code_display()}'


# ═══════════════════════════════════════════════════════════════════════════════
# PARENT CLIENT — عميل أب
# Aggregates multiple InsuranceClient records for grand-total reporting.
# Example: "شركة الكهرباء" (parent) → العاملين + المعاشات + الأسر (children).
# ═══════════════════════════════════════════════════════════════════════════════

class InsuranceParentClient(models.Model):
    """
    Top-level grouping of multiple InsuranceClient entities.
    Used to produce consolidated grand-total reports across all sub-clients.

    Softech may have a single parent personcode that internally owns several
    child personcodes — this mirrors that hierarchy in our system.
    """
    name                = models.CharField(max_length=200, verbose_name='اسم العميل الأب')
    name_short          = models.CharField(max_length=60, blank=True, verbose_name='الاسم المختصر')
    softech_personcode  = models.CharField(
        max_length=20, blank=True, db_index=True,
        verbose_name='كود العميل الأب في سوفتك',
        help_text='personcode الرئيسي الجامع في سوفتك (إن وُجد)'
    )
    notes               = models.TextField(blank=True, verbose_name='ملاحظات')
    is_active           = models.BooleanField(default=True, verbose_name='نشط')
    created_at          = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = 'عميل أب'
        verbose_name_plural = 'العملاء الآباء'
        ordering            = ['name']

    def __str__(self):
        return self.name_short or self.name

    def total_outstanding(self):
        """Sum of final_net_after across all active non-paid claims of all children."""
        from django.db.models import Sum
        return (
            InsuranceClaim.objects
            .filter(
                subclient__client__parent__id=self.pk,
                status__in=[
                    InsuranceClaim.STATUS_DRAFT,
                    InsuranceClaim.STATUS_READY,
                    InsuranceClaim.STATUS_SUBMITTED,
                    InsuranceClaim.STATUS_UNDER_REVIEW,
                    InsuranceClaim.STATUS_PARTIALLY_PAID,
                ]
            )
            .aggregate(total=Sum('final_net_after'))['total'] or Decimal('0')
        )


# Add parent FK to InsuranceClient (nullable — existing clients keep working)
InsuranceClient.add_to_class(
    'parent',
    models.ForeignKey(
        InsuranceParentClient,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='clients',
        verbose_name='العميل الأب',
    )
)


# ═══════════════════════════════════════════════════════════════════════════════
# BILLING GROUPS — تقسيم المطالبة إلى فئات فرعية
# Splits a single claim's prescriptions into separate invoice groups.
# Each group → its own exported invoice (daily_detail + cover).
# Example: claim for personcode 4227 split into "نقدي" + "تأمين صحي" groups.
# ═══════════════════════════════════════════════════════════════════════════════

class InsuranceClaimBillingGroup(models.Model):
    """
    A named sub-division of a claim.

    The user creates groups, assigns prescriptions to them (manually or by
    auto-filter rules), then exports each group as a separate invoice.

    Prescriptions not assigned to any group belong to the default group
    (billing_group=NULL on InsuranceClaimPrescription).
    """
    claim               = models.ForeignKey(
        InsuranceClaim, on_delete=models.CASCADE,
        related_name='billing_groups', verbose_name='المطالبة'
    )
    code                = models.CharField(
        max_length=20, verbose_name='كود الفئة',
        help_text='مثال: CASH, INS, DEPT-ADMIN — يُستخدم كـ sub-personcode في التقارير'
    )
    name                = models.CharField(max_length=100, verbose_name='اسم الفئة')
    description         = models.TextField(blank=True, verbose_name='وصف')

    # ── Auto-filter rules (used by bulk-assign action) ────────────────────────
    # Prescriptions matching these filters are auto-assigned to this group.
    # All non-null filters are ANDed.  Empty = no auto-filter.
    filter_relative_degree  = models.CharField(
        max_length=20, blank=True, verbose_name='تصفية حسب درجة القرابة',
        help_text='مثال: للعضو، للزوجة، للأبناء (من companiesitems.relativedegree)'
    )
    filter_dept_name        = models.CharField(
        max_length=40, blank=True, verbose_name='تصفية حسب الإدارة',
        help_text='companiesitems.deptname'
    )
    filter_hi_type_code     = models.CharField(
        max_length=1, blank=True, verbose_name='تصفية حسب نوع التأمين',
        help_text='companiesitems.hi_typecode'
    )
    filter_patient_no_prefix = models.CharField(
        max_length=10, blank=True, verbose_name='تصفية حسب بادئة رقم المريض',
        help_text='مثال: A للموظفين، R للمتقاعدين'
    )

    # ── Denormalised totals (recomputed on assignment change) ─────────────────
    rx_count            = models.PositiveIntegerField(default=0, verbose_name='عدد الروشتات')
    gross_before        = models.DecimalField(max_digits=14, decimal_places=2, default=0, verbose_name='الإجمالى قبل الخصم')
    total_discount      = models.DecimalField(max_digits=14, decimal_places=2, default=0, verbose_name='إجمالى الخصم')
    net_after           = models.DecimalField(max_digits=14, decimal_places=2, default=0, verbose_name='صافى الفاتورة')

    sort_order          = models.PositiveSmallIntegerField(default=0, verbose_name='ترتيب')
    created_by          = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL,
        null=True, related_name='+', verbose_name='أُنشئت بواسطة'
    )
    created_at          = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = 'فئة فوترة'
        verbose_name_plural = 'فئات الفوترة'
        ordering            = ['claim', 'sort_order', 'code']
        unique_together     = [['claim', 'code']]

    def __str__(self):
        return f'{self.claim.claim_number} / {self.name}'

    def refresh_totals(self):
        """Recompute denormalised totals from assigned prescriptions + manual Rx.
        Excluded receipts never count (they leave the claim, so they leave its groups)."""
        from django.db.models import Sum, Count
        agg = self.prescriptions.filter(exclusion__isnull=True).aggregate(
            cnt=Count('id'),
            gb=Sum('gross_before'),
            td=Sum('total_discount'),
            na=Sum('net_after'),
        )
        magg = self.manual_rx.filter(is_excluded=False).aggregate(
            cnt=Count('id'),
            gb=Sum('gross_before'),
            td=Sum('total_discount'),
            na=Sum('net_after'),
        )
        # Non-standalone supplements assigned to this group (standalone are
        # separate printouts, excluded from grand totals — mirrors the claim).
        sagg = self.supplements.filter(is_excluded=False).exclude(supplement_type='standalone').aggregate(
            cnt=Sum('rx_count'),
            gb=Sum('gross_before'),
            td=Sum('total_discount'),
            na=Sum('net_after'),
        )
        self.rx_count       = (agg['cnt'] or 0) + (magg['cnt'] or 0) + (sagg['cnt'] or 0)
        self.gross_before   = (agg['gb']  or Decimal('0')) + (magg['gb'] or Decimal('0')) + (sagg['gb'] or Decimal('0'))
        self.total_discount = (agg['td']  or Decimal('0')) + (magg['td'] or Decimal('0')) + (sagg['td'] or Decimal('0'))
        self.net_after      = (agg['na']  or Decimal('0')) + (magg['na'] or Decimal('0')) + (sagg['na'] or Decimal('0'))
        self.save(update_fields=['rx_count', 'gross_before', 'total_discount', 'net_after'])

    def auto_assign_prescriptions(self):
        """
        Assign what is left to this group: the claim's unassigned, NOT excluded receipts
        that match the group's filter rules. With no filter rule set («add the rest») the
        unassigned manual receipts and non-standalone supplements join too. Skips anything
        already in another group. Returns the count newly assigned.
        """
        qs = InsuranceClaimPrescription.objects.filter(
            claim=self.claim,
            billing_group__isnull=True,
            exclusion__isnull=True,
        )
        has_filter = any([self.filter_relative_degree, self.filter_dept_name,
                          self.filter_hi_type_code, self.filter_patient_no_prefix])
        if self.filter_relative_degree:
            qs = qs.filter(relative_degree=self.filter_relative_degree)
        if self.filter_dept_name:
            # saved criterion for a bulk action, not a search box; stays literal contains (S4)
            qs = qs.filter(dept_name__icontains=self.filter_dept_name)
        if self.filter_hi_type_code:
            qs = qs.filter(hi_type_code=self.filter_hi_type_code)
        if self.filter_patient_no_prefix:
            qs = qs.filter(patient_no__startswith=self.filter_patient_no_prefix)
        count = qs.update(billing_group=self)
        if not has_filter:     # manual entries / supplements carry none of those fields
            count += self.claim.manual_rx.filter(billing_group__isnull=True, is_excluded=False) \
                .update(billing_group=self)
            count += self.claim.supplements.filter(billing_group__isnull=True, is_excluded=False) \
                .exclude(supplement_type='standalone').update(billing_group=self)
        if count:
            self.refresh_totals()
        return count


# Add companiesitems fields + billing_group FK to InsuranceClaimPrescription
for _fname, _field in [
    ('roshetta_no',     models.CharField(max_length=15, blank=True, db_index=True, verbose_name='رقم الروشتة')),
    ('patient_no',      models.CharField(max_length=15, blank=True, verbose_name='رقم المريض')),
    ('financial_no',    models.CharField(max_length=15, blank=True, verbose_name='الرقم المالي')),
    ('file_no',         models.CharField(max_length=15, blank=True, verbose_name='رقم الملف')),
    ('membership_no',   models.CharField(max_length=15, blank=True, verbose_name='رقم العضوية')),
    ('dept_name',       models.CharField(max_length=40, blank=True, verbose_name='اسم الإدارة')),
    ('relative_degree', models.CharField(max_length=20, blank=True, verbose_name='درجة القرابة',
                                         help_text='للعضو / للزوجة / للأبناء')),
    ('hi_type_code',    models.CharField(max_length=2, blank=True, verbose_name='نوع التأمين الصحي')),
    ('exam_date',       models.DateField(null=True, blank=True, verbose_name='تاريخ الفحص')),
    ('billing_group',   models.ForeignKey(
        InsuranceClaimBillingGroup, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='prescriptions',
        verbose_name='فئة الفوترة',
    )),
]:
    InsuranceClaimPrescription.add_to_class(_fname, _field)


# Manual Rx can also be assigned to a billing group (sub-category), like a
# prescription — so a manually-added receipt shows up on the right sub-invoice.
InsuranceClaimManualRx.add_to_class(
    'billing_group',
    models.ForeignKey(
        InsuranceClaimBillingGroup, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='manual_rx',
        verbose_name='فئة الفوترة',
    ),
)

# Supplements (ملحق) are likewise assignable to a billing group so a supplement
# block appears only on the intended sub-invoice, not on every group's export.
InsuranceClaimSupplement.add_to_class(
    'billing_group',
    models.ForeignKey(
        InsuranceClaimBillingGroup, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='supplements',
        verbose_name='فئة الفوترة',
    ),
)


# ═══════════════════════════════════════════════════════════════════════════════
# SOFTECH CACHE — motalba + companiesitems (last 90 days mirror)
# Populated by the sync engine for fast in-DB queries instead of live Sybase.
# ═══════════════════════════════════════════════════════════════════════════════

class MotalbaCache(models.Model):
    """
    Local PostgreSQL mirror of SOFTECHDB9.dbo.motalba (invdel=1 rows only).
    Sync window: last 90 days, incremental after initial load.
    """
    personcode          = models.CharField(max_length=8, db_index=True, verbose_name='كود العميل')
    motalbano           = models.IntegerField(db_index=True, verbose_name='رقم المطالبة')
    branchcode          = models.CharField(max_length=5, verbose_name='الفرع')
    docnumber           = models.CharField(max_length=10, db_index=True, verbose_name='رقم الفاتورة')
    docdate             = models.DateField(db_index=True, verbose_name='تاريخ الصرف')
    motalbasdate        = models.DateField(null=True, blank=True, verbose_name='بداية فترة المطالبة')
    motalbafdate        = models.DateField(null=True, blank=True, verbose_name='نهاية فترة المطالبة')
    doccode             = models.CharField(max_length=3, verbose_name='كود المستند', help_text='115=بيع, 30=مرتجع')
    docvalue_grandtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='إجمالى سعر الجمهور')
    docvaluerequired    = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='المطلوب')
    motalba_docorder    = models.SmallIntegerField(default=0, verbose_name='ترتيب في المطالبة')
    ppersoncode         = models.CharField(max_length=8, blank=True, verbose_name='كود المريض')
    patientcode         = models.IntegerField(null=True, blank=True, verbose_name='كود المريض (int)')
    custbranchcode      = models.CharField(max_length=5, blank=True, verbose_name='فرع العميل')
    usercode            = models.CharField(max_length=5, blank=True, verbose_name='كود المستخدم')
    softech_status      = models.CharField(max_length=4, blank=True, default='', db_default='',
                                           verbose_name='حالة الفاتورة فى سوفتك')   # FRD-16 flag
    synced_at           = models.DateTimeField(auto_now=True, verbose_name='آخر مزامنة')

    class Meta:
        verbose_name        = 'كاش مطالبة'
        verbose_name_plural = 'كاش المطالبات'
        unique_together     = [['personcode', 'motalbano', 'branchcode', 'docnumber', 'doccode']]
        indexes             = [
            models.Index(fields=['personcode', 'motalbano']),
            models.Index(fields=['docdate']),
            models.Index(fields=['docnumber', 'branchcode']),
        ]

    def __str__(self):
        return f'motalba={self.motalbano} doc={self.docnumber}'


class CompaniesItemsCache(models.Model):
    """
    Local PostgreSQL mirror of SOFTECHDB9.dbo.companiesitems (last 90 days).
    Provides rich patient/prescription metadata at query speed.
    """
    branchcode      = models.CharField(max_length=5, db_index=True, verbose_name='الفرع')
    docnumber       = models.CharField(max_length=10, db_index=True, verbose_name='رقم الفاتورة')
    doccode         = models.CharField(max_length=3, verbose_name='كود المستند')
    docdate         = models.DateField(null=True, blank=True, db_index=True, verbose_name='تاريخ الصرف')
    patientname     = models.CharField(max_length=40, blank=True, verbose_name='اسم المريض')
    patientno       = models.CharField(max_length=15, blank=True, verbose_name='رقم المريض')
    financialno     = models.CharField(max_length=10, blank=True, verbose_name='الرقم المالي')
    fileno          = models.CharField(max_length=10, blank=True, verbose_name='رقم الملف')
    roshettano      = models.CharField(max_length=10, blank=True, db_index=True, verbose_name='رقم الروشتة')
    membershipno    = models.CharField(max_length=10, blank=True, verbose_name='رقم العضوية')
    deptname        = models.CharField(max_length=40, blank=True, verbose_name='اسم الإدارة')
    relativedegree  = models.CharField(max_length=20, blank=True, verbose_name='درجة القرابة')
    hi_typecode     = models.CharField(max_length=2, blank=True, verbose_name='نوع التأمين الصحي')
    examdate        = models.DateField(null=True, blank=True, verbose_name='تاريخ الفحص')
    synced_at       = models.DateTimeField(auto_now=True, verbose_name='آخر مزامنة')

    class Meta:
        verbose_name        = 'كاش بيانات المرضى'
        verbose_name_plural = 'كاش بيانات المرضى'
        unique_together     = [['branchcode', 'docnumber', 'doccode']]
        indexes             = [
            models.Index(fields=['docnumber', 'branchcode']),
            models.Index(fields=['docdate']),
        ]

    def __str__(self):
        return f'{self.patientname} — doc={self.docnumber}'


# ═══════════════════════════════════════════════════════════════════════════════
# APPLY-CURRENT-MASTER AUDIT  (pre-mutation snapshot + undo)
# Records the BEFORE values whenever apply_current_master() re-freezes a claim's
# lines, so the action is auditable and fully reversible.
# ═══════════════════════════════════════════════════════════════════════════════

class InsuranceApplyMasterRun(models.Model):
    """One 'apply current master data' operation on a claim."""
    claim          = models.ForeignKey(
        InsuranceClaim, on_delete=models.CASCADE,
        related_name='apply_runs', verbose_name='المطالبة'
    )
    applied_at     = models.DateTimeField(auto_now_add=True, verbose_name='وقت التطبيق')
    applied_by     = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+', verbose_name='طُبِّق بواسطة'
    )
    apply_price    = models.BooleanField(default=True, verbose_name='طُبِّقت الأسعار')
    apply_category = models.BooleanField(default=True, verbose_name='طُبِّق التصنيف')

    # If the user applied to a hand-picked subset of the drift table, the chosen
    # InsuranceClaimLine ids are recorded here.  NULL = applied to the whole claim.
    scope_line_ids = models.JSONField(null=True, blank=True, verbose_name='بنود محددة')

    lines_updated         = models.PositiveIntegerField(default=0, verbose_name='بنود محدَّثة')
    prescriptions_updated = models.PositiveIntegerField(default=0, verbose_name='روشتات محدَّثة')
    net_before     = models.DecimalField(max_digits=14, decimal_places=2, default=0, verbose_name='الصافى قبل')
    net_after      = models.DecimalField(max_digits=14, decimal_places=2, default=0, verbose_name='الصافى بعد')

    # Full pre-mutation state (prescription totals + claim totals) as JSON, so
    # undo is lossless even when prescription totals were dgt-scaled at import
    # (line sums ≠ prescription totals by design).
    pre_state      = models.JSONField(null=True, blank=True, verbose_name='الحالة قبل التطبيق')

    reverted       = models.BooleanField(default=False, verbose_name='تم التراجع')
    reverted_at    = models.DateTimeField(null=True, blank=True, verbose_name='وقت التراجع')
    reverted_by    = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+', verbose_name='تراجع بواسطة'
    )

    class Meta:
        verbose_name        = 'تطبيق بيانات الكتالوج'
        verbose_name_plural = 'عمليات تطبيق بيانات الكتالوج'
        ordering            = ['-applied_at']

    def __str__(self):
        return f'apply#{self.pk} — {self.claim.claim_number} ({self.lines_updated} lines)'


class InsuranceClaimLineBackup(models.Model):
    """Pre-mutation snapshot of a single InsuranceClaimLine for one apply run."""
    run               = models.ForeignKey(
        InsuranceApplyMasterRun, on_delete=models.CASCADE,
        related_name='line_backups', verbose_name='عملية التطبيق'
    )
    line              = models.ForeignKey(
        InsuranceClaimLine, on_delete=models.CASCADE,
        related_name='backups', verbose_name='البند'
    )
    # Snapshot of the fields apply_current_master overwrites
    item_category     = models.CharField(max_length=10, verbose_name='التصنيف')
    unit_price        = models.DecimalField(max_digits=10, decimal_places=3, default=0, verbose_name='السعر')
    line_total        = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='الإجمالى')
    discount_pct      = models.DecimalField(max_digits=5, decimal_places=2, default=0, verbose_name='نسبة الخصم %')
    discount_amt      = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='قيمة الخصم')
    net_amount        = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='الصافى')

    class Meta:
        verbose_name        = 'نسخة بند (تطبيق)'
        verbose_name_plural = 'نسخ البنود (تطبيق)'
        indexes             = [models.Index(fields=['run', 'line'])]

    def __str__(self):
        return f'backup line={self.line_id} run={self.run_id}'


# ═══════════════════════════════════════════════════════════════════════════════
# AUDIT TRAIL — one immutable record per material change (who/what/when/why/before→after)
# ═══════════════════════════════════════════════════════════════════════════════

class InsuranceAuditEvent(models.Model):
    """
    Append-only audit event for any material change to a claim — financial,
    compositional, or status.  Satisfies the rule that every discount / override /
    exclusion / manual add / payment / status change be attributable with a
    before→after snapshot.  Never edited or deleted in normal operation.
    """
    # High-level action verb (kept as free-ish slugs so new endpoints can add
    # their own without a migration).
    ACTIONS = [
        ('status_change',   'تغيير الحالة'),
        ('apply_master',    'تطبيق بيانات الكتالوج'),
        ('apply_overrides', 'تطبيق تصويبات التصنيف'),
        ('apply_review',    'قرار صنف مزدوج المنشأ'),
        ('revert_apply',    'تراجع عن تطبيق'),
        ('line_edit',       'تعديل بند'),
        ('line_reset',      'استرجاع بند'),
        ('line_review',     'اعتماد مراجعة بند'),
        ('gross_repair',    'إصلاح إجمالى العبوات الجزئية'),
        ('patient_edit',    'تعديل اسم المريض'),
        ('rx_adjust',       'تعديل قيم روشتة'),
        ('rx_exclude',      'استثناء/إدراج روشتة'),
        ('manual_add',      'إضافة يدوية'),
        ('manual_delete',   'حذف إضافة يدوية'),
        ('supplement',      'ملحق'),
        ('payment',         'تحصيل'),
        ('deduction',       'خصم/استقطاع'),
        ('billing_group',   'فئة فوترة'),
        ('bulk_exclude',    'استبعاد جماعي (فصل)'),
        ('roster_decision', 'قرار سجل المرضى'),
        ('other',           'أخرى'),
    ]

    claim       = models.ForeignKey(
        'InsuranceClaim', on_delete=models.CASCADE,
        related_name='audit_events', null=True, blank=True, verbose_name='المطالبة'
    )
    action      = models.CharField(max_length=30, choices=ACTIONS, db_index=True, verbose_name='الإجراء')
    at          = models.DateTimeField(auto_now_add=True, db_index=True, verbose_name='الوقت')
    actor       = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+', verbose_name='بواسطة'
    )
    actor_name  = models.CharField(max_length=150, blank=True, verbose_name='اسم المُنفِّذ')

    # What was touched (for drill-down / filtering).  target_ref is a docnumber,
    # line id, payment id, etc. — kept as text so it survives the row's deletion.
    target_type = models.CharField(max_length=30, blank=True, verbose_name='نوع الهدف')
    target_ref  = models.CharField(max_length=60, blank=True, verbose_name='مرجع الهدف')

    summary     = models.CharField(max_length=300, verbose_name='الملخص')          # human-readable AR
    reason      = models.TextField(blank=True, verbose_name='السبب')               # why (if given)
    before      = models.JSONField(null=True, blank=True, verbose_name='قبل')
    after       = models.JSONField(null=True, blank=True, verbose_name='بعد')
    meta        = models.JSONField(null=True, blank=True, verbose_name='تفاصيل')

    class Meta:
        verbose_name        = 'حدث تدقيق'
        verbose_name_plural = 'سجل التدقيق'
        ordering            = ['-at', '-id']
        indexes             = [
            models.Index(fields=['claim', '-at']),
            models.Index(fields=['action', '-at']),
        ]

    def __str__(self):
        return f'{self.action} · claim={self.claim_id} · {self.summary[:40]}'


# ═══════════════════════════════════════════════════════════════════════════════
# SOFTECH RE-PRICE WRITEBACK — audit + revert store for edits pushed INTO SOFTECH
# ═══════════════════════════════════════════════════════════════════════════════

class SoftechWritePlan(models.Model):
    """
    A previewed set of SOFTECH receipt re-prices (one receipt or a batch).  Nothing is
    written until this exact plan is applied: the apply must name a fresh, unblocked
    plan, carry the typed receipt count (and a reason when the guard warned), and the
    status flip previewed → applying is atomic so a double-click cannot post twice.
    """
    STATUS_PREVIEWED = 'previewed'
    STATUS_APPLYING  = 'applying'
    STATUS_APPLIED   = 'applied'
    STATUS_REVERTED  = 'reverted'
    STATUS_FAILED    = 'failed'      # apply refused/failed after the flip: consumed, re-preview
    STATUS_CHOICES = [
        (STATUS_PREVIEWED, 'معاينة'), (STATUS_APPLYING, 'جارٍ التطبيق'),
        (STATUS_APPLIED, 'مُطبَّق'), (STATUS_REVERTED, 'مُتراجَع'),
        (STATUS_FAILED, 'فشل'),
    ]

    claim        = models.ForeignKey('InsuranceClaim', on_delete=models.CASCADE,
                                     related_name='softech_write_plans')
    source       = models.CharField(max_length=20, default='receipt')   # receipt | item | catalog
    status       = models.CharField(max_length=10, choices=STATUS_CHOICES,
                                    default=STATUS_PREVIEWED, db_index=True)
    plan         = models.JSONField(default=list)    # [{docno, branch, prices:{code: price}}]
    preview      = models.JSONField(default=dict)    # per-receipt diff + guard issues + totals
    blocked      = models.BooleanField(default=False)
    needs_reason = models.BooleanField(default=False)
    receipt_count = models.PositiveIntegerField(default=0)
    net_delta    = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    reason       = models.TextField(blank=True)
    created_by   = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True,
                                     blank=True, related_name='+')
    created_at   = models.DateTimeField(auto_now_add=True)
    applied_at   = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'خطة تعديل سوفتك'
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'plan #{self.pk} claim={self.claim_id} [{self.status}] {self.receipt_count} rx'


class SoftechRepriceRun(models.Model):
    """
    One writeback operation that edited an insurance receipt's price(s) in SOFTECH
    (stktrans + stktransm + branchesales, HQ + branch node).  Groups the per-field
    SoftechRepriceEdit rows so the whole receipt edit can be reverted atomically.
    Highest-risk write in the system — every run is opt-in, per-receipt, confirmed,
    and revertible.
    """
    STATUS_PREVIEW  = 'preview'
    STATUS_APPLIED  = 'applied'
    STATUS_REVERTED = 'reverted'
    STATUS_FAILED   = 'failed'
    STATUS_CHOICES = [
        (STATUS_PREVIEW, 'معاينة'), (STATUS_APPLIED, 'مُطبَّق'),
        (STATUS_REVERTED, 'مُتراجَع'), (STATUS_FAILED, 'فشل'),
    ]

    claim       = models.ForeignKey('InsuranceClaim', on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name='softech_reprice_runs')
    docnumber   = models.CharField(max_length=20, verbose_name='رقم الإيصال')
    branchcode  = models.CharField(max_length=10, verbose_name='الفرع')
    doccode     = models.CharField(max_length=10, default='115')
    cust_branch_code = models.CharField(max_length=20, blank=True, verbose_name='عميل التعاقد')
    status      = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_PREVIEW,
                                   db_index=True)
    new_prices  = models.JSONField(default=dict, verbose_name='الأسعار الجديدة')   # {itemcode: price}
    net_delta   = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    nodes       = models.JSONField(default=list, verbose_name='العُقد')            # ['HQ','160']
    rebalanced  = models.BooleanField(default=False, verbose_name='أُعيد ضبط الرصيد')
    rebalance_count = models.PositiveIntegerField(default=0)
    # our stored softech_net was shifted by net_delta for this run (softech_net_sync)
    payable_adjusted = models.BooleanField(default=False, db_default=False)
    applied_by  = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name='+')
    applied_at  = models.DateTimeField(auto_now_add=True)
    reverted_at = models.DateTimeField(null=True, blank=True)
    error       = models.TextField(blank=True)
    plan        = models.ForeignKey(SoftechWritePlan, on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name='runs')
    reason      = models.TextField(blank=True, verbose_name='سبب التجاوز')
    warnings    = models.JSONField(default=list, blank=True)   # guard warnings acknowledged

    class Meta:
        verbose_name = 'عملية تعديل سعر سوفتك'
        verbose_name_plural = 'عمليات تعديل سعر سوفتك'
        ordering = ['-applied_at', '-id']
        indexes = [models.Index(fields=['docnumber', 'branchcode'])]

    def __str__(self):
        return f'reprice #{self.docnumber} br{self.branchcode} [{self.status}]'


class SoftechRepriceEdit(models.Model):
    """One field changed on one table/node during a SoftechRepriceRun (for revert)."""
    run    = models.ForeignKey(SoftechRepriceRun, on_delete=models.CASCADE, related_name='edits')
    node   = models.CharField(max_length=10)                 # 'HQ' or a branch code
    table  = models.CharField(max_length=20)                 # stktrans / stktransm / branchesales
    row_key = models.JSONField(default=dict)                 # PK fields to locate the row
    field  = models.CharField(max_length=40)
    before = models.CharField(max_length=60, blank=True)
    after  = models.CharField(max_length=60, blank=True)

    class Meta:
        verbose_name = 'تعديل حقل سوفتك'
        indexes = [models.Index(fields=['run'])]

    def __str__(self):
        return f'{self.node}.{self.table}.{self.field}: {self.before}→{self.after}'


class ResyncRun(models.Model):
    """
    One surgical re-sync of a claim against SOFTECH's current motalba.  Stores the
    before-state (added rx ids, exclusions we created, and full snapshots of the
    re-frozen prescriptions) so the whole run can be reverted.
    """
    STATUS_APPLIED  = 'applied'
    STATUS_REVERTED = 'reverted'
    STATUS_CHOICES  = [(STATUS_APPLIED, 'مُطبَّق'), (STATUS_REVERTED, 'مُتراجَع')]

    claim       = models.ForeignKey('InsuranceClaim', on_delete=models.CASCADE,
                                    related_name='resync_runs')
    status      = models.CharField(max_length=10, choices=STATUS_CHOICES,
                                   default=STATUS_APPLIED, db_index=True)
    added       = models.PositiveIntegerField(default=0)
    removed     = models.PositiveIntegerField(default=0)
    changed     = models.PositiveIntegerField(default=0)
    payload     = models.JSONField(default=dict)   # {added_rx_ids, excluded[], changed[]}
    applied_by  = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name='+')
    applied_at  = models.DateTimeField(auto_now_add=True)
    reverted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'عملية مزامنة سوفتك'
        ordering = ['-applied_at', '-id']

    def __str__(self):
        return f'resync claim={self.claim_id} +{self.added}/-{self.removed}/~{self.changed} [{self.status}]'


class SoftechDateEditRun(models.Model):
    """
    A TEMPORARY change of a SOFTECH receipt's printed date (stktransm.docdate +
    stktrans.docdate on HQ + branch), so a re-entered prescription can be reprinted
    within the 7-day dispensing window, then reverted.  Highest-risk write class —
    gated, per-receipt, confirmed, revertible.  docdate is one value across all the
    receipt's lines, so old/new dates are stored directly (no per-field records).
    """
    STATUS_APPLIED  = 'applied'
    STATUS_REVERTED = 'reverted'
    STATUS_FAILED   = 'failed'
    STATUS_CHOICES  = [(STATUS_APPLIED, 'مُطبَّق'), (STATUS_REVERTED, 'مُتراجَع'),
                       (STATUS_FAILED, 'فشل')]

    claim       = models.ForeignKey('InsuranceClaim', on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name='softech_date_runs')
    docnumber   = models.CharField(max_length=20, verbose_name='رقم الإيصال')
    branchcode  = models.CharField(max_length=10, verbose_name='الفرع')
    doccode     = models.CharField(max_length=10, default='115')
    old_date    = models.DateField(verbose_name='التاريخ الأصلي')
    new_date    = models.DateField(verbose_name='التاريخ الجديد')
    nodes       = models.JSONField(default=list)          # ['HQ','160']
    status      = models.CharField(max_length=10, choices=STATUS_CHOICES,
                                   default=STATUS_APPLIED, db_index=True)
    error       = models.TextField(blank=True)
    applied_by  = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name='+')
    applied_at  = models.DateTimeField(auto_now_add=True)
    reverted_at = models.DateTimeField(null=True, blank=True)
    plan        = models.ForeignKey('SoftechWritePlan', on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name='date_runs')
    reason      = models.TextField(blank=True, verbose_name='سبب التجاوز')
    # the motalba rows' dates before the change — [{'motalbano', 'docdate'}] (round-2 R1, owner Q1)
    motalba_old_dates = models.JSONField(null=True, blank=True, verbose_name='تواريخ المطالبة قبل التعديل')
    # our-system overlay of this edit (the claim/receipt mirror); `reverted_at` above is the SOFTECH revert time
    overlay_active      = models.BooleanField(default=True, db_default=True)
    overlay_reverted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'تعديل تاريخ إيصال سوفتك'
        ordering = ['-applied_at', '-id']
        indexes = [models.Index(fields=['docnumber', 'branchcode'])]

    def __str__(self):
        return f'date #{self.docnumber} br{self.branchcode} {self.old_date}→{self.new_date} [{self.status}]'


class SoftechLineEditRun(models.Model):
    """
    A TEMPORARY item edit on one SOFTECH receipt (replace / omit / add an item), written
    to SOFTECH (HQ + branch node) and mirrored as an our-system overlay.  Gated by
    INSURANCE_SOFTECH_LINE_EDIT_ENABLED, per-receipt, confirmed, revertible.  `before_image`
    holds the receipt's lines as they were so the edit can be reverted exactly.
    """
    STATUS_APPLYING = 'applying'     # audit row saved, SOFTECH write not yet committed on both nodes
    STATUS_APPLIED  = 'applied'
    STATUS_REVERTED = 'reverted'
    STATUS_FAILED   = 'failed'
    STATUS_CHOICES  = [(STATUS_APPLYING, 'جارٍ التطبيق'), (STATUS_APPLIED, 'مُطبَّق'),
                       (STATUS_REVERTED, 'مُتراجَع'), (STATUS_FAILED, 'فشل')]

    claim       = models.ForeignKey('InsuranceClaim', on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name='softech_line_runs')
    docnumber   = models.CharField(max_length=20, verbose_name='رقم الإيصال')
    branchcode  = models.CharField(max_length=10, verbose_name='الفرع')
    doccode     = models.CharField(max_length=10, default='115')
    nodes       = models.JSONField(default=list)           # ['HQ','160']
    ops         = models.JSONField(default=list, verbose_name='العمليات')
    before_image = models.JSONField(default=dict, verbose_name='صورة الإيصال قبل التعديل')
    net_delta   = models.DecimalField(max_digits=14, decimal_places=2, default=0,
                                      verbose_name='فرق الصافي')
    status      = models.CharField(max_length=10, choices=STATUS_CHOICES,
                                   default=STATUS_APPLIED, db_index=True)
    overlay_active = models.BooleanField(default=True)
    # our stored softech_net was shifted by net_delta for this run (softech_net_sync)
    payable_adjusted = models.BooleanField(default=False, db_default=False)
    # Precomputed per-receipt splits+net substituted on read (see line_overlay.py):
    # {"<docno>|<branch>": {"local_before","imported_before","tarsia_before","net"}} string decimals.
    overlay_rx_values = models.JSONField(default=dict, db_default={}, blank=True)
    reason      = models.TextField(blank=True, verbose_name='السبب')
    plan        = models.ForeignKey('SoftechWritePlan', on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name='line_runs')
    applied_by  = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name='+')
    applied_at  = models.DateTimeField(auto_now_add=True)
    softech_reverted_at = models.DateTimeField(null=True, blank=True)
    overlay_reverted_at = models.DateTimeField(null=True, blank=True)
    softech_reverted_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL,
                                            null=True, blank=True, related_name='+')
    overlay_reverted_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL,
                                            null=True, blank=True, related_name='+')
    error       = models.TextField(blank=True)

    class Meta:
        verbose_name = 'تعديل بنود إيصال سوفتك'
        ordering = ['-applied_at', '-id']
        indexes = [models.Index(fields=['docnumber', 'branchcode'])]

    def __str__(self):
        return f'lines #{self.docnumber} br{self.branchcode} Δ{self.net_delta} [{self.status}]'


# ═══════════════════════════════════════════════════════════════════════════════
# EXPORT / PRINT PROFILE — customizable headers, footers, fonts, fills, spacing
# Resolved per claim: subclient-specific profile → global default → built-ins.
# ═══════════════════════════════════════════════════════════════════════════════

class InsuranceExportProfile(models.Model):
    """
    Print-customization profile for the claim Excel templates.

    Header/footer sections are free text supporting placeholders:
      {client} {subclient} {claim_number} {month} {period_from} {period_to}
      {call_center} {page} {pages} {rx_count} {net}
    Use \n (newline) inside a section for multiple lines.
    """
    BORDER_CHOICES = [
        ('none', 'بدون'), ('thin', 'رفيع'), ('medium', 'متوسط'), ('thick', 'سميك'),
    ]

    name        = models.CharField(max_length=100, verbose_name='اسم الملف')
    is_default  = models.BooleanField(default=False, verbose_name='الافتراضي العام',
                                      help_text='يُطبَّق على كل المطالبات ما لم توجد قواعد أخص')
    subclient   = models.ForeignKey(
        InsuranceSubClient, on_delete=models.CASCADE, null=True, blank=True,
        related_name='export_profiles', verbose_name='خاص بالفئة',
        help_text='اتركه فارغاً ليكون ملفاً عاماً'
    )

    # ── Header sections (free text + placeholders) ────────────────────────────
    header_left   = models.TextField(blank=True, default='', verbose_name='ترويسة - يسار')
    header_center = models.TextField(blank=True, default='', verbose_name='ترويسة - وسط')
    header_right  = models.TextField(blank=True, default='', verbose_name='ترويسة - يمين')
    # ── Footer sections ───────────────────────────────────────────────────────
    footer_left   = models.TextField(blank=True, default='', verbose_name='تذييل - يسار')
    footer_center = models.TextField(blank=True, default='صفحة {page} من {pages}', verbose_name='تذييل - وسط')
    footer_right  = models.TextField(blank=True, default='', verbose_name='تذييل - يمين')

    # ── Typography / colors ───────────────────────────────────────────────────
    font_name          = models.CharField(max_length=40, default='Arial', verbose_name='الخط')
    header_font_size   = models.PositiveSmallIntegerField(default=10, verbose_name='حجم خط العناوين')
    header_fill        = models.CharField(max_length=6, default='1F4E79', verbose_name='لون تعبئة العناوين')
    header_font_color  = models.CharField(max_length=6, default='FFFFFF', verbose_name='لون خط العناوين')
    subtotal_font_size = models.PositiveSmallIntegerField(default=10, verbose_name='حجم خط المجاميع اليومية')
    subtotal_fill      = models.CharField(max_length=6, default='D6E4F0', verbose_name='لون تعبئة المجاميع اليومية')
    total_font_size    = models.PositiveSmallIntegerField(default=11, verbose_name='حجم خط الإجمالى')
    total_fill         = models.CharField(max_length=6, default='E2EFDA', verbose_name='لون تعبئة الإجمالى')

    # ── Borders + layout ──────────────────────────────────────────────────────
    border_style       = models.CharField(max_length=8, choices=BORDER_CHOICES, default='thin', verbose_name='سُمك الإطار')
    day_block_blank_rows = models.PositiveSmallIntegerField(default=4, verbose_name='أسطر فارغة بين الأيام')
    repeat_header_each_page = models.BooleanField(default=True, verbose_name='تكرار العناوين بكل صفحة')

    # ── Watermark / logo (faded PNG placed on each printed sheet) ─────────────
    # Upload a pre-faded / light PNG — it floats over the data as a watermark.
    watermark_image    = models.FileField(
        upload_to='insurance/watermarks/', blank=True, null=True,
        verbose_name='صورة العلامة المائية (PNG)',
        help_text='يُفضَّل صورة فاتحة/شفافة لتظهر كعلامة مائية خلف البيانات'
    )
    watermark_width_cm = models.DecimalField(
        max_digits=5, decimal_places=1, default=Decimal('8.0'),
        verbose_name='عرض العلامة المائية (سم)'
    )
    watermark_anchor   = models.CharField(
        max_length=6, default='C15', verbose_name='موضع العلامة المائية',
        help_text='خلية الإرساء، مثل C15'
    )
    base_template_note = models.TextField(blank=True, default='', verbose_name='ملاحظات القالب')

    created_at  = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = 'ملف طباعة المطالبة'
        verbose_name_plural = 'ملفات طباعة المطالبات'
        ordering            = ['-is_default', 'name']

    def __str__(self):
        scope = self.subclient.name if self.subclient else ('عام' if self.is_default else '')
        return f'{self.name} ({scope})'

    @classmethod
    def resolve_for_claim(cls, claim):
        """Subclient-specific profile → global default → None (built-in defaults)."""
        prof = cls.objects.filter(subclient=claim.subclient_id).first()
        if prof:
            return prof
        return cls.objects.filter(is_default=True, subclient__isnull=True).first()


class InsurancePivotTemplate(models.Model):
    """
    A saved pivot/cross-tab configuration (reusable analysis template) built on
    the pivot engine.  Lets users save named groupings (incl. companiesitems
    dimensions: dept, relative degree, hi-type) and re-run / export them.
    """
    name      = models.CharField(max_length=100, verbose_name='اسم القالب')
    source    = models.CharField(max_length=20, default='prescriptions', verbose_name='المصدر')
    row_dim   = models.CharField(max_length=30, verbose_name='تجميع الصفوف')
    col_dim   = models.CharField(max_length=30, blank=True, default='', verbose_name='تجميع الأعمدة')
    measure   = models.CharField(max_length=20, default='net', verbose_name='المقياس')
    is_shared = models.BooleanField(default=True, verbose_name='متاح للجميع')
    created_by = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+', verbose_name='أُنشئ بواسطة'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = 'قالب تحليل'
        verbose_name_plural = 'قوالب التحليل'
        ordering            = ['name']

    def __str__(self):
        return self.name


# ═══════════════════════════════════════════════════════════════════════════════
# ITEM CLASSIFICATION OVERRIDE — correct محلى/مستورد/ترسية for mis-defined items
# ═══════════════════════════════════════════════════════════════════════════════

class InsuranceItemClassificationOverride(models.Model):
    """
    A manual correction of an item's insurance classification (محلى/مستورد/ترسية).

    Some items are wrongly flagged in the catalog master (itemsorigin.importedorigin
    → catalog.Item.is_imported) — e.g. defined as مستورد when they are really محلى.
    That gives them the (larger) imported discount, and the insurance entity then
    deducts them in full when the motalba is reviewed.

    This table lets staff fix the classification WITHOUT touching the shared
    catalog master (which is re-synced from SOFTECH and would overwrite a direct
    edit).  The override is GLOBAL by item code — the item's origin is a fact, not
    contract-specific — and is consulted by classify_item on every future import.
    For already-imported DRAFT claims, staff apply the corrections per claim via
    the audited apply-engine (revertible), before the motalba is issued.

    Two modes:
      • force  — a single correct category applied EVERYWHERE (item mis-defined).
      • review — a DUAL-ORIGIN item that is legitimately محلى in some motalbas and
                 مستورد in others (two origins under one code, e.g. PLAVIX 33555,
                 acti-colla, fast-freeze).  NOT forced globally; instead it is
                 flagged so staff decide its category PER MOTALBA in the فحص
                 الفروقات tab.  forced_category is only a suggested default here.
    """
    MODE_FORCE  = 'force'
    MODE_REVIEW = 'review'
    MODE_CHOICES = [
        (MODE_FORCE,  'فرض تصنيف موحّد'),
        (MODE_REVIEW, 'مراجعة يدوية لكل مطالبة (منشأ مزدوج)'),
    ]

    item_code       = models.CharField(
        max_length=10, unique=True, db_index=True,
        verbose_name='كود الصنف', help_text='itemcode في سوفتك'
    )
    item_name       = models.CharField(max_length=200, blank=True, verbose_name='اسم الصنف')
    mode            = models.CharField(
        max_length=10, choices=MODE_CHOICES, default=MODE_FORCE, verbose_name='النوع'
    )
    forced_category = models.CharField(
        max_length=10, choices=ITEM_CATEGORY_CHOICES,
        default=ITEM_CATEGORY_LOCAL, verbose_name='التصنيف الصحيح'
    )
    is_active       = models.BooleanField(default=True, verbose_name='مُفعَّل')
    reason          = models.CharField(max_length=300, blank=True, verbose_name='سبب التصويب')

    created_by = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+', verbose_name='أُنشئ بواسطة'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = 'تصويب تصنيف صنف'
        verbose_name_plural = 'تصويبات تصنيف الأصناف'
        ordering            = ['item_code']

    def __str__(self):
        return f'{self.item_code} → {self.get_forced_category_display()}'


# ═══════════════════════════════════════════════════════════════════════════════
# SEPARATION LISTS — flag patient names to pull out into a different motalba
# ═══════════════════════════════════════════════════════════════════════════════

class InsuranceSeparationList(models.Model):
    """
    A named list of patient/employee names that must be SEPARATED out of the
    motalbas they appear in (e.g. staff moved to شركة الخدمات الطبية) and billed
    on a different claim.  Prescriptions whose patient name matches (fuzzy) a name
    on an active list are flagged for review; the user then excludes them.
    """
    label       = models.CharField(max_length=150, verbose_name='اسم القائمة',
                                    help_text='مثال: شركة الخدمات الطبية')
    description = models.TextField(blank=True, verbose_name='وصف')
    is_active   = models.BooleanField(default=True, verbose_name='مُفعَّلة')
    # Optional: the insurer these names actually BELONG to.  When set, the names
    # count as confirmed members of that insurer's patient roster (roster.py) and
    # are not flagged on that insurer's own claims.
    target_client = models.ForeignKey('InsuranceClient', on_delete=models.SET_NULL,
                                      null=True, blank=True, related_name='separation_lists',
                                      verbose_name='الجهة التي تتبعها الأسماء')
    # …and the فئة فوترة (billing group) inside that جهة they belong to, e.g. «تشغيل».
    # Matched loosely against each claim's billing groups (roster.same_group).
    target_group_label = models.CharField(max_length=200, blank=True, default='',
                                          verbose_name='فئة الفوترة التي تتبعها الأسماء')
    created_by  = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name='+',
                                    verbose_name='أُنشئت بواسطة')
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = 'قائمة فصل أسماء'
        verbose_name_plural = 'قوائم فصل الأسماء'
        ordering            = ['label']

    def __str__(self):
        return self.label


class InsuranceSeparationName(models.Model):
    """One name on a separation list.  `normalized` is the Arabic-folded form used
    for matching (set on save via separation.normalize_name)."""
    sep_list   = models.ForeignKey(InsuranceSeparationList, on_delete=models.CASCADE,
                                   related_name='names', verbose_name='القائمة')
    name       = models.CharField(max_length=200, verbose_name='الاسم')
    normalized = models.CharField(max_length=200, blank=True, db_index=True,
                                  verbose_name='الاسم المُعيَّر')
    is_active  = models.BooleanField(default=True, verbose_name='مُفعَّل')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = 'اسم للفصل'
        verbose_name_plural = 'أسماء للفصل'
        ordering            = ['name']

    def save(self, *args, **kwargs):
        from .separation import normalize_name
        self.normalized = normalize_name(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


# ═══════════════════════════════════════════════════════════════════════════════
# PATIENT ROSTER DECISIONS — wrong-insurer allocation review (roster.py)
# ═══════════════════════════════════════════════════════════════════════════════

class InsuranceRosterDecision(models.Model):
    """
    A reviewer's verdict on whether a patient name belongs to an insurer's roster.
    Rosters themselves are DERIVED from claim history (roster.py); these rows only
    override that history, so a decided name stops being re-flagged every month.

      member      — the name belongs to `client` (confirmed / shared name, not a mistake)
      not_member  — the name does NOT belong to `client` (it was a wrong allocation)
    """
    VERDICT_MEMBER     = 'member'
    VERDICT_NOT_MEMBER = 'not_member'
    VERDICT_CHOICES = [
        (VERDICT_MEMBER,     'يتبع الجهة'),
        (VERDICT_NOT_MEMBER, 'لا يتبع الجهة'),
    ]

    # The roster UNIT: جهة → فئة (optional) → فئة فوترة (optional, stored as
    # roster.group_key so the same division matches across months).
    client     = models.ForeignKey(InsuranceClient, on_delete=models.CASCADE,
                                   related_name='roster_decisions', verbose_name='الجهة')
    subclient  = models.ForeignKey(InsuranceSubClient, on_delete=models.CASCADE, null=True, blank=True,
                                   related_name='roster_decisions', verbose_name='الفئة')
    group_key  = models.CharField(max_length=200, blank=True, default='', verbose_name='فئة الفوترة (مُعيَّرة)')
    group_label = models.CharField(max_length=200, blank=True, default='', verbose_name='فئة الفوترة')
    name      = models.CharField(max_length=200, verbose_name='الاسم')
    normalized = models.CharField(max_length=200, db_index=True, verbose_name='الاسم المُعيَّر')
    verdict    = models.CharField(max_length=20, choices=VERDICT_CHOICES, verbose_name='القرار')
    note       = models.CharField(max_length=300, blank=True, verbose_name='ملاحظة')
    claim      = models.ForeignKey(InsuranceClaim, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+', verbose_name='المطالبة التي اتُّخذ فيها القرار')
    decided_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name='+', verbose_name='بواسطة')
    decided_at = models.DateTimeField(auto_now=True, verbose_name='وقت القرار')

    class Meta:
        verbose_name        = 'قرار سجل مرضى'
        verbose_name_plural = 'قرارات سجل المرضى'
        unique_together     = [['client', 'subclient', 'group_key', 'normalized']]

    def save(self, *args, **kwargs):
        from .separation import normalize_name
        self.normalized = normalize_name(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.name} → {self.client_id}/{self.subclient_id}/{self.group_key}: {self.verdict}'
