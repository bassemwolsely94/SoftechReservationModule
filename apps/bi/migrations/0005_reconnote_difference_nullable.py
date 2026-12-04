from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [('bi', '0004_reference_plan')]

    operations = [
        migrations.AlterField(
            model_name='reconnote',
            name='difference_at_note',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=18, null=True),
        ),
    ]
