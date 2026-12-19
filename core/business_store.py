"""Frozen approved artifacts, test orders, idempotent confirmation and checked delivery."""
import hashlib,re
from django.db import IntegrityError,transaction
from django.db.models import F,Sum
from django.utils import timezone
from .business_digital import CATALOG,check_package,verified_artifact
from .business_digital_models import BusinessDigitalProduct
from .business_store_models import BusinessTestListing,BusinessTestOrder
from . import business_store_gateway as gateway

def owner(user):
    return bool(user.is_authenticated and user.is_active and user.is_superuser)

def ready_product(product):
    return bool(product.state=="approved" and product.approved_at and product.key in CATALOG and verified_artifact(product))

def valid_listing(listing):
    data=bytes(listing.artifact)
    return bool(data and hashlib.sha256(data).hexdigest()==listing.artifact_sha256 and
        check_package(data,listing.product.key,listing.artifact_version))

@transaction.atomic
def prepare_listing(pk):
    product=BusinessDigitalProduct.objects.select_for_update().filter(pk=pk).first()
    if not product or not ready_product(product):return None,False
    return BusinessTestListing.objects.get_or_create(product=product,defaults=dict(
        title=CATALOG[product.key]["title"],price_krw=product.suggested_price_krw,artifact=product.artifact,
        artifact_sha256=product.artifact_sha256,artifact_version=product.artifact_version))

def matches_candidate(listing):
    p=listing.product
    return bool(p.state=="approved" and p.approved_at and p.artifact_sha256==listing.artifact_sha256
                and p.artifact_version==listing.artifact_version and p.suggested_price_krw==listing.price_krw)

@transaction.atomic
def set_listing(pk,enabled):
    listing=BusinessTestListing.objects.select_for_update().select_related("product").get(pk=pk)
    if enabled and not (matches_candidate(listing) and valid_listing(listing)):
        return False
    listing.enabled=enabled;listing.save(update_fields=["enabled"])
    return True

@transaction.atomic
def make_order(pk,user):
    if not owner(user) or not gateway.config():return None,False
    listing=BusinessTestListing.objects.select_for_update().select_related("product").filter(pk=pk,enabled=True).first()
    if not listing or not matches_candidate(listing) or not valid_listing(listing):return None,False
    existing=BusinessTestOrder.objects.filter(listing=listing,buyer=user,state__in=["created","confirming","pending","approved"]).first()
    if existing:return existing,False
    try:
        with transaction.atomic():
            return BusinessTestOrder.objects.create(listing=listing,buyer=user,amount_krw=listing.price_krw),True
    except IntegrityError:
        return BusinessTestOrder.objects.filter(listing=listing,buyer=user,state__in=["created","confirming","pending","approved"]).first(),False

def valid_return(order,order_id,amount,key):
    return (isinstance(amount,str) and bool(re.fullmatch(r"[0-9]{1,7}",amount)) and
            int(amount)==order.amount_krw and order_id==order.order_id and gateway.key_valid(key))

@transaction.atomic
def claim_confirmation(pk,user,order_id,amount,key):
    if not owner(user) or not gateway.config():return None
    order=BusinessTestOrder.objects.select_for_update().select_related("listing__product").filter(pk=pk,buyer=user).first()
    if not order or order.state!="created" or not valid_return(order,order_id,amount,key):
        return None
    if not (order.listing.enabled and matches_candidate(order.listing) and valid_listing(order.listing)):
        return None
    try:
        with transaction.atomic():
            order.payment_key=key;order.state="confirming"
            order.save(update_fields=["payment_key","state","updated_at"])
    except IntegrityError:
        return None
    return order

@transaction.atomic
def apply_result(pk,response):
    order=BusinessTestOrder.objects.select_for_update().get(pk=pk)
    if order.state not in ("confirming","pending","approved"):return False
    result=gateway.classify(order,response)
    if result=="approved":
        order.state="approved";order.approved_at=order.approved_at or timezone.now()
    elif result=="revoked":
        order.state="revoked"
    elif order.state!="approved":
        order.state="pending"
    order.provider_state=result
    order.save(update_fields=["state","provider_state","approved_at","updated_at"])
    return result=="approved"

def verify_order(pk,user,order_id,amount,key):
    order=claim_confirmation(pk,user,order_id,amount,key)
    if not order:return False
    try:response=gateway.confirm(order)
    except gateway.GatewayError:response=None
    # On network ambiguity never confirm repeatedly; reconcile by read-only lookup.
    return apply_result(order.pk,response)

def reconcile(pk,user):
    if not owner(user) or not gateway.config():return False
    order=BusinessTestOrder.objects.filter(pk=pk,buyer=user,state__in=["confirming","pending","approved"]).first()
    if not order or not order.payment_key:return False
    try:response=gateway.lookup(order)
    except gateway.GatewayError:return False
    return apply_result(order.pk,response)

@transaction.atomic
def abandon(pk,user):
    """Only unsubmitted test orders can be discarded; never cancels provider payments."""
    if not owner(user):return False
    return bool(BusinessTestOrder.objects.filter(pk=pk,buyer=user,state="created",payment_key__isnull=True).update(
        state="revoked",provider_state="abandoned",updated_at=timezone.now()))

def download(pk,user):
    # Revalidate payment before every delivery; provider outage or mismatched/canceled
    # status fails closed. No raw card data or payment result returned to client.
    if not reconcile(pk,user):return None
    with transaction.atomic():
        order=BusinessTestOrder.objects.select_for_update().select_related("listing__product").filter(pk=pk,buyer=user,state="approved").first()
        if not order or not valid_listing(order.listing):return None
        BusinessTestOrder.objects.filter(pk=pk).update(downloads=F("downloads")+1,updated_at=timezone.now())
        return bytes(order.listing.artifact),f"abchickend-{order.listing.product.key}-{order.listing.artifact_version}.zip"

def metrics(user):
    orders=BusinessTestOrder.objects.filter(buyer=user)
    return dict(orders=orders.count(),approved=orders.filter(state="approved").count(),
        pending=orders.filter(state__in=["confirming","pending"]).count(),
        downloads=orders.aggregate(n=Sum("downloads"))["n"] or 0,
        simulated=orders.filter(state="approved").aggregate(n=Sum("amount_krw"))["n"] or 0)
