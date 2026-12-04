"""Seed the BI line catalogue (IS lines, BS lines, drivers). Arabic IS labels follow
apps/finance/gl/statements.LABELS (copied, so the migration stays stable if LABELS changes)."""
from django.db import migrations

# (code, kind, label_ar, label_en, is_total, bs_side)
LINES = [
    ('net_sales', 'is', 'صافى المبيعات', 'Net sales', False, ''),
    ('cost_of_sales', 'is', 'تكلفة المبيعات', 'Cost of sales', False, ''),
    ('gross_profit', 'is', 'مجمل الربح', 'Gross profit', True, ''),
    ('other_revenue', 'is', 'ايرادات', 'Other revenue', False, ''),
    ('interest_income', 'is', 'فوائد', 'Interest income', False, ''),
    ('capital_gains', 'is', 'ارباح راسمالية بيع اصول', 'Capital gains', False, ''),
    ('general_expenses', 'is', 'المصاريف العمومية', 'General expenses', False, ''),
    ('selling_expenses', 'is', 'مصاريف البيع والتوزيع', 'Selling & distribution expenses', False, ''),
    ('depreciation', 'is', 'الاهلاكات', 'Depreciation', False, ''),
    ('operating_expenses', 'is', 'مصاريف التشغيل', 'Operating expenses', True, ''),
    ('financing_expenses', 'is', 'المصاريف التمويلية', 'Financing expenses', False, ''),
    ('income_tax', 'is', 'ضريبة دخل', 'Income tax', False, ''),
    ('net_profit', 'is', 'صافى الارباح', 'Net profit', True, ''),
    ('cash', 'bs', 'النقدية', 'Cash', False, 'asset'),
    ('inventory', 'bs', 'المخزون', 'Inventory', False, 'asset'),
    ('receivables', 'bs', 'العملاء والمدينون', 'Receivables', False, 'asset'),
    ('other_current_assets', 'bs', 'أصول متداولة أخرى', 'Other current assets', False, 'asset'),
    ('fixed_assets_net', 'bs', 'صافى الأصول الثابتة', 'Fixed assets, net', False, 'asset'),
    ('other_assets', 'bs', 'أصول أخرى', 'Other assets', False, 'asset'),
    ('payables', 'bs', 'الموردون والدائنون', 'Payables', False, 'liability'),
    ('short_term_debt', 'bs', 'قروض قصيرة الأجل', 'Short-term debt', False, 'liability'),
    ('long_term_debt', 'bs', 'قروض طويلة الأجل', 'Long-term debt', False, 'liability'),
    ('other_liabilities', 'bs', 'التزامات أخرى', 'Other liabilities', False, 'liability'),
    ('equity', 'bs', 'حقوق الملكية', 'Equity', False, 'equity'),
    ('branch_count', 'driver', 'عدد الفروع', 'Branch count', False, ''),
    ('sales_per_branch_month', 'driver', 'مبيعات الفرع في الشهر', 'Sales per branch per month', False, ''),
]


def seed(apps, schema_editor):
    BiLine = apps.get_model('bi', 'BiLine')
    for i, (code, kind, ar, en, total, side) in enumerate(LINES, start=1):
        BiLine.objects.update_or_create(code=code, defaults=dict(
            kind=kind, label_ar=ar, label_en=en, order=i * 10, is_total=total, bs_side=side))


class Migration(migrations.Migration):
    dependencies = [('bi', '0002_actuals_models')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
