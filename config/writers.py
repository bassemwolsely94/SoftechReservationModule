"""
config/writers.py

P-54 (docs/product-review/06_SPEC_P-54): ONE instance writes to SOFTECH.

    writer_allowed('ISR_WRITER_ENABLED')  →  settings.WRITER_INSTANCE and settings.ISR_WRITER_ENABLED

Every SOFTECH writer gate reads its feature flag through writer_allowed() — never
directly — so the office development copy (WRITER_INSTANCE=False) can carry the
same .env flags as production and still never write (Rule 3: no double posting).
The driver-level kill-switch SOFTECH_READ_ONLY (config/sybase.py) stays the second,
independent lock.

run_startup_checks() runs in the web process (asgi / wsgi / runserver) and in
run_scheduler; it refuses to start on a duplicated .env key (python-decouple
silently keeps the last value) or on WRITER_INSTANCE + SOFTECH_READ_ONLY together,
and logs the instance role and the writer flags that are ON.
"""
import logging
import re
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

logger = logging.getLogger('elrezeiky.writers')

# flag → what it protects (shown on /sync and in the signed-off switch table)
WRITER_FLAGS = {
    'TAX_ETA_SUBMIT_ENABLED':              {'protects': 'إرسال الفواتير الضريبية إلى مصلحة الضرائب'},
    'TAX_ERECEIPT_SUBMIT_ENABLED':         {'protects': 'إرسال الإيصالات الإلكترونية إلى مصلحة الضرائب'},
    'TAX_ETA_CODING_ENABLED':              {'protects': 'طلب أكواد الأصناف EGS من مصلحة الضرائب'},
    'TAX_ETA_PRODUCTION_ALLOWED':          {'protects': 'أي إرسال لمنظومة المصلحة الفعلية (غير التجريبية)'},
    'TAX_EGS_SHEET_AGENT_WRITE_ENABLED':   {'protects': 'استبدال ملف أكواد المحصّل على جهاز الختم (D:\\invoicer_mini)'},
    'TAX_ETA_CODING_PRODUCTION_ENABLED':   {'protects': 'طلب أكواد الأصناف من منظومة المصلحة الفعلية (الإنتاج)'},
    'TAX_ETA_CODING_PRODUCTION_BATCH_OK':  {'protects': 'إرسال أكثر من طلب كود للمنظومة الفعلية قبل اعتماد أول طلب'},
    'ISR_WRITER_ENABLED':                  {'protects': 'طلبات التوريد ISR (stockisrm / stockisr)'},
    'TRANSFER_125_WRITER_ENABLED':         {'protects': 'إذن صرف لفرع — تحويل مباشر (stktransm / stktrans doc 125)'},
    'SALES_RATE_WRITER_ENABLED':           {'protects': 'معدل البيع stkbal.monthlyqty'},
    'COVERAGE_WRITER_ENABLED':             {'protects': 'التغطية stkbal.maxnowqtymonths'},
    'COVERAGE_WRITE_MAXQTY':               {'protects': 'الحد الأقصى stkbal.maxnowqty'},
    'COVERAGE_AUTO_TOPUP_ENABLED':         {'protects': 'تحديث التغطية التلقائي بعد كل تشغيل للمحرك'},
    'DEMAND_ENGINE_SCHEDULE_ENABLED':      {'protects': 'تشغيل محرك الطلب المجدول'},
    'INVOICE_WRITER_ENABLED':              {'protects': 'ترحيل فواتير الشراء والكوبونات (stktransm / stktrans)'},
    'INVOICE_SUPPLIER_ITEM_WRITE_ENABLED': {'protects': 'أكواد الموردين itemssuppliers'},
    'PURCHASE_ITEMSSUPPLIERS_FILL_ENABLED': {'protects': 'إكمال أسعار ربط الصنف بالمورد الفارغة عند الشراء (itemssuppliers)'},
    'PURCHASE_FIXED_LITERALS_ENABLED':     {'protects': 'تقريب أرقام فاتورة الشراء والمرتجع لعدد خانات عمود SOFTECH (stktransm / stktrans)'},
    'PURCHASE_STRICT_BATCH_ERROR_ENABLED': {'protects': 'إلغاء فاتورة الشراء أو المرتجع كلها عند أي خطأ في أي جملة (stktransm / stktrans)'},
    'SHORTAGE_SOFTECH_WRITE_ENABLED':      {'protects': 'علامات النواقص في items'},
    'AP_RECONCILE_WRITER_ENABLED':         {'protects': 'سداد الموردين (chequestrans / docvaluepay)'},
    'POS_OFFERS_EXECUTION_ENABLED':        {'protects': 'تنفيذ العروض على الطلبات'},
    'POS_OFFERS_POSDISCP_WRITE_ENABLED':   {'protects': 'خصم العروض posdiscp'},
    'POS_OFFERS_PROMO_WRITE_ENABLED':      {'protects': 'عروض الترويج في SOFTECH'},
    'CUSTOMER_BRANCH_COPY_WRITE_ENABLED':  {'protects': 'نسخ حالة العميل من الرئيسي للفروع'},
    'POINTS_REMOVAL_WRITE_ENABLED':        {'protects': 'استبعاد عميل من النقاط وتصفير رصيده'},
    'POS_WRITER_ENABLED':                  {'protects': 'نقطة البيع غير المباشرة (طلبات البيع)'},
    'POS_CANCEL_WRITE_ENABLED':            {'protects': 'سجل المبيعات غير المخزنة pos_cancel'},
    'POS_NOWQTYOUT_SYNC_ENABLED':          {'protects': 'حجز الرصيد المعلّق stkbal.nowqtyout لطلبات نقطة البيع'},
    'POS_SLICE_REFOOT_ENABLED':            {'protects': 'تقريب آخر شريحة باتش ليساوي مجموع السطر (stktrans5)'},
    'POS_RETURN_LOOSE_UNITS_ENABLED':      {'protects': 'إعادة حساب الوحدات (pharmacydiscp) في المرتجع الجزئى'},
    'POS_REQUIRE_CUST_BRANCH_ENABLED':     {'protects': 'رفض إرسال بيع الحساب/الآجل بدون كود حساب العميل'},
    'POS_PENDING_STOCK_SUBTRACT_ENABLED':  {'protects': 'طرح كميات الأوامر المعلّقة من الرصيد المتاح والتشغيلات'},
    'PRICING_SOFTECH_WRITE_ENABLED':       {'protects': 'أسعار وخصومات وتصنيف الأصناف'},
    'REPLICATION_REPAIR_ENABLED':          {'protects': 'إعادة دفع الأصناف للفروع'},
    'LOYALTY_SOFTECH_WRITE_ENABLED':       {'protects': 'نقاط الشراء اليدوية picpoints'},
    'PERSONAL_COMMENT_WRITE_ENABLED':      {'protects': 'ملاحظات المستندات والشيكات'},
    'PRICING_PRICE_3DP_ENABLED':           {'protects': 'تقريب سعر العبوة وسعر الوحدة إلى 3 أرقام عشرية عند كتابة السعر'},
    'PRICING_TIER_NATIVE_FORMAT_ENABLED':  {'protects': 'كود الفئة الجديدة بأصفار بادئة والاسم العربي بترميز SOFTECH'},
    'OFFERS_ITEMBLOCK_ENABLED':            {'protects': 'أصناف التحفيز الإضافية لعروض الهدية (specialoffersitems.itemblock)'},
    'OFFERS_PROMO_DATETIME_ENABLED':       {'protects': 'وقت بداية العرض الفعلي ونهايته 23:59:59 في specialoffers'},
    'OFFERS_POSDISCP_REVERT_ENABLED':      {'protects': 'إرجاع posdiscp للقيمة السابقة المحفوظة عند إنهاء العرض'},
    'LOYALTY_PICPOINTS_NATIVE_ROW_ENABLED': {'protects': 'سطر picpoints بفرع 100 ومستند 0 ووقت السيرفر (getdate)'},
    'REPLACEMENT_POSTING_ENABLED':         {'protects': 'مستندات بدل الروشتة'},
    'INSURANCE_SOFTECH_WRITE_ENABLED':     {'protects': 'إعادة تسعير مطالبات التأمين'},
    'INSURANCE_SOFTECH_LINE_EDIT_ENABLED': {'protects': 'تعديل بنود إيصالات التأمين (استبدال/حذف/إضافة صنف)'},
    'INSURANCE_PARTY_BALANCE_SYNC_ENABLED': {'protects': 'رصيد جهة التأمين personsdata.persondebit عند تعديل صافى إيصال (الرئيسي)'},
    'INSURANCE_COST_REFOOT_ENABLED':       {'protects': 'إجمالى تكلفة إيصال التأمين stktransm.docvalue2 عند استبدال صنف'},
    'CUSTOMER_MERGE_WRITE_ENABLED':        {'protects': 'دمج أكواد العملاء المكررة'},
    'RPA_SOFTECH_ENTRY_ENABLED':           {'protects': 'روبوت إدخال SOFTECH (إذن صرف، جرد، مشتريات، مرتجع)'},
    'RPA_SUPPLIER_PORTAL_ENABLED':         {'protects': 'روبوت مواقع الموردين (طلبيات ومرتجع صلاحية)'},
}

