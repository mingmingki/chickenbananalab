import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth.decorators import user_passes_test
from django.db.models import F
from django.http import Http404, HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from .mobile_apps import page_apps
from .models import ProgramDownload


# icon/label/features는 /program/download/ 페이지에서만 쓴다(DB에 넣지 않는다).
# app_icon: 새 로고 그림. new: 새로 만든 프로그램(버전 since 이상 파일이 올라온 운영체제만)의 설명과 화면.
# features의 dict는 운영체제마다 말이 다른 줄이다(both = 둘 다 새 버전일 때).
PROGRAM_DEFINITIONS = [
    {
        "slug": "chickenbananalab-cut",
        "name": "ABCHICKEND CUT",
        "description": "영상 편집 프로그램",
        "order": 10,
        "icon": "cut",
        "label": "CUT",
        "app_icon": "core/images/programs/cut.webp",
        "new": {
            "since": 1,
            "requires": {"mac": "macOS 14 이상", "windows": "Windows 10 이상"},
            "shots": {
                "mac": ("core/images/programs/cut-shot.webp", "Mac용 ABCHICKEND CUT 화면"),
                "windows": ("core/images/programs/cut-shot-win.webp", "Windows용 ABCHICKEND CUT 화면"),
            },
            "features": [
                "영상·사진·음악을 여러 줄로 얹고 자르기, 속도 바꾸기, 거꾸로 돌리기",
                "말소리를 듣고 자막을 자동으로 만들기, SRT 자막 넣고 빼기",
                "글자 모양 22가지와 한글 글꼴 18가지",
                "장면 전환·필터·효과·효과음, 모자이크와 화면 속 화면",
                "음악 박자에 맞춰 자르기, 말할 때 음악 줄이기",
                "유튜브·쇼츠·릴스 비율로 4K까지 저장, 워터마크 없음",
            ],
        },
        "features": [],
    },
    {
        "slug": "chickenbananalab-pdf",
        "name": "ABCHICKEND PDF",
        "description": "PDF 뷰어 프로그램",
        "order": 20,
        "icon": "pdf",
        "label": "PDF",
        "app_icon": "core/images/programs/pdf.webp",
        "new": {
            "since": 2,
            "requires": {"mac": "macOS 14 이상", "windows": "Windows 10 이상"},
            "shots": {
                "mac": ("core/images/programs/pdf-shot.webp", "Mac용 ABCHICKEND PDF 2.0 화면"),
                "windows": ("core/images/programs/pdf-shot-win.webp", "Windows용 ABCHICKEND PDF 2.0 화면"),
            },
            "features": [
                "형광펜·밑줄·메모·펜·도형, 서명과 도장 그림 넣기",
                "페이지 순서 바꾸기, 삭제, 회전, 다른 PDF 끼워 넣기",
                "여러 PDF 합치기, 나누기, 용량 줄이기",
                "스캔한 문서의 글자를 읽어 검색되게 만들기 (한글·영어)",
                "암호 걸기·풀기, 워터마크, 쪽 번호",
                "여러 문서를 탭으로 열기, 다크 모드",
            ],
        },
        "features": [
            "페이지 썸네일, 확대·축소, 회전",
            "PDF 안의 글자 검색과 인쇄",
            "원하는 페이지만 뽑아 새 PDF로 저장",
            "페이지를 PNG·JPEG 이미지로 저장",
            "암호가 걸린 PDF 열기",
        ],
    },
    {
        "slug": "chickenbananalab-ss",
        "name": "ABCHICKEND SS",
        "description": "화면 캡처·녹화 프로그램",
        "order": 30,
        "icon": "ss",
        "label": "SS",
        "app_icon": "core/images/programs/ss.webp",
        "new": {
            "since": 2,
            "requires": {"mac": "macOS 14 이상", "windows": "Windows 10 이상"},
            "shots": {
                "mac": ("core/images/programs/ss-shot.webp", "Mac용 ABCHICKEND SS 2.0 화면"),
                "windows": ("core/images/programs/ss-shot-win.webp", "Windows용 ABCHICKEND SS 2.0 화면"),
            },
            "features": [
                "영역·창·전체 화면 캡처, 스크롤되는 긴 화면 이어 붙이기",
                "캡처한 그림에 화살표·글자·번호·모자이크 넣기, 자르기",
                "화면 속 글자를 읽어 복사하기, 색 뽑기",
                "컴퓨터 소리와 마이크를 함께 담는 녹화, 일시 정지",
                "녹화하면서 화면에 그리기, 클릭한 곳 표시",
                "녹화한 영상 앞뒤 자르기, GIF로 저장",
            ],
        },
        "features": [
            "전체 화면, 선택 영역, 창 단위 캡처",
            "전체 화면, 영역, 창 녹화",
            "녹화 중 일시정지·다시 시작",
            "캡처는 PNG·JPG, 녹화는 MP4로 저장",
            "저장 폴더, 이미지 형식, FPS 설정",
        ],
    },
    {
        "slug": "chickenbananalab-zip",
        "name": "ABCHICKEND ZIP",
        "description": "압축파일 생성·해제 프로그램",
        "order": 40,
        "icon": "zip",
        "label": "ZIP",
        "app_icon": "core/images/programs/zip.webp",
        "new": {
            "since": 2,
            "requires": {"mac": "macOS 14 이상", "windows": "Windows 10 이상"},
            "shots": {
                "mac": ("core/images/programs/zip-shot.webp", "Mac용 ABCHICKEND ZIP 2.0 화면"),
                "windows": ("core/images/programs/zip-shot-win.webp", "Windows용 ABCHICKEND ZIP 2.0 화면"),
            },
            "features": [
                "ZIP, 7Z, TAR 계열 등 7가지 형식으로 압축",
                "ZIP, 7Z, RAR, TAR, LZH, CAB, ISO 등 풀기",
                {
                    "mac": "윈도우에서 만든 압축 파일의 깨진 한글 이름 바로잡기",
                    "windows": "예전 압축 파일의 깨진 한글 이름 바로잡기",
                    "both": "예전 압축 파일의 깨진 한글 이름 바로잡기",
                },
                "풀지 않고 안을 보고, 필요한 파일만 꺼내기",
                "암호 압축(AES-256)과 나눠 담기",
                {
                    "mac": "Finder 오른쪽 클릭 메뉴에서 바로 압축·풀기",
                    "windows": "탐색기 오른쪽 클릭 메뉴에서 바로 압축·풀기",
                    "both": "Finder·탐색기 오른쪽 클릭 메뉴에서 바로 압축·풀기",
                },
            ],
        },
        "features": [
            "ZIP, TAR, TGZ, TBZ2 압축 만들기",
            "ZIP, JAR, TAR 계열 압축 풀기",
            "압축 파일 이름으로 폴더를 만들어 풀기",
            "기본 프로그램으로 등록해 더블클릭으로 풀기",
        ],
    },
    {
        "slug": "chickenbananalab-viewer",
        "name": "ABCHICKEND VIEWER",
        "description": "AutoCAD 파일 뷰어",
        "order": 50,
        "icon": "view",
        "label": "VIEW",
        "features": [],
    },
]

