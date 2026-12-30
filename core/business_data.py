"""Allowlisted, read-only reporting and separate encrypted credentials."""
import base64
import csv
import gzip
import time
import zlib
import hashlib
import io
import json
import os
import re
import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode
import requests
from cryptography.fernet import Fernet, InvalidToken
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from .business_connection_models import BusinessDataConnection, BusinessRevenueDaily, BusinessDataAudit
from .business_company_models import BusinessFinanceRecord, PROVIDERS

CALLBACK = "https://www.abchickend.com/dashboard/business-center/connections/google/callback/"
SCOPES = {"admob":"https://www.googleapis.com/auth/admob.report",
          "adsense":"https://www.googleapis.com/auth/adsense.readonly"}
REPORT_PROVIDERS = (*SCOPES, "apple")
PROVIDER_LINKS = [
    ("admob","Google AdMob","https://admob.google.com/home/","예상 네트워크 광고 수익 · OAuth 보고서"),
    ("adsense","Google AdSense","https://adsense.google.com/","예상 웹 광고 수익 · OAuth 보고서"),
    ("adfit","카카오 AdFit","https://adfit.kakao.com/","정산 보고서 CSV · API 연동 준비"),
    ("coupang","쿠팡 파트너스","https://partners.coupang.com/","최종 승인 회원 리포팅 키 · CSV"),
    ("apple","App Store Connect","https://appstoreconnect.apple.com/","판매·인앱결제 예상 순수익 · Sales 팀 키"),
    ("play","Google Play Console","https://play.google.com/console/","재무 보고서 CSV"),
    ("openai","OpenAI API","https://platform.openai.com/usage","사용량 및 청구 내역 CSV"),
    ("chatgpt","ChatGPT 구독","https://chatgpt.com/","실제 영수증"),
    ("claude","Claude 구독","https://claude.ai/","실제 영수증"),
    ("googlecloud","Google Cloud","https://console.cloud.google.com/billing","실제 청구·정산 CSV"),
    ("naver","네이버 블로그","https://blog.naver.com/","승인 대기 · 외부 게시하지 않음"),
    ("trade","ChickenBanana Trader","/dashboard/business-center/#trade","기존 실현손익 읽기 전용 연결"),
]
CSV_FIELDS = ["provider","kind","currency","amount","date","status","reference","description"]

class DataError(Exception):
    """Only constant, sanitized error codes reach UI/audit."""

def cipher():
    try:
        return Fernet(os.environ["ABC_BUSINESS_DATA_FERNET_KEY"].encode("ascii"))
    except (KeyError, ValueError, UnicodeError):
        raise DataError("SECRET_STORAGE_UNAVAILABLE")

def seal(data):
    return cipher().encrypt(json.dumps(data,separators=(",",":")).encode()).decode()

def unseal(value):
    try:
        data=json.loads(cipher().decrypt(value.encode()).decode())
        if not isinstance(data,dict): raise ValueError()
        return data
    except (InvalidToken, ValueError, UnicodeError):
        raise DataError("SECRET_STORAGE_UNAVAILABLE")

def audit(provider,action,result,actor=None):
    BusinessDataAudit.objects.create(provider=provider,action=action,result=result,actor_id=getattr(actor,"pk",None))

def get_client():
    row=BusinessDataConnection.objects.filter(provider="google_client",state="configured").first()
    if not row or not row.sealed:
        raise DataError("GOOGLE_CLIENT_NOT_CONFIGURED")
    return unseal(row.sealed)

