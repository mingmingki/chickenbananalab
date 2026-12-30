# ACadSharp DWG save POC

격리된 저장 가능성 시험이다. ChickenBananaCAD 운영 코드, 저장 endpoint, 서버,
ODA 경로와 연결하지 않는다. 원본 DWG와 LibreDWG writer는 수정하지 않는다.

## 실행

```sh
DOTNET_CLI_HOME=/private/tmp/dotnet-cli-home \
  /private/tmp/dotnet-acadsharp/dotnet run --project CblAcadSharpPoc.csproj -- \
  input.dwg /private/tmp/acadsharp-save-test/output_ACADSHARP_AC1018.dwg AC1018
```

`AC1018`은 ACadSharp의 AutoCAD 2004 계열 출력 버전이다. CLI는 입력·출력 경로가
같으면 거부하고, 출력 임시 파일 작성 → ACadSharp 재판독 → `File.Move` 순서로
Save As를 수행한다. 출력 lock, 900초 대기 제한, 빈/비정상 파일 거부, 실패 임시
파일 삭제, 입력 SHA-256 기록을 포함한다.

실제 5개 도면의 독립 검증은 `/private/tmp/acadsharp-save-test/`에 보관한다.
`dwgread`는 저장하지 않고 저장본 재판독 비교에만 사용했다.

## Local Save As integration

The project-local Django integration is disabled unless
`CBLCAD_FREE_DWG_LOCAL=1` is explicitly set. It uses the fixed local runtime
at `tools/cbl_acadsharp_poc/runtime/CblAcadSharpPoc`; it does not download or
build per request and never falls back to ODA. Rebuild it with:

```sh
ACADSHARP_SOURCE_ROOT=/private/tmp/ACadSharp-3.6.51-poc \
  ./tools/cbl_acadsharp_poc/build_runtime.sh
```

Reproducible setup (2026-09-30 rebuild; `/private/tmp` is wiped on reboot, so
keep the SDK and fork outside it):

```sh
# .NET 9 SDK, user-local (no sudo)
curl -sSL https://dot.net/v1/dotnet-install.sh -o dotnet-install.sh
bash dotnet-install.sh --channel 9.0 --install-dir "$HOME/.dotnet" --no-path

# ACadSharp v3.6.51 + this repo's REGION/MINSERT patch
git clone https://github.com/DomCR/ACadSharp.git ~/chickenbanana-work/_build/ACadSharp-3.6.51-cbl
git -C ~/chickenbanana-work/_build/ACadSharp-3.6.51-cbl checkout 219e5fc4a6def2b2d22fbbc1c2597d8e588df6c8
git -C ~/chickenbanana-work/_build/ACadSharp-3.6.51-cbl submodule update --init --recursive
./tools/cbl_acadsharp_poc/apply_acadsharp_region_minsert_patch.sh ~/chickenbanana-work/_build/ACadSharp-3.6.51-cbl
```

Build from a clean copy of `CblAcadSharpPoc.csproj` + the `.cs` files: stale
`obj/` output in this folder is compiled in again and fails with duplicate
assembly attributes. After a rebuild, compare old vs new runtime output on
real drawings (`--metadata`, `--dxf` and an empty-ops save) before committing.

### 런타임 파일은 git이 아니라 GitHub Release에 둔다

`runtime/*/CblAcadSharpPoc.bin`(각 약 70MB)은 git에 넣지 않는다(2026-10-05까지
빌드할 때마다 저장소가 약 150MB씩 커졌다). `runtime/RUNTIME.json`이 릴리스 이름과
플랫폼별 SHA-256을 적고, `fetch_runtime.py`가 체크섬이 다른 파일만 내려받아 검증한 뒤
바꾼다(다르면 설치된 파일을 그대로 둔다).

```sh
./tools/cbl_acadsharp_poc/fetch_runtime.py            # 이 컴퓨터용
./tools/cbl_acadsharp_poc/fetch_runtime.py all        # 두 플랫폼 모두
```

새 런타임을 내보낼 때: 두 플랫폼을 빌드해 `runtime/*/`에 넣고 비교한 뒤,

```sh
cp runtime/linux-x64/CblAcadSharpPoc.bin /tmp/CblAcadSharpPoc-linux-x64.bin
cp runtime/macos-arm64/CblAcadSharpPoc.bin /tmp/CblAcadSharpPoc-macos-arm64.bin
gh release create acadsharp-runtime-YYYYMMDD /tmp/CblAcadSharpPoc-*.bin --title ... --notes ...
```

`RUNTIME.json`의 release와 sha256을 고쳐 커밋한다(`core/test_acadsharp_runtime_manifest.py`가
설치된 파일과 목록이 다르면 실패한다). 서버 배포는 `git merge` 다음에
`tools/cbl_acadsharp_poc/fetch_runtime.py linux-x64`를 실행한다.

The Save As endpoint is `/api/cblcad/free-dwg-save/`. It accepts an uploaded
original DWG and a JSON `ops` array, writes a temporary AC1018 file, rereads
it with LibreDWG, and returns it only after REGION/MINSERT validation.

## 라이선스와 API 기준

- ACadSharp 공식 `v3.6.51` source ProjectReference, commit
  `219e5fc4a6def2b2d22fbbc1c2597d8e588df6c8`, MIT. 원문은
  `ThirdParty/ACadSharp-LICENSE.txt`.
- 공식 호환표상 DWG writer는 AC1014, AC1015, AC1018, AC1024, AC1027, AC1032를
  지원하며 AC1021은 지원하지 않는다.
- 이 POC의 대상은 AC1018 하나이며, 지원되지 않은 버전을 강제로 지정하지 않는다.

## 판정 원칙