ALLOWED_EXTENSIONS = {
    "mac": {".dmg", ".pkg", ".zip"},
    "windows": {".exe", ".msi", ".zip"},
}

MAX_FILE_SIZE = 500 * 1024 * 1024


def _is_staff(user):
    return bool(user.is_authenticated and (user.is_staff or user.is_superuser))


def _ensure_programs():
    programs = []

    for definition in PROGRAM_DEFINITIONS:
        program, _ = ProgramDownload.objects.get_or_create(
            slug=definition["slug"],
            defaults={
                "name": definition["name"],
                "description": definition["description"],
                "order": definition["order"],
            },
        )

        changed = False

        for field in ("name", "description", "order"):
            value = definition[field]
            if getattr(program, field) != value:
                setattr(program, field, value)
                changed = True

        if changed:
            program.save(update_fields=["name", "description", "order", "updated_at"])

        programs.append(program)

    return programs


def _file_payload(file_field, is_public=False, slug="", platform="", download_count=0):
    if not file_field:
        return {
            "has_file": False,
            "ready": False,
            "is_public": False,
            "can_download": False,
            "url": "",
            "download_url": "",
            "filename": "",
            "download_count": 0,
        }

    try:
        url = file_field.url
    except ValueError:
        url = ""

    has_file = bool(url)
    is_public = bool(is_public and has_file)
    can_download = bool(has_file and is_public)

    download_url = ""
    if can_download and slug and platform:
        download_url = reverse(
            "program_download_file",
            kwargs={"slug": slug, "platform": platform},
        )

    return {
        "has_file": has_file,
        "ready": has_file,
        "is_public": is_public,
        "can_download": can_download,
        "url": url,
        "download_url": download_url or url,
        "filename": Path(file_field.name).name,
        "download_count": int(download_count or 0),
    }


