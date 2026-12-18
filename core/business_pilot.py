"""Private pilot preparation and explicit owner-authorized, time-limited interest survey."""
import hashlib
import re
from datetime import timedelta
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.utils import timezone
from .business_digital import CATALOG,verified_artifact
from .business_digital_models import BusinessDigitalProduct
from .business_pilot_models import BusinessProductPilot, BusinessProductPilotResponse, CHOICES, SOURCES
from .business_company_models import BusinessWorkItem

DAYS=7
MIN_RESPONSES=20
YES_TARGET=5

def eligible(product):
    return bool(product.state=="approved" and product.approved_at and
                product.key in CATALOG and verified_artifact(product))

@transaction.atomic
def prepare(product_id):
    product=BusinessDigitalProduct.objects.select_for_update().filter(pk=product_id).first()
    if not product or not eligible(product):
        return None,False
    existing=BusinessProductPilot.objects.filter(product=product,state__in=["draft","running"]).first()
    if existing:
        return existing,False
    try:
        with transaction.atomic():
            return BusinessProductPilot.objects.create(product=product,price_krw=product.suggested_price_krw,
                artifact_sha256=product.artifact_sha256),True
    except IntegrityError:
        return BusinessProductPilot.objects.filter(product=product,state__in=["draft","running"]).first(),False

def prepare_initial():
    """At most one private pilot per CEO invocation, never public by automation."""
    from .models import BusinessJob
    if not BusinessJob.objects.filter(key="agent_ceo",state="active").exists():
        return 0
    for pk in BusinessDigitalProduct.objects.filter(state="approved",pilots__isnull=True).values_list("pk",flat=True)[:10]:
        _,created=prepare(pk)
        if created:
            return 1
    return 0

def matches_snapshot(pilot):
    product=pilot.product
    return bool(product.state=="approved" and product.approved_at and product.key in CATALOG
                and product.artifact_sha256==pilot.artifact_sha256
                and product.suggested_price_krw==pilot.price_krw)

def is_open(pilot,now=None):
    now=now or timezone.now()
    return bool(pilot.state=="running" and pilot.approved_by_id and pilot.started_at and pilot.ends_at
                and pilot.started_at<=now<pilot.ends_at and matches_snapshot(pilot))

@transaction.atomic
def start(pilot_id,user,now=None):
    if not (user.is_authenticated and user.is_active and user.is_superuser):
        return False
    pilot=BusinessProductPilot.objects.select_for_update().select_related("product").get(pk=pilot_id)
    if pilot.state!="draft" or not matches_snapshot(pilot) or not eligible(pilot.product):
        return False
    now=now or timezone.now()
    pilot.state="running";pilot.started_at=now;pilot.ends_at=now+timedelta(days=DAYS);pilot.approved_by=user
    pilot.save(update_fields=["state","started_at","ends_at","approved_by","updated_at"])
    return True

def results(pilot):
    counts=dict(pilot.responses.values_list("choice").annotate(n=Count("pk")))
    rows=[{"key":key,"label":label,"count":counts.get(key,0)} for key,label in CHOICES]
    total=sum(counts.values());yes=counts.get("yes",0)
    return {"rows":rows,"total":total,"yes":yes,"pct":round(100*yes/total,1) if total else None,
            "sufficient":total>=MIN_RESPONSES,"target_met":total>=MIN_RESPONSES and yes>=YES_TARGET}

def channel_results(pilot):
    data=list(pilot.responses.values("source","choice").annotate(n=Count("pk")))
    rows=[]
    for key,label in SOURCES:
        total=sum(x["n"] for x in data if x["source"]==key)
        yes=sum(x["n"] for x in data if x["source"]==key and x["choice"]=="yes")
        rows.append({"label":label,"total":total,"yes":yes})
    return rows

def recommendation(pilot,result=None,now=None):
    result=result or results(pilot)
    if pilot.state=="draft":
        return "승인 후 공개 링크를 공유할 수 있습니다."
    if is_open(pilot,now):
        return "기간 중 비교용 설문을 유지하세요. 매출이나 구매 전환율이 아닙니다."
    if pilot.state=="stopped":
        return "중단됨. 중단 사유를 검토한 후 새 실험을 기획하세요."
    if not result["sufficient"]:
        return "응답 표본 부족. 0건도 실제 수요 없음으로 해석하지 않습니다."
    if result["target_met"]:
        return "소규모 후속 검증 후보. 실제 판매·결제 전환은 아직 미확인."
    return "가격·기능 가설을 수정하여 새 실험 검토. 무리한 확대 금지."

@transaction.atomic
def respond(token,nonce,choice,now=None,*,source="unknown"):
    if not isinstance(nonce,str) or not re.fullmatch(r"[0-9a-f]{64}",nonce) or choice not in dict(CHOICES):
        return None
    pilot=BusinessProductPilot.objects.select_for_update().select_related("product").filter(token=token).first()
    if not pilot or not is_open(pilot,now):
        return None
    if source not in dict(SOURCES):source="unknown"
    digest=hashlib.sha256(nonce.encode()).hexdigest()
    _,created=BusinessProductPilotResponse.objects.get_or_create(pilot=pilot,nonce_digest=digest,defaults={"choice":choice,"source":source})
    return created

@transaction.atomic
def close(pilot_id,stop=False,now=None):
    now=now or timezone.now()
    pilot=BusinessProductPilot.objects.select_for_update().select_related("product").get(pk=pilot_id)
    if stop and pilot.state in ("draft","running"):
        pilot.state="stopped"
    elif not stop and pilot.state=="running" and pilot.ends_at and pilot.ends_at<=now:
        pilot.state="completed"
    else:
        return False
    pilot.save(update_fields=["state","updated_at"])
    result=results(pilot)
    if pilot.started_at:
        BusinessWorkItem.objects.get_or_create(key=f"pilot-review:{pilot.pk}",defaults=dict(
          role="agent_ceo",kind="pilot_review",title=("구매 의향 검토: "+pilot.product.title)[:240],
          detail=f"응답 {result['total']}건, 가격 수용 의향 {result['yes']}건. "+recommendation(pilot,result,now),
          status="review",priority=2,payload={"pilot_id":pilot.pk}))
    return True

def review_due(now=None):
    from .models import BusinessJob
    if not BusinessJob.objects.filter(key="agent_ceo",state="active").exists():
        return 0
    now=now or timezone.now()
    return sum(close(pk,now=now) for pk in list(BusinessProductPilot.objects.filter(
        state="running",ends_at__lte=now).values_list("pk",flat=True)[:20]))
