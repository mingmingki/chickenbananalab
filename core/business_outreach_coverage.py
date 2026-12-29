"""Read-only country coverage and research rotation; storefront listing is not outreach.
Reference: Apple App Store 175 territories and Store Switch public ISO country-code index
checked 2026-12-29. Actual app availability is measured independently.
"""
import json
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
from urllib.request import Request, build_opener
from django.db import transaction
from django.utils import timezone
from .business_global_sources import NoRedirect

COUNTRIES = {
    "AF": ("Afghanistan", "middle_east_central"),
    "AL": ("Albania", "europe"),
    "DZ": ("Algeria", "north_africa"),
    "AO": ("Angola", "sub_saharan"),
    "AI": ("Anguilla", "latin_america"),
    "AG": ("Antigua & Barbuda", "latin_america"),
    "AR": ("Argentina", "latin_america"),
    "AM": ("Armenia", "middle_east_central"),
    "AU": ("Australia", "oceania"),
    "AT": ("Austria", "europe"),
    "AZ": ("Azerbaijan", "middle_east_central"),
    "BS": ("Bahamas", "latin_america"),
    "BH": ("Bahrain", "middle_east_central"),
    "BB": ("Barbados", "latin_america"),
    "BY": ("Belarus", "europe"),
    "BE": ("Belgium", "europe"),
    "BZ": ("Belize", "latin_america"),
    "BJ": ("Benin", "sub_saharan"),
    "BM": ("Bermuda", "north_america"),
    "BT": ("Bhutan", "south_asia"),
    "BO": ("Bolivia", "latin_america"),
    "BA": ("Bosnia & Herzegovina", "europe"),
    "BW": ("Botswana", "sub_saharan"),
    "BR": ("Brazil", "latin_america"),
    "VG": ("British Virgin Islands", "latin_america"),
    "BN": ("Brunei", "southeast_asia"),
    "BG": ("Bulgaria", "europe"),
    "BF": ("Burkina Faso", "sub_saharan"),
    "KH": ("Cambodia", "southeast_asia"),
    "CM": ("Cameroon", "sub_saharan"),
    "CA": ("Canada", "north_america"),
    "CV": ("Cape Verde", "sub_saharan"),
    "KY": ("Cayman Islands", "latin_america"),
    "TD": ("Chad", "sub_saharan"),
    "CL": ("Chile", "latin_america"),
    "CN": ("China", "east_asia"),
    "CO": ("Colombia", "latin_america"),
    "CG": ("Congo - Brazzaville", "sub_saharan"),
    "CD": ("Congo - Kinshasa", "sub_saharan"),
    "CR": ("Costa Rica", "latin_america"),
    "CI": ("Côte d’Ivoire", "sub_saharan"),
    "HR": ("Croatia", "europe"),
    "CY": ("Cyprus", "europe"),
    "CZ": ("Czechia", "europe"),
    "DK": ("Denmark", "europe"),
    "DM": ("Dominica", "latin_america"),
    "DO": ("Dominican Republic", "latin_america"),
    "EC": ("Ecuador", "latin_america"),
    "EG": ("Egypt", "north_africa"),
    "SV": ("El Salvador", "latin_america"),
    "EE": ("Estonia", "europe"),
    "SZ": ("Eswatini", "sub_saharan"),
    "FJ": ("Fiji", "oceania"),
    "FI": ("Finland", "europe"),
    "FR": ("France", "europe"),
    "GA": ("Gabon", "sub_saharan"),
    "GM": ("Gambia", "sub_saharan"),
    "GE": ("Georgia", "middle_east_central"),
    "DE": ("Germany", "europe"),
    "GH": ("Ghana", "sub_saharan"),
    "GR": ("Greece", "europe"),
    "GD": ("Grenada", "latin_america"),
    "GT": ("Guatemala", "latin_america"),
    "GW": ("Guinea-Bissau", "sub_saharan"),
    "GY": ("Guyana", "latin_america"),
    "HN": ("Honduras", "latin_america"),
    "HK": ("Hong Kong", "east_asia"),
    "HU": ("Hungary", "europe"),
    "IS": ("Iceland", "europe"),
    "IN": ("India", "south_asia"),
    "ID": ("Indonesia", "southeast_asia"),
    "IQ": ("Iraq", "middle_east_central"),
    "IE": ("Ireland", "europe"),
    "IL": ("Israel", "middle_east_central"),
    "IT": ("Italy", "europe"),
    "JM": ("Jamaica", "latin_america"),
    "JP": ("Japan", "east_asia"),
    "JO": ("Jordan", "middle_east_central"),
    "KZ": ("Kazakhstan", "middle_east_central"),
    "KE": ("Kenya", "sub_saharan"),
    "XK": ("Kosovo", "europe"),
    "KW": ("Kuwait", "middle_east_central"),
    "KG": ("Kyrgyzstan", "middle_east_central"),
    "LA": ("Laos", "southeast_asia"),
    "LV": ("Latvia", "europe"),
    "LB": ("Lebanon", "middle_east_central"),
    "LR": ("Liberia", "sub_saharan"),
    "LY": ("Libya", "north_africa"),
    "LT": ("Lithuania", "europe"),
    "LU": ("Luxembourg", "europe"),
    "MO": ("Macao", "east_asia"),
    "MG": ("Madagascar", "sub_saharan"),
    "MW": ("Malawi", "sub_saharan"),
    "MY": ("Malaysia", "southeast_asia"),
    "MV": ("Maldives", "south_asia"),
    "ML": ("Mali", "sub_saharan"),
    "MT": ("Malta", "europe"),
    "MR": ("Mauritania", "sub_saharan"),
    "MU": ("Mauritius", "sub_saharan"),
    "MX": ("Mexico", "latin_america"),
    "FM": ("Micronesia", "oceania"),
    "MD": ("Moldova", "europe"),
    "MN": ("Mongolia", "east_asia"),
    "ME": ("Montenegro", "europe"),
    "MS": ("Montserrat", "latin_america"),
    "MA": ("Morocco", "north_africa"),
    "MZ": ("Mozambique", "sub_saharan"),
    "MM": ("Myanmar (Burma)", "southeast_asia"),
    "NA": ("Namibia", "sub_saharan"),
    "NR": ("Nauru", "oceania"),
    "NP": ("Nepal", "south_asia"),
    "NL": ("Netherlands", "europe"),
    "NZ": ("New Zealand", "oceania"),
    "NI": ("Nicaragua", "latin_america"),
    "NE": ("Niger", "sub_saharan"),
    "NG": ("Nigeria", "sub_saharan"),
    "MK": ("North Macedonia", "europe"),
    "NO": ("Norway", "europe"),
    "OM": ("Oman", "middle_east_central"),
    "PK": ("Pakistan", "south_asia"),
    "PW": ("Palau", "oceania"),
    "PA": ("Panama", "latin_america"),
    "PG": ("Papua New Guinea", "oceania"),
    "PY": ("Paraguay", "latin_america"),
    "PE": ("Peru", "latin_america"),
    "PH": ("Philippines", "southeast_asia"),
    "PL": ("Poland", "europe"),
    "PT": ("Portugal", "europe"),
    "QA": ("Qatar", "middle_east_central"),
    "RO": ("Romania", "europe"),
    "RU": ("Russia", "europe"),
    "RW": ("Rwanda", "sub_saharan"),
    "ST": ("São Tomé & Príncipe", "sub_saharan"),
    "SA": ("Saudi Arabia", "middle_east_central"),
    "SN": ("Senegal", "sub_saharan"),
    "RS": ("Serbia", "europe"),
    "SC": ("Seychelles", "sub_saharan"),
    "SL": ("Sierra Leone", "sub_saharan"),
    "SG": ("Singapore", "southeast_asia"),
    "SK": ("Slovakia", "europe"),
    "SI": ("Slovenia", "europe"),
    "SB": ("Solomon Islands", "oceania"),
    "ZA": ("South Africa", "sub_saharan"),
    "KR": ("South Korea", "east_asia"),
    "ES": ("Spain", "europe"),
    "LK": ("Sri Lanka", "south_asia"),
    "KN": ("St. Kitts & Nevis", "latin_america"),
    "LC": ("St. Lucia", "latin_america"),
    "VC": ("St. Vincent & Grenadines", "latin_america"),
    "SR": ("Suriname", "latin_america"),
    "SE": ("Sweden", "europe"),
    "CH": ("Switzerland", "europe"),
    "TW": ("Taiwan", "east_asia"),
    "TJ": ("Tajikistan", "middle_east_central"),
    "TZ": ("Tanzania", "sub_saharan"),
    "TH": ("Thailand", "southeast_asia"),
    "TO": ("Tonga", "oceania"),
    "TT": ("Trinidad & Tobago", "latin_america"),
    "TN": ("Tunisia", "north_africa"),
    "TR": ("Türkiye", "middle_east_central"),
    "TM": ("Turkmenistan", "middle_east_central"),
    "TC": ("Turks & Caicos Islands", "latin_america"),
    "AE": ("UAE", "middle_east_central"),
    "UG": ("Uganda", "sub_saharan"),
    "UA": ("Ukraine", "europe"),
    "GB": ("United Kingdom", "europe"),
    "US": ("United States", "north_america"),
    "UY": ("Uruguay", "latin_america"),
    "UZ": ("Uzbekistan", "middle_east_central"),
    "VU": ("Vanuatu", "oceania"),
    "VE": ("Venezuela", "latin_america"),
    "VN": ("Vietnam", "southeast_asia"),
    "YE": ("Yemen", "middle_east_central"),
    "ZM": ("Zambia", "sub_saharan"),
    "ZW": ("Zimbabwe", "sub_saharan"),
}
APPS = {
    "6846139109":"calculator", "6850429385":"compressor", "6847222019":"cleaner",
    "6849810116":"camera", "6852311258":"english", "6851550390":"hangul", "6840839326":"chess",
    "6852885685":"pdf", "6852309766":"notes",
}
REFERENCE = "https://developer.apple.com/help/app-store-connect/manage-your-apps-availability/manage-availability-for-your-app-on-the-app-store"
CODE_INDEX = "https://storeswitcher.com/app-store-storefront-ids"
MOBILE_HOLD = {"CN"}  # Existing owner decision, not a claim about actual storefront status.
MAX_LOOKUPS = 15
MAX_RESEARCH_FOCUS = 25
DESK_ORDER = ("southeast_asia","sub_saharan","north_africa","east_asia","south_asia",
              "middle_east_central","europe","north_america","latin_america","oceania")