def _public_attr(platform):
    return "mac_is_public" if platform == "mac" else "windows_is_public"


def _file_attr(platform):
    return "mac_file" if platform == "mac" else "windows_file"


def _count_attr(platform):
    return "mac_download_count" if platform == "mac" else "windows_download_count"


@require_GET
def program_download_status(request):
    programs = _ensure_programs()

    return JsonResponse({
        "ok": True,
        "is_staff": _is_staff(request.user),
        "programs": [
            {
                "slug": program.slug,
                "name": program.name,
                "description": program.description,
                "mac": _file_payload(
                    program.mac_file,
                    getattr(program, "mac_is_public", False),
                    slug=program.slug,
                    platform="mac",
                    download_count=getattr(program, "mac_download_count", 0),
                ),
                "windows": _file_payload(
                    program.windows_file,
                    getattr(program, "windows_is_public", False),
                    slug=program.slug,
                    platform="windows",
                    download_count=getattr(program, "windows_download_count", 0),
                ),
            }
            for program in programs
        ],
    })


@require_POST
@user_passes_test(_is_staff)
def program_download_upload(request, slug, platform):
    if platform not in ALLOWED_EXTENSIONS:
        return JsonResponse({
            "ok": False,
            "message": "지원하지 않는 운영체제입니다.",
        }, status=400)

    program = ProgramDownload.objects.filter(slug=slug).first()

    if not program:
        _ensure_programs()
        program = ProgramDownload.objects.filter(slug=slug).first()

    if not program:
        return JsonResponse({
            "ok": False,
            "message": "프로그램 정보를 찾을 수 없습니다.",
        }, status=404)

    uploaded_file = request.FILES.get("file")

    if not uploaded_file:
        return JsonResponse({
            "ok": False,
            "message": "업로드할 파일을 선택해 주세요.",
        }, status=400)

    extension = Path(uploaded_file.name).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS[platform]:
        allowed_text = ", ".join(sorted(ALLOWED_EXTENSIONS[platform]))
        return JsonResponse({
            "ok": False,
            "message": f"허용되지 않는 파일입니다. 지원 형식: {allowed_text}",
        }, status=400)

    if uploaded_file.size > MAX_FILE_SIZE:
        return JsonResponse({
            "ok": False,
            "message": "파일 크기는 최대 500MB까지 업로드할 수 있습니다.",
        }, status=400)

    field_name = _file_attr(platform)
    public_field_name = _public_attr(platform)
    old_file = getattr(program, field_name)

    if old_file:
        old_file.delete(save=False)

    setattr(program, field_name, uploaded_file)

    update_fields = [field_name, "updated_at"]
    if hasattr(program, public_field_name):
        # 업로드 직후에는 자동 공개하지 않습니다. 관리자가 별도로 '공개'를 눌러야 합니다.
        setattr(program, public_field_name, False)
        update_fields.insert(1, public_field_name)

    program.save(update_fields=update_fields)

    saved_file = getattr(program, field_name)
    is_public = getattr(program, public_field_name, False)

    return JsonResponse({
        "ok": True,
        "message": f"{program.name} {platform}용 파일을 업로드했습니다. 공개하려면 '공개' 버튼을 눌러 주세요.",
        "file": _file_payload(saved_file, is_public),
    })


