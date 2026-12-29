"""Evidence-only handoff between authorized external connectors and the AI center.

No external network, credentials, posting or sending here. A real connector
checks permissions and records only observed receipts; the queue honors stop.
"""
import hashlib
import re
from urllib.parse import urlsplit
from django.db import transaction
from django.utils import timezone
from .business_company import halted
from .business_company_models import BusinessWorkItem
from .models import BusinessJob
from .business_community_outreach import regional_desk, DESK_LABELS, sync_regional_desks

PREFIX = "community-outreach:"
SLUG = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,100}$")
MAIL_ID = re.compile(r"^[0-9a-fA-F]{12,64}$")
ACTIONS = {
    "published": ("done", "published"),
    "submitted": ("review", "submitted"),
    "sent": ("review", "sent"),
    "reply_sent": ("review", "followup"),
    "received": ("review", "followup"),
    "policy_declined": ("blocked", "policy_declined"),
    "auth_blocked": ("blocked", "auth_blocked"),
    "reconcile": ("review", "reconcile"),
}
TERMINAL = {"published", "policy_declined", "auth_blocked"}
EXCLUDE = {"published", "policy_declined", "auth_blocked", "submitted", "sent", "followup", "reconcile"}

def public_url(value):
    if not isinstance(value, str) or len(value) > 700:
        raise ValueError("a bounded public HTTPS URL is required")
    p = urlsplit(value)
    if p.scheme != "https" or not p.hostname or p.username or p.password:
        raise ValueError("a public HTTPS URL is required")
    if p.hostname in {"localhost", "127.0.0.1"} or "." not in p.hostname:
        raise ValueError("public hostname required")
    if re.search(r"(?:token|secret|password|api[_-]?key|auth|signature)=", p.query, re.I):
        raise ValueError("private/management URL is forbidden")
    return value

def field(event, name, limit, required=True):
    result = event.get(name, "")
    if not isinstance(result, str) or len(result) > limit or (required and not result.strip()):
        raise ValueError("invalid " + name)
    return result.strip()

def queue_snapshot(limit=25):
    enabled = not halted() and BusinessJob.objects.filter(key="agent_distribution", state="active").exists()
    qs = BusinessWorkItem.objects.filter(kind="community_outreach").order_by("priority", "updated_at")
    counts = {}
    candidates = []
    followups = []
    for row in qs:
        p = row.payload or {}
        state = p.get("outreach_state", "unknown")
        counts[state] = counts.get(state, 0) + 1
        item = {"item_key": row.key, "title": row.title, "source_url": row.source_url,
                "state": state, "region": p.get("region", ""), "next_action": str(p.get("next_action", ""))[:1000],
                "publication_url": p.get("publication_url"), "updated_at": row.updated_at.isoformat()}
        if enabled and state not in EXCLUDE and row.status in {"review", "queued", "ready"} and len(candidates) < limit:
            candidates.append(item)
        if enabled and state in {"submitted", "sent", "followup", "reconcile", "published"} and len(followups) < limit:
            followups.append(item)
    return {"enabled": enabled, "counts": counts, "candidates": candidates, "followups": followups,
            "receipts": BusinessWorkItem.objects.filter(kind="outreach_receipt").count(),
            "policy": "Authorized connector only; verify platform and duplicate history. No new external writes while disabled."}

def validate_event(event):
    if not isinstance(event, dict):
        raise ValueError("event must be an object")
    action = field(event, "action", 32)
    if action not in ACTIONS:
        raise ValueError("unknown action")
    channel = field(event, "channel_key", 101)
    if not SLUG.fullmatch(channel):
        raise ValueError("invalid channel_key")
    kind = field(event, "evidence_type", 24)
    evidence = field(event, "evidence", 700)
    if kind == "gmail_message":
        if not MAIL_ID.fullmatch(evidence):
            raise ValueError("invalid Gmail message id")
    elif kind == "public_url":
        public_url(evidence)
    elif kind == "platform_receipt":
        if action not in {"submitted", "auth_blocked", "policy_declined", "reconcile"}:
            raise ValueError("platform receipt is not evidence of a sent email or publication")
        if len(evidence) > 160 or not re.fullmatch(r"[A-Za-z0-9_.:/ -]+", evidence):
            raise ValueError("invalid receipt identifier")
    else:
        raise ValueError("unknown evidence type")
    if action == "published" and kind != "public_url":
        raise ValueError("public publication requires verified public URL")
    if action in {"sent", "reply_sent", "received"} and kind != "gmail_message":
        raise ValueError("mail event requires Gmail message id")
    return {"action": action, "channel_key": channel, "evidence_type": kind, "evidence": evidence,
            "source_url": public_url(field(event, "source_url", 700)),
            "title": field(event, "title", 220), "region": field(event, "region", 80),
            "detail": field(event, "detail", 1200), "next_action": field(event, "next_action", 500, False)}

@transaction.atomic
def record_events(events):
    """Import bounded verified connector receipts, atomically and idempotently."""
    if not isinstance(events, list) or not 1 <= len(events) <= 50:
        raise ValueError("provide 1–50 events")
    items = [validate_event(event) for event in events]
    added = skipped = 0
    for e in items:
        receipt_key = "outreach-receipt:" + hashlib.sha256((e["action"] + "|" + e["evidence_type"] + "|" + e["evidence"]).encode()).hexdigest()
        status, state = ACTIONS[e["action"]]
        receipt, created = BusinessWorkItem.objects.get_or_create(key=receipt_key, defaults={
            "role": "agent_distribution", "kind": "outreach_receipt", "title": e["title"],
            "detail": e["detail"], "source_url": e["source_url"], "status": "done", "priority": 8,
            "payload": {**e, "recorded_at": timezone.now().isoformat(), "spend_krw": 0},
        })
        if not created:
            if (receipt.payload or {}).get("channel_key") != e["channel_key"]:
                raise ValueError("receipt already associated with another channel")
            skipped += 1
            continue
        key = PREFIX + e["channel_key"]
        row, _ = BusinessWorkItem.objects.select_for_update().get_or_create(key=key, defaults={
            "role": "agent_distribution", "kind": "community_outreach", "title": e["title"],
            "source_url": e["source_url"], "status": status, "priority": 3,
        })
        if row.kind != "community_outreach":
            raise ValueError("invalid target work item kind")
        p = dict(row.payload or {})
        previous = p.get("outreach_state")
        preserve_terminal = previous in TERMINAL and previous != state
        if preserve_terminal:
            # A later reply/receipt cannot erase verified publication or a do-not-contact block.
            state, status = previous, row.status
        p.update({"region": p.get("region") or e["region"],
                  "outreach_state": state, "last_receipt_key": receipt_key,
                  "last_receipt_type": e["evidence_type"], "last_receipt_at": timezone.now().isoformat(),
                  "approval_required": False, "paid": False})
        desk = regional_desk(p["region"])
        p.update(regional_desk=desk, regional_desk_label=DESK_LABELS[desk])
        if state == "published" and e["action"] == "published":
            p.update(actual_publication=True, publication_url=e["evidence"])
        elif state != "published":
            p["actual_publication"] = False
        if not preserve_terminal:
            p["next_action"] = e["next_action"]
        p.setdefault("clicks", None)
        p.setdefault("downloads", None)
        p.setdefault("revenue", None)
        row.payload, row.status = p, status
        row.detail = (row.detail + "\n" + e["detail"]).strip()[-6000:]
        row.save(update_fields=["payload", "status", "detail", "updated_at"])
        added += 1
    sync_regional_desks()
    return {"added": added, "duplicate_receipts": skipped}