@transaction.atomic
def configure_client(client_id,client_secret,actor):
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,150}\.apps\.googleusercontent\.com",client_id or "") or not re.fullmatch(r"[A-Za-z0-9._-]{8,200}",client_secret or ""):
        raise DataError("INVALID_CLIENT_FORMAT")
    old=BusinessDataConnection.objects.filter(provider="google_client").first()
    if old and old.sealed:
        existing=unseal(old.sealed)
        if existing["client_id"]==client_id and existing["client_secret"]==client_secret:
            return
    BusinessDataConnection.objects.update_or_create(provider="google_client",defaults={
        "sealed":seal({"client_id":client_id,"client_secret":client_secret}),"state":"configured","revision":uuid.uuid4(),
        "requested":False,"last_message":"OAuth client configured"})
    BusinessDataConnection.objects.filter(provider__in=SCOPES).update(
        sealed="",state="disconnected",revision=uuid.uuid4(),requested=False,last_message="OAuth client changed; reconnect")
    audit("google_client","configure","OK",actor)

def auth_url(provider,state,challenge):
    client=get_client()
    return "https://accounts.google.com/o/oauth2/v2/auth?"+urlencode({
        "client_id":client["client_id"],"redirect_uri":CALLBACK,"response_type":"code","scope":SCOPES[provider],
        "state":state,"code_challenge":challenge,"code_challenge_method":"S256",
        "access_type":"offline","prompt":"consent","include_granted_scopes":"false"})

def request_json(method,url,*,token=None,params=None,data=None,body=None):
    # Fixed endpoints are constructed by caller from validated account identifiers.
    headers={"Accept":"application/json"}
    if token: headers["Authorization"]="Bearer "+token
    try:
        with requests.request(method,url,headers=headers,params=params,data=data,json=body,
                              allow_redirects=False,timeout=(5,25),stream=True) as response:
            if response.status_code in (401,403): raise DataError("AUTH_OR_PERMISSION_REQUIRED")
            if response.status_code==429: raise DataError("RATE_LIMITED")
            if (response.status_code == 400 and url == "https://oauth2.googleapis.com/token"
                    and isinstance(data, dict) and data.get("grant_type") == "refresh_token"):
                # Inspect only a bounded response and retain only a fixed error category.
                # Never log provider response bodies, tokens or credentials.
                try:
                    raw = next(response.iter_content(4096), b"")
                    error = json.loads(raw).get("error")
                except (ValueError, TypeError, AttributeError, StopIteration):
                    error = None
                reason = {"invalid_grant": "OAUTH_REAUTH_REQUIRED",
                          "invalid_client": "OAUTH_CLIENT_CONFIG_REQUIRED",
                          "unauthorized_client": "OAUTH_CLIENT_CONFIG_REQUIRED",
                          "invalid_scope": "OAUTH_SCOPE_REVIEW_REQUIRED"}.get(error if isinstance(error, str) else None, "OAUTH_REFRESH_HTTP_400")
                raise DataError(reason)
            if response.status_code!=200: raise DataError("PROVIDER_HTTP_"+str(response.status_code))
            parts=[]; count=0
            for chunk in response.iter_content(65536):
                count+=len(chunk)
                if count>4_000_000: raise DataError("REPORT_TOO_LARGE")
                parts.append(chunk)
            return json.loads(b"".join(parts))
    except DataError:
        raise
    except (requests.RequestException, ValueError, UnicodeError):
        raise DataError("NETWORK_OR_RESPONSE_ERROR")

def exchange_code(provider,code,verifier):
    client=get_client()
    response=request_json("POST","https://oauth2.googleapis.com/token",data={
        "client_id":client["client_id"],"client_secret":client["client_secret"],"code":code,
        "code_verifier":verifier,"redirect_uri":CALLBACK,"grant_type":"authorization_code"})
    refresh=response.get("refresh_token")
    granted=response.get("scope","").split()
    if not isinstance(refresh,str) or not 8<=len(refresh)<=4096 or (granted and SCOPES[provider] not in granted):
        raise DataError("OFFLINE_REPORT_PERMISSION_REQUIRED")
    return refresh

def refresh_access(refresh):
    client=get_client()
    response=request_json("POST","https://oauth2.googleapis.com/token",data={
        "client_id":client["client_id"],"client_secret":client["client_secret"],
        "refresh_token":refresh,"grant_type":"refresh_token"})
    access=response.get("access_token")
    if not isinstance(access,str) or not 8<=len(access)<=4096: raise DataError("REAUTH_REQUIRED")
    return access

