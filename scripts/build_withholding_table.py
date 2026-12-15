#!/usr/bin/env python3
"""2026년 근로소득 간이세액표(소득세법 시행령 별표 2)를 국가법령정보센터 PDF에서 파싱해
`data/withholding-2026.js` 로 만든다.

사용:
    python3 scripts/build_withholding_table.py                 # 내려받아서 갱신
    python3 scripts/build_withholding_table.py --pdf tools/source/withholding-table-2026.pdf
    python3 scripts/build_withholding_table.py --check         # 파일만 검증(네트워크 없음)

표를 새 개정판으로 바꿀 때: 국가법령정보센터(law.go.kr)에서 「소득세법 시행령」 별표 2
파일 주소의 flSeq 값을 바꾼다. 스크립트는 파싱 결과가 조각나면 아무것도 쓰지 않고 멈춘다.
"""
import argparse
import pathlib
import re
import sys

FL_SEQ = "171804457"  # 소득세법 시행령 [별표 2] <개정 2026.2.27>
FL_URL = "https://www.law.go.kr/LSW/flDownload.do?flSeq=%s"
SOURCE_PDF = pathlib.Path("tools/source/withholding-table-2026.pdf")
OUT_JS = pathlib.Path("data/withholding-2026.js")

# 국가법령정보센터 표기가 2026년판 기준으로 맞는지 확인하는 대조값
# (월급여액 구간 시작, 공제대상가족 1~5명 세액) — 공개된 표 사례와 일치해야 한다.
SPOT = {
    4620: [282170, 253700, 188830, 170080, 151330],
    5000: [335470, 306710, 237850, 219100, 200350],
    9980: [1503990, 1428170, 1198650, 1168650, 1138650],
}


