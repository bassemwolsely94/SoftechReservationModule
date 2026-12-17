from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('forecasting', '0015_kpi_rollup_and_forecast_crew'),
    ]

    operations = [
        migrations.AddField(
            model_name='kpiactualrollup',
            name='data_through',
            field=models.DateField(blank=True, null=True, verbose_name='البيانات حتى'),
        ),
    ]
