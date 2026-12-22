"""Owner requested drafts, using each site's own ORM; no external publishing."""
import base64
import json
import re
import sqlite3
import subprocess
import os
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from django.utils.html import escape
from .business_editorial_models import BusinessEditorialRequest
from .business_company import reserve_ai
from .business_company_models import BusinessWorkItem
from .models import Post,BusinessJob
from .cbl_category_policy import CBL_PUBLIC_CATEGORY_CHOICES

MAIN_CHOICES=list(CBL_PUBLIC_CATEGORY_CHOICES)
BLOG_CHOICES=[("travel","여행"),("food","맛집"),("tv","TV·연예"),("tech","테크"),("realestate","부동산"),
              ("economy","경제·재테크"),("lifeinfo","생활정보"),("sports","스포츠"),("game","게임"),("shopping","쇼핑·리뷰")]
TARGET_CATEGORIES={"main":MAIN_CHOICES,"blog":BLOG_CHOICES}
BLOG_ROOT=Path("/srv/abchickend-blog")
BLOG_DB=BLOG_ROOT/"db.sqlite3"
# 기존 작성기 실측은 글당 110~120원(사진 두 장 포함). 고쳐 쓰기까지 감안해 네 배로 잡는다.
RESERVE_KRW=500

class EditorialError(Exception):
    pass

ERROR_TEXT={
    "MONTHLY_BUDGET_BLOCKED":"이번 달 AI 한도를 다 썼습니다",
    "AI_KEY_UNAVAILABLE":"AI 키가 없습니다",
    "AI_CALL_FAILED":"AI가 답하지 않았습니다. 다시 요청해 주세요",
    "AI_ANSWER_UNREADABLE":"AI 답을 읽지 못했습니다. 다시 요청해 주세요",
    "AI_REVIEW_UNREADABLE":"검수 답을 읽지 못했습니다. 다시 요청해 주세요",
    "AI_DRAFT_STRUCTURE_INVALID":"AI 초안의 형식이 맞지 않습니다. 다시 요청해 주세요",
    "BLOG_DATABASE_UNAVAILABLE":"블로그에 연결하지 못했습니다",
    "BLOG_DRAFT_BRIDGE_FAILED":"블로그에 저장하지 못했습니다",
    "BLOG_RESPONSE_INVALID":"블로그 저장 결과를 확인하지 못했습니다",
    "INVALID_CATEGORY":"카테고리가 맞지 않습니다",
    "EDITORIAL_JOB_ERROR":"작업 중 오류가 났습니다",
}

def plain_html(text,url=""):
    parts=[str(escape(part.strip())).replace("\n","<br>") for part in re.split(r"\n\s*\n",text) if part.strip()]
    result="".join("<p>"+p+"</p>" for p in parts)
    if url:
        result+='<p>참고자료(운영자 제공): <a href="'+str(escape(url))+'" rel="noopener noreferrer">'+str(escape(url))+"</a></p>"
    return result

def blog_rows(sql,params=()):
    """블로그 DB를 읽기 전용으로만 연다. 못 읽으면 빈 목록."""
    try:
        with closing(sqlite3.connect(BLOG_DB.resolve(strict=True).as_uri()+"?mode=ro",uri=True,timeout=2)) as conn:
            conn.execute("PRAGMA query_only=ON")
            return conn.execute(sql,params).fetchall()
    except (OSError,ValueError,sqlite3.Error,AttributeError,TypeError):
        return []

def site_history(target):
    """(최근 제목, 중복을 비교할 최근 글). 사이트마다 자기 글과 비교한다."""
    if target=="main":
        from .auto_post_quality import recent_posts_for_comparison
        rows=recent_posts_for_comparison()
    else:
        rows=blog_rows("SELECT title,content FROM core_post ORDER BY created_at DESC LIMIT 300")
    return [title for title,_content in rows[:20]],rows

