"""Real, auditable learning signals and a private image vault. No model training."""
import hashlib
import re
from datetime import timedelta
from io import BytesIO
from urllib.parse import urlsplit
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from PIL import Image, ImageOps
from .business_ops_models import BusinessAsset, BusinessLearningDay
from .business_company_models import ROLES, BusinessWorkItem

# Fictional, stable staff identities assigned once; the job keys never change.
EMPLOYEES = dict(zip([k for k,_ in ROLES],[
    "서도윤","한유진","윤하린","정시우","오서연","박하늘","강민준","최다온","이태준"]))
THEMES = ["#75d9cb","#8fb4ff","#edb879","#bca9ff","#f3a6c5","#76c9ed","#b9d87a","#e8ad93","#9ac7c3"]
ASSET_CATEGORIES = ["건설·BIM","앱 화면","테크·AI","홍보","기타"]
MAX_IMAGES = 180
MAX_INPUT = 8_000_000
MAX_SAVED = 900_000

def normalize_image(raw):
    """Accept actual still raster images only; strip EXIF, scripts, and metadata."""
    if not isinstance(raw,bytes) or not raw or len(raw)>MAX_INPUT:
        raise ValueError("이미지 용량은 8MB 이하만 가능합니다.")
    with Image.open(BytesIO(raw)) as src:
        if src.format not in {"JPEG","PNG","WEBP"} or getattr(src,"n_frames",1)!=1:
            raise ValueError("JPG, PNG, WebP 정지 이미지만 가능합니다.")
        if src.width*src.height>25_000_000 or min(src.width,src.height)<32:
            raise ValueError("이미지 크기를 확인하세요.")
        src.load()
        image=ImageOps.exif_transpose(src).convert("RGB")
        image.thumbnail((1600,1600))
    for quality in (87,78,65,50):
        buffer=BytesIO()
        image.save(buffer,format="JPEG",quality=quality,optimize=True)
        data=buffer.getvalue()
        if len(data)<=MAX_SAVED:
            return data,image.width,image.height
    raise ValueError("이미지를 더 작게 저장할 수 없습니다.")

@transaction.atomic
def store_asset(raw,*,name,rights,category,source=""):
    if rights not in dict(BusinessAsset.RIGHTS) or category not in ASSET_CATEGORIES:
        raise ValueError("분류 또는 사용 권한을 확인하세요.")
    if not name.strip() or len(name)>160 or len(source)>700 or (rights=="licensed" and not source.strip()):
        raise ValueError("이름과 사용 허가 출처를 확인하세요.")
    data,w,h=normalize_image(raw)
    digest=hashlib.sha256(data).hexdigest()
    asset=BusinessAsset.objects.filter(sha256=digest).first()
    if asset:
        return asset,False
    if BusinessAsset.objects.count()>=MAX_IMAGES:
        raise ValueError("보관함 이미지 한도에 도달했습니다.")
    return BusinessAsset.objects.get_or_create(sha256=digest,defaults=dict(
        name=name.strip(),rights=rights,category=category,source=source,size_bytes=len(data),width=w,height=h,data=data))

def archive_generated(raw,title,source,category="테크·AI"):
    """Archive only bytes produced by the trusted image generator, not scraped photos."""
    try:
        if not raw:return False
        _,created=store_asset(raw,name=title[:160],rights="ai",category=category,source=source[:700])
        return created
    except Exception:
        return False

def agent_metrics(now=None):
    from .models import BusinessJobRun
    now=now or timezone.now()
    since=now-timedelta(days=7)
    rows=BusinessJobRun.objects.filter(started_at__gte=since,job__key__in=EMPLOYEES).values("job__key").annotate(
        ok=Count("pk",filter=Q(status="succeeded")),failed=Count("pk",filter=Q(status="failed")))
    runs={x["job__key"]:x for x in rows}
    work=BusinessWorkItem.objects.filter(updated_at__gte=since,status="done").values("role").annotate(count=Count("pk"))
    completed={x["role"]:x["count"] for x in work}
    return {key:dict(name=name,color=THEMES[i],ok=runs.get(key,{}).get("ok",0),
                     failed=runs.get(key,{}).get("failed",0),completed=completed.get(key,0))
            for i,(key,name) in enumerate(EMPLOYEES.items())}

