"""무료 건설 계산기 페이지, 문의하기 양식, 센터의 도구·문의 화면."""
import json
import re

from django import forms
from django.contrib import messages
from django.core import signing
from django.http import Http404, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_http_methods, require_POST, require_safe

from . import calculators as calc
from . import worksite_nav
from .business_flow import LINK_BOTS
from .business_flow_views import owner_only
from .calc_models import LEAD_STATES, LEAD_TOPICS, BusinessLead
from .middleware import get_client_ip, is_internal_user
from .site_language import language_from_request

STARTED_SALT = "cbl-contact-started"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def site_lang(request):
    return getattr(request, "site_lang", None) or language_from_request(request)


def counted(request):
    """사람의 클릭만 센다(봇·사장님·운영진 제외)."""
    agent = request.META.get("HTTP_USER_AGENT", "")
    return bool(agent) and not LINK_BOTS.search(agent) and not is_internal_user(getattr(request, "user", None))


@require_safe
def calc_hub(request):
    lang = site_lang(request)
    return render(request, "core/calc_hub.html", {"t": calc.UI[lang], "tools": calc.all_tools(lang),
                                                  "sw": worksite_nav.switch("calc", "", lang)})


@ensure_csrf_cookie
@require_safe
def calc_tool(request, slug):
    tool = calc.BY_SLUG.get(slug)
    if tool is None:
        raise Http404
    lang = site_lang(request)
    t = calc.UI[lang]
    others = [item for item in calc.all_tools(lang) if item["slug"] != slug]
    return render(request, "core/calc_tool.html", {
        "t": t, "tool": calc.tool_view(tool, lang), "others": others, "lang": lang,
        "sw": worksite_nav.switch("calc", slug, lang),
        "guide": f"core/partials/calc_guide_{tool.get('guide', slug)}.html",
        "calc_data": {"slug": slug, "t": t, **calc.page_data(lang),
                      "event_url": reverse("calc_event"), "locale": "en-US" if lang == "en" else "ko-KR"},
    })


@require_POST
def calc_event(request):
    """계산기에서 처음 숫자를 바꿨을 때 한 번 보내는 기록."""
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"ok": False}, status=400)
    tool = payload.get("tool") if isinstance(payload, dict) else None
    if tool not in calc.BY_SLUG:
        return JsonResponse({"ok": False}, status=400)
    ok = counted(request) and calc.record(tool, "uses")
    return JsonResponse({"ok": bool(ok)})


@never_cache
@require_safe
def calc_go(request, slug, target):
    """계산기 아래 버튼. 누른 횟수를 세고 수량산출 소개나 문의 양식으로 보낸다."""
    if slug not in calc.BY_SLUG or target not in ("quantity", "contact"):
        raise Http404
    if request.method == "GET" and counted(request):
        try:
            calc.record(slug, "quantity_clicks" if target == "quantity" else "contact_clicks")
        except Exception:
            pass
    if target == "quantity":
        url = reverse("quantity_main")
    else:
        url = f"{reverse('contact')}?topic=automation&from=calc-{slug}#ask"
    response = HttpResponseRedirect(url)
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


@require_safe
def post_tool_go(request, key):
    """글 아래 도구 상자(core/post_tools.py). 사람의 클릭을 세고 도구·앱으로 보낸다."""
    from . import post_tools
    from .models import Post

    found = post_tools.item_for(key)
    if not found:
        raise Http404
    if request.method == "GET" and counted(request):
        try:
            post_id = int(request.GET.get("from") or 0)
        except (TypeError, ValueError):
            post_id = 0
        if post_id and not Post.objects.filter(pk=post_id, is_published=True).exists():
            post_id = 0
        try:
            post_tools.record_click(key, post_id or None)
        except Exception:
            pass
    try:
        post_id = int(request.GET.get("from") or 0)
    except (TypeError, ValueError):
        post_id = 0
    response = HttpResponseRedirect(post_tools.destination(key, post_id if post_id > 0 else None) or found["url"])
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


# ---------------------------------------------------------------------------
# 문의하기

class LeadForm(forms.Form):
    topic = forms.ChoiceField(choices=LEAD_TOPICS)
    name = forms.CharField(max_length=60)
    contact = forms.CharField(max_length=120)
    message = forms.CharField(min_length=10, max_length=3000, widget=forms.Textarea)
    agree = forms.BooleanField()
    source = forms.CharField(max_length=60, required=False)
    started = forms.CharField(max_length=200, required=False)
    website = forms.CharField(max_length=200, required=False)  # 사람에게는 보이지 않는 칸

    def clean_contact(self):
        value = " ".join(self.cleaned_data["contact"].split())
        digits = re.sub(r"\D", "", value)
        if not (EMAIL_RE.match(value) or 8 <= len(digits) <= 15):
            raise forms.ValidationError("연락받을 이메일이나 전화번호를 적어 주세요.")
        return value

    def clean_name(self):
        return " ".join(self.cleaned_data["name"].split())

    def clean_message(self):
        return self.cleaned_data["message"].strip()