def source_notes(req):
    parts=[req.body]
    if req.source_url:parts.append("참고 주소: "+req.source_url)
    sibling=(BusinessEditorialRequest.objects.filter(project=req.project,state="saved").exclude(pk=req.pk)
             .values_list("result_title",flat=True)[:5]) if req.project_id else []
    if sibling:parts.append("이미 쓴 글(같은 내용을 되풀이하지 말 것): "+" / ".join(sibling))
    return "\n\n".join(parts)

def ai_write(req):
    from . import gpt_ai,business_writer
    if not gpt_ai.is_configured():raise EditorialError("AI_KEY_UNAVAILABLE")
    if not reserve_ai("editorial:"+req.request_id.hex,RESERVE_KRW):raise EditorialError("MONTHLY_BUDGET_BLOCKED")
    titles,existing=site_history(req.target)
    try:
        # 앱 글에는 AI 사진 대신 실제 앱 화면을 넣어야 하므로 사진을 만들지 않는다.
        draft=business_writer.write_article(site=req.target,purpose=req.purpose,topic=req.title,source=source_notes(req),
                                            titles=titles,existing=existing,with_image=not req.project_id,
                                            own_app=bool(req.project_id))
    except business_writer.WriterError as exc:
        raise EditorialError(str(exc))
    if req.project_id:
        link=req.project.store_url or req.project.page_url
        if link:
            draft["content"]+='<p><a href="'+str(escape(link))+'" rel="noopener">'+str(escape(req.project.name))+" 보러 가기</a></p>"
        draft["review_note"]+=" · 실제 앱 화면을 넣은 뒤 공개"
    elif req.source_url:
        draft["content"]+='<p>출처: <a href="'+str(escape(req.source_url))+'" rel="noopener noreferrer">'+str(escape(req.source_url))+"</a></p>"
    return draft

def make_payload(req):
    if req.target not in TARGET_CATEGORIES or req.category not in dict(TARGET_CATEGORIES[req.target]):raise EditorialError("INVALID_CATEGORY")
    if req.mode=="ai":
        draft=ai_write(req)
        req.promo=draft["promo"]
        BusinessEditorialRequest.objects.filter(pk=req.pk).update(promo=draft["promo"])
        image = ""
        if draft["image"]:
            try:
                from .business_ops import normalize_image
                data,width,height=normalize_image(draft["image"])
                if width>=1000 and height>=500:
                    image=base64.b64encode(data).decode()
                    draft["content"]+="<p><small>대표 이미지: 설명용 그림이며 실제 제품·발표 현장 사진이 아닙니다.</small></p>"
                else:
                    draft["review_note"]+=" · 사진 해상도 미달"
            except Exception:
                draft["review_note"]+=" · 사진 형식 확인 실패"
        return {"title":draft["title"],"summary":draft["summary"],"content":draft["content"],"category":req.category,"tags":draft["tags"],
                "ai":True,"passed":draft["review_passed"],"note":draft["review_note"],"name":"center-"+req.request_id.hex[:12]+".jpg",
                "image":image,"publish":False}
    if req.mode!="manual":raise EditorialError("INVALID_MODE")
    return {"title":req.title,"summary":re.sub(r"\s+"," ",req.body).strip()[:300],"content":plain_html(req.body,req.source_url),
            "category":req.category,"tags":"","ai":False,"passed":None,"note":"","name":"","image":"","publish":False}

# 두 사이트가 같은 방식으로 저장한다. 주소(slug)는 각 사이트의 Post.save()가 제목으로 만든다.
def write_main(payload):
    with transaction.atomic():
        post=Post(title=payload["title"],category=payload["category"],summary=payload["summary"],meta_description=payload["summary"][:150],
                  content=payload["content"],tags=payload["tags"],is_published=False,
                  ai_review_passed=payload["passed"] if payload["ai"] else None,ai_review_note=payload["note"])
        if payload["image"]:
            post.thumbnail.save(payload["name"],ContentFile(base64.b64decode(payload["image"])),save=False)
        post.save()
        return post.pk,post.title,post.slug

