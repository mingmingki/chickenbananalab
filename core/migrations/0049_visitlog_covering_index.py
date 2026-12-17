from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0048_trade_revenue_snapshot")]

    operations = [
        migrations.AddIndex(
            model_name="visitlog",
            index=models.Index(fields=["created_at", "is_bot", "visitor_key"], name="visit_time_bot_visitor_idx"),
        ),
    ]