@transaction.atomic
def save_grant(provider,refresh,actor,client_revision=None):
    if client_revision is not None:
        # Conditional write serializes changes of OAuth configuration during token exchange.
        if not BusinessDataConnection.objects.filter(provider="google_client",state="configured",revision=client_revision).update(updated_at=timezone.now()):
            raise DataError("CLIENT_CHANGED_RESTART")
    BusinessDataConnection.objects.update_or_create(provider=provider,defaults={
        "sealed":seal({"refresh_token":refresh}),"state":"authorized","revision":uuid.uuid4(),
        "requested":True,"last_message":"Google consent granted; waiting for real report"})
    audit(provider,"authorize","OK",actor)

@transaction.atomic
def disconnect(provider,actor):
    BusinessDataConnection.objects.filter(provider=provider).update(sealed="",state="disconnected",
        requested=False,revision=uuid.uuid4(),last_message="Local credential deleted")
    audit(provider,"disconnect","OK",actor)

def dct(day):
    return {"year":day.year,"month":day.month,"day":day.day}
def date_from(value):
    if isinstance(value,dict): return date(value["year"],value["month"],value["day"])
    if isinstance(value,str) and re.fullmatch(r"\d{8}",value):
        return date(int(value[:4]),int(value[4:6]),int(value[6:8]))
    return date.fromisoformat(value)

def currency_code(value):
    if not isinstance(value,str) or not re.fullmatch(r"[A-Z]{3}",value): raise DataError("REPORT_CURRENCY_UNKNOWN")
    return value

def decimal_value(value):
    try:
        number=Decimal(str(value))
        if not number.is_finite() or abs(number)>=Decimal("10000000000000"): raise ValueError()
        return number.quantize(Decimal("0.000001"))
    except (InvalidOperation, ValueError):
        raise DataError("INVALID_REPORT_AMOUNT")

def parse_admob(report,account,start,end):
    if not isinstance(report,list): raise DataError("INVALID_ADMOB_RESPONSE")
    headers=[r["header"] for r in report if isinstance(r,dict) and "header" in r]
    footers=[r["footer"] for r in report if isinstance(r,dict) and "footer" in r]
    if len(headers)!=1 or len(footers)!=1 or footers[0].get("warnings"):
        raise DataError("PARTIAL_ADMOB_REPORT")
    header=headers[0]
    if "dateRange" not in header or date_from(header["dateRange"]["startDate"])!=start or date_from(header["dateRange"]["endDate"])!=end:
        raise DataError("REPORT_DATE_MISMATCH")
    currency=currency_code(header.get("localizationSettings",{}).get("currencyCode"))
    digest=hashlib.sha256(account.encode()).hexdigest()
    output=[]
    for part in report:
        if "row" not in part: continue
        row=part["row"]
        day=date_from(row["dimensionValues"]["DATE"]["value"])
        if not start<=day<=end: raise DataError("REPORT_DATE_MISMATCH")
        amount=decimal_value(Decimal(str(row["metricValues"]["ESTIMATED_EARNINGS"]["microsValue"]))/1_000_000)
        output.append((digest,day,currency,amount))
    if "matchingRowCount" in footers[0] and int(footers[0]["matchingRowCount"])!=len(output):
        raise DataError("PARTIAL_ADMOB_REPORT")
    return output

def parse_adsense(report,account,start,end):
    if report.get("warnings"): raise DataError("PARTIAL_ADSENSE_REPORT")
    if date_from(report["startDate"])!=start or date_from(report["endDate"])!=end:
        raise DataError("REPORT_DATE_MISMATCH")
    headers=report["headers"]; names=[h["name"] for h in headers]
    if names!=["DATE","ESTIMATED_EARNINGS"]: raise DataError("REPORT_HEADER_MISMATCH")
    currency=currency_code(headers[1].get("currencyCode"))
    digest=hashlib.sha256(account.encode()).hexdigest()
    output=[]
    for row in report.get("rows",[]):
        cells=row["cells"]
        day=date_from(cells[0]["value"])
        if not start<=day<=end: raise DataError("REPORT_DATE_MISMATCH")
        output.append((digest,day,currency,decimal_value(cells[1]["value"])))
    if "totalMatchedRows" in report and int(report["totalMatchedRows"])!=len(output):
        raise DataError("PARTIAL_ADSENSE_REPORT")
    return output

