"""Toss Payments test-only adapter. No live-key or production charge code path."""
import base64,json,re
from urllib.parse import quote,urlsplit
from urllib.request import Request,build_opener
from django.conf import settings
from .business_global_sources import NoRedirect

API="https://api.tosspayments.com/v1/payments"
class GatewayError(Exception):
    pass

def config():
    if getattr(settings,"ABC_STORE_TEST_ENABLED",False) is not True:
        return None
    client=getattr(settings,"ABC_STORE_TEST_CLIENT_KEY","")
    secret=getattr(settings,"ABC_STORE_TEST_SECRET_KEY","")
    origin=getattr(settings,"ABC_STORE_TEST_ORIGIN","")
    try:
        parsed=urlsplit(origin)
        if not (re.fullmatch(r"test_ck_[A-Za-z0-9_-]{8,180}",client) and
                re.fullmatch(r"test_sk_[A-Za-z0-9_-]{8,180}",secret) and
                parsed.scheme=="https" and parsed.netloc==getattr(settings,"SITE_DOMAIN","") and
                not (parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password)):
            return None
    except (TypeError,ValueError,AttributeError):
        return None
    return {"client":client,"secret":secret,"origin":origin}

def key_valid(key):
    return isinstance(key,str) and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.=~-]{0,199}",key))

def _request(url,method,body=None,idempotency=None):
    cfg=config()
    if not cfg:raise GatewayError("test configuration disabled")
    if not ((method=="POST" and url==API+"/confirm") or
            (method=="GET" and url.startswith(API+"/") and key_valid(url[len(API)+1:]))):
        raise GatewayError("unapproved API destination")
    auth=base64.b64encode((cfg["secret"]+":").encode()).decode()
    headers={"Authorization":"Basic "+auth,"Accept":"application/json","Content-Type":"application/json"}
    if idempotency:headers["Idempotency-Key"]=idempotency
    request=Request(url,data=json.dumps(body).encode() if body is not None else None,headers=headers,method=method)
    try:
        with build_opener(NoRedirect()).open(request,timeout=8) as response:
            if response.geturl()!=url:raise GatewayError("unexpected URL")
            raw=response.read(300001)
        if len(raw)>300000:raise GatewayError("oversize")
        value=json.loads(raw)
        if not isinstance(value,dict):raise GatewayError("invalid response")
        return value
    except Exception as exc:
        # Never persist provider response bodies, card information, keys or exception text.
        raise GatewayError("gateway result unavailable") from None

def confirm(order):
    if not key_valid(order.payment_key):raise GatewayError("invalid payment key")
    return _request(API+"/confirm","POST",{"paymentKey":order.payment_key,
        "orderId":order.order_id,"amount":order.amount_krw},idempotency=order.order_id)

def lookup(order):
    if not key_valid(order.payment_key):raise GatewayError("invalid payment key")
    return _request(API+"/"+quote(order.payment_key,safe="=~"),"GET")

def classify(order,response):
    """Only matching provider identities + unrefunded DONE KRW payments grant access."""
    if not isinstance(response,dict) or not (
        response.get("paymentKey")==order.payment_key and response.get("orderId")==order.order_id and
        type(response.get("totalAmount")) is int and response["totalAmount"]==order.amount_krw and
        response.get("currency")=="KRW" and response.get("type")=="NORMAL"):
        return "mismatch"
    status=response.get("status")
    if status=="DONE" and type(response.get("balanceAmount")) is int and response["balanceAmount"]==order.amount_krw:
        return "approved"
    if status in ("CANCELED","PARTIAL_CANCELED","ABORTED","EXPIRED") or status=="DONE":
        return "revoked"
    return "pending"