@require_POST
@user_passes_test(_is_staff)
def program_download_publish(request, slug, platform):
    if platform not in ALLOWED_EXTENSIONS:
        return JsonResponse({
            "ok": False,
            "message": "지원하지 않는 운영체제입니다.",
        }, status=400)

    program = ProgramDownload.objects.filter(slug=slug).first()

    if not program:
        return JsonResponse({
            "ok": False,
            "message": "프로그램 정보를 찾을 수 없습니다.",
        }, status=404)

    field_name = _file_attr(platform)
    public_field_name = _public_attr(platform)
    target_file = getattr(program, field_name)

    if not target_file:
        return JsonResponse({
            "ok": False,
            "message": "파일이 없어서 공개할 수 없습니다.",
        }, status=400)

    action = request.POST.get("action", "public")
    is_public = action == "public"

    if not hasattr(program, public_field_name):
        return JsonResponse({
            "ok": False,
            "message": "공개/비공개 필드가 아직 적용되지 않았습니다. makemigrations와 migrate를 실행해 주세요.",
        }, status=400)

    setattr(program, public_field_name, is_public)
    program.save(update_fields=[public_field_name, "updated_at"])

    return JsonResponse({
        "ok": True,
        "message": f"{program.name} {platform}용 파일을 {'공개' if is_public else '비공개'} 처리했습니다.",
    })


@require_POST
@user_passes_test(_is_staff)
def program_download_delete(request, slug, platform):
    if platform not in ALLOWED_EXTENSIONS:
        return JsonResponse({
            "ok": False,
            "message": "지원하지 않는 운영체제입니다.",
        }, status=400)

    program = ProgramDownload.objects.filter(slug=slug).first()

    if not program:
        return JsonResponse({
            "ok": False,
            "message": "프로그램 정보를 찾을 수 없습니다.",
        }, status=404)

    field_name = _file_attr(platform)
    public_field_name = _public_attr(platform)
    target_file = getattr(program, field_name)

    if target_file:
        target_file.delete(save=False)
        setattr(program, field_name, None)

    update_fields = [field_name, "updated_at"]
    if hasattr(program, public_field_name):
        setattr(program, public_field_name, False)
        update_fields.insert(1, public_field_name)

    program.save(update_fields=update_fields)

    return JsonResponse({
        "ok": True,
        "message": f"{program.name} {platform}용 파일을 삭제했습니다.",
    })


@require_GET
def program_download_file(request, slug, platform):
    if platform not in ALLOWED_EXTENSIONS:
        raise Http404("지원하지 않는 운영체제입니다.")

    program = ProgramDownload.objects.filter(slug=slug).first()

    if not program:
        raise Http404("프로그램 정보를 찾을 수 없습니다.")

    field_name = _file_attr(platform)
    public_field_name = _public_attr(platform)
    count_field_name = _count_attr(platform)

    target_file = getattr(program, field_name)
    is_public = getattr(program, public_field_name, False)

    if not target_file or not is_public:
        raise Http404("다운로드할 수 없는 파일입니다.")

    try:
        file_url = target_file.url
    except ValueError:
        raise Http404("다운로드할 수 없는 파일입니다.")

    # 실제 파일은 그대로 media/정적 서빙 경로로 리다이렉트하고,
    # 카운트만 원자적으로(F 표현식) 증가시켜 동시 다운로드에도 정확히 집계한다.
    ProgramDownload.objects.filter(pk=program.pk).update(
        **{count_field_name: F(count_field_name) + 1}
    )

    return HttpResponseRedirect(file_url)


# ─────────────────────────────────────────────
#  페이지: 프로그램 다운로드 (/program/download/)
#  2026-12-13까지 홈 카드가 열던 "프로그램 리스트" 팝업을 페이지로 옮겼다.
# ─────────────────────────────────────────────
_VERSION_RE = re.compile(r"[_\-\s]v?(\d+(?:\.\d+){1,3})(?=[_\-.\s]|$)", re.IGNORECASE)


def _version_from_filename(filename):
    match = _VERSION_RE.search(Path(filename or "").stem)
    return f"v{match.group(1)}" if match else ""