def collect_google(provider,access,start,end):
    if provider=="admob": base="https://admob.googleapis.com/v1"
    elif provider=="adsense": base="https://adsense.googleapis.com/v2"
    else: raise DataError("UNSUPPORTED_PROVIDER")
    result=request_json("GET",base+"/accounts",token=access,params={"pageSize":50})
    accounts=result.get("account",[]) if provider=="admob" else result.get("accounts",[])
    # AdMob docs response "account"; AdSense "accounts". Refuse partial account lists.
    if result.get("nextPageToken") or not isinstance(accounts,list) or not accounts or len(accounts)>50:
        raise DataError("ACCOUNT_NOT_FOUND_OR_PAGINATED")
    rows=[]
    for account in accounts:
        account_id=account.get("name","")
        if not re.fullmatch(r"accounts/pub-\d{8,30}",account_id):
            raise DataError("INVALID_ACCOUNT_ID")
        if provider=="admob":
            result=request_json("POST",base+"/"+account_id+"/networkReport:generate",token=access,body={"reportSpec":{
                "dateRange":{"startDate":dct(start),"endDate":dct(end)},"dimensions":["DATE"],"metrics":["ESTIMATED_EARNINGS"],
                "localizationSettings":{"currencyCode":currency_code(account.get("currencyCode"))},"maxReportRows":1000}})
            rows.extend(parse_admob(result,account_id,start,end))
        else:
            params={"dateRange":"CUSTOM","dimensions":"DATE","metrics":"ESTIMATED_EARNINGS","limit":1000}
            for k,v in dct(start).items():params["startDate."+k]=v
            for k,v in dct(end).items():params["endDate."+k]=v
            result=request_json("GET",base+"/"+account_id+"/reports:generate",token=access,params=params)
            rows.extend(parse_adsense(result,account_id,start,end))
    if len({r[:3] for r in rows})!=len(rows):raise DataError("DUPLICATE_REPORT_ROWS")
    return rows,len(accounts)

@transaction.atomic
def replace_report(provider,revision,start,end,rows,accounts):
    # Make the first SQL a conditional write; disconnect/client replacement wins.
    if not BusinessDataConnection.objects.filter(provider=provider,revision=revision,state__in=["authorized","connected","error"],sealed__gt="").update(
        state="connected",requested=False,last_success=timezone.now(),last_message=f"Report OK: {len(rows)} rows",account_count=accounts):
        return False
    BusinessRevenueDaily.objects.filter(provider=provider,day__gte=start,day__lte=end).delete()
    BusinessRevenueDaily.objects.bulk_create([BusinessRevenueDaily(provider=provider,account_digest=a,day=d,currency=c,amount=v) for a,d,c,v in rows])
    audit(provider,"sync","OK")
    return True

# Apple Sales and Trends: team key, GET-only scoped short-lived token.
APPLE_REPORT_URL = "https://api.appstoreconnect.apple.com/v1/salesReports"
APPLE_MAX_COMPRESSED = 4_000_000
APPLE_MAX_EXPANDED = 16_000_000
APPLE_REPORT_DAYS = 7

def apple_key(pem):
    try:
        if not isinstance(pem,str) or len(pem)>8192 or not pem.startswith("-----BEGIN PRIVATE KEY-----"):
            raise ValueError()
        key=serialization.load_pem_private_key(pem.encode("ascii"),password=None)
        if not isinstance(key,ec.EllipticCurvePrivateKey) or not isinstance(key.curve,ec.SECP256R1):
            raise ValueError()
        return key
    except (ValueError,TypeError,UnicodeError,UnsupportedAlgorithm):
        raise DataError("INVALID_APPLE_TEAM_KEY")

