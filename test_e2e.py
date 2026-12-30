#!/usr/bin/env python3
"""픽셀 수사대 — E2E 검증 (Playwright, 데스크톱 1440×900 + 모바일 390×844)

실행:
    python3 work/pixel-detective/test_e2e.py

라이브 스모크(배포 후):
    LIVE_URL=https://zciop.github.io/pixel-detective/ python3 work/pixel-detective/test_e2e.py --live

산출물:
    work/pixel-detective/test-results.json
    downloads/pixel-detective-shots/*.png
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import sys
import traceback

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
HTML_PATH = HERE / "index.html"
SHOTS_DIR = pathlib.Path(os.environ.get("PIXEL_DETECTIVE_SHOTS_DIR", str(ROOT / "downloads" / "pixel-detective-shots")))
LIVE_URL = os.environ.get("LIVE_URL", "https://zciop.github.io/pixel-detective/").rstrip("/") + "/"
STORE_KEY = "pixel-detective.v1"

# 이 실행 환경에는 Chromium 런타임 라이브러리가 따로 풀려 있다. 일반 PC에는 없어도 된다.
_LOCAL_LIBS = ROOT / ".browser-libs"
if _LOCAL_LIBS.exists():
    _lib_paths = [
        str(_LOCAL_LIBS / "usr" / "lib" / "x86_64-linux-gnu"),
        str(_LOCAL_LIBS / "lib" / "x86_64-linux-gnu"),
    ]
    _cur = os.environ.get("LD_LIBRARY_PATH", "")
    os.environ["LD_LIBRARY_PATH"] = ":".join(_lib_paths + ([_cur] if _cur else []))

from playwright.sync_api import sync_playwright  # noqa: E402

SHOTS_DIR.mkdir(parents=True, exist_ok=True)

EXPECTED_TITLES = [
    "해 질 녘 문구점", "비 오는 날 카페", "할머니의 부엌", "도서관의 미스터리",
    "박물관 도자기실", "심야 편의점", "겨울 눈사람 마을", "여름 해변", "한밤중 우체국",
]

results: list[dict] = []
STATE = {"label": "desktop"}


def check(name: str, ok, detail: str = "") -> bool:
    ok = bool(ok)
    results.append({"group": STATE["label"], "name": name, "pass": ok, "detail": str(detail)[:600]})
    print(("  PASS  " if ok else "  FAIL  ") + f"[{STATE['label']}] " + name + (f" — {detail}" if detail else ""))
    return ok


class PageGuard:
    """콘솔 에러·페이지 에러·외부 요청 수집기."""

    def __init__(self, page, label: str):
        self.label = label
        self.page_errors: list[str] = []
        self.console_errors: list[str] = []
        self.external: list[str] = []
        page.on("pageerror", lambda exc: self.page_errors.append(f"[{label}] {exc}"))
        page.on("console", lambda m: self.console_errors.append(f"[{label}] {m.text}") if m.type == "error" else None)

        def on_req(req):
            url = req.url
            if url.startswith(("file:", "data:", "blob:", "about:")):
                return
            if label == "live" and url.startswith("https://zciop.github.io/pixel-detective/"):
                return
            self.external.append(f"[{label}] {url}")

        page.on("request", on_req)

    def errors_clean(self) -> bool:
        return not self.page_errors and not self.console_errors and not self.external


CLIPBOARD_SPY = r"""
(() => {
  window.__copied = [];
  const stub = {
    writeText: (t) => { window.__copied.push(String(t)); return Promise.resolve(); },
    readText: () => Promise.resolve(window.__copied[window.__copied.length - 1] || '')
  };
  try { Object.defineProperty(navigator, 'clipboard', { value: stub, configurable: true }); }
  catch (e) { try { navigator.clipboard.writeText = stub.writeText; } catch (_) {} }
})();
"""

FALLBACK_AND_CORRUPT = r"""
(() => {
  try { localStorage.setItem('pixel-detective.v1', '{broken json!!'); } catch (e) {}
  window.__execCopied = null;
  try { Object.defineProperty(navigator, 'clipboard', { value: undefined, configurable: true }); } catch (e) {}
  const orig = document.execCommand ? document.execCommand.bind(document) : null;
  document.execCommand = function (cmd) {
    if (cmd === 'copy') {
      const ta = document.querySelector('textarea[aria-hidden="true"]');
      window.__execCopied = ta ? ta.value : null;
      return true;
    }
    return orig ? orig.apply(document, arguments) : false;
  };
})();
"""


def attach(page, label: str) -> PageGuard:
    return PageGuard(page, label)


def shot(page, name: str, full: bool = False) -> str:
    path = SHOTS_DIR / name
    page.screenshot(path=str(path), full_page=full)
    return str(path)


def open_case(page, idx: int):
    page.locator(f'.case-card[data-case="{idx}"]').click()
    page.wait_for_selector("#screen-game.active", timeout=4000)


def wait_solved(page):
    page.wait_for_selector("#screen-solved.active", timeout=4000)


def click_clue(page, clue_id: str):
    page.locator(f'.hotspot[data-clue="{clue_id}"]').click()


def solve_all_clues(page, ids):
    for cid in ids:
        click_clue(page, cid)
    wait_solved(page)


def star_counts(page):
    on = page.locator("#solved-stars .star-on").count()
    off = page.locator("#solved-stars .star-off").count()
    return on, off


# ────────────────────────────── 데스크톱 흐름 ──────────────────────────────
def run_desktop(browser):
    STATE["label"] = "desktop"
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    ctx.add_init_script(CLIPBOARD_SPY)
    page = ctx.new_page()
    guard = attach(page, "desktop")
    page.goto(HTML_PATH.as_uri())
    page.wait_for_selector("#screen-title.active", timeout=5000)

    # 1. 타이틀 화면
    check("타이틀: screen-title 활성", page.locator(".screen.active").get_attribute("id") == "screen-title")
    check("타이틀: h1 제목", "픽셀 수사대" in page.locator("h1").inner_text())
    cards = page.locator(".case-card")
    check("타이틀: 사건 카드 9개", cards.count() == 9, f"count={cards.count()}")
    titles = [cards.nth(i).locator(".case-title").inner_text().strip() for i in range(cards.count())]
    check("타이틀: 9개 사건 제목 일치", titles == EXPECTED_TITLES, str(titles))
    check("타이틀: 초기 기록 0 / 9", "0" in page.locator("#record-summary").inner_text() and "/ 9" in page.locator("#record-summary").inner_text(),
          page.locator("#record-summary").inner_text())
    preview_svg = page.locator(".case-preview svg").count()
    check("타이틀: 카드 미리보기 SVG 9개", preview_svg == 9, f"count={preview_svg}")
    check("타이틀: 미리보기에 핫스팟(정답 위치) 없음", page.locator(".case-preview .hotspot").count() == 0)
    check("타이틀: 카드 aria-label 에 사건 번호·제목", "사건 01" in cards.nth(0).get_attribute("aria-label") and "해 질 녘 문구점" in cards.nth(0).get_attribute("aria-label"),
          cards.nth(0).get_attribute("aria-label"))
    overflow = page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    check("타이틀: 가로 넘침 없음 (1440)", overflow)
    shot(page, "desktop-start.png")
    shot(page, "desktop-title-full.png", full=True)

    # 2. 사건 1 시작
    open_case(page, 0)
    check("게임: 사건 01 헤더", page.locator("#game-case-no").inner_text() == "사건 01" and page.locator("#game-case-title").inner_text() == "해 질 녘 문구점",
          page.locator("#game-case-no").inner_text() + " / " + page.locator("#game-case-title").inner_text())
    check("게임: 씬 SVG 렌더", page.locator("#scene-wrap svg.scene-svg").count() == 1)
    check("게임: 핫스팟 3개", page.locator("#scene-wrap .hotspot").count() == 3, str(page.locator("#scene-wrap .hotspot").count()))
    check("게임: 하트 3개", page.locator("#hearts .heart-on").count() == 3 and page.locator("#hearts .heart-off").count() == 0)
    check("게임: 하트 aria-label", page.locator("#hearts").get_attribute("aria-label") == "남은 실수 기회 3개", page.locator("#hearts").get_attribute("aria-label"))
    check("게임: 힌트 3회·활성", page.locator("#hint-count").inner_text() == "3" and page.locator("#btn-hint").is_enabled())
    check("게임: 단서 슬롯 3개 미발견", page.locator(".clue-slot").count() == 3 and page.locator(".clue-slot.found").count() == 0
          and page.locator(".clue-slot .slot-title").first.inner_text() == "아직 못 찾은 단서")
    check("게임: 단서 카운트 0 / 3", page.locator("#found-count").inner_text() == "0 / 3")
    # 핫스팟: 보이지 않음(정답 위치 비노출)·viewBox 안·서로 겹치지 않음
    hs_geo = page.evaluate("""() => Array.from(document.querySelectorAll('#scene-wrap .hotspot')).map(h => ({
        id: h.dataset.clue, cx: +h.getAttribute('cx'), cy: +h.getAttribute('cy'), r: +h.getAttribute('r'),
        fillOpacity: getComputedStyle(h).fillOpacity, cursor: getComputedStyle(h).cursor }))""")
    in_bounds = all(g["cx"] - g["r"] >= 0 and g["cx"] + g["r"] <= 800 and g["cy"] - g["r"] >= 0 and g["cy"] + g["r"] <= 560 for g in hs_geo)
    check("핫스팟: viewBox(0~800, 0~560) 안", in_bounds, str([(g["id"], g["cx"], g["cy"], g["r"]) for g in hs_geo]))
    invisible = all(g["fillOpacity"] == "0" for g in hs_geo)
    check("핫스팟: 정답 위치는 투명(시각적 비노출)", invisible, str([g["fillOpacity"] for g in hs_geo]))
    check("핫스팟: 커서 zoom-in", all(g["cursor"] == "zoom-in" for g in hs_geo))
    no_overlap = True
    for i in range(len(hs_geo)):
        for j in range(i + 1, len(hs_geo)):
            a, b = hs_geo[i], hs_geo[j]
            if ((a["cx"] - b["cx"]) ** 2 + (a["cy"] - b["cy"]) ** 2) ** 0.5 <= a["r"] + b["r"]:
                no_overlap = False
    check("핫스팟: 서로 겹치지 않음", no_overlap)

    # 타이머
    t0 = page.locator("#timer").inner_text()
    page.wait_for_timeout(1250)
    t1 = page.locator("#timer").inner_text()
    check("타이머: 00:00 에서 흐름", t0 == "00:00" and re.match(r"^00:0[1-9]$", t1) is not None, f"{t0} → {t1}")
    shot(page, "desktop-scene.png")

    # 3. 오답 1회
    page.locator("#scene-wrap svg").click(position={"x": 32, "y": 16})
    page.wait_for_timeout(120)
    check("오답: 하트 2개로 감소", page.locator("#hearts .heart-on").count() == 2 and page.locator("#hearts .heart-off").count() == 1)
    check("오답: aria-label 갱신", page.locator("#hearts").get_attribute("aria-label") == "남은 실수 기회 2개")
    check("오답: 상태 문구 안내", "실수 기회가 2번 남았어요" in page.locator("#game-status").inner_text(), page.locator("#game-status").inner_text())
    check("오답: X 표시 그려짐", page.locator("#scene-wrap .miss-mark").count() == 1)
    check("오답: 프레임 흔들림 클래스", "shake" in (page.locator("#photo-frame").get_attribute("class") or ""))
    page.wait_for_timeout(850)
    check("오답: X 표시 0.7초 후 사라짐", page.locator("#scene-wrap .miss-mark").count() == 0)

    # 4. 힌트
    page.locator("#btn-hint").click()
    page.wait_for_timeout(100)
    check("힌트: 남은 힌트 2·버튼 잠김", page.locator("#hint-count").inner_text() == "2" and page.locator("#btn-hint").is_disabled())
    check("힌트: 버튼 라벨 '힌트 보는 중'", page.locator("#hint-label").inner_text() == "힌트 보는 중")
    hint_ok = page.evaluate("""() => {
        const h = document.querySelector('#scene-wrap .hint-mark');
        const ring = document.querySelector('#scene-wrap .hint-ring');
        const hs = document.querySelector('#scene-wrap .hotspot[data-clue="c1"]');
        return !!(h && ring && h.dataset.hint === 'c1' && ring.getAttribute('cx') === hs.getAttribute('cx') && ring.getAttribute('cy') === hs.getAttribute('cy'));
    }""")
    check("힌트: 첫 미발견 단서(c1)에 펄스 링", hint_ok)
    check("힌트: 상태 문구에 위치 안내", "힌트:" in page.locator("#game-status").inner_text() and "간판" in page.locator("#game-status").inner_text(),
          page.locator("#game-status").inner_text())

    # 5. 정답 1
    click_clue(page, "c1")
    page.wait_for_timeout(120)
    check("정답1: 단서 카운트 1 / 3", page.locator("#found-count").inner_text() == "1 / 3")
    slot1 = page.locator('.clue-slot[data-slot="c1"]')
    check("정답1: 단서 노트에 해설 공개", "found" in (slot1.get_attribute("class") or "") and "문구접" in slot1.inner_text() and "ㅂ" in slot1.inner_text(),
          slot1.inner_text().replace("\n", " | ")[:90])
    check("정답1: 돋보기 마킹 링", page.locator('#scene-wrap .found-mark[data-found="c1"]').count() == 1)
    check("정답1: '증거 확보!' 도장", "show" in (page.locator("#stamp").get_attribute("class") or "") and page.locator("#stamp").inner_text() == "증거 확보!")
    check("정답1: 상태 문구", "증거 확보" in page.locator("#game-status").inner_text(), page.locator("#game-status").inner_text())
    check("정답1: 힌트 링 제거 + 힌트 버튼 재활성", page.locator("#scene-wrap .hint-mark").count() == 0 and page.locator("#btn-hint").is_enabled())
    check("정답1: 오답 없이 통과 — 하트 그대로 2개", page.locator("#hearts .heart-on").count() == 2)
    # 이미 찾은 단서 재클릭 → 페널티 없음
    click_clue(page, "c1")
    page.wait_for_timeout(100)
    check("재클릭: 이미 찾은 단서는 페널티 없음", page.locator("#hearts .heart-on").count() == 2 and "이미 확보한 단서" in page.locator("#game-status").inner_text(),
          page.locator("#game-status").inner_text())

    # 6. 정답 2
    click_clue(page, "c2")
    page.wait_for_timeout(120)
    check("정답2: 2 / 3 + 마킹 2개", page.locator("#found-count").inner_text() == "2 / 3" and page.locator("#scene-wrap .found-mark").count() == 2)
    page.wait_for_timeout(1350)
    shot(page, "desktop-scene-found.png")

    # 7. 정답 3 → 해결 화면
    click_clue(page, "c3")
    wait_solved(page)
    check("해결: CASE CLOSED·사건 01", page.locator("#solved-kicker").inner_text() == "CASE CLOSED · 사건 01" and page.locator("#solved-title").inner_text() == "해 질 녘 문구점")
    on, off = star_counts(page)
    check("해결: 별점 2개 (오답1·힌트1)", on == 2 and off == 1, f"on={on} off={off}")
    check("해결: 별점 aria-label", page.locator("#solved-stars").get_attribute("aria-label") == "별점 2개 (3개 중)")
    check("해결: 별점 문구", page.locator("#solved-star-text").inner_text() == "훌륭한 수사!")
    check("해결: 시간 형식 mm:ss", re.match(r"^\d\d:\d\d$", page.locator("#solved-time").inner_text()) is not None, page.locator("#solved-time").inner_text())
    check("해결: 실수 1회·힌트 1회 표시", page.locator("#solved-mistakes").inner_text() == "1" and page.locator("#solved-hints").inner_text() == "1")
    check("해결: 첫 해결 기록 배지", page.locator("#solved-best").inner_text() == "첫 해결 기록!" and page.locator("#solved-best").get_attribute("class") == "best-tag")
    ev = page.locator("#solved-evidence .evidence-item")
    check("해결: 증거 3건 해설", ev.count() == 3 and "간판 「문구접」" in ev.nth(0).inner_text() and "손가락 6개" in ev.nth(2).inner_text())
    check("해결: '다음 사건' 버튼 표시", page.locator("#btn-next").is_visible() and "다음 사건" in page.locator("#btn-next").inner_text())
    check("해결: 가로 넘침 없음", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
    page.wait_for_timeout(420)
    shot(page, "desktop-solved.png")

    store = page.evaluate(f"JSON.parse(localStorage.getItem('{STORE_KEY}') || 'null')")
    rec = (store or {}).get("cases", {}).get("case-1")
    check("저장: pixel-detective.v1 에 case-1 기록", bool(rec), str(rec))
    if rec:
        check("저장: bestStars=2 · clears=1 · lastStars=2", rec.get("bestStars") == 2 and rec.get("clears") == 1 and rec.get("lastStars") == 2
              and isinstance(rec.get("bestTimeSec"), int) and rec.get("bestTimeSec") >= 0, str(rec))

    # 8. 결과 복사
    page.locator("#btn-copy").click()
    page.wait_for_selector("#toast.show", timeout=2000)
    check("복사: 토스트 표시", "복사했어요" in page.locator("#toast").inner_text(), page.locator("#toast").inner_text())
    copied = page.evaluate("window.__copied")
    check("복사: clipboard.writeText 1회 호출", isinstance(copied, list) and len(copied) == 1, f"calls={len(copied) if copied else 0}")
    text = copied[0] if copied else ""
    copy_ok = (
        "픽셀 수사대 — 사건 파일" in text and "사건 01. 해 질 녘 문구점" in text and "별점 ★★☆ (2/3)" in text
        and "실수 1회" in text and "힌트 1회" in text and "[확보한 증거]" in text
        and "간판 「문구접」" in text and "벽시계에 13시" in text and "점원 손가락 6개" in text
        and "수사 기록: 최고 ★★☆" in text and "https://zciop.github.io/pixel-detective/" in text
    )
    check("복사: 사건 파일 텍스트 내용(제목·별점·증거 3건·기록·URL)", copy_ok, text.replace("\n", " / ")[:200])

    # 9. 다음 사건 → 사건 2 (오답·힌트 없이 3★)
    page.locator("#btn-next").click()
    page.wait_for_selector("#screen-game.active", timeout=3000)
    check("다음 사건: 사건 02 열림·상태 초기화",
          page.locator("#game-case-no").inner_text() == "사건 02" and page.locator("#game-case-title").inner_text() == "비 오는 날 카페"
          and page.locator("#hearts .heart-on").count() == 3 and page.locator("#hint-count").inner_text() == "3"
          and page.locator("#found-count").inner_text() == "0 / 3"
          and page.locator("#scene-wrap .found-mark").count() == 0 and page.locator("#scene-wrap .hint-mark").count() == 0)
    check("다음 사건: 타이머 리셋", page.locator("#timer").inner_text() in ("00:00", "00:01"), page.locator("#timer").inner_text())
    solve_all_clues(page, ["c1", "c2", "c3"])
    on, off = star_counts(page)
    check("사건 2: 3★ (실수0·힌트0)", on == 3 and off == 0 and page.locator("#solved-star-text").inner_text() == "완벽한 수사!" and page.locator("#solved-mistakes").inner_text() == "0" and page.locator("#solved-hints").inner_text() == "0")
    page.wait_for_timeout(420)
    shot(page, "desktop-solved-perfect.png")

    # 10. 파일함으로 → 진행 표시 → 새로고침 유지
    page.locator("#btn-solved-home").click()
    page.wait_for_selector("#screen-title.active", timeout=3000)
    summary = page.locator("#record-summary").inner_text()
    check("파일함: 해결 2 / 9 · 최고 별점 ★★★", "2" in summary and "/ 9" in summary and "★★★" in summary, summary)
    check("카드 01: 해결 완료 씰·★★☆·최고 시간", page.locator('.case-card[data-case="0"] .case-seal').count() == 1
          and page.locator('.case-card[data-case="0"] .record-stars').get_attribute("aria-label") == "최고 별점 2개"
          and re.search(r"최고 \d\d:\d\d", page.locator('.case-card[data-case="0"] .case-record').inner_text()) is not None,
          page.locator('.case-card[data-case="0"] .case-record').inner_text().replace("\n", " "))
    check("카드 02: 최고 별점 3개", page.locator('.case-card[data-case="1"] .record-stars').get_attribute("aria-label") == "최고 별점 3개")
    page.wait_for_timeout(450)
    shot(page, "desktop-title-progress.png")

    page.reload()
    page.wait_for_selector("#screen-title.active", timeout=5000)
    summary = page.locator("#record-summary").inner_text()
    check("reload: 최고 기록 유지 (2 / 9 · ★★★)", "2" in summary and "★★★" in summary, summary)
    check("reload: 카드 01 ★★☆·카드 02 ★★★ 유지",
          page.locator('.case-card[data-case="0"] .record-stars').get_attribute("aria-label") == "최고 별점 2개"
          and page.locator('.case-card[data-case="1"] .record-stars').get_attribute("aria-label") == "최고 별점 3개")
    page.wait_for_timeout(300)

    # 11. 최고 기록은 더 나쁜 기록으로 덮이지 않음 (사건 1을 실수2+힌트1 → 1★)
    open_case(page, 0)
    page.locator("#scene-wrap svg").click(position={"x": 32, "y": 16})
    page.wait_for_timeout(60)
    page.locator("#scene-wrap svg").click(position={"x": 40, "y": 20})
    page.wait_for_timeout(60)
    page.locator("#btn-hint").click()
    solve_all_clues(page, ["c1", "c2", "c3"])
    on, off = star_counts(page)
    check("재수사: 1★ (실수2·힌트1)", on == 1 and off == 2 and page.locator("#solved-star-text").inner_text() == "아슬아슬 해결!", f"on={on}")
    check("재수사: 최고 기록 유지 배지(plain)", "최고 기록 ★★☆" in page.locator("#solved-best").inner_text() and page.locator("#solved-best").get_attribute("class") == "best-tag plain",
          page.locator("#solved-best").inner_text())
    rec = page.evaluate(f"(JSON.parse(localStorage.getItem('{STORE_KEY}')||'{{}}').cases||{{}})['case-1']")
    check("재수사: 저장은 bestStars=2 유지 · clears=2 · lastStars=1",
          rec and rec.get("bestStars") == 2 and rec.get("clears") == 2 and rec.get("lastStars") == 1, str(rec))
    page.locator("#btn-solved-home").click()
    page.wait_for_selector("#screen-title.active", timeout=3000)

    # 12. 실패 흐름 (사건 3: 오답 3회 → 미제 → 재도전)
    open_case(page, 2)
    for i in range(3):
        page.locator("#scene-wrap svg").click(position={"x": 32 + i * 8, "y": 16})
        page.wait_for_timeout(90)
    page.wait_for_selector("#screen-failed.active", timeout=3000)
    check("실패: 미제 화면 (사건 03·할머니의 부엌)", page.locator("#failed-kicker").inner_text() == "CASE OPEN · 사건 03" and page.locator("#failed-title").inner_text() == "할머니의 부엌")
    check("실패: 확보 단서 0 / 3", page.locator("#failed-found").inner_text() == "확보한 단서 0 / 3", page.locator("#failed-found").inner_text())
    page.wait_for_timeout(420)
    shot(page, "desktop-failed.png")
    page.locator("#btn-retry").click()
    page.wait_for_selector("#screen-game.active", timeout=3000)
    check("재도전: 같은 사건·하트 3·힌트 3·단서 0으로 초기화",
          page.locator("#game-case-no").inner_text() == "사건 03" and page.locator("#hearts .heart-on").count() == 3
          and page.locator("#hint-count").inner_text() == "3" and page.locator("#found-count").inner_text() == "0 / 3"
          and page.locator("#scene-wrap .found-mark").count() == 0 and page.locator("#scene-wrap .miss-mark").count() == 0)
    page.locator("#btn-back").click()
    page.wait_for_selector("#screen-title.active", timeout=3000)
    check("뒤로: 파일함 복귀 (미제 사건은 기록에 안 남음)", "2" in page.locator("#record-summary").inner_text() and page.locator('.case-card[data-case="2"] .case-seal').count() == 0)

    # 13. 남은 사건(4~9) 전부: 씬 무결성 + 정답 3개 + 다음 사건 체인 + 마지막 사건 버튼
    open_case(page, 3)
    for idx in range(3, 9):
        geo = page.evaluate("""() => Array.from(document.querySelectorAll('#scene-wrap .hotspot')).map(h => ({
            id: h.dataset.clue, cx: +h.getAttribute('cx'), cy: +h.getAttribute('cy'), r: +h.getAttribute('r') }))""")
        title_txt = page.locator("#game-case-title").inner_text()
        ok_geo = len(geo) == 3 and all(g["cx"] - g["r"] >= 0 and g["cx"] + g["r"] <= 800 and g["cy"] - g["r"] >= 0 and g["cy"] + g["r"] <= 560 and g["r"] >= 48 for g in geo)
        overlap = any(((geo[i]["cx"] - geo[j]["cx"]) ** 2 + (geo[i]["cy"] - geo[j]["cy"]) ** 2) ** 0.5 <= geo[i]["r"] + geo[j]["r"]
                      for i in range(len(geo)) for j in range(i + 1, len(geo)))
        svg_text = page.locator("#scene-wrap svg").inner_html()
        clean_text = "NaN" not in svg_text and "undefined" not in svg_text and "__P__" not in svg_text
        check(f"사건 {idx+1} ({title_txt}): 핫스팟 3개·경계 안·비겹침·r≥48·텍스트 이상 없음", ok_geo and not overlap and clean_text,
              str([(g["id"], g["cx"], g["cy"], g["r"]) for g in geo]))
        check(f"사건 {idx+1}: 제목 일치", title_txt == EXPECTED_TITLES[idx], title_txt)
        solve_all_clues(page, ["c1", "c2", "c3"])
        check(f"사건 {idx+1}: 해결 화면 제목·3★", page.locator("#solved-title").inner_text() == EXPECTED_TITLES[idx] and star_counts(page) == (3, 0))
        if idx < 8:
            page.locator("#btn-next").click()
            page.wait_for_selector("#screen-game.active", timeout=3000)
            check(f"사건 {idx+1}→{idx+2}: '다음 사건' 체인", page.locator("#game-case-title").inner_text() == EXPECTED_TITLES[idx + 1])
        else:
            check("마지막 사건(09): '다음 사건' 숨김", not page.locator("#btn-next").is_visible())
            shot(page, "desktop-solved-last.png")
            page.locator("#btn-solved-home").click()
            page.wait_for_selector("#screen-title.active", timeout=3000)

    summary = page.locator("#record-summary").inner_text()
    check("전체: 해결 8 / 9 · 최고 별점 ★★★", "8" in summary and "/ 9" in summary and "★★★" in summary, summary)
    check("전체: 카드 3(할머니의 부엌)만 미해결", page.locator('.case-card[data-case="2"] .case-seal').count() == 0 and page.locator(".case-seal").count() == 8)
    page.wait_for_timeout(450)
    shot(page, "desktop-all-solved.png")

    # 14. 키보드 접근성 (포커스 + Enter)
    open_case(page, 2)
    page.evaluate("document.querySelector('#scene-wrap .hotspot[data-clue=\"c1\"]').focus()")
    page.keyboard.press("Enter")
    page.wait_for_timeout(100)
    check("키보드: 핫스팟 Enter 로 단서 확보", page.locator("#found-count").inner_text() == "1 / 3", page.locator("#found-count").inner_text())
    page.locator("#btn-back").click()
    page.wait_for_selector("#screen-title.active", timeout=3000)

    # 15. 기록 지우기 (두 단계 확인)
    reset_btn = page.locator("#btn-reset-records")
    reset_btn.click()
    check("기록 지우기: 1차 클릭은 확인 상태만", reset_btn.is_visible() and "confirm" in (reset_btn.get_attribute("class") or "") and "정말 지울까요" in reset_btn.inner_text()
          and page.evaluate(f"localStorage.getItem('{STORE_KEY}') !== null"))
    reset_btn.click()
    page.wait_for_timeout(120)
    check("기록 지우기: 2차 클릭 후 저장 삭제", page.evaluate(f"localStorage.getItem('{STORE_KEY}') === null"))
    check("기록 지우기: 화면 0 / 9 · 카드 모두 미해결", "0" in page.locator("#record-summary").inner_text() and page.locator(".case-seal").count() == 0
          and page.locator(".record-best", has_text="아직 미해결").count() == 9)

    # 16. 세션 전체 오류/외부 요청 0
    check("데스크톱: 콘솔 에러 0", not guard.console_errors, "; ".join(guard.console_errors)[:300])
    check("데스크톱: 페이지 에러 0", not guard.page_errors, "; ".join(guard.page_errors)[:300])
    check("데스크톱: 외부 요청 0", not guard.external, "; ".join(guard.external)[:300])
    ctx.close()


# ────────────────────────────── 폴백/오염 저장소 ──────────────────────────────
def run_fallback_context(browser):
    STATE["label"] = "fallback"
    ctx = browser.new_context(viewport={"width": 1280, "height": 860})
    ctx.add_init_script(FALLBACK_AND_CORRUPT)
    page = ctx.new_page()
    guard = attach(page, "fallback")
    page.goto(HTML_PATH.as_uri())
    page.wait_for_selector("#screen-title.active", timeout=5000)
    check("오염된 저장소: 기본값으로 안전하게 로드", page.locator(".case-card").count() == 9 and "0" in page.locator("#record-summary").inner_text() and not guard.page_errors,
          "; ".join(guard.page_errors)[:200])
    open_case(page, 0)
    solve_all_clues(page, ["c1", "c2", "c3"])
    page.locator("#btn-copy").click()
    page.wait_for_selector("#toast.show", timeout=2000)
    check("폴백 복사: clipboard 없을 때 execCommand 경로로 성공", "복사했어요" in page.locator("#toast").inner_text(), page.locator("#toast").inner_text())
    exec_text = page.evaluate("window.__execCopied") or ""
    check("폴백 복사: execCommand 로 전달된 텍스트 정확", "픽셀 수사대 — 사건 파일" in exec_text and "사건 01. 해 질 녘 문구점" in exec_text and "별점 ★★★ (3/3)" in exec_text,
          exec_text.replace("\n", " / ")[:160])
    store = page.evaluate(f"JSON.parse(localStorage.getItem('{STORE_KEY}') || 'null')")
    check("오염된 저장소: 해결 후 정상 저장으로 복구", bool(store and store.get("cases", {}).get("case-1", {}).get("bestStars") == 3), str(store)[:160])
    check("폴백: 콘솔·페이지 에러 0", not guard.console_errors and not guard.page_errors, "; ".join(guard.console_errors + guard.page_errors)[:300])
    ctx.close()


# ────────────────────────────── 모바일 흐름 ──────────────────────────────
def run_mobile(browser):
    STATE["label"] = "mobile"
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    ctx.add_init_script(CLIPBOARD_SPY)
    page = ctx.new_page()
    guard = attach(page, "mobile")
    page.goto(HTML_PATH.as_uri())
    page.wait_for_selector("#screen-title.active", timeout=5000)
    page.wait_for_timeout(500)

    check("모바일 타이틀: 가로 넘침 없음 (390)", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth && document.body.scrollWidth <= window.innerWidth"),
          f"scrollW={page.evaluate('document.documentElement.scrollWidth')}")
    check("모바일 타이틀: 카드 9개", page.locator(".case-card").count() == 9)
    cb = page.locator(".case-card").first.bounding_box()
    check("모바일 타이틀: 카드가 화면 폭 안·큰 터치 영역", cb is not None and cb["width"] <= 390 and cb["x"] >= 0 and cb["height"] >= 220, str(cb))
    shot(page, "mobile-start.png")
    shot(page, "mobile-title-full.png", full=True)

    open_case(page, 0)
    check("모바일 게임: 가로 넘침 없음", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
    sb = page.locator("#scene-wrap svg").bounding_box()
    check("모바일 게임: 씬이 화면 폭 안", sb is not None and sb["x"] >= 0 and sb["x"] + sb["width"] <= 390, str(sb))
    ratio = sb["height"] / sb["width"] if sb else 0
    check("모바일 게임: 씬 비율 800:560 유지", abs(ratio - 560 / 800) < 0.02, f"ratio={ratio:.4f}")
    hboxes = page.evaluate("""() => Array.from(document.querySelectorAll('#scene-wrap .hotspot')).map(h => { const r = h.getBoundingClientRect(); return {id: h.dataset.clue, w: r.width, h: r.height}; })""")
    check("모바일 게임: 핫스팟 터치 영역 ≥ 42px", all(b["w"] >= 42 and b["h"] >= 42 for b in hboxes), str(hboxes))
    hint_h = page.locator("#btn-hint").bounding_box()
    back_h = page.locator("#btn-back").bounding_box()
    check("모바일 게임: 힌트 버튼 높이 ≥ 48 · 뒤로 버튼 ≥ 44", hint_h and hint_h["height"] >= 48 and back_h and back_h["height"] >= 44,
          f"hint={hint_h['height'] if hint_h else None} back={back_h['height'] if back_h else None}")
    shot(page, "mobile-scene-start.png")

    # 오답 1 (씬 왼쪽 위 여백)
    page.locator("#scene-wrap svg").click(position={"x": 16, "y": 10})
    page.wait_for_timeout(120)
    check("모바일 오답: 하트 2개", page.locator("#hearts .heart-on").count() == 2 and page.locator("#hearts .heart-off").count() == 1)
    # 힌트
    page.locator("#btn-hint").click()
    page.wait_for_timeout(100)
    check("모바일 힌트: 링 표시·힌트 2회", page.locator("#scene-wrap .hint-ring").count() == 1 and page.locator("#hint-count").inner_text() == "2")
    # 정답 3개 (c1 → c2 → c3)
    click_clue(page, "c1")
    page.wait_for_timeout(150)
    check("모바일 정답1: 1 / 3 + 도장", page.locator("#found-count").inner_text() == "1 / 3" and "show" in (page.locator("#stamp").get_attribute("class") or ""))
    click_clue(page, "c2")
    page.wait_for_timeout(1400)
    check("모바일 정답2: 2 / 3", page.locator("#found-count").inner_text() == "2 / 3")
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(150)
    shot(page, "mobile-scene.png")
    click_clue(page, "c3")
    wait_solved(page)
    check("모바일 해결: 사건 01 · 별점 2개", page.locator("#solved-title").inner_text() == "해 질 녘 문구점" and star_counts(page) == (2, 1))
    check("모바일 해결: 가로 넘침 없음", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
    copy_b = page.locator("#btn-copy").bounding_box()
    check("모바일 해결: 복사 버튼이 꽉 찬 큰 버튼", copy_b is not None and copy_b["width"] >= 280 and copy_b["height"] >= 50, str(copy_b))
    ev = page.locator("#solved-evidence .evidence-item")
    check("모바일 해결: 증거 3건", ev.count() == 3)
    page.wait_for_timeout(420)
    shot(page, "mobile-solved.png")

    page.locator("#btn-copy").click()
    page.wait_for_selector("#toast.show", timeout=2000)
    copied = page.evaluate("window.__copied")
    check("모바일 복사: 토스트 + 텍스트 전달", "복사했어요" in page.locator("#toast").inner_text() and isinstance(copied, list) and len(copied) == 1 and "사건 01. 해 질 녘 문구점" in copied[0])

    # 다음 사건 (사건 2) → 모바일 씬 무결성 → 뒤로
    page.locator("#btn-next").click()
    page.wait_for_selector("#screen-game.active", timeout=3000)
    check("모바일 다음 사건: 사건 02 · 가로 넘침 없음", page.locator("#game-case-title").inner_text() == "비 오는 날 카페"
          and page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
    page.locator("#btn-back").click()
    page.wait_for_selector("#screen-title.active", timeout=3000)
    check("모바일 파일함: 카드 01 해결 기록 표시", page.locator('.case-card[data-case="0"] .case-seal').count() == 1
          and page.locator('.case-card[data-case="0"] .record-stars').get_attribute("aria-label") == "최고 별점 2개")
    page.wait_for_timeout(450)
    shot(page, "mobile-title-progress.png")

    check("모바일: 콘솔 에러 0", not guard.console_errors, "; ".join(guard.console_errors)[:300])
    check("모바일: 페이지 에러 0", not guard.page_errors, "; ".join(guard.page_errors)[:300])
    check("모바일: 외부 요청 0", not guard.external, "; ".join(guard.external)[:300])
    ctx.close()


# ────────────────────────────── 라이브 스모크 ──────────────────────────────
def run_live(browser):
    STATE["label"] = "live"
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    ctx.add_init_script(CLIPBOARD_SPY)
    page = ctx.new_page()
    guard = attach(page, "live")
    resp = page.goto(LIVE_URL, wait_until="load")
    page.wait_for_selector("#screen-title.active", timeout=8000)
    page.wait_for_timeout(500)
    check("라이브: HTTP 200", resp is not None and resp.status == 200, f"status={resp.status if resp else None} · url={page.url}")
    check("라이브: 타이틀 제목", "픽셀 수사대" in page.locator("h1").inner_text())
    check("라이브: 사건 카드 9개", page.locator(".case-card").count() == 9)
    check("라이브: 가로 넘침 없음", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
    shot(page, "live-desktop.png")
    open_case(page, 0)
    check("라이브: 사건 01 씬·핫스팟 3개", page.locator("#game-case-title").inner_text() == "해 질 녘 문구점" and page.locator("#scene-wrap .hotspot").count() == 3)
    page.wait_for_timeout(1100)
    check("라이브: 타이머 흐름", page.locator("#timer").inner_text() != "00:00", page.locator("#timer").inner_text())
    shot(page, "live-desktop-scene.png")
    solve_all_clues(page, ["c1", "c2", "c3"])
    check("라이브: 해결 화면 3★", page.locator("#solved-title").inner_text() == "해 질 녘 문구점" and star_counts(page) == (3, 0))
    check("라이브: 해결 화면 가로 넘침 없음", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
    page.locator("#btn-copy").click()
    page.wait_for_selector("#toast.show", timeout=2000)
    copied = page.evaluate("window.__copied")
    check("라이브: 결과 복사 동작", isinstance(copied, list) and len(copied) == 1 and "사건 01. 해 질 녘 문구점" in copied[0])
    page.locator("#btn-solved-home").click()
    page.wait_for_selector("#screen-title.active", timeout=3000)
    check("라이브: 기록 저장·타이틀 표시", page.locator('.case-card[data-case="0"] .case-seal').count() == 1 and "1" in page.locator("#record-summary").inner_text())
    page.reload(wait_until="load")
    page.wait_for_selector("#screen-title.active", timeout=8000)
    check("라이브: reload 후 기록 유지", page.locator('.case-card[data-case="0"] .case-seal').count() == 1)
    shot(page, "live-desktop-solved.png")
    check("라이브: 콘솔 에러 0", not guard.console_errors, "; ".join(guard.console_errors)[:300])
    check("라이브: 페이지 에러 0", not guard.page_errors, "; ".join(guard.page_errors)[:300])
    check("라이브: 외부 요청 0 (자기 사이트 제외)", not guard.external, "; ".join(guard.external)[:300])
    ctx.close()


def main():
    live = "--live" in sys.argv
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            if live:
                run_live(browser)
            else:
                run_desktop(browser)
                run_fallback_context(browser)
                run_mobile(browser)
        except Exception:
            traceback.print_exc()
            check("예외 없이 완료", False, traceback.format_exc()[-400:])
        finally:
            browser.close()

    passed = sum(1 for r in results if r["pass"])
    failed = len(results) - passed
    out_json = HERE / ("test-results-live.json" if live else "test-results.json")
    out_json.write_text(json.dumps({
        "mode": "live" if live else "local",
        "total": len(results), "passed": passed, "failed": failed,
        "results": results,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n" + "=" * 60)
    print(f"{'LIVE' if live else 'LOCAL'} RESULT: {passed}/{len(results)} PASS · {failed} FAIL")
    if failed:
        print("FAILED ITEMS:")
        for r in results:
            if not r["pass"]:
                print(f"  - [{r['group']}] {r['name']} :: {r['detail']}")
    print(f"results → {out_json}")
    print(f"screenshots → {SHOTS_DIR}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
