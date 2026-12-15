#!/usr/bin/env python3
"""계산 엔진 단위 테스트 — app.js를 quickjs로 실제 실행하고, 공식 기준값과 대조한다.

핵심: 간이세액표는 `tools/source/withholding-table-2026.pdf`(국가법령정보센터 원문)를
테스트에서 따로 파싱해 app.js 결과와 1원 단위로 비교한다. 데이터 파일과 독립된 경로로
검증하므로, 파싱이나 코드 어느 한쪽이 틀어지면 실패한다.

실행: python3 tests/test_calc.py
"""
import json
import pathlib
import re
import sys

import pypdf
import quickjs

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA_JS = ROOT / "data" / "withholding-2026.js"
APP_JS = ROOT / "app.js"
PDF = ROOT / "tools" / "source" / "withholding-table-2026.pdf"

fails = []


def check(name, got, want, tol=0):
    ok = (abs(got - want) <= tol) if isinstance(want, (int, float)) and isinstance(got, (int, float)) else got == want
    print(("  PASS " if ok else "  FAIL ") + f"{name}: {got}" + ("" if ok else f" (기대 {want})"))
    if not ok:
        fails.append(name)


def check_true(name, cond, detail=""):
    print(("  PASS " if cond else "  FAIL ") + name + ("" if cond else f" ({detail})"))
    if not cond:
        fails.append(name)


SHIM = r"""
var Intl = { NumberFormat: function(){ this.format = function(v){
  var n = Math.round(Number(v)); var s = String(Math.abs(n)); var out = '';
  while (s.length > 3) { out = ',' + s.slice(-3) + out; s = s.slice(0, -3); }
  return (n < 0 ? '-' : '') + s + out; }; } };
var window = {};
var navigator = {};
var document = {
  readyState: 'loading',
  getElementById: function(){ return null; },
  querySelector: function(){ return null; },
  querySelectorAll: function(){ return []; },
  addEventListener: function(){},
  createElement: function(){ return { style: {} }; },
  body: { appendChild: function(){}, removeChild: function(){} }
};
"""


def load_engine():
    ctx = quickjs.Context()
    ctx.eval(SHIM)
    ctx.eval(DATA_JS.read_text(encoding="utf-8"))
    ctx.eval(APP_JS.read_text(encoding="utf-8"))
    return ctx


def js(ctx, expr):
    return json.loads(ctx.eval(f"JSON.stringify({expr})"))


# ── 원문 PDF 독립 파싱 (테스트용 레퍼런스) ──────────────────────────────
def parse_pdf():
    rows, at10m = [], []
    for page in pypdf.PdfReader(str(PDF)).pages:
        for line in page.extract_text().split("\n"):
            line = line.strip()
            m10 = re.match(r"^10,000천원\s+([\d,]+(?:\s+[\d,]+){10})$", line)
            if m10:
                at10m = [int(c.replace(",", "")) for c in m10.group(1).split()]
                continue
            m = re.match(r"^([\d,]+)\s+([\d,]+)\s+(.*)$", line)
            if not m:
                continue
            lo, hi = int(m.group(1).replace(",", "")), int(m.group(2).replace(",", ""))
            if hi <= lo:
                continue
            cells = m.group(3).split()
            if len(cells) != 11:
                continue
            rows.append([lo] + [0 if c == "-" else int(c.replace(",", "")) for c in cells])
    return rows, at10m


def pdf_tax(rows, at10m, wage, family):
    """원문 표에서 (가족수, 월급여) 세액을 직접 찾는다."""
    if wage < 770000:
        return 0
    if wage >= 10000000:
        base = at10m[family - 1]
        if wage == 10000000:
            return base
        if wage <= 14000000:
            return base + (wage - 10000000) * 0.98 * 0.35 + 25000
        if wage <= 28000000:
            return base + 1397000 + (wage - 14000000) * 0.98 * 0.38
        if wage <= 30000000:
            return base + 6610600 + (wage - 28000000) * 0.98 * 0.4
        if wage <= 45000000:
            return base + 7394600 + (wage - 30000000) * 0.4
        if wage <= 87000000:
            return base + 13394600 + (wage - 45000000) * 0.42
        return base + 31034600 + (wage - 87000000) * 0.45
    for i, row in enumerate(rows):
        end = rows[i + 1][0] * 1000 if i + 1 < len(rows) else 10000000
        if row[0] * 1000 <= wage < end:
            return row[family]
    return 0


