"""
apps/personal/models.py — Personal Dashboard (doc: personalized "who am I in
SOFTECH" 360° view).

Two models:

  SoftechIdentityClaim — links one app staff user to ONE SOFTECH identity they
      play: as a supplier (personsdata.ptcode='20'), as a customer / employee-
      client (personsdata / localcustomers phcode), or as a salesperson / ERP
      author (SOFTECH usercode). Self-service *claim* → admin *approval*.

      SECURITY SPINE: a widget may only read SOFTECH data through an APPROVED
      claim owned by the requesting user. A raw personcode is NEVER accepted
      from the client for a data fetch — only a widget id / approved-claim id.

  PersonalWidget — one placed, configurable widget on a user's /me dashboard.
      Layout (column/position/size) + per-widget config (period, filters).

Everything downstream is SELECT-only reporting over SOFTECH — no writeback.
"""
from django.db import models


class SoftechIdentityClaim(models.Model):
    KIND_SUPPLIER    = 'supplier'
    KIND_CUSTOMER    = 'customer'
    KIND_SALESPERSON = 'salesperson'
    KIND_CHOICES = [
        (KIND_SUPPLIER,    'مورد'),
        (KIND_CUSTOMER,    'عميل / موظف'),
        (KIND_SALESPERSON, 'مسئول بيع / مستخدم ERP'),
    ]

    STATUS_PENDING  = 'pending'
    STATUS_APPROVED = 'approved'
    STATUS_REJECTED = 'rejected'
    STATUS_CHOICES = [
        (STATUS_PENDING,  'قيد المراجعة'),
        (STATUS_APPROVED, 'معتمد'),
        (STATUS_REJECTED, 'مرفوض'),
    ]

    staff = models.ForeignKey(
        'users.StaffProfile', on_delete=models.CASCADE,
        related_name='softech_identities', verbose_name='الموظف',
    )
    kind = models.CharField(
        max_length=15, choices=KIND_CHOICES, db_index=True,
        verbose_name='نوع الهوية',
    )
    # personcode (supplier/customer) OR usercode (salesperson). For a customer
    # this is the personsdata.personcode == phcode (e.g. "01HD14"); for a
    # supplier the numeric personcode; for a salesperson the SOFTECH usercode.
    person_code = models.CharField(
        max_length=40, db_index=True, verbose_name='كود SOFTECH',
    )
    label = models.CharField(max_length=200, blank=True, verbose_name='الاسم في SOFTECH')
    # cached context from personsdata (ptcode / ptclassifcode / branch …)
    meta = models.JSONField(default=dict, blank=True)

    status = models.CharField(
        max_length=10, choices=STATUS_CHOICES, default=STATUS_PENDING,
        db_index=True, verbose_name='الحالة',
    )
    note = models.CharField(max_length=300, blank=True, verbose_name='ملاحظة الطلب')

    reviewed_by = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='reviewed_identity_claims', verbose_name='روجع بواسطة',
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=300, blank=True, verbose_name='ملاحظة المراجعة')

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'هوية SOFTECH شخصية'
        verbose_name_plural = 'هويات SOFTECH الشخصية'
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['staff', 'kind', 'person_code'],
                name='uniq_identity_staff_kind_code',
            ),
        ]

    def __str__(self):
        return f'{self.staff_id}:{self.kind}:{self.person_code} [{self.status}]'

    @property
    def is_approved(self):
        return self.status == self.STATUS_APPROVED


