from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0047_business_center_jobs")]
    operations=[
        migrations.CreateModel(name="TradeRevenueSnapshot",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("observed_at",models.DateTimeField(unique=True)),
            ("received_at",models.DateTimeField(auto_now_add=True)),
            ("payload",models.JSONField()),
            ("digest",models.CharField(max_length=64)),
        ],options={"ordering":["-observed_at"]}),
    ]