# Fixed, reviewed code; article data is provided only on stdin, never interpolated into code or shell commands.
# Verify the resolved DB path in the blog process before accessing the model.
BLOG_BRIDGE_CODE=r'''
import base64,json,sys,re
from pathlib import Path
from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from core.models import Post
assert settings.DATABASES["default"]["ENGINE"]=="django.db.backends.sqlite3"
assert Path(settings.DATABASES["default"]["NAME"]).resolve()==Path("/srv/abchickend-blog/db.sqlite3")
p=json.loads(sys.stdin.read(9000000))
assert set(p)=={"title","summary","content","category","tags","ai","passed","note","name","image","publish"}
assert type(p["publish"]) is bool
assert not p["publish"] or (p["ai"] and p["passed"] is True and p["image"] and p["category"]=="tech" and "https://blog.google/" in p["content"])
assert p["category"] in dict(Post.CATEGORY_CHOICES)
assert 1<=len(p["title"])<=180 and len(p["summary"])<=300 and 1<=len(p["content"])<=60000 and len(p["tags"])<=300
assert type(p["ai"]) is bool and (p["passed"] is None or type(p["passed"]) is bool) and (p["ai"] or p["passed"] is None)
assert not p["image"] or re.fullmatch(r"center-[a-f0-9]{12}\.jpg",p["name"])
with transaction.atomic():
    post=Post(title=p["title"],category=p["category"],summary=p["summary"],meta_description=p["summary"][:150],
        content=p["content"],tags=p["tags"],is_published=p["publish"],ai_review_passed=p["passed"],ai_review_note=p["note"])
    if p["image"]:
        post.thumbnail.save(p["name"],ContentFile(base64.b64decode(p["image"])),save=False)
    post.save()
print("ABC_EDITORIAL_RESULT:"+json.dumps({"id":post.pk,"title":post.title,"slug":post.slug}))
'''

def write_blog(payload):
    if not BLOG_DB.is_file():raise EditorialError("BLOG_DATABASE_UNAVAILABLE")
    # The child must load its own blog settings, not the parent project's API keys or DB.
    env={k:os.environ[k] for k in ("PATH","HOME","LANG","LC_ALL","TZ") if k in os.environ}
    env["PYTHONUNBUFFERED"]="1"
    try:
        result=subprocess.run([str(BLOG_ROOT/".venv/bin/python"),str(BLOG_ROOT/"manage.py"),"shell","-c",BLOG_BRIDGE_CODE],
                              cwd=str(BLOG_ROOT),env=env,input=json.dumps(payload,ensure_ascii=False),text=True,
                              capture_output=True,timeout=50,check=True)
        lines=[line[len("ABC_EDITORIAL_RESULT:"):] for line in result.stdout.splitlines() if line.startswith("ABC_EDITORIAL_RESULT:")]
        if len(lines)!=1:raise EditorialError("BLOG_RESPONSE_INVALID")
        info=json.loads(lines[0])
        if type(info["id"]) is not int or info["id"]<=0 or not isinstance(info["slug"],str) or not info["slug"]:raise EditorialError("BLOG_RESPONSE_INVALID")
        return info["id"],info["title"],info["slug"]
    except EditorialError:raise
    except (subprocess.SubprocessError,OSError,ValueError,KeyError):raise EditorialError("BLOG_DRAFT_BRIDGE_FAILED")

def task_key(req):return "editorial:"+req.request_id.hex
def upsert_task(req,state,role,detail):
    BusinessWorkItem.objects.update_or_create(key=task_key(req),defaults={
        "role":role,"kind":"editorial_draft","title":req.title[:240],"detail":detail,"status":state,
        "priority":3,"source_url":req.source_url,"payload":{"request_id":str(req.request_id),"target":req.target,"post_id":req.result_post_id}})