class PersonalWidget(models.Model):
    SIZE_CHOICES = [
        ('sm', 'صغير'), ('md', 'متوسط'), ('lg', 'كبير'), ('xl', 'كامل العرض'),
    ]

    staff = models.ForeignKey(
        'users.StaffProfile', on_delete=models.CASCADE,
        related_name='personal_widgets', verbose_name='الموظف',
    )
    # maps to a provider key in apps.personal.providers.WIDGET_REGISTRY
    widget_type = models.CharField(max_length=40, db_index=True, verbose_name='نوع اللوحة')
    # The identity this widget draws from. Nullable: salesperson-scoped widgets
    # (my_sales / my_narrative / my_analytics) fall back to the staff's own
    # softech_user_id when no identity is bound.
    identity = models.ForeignKey(
        SoftechIdentityClaim, on_delete=models.CASCADE, null=True, blank=True,
        related_name='widgets', verbose_name='الهوية',
    )
    title  = models.CharField(max_length=120, blank=True, verbose_name='العنوان')
    config = models.JSONField(default=dict, blank=True, verbose_name='الإعدادات')

    # layout
    position = models.PositiveIntegerField(default=0, verbose_name='الترتيب')
    column   = models.PositiveSmallIntegerField(default=0, verbose_name='العمود')
    size     = models.CharField(max_length=10, choices=SIZE_CHOICES, default='md')
    enabled  = models.BooleanField(default=True, db_index=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'لوحة شخصية'
        verbose_name_plural = 'اللوحات الشخصية'
        ordering = ['column', 'position', 'id']

    def __str__(self):
        return f'{self.staff_id}:{self.widget_type}#{self.pk}'


class DocumentCommentEdit(models.Model):
    """
    Immutable audit record for every write to SOFTECH stktransm.comments made
    from the personal dashboard. One row per edit attempt, capturing who, which
    document, the old→new text, and the per-server outcome (HQ + branch).
    """
    staff = models.ForeignKey(
        'users.StaffProfile', on_delete=models.SET_NULL, null=True,
        related_name='comment_edits', verbose_name='المستخدم',
    )
    identity = models.ForeignKey(
        SoftechIdentityClaim, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='comment_edits', verbose_name='الهوية',
    )
    # SOFTECH document key
    branchcode = models.CharField(max_length=20, db_index=True)
    doccode    = models.CharField(max_length=10)
    docnumber  = models.CharField(max_length=30, db_index=True)

    old_comment = models.CharField(max_length=100, blank=True, verbose_name='الملاحظة السابقة')
    new_comment = models.CharField(max_length=100, blank=True, verbose_name='الملاحظة الجديدة')

    # per-server outcome: 'ok' | 'reverted' | 'skipped' | 'error: …'
    hq_result     = models.CharField(max_length=120, blank=True, verbose_name='نتيجة المركز')
    branch_host   = models.CharField(max_length=60, blank=True, verbose_name='سيرفر الفرع')
    branch_result = models.CharField(max_length=120, blank=True, verbose_name='نتيجة الفرع')

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'تعديل ملاحظة مستند'
        verbose_name_plural = 'تعديلات ملاحظات المستندات'

    def __str__(self):
        return f'{self.staff_id} · {self.doccode}#{self.docnumber} @ {self.created_at:%Y-%m-%d %H:%M}'


class DocumentRevision(models.Model):
    """
    The AUTHORITATIVE revision ledger: has this user revised/approved a specific
    SOFTECH document or cheque? Durable and queryable — survives even if someone
    edits the SOFTECH remark in the native ERP. The remark also carries a mirror
    stamp `[[راجعها … {code}]]`; when the ledger says revised but that stamp is
    gone from the remark (native edit), the UI flags DRIFT and offers a re-stamp.
    """
    KIND_DOCUMENT = 'document'
    KIND_CHEQUE   = 'cheque'
    KIND_CHOICES  = [(KIND_DOCUMENT, 'مستند'), (KIND_CHEQUE, 'شيك')]

    STATUS_REVISED = 'revised'
    STATUS_REVOKED = 'revoked'
    STATUS_CHOICES = [(STATUS_REVISED, 'تمت المراجعة'), (STATUS_REVOKED, 'أُلغيت')]

    staff = models.ForeignKey(
        'users.StaffProfile', on_delete=models.CASCADE,
        related_name='revisions', verbose_name='المستخدم',
    )
    identity = models.ForeignKey(
        SoftechIdentityClaim, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='revisions',
    )
    kind = models.CharField(max_length=10, choices=KIND_CHOICES, db_index=True)
    # key: documents → (branchcode, doccode, docnumber);
    #      cheques   → (branchcode, financialdoccode, cheqsno)
    branchcode = models.CharField(max_length=20, db_index=True)
    doccode    = models.CharField(max_length=10)
    docnumber  = models.CharField(max_length=30, db_index=True)

    code   = models.CharField(max_length=20, blank=True, db_index=True, verbose_name='كود المراجعة')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES,
                              default=STATUS_REVISED, db_index=True)
    note   = models.CharField(max_length=250, blank=True, verbose_name='ملاحظة المراجعة')

    hq_result     = models.CharField(max_length=120, blank=True)
    branch_host   = models.CharField(max_length=60, blank=True)
    branch_result = models.CharField(max_length=120, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True, db_index=True)

    class Meta:
        verbose_name = 'مراجعة مستند'
        verbose_name_plural = 'مراجعات المستندات'
        ordering = ['-updated_at']
        constraints = [
            models.UniqueConstraint(
                fields=['staff', 'kind', 'branchcode', 'doccode', 'docnumber'],
                name='uniq_revision_staff_key',
            ),
        ]

    def __str__(self):
        return f'{self.code or self.pk} · {self.kind} {self.doccode}#{self.docnumber} [{self.status}]'

    @property
    def is_revised(self):
        return self.status == self.STATUS_REVISED