PREFERRED = "PH ID VN MY TH SG KE NG ZA GH EG MA DZ KR JP TW IN PK LK AE SA TR GB DE FR US CA BR MX AU NZ".split()
PREFERRED_RANK = {code:i for i,code in enumerate(PREFERRED)}
COVERAGE_KEY = "community-outreach:country-coverage:v4"
CHANNEL_COUNTRIES = {
    "yugatech":"PH","techdrivers":"KE","bandwidthblog":"ZA","droidguy":"PH",
    "devmode":"ID","sidehub":"MY","mado":"JP","smartphone_my":"MY",
    "businesstech_ng":"NG","techwoof":"KE","techreviewafrica":"GH",
    "majorgeeks":"US","stuff":"ZA","mamibebe":"KR","eommappa":"KR","youngyunara":"KR",
}

def blank_country(code):
    name,desk=COUNTRIES[code]
    return {"country":code,"name":name,"desk":desk,"mobile_policy":"hold" if code in MOBILE_HOLD else "check",
            "last_lookup_attempt":None,"last_lookup_success":None,"last_focus_assigned":None,
            "lookup_state":"policy_hold" if code in MOBILE_HOLD else "not_checked",
            "apps":{key:{"state":"unverified"} for key in APPS},"outreach_channels":0,
            "outreach_research_state":"not_verified","last_outreach_evidence":None}

