"""No-cost, bounded product prototyping from own measured demand. No uploads or commerce."""
import hashlib, json, re
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from .calc_models import CalcDailyStat, FormDownloadStat
from .business_digital_models import BusinessDigitalProduct
from .business_company_models import BusinessWorkItem

VERSION='1.1.0'
ASSETS=Path(__file__).parent/'digital_templates'
CATALOG={
 'budget-compare':dict(title='현장 실행예산 비교 도구',audience='공사·공무·현장 원가 담당자',
    hypothesis='같은 물량 기준 계획 단가와 비교 단가를 입력하면 금액 차이를 확인할 수 있다. 기존 계산기 사용은 관심 신호이며 유료 수요나 실제 계약가격은 아니다.',
    signal='calculator_uses',sources=['concrete','formwork','rebar-weight','earthwork'], price=6600,mode='budget',
    fields=[['item','공종·항목','text'],['unit','단위','text'],['qty','비교 수량','quantity'],['plan','계획 단가(원)','rate'],['actual','비교 단가(원)','rate'],['memo','근거·비고','text']],
    note='계획/비교 금액 = 같은 수량 × 각 단가(원). 행별 원 단위 반올림, 차액 = 비교 − 계획. 세금·간접비·실제 계약조건은 자동 반영하지 않음.'),
 'progress-log':dict(title='주간 공정·실적 기록 도구',audience='현장 공사관리·공정관리 담당자',
    hypothesis='작업일보와 주간공정 기록 수요를 수작업 입력·출력 도구로 확인한다. 양식 다운로드는 유료 구매 의사가 아니다.',
    signal='form_downloads',sources=['daily-report','weekly-schedule','meeting-minutes'],price=6600,mode='progress',
    fields=[['item','공종·작업','text'],['location','위치','text'],['unit','단위','text'],['plan','계획 수량','quantity'],['actual','실적 수량','quantity'],['memo','원인·조치','text']],
    note='행별 실적 ÷ 계획(%)만 계산. 계획이 0이거나 누락되면 미확인. 서로 다른 단위의 물량을 합산하지 않음.'),
 'inspection-log':dict(title='자재·검측 조치 추적 도구',audience='현장 품질·자재 검수 담당자',
    hypothesis='자재 검수·검측 양식 이용을 근거로 증빙·조치 상태의 기록 도구를 시험한다. 자동 품질 판정이나 법정 검측을 대체하지 않는다.',
    signal='form_downloads',sources=['material-inspection','inspection-request','rebar-inspection'],price=6600,mode='inspection',
    fields=[['item','자재·검측 항목','text'],['location','위치·로트','text'],['evidence','도면·사진·서류 참조','text'],['status','조치 상태','status'],['owner','담당','text'],['memo','추가 조치','text']],
    note='사용자가 입력한 조치 상태만 집계한다. 품질 승인·안전성·법적 적합 판정을 하지 않음.'),
 'household-budget':dict(title='가계 월간 예산·지출 기록 도구',audience='가계 예산을 직접 정리하려는 개인·가족',
    hypothesis='생활비 항목별 계획액과 실제 지출을 비교하는 오프라인 도구. 일반 소비자 시장 가설이며 자체 유료 수요는 아직 미확인.',
    signal='unverified',sources=[],price=6600,mode='ledger',
    fields=[['item','지출 항목','text'],['plan','예산(원)','rate'],['actual','실제 지출(원)','rate'],['memo','비고','text']],
    note='입력한 항목별 예산·지출을 원 단위로 반올림해 합산. 차액 = 실제 지출 − 예산. 자동 계좌 연동·재무 상담 없음.'),
 'study-tracker':dict(title='주간 학습 목표·실적 기록 도구',audience='학생·학부모·자기계발 학습자',
    hypothesis='과목별 목표와 학습 실적을 기록하는 오프라인 도구. 교육 시장 가설이며 자체 유료 수요는 아직 미확인.',
    signal='unverified',sources=[],price=6600,mode='progress',
    fields=[['item','과목·활동','text'],['unit','단위(분/문제/쪽)','text'],['plan','목표','quantity'],['actual','실적','quantity'],['memo','다음 할 일','text']],
    note='행별 실적 ÷ 목표(%)를 계산. 목표가 0이거나 누락되면 미확인. 서로 다른 단위는 합산하지 않음.'),
 'seller-inventory':dict(title='소규모 판매자 재고 기록 도구',audience='소상공인·온라인 판매자',
    hypothesis='상품별 기초 수량과 입·출고를 직접 기록하는 오프라인 도구. 소상공인 시장 가설이며 자체 유료 수요는 아직 미확인.',
    signal='unverified',sources=[],price=6600,mode='inventory',
    fields=[['item','상품명·SKU','text'],['unit','단위','text'],['opening','기초 재고','quantity'],['incoming','입고','quantity'],['outgoing','출고','quantity'],['memo','비고','text']],
    note='행별 잔여 재고 = 기초 + 입고 − 출고. 음수는 입력·실물 재고 확인 필요. 서로 다른 단위의 수량은 합산하지 않음. 쇼핑몰·회계 자동 연동 없음.'),
}

