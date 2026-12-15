#!/usr/bin/env python3
"""실제 브라우저(Chromium) 검증 + 스크린샷.
실행: LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tests/test_ui.py
"""
import functools
import http.server
import pathlib
import socketserver
import sys
import threading

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
SHOTS = ROOT / "screenshots"
PORT = 0
fails = []


def check(name, got, want):
    ok = got == want
    print(("  PASS " if ok else "  FAIL ") + f"{name}: {got}" + ("" if ok else f" (기대 {want})"))
    if not ok:
        fails.append(name)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    handler = functools.partial(Quiet, directory=str(ROOT))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    httpd = serve()
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 1440, "height": 1000})
        pg = ctx.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        pg.goto(url, wait_until="load")
        pg.wait_for_timeout(600)

        print("\n[UI] 01 실수령액 초기값")
        check("연봉 5,000만·1인 가구 월 실수령", pg.inner_text("#net-pay"), "3,571,562")
        check("국민연금", pg.inner_text("#ded-pension"), "188,385")
        check("건강보험", pg.inner_text("#ded-health"), "142,601")
        check("장기요양", pg.inner_text("#ded-care"), "18,737")
        check("고용보험", pg.inner_text("#ded-emp"), "35,700")
        check("소득세(간이세액표)", pg.inner_text("#ded-income"), "190,620")
        check("지방소득세", pg.inner_text("#ded-local"), "19,062")
        check("공제 합계", pg.inner_text("#ded-total"), "595,105")
        check("연 실수령액", pg.inner_text("#net-year"), "42,858,744원")
        check("공제율 배지", pg.inner_text("#ded-badge"), "공제율 14.3%")

        print("\n[UI] 입력 → 즉시 반영")
        pg.fill("#amount", "30000000")
        pg.wait_for_timeout(200)
        check("연봉 3,000만", pg.inner_text("#net-pay"), "2,244,425")
        pg.click("#amount-chips .chip:nth-child(2)")  # 5,000만 칩
        pg.wait_for_timeout(200)
        check("칩 클릭 → 5,000만(콤마 표기)", pg.input_value("#amount"), "50,000,000")
        check("칩 클릭 후 실수령", pg.inner_text("#net-pay"), "3,571,562")

        pg.click("input[name=spouse][value='1']")
        pg.fill("#dependents", "2")
        pg.fill("#children", "1")
        pg.wait_for_timeout(250)
        check("배우자+부양가족 2+자녀 1(가족 4명) → 실수령", pg.inner_text("#net-pay"), "3,707,082")
        check("자녀세액공제 반영 소득세", pg.inner_text("#ded-income"), "67,420")
        check("결과 요약 문구", "공제대상가족 4명" in pg.inner_text("#res-sub"), True)

        # 스테퍼
        pg.click("#net-form .field:has(#children) .step-btn[data-step='1']")
        pg.wait_for_timeout(200)
        check("자녀 + 버튼", pg.input_value("#children"), "2")

        print("\n[UI] 월급 모드 전환")
        pg.click("input[name=mode][value='monthly']")
        pg.wait_for_timeout(250)
        check("연봉 → 월급 환산", pg.input_value("#amount"), "4,166,667")
        check("라벨 변경", pg.inner_text("#amount-label"), "세전 월급")
        check("월급 모드 실수령(가족 4명·자녀 2명)", pg.inner_text("#net-pay"), "3,734,582")
        pg.click("input[name=mode][value='annual']")
        pg.wait_for_timeout(200)

        print("\n[UI] 초기화")
        pg.click("#net-form button[type=reset]")
        pg.wait_for_timeout(300)
        check("초기화 후 실수령", pg.inner_text("#net-pay"), "3,571,562")

        print("\n[UI] 02 퇴직금")
        check("퇴직금(세전)", pg.inner_text("#sev-total"), "48,065,753")
        check("1일 평균임금", pg.inner_text("#sev-avg"), "147,826원")
        check("재직일수", pg.inner_text("#sev-days"), "3,956")
        check("근속 배지", pg.inner_text("#sev-years-badge"), "근속 11년")
        check("퇴직소득세", pg.inner_text("#sev-tax2"), "557,578")
        check("지방소득세", pg.inner_text("#sev-local"), "55,757")
        check("차인지급액", pg.inner_text("#sev-net"), "47,452,418")
        check("근속연수공제 행", pg.inner_text("#sev-ded1"), "-17,500,000")

        pg.fill("#sev-pay3", "9000000")
        pg.wait_for_timeout(250)
        check("급여 낮추면 퇴직금 감소", int(pg.inner_text("#sev-total").replace(",", "")) < 48065753, True)
        pg.click("#sev-form .chip[data-sev-month='4200000']")
        pg.wait_for_timeout(250)
        check("급여 칩 → 3개월 총액", pg.input_value("#sev-pay3"), "12,600,000")

        pg.fill("#leave-date", "2026-06-30")
        pg.wait_for_timeout(250)
        check("퇴사일 변경 → 재직일수 갱신", pg.inner_text("#sev-days"), "3,772")
        pg.fill("#leave-date", "2026-12-31")
        pg.wait_for_timeout(200)

        print("\n[UI] 02 실업급예 탭 전환")
        pg.click("#tab-ue")
        pg.wait_for_timeout(250)
        check("실업급여 탭 선택됨", pg.get_attribute("#tab-ue", "aria-selected"), "true")
        check("퇴직금 패널 숨김", pg.is_visible("#panel-sev"), False)
        check("1일 구직급여(상한)", pg.inner_text("#ue-daily"), "68,100")
        check("상한 판정 라벨", pg.inner_text("#ue-tag"), "상한액 적용")
        check("소정급여일수(4년6개월·50세 미만)", pg.inner_text("#ue-days"), "180일")
        check("총 예상 수급액", pg.inner_text("#ue-total"), "12,258,000원")

        pg.fill("#ue-pay3", "6000000")
        pg.wait_for_timeout(250)
        check("저임금 → 하한 66,048", pg.inner_text("#ue-daily"), "66,048")
        check("하한 판정 라벨", pg.inner_text("#ue-tag"), "하한액 적용")
        pg.click("input[name='ue-age'][value='1']")
        pg.wait_for_timeout(200)
        check("50세 이상 → 210일", pg.inner_text("#ue-days"), "210일")
        pg.fill("#ue-months", "0")
        pg.fill("#ue-years", "9")
        pg.wait_for_timeout(200)
        check("9년 가입 → 240일", pg.inner_text("#ue-days"), "240일")
        pg.click("#tab-sev")
        pg.wait_for_timeout(150)

        print("\n[UI] 03 연봉별 비교표")
        check("행 수", pg.eval_on_selector_all("#compare-body tr", "els => els.length"), 11)
        check("3,000만원 1인 실수령", pg.inner_text("#compare-body tr:nth-child(1) td:nth-child(2)"), "2,244,425")
        check("첫 칸 라벨", pg.inner_text("#compare-body tr:nth-child(1) th"), "3,000만원")
        check("1억 4인 연 실수령", pg.inner_text("#compare-body tr:nth-child(8) td:nth-child(6)"), "8,192만원")

        print("\n[UI] 광고·법적 페이지")
        check("광고 슬롯 3곳", pg.eval_on_selector_all(".ad-wrap", "els => els.length"), 3)
        check("광고 client ID", pg.get_attribute("ins.adsbygoogle", "data-ad-client"), "ca-pub-3132562341790872")
        check("ads.txt 링크 아님", pg.eval_on_selector_all("a[href='ads.txt']", "els => els.length"), 0)
        check("개인정보처리방침 링크", pg.get_attribute(".foot-legal a", "href"), "privacy")

        print("\n[UI] 레이아웃(가로 넘침)")
        for w, label in [(1440, "데스크톱"), (768, "태블릿"), (390, "모바일")]:
            pg.set_viewport_size({"width": w, "height": 900})
            pg.reload(wait_until="load")
            pg.wait_for_timeout(600)
            over = pg.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
            check(f"{label} 넘침 없음", over <= 0, True)
            check(f"{label} 실수령 표시", pg.inner_text("#net-pay"), "3,571,562")

        print("\n[UI] 개인정보처리방침 페이지")
        pg.set_viewport_size({"width": 1280, "height": 900})
        pg.goto(url + "privacy.html", wait_until="load")
        pg.wait_for_timeout(300)
        check("privacy 제목", pg.inner_text("h1"), "개인정보처리방침")
        check("privacy 콘솔 오류 없음", errors, [])

        ctx.close()

        print("\n[SHOT]")
        ctx2 = b.new_context(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
        pg2 = ctx2.new_page()
        pg2.goto(url, wait_until="load")
        pg2.wait_for_timeout(900)
        pg2.screenshot(path=str(SHOTS / "01-desktop-full.png"), full_page=True)
        # 섹션 단위 캡처는 고정 헤더가 가리지 않도록 잠시 해제한다
        pg2.add_style_tag(content=".site-head,.tabbar{position:static!important}")
        print("  saved 01-desktop-full.png")
        pg2.screenshot(path=str(SHOTS / "02-desktop-hero.png"), clip={"x": 0, "y": 0, "width": 1440, "height": 980})
        print("  saved 02-desktop-hero.png")
        pg2.locator("#net").screenshot(path=str(SHOTS / "03-desktop-netsalary.png"))
        print("  saved 03-desktop-netsalary.png")
        pg2.locator("#leave").screenshot(path=str(SHOTS / "04-desktop-severance.png"))
        print("  saved 04-desktop-severance.png")
        pg2.locator("#table").screenshot(path=str(SHOTS / "05-desktop-compare.png"))
        print("  saved 05-desktop-compare.png")
        pg2.click("#tab-ue")
        pg2.wait_for_timeout(300)
        pg2.locator("#leave").screenshot(path=str(SHOTS / "06-desktop-unemployment.png"))
        print("  saved 06-desktop-unemployment.png")
        pg2.locator("#tips").screenshot(path=str(SHOTS / "07-desktop-tips.png"))
        print("  saved 07-desktop-tips.png")
        pg2.locator("#rates").screenshot(path=str(SHOTS / "12-desktop-rates.png"))
        print("  saved 12-desktop-rates.png")
        pg2.locator("#faq").screenshot(path=str(SHOTS / "13-desktop-faq.png"))
        print("  saved 13-desktop-faq.png")
        ctx2.close()

        ctx3 = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                             is_mobile=True, has_touch=True)
        pg3 = ctx3.new_page()
        pg3.goto(url, wait_until="load")
        pg3.wait_for_timeout(900)
        pg3.screenshot(path=str(SHOTS / "08-mobile-full.png"), full_page=True)
        print("  saved 08-mobile-full.png")
        pg3.screenshot(path=str(SHOTS / "09-mobile-top.png"), clip={"x": 0, "y": 0, "width": 390, "height": 844})
        print("  saved 09-mobile-top.png")
        pg3.locator("#net").screenshot(path=str(SHOTS / "10-mobile-netsalary.png"))
        print("  saved 10-mobile-netsalary.png")
        pg3.locator("#table").screenshot(path=str(SHOTS / "11-mobile-compare.png"))
        print("  saved 11-mobile-compare.png")
        ctx3.close()
        b.close()

    httpd.shutdown()
    print("\n" + ("UI 테스트 통과 ✅" if not fails else f"실패 {len(fails)}건: {fails}"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
