#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
report-pptx (PDF 출력) : reports/{종목명}.md 를 PPTX와 동일한 7슬라이드 디자인의 PDF로 렌더링합니다.
PowerPoint/LibreOffice 없이 reportlab으로 직접 그립니다(맑은 고딕 임베드).

사용법:
    python build_pdf.py 삼성전자                 # reports/삼성전자.md -> reports/삼성전자.pdf
    python build_pdf.py reports/삼성전자.md
    python build_pdf.py 삼성전자 --out out.pdf --date 2026-06-11 --strict

build_pptx.py 의 파싱·가드레일 로직을 그대로 재사용합니다.
"""
import os
import sys
import argparse
import datetime

# 같은 스킬 폴더의 build_pptx 파싱 로직 재사용
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_pptx as B  # noqa: E402

from reportlab.lib.units import inch  # noqa: E402
from reportlab.lib.colors import Color, HexColor  # noqa: E402
from reportlab.pdfgen import canvas  # noqa: E402
from reportlab.pdfbase import pdfmetrics  # noqa: E402
from reportlab.pdfbase.ttfonts import TTFont  # noqa: E402

# ---- 폰트 등록 (맑은 고딕 고정) --------------------------------------------
FONT = "Malgun"
FONT_B = "MalgunBold"
WIN_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
pdfmetrics.registerFont(TTFont(FONT, os.path.join(WIN_FONTS, "malgun.ttf")))
try:
    pdfmetrics.registerFont(TTFont(FONT_B, os.path.join(WIN_FONTS, "malgunbd.ttf")))
except Exception:
    FONT_B = FONT  # 볼드 없으면 일반으로 대체

# ---- 색상 -------------------------------------------------------------------
KB_YELLOW = HexColor("#FFBC00")
DARK = HexColor("#333333")
GRAY = HexColor("#707070")
LIGHT = HexColor("#F2F2F2")
WHITE = HexColor("#FFFFFF")
HEADER_TXT = HexColor("#222222")

# 16:9 페이지 (PPTX 13.333 x 7.5 in 과 동일 비율)
PW, PH = 13.333 * inch, 7.5 * inch
ML = 0.7 * inch
CW = PW - 1.4 * inch
MAX_TABLE_ROWS = B.MAX_TABLE_ROWS
MAX_BULLETS = B.MAX_BULLETS


# ---- 텍스트 헬퍼 ------------------------------------------------------------
def wrap_text(c, text, font, size, max_w):
    """폭 max_w 안에서 줄바꿈된 라인 리스트 반환."""
    words = text.split(" ")
    lines, cur = [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if pdfmetrics.stringWidth(trial, font, size) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def draw_text(c, x, y, text, size, font=FONT, color=DARK):
    c.setFillColor(color)
    c.setFont(font, size)
    c.drawString(x, y, text)


def rect(c, x, y, w, h, color):
    c.setFillColor(color)
    c.rect(x, y, w, h, stroke=0, fill=1)


# ---- 슬라이드(페이지) 공통 --------------------------------------------------
def page_bg(c, color=WHITE):
    rect(c, 0, 0, PW, PH, color)


def slide_title(c, title, kicker=None):
    rect(c, 0, 0, 0.18 * inch, PH, KB_YELLOW)  # 좌측 악센트
    if kicker:
        draw_text(c, ML, PH - 0.6 * inch, kicker, 12, FONT_B, GRAY)
        ty = PH - 1.0 * inch
    else:
        ty = PH - 0.85 * inch
    draw_text(c, ML, ty, title, 26, FONT_B, DARK)
    rect(c, ML, ty - 0.16 * inch, 2.2 * inch, 0.06 * inch, KB_YELLOW)  # 언더라인
    return ty - 0.5 * inch  # 본문 시작 y(위에서 아래로 내려감)


def footer(c):
    draw_text(c, ML, 0.35 * inch,
              "본 분석은 학습용 분석입니다. 매매 결정은 단정하지 않습니다.", 9, FONT, GRAY)


# ---- 표 렌더 (행 넘침 방지) -------------------------------------------------
def draw_table(c, top_y, tbl, max_rows=MAX_TABLE_ROWS):
    header = tbl["header"]
    body = list(tbl["body"])
    ncols = len(header)
    omitted = 0
    if len(body) > max_rows - 1:
        omitted = len(body) - (max_rows - 2)
        body = body[: max_rows - 2]

    fsize = 12 if ncols <= 3 else (11 if ncols <= 5 else 10)
    row_h = 0.42 * inch if ncols <= 5 else 0.36 * inch
    col0 = CW * 0.30 if ncols >= 2 else CW
    colr = (CW - col0) / (ncols - 1) if ncols >= 2 else 0
    col_w = [col0] + [colr] * (ncols - 1)
    col_x = [ML]
    for w in col_w[:-1]:
        col_x.append(col_x[-1] + w)

    rows = [(header, True, False)] + [(r, False, i % 2 == 1) for i, r in enumerate(body)]
    if omitted:
        rows.append(([f"… 외 {omitted}행 생략 (가독성을 위해 축약)"], False, False))

    y = top_y
    for cells, is_head, alt in rows:
        # 배경
        bg = KB_YELLOW if is_head else (LIGHT if alt else WHITE)
        rect(c, ML, y - row_h, CW, row_h, bg)
        # 셀 텍스트
        is_note = (not is_head) and len(cells) == 1 and cells[0].startswith("…")
        for ci in range(ncols):
            val = cells[ci] if ci < len(cells) else ""
            if is_note and ci > 0:
                continue
            font = FONT_B if is_head else FONT
            color = HEADER_TXT if is_head else (GRAY if is_note else DARK)
            # 셀 폭 안에서 한 줄로 자르기(넘치면 말줄임)
            maxw = (CW - 0.16 * inch) if is_note else (col_w[ci] - 0.16 * inch)
            txt = val
            while txt and pdfmetrics.stringWidth(txt, font, fsize) > maxw:
                txt = txt[:-1]
            if txt != val and len(txt) > 1:
                txt = txt[:-1] + "…"
            draw_text(c, col_x[ci] + 0.08 * inch, y - row_h + (row_h - fsize) / 2 + 1,
                      txt, fsize, font, color)
        y -= row_h
    # 외곽선
    c.setStrokeColor(HexColor("#DDDDDD"))
    c.setLineWidth(0.5)
    c.rect(ML, y, CW, top_y - y, stroke=1, fill=0)
    return y - 0.2 * inch


def draw_bullets(c, top_y, bullets, max_bullets=MAX_BULLETS, size=13):
    bullets = bullets[:max_bullets]
    y = top_y
    for b in bullets:
        if y < 0.8 * inch:
            break
        # 옐로우 마커
        draw_text(c, ML, y - size, "●", size - 2, FONT_B, KB_YELLOW)
        lines = wrap_text(c, b, FONT, size, CW - 0.3 * inch)
        for ln in lines:
            if y < 0.8 * inch:
                break
            draw_text(c, ML + 0.28 * inch, y - size, ln, size, FONT, DARK)
            y -= size + 5
        y -= 4
    return y


# ---- 페이지들 ---------------------------------------------------------------
def cover_page(c, stock, date_str):
    page_bg(c)
    rect(c, 0, PH - 0.4 * inch, PW, 0.4 * inch, KB_YELLOW)       # 상단 밴드
    draw_text(c, 1.1 * inch, PH - 0.9 * inch, "무료 공개 데이터 기반 학습용", 13, FONT_B, GRAY)  # 첫머리(가드레일)
    rect(c, 0.8 * inch, PH - 4.5 * inch, 0.12 * inch, 2.2 * inch, KB_YELLOW)  # 좌측 악센트
    draw_text(c, 1.1 * inch, PH - 3.4 * inch, stock, 48, FONT_B, DARK)
    draw_text(c, 1.12 * inch, PH - 3.95 * inch, "주식 리서치 리포트", 20, FONT, GRAY)
    draw_text(c, 1.12 * inch, PH - 4.45 * inch, f"작성일 {date_str}", 14, FONT_B, DARK)
    draw_text(c, 1.12 * inch, 0.6 * inch,
              "개인투자자 단기 관점 · 본 분석은 학습용 분석입니다.", 11, FONT, GRAY)
    c.showPage()


def content_page(c, title, kicker, sec, strict, allow_bullets=True):
    page_bg(c)
    y = slide_title(c, title, kicker)
    if sec is None:
        draw_text(c, ML, y - 14, "해당 항목이 리포트(.md)에 없어 비워 둡니다.", 14, FONT, GRAY)
        footer(c)
        c.showPage()
        return
    sourced = B.section_has_source(sec)
    tables = B.parse_pipe_tables(sec["lines"])
    used = [(t["start"], t["end"]) for t in tables]
    rendered = 0
    for t in tables[:2]:
        t2 = B.guard_table(t, sourced, strict, title)
        if t2 is None:
            continue
        rows_left = MAX_TABLE_ROWS if rendered == 0 else 6
        y = draw_table(c, y, t2, max_rows=rows_left)
        rendered += 1
    if allow_bullets:
        bullets = B.extract_bullets(sec["lines"], used)
        bullets = B.guard_bullets(bullets, sourced, strict, title)
        mb = MAX_BULLETS if rendered == 0 else 4
        draw_bullets(c, y, bullets, max_bullets=mb)
    footer(c)
    c.showPage()


def price_page(c, sec, strict, chart_path):
    """가격/추세 페이지: 차트가 있으면 표(좌) + 차트(우)."""
    if not (chart_path and os.path.exists(chart_path)):
        content_page(c, "가격 / 추세", "CHART", sec, strict)
        return
    page_bg(c)
    y = slide_title(c, "가격 / 추세", "CHART")
    img_w = 7.4 * inch
    img_h = img_w * (4.4 / 7.6)
    img_x = PW - 0.5 * inch - img_w
    c.drawImage(chart_path, img_x, y - img_h, width=img_w, height=img_h,
                preserveAspectRatio=True, mask="auto")
    left, width = ML, img_x - ML - 0.25 * inch
    ty = y
    if sec is not None:
        sourced = B.section_has_source(sec)
        tables = B.parse_pipe_tables(sec["lines"])
        used = [(t["start"], t["end"]) for t in tables]
        if tables:
            t2 = B.guard_table(tables[0], sourced, strict, "가격 / 추세")
            if t2 is not None:
                ty = draw_table_at(c, ty, t2, left, width, max_rows=9)
        bullets = B.guard_bullets(B.extract_bullets(sec["lines"], used), sourced, strict, "가격 / 추세")
        yb = ty
        for b in bullets[:3]:
            if yb < 0.8 * inch:
                break
            draw_text(c, left, yb - 11, "●", 9, FONT_B, KB_YELLOW)
            for ln in wrap_text(c, b, FONT, 11, width - 0.3 * inch):
                draw_text(c, left + 0.22 * inch, yb - 11, ln, 11, FONT, DARK)
                yb -= 15
            yb -= 3
    footer(c)
    c.showPage()


def draw_table_at(c, top_y, tbl, left, width, max_rows=MAX_TABLE_ROWS):
    """draw_table 의 위치/폭 지정 버전."""
    header = tbl["header"]; body = list(tbl["body"]); ncols = len(header)
    omitted = 0
    if len(body) > max_rows - 1:
        omitted = len(body) - (max_rows - 2); body = body[: max_rows - 2]
    fsize = 12 if ncols <= 3 else (11 if ncols <= 5 else 10)
    row_h = 0.42 * inch if ncols <= 5 else 0.36 * inch
    col0 = width * 0.34 if ncols >= 2 else width
    colr = (width - col0) / (ncols - 1) if ncols >= 2 else 0
    col_w = [col0] + [colr] * (ncols - 1)
    col_x = [left]
    for w in col_w[:-1]:
        col_x.append(col_x[-1] + w)
    rows = [(header, True, False)] + [(r, False, i % 2 == 1) for i, r in enumerate(body)]
    if omitted:
        rows.append(([f"… 외 {omitted}행 생략"], False, False))
    y = top_y
    for cells, is_head, alt in rows:
        bg = KB_YELLOW if is_head else (LIGHT if alt else WHITE)
        rect(c, left, y - row_h, width, row_h, bg)
        is_note = (not is_head) and len(cells) == 1 and cells[0].startswith("…")
        for ci in range(ncols):
            val = cells[ci] if ci < len(cells) else ""
            if is_note and ci > 0:
                continue
            font = FONT_B if is_head else FONT
            color = HEADER_TXT if is_head else (GRAY if is_note else DARK)
            maxw = (width - 0.16 * inch) if is_note else (col_w[ci] - 0.16 * inch)
            txt = val
            while txt and pdfmetrics.stringWidth(txt, font, fsize) > maxw:
                txt = txt[:-1]
            if txt != val and len(txt) > 1:
                txt = txt[:-1] + "…"
            draw_text(c, col_x[ci] + 0.08 * inch, y - row_h + (row_h - fsize) / 2 + 1,
                      txt, fsize, font, color)
        y -= row_h
    c.setStrokeColor(HexColor("#DDDDDD")); c.setLineWidth(0.5)
    c.rect(left, y, width, top_y - y, stroke=1, fill=0)
    return y - 0.2 * inch


def summary_page(c, sec, strict):
    page_bg(c, DARK)
    rect(c, 0, PH - 0.25 * inch, PW, 0.25 * inch, KB_YELLOW)
    draw_text(c, ML, PH - 0.9 * inch, "한 줄 종합", 16, FONT_B, KB_YELLOW)
    text = "종합 의견이 리포트에 없어 비워 둡니다."
    extra = []
    if sec is not None:
        tbls = B.parse_pipe_tables(sec["lines"])
        bullets = B.extract_bullets(sec["lines"], [(t["start"], t["end"]) for t in tbls])
        bullets = B.guard_bullets(bullets, B.section_has_source(sec), strict, "한 줄 종합")
        cand = [b for b in bullets if "학습용" not in b and "사람의 몫" not in b]
        if cand:
            text = cand[0]
            extra = cand[1:3]
    y = PH - 2.2 * inch
    for ln in wrap_text(c, text, FONT_B, 24, CW):
        draw_text(c, ML, y, ln, 24, FONT_B, WHITE)
        y -= 34
    y -= 10
    for e in extra:
        for ln in wrap_text(c, e, FONT, 15, CW):
            draw_text(c, ML, y, ln, 15, FONT, HexColor("#DDDDDD"))
            y -= 22
        y -= 4
    draw_text(c, ML, 0.7 * inch,
              "투자 판단은 사람의 몫입니다. · 본 분석은 학습용 분석입니다.", 12, FONT, KB_YELLOW)
    c.showPage()


def sources_page(c, md):
    """마지막 부록: 데이터 출처·기준일 목록 (가드레일)."""
    page_bg(c)
    y = slide_title(c, "데이터 출처 · 기준일", "SOURCES")
    sources = B.extract_sources(md)
    if not sources:
        draw_text(c, ML, y - 14, "본문에 표기된 출처가 없습니다.", 14, FONT, GRAY)
        footer(c)
        c.showPage()
        return
    cap = 13
    omitted = max(0, len(sources) - cap)
    for s in sources[:cap]:
        if y < 0.8 * inch:
            break
        draw_text(c, ML, y - 12, "•", 12, FONT_B, KB_YELLOW)
        lines = wrap_text(c, s, FONT, 12, CW - 0.3 * inch)
        for ln in lines:
            draw_text(c, ML + 0.22 * inch, y - 12, ln, 12, FONT, DARK)
            y -= 17
        y -= 3
    if omitted and y > 0.8 * inch:
        draw_text(c, ML, y - 11, f"… 외 {omitted}건", 11, FONT, GRAY)
    footer(c)
    c.showPage()


# ---- 메인 -------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="종목 리서치 .md -> 디자인 PDF")
    ap.add_argument("input", help="종목명 또는 reports/종목명.md 경로")
    ap.add_argument("--out", default=None)
    ap.add_argument("--date", default=None)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    # 경로 해석 (확장자만 .pdf 로)
    if args.input.lower().endswith(".md"):
        in_path = args.input
        stock = os.path.splitext(os.path.basename(args.input))[0]
    else:
        stock = args.input
        in_path = os.path.join("reports", f"{args.input}.md")
    out_path = args.out or (os.path.splitext(in_path)[0] + ".pdf")

    if not os.path.exists(in_path):
        print(f"[오류] 입력 파일을 찾을 수 없습니다: {in_path}", file=sys.stderr)
        sys.exit(1)
    date_str = args.date or datetime.date.today().isoformat()

    with open(in_path, encoding="utf-8") as f:
        md = f.read()
    sections, h1 = B.parse_sections(md)
    if h1:
        import re
        stock = re.split(r"[:：(\[]", h1)[0].strip() or stock

    c = canvas.Canvas(out_path, pagesize=(PW, PH))
    cover_page(c, stock, date_str)
    content_page(c, "종목 개요", "OVERVIEW", B.find_section(sections, "overview"), args.strict)
    content_page(c, "재무 요약 (최근 3개년)", "FINANCIALS", B.find_section(sections, "financial"), args.strict)
    chart_path = os.path.join(os.path.dirname(in_path) or ".", "charts", f"{stock}_price.png")
    price_page(c, B.find_section(sections, "price"), args.strict, chart_path)
    content_page(c, "뉴스 · 심리", "NEWS & SENTIMENT", B.find_section(sections, "news"), args.strict)
    content_page(c, "리스크", "RISK", B.find_section(sections, "risk"), args.strict)
    summary_page(c, B.find_section(sections, "summary"), args.strict)
    sources_page(c, md)
    c.save()

    print(f"[완료] {out_path} (8페이지)")
    if B.warnings_log:
        print(f"\n[가드레일 경고 {len(B.warnings_log)}건]", file=sys.stderr)
        for w in B.warnings_log:
            print("  - " + w, file=sys.stderr)


if __name__ == "__main__":
    main()