ACadSharp 자기 재판독만으로 성공 처리하지 않는다. 저장본은 LibreDWG `dwgread`
JSON과 기존 격리 무료 compact 열기 경로로도 재판독한다. REGION·문자·블록·형상
손실이 하나라도 확인되면 기존 저장 버튼에 연결하지 않는다.

## REGION fork POC

`/private/tmp/ACadSharp-3.6.51-poc`의 격리 fork에서만 REGION writer를 시험한다.
AC1018 version 2 modeler payload에 대해 reader가 원본 raw ACIS bytes와 block/version을
보존하고, writer가 그 raw payload를 같은 block 구조로 기록한다. payload가 없으면
writer는 실패하며 Region을 조용히 생략하지 않는다. 이 fork는 프로젝트 밖에 있고
커밋·push되지 않는다.

MINSERT는 실제 DWG object type이 MINSERT일 때만 `WasReadAsMInsert`를 설정한다.
따라서 1x1 MINSERT의 배열 필드·spacing을 보존하고, 새 1x1 Insert는 일반 INSERT로
남는다. 재현용 패치는 `acadsharp-region-minsert.patch`, 적용 스크립트는
`apply_acadsharp_region_minsert_patch.sh`이다.

## 코드페이지 밖 문자 (`acadsharp-unicode-escape.patch`)

AC1018 문자열은 도면 코드페이지로 저장된다. ANSI_1252 도면의 한글처럼 코드페이지에
없는 문자는 원래 `?`로 바뀌었다. 이 패치는 AutoCAD와 같이 `\U+XXXX`로 쓰고, DWG를
읽을 때 다시 문자로 푼다(DXF는 서버 열기 API가 푼다). XRECORD·확장데이터 문자열은
문자열마다 코드페이지를 적으므로 따로 다룬다(`acadsharp-xdata-codepage.patch`). U+FFFD(읽기 실패 표시)와
BMP 밖 문자도 `?`로 남는다. 같은 적용 스크립트가 패치들을 차례로 적용한다.

## XRECORD·확장데이터 문자열 (`acadsharp-xrecord-text.patch`)

AC1018의 XRECORD·확장데이터 문자열은 길이(바이트 수)와 코드페이지 순번을 함께
저장한다. 원래 reader는 순번(예: 40)을 Windows 코드페이지 번호로 읽어 한글을
UTF-8로 풀어 깨뜨렸고, writer는 길이를 글자 수로 적었다. 이 패치는 순번을
실제 코드페이지로 바꿔 읽고(모르는 순번은 예전 동작), 길이를 바이트 수로 쓴다.

## 높이 0인 TEXT (`acadsharp-text-height-zero.patch`)

AutoCAD는 높이 0인 TEXT(문자 스타일 높이를 따름)를 저장한다. ACadSharp의 `Height`
setter는 0을 거부해서 DWG reader가 그 객체를 "Could not read TEXT"로 버렸고, 저장할
때마다 사라졌다. 이 패치는 reader가 저장된 높이를 그대로 넣는다. 그래도 읽지 못한
객체가 남으면 서버가 저장을 거부하고 편집기가 열 때 알린다.

## SORTENTSTABLE 사전 키 (`acadsharp-sortents-key.patch`)

