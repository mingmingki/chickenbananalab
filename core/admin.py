from django.contrib import admin, messages
from django.utils import timezone

from .models import AIAutoKeywordQueue, Post, CalendarEvent


class AutoWrittenPostFilter(admin.SimpleListFilter):
    """시간별 AI 자동글(키워드 대기열이 만든 글)만 골라 본다."""

    title = "AI 자동 생성"
    parameter_name = "auto_written"

    def lookups(self, request, model_admin):
        return (
            ("yes", "자동 생성 글"),
            ("no", "직접 작성 글"),
        )

    def queryset(self, request, queryset):
        # 조인 대신 하위 쿼리로 골라야 같은 글이 겹치지 않고, 일괄 작업(update)도 된다.
        auto_post_ids = AIAutoKeywordQueue.objects.filter(
            generated_post__isnull=False
        ).values("generated_post")
        if self.value() == "yes":
            return queryset.filter(pk__in=auto_post_ids)
        if self.value() == "no":
            return queryset.exclude(pk__in=auto_post_ids)
        return queryset


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "is_published", "ai_review_passed", "created_at", "updated_at")
    list_filter = ("is_published", AutoWrittenPostFilter, "ai_review_passed", "category", "created_at")
    search_fields = ("title", "content")
    show_facets = admin.ShowFacets.ALWAYS
    actions = ("unpublish_posts", "publish_posts")

    @admin.action(description="선택한 글 비공개로 전환")
    def unpublish_posts(self, request, queryset):
        count = queryset.filter(is_published=True).update(
            is_published=False, updated_at=timezone.now()
        )
        self.message_user(request, f"{count}개 글을 비공개로 바꿨습니다.")

    @admin.action(description="선택한 글 공개로 전환 (검토 미통과 AI 글은 다시 검토 후)")
    def publish_posts(self, request, queryset):
        from .auto_post_quality import review_saved_post

        drafts = queryset.filter(is_published=False)
        blocked = []
        # 검토를 통과한 글은 다시 검토하지 않는다. 미통과 글만 지금 내용으로 다시 본다.
        for post in drafts.filter(ai_review_passed=False):
            passed, note = review_saved_post(post)
            if not passed:
                blocked.append(f"{post.title} ({note})")
        count = drafts.exclude(ai_review_passed=False).update(
            is_published=True, updated_at=timezone.now()
        )
        self.message_user(request, f"{count}개 글을 공개로 바꿨습니다.")
        if blocked:
            self.message_user(
                request,
                f"품질 검토를 통과하지 못한 AI 글 {len(blocked)}개는 공개하지 않았습니다: " + " / ".join(blocked),
                level=messages.WARNING,
            )

@admin.register(CalendarEvent)
class CalendarEventAdmin(admin.ModelAdmin):
    list_display = ("event_date", "end_date", "title", "category", "start_time", "is_public", "is_important")
    list_filter = ("is_public", "is_important", "category", "event_date")
    search_fields = ("title", "description", "category")
    ordering = ("event_date", "start_time", "id")


from .models import CommunityQuestion

@admin.register(CommunityQuestion)
class CommunityQuestionAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "author_name", "author", "is_public", "created_at", "answered_at")
    list_editable = ("is_public",)
    list_filter = ("is_public", "category", "created_at")
    list_select_related = ("author",)
    search_fields = ("title", "body", "answer", "author_name", "contact")
    readonly_fields = ("author", "created_at", "answered_at")
    fieldsets = (
        ("문의 내용", {
            "fields": ("category", "title", "body", "author_name", "author", "contact", "is_public")
        }),
        ("답변", {
            "fields": ("answer", "created_at", "answered_at")
        }),
    )


from .models import ProgramDownload


@admin.register(ProgramDownload)
class ProgramDownloadAdmin(admin.ModelAdmin):
    list_display = ("order", "name", "mac_is_public", "windows_is_public", "updated_at")
    list_editable = ("mac_is_public", "windows_is_public")
    search_fields = ("name", "description", "slug")
    list_filter = ("mac_is_public", "windows_is_public")
    ordering = ("order", "id")

from .models import GeminiUsageLog


@admin.register(GeminiUsageLog)
class GeminiUsageLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "feature", "model", "prompt_tokens", "output_tokens", "total_tokens", "image_inputs", "is_success")
    list_filter = ("feature", "model", "is_success", "created_at")
    search_fields = ("model", "callsite", "error_type", "error_message")
    readonly_fields = [field.name for field in GeminiUsageLog._meta.fields]
    ordering = ("-created_at", "-id")

    def has_add_permission(self, request):
        return False


from .models import JobInterviewAttempt


@admin.register(JobInterviewAttempt)
class JobInterviewAttemptAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user", "field", "career", "mode", "transcribe_count", "analyze_count", "used_at")
    list_filter = ("field", "career", "mode", "created_at")
    search_fields = ("user__username",)
    readonly_fields = [field.name for field in JobInterviewAttempt._meta.fields]

    def has_add_permission(self, request):
        return False


# CBL_AI_FALLBACK_TOPIC_POOL_V1_ADMIN_START
from .models import AIFallbackTopic


class OwnerNoteFilter(admin.SimpleListFilter):
    """운영자 메모를 아직 안 적은 승인 글감을 찾는다."""

    title = "운영자 메모"
    parameter_name = "owner_note"

    def lookups(self, request, model_admin):
        return (("yes", "메모 있음"), ("no", "메모 없음"))

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.exclude(owner_note="")
        if self.value() == "no":
            return queryset.filter(owner_note="")
        return queryset


@admin.register(AIFallbackTopic)
class AIFallbackTopicAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "category",
        "status",
        "content_format",
        "difficulty",
        "recommendation_count",
        "last_recommended_at",
        "created_at",
    )
    list_filter = (
        OwnerNoteFilter,
        "category",
        "status",
        "content_format",
        "difficulty",
        "created_at",
    )
    search_fields = ("title", "note", "owner_note", "source_model")
    readonly_fields = (
        "normalized_title",
        "source_model",
        "recommendation_count",
        "last_recommended_at",
        "created_at",
        "updated_at",
    )
    ordering = ("-created_at", "-id")
# CBL_AI_FALLBACK_TOPIC_POOL_V1_ADMIN_END


from .program_models import CutFilm, ProgramMember


@admin.register(ProgramMember)
class ProgramMemberAdmin(admin.ModelAdmin):
    list_display = ("program", "user", "started", "seen", "paid_until")
    list_filter = ("program", "started")
    search_fields = ("user__username", "user__email")
    raw_id_fields = ("user",)


@admin.register(CutFilm)
class CutFilmAdmin(admin.ModelAdmin):
    """편집 내용 자체는 회원의 것이라 보여 주지 않고, 얼마나 쓰는지만 본다."""

    list_display = ("owner", "seconds", "size", "rev", "created", "changed")
    list_filter = ("changed",)
    search_fields = ("owner__username",)
    fields = readonly_fields = ("owner", "seconds", "size", "rev", "created", "changed")

    def has_add_permission(self, request):
        return False