def main():
    ctx = load_engine()
    rows, at10m = parse_pdf()

    print("\n[1] 간이세액표 데이터")
    data = js(ctx, "({version: window.WITHHOLDING_2026.version, rows: window.WITHHOLDING_2026.rows,"
                   " at10m: window.WITHHOLDING_2026.at10m})")
    check("표 행 수", data["rows"], 646)
    check_true("10,000천원 정액행 11개", len(data["at10m"]) == 11, str(data["at10m"]))
    check("10,000천원 1명 세액", data["at10m"][0], 1507400)
    check_true("구간이 끊김 없이 이어짐", all(rows[i][0] < rows[i + 1][0] for i in range(len(rows) - 1)))

    print("\n[2] 소득세 표 조회 = 원문 PDF 값 (6개 가족수 × 32개 급여구간)")
    mismatches = []
    wages = [770000, 1000000, 1500000, 2000000, 2500000, 2800000, 3000000, 3300000, 3500000,
             3966667, 4000000, 4166667, 4620000, 5000000, 5500000, 6000000, 6500000, 7000000,
             7500000, 8000000, 8500000, 9000000, 9500000, 9999999, 10000000, 11000000,
             13000000, 15000000, 20000000, 29000000, 50000000, 100000000]
    for wage in wages:
        for fam in range(1, 7):
            got = js(ctx, f"window.__SALARY.withholdingTableTax({wage}, {fam})")
            want = pdf_tax(rows, at10m, wage, fam)
            if got != want:
                mismatches.append((wage, fam, got, want))
    check_true(f"{len(wages) * 6}건 모두 일치", not mismatches, str(mismatches[:4]))

    print("\n[3] 2026년 4대보험 요율")
    net = js(ctx, "window.__SALARY.calcNet({monthlyGross: 5000000, nonTaxable: 200000, family: 1, children: 0})")
    check("국민연금 4.75%", net["pension"], 228000)          # 4,800,000 × 4.75%
    check("건강보험 3.595%", net["health"], 172560)          # 4,800,000 × 3.595%
    check("장기요양 = 건강보험료 × 13.14%", net["care"], 22674)  # 172,560 × 0.1314 = 22,674.3 → 원 미만 절사
    check("고용보험 0.9%", net["employment"], 43200)
    top = js(ctx, "window.__SALARY.calcNet({monthlyGross: 20000000, nonTaxable: 0, family: 1, children: 0})")
    check("국민연금 상한 659만 × 4.75%", top["pension"], 313025)
    check("건강보험 상한 이하 일반식", top["health"], 719000)  # 2,000만 × 3.595%

    print("\n[4] 자녀세액공제 (별표 2 제3호)")
    check("자녀 0명", js(ctx, "window.__SALARY.childCredit(0)"), 0)
    check("자녀 1명", js(ctx, "window.__SALARY.childCredit(1)"), 20830)
    check("자녀 2명", js(ctx, "window.__SALARY.childCredit(2)"), 45830)
    check("자녀 3명", js(ctx, "window.__SALARY.childCredit(3)"), 45830 + 33330)

    print("\n[5] 퇴직소득세 — 공개 계산 사례 대조")
    # 다셈 예시: 퇴직급여 5,000만원, 근속 11년 → 소득세 604,000 / 지방소득세 60,400
    t = js(ctx, "window.__SALARY.retirementTax(50000000, 11 * 365)")
    check("근속연수(11년)", t["years"], 11)
    check("근속연수공제", t["ded1"], 17500000)
    check("환산급여", round(t["converted"]), 35454545)
    check("과세표준", round(t["taxBase"]), 10981818)
    check("퇴직소득세", t["incomeTax"], 604000)
    check("지방소득세", t["localTax"], 60400)
    # 택스노트 예시: 1억원, 근속 15년 → 2,175,000
    t2 = js(ctx, "window.__SALARY.retirementTax(100000000, 15 * 365)")
    check("1억·15년 산출세액", t2["incomeTax"], 2175000)
    # 제니스 예시: 1억원, 근속 20년 → 1,120,000
    t3 = js(ctx, "window.__SALARY.retirementTax(100000000, 20 * 365)")
    check("1억·20년 산출세액", t3["incomeTax"], 1120000)

    print("\n[6] 퇴직금 — 고용노동부 공식 예제")
    # 2014-10-02 입사, 2017-09-16 퇴사, 3개월 임금 708만, 연 상여 400만, 연차수당 30만 → 7,868,434원
    s = js(ctx, "window.__SALARY.calcSeverance({join:'2014-10-02', leave:'2017-09-16',"
                " pay3: 7080000, bonus: 4000000, al: 300000})")
    check("재직일수", s["serviceDays"], 1080)
    check("3개월 총일수", s["periodDays"], 92)
    check("1일 평균임금", round(s["avgDaily"]), 88641)
    check("퇴직금", s["severance"], 7868434)
    check("상여 가산액(3/12)", s["bonusShare"], 1000000)

    print("\n[7] 실업급여 — 2026년 상·하한")
    u = js(ctx, "window.__SALARY.calcUnemployment({leave:'2026-09-30', pay3: 10350000,"
                " insuredMonths: 50, over50: false, dailyHours: 8})")
    check("1일 평균임금", round(u["baseDaily"]), 112500)
    check("60% 구간 → 67,500", u["daily"], 67500)
    check("판정", u["applied"], "mid")
    check("가입 4년 2개월·50세 미만 → 180일", u["days"], 180)
    u2 = js(ctx, "window.__SALARY.calcUnemployment({leave:'2026-09-30', pay3: 6000000,"
                 " insuredMonths: 50, over50: false, dailyHours: 8})")
    check("저임금 → 하한 66,048", u2["daily"], 66048)
    check("하한 판정", u2["applied"], "lower")
    u3 = js(ctx, "window.__SALARY.calcUnemployment({leave:'2026-09-30', pay3: 10500000,"
                 " insuredMonths: 50, over50: false, dailyHours: 8})")
    check("고임금 → 상한 68,100", u3["daily"], 68100)
    check("상한 판정(기초일액 113,500 적용)", u3["applied"], "upper")
    u4 = js(ctx, "window.__SALARY.calcUnemployment({leave:'2025-09-30', pay3: 10500000,"
                 " insuredMonths: 50, over50: false, dailyHours: 8})")
    check("2025년 이직자는 상한 66,000", u4["daily"], 66000)
    u5 = js(ctx, "window.__SALARY.calcUnemployment({leave:'2026-09-30', pay3: 6000000,"
                 " insuredMonths: 9, over50: true, dailyHours: 8})")
    check("1년 미만 가입 → 120일", u5["days"], 120)

    print("\n[8] 실업급여 소정급여일수 (별표 1)")
    table = [
        (11, False, 120), (12, False, 150), (35, False, 150), (36, False, 180),
        (59, False, 180), (60, False, 210), (119, False, 210), (120, False, 240), (200, False, 240),
        (11, True, 120), (12, True, 180), (36, True, 210), (60, True, 240), (120, True, 270), (200, True, 270),
    ]
    bad = []
    for months, over50, want in table:
        got = js(ctx, f"window.__SALARY.unemploymentDays({months}, {str(over50).lower()})")
        if got != want:
            bad.append((months, over50, got, want))
    check_true("14건 일치", not bad, str(bad))

    print("\n[9] 실수령액 종합 (연봉 5,000만·식대 20만·1인 가구)")
    ctx.eval("var N = window.__SALARY.calcNet({monthlyGross: 50000000/12, nonTaxable: 200000, family: 1, children: 0})")
    annual_tax = pdf_tax(rows, at10m, 3966667, 1)
    check("과세 월급여", js(ctx, "Math.round(N.taxable)"), 3966667)
    check("소득세(표 그대로)", js(ctx, "N.incomeTax"), annual_tax)
    check("지방소득세 10%", js(ctx, "N.localTax"), int(annual_tax * 0.1))
    check("실수령 = 총급여 − 공제", js(ctx, "Math.round(N.net)"), js(ctx, "Math.round(N.gross - N.totalDeduction)"))

    print("\n[10] 경계값")
    check("퇴사일 = 입사일 → 계산 불가", js(ctx, "window.__SALARY.calcSeverance("
                                             "{join:'2026-01-01', leave:'2026-01-01', pay3:1, bonus:0, al:0}).ok"), False)
    check("급여 0원 실수령", js(ctx, "window.__SALARY.calcNet({monthlyGross:0, nonTaxable:0, family:1, children:0}).net"), 0)
    check("표 시작 미만 소득세 0", js(ctx, "window.__SALARY.withholdingTableTax(700000, 1)"), 0)

    print("\n" + ("계산 엔진 테스트 통과 ✅" if not fails else f"실패 {len(fails)}건: {fails}"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