def lookup_url(code):
    if code not in COUNTRIES or code in MOBILE_HOLD:
        raise ValueError("country outside mobile lookup scope")
    return "https://itunes.apple.com/lookup?id="+",".join(APPS)+"&country="+code.lower()

def fetch_storefront(code):
    url=lookup_url(code)
    req=Request(url,headers={"User-Agent":"ABCHICKEND-RegionalAvailability/1.0","Accept":"application/json"})
    with build_opener(NoRedirect()).open(req,timeout=8) as resp:
        if resp.geturl()!=url:
            raise ValueError("unexpected redirect")
        data=resp.read(500001)
    if len(data)>500000:
        raise ValueError("response too large")
    return data

def parse_lookup(code,data):
    if code not in COUNTRIES or code in MOBILE_HOLD:
        raise ValueError("country not eligible")
    response=json.loads(data)
    if not isinstance(response,dict) or not isinstance(response.get("results"),list) or not isinstance(response.get("resultCount"),int):
        raise ValueError("invalid lookup response")
    results={key:{"state":"not_returned"} for key in APPS}
    for app in response["results"][:100]:
        if not isinstance(app,dict):
            continue
        key=str(app.get("trackId"))
        if key not in APPS:
            continue
        url=str(app.get("trackViewUrl",""))
        parsed=urlsplit(url)
        parts=parsed.path.strip("/").split("/")
        valid=(parsed.scheme=="https" and parsed.netloc=="apps.apple.com" and parts and
               parts[0].lower()==code.lower() and parts[-1]=="id"+key and
               str(app.get("sellerName","")).casefold()=="minki park" and
               (str(app.get("trackName","")).casefold().startswith("abchickend")
                or (key=="6852311258" and app.get("bundleId")=="com.abchickend.english")))
        if not valid:
            if results[key]["state"]!="listed":
                results[key]={"state":"unverified"}
            continue
        result={"state":"listed","url":"https://apps.apple.com/"+code.lower()+"/app/id"+key,
                "name":str(app.get("trackName"))[:100]}
        if isinstance(app.get("price"),(int,float)) and not isinstance(app.get("price"),bool):
            result["initial_store_price"]=app["price"]
            result["currency"]=str(app.get("currency",""))[:3]
        results[key]=result
    return results

