import json

from django.db import migrations, models


def fill_from_queue(apps, schema_editor):
    """자동글 대기열에 남은 검색어(news_context의 search_keyword)를 그 글의 겨냥 검색어로 옮긴다."""
    Queue = apps.get_model("core", "AIAutoKeywordQueue")
    Post = apps.get_model("core", "Post")
    for post_id, context in Queue.objects.filter(generated_post__isnull=False).values_list("generated_post_id", "news_context"):
        try:
            keyword = str((json.loads(context or "{}") or {}).get("search_keyword") or "").strip()
        except (TypeError, ValueError, AttributeError):
            keyword = ""
        if keyword:
            Post.objects.filter(pk=post_id, target_keyword="").update(target_keyword=keyword[:100])


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0044_auto_writer_more_intervals"),
    ]

    operations = [
        migrations.AddField(
            model_name="post",
            name="target_keyword",
            field=models.CharField(blank=True, db_index=True, default="", max_length=100, verbose_name="겨냥 검색어"),
        ),
        migrations.RunPython(fill_from_queue, migrations.RunPython.noop),
    ]
