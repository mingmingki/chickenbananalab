"""Dedicated, disabled-by-default snapshot ingress. No trade control or outbound call."""
import json
import os

from django.http import JsonResponse, Http404
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .models import TradeRevenueSnapshot
from . import trade_revenue as protocol


@csrf_exempt  # Server-to-server authentication is HMAC over the entire body, not browser cookies.
@never_cache
@require_POST
def trade_snapshot_ingress(request):
    key = os.environ.get("ABCHICKEND_TRADE_SNAPSHOT_KEY", "")
    if len(key) < 32:
        raise Http404
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
        if length < 1 or length > protocol.MAX_BODY:
            return JsonResponse({"ok":False},status=413)
        body = request.body
        if len(body) != length or len(body) > protocol.MAX_BODY:
            return JsonResponse({"ok":False},status=400)
        if not protocol.signature_ok(body,key,request.headers.get("X-ABCHICKEND-Trade-Signature")):
            return JsonResponse({"ok":False},status=403)
        clean=protocol.validate_snapshot(json.loads(body.decode("utf-8")))
        observed=protocol.parse_time(clean["observed_at"])
    except (protocol.InvalidSnapshot, ValueError, UnicodeError):
        return JsonResponse({"ok":False},status=400)
    checksum=protocol.digest(clean)
    row,created=TradeRevenueSnapshot.objects.get_or_create(observed_at=observed,defaults={"payload":clean,"digest":checksum})
    if not created and row.digest!=checksum:
        return JsonResponse({"ok":False},status=409)
    return JsonResponse({"ok":True,"created":created},status=201 if created else 200)