def _lookup(code):
    try:
        return code,parse_lookup(code,fetch_storefront(code)),None
    except (OSError,ValueError,TypeError,AttributeError):
        return code,None,"lookup_error"

def choose_countries(rows, field, limit, mobile=False):
    """Fair rotation: each desk gets a slot before one desk gets another."""
    eligible=[code for code in rows if code in COUNTRIES and not (mobile and code in MOBILE_HOLD)]
    chosen=[]
    # Finish a first complete pass before repeating any previously assigned market.
    for unseen in (True,False):
        by_desk={key:[] for key in DESK_ORDER}
        for code in eligible:
            if code not in chosen and (not bool(rows[code].get(field)))==unseen:
                by_desk[COUNTRIES[code][1]].append(code)
        for cs in by_desk.values():
            cs.sort(key=lambda code:(0 if mobile and rows[code].get("lookup_state")=="lookup_error" else 1,
                                     rows[code].get(field) or "",PREFERRED_RANK.get(code,1000),code))
        while len(chosen)<limit and any(by_desk.values()):
            for desk in DESK_ORDER:
                if by_desk[desk] and len(chosen)<limit:
                    chosen.append(by_desk[desk].pop(0))
    return chosen

def evidence_counts(rows):
    from .business_company_models import BusinessWorkItem
    for row in rows.values():
        row.update(outreach_channels=0,outreach_research_state="not_verified",last_outreach_evidence=None,
                   published_verified=0)
    for key,source,status,payload,updated in BusinessWorkItem.objects.filter(kind="community_outreach").values_list("key","source_url","status","payload","updated_at"):
        p=payload or {}
        code=p.get("country_code") or CHANNEL_COUNTRIES.get(key.removeprefix("community-outreach:"))
        if code not in rows:
            continue
        row=rows[code]
        row["outreach_channels"]+=1
        if source and p.get("outreach_state") in ("draft","rule_review"):
            row["outreach_research_state"]="channel_evidence_present"
            row["last_outreach_evidence"]=max(row.get("last_outreach_evidence") or "",p.get("source_checked_at") or updated.isoformat())
        if p.get("outreach_state")=="published" and p.get("actual_publication") is True and p.get("publication_url"):
            row["published_verified"]+=1