@transaction.atomic
def queue_request(user,request_id,values):
    req,created=BusinessEditorialRequest.objects.get_or_create(request_id=request_id,defaults={**values,"requester":user})
    if not created and req.requester_id!=user.pk:raise EditorialError("REQUEST_OWNER_MISMATCH")
    if created:upsert_task(req,"queued","agent_content","센터 통합 글쓰기 요청 · 대상: "+req.get_target_display()+" · 비공개 초안")
    return req,created

def finish(req,state,note,post=None):
    with transaction.atomic():
        filters=BusinessEditorialRequest.objects.filter(pk=req.pk,state="running")
        update=dict(state=state,note=note,finished_at=timezone.now())
        if post:
            update.update(result_post_id=post[0],result_title=post[1],result_slug=post[2])
            req.result_post_id=post[0]
        if filters.update(**update):
            upsert_task(req,"review" if state=="saved" else "blocked","agent_quality" if state=="saved" else "agent_content",
                        ("비공개 초안 저장 · "+req.get_target_display()+" · 글 번호 "+str(post[0])+" · "+note) if post else note)

def eligible_auto_blog(req,payload):
    """Only newly created, source-grounded daily system blog drafts. Fail closed."""
    from .business_flow_models import BusinessPolicy
    from .business_autoblog import source_allowed,daily_id,ROLES
    try:
        score=re.match(r"센터 검수 (\d+(?:\.\d+)?)/10 통과",payload["note"])
        return bool(req.target=="blog" and req.mode=="ai" and req.project_id is None and req.requester_id is None
                    and req.category=="tech" and req.request_id==daily_id(req.created_at)
                    and req.body.startswith("Google 공식 기술 블로그 자료 / 발표 시각: ")
                    and source_allowed(req.source_url) and req.source_url in payload["content"]
                    and payload["passed"] is True and score and float(score.group(1))>=9
                    and payload["image"] and payload["summary"]
                    and BusinessPolicy.current().auto_publish
                    and BusinessJob.objects.filter(key__in=ROLES,state="active").count()==len(ROLES))
    except (ValueError,TypeError,KeyError):
        return False

def process_next():
    # Never retry an interrupted paid call. A stale claim is reported, not re-queued.
    cutoff=timezone.now()-timedelta(minutes=12)
    for req in BusinessEditorialRequest.objects.filter(state="running",started_at__lt=cutoff)[:20]:
        finish(req,"failed","실행 중단 확인 필요 · 중복 유료 실행 없음")
    queue=BusinessEditorialRequest.objects.filter(state="queued")
    if not BusinessJob.objects.filter(key="agent_content",state="active").exists():
        queue=queue.filter(mode="manual")
    req=queue.order_by("created_at","id").first()
    if not req:return "NO_QUEUED_REQUEST"
    if not BusinessEditorialRequest.objects.filter(pk=req.pk,state="queued").update(state="running",started_at=timezone.now()):
        return "ALREADY_CLAIMED"
    try:
        payload=make_payload(req)
        payload["publish"]=eligible_auto_blog(req,payload)
        post=write_main(payload) if req.target=="main" else write_blog(payload)
        note=(payload["note"] or "비공개 초안 저장")
        finish(req,"saved",("자동 공개 완료 · "+note if payload["publish"] else note)[:240],post)
        if payload["ai"] and payload["image"]:
            from .business_ops import archive_generated
            archive_generated(base64.b64decode(payload["image"]),payload["title"],req.source_url)
        if payload["publish"]:
            from .business_flow import sync_published
            # Already saved in target ORM. Promotion handoff can also be retried by regular content agent.
            try:sync_published()
            except Exception:pass
            return "ARTICLE_PUBLISHED"
        return "DRAFT_SAVED"
    except EditorialError as exc:
        code=str(exc)
        finish(req,"blocked" if code in {"MONTHLY_BUDGET_BLOCKED","AI_KEY_UNAVAILABLE"} else "failed",ERROR_TEXT.get(code,code)[:200])
        return code
    except Exception:
        finish(req,"failed",ERROR_TEXT["EDITORIAL_JOB_ERROR"])
        return "EDITORIAL_JOB_ERROR"