SORTENTSTABLE은 자기 이름 없이 사전에 등록된 키만 갖는데, ACadSharp 생성자가 이름을
"ACAD_SORTENTS"로 정해 두어 reader가 그 이름으로 사전에 넣었다. DGN을 거친 도면은
ACAD_DGNLINESTYLECOMP에 블록 없는 SORTENTSTABLE 수천 개를 각자의 키로 두는데,
첫 개만 잘못된 키로 남고 나머지는 저장할 때 사라졌다("Error when trying to add the
entry ACAD_SORTENTS"). 이 패치는 파일에 적힌 키를 쓴다. 블록의 그리기 순서
(블록 확장 사전의 ACAD_SORTENTS)는 원래 보존됐다.

## 글자 수로 적힌 문자열 길이 (`acadsharp-legacy-text-lengths.patch`)

2026-10-01 이전 writer는 XRECORD·확장데이터 문자열 길이를 글자 수로 적었다. 한글은
두 바이트라 그 뒤 데이터가 어긋나서, AutoCAD·ODA는 복구 없이는 파일을 열지 못하고
reader는 문자열을 잘라 읽었다("Unknown code for extended data"). 이 패치는 2007 이전
도면에서 데이터가 깨끗하게 읽히지 않을 때만 길이를 글자 수로 보고 다시 읽고, 끝까지
정확히 맞으면 그 결과를 쓰며 "Legacy character-count string lengths read in ..." 알림을
남긴다. 서버 열기 API가 그 수를 `legacy_text_lengths`로 돌려주고 편집기가 저장하면
바로잡힌다고 알린다. 저장할 때는 바이트 수로 적는다.

## DXF 코드 페이지 ANSI_949 (`acadsharp-dxf-codepage-ansi949.patch`)

한국어 AutoCAD는 DXF의 `$DWGCODEPAGE`를 ANSI_949로 적는데 ACadSharp의 이름 표에는
`kcs5601`만 있어서, 2007 이전 DXF의 한글을 Windows-1252로 읽어 깨뜨렸다. 이 패치는
ANSI_949를 KS C 5601로 읽는다. 편집기가 DXF를 열 때 서버가 `--dwg-from-dxf`로 먼저
AC1018 DWG를 만들기 때문에 필요하다.

## 코드 페이지와 다른 UTF-8 문자열 (`acadsharp-misdeclared-utf8.patch`)

예전 ChickenBananaCAD 저장 경로는 코드 페이지가 KS C 5601(ANSI_949)인 2007 이전 DWG에
문자열을 UTF-8 바이트로 썼다(S-501 (2차보완)-29~32 등). 코드 페이지로 읽으면 "湲곗큹 F1"처럼
깨지고, 저장할 때마다 그중 일부가 "?"가 되어 되살릴 수 없었다. 이 패치는 바이트가 올바른 UTF-8이고
풀었을 때 한글 음절이 나오면 UTF-8로 읽는다(KS C 5601 한글은 사실상 올바른 UTF-8이 되지 않는다).
그런 문자열이 하나라도 있는 도면은 `DwgReader.PreferMisdeclaredUtf8`로 한 번 더 읽어 올바른 UTF-8
문자열을 모두 UTF-8로 읽는다("900×400"의 UTF-8 C3 97은 KS C 5601로도 "횞"라는 글자라 문자열 하나만
보고는 가릴 수 없다). 이미 바이트 일부가 "?"로 바뀐 문자열은 되살리지 못하고 예전처럼 읽는다.
`DwgReader.MisdeclaredUtf8Strings`가 그 수를 세고, `Program.cs`가 "Misdeclared UTF-8 strings read: N"
알림을 남기며, 서버 열기 API가 `misdeclared_utf8_texts`로 돌려준다. 저장하면 코드 페이지로 바로 쓴다.

## R2013+ 도면의 REGION (`acadsharp-region-sab.patch`)

AutoCAD 2013 이후 형식(ZWCAD 포함)은 REGION/3DSOLID의 ACIS 데이터를 엔티티가 아니라 AcDs
데이터 영역에 이진(SAB, "ACIS BinaryFile" 또는 "ASM BinaryFile4")으로 둔다. ACadSharp는 그 영역을
읽기만 하고 엔티티에 붙이지 않아, AC1018 저장이 "has no ACIS payload"로 거절됐다(사무동 1~5층).
`Program.cs`의 `AttachStoredAcis`가 저장할 때 SAB를 엔티티에 붙이고(다른 형식이면 붙이지 않아 예전처럼
거절), 이 패치는 그 SAB를 AC1018 엔티티의 version 2 데이터로 그대로 쓴다. 사무동 도면과
`core/test_fixtures/cad/region_acds_ac1032.dwg`에서 ODA(검토용)가 원본과 저장본의 REGION을 같은
데이터로 읽었다. 3DSOLID/BODY는 `acadsharp-modeler-write.patch`부터 저장된다(아래).
ODA 라이브러리를 쓰는 프로그램은 엔티티에도 속이 빈 ACIS 데이터(154바이트)를 남기기도 한다. 그래서 AcDs에 데이터가 있으면 늘 그것을
쓴다. 전에는 그런 도면의 솔리드가 보이지 않았고, 저장하면 빈 솔리드가 됐다.


## 쓰기 속도 (`acadsharp-writer-lookups.patch`)와 저장 한 번의 변환기 실행

ACadSharp DWG writer는 블록 정의마다 모델 공간의 모든 객체를 두 번 훑어 그 블록의 INSERT를 찾았고
(블록 수 × 객체 수), DXF 클래스마다 문서의 모든 객체를 다시 셌다(클래스 수 × 객체 수). 치수마다
블록이 하나씩 생기므로, 치수 1,500개·객체 59,000개 합성 도면은 쓰기만 3.9초가 걸렸다. 이 패치는 둘 다
쓰기 한 번에 한 번만 만든다(INSERT 순서와 출력 바이트는 같다).

`Program.cs` writer는 `--reread-metadata <path>`를 받으면 저장본을 다시 읽은 그 결과로 `--metadata`와
똑같은 보고서를 남기고(서버가 저장본을 다시 읽으려 프로세스를 또 띄우지 않게), 편집한 원본 문서를 놓아준
뒤 저장본을 읽는다(두 도면이 동시에 메모리에 있지 않게). 서버 저장은 원본 메타데이터(편집 대상 확인용)를
검증에도 다시 쓰므로, dwgread가 없는 운영 서버에서 변환기를 4번이 아니라 2번 실행한다.
S-501-16(6.1MB): 맥 기준 저장 11.7초 → 7.2초, writer 최대 메모리 720MB → 449MB.

## 표에 없는 이름을 가리키는 DXF 헤더 (`Program.cs` `FixMissingHeaderReferences`)

ezdxf가 만든 DXF는 `$DIMSTYLE`이 표에 없는 "ISO-25"를 가리키고, 다른 프로그램도 지운 레이어·스타일 이름을
`$CLAYER`/`$CELTYPE`/`$TEXTSTYLE`/`$DIMTXSTY`/`$CMLSTYLE`에 남긴다. ACadSharp DWG writer가 그 이름으로 표를
찾다가 KeyNotFoundException을 던져 DXF 열기 전체가 거절됐다. `--dwg-from-dxf`는 읽은 뒤 없는 이름을 기본
항목(0, ByLayer, Standard)으로 바꾸고 "Header $X names a missing entry" 알림을 남긴다(AutoCAD도 열 때 이렇게
바로잡는다).

## AC1018 다중 지시선 (`acadsharp-mleader-ac1018.patch`)

ACadSharp는 2007 이전 형식 MLEADER에서 읽기가 기대하는 화살촉 개수(BL)를 쓰지 않았고("R2007pre not supported"),
문자가 없는 문맥에서 "블록 내용 있음" 비트를 블록이 있을 때만 썼다. 저장본을 다시 읽으면 MLEADER가 어긋나 사라져
(ODA는 파일 전체를 "Object improperly read: AcDbMLeader"로 거절) 다중 지시선이 있는 도면은 저장이 거절됐다.
화살촉 목록은 읽을 때 보관되지 않으므로 0개를 쓴다(기본 화살촉 342는 그대로). `core/test_fixtures/cad/mleader_ac1032.dwg`
(ezdxf + ODA, 문자형·블록형 하나씩)로 저장·재저장·ODA 재판독을 확인한다.

## 이동할 수 있는 객체 (`Program.cs` `MoveEntity`)

자리만 옮긴 객체는 종류와 관계없이 `move` op(`delta`)로 보낸다. writer는 점만 옮긴다: ACadSharp의 ApplyTransform은
방향 벡터(스플라인 접선, 타원 짧은 축, 해치 무늬 축)까지 평행이동하고 MULTILEADER에서는 아무것도 하지 않기 때문이다.
해치는 경계 요소·씨앗점·무늬 선 기준점을, 치수는 모든 정의점(XYZ 속성, Normal 제외)과 치수 블록의 객체를,
MULTILEADER는 문맥 데이터(내용 기준점, 문자 위치, 지시선 꼭짓점·연결점, 블록 위치와 변환 행렬)를 옮긴다.
`core/test_fixtures/cad/move_kinds_ac1032.dwg`(ezdxf + ODA)로 종류마다 확인하고 ODA(검토용)로 다시 읽는다.

## 회전·크기·대칭과 복사 (`Program.cs` `TransformEntity`, `CopyEntity`)

같은 종류들의 회전·균일 크기 변경·대칭은 `transform` op(`matrix` [a,b,c,d,e,f]: x' = a·x + c·y + e,
y' = b·x + d·y + f, 닮음 변환만, 비균일 크기·기울임은 거절)로, 복사는 `add_copy` op(`copyOf` 원본 handle과 같은
행렬)로 보낸다. 복사본은 원본 객체를 복제한 뒤 변환하므로 종류가 그대로다(해치는 채우기, 치수는 자기 익명 블록 `*D<n>`,
지시선은 꼭짓점 목록을 따로 가진다). 점은 행렬로, 방향 벡터(스플라인 접선, 타원 장축, 해치 무늬 오프셋)는 선형 부분만으로
옮긴다. 대칭은 호의 시작·끝을 바꾸고 볼록 값(bulge)의 부호를 뒤집는다. 해치 경계의 시계 방향 원호·타원호는 각도를 음수로
저장하므로(AutoCAD 규칙, ACadSharp 자체 변환도 같다) 실제 각도로 바꿔 돌린 뒤 다시 저장한다. 무늬 해치는 무늬도 함께 대칭한다
(선 묶음마다 각도 반전, 기준점·간격 대칭; 편집기 화면과 같다). 각도·배율은 setter가 무늬 선을 다시 만들므로 필드로 직접 바꾼다.
편집기는 해치 경계의 타원호(시계 방향은 음수 각도)와 스플라인 요소(맞춤점 수도 그룹 97을 쓴다)도 그린다.

치수의 크기 변경은 AutoCAD가 치수를 다시 만들 때처럼 새 길이를 글자에 쓴다: 블록 글자에서 예전 측정값인 숫자(스타일
서식 그대로, 또는 도면의 자릿수·천 단위 쉼표)를 찾아 새 값으로 바꾼다. `<>` 없는 재지정 글자는 그대로, 각도 치수는 값이
변하지 않는다. ACadSharp의 `IsAngular`는 종류를 비트로 읽어 세로좌표·지름 치수도 각도로 보므로 각도 치수는 클래스로 고른다.
치수 대칭은 정의점을 대칭하고 회전 치수의 각도를 대칭한 각으로 바꾼다. 글자는 읽을 수 있는 방향(−90°보다 크고 90° 이하)으로
둔다(MIRRTEXT 0, 편집기 화면과 같다). 세로좌표 치수는 원점 기준 축 방향 거리라 회전·대칭하면 값이 틀리므로 거절한다.

다중 지시선의 좌우 대칭은 글자를 읽을 수 있게 두고(MIRRTEXT 0) 방향을 유지한 채 지시선 반대쪽에 놓는다(붙는 점·줄 정렬
왼쪽↔오른쪽). 위아래·기울어진 축 대칭은 편집기가 화면의 글자 자리와 방향(`textLocation`, `textRotation`)을 함께 보내고
writer가 그 자리에 놓는다(없으면 거절). 블록 내용 다중 지시선은 이동·회전·크기 변경 때 블록 위치와 변환 행렬도 함께
바꾼다(대칭은 거절). 이동 성분이 없는 변환 행렬(ezdxf가 만든 파일)은 위치를 담지 않는 것으로 보고 블록 위치를 따로 옮긴다.

속성 있는 INSERT를 돌리거나 크기·대칭을 바꾸면 편집기가 화면의 속성 위치를 `attributes`(insert, rotation, height)로
보내고, writer가 그 자리에 놓는다(handle, 복사본은 원본 속성 handle, 없으면 유일한 tag로 찾는다; 못 찾으면 거절).
정렬된 TEXT·ATTRIB는 정렬점(DXF 11)을 글자와 함께 돌리고 키운다. MTEXT의 회전은 x축 방향(DXF 11)으로 쓴다.
편집한 속성 값은 같은 `attributes` 항목의 `text`로 보낸다(블록이 그대로여도 블록 수정과 함께; 여러 줄 속성의 값 수정은
거절). TEXT·MTEXT 수정은 편집기가 글자 내용과 높이를 바꿨을 때만 `text`·`height`를 보내므로, 옮기기·회전만 한 여러 줄
MTEXT는 줄바꿈과 서식을 그대로 지킨다. 대칭한 TEXT·MTEXT는 읽을 수 있는 방향으로 둔다. 편집기는 MTEXT의 줄(`\P`, 그룹 3
조각)을 붙는 점 기준으로 줄마다 그리고, 내용을 고친 MTEXT는 줄바꿈을 `\P`로 쓴다. 옮기거나 크기만 바꾼 MTEXT 복사본은
`add_copy`로 보내 줄·붙는 점·서식을 지킨다(내용을 고친 복사본은 줄을 지킨 새 MTEXT, `add_mtext`로 추가).

결과가 틀리게 보일 변환은 한국어로 거절한다: 세로좌표 치수의 회전·대칭, 글자 자리 없이 보낸 다중 지시선의 위아래·기울어진
대칭, 블록 내용 다중 지시선의 대칭. 편집기는 복사(`add_copy`, 복사한 INSERT)를 원본 편집보다 먼저 보내므로 같은 저장에서 원본을 옮기거나 지워도 복사본은
원본의 저장 전 모습에서 만들어진다. 지시선의 화살촉 크기는 치수 스타일에 있으므로, 지시선의 크기를 바꾸면 같은 스타일을
배율(DIMSCALE)만 곱해 `이름_S1`, `이름_S2`…로 넣고 그 지시선에만 쓴다(`editReport.scaledDimensionStyles`, 같은 스타일을 쓰는
치수는 그대로). `core/test_cad_dwg_transform_kinds.py`, `core/test_cad_dwg_attrib_transform.py`가
종류마다 확인하고 ODA(검토용)로 다시 읽는다.

## 아래를 향하거나 기울어진 객체 (OCS, `Program.cs` `ToOcs`)

ARC·CIRCLE·LWPOLYLINE·TEXT(ATTRIB)·INSERT·SOLID·HATCH는 점을 자기 좌표계(OCS)에 둔다. OCS는 법선(DXF 210/220/230)에서
AutoCAD의 임의 축 규칙으로 정해지고, 법선이 (0, 0, −1)이면(AutoCAD 3D 대칭 등) x축이 월드 −x다. 편집기는 이런 객체를 월드
좌표로 그리고 보낸다(블록 행렬에 OCS 행렬을 곱해 그린다; 반전 행렬의 호는 끝점 방향을 따라가며 시작·끝을 바꾼다). writer는
월드 값을 OCS로 되돌려 쓴다: 이동량은 OCS로 바꿔 더하고, 수정(`update`)은 x 부호·호 각도(π − 끝 ~ π − 시작)·볼록 값 부호·
블록 회전(−r)·x 배율(−x)을 바꾸고, 회전·크기·대칭은 행렬을 x 반전으로 감싸(F·M·F) OCS에 적용한다. 속성은 속성마다 자기
OCS로 옮긴다. 타원은 중심·장축이 월드 값이라 그대로 두고 짧은 축 방향만 법선을 따른다. 법선이 기울어진 객체(3D)는 위에서 본
투영으로 그리고(호·원은 점으로), 복사·이동은 정확히 옮기지만 수정·회전·크기·대칭은 한국어로 거절한다. 평면 객체의 값은
비트 단위로 그대로다. `core/test_cad_dwg_ocs_extrusion.py`(ezdxf + `--dwg-from-dxf`로 만든
`ocs_extrusion_ac1018.dwg`)와 `core/test_cad_ocs_import.py`(편집기 계산, node).

## 되돌린 객체 (`--restore-from`, `fromOpened`)

앞선 저장에서 지운 객체를 되돌리기로 살리면 그 객체는 DWG에 없다. 편집기는 처음 연 도면(바이트와 기준 도형)을 들고 있다가
그런 객체를 `fromOpened` 복사로 보내고 처음 연 도면을 `restore_dwg`로 함께 올린다. 서버는 그 파일을 `--restore-from`으로
넘기고, writer는 거기서 객체를 복제한다(종류·값·속성 글자 유지; 레이어·스타일은 이름으로 대상 도면에 연결). 검증은 처음 연
도면을 읽은 결과로 종류 수를 맞춘다. `core/test_cad_dwg_restore.py`.

## 레이어 이름 바꾸기·지우기와 새 블록 (`rename_layer`, `delete_layer`, `create_block`)

- `rename_layer {name, newName}`: 같은 레이어(같은 handle)의 이름만 바꾼다. 객체는 레이어 객체를 가리키므로 따라간다.
  "0"·Defpoints와 이미 있는 이름은 거절하고, 대소문자만 바꿀 때는 임시 이름을 거친다.
- `delete_layer {name}`: 모든 블록 레코드(모형·배치 공간과 블록 정의), 속성, 폴리선 꼭짓점, 뷰포트 동결 목록 어디에서도
  쓰지 않을 때만 지운다(`layer in use: 이름 (개수)`). 현재 레이어였으면 CLAYER는 "0"이 된다.
- `create_block {name, basePoint, entities}`: `entities`는 새 객체를 그리는 연산(`add_line` … `add_dimension`)과 도면의 객체를
  복제하는 `add_copy`, 다른 블록을 넣는 `add_insert`다. 복제한 치수의 익명 블록 이름은 `sourceBlocks`로 알려 준다(저장 검증용). 이미 있는 이름이나 `*`로 시작하는 이름은 거절한다. 뒤따르는 `add_insert {blockName}`이 그 블록을 넣는다.
- 편집기는 레이어가 파일에서 가졌던 이름(`_cblDwgName`)과 지운 파일 레이어 목록을 들고 있다가, 저장에서
  이름 바꾸기 → 새 레이어 → 레이어 속성 → 블록 정의 → 복사 → 편집·삭제 → 추가 → 레이어 지우기 순으로 보낸다.
- 검증: 레이어 handle은 `delete_layer`로만 빠질 수 있고(이름이 바뀐 레이어는 handle 그대로), 블록 이름은 원래 이름과
  `create_block` 이름을 합친 것과 같아야 한다. 블록 안 객체는 종류 수에 더해지고 모형 공간 수에는 더해지지 않는다.

## 도면에 없는 표준 선종류 (`ResolveLineType`)

레이어나 객체의 선종류가 도면에 없으면 acadiso.lin의 표준 선종류(BORDER, CENTER, DASHDOT, DASHED, DIVIDE, DOT, HIDDEN,
PHANTOM과 각각의 2·X2)를 도면에 넣는다. 편집기 이름 Dotted는 DOT, DashDotDot는 DIVIDE다. 인치 도면(MEASUREMENT=0)에서는
길이를 25.4로 나눈다. 넣은 이름은 `editReport.loadedLineTypes`에 남고, 서버는 표준 이름만 스타일 비교에 더한다.
그 밖의 이름은 지금처럼 `Linetype not found`로 거절한다.

`core/test_cad_writer_layers_blocks.py`(writer와 저장 검증), `core/test_cad_layers_blocks.py`(편집기).

## 편집기가 새로 그리는 객체 (`add_hatch`, `add_ellipse`, `add_spline`, `add_leader`, `add_point`)

- `add_hatch {paths: [{points, bulges}], solid | pattern, angle, scale, lines}`: 닫힌 폴리선 경계(첫째가 바깥, 나머지는 섬, 호는 bulge)와 채우기.
  무늬 선은 DWG가 보관하는 그대로 이미 돌리고 키운 값으로 받는다(쉬는 길이는 음수). 경계가 열렸거나 점이 모자라면 거절한다.
- `add_ellipse {center, majorAxis, ratio, startParameter, endParameter}`, `add_spline {degree, controlPoints, knots}`(비유리 B-스플라인),
  `add_leader {points}`(화살촉은 치수 스타일), `add_point {point}`.
- 새 폴리선은 꼭짓점마다 시작·끝 폭(`widths`)을 가질 수 있다(화살표, 구름 표시).
- 예전 POLYLINE(VERTEX 객체)은 종류를 지킨 채 고친다: 남는 꼭짓점의 handle과 선 폭은 그대로, 3D 폴리선은 높이를 지키고
  꼭짓점 수를 바꾸지 못하며, 곡선 맞춤 폴리선은 이동·회전과 속성만 받는다.
- `core/test_cad_dwg_new_kinds.py`가 ezdxf와 ODA(검토용)로 다시 읽어 확인한다.

## 치수 (`add_dimension`, 치수의 `update`, `BuildDimensionBlock`)

종류는 `linear`·`aligned`·`angular`(3점)·`radius`·`diameter`다. 치수의 겉모습은 자기 익명 블록이므로 편집기가 화면에 그린 그대로를
`picture`(선, 호, 화살촉, 글자 자리·방향·높이)로 보내고 writer가 그것으로 블록을 만든다. 정의점은 AutoCAD가 다시 만들 때 쓰는
값으로 따로 적는다. 스타일은 `CBL_DIMSTYLE`이고, 도면에 이미 있는 스타일의 값은 바꾸지 않는다: 크기·소수 자릿수 등이 다르면
다음 이름(`CBL_DIMSTYLE_2`…)으로 넣고 `applied[].dimensionStyle`로 알려 준다.

## 속성만 바꾸기 (`set_properties`)

레이어·색·선종류·선가중치만 바꾼 객체는 도형을 다시 쓰지 않고 `set_properties {handle, properties}`로 보낸다(이동·회전과 함께면 그
op의 `properties`). 치수는 익명 블록의 객체에도 같이 적용한다. 저장 정규화는 handle마다 수정 op를 하나만 남긴다.

## 분해 (`add_copy`의 `inBlock`)

파일의 블록을 분해하면 편집기는 INSERT를 지우고, 블록 정의의 객체를 `inBlock:true` 복사로 보낸다(`copyOf`는 블록 안 객체의 handle).
writer가 블록에서 복제해 행렬로 놓으므로 해치·타원·스플라인·치수·MTEXT의 종류와 서식이 그대로다. 블록 정의는 도면에 남는다.
가로·세로 배율이 다른 블록은 닮음 변환이 아니어서 편집기가 화면의 모양(폴리선)으로 보낸다. 배열(MINSERT)을 지우거나 분해하면
저장 검증은 배열 수에서 그만큼 뺀다. `core/test_cad_dwg_explode_arrays.py`.

## 블록을 주인으로 적은 DXF 속성 (`acadsharp-dxf-attribute-owner.patch`)

ATTRIB의 330에 INSERT가 아니라 INSERT가 든 블록(모형 공간)을 적는 프로그램이 있다. ACadSharp는 그 속성을 어느 INSERT에도 붙이지
못해 버렸다. DXF에서 속성은 자기 INSERT 바로 뒤에 오므로, 이 패치는 앞선 INSERT를 주인으로 삼는다.

## 다중 지시선의 글자와 블록 (`leaderText`, `leaderAttributes`, `acadsharp-mleader-dxf-block.patch`)

- 글자를 고치면 `properties.leaderText`(줄바꿈은 `\\P`가 아닌 그대로의 줄)와 `properties.leaderTextAt`(글자의 붙는 점)를 보낸다. 자리는
  편집기가 정한다: 지시선이 닿는 쪽 끝과, 지시선이 가리키는 줄(첫 줄·가운데·마지막 줄)이 그대로 있게 한다.
- 블록 지시선의 번호는 `properties.leaderAttributes {속성 정의 handle: 글자}`로 고친다. 모르는 handle이면 거절한다.
- 색을 바꾸면 선·글자·블록의 자기 색을 ByBlock으로 돌려 새 색을 따르게 한다. 블록 안의 객체는 블록에서처럼 ByBlock인 것만 따른다.
- `add_mtext`는 `attachment`(1·2·3: 위쪽 왼쪽·가운데·오른쪽), `width`(줄이 바뀌는 너비), `lineSpacing`을 받는다(지시선을 분해한 글자).
- 패치: ACadSharp는 DXF에 블록 지시선의 블록(341, 14·15·16, 46, 47×16, 93), 344와 속성(330, 177, 44, 302)을 쓰지도 읽지도
  않아서 화면에 선만 보였고, DXF로 연 도면은 저장하면 블록이 사라졌다. 각도 42·43·46은 라디안인데 도로 읽었고, 색 91~94는
  읽지 않거나(ByLayer·ByBlock·번호 색) 90은 검정으로 읽었다. ATTDEF·ATTRIB가 가진 두 번째 72·11(0)이 가운데 맞춤을 지웠다.
- `core/test_cad_dwg_mleader_text.py`.

## DXF 뷰포트의 잘린 모양 (`acadsharp-dxf-viewport-clip.patch`)

배치의 뷰포트를 원이나 다각형으로 자른 도면은 VIEWPORT가 그 도형을 340으로 가리킨다.
라이브러리는 DXF를 읽을 때 이 값을 버려서, DXF를 열어 DWG로 저장하면 둥근 뷰포트가
네모로 바뀌었다. DWG 읽기와 쓰기, DXF 쓰기는 원래 이 값을 다룬다.

## 배치(종이 공간) 고치기 (`space`, `add_viewport`, `viewport`)

- 모든 명령은 `space`(배치의 블록 이름, 예: `*Paper_Space`)를 받으면 그 배치에서 일한다. 없으면 모형 공간이다.
- `add_viewport {center, width, height, viewCenter, viewHeight, twist, on, viewLocked, frozenLayers}`: 새 뷰포트. 한 번도 열지 않은
  배치에는 종이 자체의 틀(첫 VIEWPORT)이 없어서 먼저 만든다. `update`로 같은 값을 고친다.
- `viewDirection [x, y, z]`(모형에서 보는 사람 쪽)과 `viewTarget`: 모형을 옆이나 비스듬히 보는 뷰포트. 없으면 방향을 그대로 둔다.
  방향을 보내면 원근 보기는 꺼진다.
- 뷰포트의 틀은 늘 똑바른 네모다. 비스듬히 돌리면 틀은 가까운 직각으로 두고 안의 그림만 그 각도로 돈다. 정확한 틀은 편집기가
  `viewport`로 함께 보낸다. 대칭이면 자리만 옮기고 그림은 뒤집지 않는다. 잘린 모양(원·다각형)은 뷰포트와 함께 복사되고 지워진다.
- `add_copy`는 다른 공간의 객체도 복제한다(모형 → 배치, 배치 → 모형). `fromOpened`는 이미 지웠거나 고친 객체를 연 파일에서 가져온다.
- 종이 자체의 틀은 옮기거나 지울 수 없다. `core/test_cad_dwg_sheets_solids.py`.

## 3D 솔리드·영역·메시 (`AcisBody.cs`, `--wires`, `acadsharp-modeler-write.patch`)

- 3DSOLID·REGION·BODY의 모양은 ACIS 데이터(글자로 된 SAT 또는 이진 SAB)다. `AcisBody`는 그 데이터의 변환 행렬만 바꿔 옮기고, 돌리고,
  크기를 바꾸고, 뒤집는다. 면과 모서리의 식은 건드리지 않는다. MESH와 폴리면·다각형 메시는 꼭짓점을 바꾼다.
- `--dxf ... --wires`: 이 객체들의 모서리를 위에서 본 LWPOLYLINE으로 함께 쓴다. 확장데이터 `CBL_WIRES`에 종류와 원래 객체의 handle이
  있어서 편집기는 선들을 한 객체로 다룬다. 화면용이며, 사용자가 받는 DXF에는 쓰지 않는다.
- 패치: ACadSharp의 DWG writer는 3DSOLID와 BODY를 쓰지 않았고(저장이 막혔다), 복제한 객체가 원본의 데이터 목록을 함께 썼다. 와이어
  표시 비트가 빠져 뒤의 값이 한 비트씩 밀렸다. 배치에서 지운 뷰포트를 LAYOUT이 계속 가리켰다.
- 모양 데이터가 없는 객체와 만든 과정(history)이 든 솔리드는 고치지 않고 거절한다.
- `--wires`는 옆에서 보는 그림도 쓴다: 확장데이터의 `3D` 뒤에 각 점의 높이(와 그 윤곽이 보이는 방향)가 있다. 둥근 면의 윤곽은
  도면에 있는 뷰포트의 방향마다 따로 구한다.
- 솔리드의 첫 선에는 `BREP`와 함께 모양 전체(꼭짓점·모서리·면, JSON, 240자씩)가 있다. 평면·원통·원뿔(타원 뿔도)·구·도넛
  면과 자유 곡면(`spline-surface`), 자유 곡선 모서리(`intcurve-curve`)를 읽는다. 읽지 못하면 `!까닭`을 쓴다(`AcisBody.Brep.cs`). 만들기·합치기·빼기·자르기 계산은 편집기(`cblSolidV1`)가 한다.
- `add_solid {sat}`: 편집기가 만든 ACIS 글자(SAT 208)를 새 3DSOLID로 넣는다. 넣기 전에 `AcisBody`로 다시 읽어 본다.
- `lift`(transform, add_copy): 솔리드를 행렬이 정한 자리보다 그만큼 더 높이 둔다. `heightScale`(update): 편집기에서 크기를 바꾼
  평면 객체의 높이를 같은 비율로 바꾼다.
- `info`(add_solid, set_properties, move·transform·add_copy의 `properties`): 솔리드에 적은 정보값. `[[이름, 값], …]`이고 빈 목록이면
  지운다. 확장데이터 `CBL_INFO`에 항목마다 `{ 이름 값… }`으로 쓴다(코드페이지에 없는 글자는 `\U+XXXX`). `add_copy`가 만든 객체에도
  옮긴다. `--wires`는 첫 선에 `INFO`(base64 JSON)로 돌려준다. `Program.Info.cs`, `core/test_cad_dwg_solid_info.py`.
- `core/test_cad_dwg_sheets_solids.py`, `core/test_cad_limits.py`.

## 도면 코드페이지에 없는 확장데이터 글자 (`acadsharp-xdata-codepage.patch`)

문자 스타일은 글꼴 이름("굴림")을 확장데이터에 적는다. ANSI_1252 도면에서는 그 글자가 도면의 코드페이지에 없어 저장할 때 `??`가
되었고, AutoCAD가 다른 글꼴로 바꿔 보일 수 있었다. 확장데이터와 XRECORD 문자열은 저마다 코드페이지 순번을 가지므로, 이 패치는
도면의 코드페이지로 쓸 수 없는 문자열만 쓸 수 있는 코드페이지(한글이면 949)로 적는다. `core/test_cad_final_check.py`.

## 그리기 순서 (`Program.DrawOrder.cs`, `draw_order`)

- AutoCAD는 블록의 객체를 handle 순서로 그리고, 블록의 SORTENTSTABLE이 어떤 객체에 다른 순서값을 준다. 편집기는 맨앞으로·맨뒤로를
  `draw_order {space, moves:[…]}` 하나로 맨 끝에 보낸다. `moves`는 차례대로 한다: `front`, `back`, `over`(`over`에 적은 객체 가운데
  가장 위의 바로 위, 없으면 맨 아래), `own`(연 도면에서의 자리 `key`, 비면 자기 handle).
- `ids`는 handle이거나 `#clientShapeId`(이번 저장에서 만든 객체)다. 새 해치는 `over`로 보내 선 아래에 둔다.
- 움직이지 않은 객체의 순서값은 그대로 두고, 움직인 객체에 이웃 사이의 값을 준다. 자리가 없을 때만 handle들을 새로 나눠 준다.
- 지운 객체는 순서표에서도 지운다(`ForgetRemovedInDrawOrder`).

## 대문자로 적힌 모형 공간 이름 (`acadsharp-space-name-case.patch`)

어떤 프로그램이 저장한 DWG는 모형 공간 이름이 `*MODEL_SPACE`, 배치 공간 이름이 `*PAPER_SPACE`다. DXF를 쓸 때 대소문자를
구분해서 비교했기 때문에 이런 도면은 객체가 모두 ENTITIES 대신 블록 안에 적혔고, 화면에는 빈 도면으로 열렸다. 다른 곳처럼
대소문자를 구분하지 않고 비교한다.

## 배치 탭 (`Program.Tabs.cs`, `add_layout`, `update_layout`, `delete_layout`, `acadsharp-layout-tabs.patch`)

- `add_layout {name, paper:[가로mm, 세로mm], like}`: 새 배치. `like`는 용지 설정을 본뜰 배치의 블록 이름이다. `update_layout {space, name, paper}`,
  `delete_layout {space}`. 답에는 실제 블록 이름(`block`)이 들어 있다.
- `--create`로 만든 새 도면에는 처음부터 배치 하나(`배치1`, A3 가로)가 있다. 편집기의 새 도면도 같은 배치로 시작한다. 배치를 고친
  새 도면을 저장하면 서버는 빈 도면을 먼저 만든 다음 다른 저장처럼 처리한다.
- 도면의 첫 종이 공간(`*Paper_Space`)을 지우면 다음 배치가 그 자리로 온다(`moved` = 그 배치의 옛 블록 이름). 마지막 배치는 지울 수 없다.
- 용지는 모든 AutoCAD에 있는 `DWG To PDF.pc3`의 ISO 용지 이름으로 적는다.
- 서버는 이 명령들을 다른 편집과 따로 실행한다(`CBL_FREE_DWG_LAYOUT_TABS_V1`): 새 배치·이름·용지가 먼저다. 삭제도 함께 하지만,
  지우는 배치의 객체를 복사했을 수 있으면(`copyOf`) 맨 나중에 한다. 두 배치가 이름을 맞바꾸면 임시 이름을 거친다.
- 패치: LAYOUT의 도면 한계 최댓값 자리에 최솟값이 적혔고, 블록 기록 표에서 두 이름을 맞바꿀 방법이 없었다. `core/test_cad_upgrade.py`.

## 다중선 (`acadsharp-mline-clone.patch`)

- MLINE을 옮기고, 돌리고, 키우고, 대칭하고, 복사할 수 있다. 꼭짓점은 세계 좌표이고, 진행 방향(`Direction`)과 가로 방향(`Miter`)은 길이 1을 유지한다.
  선마다 첫 매개변수는 가로로 떨어진 거리, 나머지는 시작·끝 위치라 배율만큼 커진다.
- 대칭하면 가로 방향을 다시 진행 방향의 왼쪽에 두고 거리의 부호를 바꾼다. AutoCAD가 다시 그려도 같도록 객체의 배율도 음수가 된다.
- 패치: `MLine.Clone()`이 원본과 같은 목록을 비워서, 복사하면 원본의 꼭짓점이 사라졌다. `core/test_cad_dwg_mline.py`.