def summarize(rows, focus):
    stats={}
    for desk in DESK_ORDER:
        local=[row for row in rows.values() if row["desk"]==desk]
        stats[desk]={"markets":len(local),"lookup_success":sum(bool(r.get("last_lookup_success")) for r in local),
                     "with_channel_evidence":sum(r["outreach_research_state"]=="channel_evidence_present" for r in local),
                     "mobile_hold":sum(r["mobile_policy"]=="hold" for r in local),
                     "listed_apps":sum(sum(a.get("state")=="listed" for a in r["apps"].values()) for r in local),
                     "focus":[c for c in focus if COUNTRIES[c][1]==desk]}
    return {"reference_markets":len(rows),"lookup_success":sum(v["lookup_success"] for v in stats.values()),
            "mobile_hold":len(MOBILE_HOLD),"with_channel_evidence":sum(v["with_channel_evidence"] for v in stats.values()),
            "listed_app_market_pairs":sum(v["listed_apps"] for v in stats.values()),"desks":stats,
            "research_focus":focus,"external_writes":0}

def scan_country_coverage(now=None):
    """Daily 15 public batched lookups, 25 rotating research assignments, no posting."""
    from .business_company import halted
    from .business_company_models import BusinessWorkItem
    from .models import BusinessJob
    now=now or timezone.now()
    if halted() or not BusinessJob.objects.filter(key="agent_distribution",state="active").exists():
        return {"paused":True}
    day=timezone.localdate(now).isoformat()
    run_key="community-outreach:country-scan:"+day
    with transaction.atomic():
        current,_=BusinessWorkItem.objects.get_or_create(key=COVERAGE_KEY,defaults={
            "role":"agent_distribution","kind":"outreach_coverage","title":"국가별 앱 출시·홍보 조사 현황",
            "status":"queued","priority":4,"source_url":REFERENCE,
            "payload":{"countries":{code:blank_country(code) for code in COUNTRIES}}})
        run,created=BusinessWorkItem.objects.get_or_create(key=run_key,defaults={
            "role":"agent_distribution","kind":"outreach_country_scan","title":"국가별 순환 조회 "+day,
            "status":"queued","priority":8,"payload":{"external_writes":0}})
        if not created:
            return dict((current.payload or {}).get("summary") or {},already_scanned=True)
        previous=(current.payload or {}).get("countries") or {}
        rows={code:{**blank_country(code),**previous.get(code,{})} for code in COUNTRIES}
        for code,row in rows.items():
            row.update(country=code,name=COUNTRIES[code][0],desk=COUNTRIES[code][1],
                       mobile_policy="hold" if code in MOBILE_HOLD else "check")
            if code in MOBILE_HOLD:
                row["lookup_state"]="policy_hold"
        focus=choose_countries(rows,"last_focus_assigned",MAX_RESEARCH_FOCUS)
        lookups=choose_countries(rows,"last_lookup_attempt",MAX_LOOKUPS,mobile=True)
        for code in focus:
            rows[code]["last_focus_assigned"]=now.isoformat()
        for code in lookups:
            rows[code]["last_lookup_attempt"]=now.isoformat()
    with ThreadPoolExecutor(max_workers=3) as pool:
        for code,apps,error in pool.map(_lookup,lookups):
            if error:
                rows[code]["lookup_state"]=error  # Retain prior success evidence and its date.
            else:
                rows[code].update(apps=apps,lookup_state="checked",last_lookup_success=now.isoformat())
    evidence_counts(rows)
    summary=summarize(rows,focus)
    summary.update(checked_this_run=len(lookups),lookup_errors=sum(rows[c]["lookup_state"]=="lookup_error" for c in lookups),
                   source_reference=REFERENCE,code_index=CODE_INDEX,updated_at=now.isoformat())
    detail=("Apple 기준 "+str(len(rows))+"개 국가·지역 | 앱 조회 성공 "+str(summary["lookup_success"])+"곳 | "
            +"홍보 채널 근거 "+str(summary["with_channel_evidence"])+"곳 | 오늘 조사 배정 "+str(len(focus))+"곳. "
            +"앱 조회와 홍보 완료는 별개. 실제 제품별 출시 범위 및 판매는 개별 확인. "
            +"오늘 조사 대상: "+", ".join(focus))
    with transaction.atomic():
        current.detail=detail
        current.payload={"countries":rows,"summary":summary}
        current.save(update_fields=["detail","payload","updated_at"])
        run.status="done"
        run.detail=detail
        run.payload=summary
        run.save(update_fields=["status","detail","payload","updated_at"])
    return summary
