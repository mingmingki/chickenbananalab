from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies=[("core","0053_business_flow")]
    operations=[
        migrations.CreateModel(name="BusinessAsset",fields=[
            ("id",models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("name",models.CharField(max_length=160)),
            ("rights",models.CharField(choices=[("owned","직접 제작·촬영"),("licensed","사용 허가 확인"),("ai","AI 생성 설명 이미지")],max_length=12)),
            ("category",models.CharField(default="기타",max_length=30)),
            ("source",models.CharField(blank=True,max_length=700)),
            ("sha256",models.CharField(max_length=64,unique=True)),
            ("width",models.PositiveIntegerField()),
            ("height",models.PositiveIntegerField()),
            ("size_bytes",models.PositiveIntegerField()),
            ("data",models.BinaryField(editable=False)),
            ("created_at",models.DateTimeField(auto_now_add=True)),
        ],options={"ordering":["-created_at","-pk"]}),
        migrations.CreateModel(name="BusinessLearningDay",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("day",models.DateField(unique=True)),
            ("observations",models.JSONField(default=dict)),
            ("updated_at",models.DateTimeField(auto_now=True)),
        ],options={"ordering":["-day"]}),
    ]
