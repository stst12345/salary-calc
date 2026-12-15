#!/usr/bin/env python3
"""og-image.png (1200×630) 생성 — 실행: python3 tools/make_og.py"""
from PIL import Image, ImageDraw, ImageFont

W, H = 1200, 630
BG = "#f5f4ef"
INK = "#132019"
BRAND = "#12463a"
GOLD = "#f4d79a"
ACCENT = "#8a6216"
GRAY = "#47554f"
LINE = "#e3e6e1"
FONT = "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf"


def f(size):
    return ImageFont.truetype(FONT, size)


img = Image.new("RGB", (W, H), BG)
d = ImageDraw.Draw(img)

# 배경 장식
d.ellipse((820, -320, 1520, 380), fill="#efece1")
d.ellipse((-320, 460, 240, 1020), fill="#e9efe9")

# 브랜드
d.rounded_rectangle((80, 56, 124, 100), radius=12, fill=BRAND)
d.text((104, 78), "₩", font=f(30), fill=GOLD, anchor="mm")
d.text((138, 78), "직장인 돈 계산기", font=f(30), fill=INK, anchor="lm")

# 아이브로우
label = "2026년 요율 · 간이세액표 원문"
lw = d.textlength(label, font=f(22))
d.rounded_rectangle((80, 132, 80 + lw + 36, 176), radius=22, fill="#fbf1dd")
d.text((80 + 18, 154), label, font=f(22), fill=ACCENT, anchor="lm")

# 헤드라인
d.text((80, 234), "세금 떼고", font=f(70), fill=INK, anchor="lm", stroke_width=1, stroke_fill=INK)
hl_w = d.textlength("진짜 월급은?", font=f(70))
d.rectangle((82, 330, 80 + hl_w, 358), fill="#f2d69a")
d.text((80, 316), "진짜 월급은?", font=f(70), fill=BRAND, anchor="lm", stroke_width=1, stroke_fill=BRAND)

# 서브카피
d.text((80, 408), "연봉만 넣으면 4대보험·소득세를 항목별로", font=f(24), fill=GRAY, anchor="lm")
d.text((80, 444), "퇴직금·퇴직소득세, 실업급여까지 한 페이지에서", font=f(24), fill=GRAY, anchor="lm")

# 칩
chips = [("월 실수령액", 80), ("퇴직금", 236), ("실업급여", 344), ("연봉 비교표", 452)]
for text, x in chips:
    w = d.textlength(text, font=f(21))
    d.rounded_rectangle((x, 496, x + w + 34, 540), radius=22, outline="#d5dbd6", width=2, fill="#ffffff")
    d.text((x + 17, 518), text, font=f(21), fill=INK, anchor="lm")

# 오른쪽 급여명세서 카드
card = (690, 78, 1124, 552)
d.rounded_rectangle(card, radius=32, fill="#ffffff", outline=LINE, width=2)
d.text((724, 120), "2026년 12월 급여명세서", font=f(22), fill=INK, anchor="lm")
d.text((1090, 120), "예시", font=f(18), fill="#8a938d", anchor="rm")
d.line([(724, 150), (1090, 150)], fill=LINE, width=2)

rows = [
    ("월 급여(세전)", "4,166,667원", INK),
    ("과세 대상(식대 제외)", "3,966,667원", GRAY),
    ("국민연금 4.75%", "−188,385원", "#a33a2a"),
    ("건강·장기요양", "−161,338원", "#a33a2a"),
    ("고용보험 0.9%", "−35,700원", "#a33a2a"),
    ("소득세·지방소득세", "−209,682원", "#a33a2a"),
]
y = 186
for label_t, value, color in rows:
    d.text((724, y), label_t, font=f(20), fill=GRAY, anchor="lm")
    d.text((1090, y), value, font=f(20), fill=color, anchor="rm")
    y += 40

d.line([(724, y + 6), (1090, y + 6)], fill=INK, width=3)
d.text((724, y + 48), "실수령액", font=f(20), fill=BRAND, anchor="lm")
d.text((1090, y + 50), "3,571,562원", font=f(38), fill=INK, anchor="rm", stroke_width=1, stroke_fill=INK)
d.text((724, y + 96), "부양가족 1명 · 식대 20만원 비과세", font=f(17), fill="#8a938d", anchor="lm")

img.save("og-image.png", optimize=True)
print("saved og-image.png")