@transaction.atomic
def configure_apple(issuer_id,key_id,vendor_number,pem,actor):
    if not re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",issuer_id or "") or not re.fullmatch(r"[A-Z0-9]{10}",key_id or "") or not re.fullmatch(r"[0-9]{6,20}",vendor_number or ""):
        raise DataError("INVALID_APPLE_KEY_FORMAT")
    apple_key(pem)
    creds={"issuer_id":issuer_id,"key_id":key_id,"vendor_number":vendor_number,"private_key":pem}
    BusinessDataConnection.objects.update_or_create(provider="apple",defaults={
        "sealed":seal(creds),"state":"authorized","revision":uuid.uuid4(),"requested":True,
        "last_attempt":None,"last_success":None,"account_count":0,"last_message":"Apple team key saved; waiting for real report"})
    audit("apple","configure","OK",actor)

def apple_token(creds, params, *, path="/v1/salesReports"):
    if not (path in ("/v1/salesReports", "/v1/apps") or re.fullmatch(r"/v1/apps/[0-9]{5,24}/appStoreVersions", path)):
        raise DataError("APPLE_PATH_NOT_ALLOWED")
    def enc(value):
        return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")
    now=int(time.time())
    head=enc(json.dumps({"alg":"ES256","kid":creds["key_id"],"typ":"JWT"},separators=(",",":")).encode())
    body=enc(json.dumps({"iss":creds["issuer_id"],"iat":now,"exp":now+600,"aud":"appstoreconnect-v1","scope":["GET "+path+("?"+urlencode(params,safe="[]") if params else "")]},separators=(",",":")).encode())
    message=(head+"."+body).encode("ascii")
    r,s=utils.decode_dss_signature(apple_key(creds["private_key"]).sign(message,ec.ECDSA(hashes.SHA256())))
    return head+"."+body+"."+enc(r.to_bytes(32,"big")+s.to_bytes(32,"big"))

def apple_report_end():
    # Apple's Sales & Trends daily reports use Pacific Time.
    return datetime.now(ZoneInfo("America/Los_Angeles")).date()-timedelta(days=1)

def download_apple(creds,day):
    params={"filter[frequency]":"DAILY","filter[reportType]":"SALES","filter[reportSubType]":"SUMMARY",
            "filter[vendorNumber]":creds["vendor_number"],"filter[reportDate]":day.isoformat(),"filter[version]":"1_0"}
    try:
        with requests.request("GET",APPLE_REPORT_URL,headers={"Authorization":"Bearer "+apple_token(creds,params),"Accept":"application/a-gzip"},
                              params=params,allow_redirects=False,timeout=(5,15),stream=True) as response:
            if response.status_code==404:return None
            if response.status_code in (401,403):raise DataError("APPLE_AUTH_OR_PERMISSION_REQUIRED")
            if response.status_code==429:raise DataError("RATE_LIMITED")
            if response.status_code!=200:raise DataError("APPLE_PROVIDER_HTTP_"+str(response.status_code))
            out=bytearray()
            for chunk in response.iter_content(65536):
                out.extend(chunk)
                if len(out)>APPLE_MAX_COMPRESSED:raise DataError("REPORT_TOO_LARGE")
            return bytes(out)
    except requests.RequestException:
        raise DataError("APPLE_NETWORK_ERROR")

