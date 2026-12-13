# Quantity: the start cards ask what the takeoff needs — 2026-12-13

Port of `abchickend-bim` PR #1 (2026-12-12) to the live quantity flow. The live flow has no ← 이전 buttons, so this port has none. A card is fixed by tapping its row on the confirm card, which reopens that card and comes back.

## Cards (1. 프로젝트 확인)
1. 프로젝트 이름
2. 프로젝트 유형
3. 주요 구조
4. 규모 (동 수 · 지하 층수 · 지상 최고층)
5. 지하주차장, only with a basement
6. 기초 형식
7. 터파기
8. 도면 단계
9. 확인

Every card takes 모름.

## Where the answers go
- **Overview check:** `project_profile` is stored on the review record. It reaches the AI as a hint, marked as not a correction and not a value source. A changed profile alone does not read the drawings again.
- **Comparisons on screen:** the overview card, the 구조일반사항 card and the floor card list where the drawings differ from the answers. Nothing is replaced.
- **Upload check:** a note for permit drawing sets.
- **Excel:** a 기본정보 sheet at the front. The result sheet still opens first.

## Tests
- `core/test_quantity_project_profile.py`: 12 tests.
- **Full core:** 1415 tests. The 160 failures and errors are the same set as on main before the change: CAD/DWG tests that need the ACadSharp runtime, which this environment does not have.
- **Browser:** checked in a local Chromium at 1280×860 and 390×844.
- **Not checked:** no real AI call and no real drawing set.