def demand_snapshot(key,now=None):
    config=CATALOG[key]
    end=timezone.localdate(now or timezone.now())
    start=end-timedelta(days=29)
    if config['signal']=='unverified':
        return dict(kind='unverified',start=start.isoformat(),end=end.isoformat(),counts={},total=None)
    ids=config['sources']
    if config['signal']=='form_downloads':
        rows=FormDownloadStat.objects.filter(form__in=ids,day__range=(start,end)).values('form').annotate(n=Sum('count'))
        counts={r['form']:r['n'] for r in rows}
    else:
        rows=CalcDailyStat.objects.filter(tool__in=ids,day__range=(start,end)).values('tool').annotate(n=Sum('uses'))
        counts={r['tool']:r['n'] for r in rows}
    return dict(kind=config['signal'],start=start.isoformat(),end=end.isoformat(),counts=counts,
                total=sum(counts.values()) if counts else None)

def propose(key,*,require_signal=False,now=None):
    if key not in CATALOG:return None,False
    config=CATALOG[key]; signal=demand_snapshot(key,now)
    if require_signal and not (signal['total'] or 0)>0:return None,False
    return BusinessDigitalProduct.objects.get_or_create(key=key,defaults=dict(
        title=config['title'],audience=config['audience'],hypothesis=config['hypothesis'],
        demand=signal,suggested_price_krw=config['price']))

def prepare_products(max_new=1):
    """Only positive real counters trigger automatic candidates. One per run, one per catalog item."""
    if max_new<=0:return 0
    eligible=[]
    for key in CATALOG:
        if BusinessDigitalProduct.objects.filter(key=key).exists():continue
        signal=demand_snapshot(key)
        if (signal['total'] or 0)>0:
            # Separate signal types; prioritize direct form downloads, then calculator-use proxy.
            eligible.append((signal['kind']!='form_downloads',-signal['total'],key))
    created=0
    for _,__,key in sorted(eligible):
        _,new=propose(key,require_signal=True)
        created+=int(new)
        if created>=min(max_new,1):break
    return created

def config_bytes(key):
    c=CATALOG[key]
    config={k:c[k] for k in ('title','mode','fields','note')}
    config.update(key=key,version=VERSION)
    return ('window.ABC_CONFIG = '+json.dumps(config,ensure_ascii=True,sort_keys=True)+';\n').encode()

def package(key):
    if key not in CATALOG:raise ValueError('unknown product')
    c=CATALOG[key]
    files={name:(ASSETS/name).read_bytes() for name in ('index.html','app.js','style.css')}
    files['config.js']=config_bytes(key)
    files['README.txt']=(c['title']+' v'+VERSION+'\nABCHICKEND\n\nZIP 전체 압축을 풀고 index.html을 브라우저로 여세요. 인터넷 연결 불필요. 원본 입력자료를 서버로 전송하지 않습니다.\n행을 추가하고 입력한 뒤 JSON 저장으로 백업하세요. 브라우저를 닫기 전 반드시 파일을 저장해야 합니다. JSON 불러오기는 동일 제품 파일만 지원합니다. 인쇄/PDF는 브라우저 기능입니다.\n'+c['note']+'\n입력자료와 계산 결과를 실제 사용 목적에 맞게 독립적으로 검증하세요.\n').encode('utf-8')
    manifest=dict(product=key,version=VERSION,files={n:hashlib.sha256(b).hexdigest() for n,b in files.items()})
    files['manifest.json']=json.dumps(manifest,sort_keys=True,ensure_ascii=True,indent=2).encode()
    out=BytesIO()
    with ZipFile(out,'w',compression=ZIP_DEFLATED) as z:
        for name,body in sorted(files.items()):
            info=ZipInfo(name,date_time=(2026,1,1,0,0,0));info.compress_type=ZIP_DEFLATED;z.writestr(info,body)
    data=out.getvalue()
    if len(data)>300000 or not check_package(data,key,VERSION):raise ValueError('package validation failed')
    return data

