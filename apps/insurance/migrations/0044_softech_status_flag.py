# FRD-16 (audit 2026-12-16, fix round 1): keep non-open receipts, flag them.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('insurance', '0043_payable_adjusted'),
    ]

    operations = [
        migrations.AddField(
            model_name='insuranceclaimprescription',
            name='softech_status',
            field=models.CharField(blank=True, db_default='', default='', max_length=4,
                                   verbose_name='حالة الفاتورة فى سوفتك'),
        ),
        migrations.AddField(
            model_name='motalbacache',
            name='softech_status',
            field=models.CharField(blank=True, db_default='', default='', max_length=4,
                                   verbose_name='حالة الفاتورة فى سوفتك'),
        ),
    ]
