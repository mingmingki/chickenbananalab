# Quantity: the start cards ask what the takeoff needs — 2026-12-12

Builds on the November 20 working tree (main 0af92f6). Branch `feat/quantity-project-profile-20261212`.

## Problem
- **Three questions:** after 시작하기, step 1 asked only for the project type, the main structure and the excavation method.
- **Mostly unused:** only the excavation method reached the takeoff (the earthwork method). The type and structure were shown on the confirm card and then dropped.
- **Nothing to check against:** the AI reads the floor counts and the building list from the overview pages. When it misreads them (the prompt warns against counting floors from the sheet index), nothing on screen pointed it out.

## The cards (core/templates/core/home.html, 1. 프로젝트 확인)
| # | Card | Answers | Used for |
|---|---|---|---|
| 01 | 프로젝트 이름 | text, or 모름 · 건너뛰기 | Excel 기본정보, AI hint |
| 02 | 프로젝트 유형 | 아파트 / 일반건축물 / 단독주택 / 그 외 | compared with the overview's 용도 |
| 03 | 주요 구조 | RC / SRC / S / 그 외 | compared with the overview and 구조일반사항 |
| 04 | 규모 | 동 수, 지하 층수, 지상 최고층 (blank = 모름) | compared with the overview and the painted floors |
| 05 | 지하주차장 | 통합 / 동별 지하층만 / 없음 / 모름 (only with a basement) | compared with the overview's parking note |
| 06 | 기초 형식 | 매트 / 독립·줄 / 말뚝 / 그 외 / 모름 | compared with 구조일반사항's 기초형식 |
| 07 | 터파기 | 오픈컷 / CIP등 흙막이 / 그 외 / 모름 | earthwork method (as before); 모름 falls back to the depth rule |
| 08 | 도면 단계 | 실시설계 / 허가·계획 / 시공상세 / 모름 | a note on the upload check for permit sets |
| 09 | 확인 | every answer is a tile; a click reopens its card and returns here | |

- **Unknown is fine:** every card takes 모름; the drawings decide.
- **Back:** ← 이전 on every card; from a card opened on the summary it returns to the summary. Giving a basement on the summary brings the parking card first.
- **Scale input:** whole numbers in range (동 1–200, 지하 0–20, 지상 1–150); anything else gets a note and the card stays.

## Server (core/quantity_views.py)
- **Cleaning:** `_clean_project_profile` keeps the ten known fields, trims and caps text at 80 characters, keeps numbers in range, and drops 모름 and blanks.
- **Overview check:** `project_profile` (JSON) is stored on the review record.
- **AI:** the profile joins the user context as `[사용자 기본정보 …]`. It is marked as answers from memory, not a correction, and the prompt is told not to use it as a value's source.
- **No extra AI cost:** a changed profile alone does not read the drawings again. The cached overview is kept, and the comparison is redone on screen. 다시 확인 still reads again.
- **Excel:** `project_profile` and `project_profile_checks` in the download request add a 기본정보 sheet at the front, the AI and CAD-only workbooks alike. The result sheet still opens first. Text is guarded against formula injection.

## Comparisons on screen
- **Overview card:** "시작할 때 알려주신 내용과 도면 개요가 달라요" lists:
  - floors (지하 층수, 지상 최고층);
  - 동 수 (rows of 동별자료);
  - structure (RC/SRC/S kinds, so 철골철근 and 철근철골 match);
  - 용도 against the project type;
  - a parking note when the person said there is none.
- **구조일반사항 card:** foundation kinds (매트/독립·줄/말뚝; "PHC 파일 + 매트" matches both) and the structure system.
- **층별 확인 card:** the deepest basement among the painted plans (지하N층 / BN) against the answer, including "no basement plan found".
- **Values:** nothing is replaced. The person decides, through the existing "아니요, 수정할게요" and "수정할게요" buttons.

## Tests
- 12 new tests in `core/test_quantity_project_profile.py`:
  - cleaning;
  - the AI context block and its order;
  - storage, and a cache hit after a profile change;
  - the Excel sheet, CAD-only included;
  - template wiring, including that the browser's payload keys and number ranges match the server's.
- Wizard, site-works and cache-version tests follow the new code.
- **Full core suite:** 1130 tests, 165 skipped (private fixtures). One failure, `test_collectstatic_still_publishes_cad_support_assets`, fails the same way on main before this change.
- **Browser (local Chromium, 1280×860 and 390×844):**
  - all nine cards and the range note;
  - edits from the summary, with the parking card added and removed;
  - the move on to the upload step;
  - no horizontal overflow on the phone and no script errors. The ad script is blocked by the sandbox's network.

## Not verified
- No AI call was made: the hint's effect on the overview reading is not measured.
- The comparisons were run on sample values, not on a real drawing set.
- Rebar loss (3%, `REBAR_WASTE_FACTOR`) and the scope of the takeoff are not asked yet. Both would need the calculation to take per-job settings.