def topic(url):
    try:
        u=urlsplit(url)
        if u.scheme!="https" or u.netloc!="blog.google":return ""
        bits=u.path.strip("/").split("/")
        if bits[0]=="innovation-and-ai":return "AI"
        if bits[0]=="products" and len(bits)>1:return bits[1][:40]
    except (ValueError,IndexError):pass
    return ""

def learn(now=None):
    """Store today's observed outcomes. Mature, approved public articles only."""
    from .models import Post
    from .business_editorial_models import BusinessEditorialRequest
    from .business_editorial import blog_rows
    from .business_flow_models import BusinessPromotionDay, BusinessPromotion
    now=now or timezone.now()
    reqs=list(BusinessEditorialRequest.objects.filter(target="blog",requester__isnull=True,project__isnull=True,
                published_at__gte=now-timedelta(days=60),published_at__lte=now-timedelta(days=2),
                result_post_id__isnull=False).order_by("-published_at")[:80])
    ids=[r.result_post_id for r in reqs]
    outcomes={}
    if ids:
        marks=",".join("?" for _ in ids)
        result=blog_rows("SELECT id,views FROM core_post WHERE is_published=1 AND ai_review_passed=1 AND id IN ("+marks+")",ids)
        outcomes=dict(result)
    totals={}
    for r in reqs:
        group=topic(r.source_url)
        if not group or r.result_post_id not in outcomes:continue
        age=max(2,(now-r.published_at).total_seconds()/86400)
        entry=totals.setdefault(group,{"samples":0,"views_per_day_sum":0.0})
        entry["samples"]+=1
        entry["views_per_day_sum"]+=max(0,int(outcomes[r.result_post_id] or 0))/age
    topics={k:dict(samples=v["samples"],views_per_day=round(v["views_per_day_sum"]/v["samples"],2)) for k,v in totals.items()}
    channels=list(BusinessPromotionDay.objects.filter(day__gte=timezone.localdate(now)-timedelta(days=6),
                    promotion__state="posted").values("promotion__channel").annotate(clicks=Sum("clicks")).order_by("-clicks"))
    categories=list(Post.objects.filter(is_published=True,ai_review_passed=True,created_at__gte=now-timedelta(days=60))
                    .values("category").annotate(posts=Count("pk"),views=Sum("views")).order_by("-views")[:8])
    observations=dict(agents=agent_metrics(now),topics=topics,channels=channels,main_categories=categories)
    BusinessLearningDay.objects.update_or_create(day=timezone.localdate(now),defaults={"observations":observations})
    return observations

def rank_sources(entries,now):
    """No fabricated scores. At least two mature published samples, with regular exploration."""
    entries=list(entries)
    snap=BusinessLearningDay.objects.first()
    if not snap or (timezone.localdate(now)-snap.day).days>2 or timezone.localdate(now).day%3==0:
        return entries
    weights={k:v["views_per_day"] for k,v in snap.observations.get("topics",{}).items()
             if v.get("samples",0)>=2}
    if not any(v>0 for v in weights.values()):return entries
    # Rank only articles that are at most two days older than the freshest eligible news.
    if not entries:return entries
    newest=max(row[2] for row in entries)
    return sorted(entries,key=lambda row: (newest-row[2]>timedelta(days=2),-weights.get(topic(row[1]),0),-row[2].timestamp()))

def context(jobs):
    from .business_flow_models import BusinessPolicy
    from .business_connection_models import BusinessDataConnection
    from .business_editorial_models import BusinessEditorialRequest
    states={j.key:j for j in jobs if j.key in EMPLOYEES}
    policy=BusinessPolicy.objects.filter(pk=1).first()
    latest=BusinessLearningDay.objects.first()
    return dict(ops_active=sum(j.state=="active" for j in states.values()),ops_total=len(EMPLOYEES),
                ops_halted=bool(policy and policy.halted),
                ops_auto_publish=bool(policy and policy.auto_publish),ops_auto_draft=bool(policy and policy.auto_draft),
                ops_pending=BusinessEditorialRequest.objects.filter(state__in=("queued","running")).count(),
                ops_connections=BusinessDataConnection.objects.filter(state="connected").count(),
                ops_assets=BusinessAsset.objects.count(),ops_agent_metrics=agent_metrics(),
                ops_learning=latest,ops_learning_days=BusinessLearningDay.objects.count())