def check_package(data,key,version):
    if not isinstance(data,bytes) or not data or len(data)>300000:return False
    expected={'index.html','app.js','style.css','config.js','README.txt','manifest.json'}
    try:
        with ZipFile(BytesIO(data)) as z:
            if set(z.namelist())!=expected or len(z.namelist())!=len(expected):return False
            if any(i.file_size>200000 for i in z.infolist()):return False
            if z.testzip() is not None:return False
            m=json.loads(z.read('manifest.json'))
            if m['product']!=key or m['version']!=version or set(m['files'])!=expected-{'manifest.json'}:return False
            return all(hashlib.sha256(z.read(n)).hexdigest()==digest for n,digest in m['files'].items())
    except (ValueError,TypeError,KeyError,OSError,RuntimeError,EOFError):
        return False
    except Exception:
        return False

@transaction.atomic
def build_product(pk):
    obj=BusinessDigitalProduct.objects.select_for_update().get(pk=pk)
    if obj.state!='draft' or obj.key not in CATALOG:return False
    data=package(obj.key)
    obj.artifact=data;obj.artifact_sha256=hashlib.sha256(data).hexdigest()
    obj.artifact_version=VERSION;obj.state='review'
    obj.save(update_fields=['artifact','artifact_sha256','artifact_version','state','updated_at'])
    BusinessWorkItem.objects.get_or_create(key=f'digital-review:{obj.pk}',defaults=dict(
        role='agent_quality',kind='digital_product',title=('디지털 상품 검수: '+obj.title)[:240],
        detail='원본 ZIP이 준비되었습니다. 상품 제작실에서 직접 다운로드하여 계산·입력·저장·인쇄, 사용권과 가격을 검토한 다음 판매 준비 승인하십시오. 아직 공개·판매하지 않았습니다.',
        status='review',priority=2,payload={'digital_product_id':obj.pk}))
    return True

def build_next():
    obj=BusinessDigitalProduct.objects.filter(state='draft').order_by('created_at','pk').first()
    return int(bool(obj and build_product(obj.pk)))

def verified_artifact(obj):
    data=bytes(obj.artifact)
    return bool(data and hashlib.sha256(data).hexdigest()==obj.artifact_sha256 and check_package(data,obj.key,obj.artifact_version))

def listing_text(obj):
    """Private, factual seller brief after human review; no remote submission."""
    if obj.state!='approved' or not obj.approved_at or obj.key not in CATALOG:
        return ''
    c=CATALOG[obj.key]
    feature={
      'budget-compare':'동일 물량 기준 계획 단가·비교 단가를 입력하여 행별 금액과 차액을 합산합니다.',
      'progress-log':'공종·위치별 계획과 실적 수량을 입력해 행별 실적률과 계획 도달 건수를 확인합니다.',
      'inspection-log':'자재·검측 항목과 증빙 참조, 담당자, 조치 상태를 입력하고 상태별 건수를 확인합니다.',
      'household-budget':'항목별 예산과 실제 지출을 입력하여 전체 금액과 차액을 확인합니다.',
      'study-tracker':'과목별 학습 목표와 실적을 입력하여 달성률과 목표 도달 건수를 확인합니다.',
      'seller-inventory':'상품별 기초 재고와 입·출고를 기록하여 잔여 재고와 음수 재고 확인 항목을 표시합니다.',
    }[obj.key]
    return chr(10).join([
      'ABCHICKEND '+obj.title+' v'+obj.artifact_version,
      '대상: '+obj.audience,
      '제공 기능: '+feature,
      '제공 파일: ZIP(오프라인 HTML 화면, JS·CSS, 설정, 사용설명서, 파일 해시 목록). 압축 해제 후 데스크톱 브라우저에서 index.html을 여세요. JSON 저장·불러오기, 브라우저 인쇄 지원.',
      '유의사항: '+c['note']+' 입력과 결과를 직접 확인하십시오.',
      '판매 준비 가격: '+format(obj.suggested_price_krw,',')+'원. 현재 승인된 내부 소개 초안이며 결제·다운로드 제공·환불 조건은 판매 채널 연결 후 확정됩니다.'])
