"""
apps/transfers/models.py

Transfer Request Module — Communication + Approval Workflow ONLY.
This module does NOT execute stock movements or touch ERP inventory.
Actual stock transfers are handled in Sybase / SOFTECH ERP externally.
"""
from django.db import models
from django.utils import timezone


def generate_request_number():
    """Auto-generate TR-XXXXXX sequential number."""
    last = TransferRequest.objects.order_by('-id').first()
    next_id = (last.id + 1) if last else 1
    return f'TR-{next_id:06d}'


class TransferRequest(models.Model):

    STATUS_CHOICES = [
        ('draft',          'مسودة'),
        ('pending',        'بانتظار الموافقة'),
        ('approved',       'معتمد'),
        ('packed',         'تم التجهيز'),
        ('writing',        'جارٍ الإدخال في سوفتك'),
        ('write_failed',   'تعذّر الإدخال — يحتاج شخصاً'),
        ('rejected',       'مرفوض'),
        ('needs_revision', 'يحتاج تعديل'),
        ('sent_to_erp',    'تم الإرسال للـ ERP'),
        ('completed',      'مكتمل'),
        ('cancelled',      'ملغي'),
    ]

    # ── Identity ─────────────────────────────────────────────────────────────
    request_number = models.CharField(
        max_length=50, null=True, blank=True,
        verbose_name='رقم الطلب',
    )

    # ── Branches ──────────────────────────────────────────────────────────────
    requesting_branch = models.ForeignKey(
        'branches.Branch',
        on_delete=models.PROTECT,
        related_name='outgoing_requests',
        verbose_name='الفرع الطالب',
    )
    supplying_branch = models.ForeignKey(
        'branches.Branch',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='incoming_requests',
        verbose_name='الفرع المصدر',
    )

    # ── Status & workflow ─────────────────────────────────────────────────────
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='draft',
        db_index=True,
        verbose_name='حالة الطلب',
    )
    phone_alert = models.BooleanField(default=False, verbose_name='نبّه على الموبايل')

    # ── People ────────────────────────────────────────────────────────────────
    created_by = models.ForeignKey(
        'users.StaffProfile',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='created_transfer_requests',
        verbose_name='أنشئ بواسطة',
    )
    reviewed_by = models.ForeignKey(
        'users.StaffProfile',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='reviewed_transfer_requests',
        verbose_name='راجع بواسطة',
    )

    prepared_by = models.ForeignKey(
        'users.StaffProfile',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='prepared_transfer_requests',
        verbose_name='جهّزه',
    )
    prepared_at = models.DateTimeField(null=True, blank=True)
    packed_by = models.ForeignKey(
        'users.StaffProfile',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='packed_transfer_requests',
        verbose_name='جهّز الشحنة',
    )
    packed_at = models.DateTimeField(null=True, blank=True)
    # Two-person rule: staff-profile ids that saved lots (PUT lots/) or submitted in the CURRENT prepare
    # cycle. Cleared when a revision is requested (a new cycle starts). None = a request submitted before
    # this field existed: approval.py falls back to prepared_by.
    preparer_ids = models.JSONField(null=True, blank=True, default=None, verbose_name='من شارك في التجهيز')

    # ── Route (how the stock gets into SOFTECH) and origin ────────────────────
    VEHICLE_CHOICES = [
        ('manual', 'يدوي'),
        ('direct', 'مباشر'),
        ('robot',  'روبوت'),
    ]
    SOURCE_KIND_CHOICES = [
        ('request',      'طلب فرع'),
        ('distribution', 'توزيع'),
        ('whatsapp',     'واتساب'),
        ('shortage',     'نواقص'),
        ('engine_pair',  'مطابقة المحرك'),
        ('isr_plan',     'خطة الشبكة'),
    ]
    vehicle = models.CharField(
        max_length=10, choices=VEHICLE_CHOICES, blank=True,
        db_default='', default='',
        verbose_name='وسيلة الإدخال',
    )
    source_kind = models.CharField(
        max_length=20, choices=SOURCE_KIND_CHOICES, blank=True,
        db_default='', default='',
        verbose_name='مصدر الطلب',
    )
    source_ref = models.CharField(
        max_length=60, blank=True, db_default='', default='',
        verbose_name='مرجع المصدر',
    )
    write_key = models.CharField(
        max_length=40, blank=True, db_default='', default='',
        verbose_name='مفتاح الإدخال',
    )
    write_error = models.TextField(
        blank=True, db_default='', default='',
        verbose_name='سبب تعذّر الإدخال',
    )

    # ── Notes ─────────────────────────────────────────────────────────────────
    notes = models.TextField(blank=True, verbose_name='ملاحظات')
    rejection_reason = models.TextField(blank=True, verbose_name='سبب الرفض')
    revision_notes = models.TextField(blank=True, verbose_name='ملاحظات التعديل')

    # ── ERP handoff ───────────────────────────────────────────────────────────
    erp_reference = models.CharField(
        max_length=100, blank=True,
        verbose_name='مرجع الـ ERP',
    )
    sent_to_erp_at = models.DateTimeField(null=True, blank=True)
    sent_to_erp_by = models.ForeignKey(
        'users.StaffProfile',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='erp_sent_requests',
        verbose_name='أُرسل للـ ERP بواسطة',
    )

    # ── Delivery tracking ─────────────────────────────────────────────────────
    delivery_person_name = models.CharField(
        max_length=255, blank=True,
        verbose_name='اسم مندوب التوصيل',
    )
    dispatched_at = models.DateTimeField(
        null=True, blank=True,
        verbose_name='وقت الإرسال',
    )
    dispatched_by = models.ForeignKey(
        'users.StaffProfile',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='dispatched_transfers',
        verbose_name='أُرسل بواسطة',
    )

    # ── ERP match verification ────────────────────────────────────────────────
    ERP_MATCH_STATUS = [
        ('pending',    'قيد التحقق'),
        ('matched',    'مطابق'),
        ('partial',    'مطابقة جزئية'),
        ('not_found',  'غير موجود'),
        ('timeout',    'انتهت المهلة'),
    ]

    erp_match_status = models.CharField(
        max_length=20, choices=ERP_MATCH_STATUS,
        blank=True, default='',
        db_index=True,
        verbose_name='حالة مطابقة ERP',
    )
    erp_matched_at = models.DateTimeField(
        null=True, blank=True,
        verbose_name='وقت المطابقة',
    )
    erp_match_doc_code = models.CharField(
        max_length=20, blank=True,
        verbose_name='كود نوع المستند',
    )
    erp_match_doc_date = models.DateField(
        null=True, blank=True,
        verbose_name='تاريخ المستند',
    )
    erp_match_doc_value = models.DecimalField(
        max_digits=14, decimal_places=2,
        null=True, blank=True,
        verbose_name='قيمة المستند',
    )
    erp_match_user_code = models.CharField(
        max_length=50, blank=True,
        verbose_name='كود المستخدم (ERP)',
    )
    erp_match_user_id = models.CharField(
        max_length=100, blank=True,
        verbose_name='اسم مستخدم ERP (userid)',
    )
    erp_match_user_name = models.CharField(
        max_length=200, blank=True,
        verbose_name='الاسم الكامل للمستخدم (ERP)',
    )
    erp_match_trans_time = models.DateTimeField(
        null=True, blank=True,
        verbose_name='وقت تنفيذ المعاملة (ERP)',
    )
    erp_match_store_code = models.CharField(
        max_length=50, blank=True,
        verbose_name='كود المخزن (ERP)',
    )
    erp_matched_items = models.JSONField(
        default=list, blank=True,
        verbose_name='الأصناف المطابقة',
    )
    erp_last_checked = models.DateTimeField(
        null=True, blank=True,
        verbose_name='آخر فحص',
    )
    erp_check_attempts = models.PositiveIntegerField(
        default=0,
        verbose_name='عدد محاولات الفحص',
    )
    erp_match_detail = models.CharField(
        max_length=500, blank=True,
        verbose_name='تفاصيل المطابقة',
    )

    # ── Intelligence link — closes the recommendation → execution loop ───────
    # When a TransferRequest is created to action a TransferRecommendation,
    # record the link here. This allows measuring adoption rate and ROI.
    source_recommendation = models.ForeignKey(
        'purchasing.TransferRecommendation',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='transfer_requests',
        verbose_name='التوصية المصدر',
        help_text='إذا نشأ هذا الطلب من توصية تحويل تلقائية، تُحفظ هنا الرابط للقياس والتحليل',
    )

    # ── Timestamps ────────────────────────────────────────────────────────────
    submitted_at  = models.DateTimeField(null=True, blank=True)
    reviewed_at   = models.DateTimeField(null=True, blank=True)
    completed_at  = models.DateTimeField(null=True, blank=True)
    created_at    = models.DateTimeField(auto_now_add=True)
    updated_at    = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'طلب تحويل'
        verbose_name_plural = 'طلبات التحويل'
        indexes = [
            models.Index(fields=['status', 'requesting_branch']),
            models.Index(fields=['status', 'supplying_branch']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return f'{self.request_number} | {self.requesting_branch} → {self.supplying_branch} | {self.get_status_display()}'

    def save(self, *args, **kwargs):
        if not self.request_number:
            # Pre-fetch the next PK from the DB sequence so we can populate
            # request_number BEFORE the INSERT — avoids a two-phase save and
            # works even when the column has a NOT NULL constraint.
            if not self.pk:
                from django.db import connection
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT nextval('transfers_transferrequest_id_seq')"
                    )
                    next_id = cursor.fetchone()[0]
                self.pk = next_id
            self.request_number = f'TR-{self.pk:06d}'
        super().save(*args, **kwargs)

    # ── State machine helpers ─────────────────────────────────────────────────

    @property
    def is_editable(self):
        """Items can only be edited in draft or needs_revision."""
        return self.status in ('draft', 'needs_revision')

    @property
    def can_submit(self):
        return self.status in ('draft', 'needs_revision') and self.items.exists()

    @property
    def can_approve(self):
        return self.status == 'pending'

    @property
    def can_reject(self):
        return self.status == 'pending'

    @property
    def can_request_revision(self):
        return self.status == 'pending'

    @property
    def can_send_to_erp(self):
        # Packed + manual route; or a legacy transfer approved before the
        # prepare/pack flow existed (no route chosen) keeps its old path.
        return (
            (self.status == 'packed' and self.vehicle == 'manual')
            or (self.status == 'approved' and self.vehicle == '')
        )

    @property
    def can_pack(self):
        return self.status == 'approved' and self.vehicle != ''

    @property
    def can_dispatch(self):
        return self.status == 'sent_to_erp' and not self.dispatched_at

    @property
    def can_cancel(self):
        # packed: only an approver, with a reason (views.cancel / serializer decide who; owner M5)
        return self.status in ('draft', 'pending', 'needs_revision', 'packed')

    @property
    def status_color(self):
        return _STATUS_COLORS.get(self.status, 'gray')

    @property
    def status_label_ar(self):
        return _STATUS_LABELS.get(self.status, self.status)

    def total_items(self):
        return self.items.count()


# Module-level look-up tables — built once, not per property call
_STATUS_COLORS = {
    'draft':          'gray',
    'pending':        'orange',
    'approved':       'blue',
    'rejected':       'red',
    'needs_revision': 'yellow',
    'packed':         'teal',
    'writing':        'purple',
    'write_failed':   'red',
    'sent_to_erp':    'purple',
    'completed':      'green',
    'cancelled':      'gray',
}
_STATUS_LABELS = dict(TransferRequest.STATUS_CHOICES)


class TransferRequestItem(models.Model):
    """One line in a transfer request — one item with requested quantity."""

    request = models.ForeignKey(
        TransferRequest,
        on_delete=models.CASCADE,
        related_name='items',
        verbose_name='الطلب',
        null=True,
        blank=True
    )
    item = models.ForeignKey(
        'catalog.Item',
        on_delete=models.PROTECT,
        related_name='transfer_request_items',
        verbose_name='الصنف',
    )
    quantity = models.DecimalField(
        max_digits=10, decimal_places=3,
        verbose_name='الكمية المطلوبة',
    )
    approved_quantity = models.DecimalField(
        max_digits=10, decimal_places=3,
        null=True, blank=True,
        verbose_name='الكمية المعتمدة',
    )
    packed_quantity = models.DecimalField(
        max_digits=10, decimal_places=3,
        null=True, blank=True,
        verbose_name='الكمية المجهّزة',
    )
    received_quantity = models.DecimalField(
        max_digits=10, decimal_places=3,
        null=True, blank=True,
        verbose_name='الكمية المستلمة فعلياً',
    )
    notes = models.CharField(
        max_length=255, blank=True,
        verbose_name='ملاحظة',
    )

    class Meta:
        verbose_name = 'صنف في الطلب'
        verbose_name_plural = 'أصناف الطلب'
        unique_together = ('request', 'item')

    def __str__(self):
        return f'{self.item.name} × {self.quantity}'

    @property
    def effective_qty(self):
        """What actually moves for this line: packed, else approved, else requested."""
        for v in (self.packed_quantity, self.approved_quantity):
            if v is not None:
                return v
        return self.quantity

    @property
    def available_stock_at_destination(self):
        """Live stock at the destination branch for this item."""
        from apps.catalog.models import ItemStock
        stock = ItemStock.objects.filter(
            item=self.item,
            branch=self.request.supplying_branch,
        ).first()
        return float(stock.quantity_on_hand) if stock else 0.0


class TransferLot(models.Model):
    """One expiry lot taken for a transfer line (a line may span several lots)."""

    UNIT_CHOICES = [('pack', 'علبة'), ('strip', 'شريط')]

    line = models.ForeignKey(
        TransferRequestItem,
        on_delete=models.CASCADE,
        related_name='lots',
        verbose_name='السطر',
    )
    expiry = models.DateField(verbose_name='تاريخ الصلاحية')
    storecode = models.CharField(max_length=10, verbose_name='المخزن')
    batch = models.CharField(max_length=50, blank=True, verbose_name='التشغيلة')
    qty = models.DecimalField(max_digits=12, decimal_places=5, verbose_name='الكمية')
    unit = models.CharField(
        max_length=6, choices=UNIT_CHOICES, default='pack', verbose_name='الوحدة',
    )
    # Always in PACKS (علبة), whatever `unit` the lot was entered in: scale_lots converts qty to packs
    # before it fills this, and the SOFTECH writer reads it as packs.
    packed_qty = models.DecimalField(
        max_digits=12, decimal_places=5, null=True, blank=True,
        verbose_name='الكمية المجهّزة',
        help_text='دائماً بالعلبة (packs) مهما كانت وحدة التشغيلة المُدخلة',
    )

    class Meta:
        verbose_name = 'تشغيلة في سطر النقل'
        verbose_name_plural = 'تشغيلات سطور النقل'

    def __str__(self):
        return f'{self.line_id} {self.expiry} × {self.qty}'


class TransferRoute(models.Model):
    """How goods travel between one ordered branch pair: straight there, or through HQ. An unset
    pair means via HQ (see routes.route_for). Owner-edited; nothing acts on the mode yet."""

    MODE_DIRECT = 'direct'
    MODE_VIA_HQ = 'via_hq'
    MODE_CHOICES = [(MODE_DIRECT, 'مباشر'), (MODE_VIA_HQ, 'عبر المركز الرئيسي')]

    from_branch = models.ForeignKey(
        'branches.Branch', on_delete=models.CASCADE, related_name='routes_out',
        verbose_name='من فرع')
    to_branch = models.ForeignKey(
        'branches.Branch', on_delete=models.CASCADE, related_name='routes_in',
        verbose_name='إلى فرع')
    mode = models.CharField(
        max_length=10, choices=MODE_CHOICES, default=MODE_VIA_HQ, db_default=MODE_VIA_HQ,
        verbose_name='المسار')
    updated_by = models.ForeignKey(
        'users.StaffProfile', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='+', verbose_name='آخر تعديل بواسطة')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'مسار تحويل'
        verbose_name_plural = 'مسارات التحويل'
        constraints = [
            models.UniqueConstraint(fields=['from_branch', 'to_branch'], name='uniq_transfer_route_pair'),
        ]

    def __str__(self):
        return f'{self.from_branch_id}→{self.to_branch_id}: {self.mode}'


class TransferRequestMessage(models.Model):
    """
    Odoo-style chatter message on a transfer request.
    Covers both human messages and system log entries.
    """

    MESSAGE_TYPES = [
        ('message', '💬 رسالة'),
        ('system',  '⚙️ نظام'),
        ('note',    '📝 ملاحظة داخلية'),
    ]

    request = models.ForeignKey(
        TransferRequest,
        on_delete=models.CASCADE,
        related_name='messages',
        verbose_name='الطلب',
    )
    message_type = models.CharField(
        max_length=10,
        choices=MESSAGE_TYPES,
        default='message',
    )
    message = models.TextField(verbose_name='الرسالة', blank=True)
    created_by = models.ForeignKey(
        'users.StaffProfile',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='transfer_messages',
        verbose_name='بواسطة',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    # Attachments
    attachment = models.ImageField(
        upload_to='transfer_attachments/%Y/%m/',
        null=True, blank=True,
        verbose_name='مرفق صورة',
    )
    voice_note = models.FileField(
        upload_to='transfer_voices/%Y/%m/',
        null=True, blank=True,
        verbose_name='ملاحظة صوتية',
    )

    # Soft-delete — tombstone stays; body/attachments are redacted
    is_deleted = models.BooleanField(default=False, db_index=True, verbose_name='محذوف')
    deleted_at  = models.DateTimeField(null=True, blank=True, verbose_name='وقت الحذف')
    deleted_by  = models.ForeignKey(
        'users.StaffProfile',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='deleted_transfer_messages',
        verbose_name='حُذف بواسطة',
    )

    class Meta:
        ordering = ['created_at']
        verbose_name = 'رسالة'
        verbose_name_plural = 'رسائل الطلب'

    def __str__(self):
        return f'[{self.get_message_type_display()}] {self.request_id}: {self.message[:50]}'

    @classmethod
    def log_system(cls, request, message):
        """Create a system log entry (auto-generated on status changes)."""
        return cls.objects.create(
            request=request,
            message_type='system',
            message=message,
            created_by=None,
        )