def _size_text(file_field):
    try:
        size = file_field.size
    except (OSError, ValueError):
        return ""
    if not size:
        return ""
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f}MB"
    return f"{max(1, round(size / 1024))}KB"


def _platform_note(platform, filename):
    """파일 이름에 적힌 CPU 종류만 알려 준다. 모르면 빈 값."""
    lowered = (filename or "").lower()
    if platform == "mac":
        if "arm64" in lowered:
            return "Apple 실리콘(M1 이후) Mac용"
        if "x86_64" in lowered or "intel" in lowered:
            return "Intel Mac용"
        if "universal" in lowered:
            return "Apple 실리콘·Intel Mac 공용"
        return ""
    if "x64" in lowered or "win64" in lowered:
        return "64비트 Windows용"
    return ""


def _new_edition(definition, platforms):
    """새로 만든 판이 실제로 올라와 있는 운영체제만 그 설명과 화면을 보여 준다."""
    new = definition.get("new")
    if not new:
        return None
    ready = [
        item for item in platforms
        if item["has_file"] and item["version"] and int(item["version"][1:].split(".")[0]) >= new["since"]
    ]
    if not ready:
        return None
    for item in ready:
        item["requires"] = new["requires"][item["platform"]]
        item["is_new"] = True
    which = "both" if len(ready) > 1 else ready[0]["platform"]
    versions = [".".join(item["version"].split(".")[:2]) for item in ready]
    title = f"{'·'.join(item['label'] for item in ready)} {versions[0]}"
    if len(set(versions)) > 1:
        title = " · ".join(f"{item['label']} {version}" for item, version in zip(ready, versions))
    return {
        "title": title,
        "features": [feature if isinstance(feature, str) else feature[which] for feature in new["features"]],
        "shots": [
            {"platform": item["platform"], "label": item["label"], "src": new["shots"][item["platform"]][0], "alt": new["shots"][item["platform"]][1]}
            for item in ready if item["platform"] in new["shots"]
        ],
    }


def _page_platform(program, platform, is_staff):
    file_field = getattr(program, _file_attr(platform))
    payload = _file_payload(
        file_field,
        getattr(program, _public_attr(platform), False),
        slug=program.slug,
        platform=platform,
        download_count=getattr(program, _count_attr(platform), 0),
    )

    if not is_staff and not payload["can_download"]:
        return None

    filename = payload["filename"]
    payload.update({
        "platform": platform,
        "label": "Mac" if platform == "mac" else "Windows",
        "version": _version_from_filename(filename),
        "size": _size_text(file_field) if payload["has_file"] else "",
        "note": _platform_note(platform, filename) if payload["has_file"] else "",
        "accept": ",".join(sorted(ALLOWED_EXTENSIONS[platform])),
    })
    return payload


def program_download_page(request):
    is_staff = _is_staff(request.user)
    definitions = {item["slug"]: item for item in PROGRAM_DEFINITIONS}

    programs = []
    for program in _ensure_programs():
        definition = definitions.get(program.slug, {})
        platforms = [
            item for item in (
                _page_platform(program, "mac", is_staff),
                _page_platform(program, "windows", is_staff),
            ) if item
        ]

        if not platforms:
            continue

        new = _new_edition(definition, platforms)
        programs.append({
            "slug": program.slug,
            "name": program.name,
            "description": program.description,
            "icon": definition.get("icon", "zip"),
            "label": definition.get("label", "APP"),
            "features": definition.get("features", []),
            "app_icon": definition.get("app_icon", ""),
            "new": new,
            "old_platform": next((item["label"] for item in platforms if new and item["has_file"] and not item.get("is_new")), ""),
            "platforms": platforms,
            "download_total": sum(item["download_count"] for item in platforms),
        })

    return render(request, "core/program_download.html", {
        "programs": programs,
        "mobile_apps": page_apps(),
        "is_staff": is_staff,
        "public_program_count": sum(
            1 for item in programs if any(p["can_download"] for p in item["platforms"])
        ),
        "adsense_client": getattr(settings, "ADSENSE_CLIENT", ""),
        "adsense_program_slot": getattr(settings, "ADSENSE_PROGRAM_SLOT", ""),
    })