def fetch_pdf(dest: pathlib.Path) -> pathlib.Path:
    import urllib.request

    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(FL_URL % FL_SEQ, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    if not data.startswith(b"%PDF"):
        raise SystemExit("내려받은 파일이 PDF가 아닙니다. flSeq 값을 확인하세요.")
    dest.write_bytes(data)
    print(f"내려받음 {dest} ({len(data):,} bytes)")
    return dest


def parse(pdf: pathlib.Path) -> tuple[list[list[int]], list[int]]:
    """(구간별 세액 646행, 월 10,000천원 정액 행) 을 돌려준다."""
    import pypdf

    rows: list[list[int]] = []
    at10m: list[int] = []
    for page in pypdf.PdfReader(str(pdf)).pages:
        for line in page.extract_text().split("\n"):
            line = line.strip()
            # 월 10,000천원 정액 행: "10,000천원 1,507,400 … 960,840"
            m10 = re.match(r"^10,000천원\s+([\d,]+(?:\s+[\d,]+){10})$", line)
            if m10:
                at10m = [int(c.replace(",", "")) for c in m10.group(1).split()]
                continue
            m = re.match(r"^([\d,]+)\s+([\d,]+)\s+(.*)$", line)
            if not m:
                continue
            lo = int(m.group(1).replace(",", ""))
            hi = int(m.group(2).replace(",", ""))
            if hi <= lo:
                continue
            cells = m.group(3).split()
            if len(cells) != 11:
                continue
            rows.append([lo] + [0 if c == "-" else int(c.replace(",", "")) for c in cells])
    return rows, at10m


def validate(rows: list[list[int]], at10m: list[int]) -> list[str]:
    problems: list[str] = []
    if len(at10m) != 11:
        problems.append(f"월 10,000천원 정액 행을 읽지 못했습니다: {at10m}")
    elif at10m[0] != 1507400:
        problems.append(f"월 10,000천원 1명 세액이 다릅니다: {at10m[0]}")
    if len(rows) < 600:
        problems.append(f"행이 너무 적습니다: {len(rows)}")
    if rows[0][0] != 770 or rows[-1][0] != 9980:
        problems.append(f"구간 범위가 다릅니다: {rows[0][0]}~{rows[-1][0]}")
    gaps = [(rows[i][1] if len(rows[i]) > 1 else 0, rows[i + 1][0])
            for i in range(len(rows) - 1) if rows[i][1] != rows[i + 1][0]]
    # rows[i][1] 은 첫 세액이므로 구간 끝은 별도 보관하지 않는다 → 인접성은 시작값 증가로 확인
    steps = [rows[i + 1][0] - rows[i][0] for i in range(len(rows) - 1)]
    if min(steps) <= 0:
        problems.append("구간 시작값이 증가하지 않습니다.")
    del gaps
    for i in range(len(rows) - 1):
        for j in range(1, 12):
            if rows[i][j] > rows[i + 1][j]:
                problems.append(f"월급여가 늘었는데 세액이 줄었습니다: {rows[i][0]} → {rows[i + 1][0]}")
                break
    for r in rows:
        for j in range(1, 11):
            if r[j] < r[j + 1]:
                problems.append(f"가족 수가 늘었는데 세액이 늘었습니다: {r[0]}")
                break
    by_start = {r[0]: r for r in rows}
    for start, want in SPOT.items():
        got = by_start.get(start, [])[1:6]
        if got != want:
            problems.append(f"대조값 불일치 {start}: {got} != {want}")
    return problems


def encode(rows: list[list[int]]) -> str:
    """'시작(천원):세액11개' 를 세미콜론으로 이어 붙인 문자열. 각 구간의 끝은 다음 구간 시작이다."""
    return ";".join(f"{r[0]}:" + ",".join(str(v) for v in r[1:]) for r in rows)


def write_js(rows: list[list[int]], at10m: list[int]) -> None:
    data = encode(rows)
    OUT_JS.parent.mkdir(parents=True, exist_ok=True)
    body = f"""/* 2026년 근로소득 간이세액표 — 소득세법 시행령 [별표 2] <개정 2026. 2. 27.>
 * 원문: 국가법령정보센터(law.go.kr) 별표 2 PDF · 시행 2026.3.1 이후 원천징수분부터 적용
 * 이 파일은 scripts/build_withholding_table.py 가 원문 PDF에서 그대로 옮겨 만든 것입니다.
 * data 형식: "월급여액구간시작(천원):공제대상가족 1~11명 세액" 을 ';' 로 이은 문자열.
 *            구간의 끝(미만)은 다음 구간의 시작값이다. 마지막 구간은 10,000천원 미만까지.
 */
window.WITHHOLDING_2026 = {{
  version: "2026-03-01",
  source: "소득세법 시행령 별표 2 (개정 2026.2.27, 2026.3.1 시행)",
  sourceUrl: "https://www.law.go.kr/법령/소득세법시행령",
  rows: {len(rows)},
  maxWage: 10000000,
  childCredit: {{ one: 20830, two: 45830, extra: 33330 }},
  at10m: [{', '.join(str(v) for v in at10m)}],
  data:
    "{data}"
}};
"""
    OUT_JS.write_text(body, encoding="utf-8")
    print(f"작성 {OUT_JS} — {len(rows)}행, {len(data):,}자")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", type=pathlib.Path, default=None)
    ap.add_argument("--check", action="store_true", help="내려받지 않고 data/*.js 구조만 검증")
    args = ap.parse_args()

    if args.check:
        text = OUT_JS.read_text(encoding="utf-8")
        data = re.search(r'data:\s*\n\s*"([^"]+)"', text).group(1)
        rows = []
        for chunk in data.split(";"):
            start, vals = chunk.split(":")
            rows.append([int(start)] + [int(v) for v in vals.split(",")])
        at10m = [int(v) for v in re.search(r'at10m:\s*\[([^\]]+)\]', text).group(1).split(",")]
        problems = validate(rows, at10m)
        print("검증 통과 ✅" if not problems else "검증 실패 ❌\n- " + "\n- ".join(problems))
        return 1 if problems else 0

    pdf = args.pdf
    if pdf is None:
        pdf = SOURCE_PDF if SOURCE_PDF.exists() else fetch_pdf(SOURCE_PDF)
    rows, at10m = parse(pdf)
    problems = validate(rows, at10m)
    if problems:
        print("파싱 결과가 이상해 아무것도 쓰지 않았습니다 ❌\n- " + "\n- ".join(problems))
        return 1
    write_js(rows, at10m)
    return 0


if __name__ == "__main__":
    sys.exit(main())