def parse_apple(raw,vendor,day):
    try:
        if len(raw)>APPLE_MAX_COMPRESSED:raise DataError("REPORT_TOO_LARGE")
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as report:
            expanded=report.read(APPLE_MAX_EXPANDED+1)
        if len(expanded)>APPLE_MAX_EXPANDED:raise DataError("REPORT_TOO_LARGE")
        reader=csv.DictReader(io.StringIO(expanded.decode("utf-8-sig"),newline=""),delimiter="\t",strict=True)
        fields=reader.fieldnames or []
        proceeds_field="Developer Proceeds" if "Developer Proceeds" in fields else "Developer Proceeds (per unit)"
        if len(fields)!=len(set(fields)) or not {"Units",proceeds_field,"Begin Date","End Date","Currency of Proceeds"}.issubset(fields):
            raise DataError("APPLE_REPORT_HEADER_MISMATCH")
        totals={}
        for idx,row in enumerate(reader,1):
            if idx>150_000 or None in row or any(v is None for v in row.values()):raise DataError("APPLE_REPORT_FORMAT")
            for name in ("Begin Date","End Date"):
                if datetime.strptime(row[name],"%m/%d/%Y").date()!=day:raise DataError("REPORT_DATE_MISMATCH")
            units=Decimal(row["Units"]);proceeds=Decimal(row[proceeds_field])
            if not units.is_finite() or not proceeds.is_finite() or abs(units)>=Decimal("10000000000000") or abs(proceeds)>=Decimal("10000000000000"):
                raise DataError("INVALID_REPORT_AMOUNT")
            # Apple's documented refund convention: negative units, positive proceeds.
            # A zero-unit partial refund is ambiguous, so don't silently drop it.
            if units==0 and proceeds!=0:raise DataError("APPLE_PARTIAL_REFUND_REVIEW_REQUIRED")
            if proceeds==0 and not row["Currency of Proceeds"].strip():continue
            cur=currency_code(row["Currency of Proceeds"].strip())
            totals[cur]=totals.get(cur,Decimal(0))+units*proceeds
        digest=hashlib.sha256(("apple:"+vendor).encode()).hexdigest()
        return [(digest,day,cur,decimal_value(total)) for cur,total in sorted(totals.items())]
    except DataError:raise
    except (ValueError,TypeError,OSError,EOFError,UnicodeError,InvalidOperation,csv.Error,zlib.error):
        raise DataError("APPLE_REPORT_FORMAT")

@transaction.atomic
def replace_apple_reports(revision,days,rows,vendor):
    if not days:raise DataError("APPLE_REPORT_NOT_AVAILABLE")
    if not BusinessDataConnection.objects.filter(provider="apple",revision=revision,state__in=["authorized","connected","error"],sealed__gt="").update(
        state="connected",requested=False,last_success=timezone.now(),account_count=1,
        last_message=f"Report OK: {len(days)}/{APPLE_REPORT_DAYS} days; unavailable days not zero"):
        return False
    digest=hashlib.sha256(("apple:"+vendor).encode()).hexdigest()
    BusinessRevenueDaily.objects.filter(provider="apple",account_digest=digest,day__in=days).delete()
    BusinessRevenueDaily.objects.bulk_create([BusinessRevenueDaily(provider="apple",account_digest=a,day=d,currency=c,amount=v) for a,d,c,v in rows])
    audit("apple","sync","OK")
    return True

def collect_apple(creds,revision):
    end=apple_report_end()
    days=[];rows=[]
    for index in range(APPLE_REPORT_DAYS):
        day=end-timedelta(days=index)
        raw=download_apple(creds,day)
        if raw is None:continue
        rows.extend(parse_apple(raw,creds["vendor_number"],day));days.append(day)
    return replace_apple_reports(revision,days,rows,creds["vendor_number"])

def sync(provider):
    conn=BusinessDataConnection.objects.filter(provider=provider,state__in=["authorized","connected","error"]).exclude(sealed="").first()
    if not conn: return "DISCONNECTED"
    if not conn.requested and conn.last_attempt and conn.last_attempt>timezone.now()-timedelta(hours=6):
        return "NOT_DUE"
    # Yesterday, because today's reports are incomplete. Revisit month-to-date and previous 7 days.
    end=timezone.localdate()-timedelta(days=1); start=min(end.replace(day=1),end-timedelta(days=7))
    BusinessDataConnection.objects.filter(pk=conn.pk,revision=conn.revision).update(last_attempt=timezone.now(),requested=False)
    try:
        creds=unseal(conn.sealed)
        if provider=="apple":
            return "OK" if collect_apple(creds,conn.revision) else "REVOKED_DURING_SYNC"
        access=refresh_access(creds["refresh_token"])
        rows,count=collect_google(provider,access,start,end)
        return "OK" if replace_report(provider,conn.revision,start,end,rows,count) else "REVOKED_DURING_SYNC"
    except Exception as exc:
        reason=str(exc) if isinstance(exc,DataError) else "REPORT_FORMAT_OR_NETWORK_ERROR"
        BusinessDataConnection.objects.filter(pk=conn.pk,revision=conn.revision).update(state="error",last_message=reason[:160])
        audit(provider,"sync",reason[:120])
        return reason

