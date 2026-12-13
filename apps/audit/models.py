"""
apps/audit/models.py

Phase 7: Audit + Anti-abuse System

AuditLog   — records every create/update/delete across all domain models
AbuseFlag  — flags suspicious patterns (frequent edits, cancellations, overrides)

Design principles:
  - Lightweight: no signal overhead on every request
  - Selective: only meaningful domain events, not every DB write
  - Non-blocking: failures never propagate to the caller
  - Queryable: indexed for fast reporting
"""
from django.db import models
import json


class AuditLog(models.Model):
    """
    Immutable audit trail. One row per meaningful domain event.
    Written by services and views — never auto-generated via signals
    (signals fire too broadly and add latency to every request).
    """

    ACTION_CHOICES = [
        # Reservation
        ('reservation_created',        'حجز — إنشاء'),
        ('reservation_updated',        'حجز — تعديل'),
        ('reservation_status_changed', 'حجز — تغيير حالة'),
        ('reservation_cancelled',      'حجز — إلغاء'),
        ('reservation_erp_validated',  'حجز — تحقق ERP'),

        # Transfer
        ('transfer_created',           'تحويل — إنشاء'),
        ('transfer_submitted',         'تحويل — تقديم'),
        ('transfer_approved',          'تحويل — اعتماد'),
        ('transfer_rejected',          'تحويل — رفض'),
        ('transfer_sent_to_erp',       'تحويل — إرسال للـ ERP'),
        ('transfer_lots_saved',        'تحويل — حفظ التشغيلات'),
        ('transfer_packed',            'تحويل — تجهيز'),
        ('transfer_cancelled',         'تحويل — إلغاء'),
        ('transfer_revision_requested', 'تحويل — طلب تعديل'),
        ('transfer_completed',         'تحويل — استلام وإغلاق'),
        ('transfer_dispatched',        'تحويل — تسجيل الإرسال'),
        ('transfer_erp_validated',     'تحويل — تحقق ERP'),
        ('transfer_route_changed',     'تحويل — تغيير مسار فرعين'),
        # S2 direct doc-125 writer (spec 2026-12-05 §6.8)
        ('transfer_write_claimed',     'تحويل — بدء الإدخال في سوفتك'),
        ('transfer_125_written',       'تحويل — إدخال إذن صرف في سوفتك'),
        ('transfer_125_adopted',       'تحويل — اعتماد إذن صرف موجود'),
        ('transfer_125_write_failed',  'تحويل — تعذّر إدخال إذن الصرف'),
        ('transfer_125_write_unclear', 'تحويل — نتيجة الإدخال غير مؤكدة'),
        ('transfer_125_write_refused', 'تحويل — رُفض الإدخال (الرصيد تغيّر)'),
        ('transfer_robot_queued',      'تحويل — أُضيف إلى طابور الروبوت'),
        ('transfer_robot_requested',   'تحويل — طُلب تشغيل الروبوت'),
        ('transfer_robot_accepted',    'تحويل — اعتماد إذن سوفتك كما هو'),
        ('transfer_write_to_manual',   'تحويل — تحويل إلى إدخال يدوي'),

        # Customer
        ('customer_created',           'عميل — إنشاء'),
        ('customer_updated',           'عميل — تعديل'),
        ('customer_tag_added',         'عميل — إضافة تاج'),
        ('customer_location_added',    'عميل — إضافة عنوان'),

        # Demand
        ('demand_created',             'طلب — إنشاء'),
        ('demand_status_changed',      'طلب — تغيير حالة'),
        ('demand_lost',                'طلب — بيع ضائع'),

        # Follow-up
        ('followup_created',           'متابعة — إنشاء'),
        ('followup_done',              'متابعة — اكتمال'),
        ('followup_auto_closed',       'متابعة — إغلاق تلقائي'),

        # Auth
        ('user_login',                 'مستخدم — دخول'),
        ('user_login_failed',          'مستخدم — محاولة دخول فاشلة'),

        # System
        ('sync_completed',             'مزامنة — اكتمال'),
        ('sync_failed',                'مزامنة — فشل'),

        # Supply orchestration (doc 24)
        ('supply_case_opened',         'توريد — فتح حالة نقص'),
        ('supply_case_status_changed', 'توريد — تغيير حالة'),
        ('supply_case_closed',         'توريد — إغلاق حالة'),
        ('supply_case_assigned',       'توريد — تعيين مسؤول'),
        ('supply_transfer_drafted',    'توريد — مسودة تحويل داخلي'),
        ('supply_purchase_ordered',    'توريد — طلب شراء من مورد'),
        ('supply_availability_locked',   'إتاحة مورد — إقفال القائمة'),
        ('supply_availability_unlocked', 'إتاحة مورد — فتح القائمة'),
        ('supply_availability_edited',   'إتاحة مورد — تعديل'),

        # Replacement / buy-back cases (doc 25)
        ('replacement_case_reconstructed', 'بدل — إعادة بناء حالة من التاريخ'),
        ('replacement_link_confirmed',     'بدل — تأكيد ربط فاتورة منتجات'),
        ('replacement_link_rejected',      'بدل — رفض ربط فاتورة منتجات'),
        ('replacement_exception_resolved', 'بدل — معالجة استثناء'),
        ('replacement_case_created',    'بدل — إنشاء حالة'),
        ('replacement_case_updated',    'بدل — تعديل أصناف'),
        ('replacement_case_calculated', 'بدل — حساب الرصيد'),
        ('replacement_case_submitted',  'بدل — إرسال للاعتماد'),
        ('replacement_case_approved',   'بدل — اعتماد'),
        ('replacement_case_rejected',   'بدل — رفض'),
        ('replacement_case_reopened',   'بدل — إعادة فتح'),
        ('replacement_case_cancelled',  'بدل — إلغاء'),
        ('replacement_leg_prepared',    'بدل — تجهيز مستند'),
        ('replacement_leg_posted',      'بدل — ترحيل مستند'),
        ('replacement_leg_failed',      'بدل — فشل ترحيل'),
        ('replacement_contract_linked', 'بدل — ربط فاتورة التعاقد'),

        # Gift coupons (apps/vouchers/coupon_views.py)
        ('coupon_batch_generated',     'كوبونات — توليد دفعة'),
        ('coupon_batch_exported',      'كوبونات — تنزيل ملف الطباعة'),
        ('coupon_batch_stocked',       'كوبونات — إدخال دفعة في SOFTECH'),
        # Customer account flags → branch copy (B7)
        ('customer_branch_copy_written', 'عميل — نسخ حالة الرئيسي لنسخة الفرع'),
        ('customer_points_removed',      'عميل — استبعاد من نظام النقاط وتصفير الرصيد'),
        ('customer_note_deleted',        'عميل — حذف ملاحظة'),
        # Expiry disposal / return decisions (apps/batches) and transfer suggestions (purchasing)
        ('disposal_status_changed',      'إتلاف/مرتجع — تغيير حالة'),
        ('transfer_rec_status_changed',  'توصية تحويل — تغيير حالة'),


        # Sales targets / KPI forecasting (doc 16) — assigned & approved figures
        ('sales_target_changed',       'هدف بيعي — تعديل القيمة'),
        ('sales_target_created',       'هدف بيعي — إضافة هدف'),
        ('sales_target_deleted',       'هدف بيعي — حذف هدف'),
        ('sales_target_committed',     'هدف بيعي — اعتماد الأهداف من سيناريو'),

        # Stock Transactions Audit (doc 32)
        ('stock_audit_rule_changed',     'تدقيق المخزون — تعديل حدود فحص'),
        ('stock_audit_override_changed', 'تدقيق المخزون — تعديل حدود فرع'),
        ('stock_audit_finding_reviewed', 'تدقيق المخزون — مراجعة ملاحظة'),
        ('stock_audit_finding_task_created', 'تدقيق المخزون — مهمة وجرد مستهدف لملاحظة'),
        ('stock_audit_finding_task_closed', 'تدقيق المخزون — إغلاق مهمة ملاحظة بنتيجة الجرد'),
        ('stock_audit_access_granted',   'تدقيق المخزون — منح صلاحية مدير فرع'),
        ('stock_audit_access_revoked',   'تدقيق المخزون — سحب صلاحية مدير فرع'),
        ('daily_count_generated',        'جرد يومي — توزيع القوائم'),
        ('daily_count_counted',          'جرد يومي — تسجيل جرد'),
        ('daily_count_recount',          'جرد يومي — طلب إعادة جرد'),
        ('daily_count_accepted',         'جرد يومي — اعتماد فرق'),
        ('daily_count_escalated',        'جرد يومي — إحالة للمراجع'),
        ('daily_count_settings_changed', 'جرد يومي — تعديل الإعدادات'),
        ('daily_count_closed',           'جرد يومي — إغلاق اليوم (لم يُنجز)'),

        # PIC Analytics (doc 33)
        ('pic_analytics_exported',        'تحليلات العملاء — تصدير تقرير'),
        ('pic_analytics_access_granted',  'تحليلات العملاء — منح صلاحية'),
        ('pic_analytics_access_revoked',  'تحليلات العملاء — سحب صلاحية'),
        ('bi_access_granted',             'ذكاء الأعمال — منح صلاحية'),
        ('bi_access_revoked',             'ذكاء الأعمال — سحب صلاحية'),
        ('bi_backfill_month',             'ذكاء الأعمال — استكمال شهر من سوفتك'),
        ('bi_rebuild',                    'ذكاء الأعمال — إعادة بناء الأرقام الشهرية'),
        ('bi_official_set',               'ذكاء الأعمال — إدخال رقم رسمي'),
        ('bi_official_upload',            'ذكاء الأعمال — رفع ملف الأرقام الرسمية'),
        ('bi_workbook_import',            'ذكاء الأعمال — استيراد ملف الخطة والتاريخ'),
        ('bi_recon_note',                 'ذكاء الأعمال — ملاحظة تسوية'),
        ('bi_topup_changed',              'ذكاء الأعمال — تعديل تسوية محاسب'),
        ('bi_branch_history_changed',     'ذكاء الأعمال — تعديل تاريخ فتح/إغلاق فرع'),
        ('bi_facility_changed',           'ذكاء الأعمال — تعديل تسهيل بنكي'),
        ('bi_facility_rate_changed',      'ذكاء الأعمال — تعديل سعر مرجعي لتسهيل'),
        ('bi_facility_month_changed',     'ذكاء الأعمال — تعديل أرقام شهر تسهيل'),
        ('bi_facility_upload',            'ذكاء الأعمال — رفع ملف أرقام التسهيلات'),
        ('bi_wc_changed',                 'ذكاء الأعمال — تعديل رأس المال العامل'),
        ('bi_wc_captured',                'ذكاء الأعمال — التقاط رأس المال العامل (نهاية الشهر)'),
        ('bi_loan_outflow_converted',     'ذكاء الأعمال — تحويل دفعة قرض إلى تسهيل'),
        ('bi_plan_changed',               'ذكاء الأعمال — تعديل خطة'),
        ('bi_plan_assumption_changed',    'ذكاء الأعمال — تعديل افتراض خطة'),
        ('bi_plan_event_changed',         'ذكاء الأعمال — تعديل حدث في خطة'),
        ('bi_plan_opening_changed',       'ذكاء الأعمال — تعديل رصيد افتتاحي لخطة'),
        ('bi_plan_run',                   'ذكاء الأعمال — تشغيل خطة'),
        ('bi_plan_status_changed',        'ذكاء الأعمال — اعتماد أو قفل خطة'),
        ('pic_phone_labelled',            'تحليلات العملاء — تصنيف رقم هاتف'),
        ('pic_phone_unlabelled',          'تحليلات العملاء — إلغاء تصنيف رقم هاتف'),
        ('pic_analytics_dialled',         'تحليلات العملاء — اتصال من التقرير'),
        ('pic_analytics_callback_scheduled', 'تحليلات العملاء — جدولة معاودة اتصال'),
        ('pic_analytics_pic_excluded',    'تحليلات العملاء — استبعاد عميل من التحليل'),
        ('pic_analytics_pic_included',    'تحليلات العملاء — إرجاع عميل للتحليل'),
        # Project 3 — missed sales / missed calls
        ('missed_sale_confirmed',            'مبيعات فائتة — تأكيد كحجز'),
        ('missed_sale_rejected',             'مبيعات فائتة — رفض'),
        ('missed_call_callback_created',     'مكالمة فائتة — معاودة اتصال تلقائية'),
        ('missed_call_callback_auto_closed', 'مكالمة فائتة — إغلاق تلقائي بعد الرد'),

        # Personal dashboard live person search (N0/H1)
        ('personal_person_search',       'لوحة شخصية — بحث عن شخص في SOFTECH'),

        # Security N1
        ('trusted_network_changed',      'شبكة موثوقة — إضافة / تعديل / حذف'),

        # Security N2
        ('device_changed',               'جهاز — اعتماد / حظر / تعديل'),

        # Security N3
        ('zone_policy_changed',          'سياسة منطقة — تعديل'),
        ('softech_gate_denied',          'SOFTECH — رفض حسب المنطقة'),

        # Security N5
        ('ws_zone_denied',               'اتصال مباشر — رفض حسب المنطقة'),
        ('export_taken',                 'تصدير ملف'),
        ('bulk_read_alert',              'قراءة بيانات بكمية غير معتادة'),

        # Phone alerts admin
        ('phone_alert_policy_changed',   'تنبيهات الموبايل — تعديل سياسة'),
        ('phone_alert_owner_changed',    'تنبيهات الموبايل — تعديل مسؤول عمل'),
        ('phone_alert_mobile_changed',   'تنبيهات الموبايل — تعديل موبايل الفرع'),
        ('phone_alert_channel_changed',  'تنبيهات الموبايل — تغيير حساب واتساب'),
        ('user_alerts_only_changed',    'مستخدم — تغيير «تنبيهات فقط»'),
        ('phone_alert_test_sent',        'تنبيهات الموبايل — تنبيه تجريبي'),

        # Return-window calendar (P-29)
        ('return_policy_changed',        'مرتجع — تعديل سياسة مورد'),
        ('return_requested',             'مرتجع — طلب مرتجع لمورد'),
        ('return_answered',              'مرتجع — تسجيل رد المورد'),
        ('return_closed_by_ledger',      'مرتجع — إغلاق من مستند مرتجع SOFTECH'),

        # Received-without-order check (P-31)
        ('receipt_check_decided',        'استلام بدون طلب — قرار'),
        ('usage_line_confirmed',         'طريقة الاستخدام — تأكيد تعليمات صنف'),
        ('usage_line_excluded',          'طريقة الاستخدام — استبعاد صنف من الطباعة'),
        ('usage_sheet_printed',          'طريقة الاستخدام — طلب طباعة'),
        ('usage_rx_attached',            'طريقة الاستخدام — إرفاق صورة روشتة'),
        ('usage_settings_changed',       'طريقة الاستخدام — تعديل القوالب والإعدادات'),

        # Counselling sheets + cards (Project 4, doc 34)
        ('counselling_drafted',          'إرشاد استخدام — إنشاء مسودة'),
        ('counselling_edited',           'إرشاد استخدام — تعديل'),
        ('counselling_submitted',        'إرشاد استخدام — إرسال للاعتماد'),
        ('counselling_approved',         'إرشاد استخدام — اعتماد'),
        ('counselling_retired',          'إرشاد استخدام — سحب'),
        ('counselling_item_linked',      'إرشاد استخدام — ربط صنف'),
        ('counselling_item_unlinked',    'إرشاد استخدام — فك ربط صنف'),
        ('counsel_card_sent',            'إرشاد استخدام — إرسال للعميل'),
        ('counsel_card_opt_out',         'إرشاد استخدام — إيقاف الرسائل'),

        # Payment audit — bank statement upload (apps/payments/audit_views.py)
        ('bank_statement_uploaded',      'مراجعة المدفوعات — رفع كشف حساب بنكي'),
        ('omni_credentials_rekeyed',     'قنوات التواصل — إعادة تشفير بيانات الاعتماد بالمفتاح الجديد'),
        # Branch classification (apps/branches/views.py)
        ('branch_classified',            'فرع — تغيير التصنيف'),
        ('branch_order_changed',         'فرع — تغيير الترتيب'),
        # SOFTECH code maps — owner edits a channel / item-category meaning (apps/config/code_maps.py)
        ('code_map_changed',             'ترميزات SOFTECH — تعديل'),
        # System settings screen (apps/config/views.py) — owner 2026-11-19
        ('settings_changed',             'إعدادات النظام — تعديل قيمة'),
        ('settings_created',             'إعدادات النظام — إضافة إعداد'),
        ('settings_deleted',             'إعدادات النظام — حذف إعداد'),
        ('theme_changed',                'مظهر النظام — تعديل الألوان أو الخط'),
        ('pharmacy_profile_changed',     'بيانات الصيدلية — تعديل'),
        ('dropdown_option_changed',      'قوائم الاختيار — إضافة / تعديل / حذف / ترتيب'),
        # SOFTECH screen RPA (apps/rpa)
        ('rpa_job_uploaded',            'روبوت الإدخال — رفع مهمة'),
        ('rpa_job_approved',            'روبوت الإدخال — اعتماد مهمة'),
        ('rpa_job_cancelled',           'روبوت الإدخال — إلغاء مهمة'),
        ('rpa_recipe_imported',         'روبوت الإدخال — استيراد وصفة'),
        ('rpa_recipe_approved',         'روبوت الإدخال — اعتماد وصفة'),
        ('rpa_device_issued',           'روبوت الإدخال — إصدار جهاز'),
        ('rpa_device_revoked',          'روبوت الإدخال — إلغاء جهاز'),
        ('rpa_document_claimed',        'روبوت الإدخال — استلام مستند'),
        ('rpa_run_reported',            'روبوت الإدخال — تقرير تشغيل'),
        ('rpa_document_needs_person',   'روبوت الإدخال — مستند يحتاج موظف'),
        ('rpa_document_resolved',       'روبوت الإدخال — حل مستند'),
        ('rpa_document_verified',       'روبوت الإدخال — التحقق من مستند'),
        ('rpa_portal_buylist_created', 'روبوت مواقع الموردين — إنشاء قائمة شراء'),
        ('rpa_portal_job_created', 'روبوت مواقع الموردين — إنشاء مهمة'),
        ('rpa_portal_job_approved', 'روبوت مواقع الموردين — اعتماد مهمة'),
        ('rpa_portal_job_cancelled', 'روبوت مواقع الموردين — إلغاء مهمة'),
        ('rpa_portal_basket_claimed', 'روبوت مواقع الموردين — استلام سلة'),
        ('rpa_portal_basket_filled', 'روبوت مواقع الموردين — تعبئة سلة'),
        ('rpa_portal_submit_seen', 'روبوت مواقع الموردين — ظهور شاشة الإرسال'),
        ('rpa_portal_basket_recorded', 'روبوت مواقع الموردين — تسجيل سلة'),
        ('rpa_portal_needs_person', 'روبوت مواقع الموردين — يحتاج موظف'),
        ('rpa_portal_resolved', 'روبوت مواقع الموردين — حل'),
        ('rpa_portal_code_learnt', 'روبوت مواقع الموردين — تعلّم كود'),
        ('rpa_portal_account_changed', 'روبوت مواقع الموردين — تغيير حساب'),
        ('rpa_portal_changed', 'روبوت مواقع الموردين — تغيير إعدادات موقع'),
        ('rpa_portal_line_picked', 'روبوت مواقع الموردين — اختيار مورد لسطر'),
        ('rpa_portal_job_done', 'روبوت مواقع الموردين — انتهاء مهمة'),
        ('rpa_portal_buylist_closed', 'روبوت مواقع الموردين — إغلاق قائمة شراء'),
        ('rpa_recipe_edited',           'روبوت الإدخال — تعديل مسودة وصفة'),
        ('rpa_screen_changed',          'روبوت الإدخال — تفعيل أو إيقاف شاشة'),

    ]

    # ── Who ───────────────────────────────────────────────────────────────────
    user = models.ForeignKey(
        'users.StaffProfile',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='audit_logs',
        verbose_name='المستخدم',
    )
    user_name = models.CharField(
        max_length=150, blank=True,
        verbose_name='اسم المستخدم',
        help_text='Snapshot at time of action — preserved even if user is deleted',
    )
    user_role = models.CharField(max_length=20, blank=True, verbose_name='دور المستخدم')
    ip_address = models.GenericIPAddressField(null=True, blank=True, verbose_name='عنوان IP')

    # ── What ──────────────────────────────────────────────────────────────────
    action = models.CharField(
        max_length=40,
        choices=ACTION_CHOICES,
        db_index=True,
        verbose_name='الإجراء',
    )
    model_name = models.CharField(
        max_length=50, blank=True, db_index=True,
        verbose_name='النموذج',
        help_text='e.g. Reservation, TransferRequest',
    )
    object_id = models.CharField(
        max_length=50, blank=True, db_index=True,
        verbose_name='معرف الكيان',
    )
    object_repr = models.CharField(
        max_length=200, blank=True,
        verbose_name='وصف الكيان',
        help_text='Human-readable str(obj) at time of action',
    )

    # ── Before/after ──────────────────────────────────────────────────────────
    old_data = models.JSONField(
        null=True, blank=True,
        verbose_name='البيانات قبل التعديل',
    )
    new_data = models.JSONField(
        null=True, blank=True,
        verbose_name='البيانات بعد التعديل',
    )
    changes = models.JSONField(
        null=True, blank=True,
        verbose_name='التغييرات فقط',
        help_text='Dict of {field: [old, new]} for updates',
    )

    # ── Extra context ─────────────────────────────────────────────────────────
    extra = models.JSONField(
        null=True, blank=True,
        verbose_name='بيانات إضافية',
    )
    note = models.CharField(max_length=255, blank=True, verbose_name='ملاحظة')

    # ── When ──────────────────────────────────────────────────────────────────
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'سجل مراجعة'
        verbose_name_plural = 'سجلات المراجعة'
        indexes = [
            models.Index(fields=['action', 'created_at']),
            models.Index(fields=['model_name', 'object_id']),
            models.Index(fields=['user', 'created_at']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return (
            f'[{self.get_action_display()}] '
            f'{self.user_name or "system"} → '
            f'{self.model_name}#{self.object_id}'
        )

    @classmethod
    def log(cls, action, user=None, obj=None,
            old_data=None, new_data=None, changes=None,
            extra=None, note='', request=None, using=None):
        """
        Non-fatal audit log factory. Call from anywhere.
        `using` picks the database alias (default: the router's choice, i.e. 'default'); the
        SOFTECH gate writes through 'audit_log' so a caller's rollback cannot erase its row.

        Usage:
            AuditLog.log(
                'reservation_status_changed',
                user=staff_profile,
                obj=reservation,
                changes={'status': ['pending', 'available']},
                note='Auto-flagged after sync',
            )
        """
        try:
            entry = cls(
                action=action,
                note=note,
            )

            if user:
                entry.user      = user
                entry.user_name = user.full_name
                entry.user_role = user.role

            if obj:
                entry.model_name  = type(obj).__name__
                entry.object_id   = str(obj.pk)
                entry.object_repr = str(obj)[:200]

            if old_data:
                entry.old_data = old_data if isinstance(old_data, dict) else {'value': str(old_data)}
            if new_data:
                entry.new_data = new_data if isinstance(new_data, dict) else {'value': str(new_data)}
            if changes:
                entry.changes = changes
            if extra:
                entry.extra = extra

            if request:
                entry.ip_address = _get_ip(request)

            entry.save(using=using)
            return entry
        except Exception:
            # Never propagate audit failures
            return None


class AbuseFlag(models.Model):
    """
    Flags a suspicious activity pattern for a staff member.
    Populated by the anti-abuse detector (run periodically).
    """

    FLAG_TYPE_CHOICES = [
        ('frequent_cancellations', '⚠️ إلغاءات متكررة'),
        ('frequent_status_changes', '⚠️ تغييرات حالة متكررة'),
        ('frequent_edits',          '⚠️ تعديلات متكررة'),
        ('erp_mismatch',            '⚠️ عدم تطابق ERP'),
        ('after_hours_activity',    '⚠️ نشاط خارج أوقات العمل'),
        ('bulk_deletions',          '⚠️ حذف جماعي'),
        ('override_pattern',        '⚠️ تجاوزات متكررة'),
        ('payment_anomaly',         '⚠️ دفعة غير معتادة'),   # apps.payments.audit_service
    ]

    SEVERITY_CHOICES = [
        ('info',     'معلومة'),
        ('warning',  'تحذير'),
        ('critical', 'حرج'),
    ]

    STATUS_CHOICES = [
        ('open',        'مفتوح'),
        ('reviewed',    'تمت المراجعة'),
        ('dismissed',   'تم التجاهل'),
        ('escalated',   'تم التصعيد'),
    ]

    # ── Subject ───────────────────────────────────────────────────────────────
    staff = models.ForeignKey(
        'users.StaffProfile',
        on_delete=models.CASCADE,
        related_name='abuse_flags',
        verbose_name='الموظف',
    )

    # ── Flag details ──────────────────────────────────────────────────────────
    flag_type = models.CharField(
        max_length=30,
        choices=FLAG_TYPE_CHOICES,
        db_index=True,
        verbose_name='نوع المشكلة',
    )
    severity = models.CharField(
        max_length=10,
        choices=SEVERITY_CHOICES,
        default='warning',
        db_index=True,
        verbose_name='الخطورة',
    )
    status = models.CharField(
        max_length=12,
        choices=STATUS_CHOICES,
        default='open',
        db_index=True,
        verbose_name='الحالة',
    )

    # ── Evidence ──────────────────────────────────────────────────────────────
    description = models.TextField(verbose_name='الوصف')
    evidence = models.JSONField(
        null=True, blank=True,
        verbose_name='الأدلة',
        help_text='Supporting AuditLog IDs or counts',
    )
    count = models.PositiveIntegerField(
        default=0,
        verbose_name='عدد الأحداث',
    )
    window_hours = models.PositiveIntegerField(
        default=24,
        verbose_name='النافذة الزمنية (ساعة)',
    )

    # ── Review ────────────────────────────────────────────────────────────────
    reviewed_by = models.ForeignKey(
        'users.StaffProfile',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='reviewed_abuse_flags',
        verbose_name='راجع بواسطة',
    )
    review_note = models.TextField(blank=True, verbose_name='ملاحظة المراجعة')

    # ── Timestamps ────────────────────────────────────────────────────────────
    detected_at = models.DateTimeField(auto_now_add=True, db_index=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-detected_at']
        verbose_name = 'إشارة مشكلة'
        verbose_name_plural = 'إشارات المشاكل'
        indexes = [
            models.Index(fields=['staff', 'flag_type', 'detected_at']),
            models.Index(fields=['status', 'severity']),
        ]

    def __str__(self):
        return (
            f'[{self.get_severity_display()}] '
            f'{self.staff.full_name} — '
            f'{self.get_flag_type_display()}'
        )


# ── Helper ────────────────────────────────────────────────────────────────────

def _get_ip(request):
    """Extract client IP from Django request."""
    try:
        from core.client_ip import client_ip       # the real client, not a forged header (A-6)
        return client_ip(request)
    except Exception:
        return None


class ScreenView(models.Model):
    """P-57 usage telemetry: one row per screen a staff member opens.

    `route` is the route PATTERN (/transits/:id), never the raw URL — no ids, no
    query strings, no search text, no customer identifiers. `tab` is the page's
    useHelpTab value where it has tabs. Kept 12 months (apps.sync.maintenance).
    Staff are told in-app (post_usage_notice) that this is recorded and may be used
    in evaluation together with outcome measures — never on usage alone."""
    staff  = models.ForeignKey('users.StaffProfile', on_delete=models.CASCADE, related_name='screen_views')
    role   = models.CharField(max_length=20)
    branch = models.ForeignKey('branches.Branch', on_delete=models.SET_NULL, null=True, blank=True,
                               related_name='+')
    route  = models.CharField(max_length=200, db_index=True)
    tab    = models.CharField(max_length=60, blank=True)
    at     = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-at']
        indexes = [models.Index(fields=['staff', '-at'])]
        verbose_name = 'فتح شاشة'
        verbose_name_plural = 'استخدام الشاشات'

    def __str__(self):
        return f'{self.staff_id} {self.route} {self.at:%Y-%m-%d %H:%M}'