ERROR_TEXT = {
    "topic": "문의 분야를 골라 주세요.",
    "name": "이름 또는 회사명을 적어 주세요.",
    "contact": "연락받을 이메일이나 전화번호를 적어 주세요.",
    "message": "문의 내용을 10자 이상 적어 주세요.",
    "agree": "개인정보 수집·이용에 동의해 주세요.",
}


BUSY_TEXT = "문의가 많이 몰렸어요. 잠시 뒤에 다시 보내거나 이메일로 보내 주세요."


def filled_too_fast(started):
    try:
        value = signing.loads(started, salt=STARTED_SALT, max_age=60 * 60 * 24)
    except signing.BadSignature:
        return True
    return timezone.now().timestamp() - float(value) < calc.MIN_FILL_SECONDS


def render_contact(request, form=None, error=""):
    topic = request.GET.get("topic", "")
    initial = {
        "topic": topic if topic in dict(LEAD_TOPICS) else "automation",
        "source": calc.clean_source(request.GET.get("from", "")),
    }
    form = form or LeadForm(initial=initial)
    lang = site_lang(request)
    return render(request, "core/contact.html", {
        "form": form, "sent": request.GET.get("sent") == "1", "error": error,
        "topics": [(key, calc.LEAD_TEXT[lang][key]) for key, _ in LEAD_TOPICS],
        "started": signing.dumps(str(timezone.now().timestamp()), salt=STARTED_SALT),
    }, status=400 if error else 200)


@require_http_methods(["GET", "HEAD", "POST"])
def contact(request):
    if request.method != "POST":
        return render_contact(request)
    form = LeadForm(request.POST)
    done = redirect(f"{reverse('contact')}?sent=1#ask")
    # 숨은 칸을 채웠거나 3초 안에 보낸 것은 사람이 아니다. 받은 것처럼 보이고 저장하지 않는다.
    if request.POST.get("website") or filled_too_fast(request.POST.get("started", "")):
        return done
    if not form.is_valid():
        field = next(iter(form.errors))
        return render_contact(request, form, ERROR_TEXT.get(field, "입력한 내용을 다시 확인해 주세요."))
    digest = calc.ip_hash(get_client_ip(request))
    if calc.lead_blocked(digest):
        return render_contact(request, form, BUSY_TEXT)
    data = form.cleaned_data
    lead = BusinessLead.objects.create(
        topic=data["topic"], name=data["name"], contact=data["contact"], message=data["message"],
        source=calc.clean_source(data.get("source")) or "contact", ip_hash=digest,
        state="spam" if calc.looks_like_spam(data["message"]) else "new",
    )
    calc.purge_old_leads()
    if lead.state == "new":
        calc.notify_lead(lead)
    return done


# ---------------------------------------------------------------------------
# 센터: 도구·문의

@owner_only
@require_GET
def tools_page(request):
    from .worksite_views import download_stats

    state = request.GET.get("state", "new")
    if state not in dict(LEAD_STATES):
        state = "new"
    counts = calc.lead_counts()
    return render(request, "core/business_tools.html", {
        "tab": "tools", "stats": calc.tool_stats(), "form_stats": download_stats(), "state": state, "states": LEAD_STATES,
        "tabs": [(key, label, counts[key]) for key, label in LEAD_STATES],
        "buttons": list(calc.LEAD_BUTTONS.items()),
        "leads": [setattr(lead, "source_label", calc.source_label(lead.source)) or lead
                  for lead in BusinessLead.objects.filter(state=state)[:100]],
    })


@owner_only
@require_POST
def lead_action(request, pk):
    lead = get_object_or_404(BusinessLead, pk=pk)
    state = request.POST.get("state", "")
    back = request.POST.get("back", "new")
    if state in dict(LEAD_STATES):
        lead.state = state
        lead.save(update_fields=["state", "updated_at"])
        messages.success(request, f"{lead.name} 문의를 '{lead.get_state_display()}'에 두었습니다.")
    if back not in dict(LEAD_STATES):
        back = "new"
    return redirect(f"{reverse('business_tools')}?state={back}")