def overview():
    now=timezone.localdate(); month=now.replace(day=1)
    conn={c.provider:c for c in BusinessDataConnection.objects.defer("sealed")}
    totals=list(BusinessRevenueDaily.objects.filter(day__gte=month,day__lte=now).values("provider","currency").annotate(total=Sum("amount")).order_by("provider","currency"))
    sources=[]
    for key,label,url,description in PROVIDER_LINKS:
        source={"key":key,"label":label,"url":url,"description":description,"connection":conn.get(key),
                "totals":[t for t in totals if t["provider"]==key],
                "ledger_count":BusinessFinanceRecord.objects.filter(provider=key,date__gte=month,date__lte=now).count()}
        sources.append(source)
    try: cipher(); ready=True
    except DataError: ready=False
    return {"sources":sources,"google_configured":bool(conn.get("google_client") and conn["google_client"].state=="configured"),
            "storage_ready":ready,"callback":CALLBACK,"audit_rows":BusinessDataAudit.objects.all()[:20]}

def parse_csv(raw):
    if len(raw)>1_000_000: raise DataError("FILE_TOO_LARGE")
    try:
        reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig"),newline=""),strict=True)
        if reader.fieldnames!=CSV_FIELDS: raise DataError("CSV_HEADER_MISMATCH")
        values=[]; refs=set()
        for index,row in enumerate(reader,1):
            if index>2000 or None in row or any(v is None for v in row.values()):raise DataError("CSV_FORMAT_OR_LIMIT")
            provider=row["provider"].strip(); kind=row["kind"].strip(); currency=row["currency"].strip()
            status=row["status"].strip(); reference=row["reference"].strip(); description=row["description"].strip()
            if provider not in dict(PROVIDERS) or kind not in {"cost","revenue"} or currency not in {"KRW","USD"} or status not in {"confirmed","estimated"}:
                raise DataError("CSV_FIELD_INVALID")
            amount=Decimal(row["amount"].strip()); day=date.fromisoformat(row["date"].strip())
            if not amount.is_finite() or not 0<amount<Decimal("1000000000000") or amount.as_tuple().exponent < -4 or (day>timezone.localdate() and status=="confirmed"):
                raise DataError("CSV_AMOUNT_OR_DATE_INVALID")
            if not 1<=len(reference)<=140 or not 1<=len(description)<=240 or (provider,reference) in refs: raise DataError("CSV_REFERENCE_INVALID_OR_DUPLICATE")
            refs.add((provider,reference))
            values.append(dict(provider=provider,kind=kind,currency=currency,amount=amount,date=day,status=status,reference=reference,description=description))
        if not values:raise DataError("CSV_EMPTY")
        return values
    except DataError: raise
    except (UnicodeError,ValueError,InvalidOperation,csv.Error):raise DataError("CSV_FORMAT_INVALID")

@transaction.atomic
def import_csv(raw,actor):
    values=parse_csv(raw)
    created=0
    for row in values:
        prev,inserted=BusinessFinanceRecord.objects.get_or_create(provider=row["provider"],reference=row["reference"],defaults=row)
        if not inserted and any(getattr(prev,k)!=row[k] for k in ("kind","currency","amount","date","status","description")):
            raise DataError("CSV_CONFLICTING_EXISTING_REFERENCE")
        created+=int(inserted)
    audit("ledger","import",f"{created} created / {len(values)-created} duplicate",actor)
    return created,len(values)-created
