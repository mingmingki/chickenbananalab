# Quantity: the November work comes to the website — 2026-12-14

Branch `feature/quantity-arch-port-20261214`, on main 08d27ce.

## Where the work was
- **Commits:** the quantity work of 11-17 to 11-26 sat only on the public branch `claude/optimistic-planck-louwbf` (head 49f2255, base ef6ceed). It never reached a main, so the live site did not have it.
- **Uncommitted edits:** 14 more files were changed but never committed in the working copy `수량산출자동화20261120/cbl-code`. The `abchickend-bim` snapshot 0af92f6 holds the same edits.
- **Start cards:** `abchickend-bim` PR #1 (806ba16) built the start cards on top of that code. The website's #91 (300fe70) is a port of the same change without the ← 이전 buttons.

## How it was brought over
1. **Revert #91** (300fe70) first. Its server code and CSS are identical to bim PR #1, so the start cards are only taken out until step 4.
2. **23 of the 24 commits**, cherry-picked with `-x` in order. 9bda501 was left out: it only adds `/logs/` to `.gitignore`, which this repo already ignores. The other commits applied without conflicts, using the histogram diff.
3. **One commit for the 14 uncommitted files** (95c60c1): the review page asks a person what the drawings did not say (`quantity_review_questions`).
4. **bim PR #1** (806ba16), cherry-picked: the start cards again, now with ← 이전 on every card.

**Result:** every quantity Python module, test and static file is the same as `abchickend-bim` main. The only differences are the website's own: brand names, the /job/ and /program/download/ links, and the interview-question list that moved to /job/. The quantity block of `home.html` differs from bim only in the logo and the brand name.

## What the site gains
- **Structural:**
  - mat bars and thickness from the foundation schedule;
  - wall footings (an assumed value);
  - penthouse and penthouse-roof sheets stacked as storeys;
  - frames that draw several plans, or two buildings, split by caption;
  - storey heights from slab levels.
- **Architectural, from CAD:**
  - masonry, ALC and dry walls;
  - windows and doors, with the window and door schedule;
  - rooms and their finishes from the finish schedule (실내재료마감표).
- **Earthwork:** ground level from the sections, one excavation per site, and the outside of the buildings.
- **Assumed values:** every value the takeoff assumed is listed (임의로 정한 것). It can be changed in place, and every card is calculated again.
- **2D·3D review page:** `/quantity/review/<floor_job>/`, staff only. It covers storey heights, assumed values, foundations and members. Questions are pinned on the plans, and the answers flow back into the takeoff.
- **Command line:** `manage.py quantity_takeoff <folder>` runs the free CAD path without the web page and writes the same Excel.
- **Brain seed:** 기초 매트 배근, 옥탑층 and 한 도면 틀에 동 두 개 go from planned to added; 줄기초 goes from planned to assumed.

## Deploy notes
- **No migrations and no new packages.**
- **New URLs:** `api/quantity/floor-arch/` and `quantity/review/<floor_job>/`.
- **Static files:** the server does not run collectstatic. These files must be copied into `staticfiles/` by hand, as for #91: `css/quantity_deck.css`, `js/quantity_deck.js`, `js/quantity_mass3d.js`, `js/quantity_plan_edit.js`, `js/quantity_stage.js` and `vendor/three-r128.min.js`. Without the copied three.js the 3D view falls back to the cdnjs copy. The review page reads `quantity_review.js`, `quantity_review.css` and three.js from `core/static` itself.
- **Cache:** every changed CSS and JS file that `home.html` loads carries a new version query.
- **Removed doc:** `docs/quantity-project-profile-20261213.md` (the #91 port) goes away with the revert. `docs/quantity-project-profile-20261212.md` describes the start cards as they are now.

## Checks
- **Full core suite:** 1640 tests pass with none skipped. The local DWG fixtures and the ACadSharp runtime were copied in; both stay out of git. The 37 quantity test modules alone run 551 tests.
- **Python 3.10 grammar:** all 40 added or changed `.py` files compile under 3.11's f-string rules with `ast` feature_version (3, 10).
- **Same takeoff as the original code:** `manage.py quantity_takeoff` ran on a real site (structural and architectural CAD ZIPs, 39 sheets) twice, once with this branch and once with the bim snapshot 0af92f6. Both used the same runtime, no AI, and about 5 minutes each.
  - Excel: all 12 sheets are identical cell by cell, 0 differences.
  - The JSON result is byte-identical.
- **Browser:** checked in local Chromium at 1280×860 with a staff login. The checks:
  - the start cards from 프로젝트 이름 to 도면 단계;
  - ← 이전 from 주요 구조 back to 프로젝트 유형;
  - a summary tile reopening 기초 형식 and coming back with the new answer;
  - 맞아요, 다음으로 moving on to 도면 업로드.

  The console showed no errors.
- **Not checked:**
  - an upload through the web page and the 2D·3D review page with real drawings;
  - any AI call;
  - the server.