class SavedView(models.Model):
    """C23 — a named set of filters on one worklist screen, owned by one staff member.

    Only filters, never data or rights: opening a view just pre-fills the screen's filters, and the
    screen's own endpoints still enforce module grants and branch scope. `shared_role` (optional)
    lets the owner's colleagues with that role see and apply the view (read-only for them). Filter
    keys are allow-listed per screen in apps/personal/saved_views.py; unknown keys are dropped.
    """
    staff = models.ForeignKey(
        'users.StaffProfile', on_delete=models.CASCADE,
        related_name='saved_views', verbose_name='الموظف',
    )
    screen = models.CharField(max_length=60, db_index=True, verbose_name='الشاشة')
    name = models.CharField(max_length=80, verbose_name='اسم العرض')
    filters = models.JSONField(default=dict, blank=True, verbose_name='الفلاتر')
    is_default = models.BooleanField(default=False, verbose_name='افتراضي')
    shared_role = models.CharField(max_length=30, blank=True, default='', db_index=True,
                                   verbose_name='مشترك مع دور')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'عرض محفوظ'
        verbose_name_plural = 'العروض المحفوظة'
        ordering = ['screen', 'name', 'id']
        constraints = [
            models.UniqueConstraint(fields=['staff', 'screen', 'name'], name='personal_savedview_unique_name'),
            models.UniqueConstraint(fields=['staff', 'screen'], condition=models.Q(is_default=True),
                                    name='personal_savedview_one_default'),
        ]

    def __str__(self):
        return f'{self.staff_id}:{self.screen}:{self.name}'


class GridLayout(models.Model):
    """Wave 1 grid columns — one staff member's column order on one data grid.

    Layout only, never data or rights: it lists column keys in the order the person dragged them to;
    the grid still shows only the columns its screen sends, and unknown or stale keys are ignored by
    the frontend merge. `grid` is a stable key such as `purchasing.network`.
    """
    staff = models.ForeignKey(
        'users.StaffProfile', on_delete=models.CASCADE,
        related_name='grid_layouts', verbose_name='الموظف',
    )
    grid = models.CharField(max_length=60, db_index=True, verbose_name='الجدول')
    order = models.JSONField(default=list, blank=True, verbose_name='ترتيب الأعمدة')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'ترتيب أعمدة جدول'
        verbose_name_plural = 'ترتيب أعمدة الجداول'
        constraints = [
            models.UniqueConstraint(fields=['staff', 'grid'], name='personal_gridlayout_unique'),
        ]

    def __str__(self):
        return f'{self.staff_id}:{self.grid}'
