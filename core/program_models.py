"""웹 프로그램(CUT, DRAWING)의 이용자와 CUT 편집 내용."""

from django.conf import settings
from django.db import models


class ProgramMember(models.Model):
    """누가 어떤 웹 프로그램을 언제부터 썼는지. 무료 기간과 구독을 셀 때 쓴다(core/program_access.py)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="program_members")
    program = models.CharField("프로그램", max_length=20)
    started = models.DateTimeField("처음 쓴 때")
    seen = models.DateTimeField("마지막으로 쓴 때")
    paid_until = models.DateTimeField("구독이 끝나는 때", null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "program"], name="program_member_once")]
        verbose_name = "프로그램 이용자"
        verbose_name_plural = "프로그램 이용자"

    def __str__(self):
        return f"{self.program}: {self.user}"


class CutFilm(models.Model):
    """ABCHICKEND CUT에서 편집한 내용(자른 자리, 글자, 효과). 영상·사진·소리 파일은 서버에 오지 않는다."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="cut_films")
    key = models.CharField("프로젝트 번호", max_length=36)
    name = models.CharField("이름", max_length=80, blank=True)
    seconds = models.FloatField("길이(초)", default=0)
    rev = models.PositiveIntegerField("고친 횟수", default=1)
    data = models.BinaryField("편집 내용(zlib으로 줄인 JSON)")
    size = models.PositiveIntegerField("저장 크기", default=0)
    created = models.DateTimeField(auto_now_add=True)
    changed = models.DateTimeField()

    class Meta:
        ordering = ["-changed", "-id"]
        constraints = [models.UniqueConstraint(fields=["owner", "key"], name="cut_film_once")]
        verbose_name = "CUT 편집 내용"
        verbose_name_plural = "CUT 편집 내용"

    def __str__(self):
        return self.name or self.key


class AppTicket(models.Model):
    """맥·윈도우·휴대폰 프로그램이 로그인할 때 한 번만 쓰는 표(core/cut_app_views.py).

    브라우저에서 로그인한 사람에게 주고, 프로그램이 몇 분 안에 로그인으로 바꾼다.
    표 자체는 적지 않고 SHA-256 값만 적는다. 쓰거나 때가 지나면 지운다.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="app_tickets")
    program = models.CharField("프로그램", max_length=20)
    device = models.CharField("기기", max_length=20)
    code = models.CharField("표의 SHA-256", max_length=64, unique=True)
    challenge = models.CharField("프로그램이 낸 문제", max_length=43)
    made = models.DateTimeField("만든 때")

    class Meta:
        verbose_name = "프로그램 로그인 표"
        verbose_name_plural = "프로그램 로그인 표"

    def __str__(self):
        return f"{self.program}/{self.device}: {self.user}"