# Scheduled jobs that call a writer service: not registered on a non-writer instance.
WRITER_JOBS = ('pos_orders_flush', 'pos_cancel_write', 'coverage_topup', 'demand_engine_scheduled')


def writer_instance() -> bool:
    return bool(getattr(settings, 'WRITER_INSTANCE', False))


def writer_allowed(flag: str) -> bool:
    """True only on the writer instance AND with the feature flag on."""
    if flag not in WRITER_FLAGS:
        raise KeyError(f'{flag} is not a registered SOFTECH writer flag (config/writers.py)')
    return writer_instance() and bool(getattr(settings, flag, False))


def flags_on():
    return [f for f in WRITER_FLAGS if getattr(settings, f, False)]


_ENV_LINE = re.compile(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=')


def duplicate_env_keys(path):
    """[(key, first_line, repeat_line), …] for every key set more than once."""
    seen, dups = {}, []
    try:
        lines = Path(path).read_text(encoding='utf-8-sig').splitlines()
    except OSError:
        return []
    for n, line in enumerate(lines, 1):
        if line.lstrip().startswith('#'):
            continue
        m = _ENV_LINE.match(line)
        if not m:
            continue
        key = m.group(1)
        if key in seen:
            dups.append((key, seen[key], n))
        else:
            seen[key] = n
    return dups


def default_env_path():
    return Path(settings.BASE_DIR) / '.env'


def _zone_policy_startup_check():
    """N3 (I5): enforce on an unsafe setup (access.E003 / E004) is not served as enforce — it runs as
    log, and the ERROR line is written now, at start-up, as well as while serving."""
    try:
        from apps.access.policy_middleware import _mode, enforce_problem
        mode = str(getattr(settings, 'NETWORK_POLICY_ENFORCEMENT', 'log') or 'log').lower()
        if mode == 'enforce' and enforce_problem():
            _mode()                  # writes the ERROR line
        else:
            logger.info('[access] zone policy mode: %s', _mode())
    except Exception:
        logger.error('[access] zone policy start-up check failed', exc_info=True)


def run_startup_checks(env_path=None):
    import sys
    if env_path is None and len(sys.argv) > 1 and sys.argv[1] == 'test':
        return   # the test runner imports config.asgi; the developer's .env is not under test
    path = env_path or default_env_path()
    dups = duplicate_env_keys(path)
    if dups:
        listed = '; '.join(f'{k} (lines {a} and {b})' for k, a, b in dups)
        raise ImproperlyConfigured(
            f'{path}: duplicated key(s) — {listed}. Only the last value would be used, silently. '
            f'Remove the duplicates, then start again.')
    if writer_instance() and getattr(settings, 'SOFTECH_READ_ONLY', False):
        raise ImproperlyConfigured(
            'WRITER_INSTANCE=True together with SOFTECH_READ_ONLY=True is contradictory: the writer '
            'instance could not write. Set one of them to False.')
    _zone_policy_startup_check()
    on = flags_on()
    logger.info('[writers] WRITER_INSTANCE=%s SOFTECH_READ_ONLY=%s — %s',
                writer_instance(), bool(getattr(settings, 'SOFTECH_READ_ONLY', False)),
                (f'writer flags ON: {", ".join(on)}' if on else 'no writer flags ON')
                + ('' if writer_instance() else ' (not the writer instance — none of them can write)'))
