"""NICEPAY server-approval sandbox. No production host or legacy Toss keys."""
import base64,hashlib,hmac,json,re
from urllib.parse import urlsplit
from urllib.request import Request,build_opener
from django.conf import settings
from .business_global_sources import NoRedirect

API="https://sandbox-api.nicepay.co.kr/v1/payments"
class GatewayError(Exception):
    pass

def config():
    if getattr(settings,"ABC_STORE_NICE_SANDBOX_ENABLED",False) is not True:
        return None
    client=getattr(settings,"ABC_STORE_NICE_SANDBOX_CLIENT_KEY","")
    secret=getattr(settings,"ABC_STORE_NICE_SANDBOX_SECRET_KEY","")
    origin=getattr(settings,"ABC_STORE_NICE_SANDBOX_ORIGIN","")
    try:
        parsed=urlsplit(origin)
        if not (re.fullmatch(r"S2_[A-Za-z0-9]{16,64}",client) and
                re.fullmatch(r"[A-Za-z0-9]{16,128}",secret) and
                parsed.scheme=="https" and parsed.netloc==getattr(settings,"SITE_DOMAIN","") and
                not (parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password)):
            return None
    except (TypeError,ValueError,AttributeError):
        return None
    return {"client":client,"secret":secret,"origin":origin}

def key_valid(key):
    return isinstance(key,str) and bool(re.fullmatch(r"[A-Za-z0-9]{1,30}",key))

def valid_signature(value,*parts):
    cfg=config()
    if not cfg or not isinstance(value,str) or not re.fullmatch(r"[0-9a-fA-F]{64}",value):
        return False
    if not all(isinstance(p,str) for p in parts):return False
    expected=hashlib.sha256(("".join(parts)+cfg["secret"]).encode()).hexdigest()
    return hmac.compare_digest(expected,value.lower())

def valid_auth(data):
    cfg=config()
    auth=data.get("authToken")
    amount=data.get("amount")
    return bool(cfg and data.get("authResultCode")=="0000" and
                data.get("clientId")==cfg["client"] and key_valid(data.get("tid")) and
                isinstance(auth,str) and re.fullmatch(r"[A-Za-z0-9]{1,40}",auth) and
                isinstance(amount,str) and re.fullmatch(r"[0-9]{1,7}",amount) and
                valid_signature(data.get("signature"),auth,cfg["client"],amount))

def _request(url,method,body=None):
    cfg=config()
    if not cfg:raise GatewayError("NICEPAY sandbox disabled")
    if not (method in ("POST","GET") and url.startswith(API+"/") and key_valid(url[len(API)+1:])):
        raise GatewayError("unapproved API destination")
    auth=base64.b64encode((cfg["client"]+":"+cfg["secret"]).encode()).decode()
    headers={"Authorization":"Basic "+auth,"Accept":"application/json","Content-Type":"application/json"}
    request=Request(url,data=json.dumps(body).encode() if body is not None else None,headers=headers,method=method)
    try:
        with build_opener(NoRedirect()).open(request,timeout=8) as response:
            if response.geturl()!=url:raise GatewayError("unexpected URL")
            raw=response.read(300001)
        if len(raw)>300000:raise GatewayError("oversize")
        value=json.loads(raw)
        if not isinstance(value,dict):raise GatewayError("invalid response")
        return value
    except Exception:
        # Never persist provider response bodies, card information, keys or exception text.
        raise GatewayError("gateway result unavailable") from None

def confirm(order):
    if not key_valid(order.payment_key):raise GatewayError("invalid TID")
    return _request(API+"/"+order.payment_key,"POST",{"amount":order.amount_krw})

def lookup(order):
    if not key_valid(order.payment_key):raise GatewayError("invalid TID")
    return _request(API+"/"+order.payment_key,"GET")

def classify(order,response):
    """Require signed, matching, unrefunded KRW card payment, as documented by NICEPAY."""
    if not isinstance(response,dict) or not (
        response.get("resultCode")=="0000" and response.get("tid")==order.payment_key and
        response.get("orderId")==order.order_id and type(response.get("amount")) is int and
        response["amount"]==order.amount_krw and response.get("currency")=="KRW" and
        isinstance(response.get("payMethod"),str) and response["payMethod"].lower()=="card" and
        isinstance(response.get("ediDate"),str) and 0<len(response["ediDate"])<=60 and
        valid_signature(response.get("signature"),order.payment_key,str(response["amount"]),response["ediDate"])):
        return "mismatch"
    status=response.get("status")
    if status=="paid" and type(response.get("balanceAmt")) is int and response["balanceAmt"]==order.amount_krw:
        return "approved"
    if status in ("cancelled","partialCancelled","failed","expired") or status=="paid":
        return "revoked"
    return "pending"
