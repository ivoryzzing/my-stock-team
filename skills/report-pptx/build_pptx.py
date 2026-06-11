#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
report-pptx : reports/{종목명}.md 종목 리서치 리포트를 디자인된 PPTX로 변환합니다.

사용법:
    python build_pptx.py 삼성전자                  # reports/삼성전자.md -> reports/삼성전자.pptx
    python build_pptx.py reports/삼성전자.md        # 경로 직접 지정도 가능
    python build_pptx.py 삼성전자 --out out.pptx --date 2026-06-11 --strict

설계 사양(고정):
  - 슬라이드 순서: 표지 → 종목 개요 → 재무 요약 → 가격/추세 → 뉴스·심리 → 리스크 → 한 줄 종합
  - 포인트색 KB 옐로우(#FFBC00) + 본문 그레이/화이트, 차분한 금융 리포트 톤
  - 한글 폰트는 '맑은 고딕' 하나로 고정(라틴/한글/기호 모두) — 글자 깨짐 방지
  - 수치 옆 (출처/기준일) 표기 강제 — 출처 없는 숫자는 싣지 않음(--strict 시 제거, 기본은 경고)
  - 매수/매도·목표가 단정 표현 감지 시 경고
  - 표가 슬라이드 밖으로 잘리지 않게 행 수 제한(초과 시 '… 외 N행 생략')
"""
import sys
import os
import re
import argparse
import datetime

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.oxml.ns import qn

# ---- 디자인 상수 ------------------------------------------------------------
FONT = "맑은 고딕"
KB_YELLOW = RGBColor(0xFF, 0xBC, 0x00)
DARK = RGBColor(0x33, 0x33, 0x33)      # 본문/제목 진회색
GRAY = RGBColor(0x70, 0x70, 0x70)      # 보조 텍스트
LIGHT = RGBColor(0xF2, 0xF2, 0xF2)     # 표 본문 음영
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
HEADER_TXT = RGBColor(0x22, 0x22, 0x22)

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)
MARGIN_L = Inches(0.7)
CONTENT_W = SLIDE_W - Inches(1.4)

MAX_TABLE_ROWS = 9      # 헤더 포함, 슬라이드 밖으로 잘리지 않게 제한
MAX_BULLETS = 7

# ---- 정규식 -----------------------------------------------------------------
FIGURE_RE = re.compile(
    r"(\d[\d,]*\.?\d*\s*(조|억|만\s*주|천\s*주|원|%|배|pt|포인트))"
    r"|(\d{1,3}(?:,\d{3})+)"
)
SOURCE_RE = re.compile(r"(출처|기준일|\d{4}-\d{2}-\d{2})")
FORBIDDEN_RE = re.compile(
    r"(매수하세요|매도하세요|사세요|파세요|매수 추천|매도 추천|사야\s*한|팔아야\s*한|목표가|목표\s*주가)"
)

# 섹션 제목 → 고정 슬라이드 매핑 키워드
SECTION_KEYWORDS = {
    "overview": ["개요", "프로필", "기업 소개", "회사 소개"],
    "financial": ["재무", "실적"],
    "price": ["가격", "추세", "차트", "기술적", "수급"],
    "news": ["뉴스", "심리", "센티", "이슈"],
    "risk": ["리스크", "위험"],
    "summary": ["한 줄", "종합", "결론", "총평"],
}

warnings_log = []


def warn(msg):
    warnings_log.append(msg)


# ---- 폰트 헬퍼 (한글 깨짐 방지: latin/ea/cs 모두 맑은 고딕) -----------------
def style_run(run, size=None, bold=False, color=DARK, name=FONT):
    run.font.name = name
    if size is not None:
        run.font.size = Pt(size)
    run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color
    rPr = run._r.get_or_add_rPr()
    for tag in ("a:ea", "a:cs"):
        el = rPr.find(qn(tag))
        if el is None:
            el = rPr.makeelement(qn(tag), {})
            rPr.append(el)
        el.set("typeface", name)


def add_textbox(slide, left, top, width, height, anchor=MSO_ANCHOR.TOP):
    tb = slide.shapes.add_textbox(left, top, width, height)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    return tb, tf


def add_rect(slide, left, top, width, height, color):
    from pptx.enum.shapes import MSO_SHAPE
    shp = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
    shp.fill.solid()
    shp.fill.fore_color.rgb = color
    shp.line.fill.background()
    shp.shadow.inherit = False
    return shp


# ---- 마크다운 파싱 ----------------------------------------------------------
def parse_sections(md):
    """헤딩 기준으로 (title, level, lines[]) 섹션 리스트로 분해."""
    sections = []
    cur = {"title": "", "level": 0, "lines": []}
    title_h1 = None
    for raw in md.splitlines():
        m = re.match(r"^(#{1,6})\s+(.*)$", raw.strip())
        if m:
            level = len(m.group(1))
            title = m.group(2).strip()
            if level == 1 and title_h1 is None:
                title_h1 = title
            if cur["title"] or cur["lines"]:
                sections.append(cur)
            cur = {"title": title, "level": level, "lines": []}
        else:
            cur["lines"].append(raw)
    if cur["title"] or cur["lines"]:
        sections.append(cur)
    return sections, title_h1


def parse_pipe_tables(lines):
    """라인들에서 GFM 파이프 표를 추출. [(rows[][], end_index)] 형태로 반환."""
    tables = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i].strip()
        if line.startswith("|") and "|" in line[1:]:
            # 다음 줄이 구분선(---)인지 확인
            if i + 1 < n and re.match(r"^\|?\s*:?-{2,}", lines[i + 1].strip().replace(" ", "")):
                header = split_row(lines[i])
                body = []
                j = i + 2
                while j < n and lines[j].strip().startswith("|"):
                    body.append(split_row(lines[j]))
                    j += 1
                tables.append({"header": header, "body": body, "start": i, "end": j})
                i = j
                continue
        i += 1
    return tables


def split_row(line):
    cells = line.strip().strip("|").split("|")
    return [c.strip() for c in cells]


def extract_bullets(lines, used_ranges):
    """표가 아닌 영역의 불릿/문단 텍스트 추출."""
    bullets = []
    for idx, raw in enumerate(lines):
        if any(s <= idx < e for (s, e) in used_ranges):
            continue
        t = raw.strip()
        if not t:
            continue
        if t.startswith("|"):
            continue
        # 마크다운 장식 제거
        t = re.sub(r"^[-*>]\s+", "", t)
        t = re.sub(r"^\d+\.\s+", "", t)
        t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
        t = re.sub(r"\*(.+?)\*", r"\1", t)
        t = re.sub(r"`(.+?)`", r"\1", t)
        t = t.replace("#", "").strip()
        if t:
            bullets.append(t)
    return bullets


def section_has_source(sec):
    return any(SOURCE_RE.search(l) for l in sec["lines"]) or bool(SOURCE_RE.search(sec["title"]))


def find_section(sections, key):
    kws = SECTION_KEYWORDS[key]
    for sec in sections:
        if any(kw in sec["title"] for kw in kws):
            return sec
    return None


def extract_sources(md):
    """본문의 (출처: …) 표기를 중복 없이 순서대로 모읍니다. (가드레일: 끝에 출처 목록)"""
    seen = []
    for m in re.finditer(r"\(출처[:：]\s*([^)]+)\)", md):
        s = re.sub(r"\s+", " ", m.group(1).strip())
        if s and s not in seen:
            seen.append(s)
    return seen


# ---- 가드레일 적용 ----------------------------------------------------------
def guard_bullets(bullets, sec_sourced, strict, where):
    out = []
    for b in bullets:
        if FORBIDDEN_RE.search(b):
            warn(f"[{where}] 매매 단정/목표가 표현 감지: \"{b[:40]}…\"")
        if FIGURE_RE.search(b) and not SOURCE_RE.search(b) and not sec_sourced:
            warn(f"[{where}] 출처 없는 수치 발견: \"{b[:40]}…\"" + (" → 제외함" if strict else " → 유지(검토 필요)"))
            if strict:
                continue
        out.append(b)
    return out


def guard_table(tbl, sec_sourced, strict, where):
    has_fig = any(FIGURE_RE.search(c) for row in [tbl["header"]] + tbl["body"] for c in row)
    if has_fig and not sec_sourced:
        warn(f"[{where}] 표에 출처 표기가 없습니다." + (" → 표 제외함" if strict else " → 유지(검토 필요)"))
        if strict:
            return None
    return tbl


# ---- 슬라이드 렌더링 --------------------------------------------------------
def blank_slide(prs):
    return prs.slides.add_slide(prs.slide_layouts[6])


def add_slide_title(slide, text, kicker=None):
    # 좌측 옐로우 악센트 바
    add_rect(slide, Inches(0), Inches(0), Inches(0.18), SLIDE_H, KB_YELLOW)
    top = Inches(0.55)
    if kicker:
        _, ktf = add_textbox(slide, MARGIN_L, Inches(0.35), CONTENT_W, Inches(0.35))
        r = ktf.paragraphs[0].add_run()
        r.text = kicker
        style_run(r, size=12, bold=True, color=GRAY)
        top = Inches(0.7)
    _, tf = add_textbox(slide, MARGIN_L, top, CONTENT_W, Inches(0.7))
    r = tf.paragraphs[0].add_run()
    r.text = text
    style_run(r, size=26, bold=True, color=DARK)
    # 제목 밑 옐로우 언더라인
    add_rect(slide, MARGIN_L, Inches(1.42), Inches(2.2), Inches(0.06), KB_YELLOW)
    return Inches(1.7)  # 본문 시작 top


def add_footer(slide):
    _, tf = add_textbox(slide, MARGIN_L, SLIDE_H - Inches(0.45), CONTENT_W, Inches(0.35))
    r = tf.paragraphs[0].add_run()
    r.text = "본 분석은 학습용 분석입니다. 매매 결정은 단정하지 않습니다."
    style_run(r, size=9, color=GRAY)


def render_table(slide, top, tbl, max_rows=MAX_TABLE_ROWS, left=MARGIN_L, width=CONTENT_W):
    header = tbl["header"]
    body = list(tbl["body"])
    ncols = len(header)
    # 행 넘침 방지: 헤더 + 본문 제한
    omitted = 0
    if len(body) > max_rows - 1:
        omitted = len(body) - (max_rows - 2)
        body = body[: max_rows - 2]
    nrows = len(body) + 1 + (1 if omitted else 0)

    # 컬럼 수에 따른 폰트 크기
    fsize = 12 if ncols <= 3 else (11 if ncols <= 5 else 10)
    row_h = Inches(0.42) if ncols <= 5 else Inches(0.38)
    table_h = row_h * nrows
    gph = slide.shapes.add_table(nrows, ncols, left, top, width, table_h)
    table = gph.table
    table.first_row = False
    table.horz_banding = False

    # 컬럼 폭: 1열은 넓게
    if ncols >= 2:
        first = int(width * 0.34)
        rest = int((width - first) / (ncols - 1))
        table.columns[0].width = Emu(first)
        for c in range(1, ncols):
            table.columns[c].width = Emu(rest)

    def fill_cell(cell, text, header_row=False, alt=False):
        cell.margin_left = Inches(0.08)
        cell.margin_right = Inches(0.08)
        cell.margin_top = Inches(0.02)
        cell.margin_bottom = Inches(0.02)
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        cell.fill.solid()
        cell.fill.fore_color.rgb = KB_YELLOW if header_row else (LIGHT if alt else WHITE)
        tf = cell.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.LEFT
        r = p.add_run()
        r.text = text
        style_run(r, size=fsize, bold=header_row,
                  color=HEADER_TXT if header_row else DARK)

    for c in range(ncols):
        fill_cell(table.cell(0, c), header[c] if c < len(header) else "", header_row=True)
    for ri, row in enumerate(body):
        for c in range(ncols):
            val = row[c] if c < len(row) else ""
            fill_cell(table.cell(ri + 1, c), val, alt=(ri % 2 == 1))
    if omitted:
        cell = table.cell(nrows - 1, 0)
        fill_cell(cell, f"… 외 {omitted}행 생략 (슬라이드 가독성을 위해 축약)")
        # 병합
        if ncols > 1:
            cell.merge(table.cell(nrows - 1, ncols - 1))
    return top + table_h + Inches(0.2)


def render_bullets(slide, top, bullets, max_bullets=MAX_BULLETS, size=14):
    if not bullets:
        return top
    bullets = bullets[:max_bullets]
    h = SLIDE_H - top - Inches(0.6)
    _, tf = add_textbox(slide, MARGIN_L, top, CONTENT_W, h)
    for i, b in enumerate(bullets):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(6)
        # 옐로우 불릿 마커
        rb = p.add_run()
        rb.text = "● "
        style_run(rb, size=size - 2, bold=True, color=KB_YELLOW)
        r = p.add_run()
        r.text = b
        style_run(r, size=size, color=DARK)
    return top + h


def render_content_slide(prs, title, kicker, sec, strict, allow_bullets=True):
    slide = blank_slide(prs)
    add_rect(slide, Inches(0), Inches(0), SLIDE_W, SLIDE_H, WHITE)
    top = add_slide_title(slide, title, kicker)
    if sec is None:
        _, tf = add_textbox(slide, MARGIN_L, top, CONTENT_W, Inches(1))
        r = tf.paragraphs[0].add_run()
        r.text = "해당 항목이 리포트(.md)에 없어 비워 둡니다."
        style_run(r, size=14, color=GRAY)
        add_footer(slide)
        return
    sourced = section_has_source(sec)
    tables = parse_pipe_tables(sec["lines"])
    used = [(t["start"], t["end"]) for t in tables]
    # 표 렌더 (최대 2개)
    rendered = 0
    for t in tables[:2]:
        t2 = guard_table(t, sourced, strict, title)
        if t2 is None:
            continue
        rows_left = MAX_TABLE_ROWS if rendered == 0 else 6
        top = render_table(slide, top, t2, max_rows=rows_left)
        rendered += 1
    # 불릿
    if allow_bullets:
        bullets = extract_bullets(sec["lines"], used)
        bullets = guard_bullets(bullets, sourced, strict, title)
        # 표를 이미 그렸으면 불릿은 더 짧게
        mb = MAX_BULLETS if rendered == 0 else 4
        render_bullets(slide, top, bullets, max_bullets=mb)
    add_footer(slide)


def render_price_slide(prs, sec, strict, chart_path):
    """가격/추세 슬라이드: 차트가 있으면 표(좌) + 차트(우) 나란히 배치."""
    if not (chart_path and os.path.exists(chart_path)):
        # 차트 없으면 일반 슬라이드로 폴백
        render_content_slide(prs, "가격 / 추세", "CHART", sec, strict)
        return
    slide = blank_slide(prs)
    add_rect(slide, Inches(0), Inches(0), SLIDE_W, SLIDE_H, WHITE)
    top = add_slide_title(slide, "가격 / 추세", "CHART")
    # 우측 차트 (원본 7.6x4.4 비율 유지)
    img_w = Inches(7.4)
    img_h = img_w * (4.4 / 7.6)
    img_left = SLIDE_W - Inches(0.5) - img_w
    slide.shapes.add_picture(chart_path, img_left, top, width=img_w, height=img_h)
    # 좌측 표 + 코멘트
    left = MARGIN_L
    width = img_left - left - Inches(0.25)
    y = top
    if sec is not None:
        sourced = section_has_source(sec)
        tables = parse_pipe_tables(sec["lines"])
        used = [(t["start"], t["end"]) for t in tables]
        if tables:
            t2 = guard_table(tables[0], sourced, strict, "가격 / 추세")
            if t2 is not None:
                y = render_table(slide, y, t2, max_rows=9, left=left, width=width)
        bullets = guard_bullets(extract_bullets(sec["lines"], used), sourced, strict, "가격 / 추세")
        # 좌측 폭이 좁으므로 코멘트는 표 아래가 아니라 차트 아래 전체폭에 짧게
        if bullets and y < SLIDE_H - Inches(1.0):
            _, tf = add_textbox(slide, left, y, width, SLIDE_H - y - Inches(0.6))
            for i, b in enumerate(bullets[:3]):
                p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                p.space_after = Pt(4)
                rb = p.add_run(); rb.text = "● "; style_run(rb, size=10, bold=True, color=KB_YELLOW)
                r = p.add_run(); r.text = b; style_run(r, size=11, color=DARK)
    add_footer(slide)


def render_cover(prs, stock, date_str):
    slide = blank_slide(prs)
    add_rect(slide, Inches(0), Inches(0), SLIDE_W, SLIDE_H, WHITE)
    # 상단 옐로우 밴드
    add_rect(slide, Inches(0), Inches(0), SLIDE_W, Inches(0.4), KB_YELLOW)
    # 첫머리 학습용 한 줄 (가드레일)
    _, ltf = add_textbox(slide, Inches(1.1), Inches(0.6), Inches(11), Inches(0.4))
    rl = ltf.paragraphs[0].add_run()
    rl.text = "무료 공개 데이터 기반 학습용"
    style_run(rl, size=13, bold=True, color=GRAY)
    # 좌측 굵은 악센트
    add_rect(slide, Inches(0.8), Inches(2.3), Inches(0.12), Inches(2.2), KB_YELLOW)
    _, tf = add_textbox(slide, Inches(1.1), Inches(2.25), Inches(11), Inches(1.2))
    r = tf.paragraphs[0].add_run()
    r.text = stock
    style_run(r, size=48, bold=True, color=DARK)
    _, tf2 = add_textbox(slide, Inches(1.12), Inches(3.55), Inches(11), Inches(0.6))
    r2 = tf2.paragraphs[0].add_run()
    r2.text = "주식 리서치 리포트"
    style_run(r2, size=20, color=GRAY)
    _, tf3 = add_textbox(slide, Inches(1.12), Inches(4.2), Inches(11), Inches(0.5))
    r3 = tf3.paragraphs[0].add_run()
    r3.text = f"작성일 {date_str}"
    style_run(r3, size=14, bold=True, color=DARK)
    # 하단 안내
    _, tf4 = add_textbox(slide, Inches(1.12), SLIDE_H - Inches(0.9), Inches(11), Inches(0.5))
    r4 = tf4.paragraphs[0].add_run()
    r4.text = "개인투자자 단기 관점 · 본 분석은 학습용 분석입니다."
    style_run(r4, size=11, color=GRAY)


def render_sources_slide(prs, md):
    """마지막 부록: 데이터 출처·기준일 목록 (가드레일)."""
    slide = blank_slide(prs)
    add_rect(slide, Inches(0), Inches(0), SLIDE_W, SLIDE_H, WHITE)
    top = add_slide_title(slide, "데이터 출처 · 기준일", "SOURCES")
    sources = extract_sources(md)
    if not sources:
        _, tf = add_textbox(slide, MARGIN_L, top, CONTENT_W, Inches(1))
        r = tf.paragraphs[0].add_run()
        r.text = "본문에 표기된 출처가 없습니다."
        style_run(r, size=14, color=GRAY)
        add_footer(slide)
        return
    # 넘치면 축약
    cap = 13
    omitted = max(0, len(sources) - cap)
    shown = sources[:cap]
    _, tf = add_textbox(slide, MARGIN_L, top, CONTENT_W, SLIDE_H - top - Inches(0.6))
    for i, s in enumerate(shown):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(4)
        rb = p.add_run(); rb.text = "• "; style_run(rb, size=12, bold=True, color=KB_YELLOW)
        r = p.add_run(); r.text = s; style_run(r, size=12, color=DARK)
    if omitted:
        p = tf.add_paragraph()
        r = p.add_run(); r.text = f"… 외 {omitted}건"; style_run(r, size=11, color=GRAY)
    add_footer(slide)


def render_summary_slide(prs, sec, strict):
    slide = blank_slide(prs)
    add_rect(slide, Inches(0), Inches(0), SLIDE_W, SLIDE_H, DARK)  # 다크 배경 강조
    add_rect(slide, Inches(0), Inches(0), SLIDE_W, Inches(0.25), KB_YELLOW)
    _, ktf = add_textbox(slide, MARGIN_L, Inches(0.8), CONTENT_W, Inches(0.5))
    rk = ktf.paragraphs[0].add_run()
    rk.text = "한 줄 종합"
    style_run(rk, size=16, bold=True, color=KB_YELLOW)

    # 종합 문장 선정: 가장 핵심적인 한두 줄
    text = "종합 의견이 리포트에 없어 비워 둡니다."
    extra = []
    if sec is not None:
        bullets = extract_bullets(sec["lines"], [(t["start"], t["end"]) for t in parse_pipe_tables(sec["lines"])])
        sourced = section_has_source(sec)
        bullets = guard_bullets(bullets, sourced, strict, "한 줄 종합")
        # 매매 안내/면책 문구는 본문에서 제외
        cand = [b for b in bullets if "학습용" not in b and "사람의 몫" not in b]
        if cand:
            text = cand[0]
            extra = cand[1:3]
    _, tf = add_textbox(slide, MARGIN_L, Inches(2.2), CONTENT_W, Inches(2.6), anchor=MSO_ANCHOR.TOP)
    r = tf.paragraphs[0].add_run()
    r.text = text
    style_run(r, size=24, bold=True, color=WHITE)
    for e in extra:
        p = tf.add_paragraph()
        p.space_before = Pt(10)
        re_ = p.add_run()
        re_.text = e
        style_run(re_, size=15, color=RGBColor(0xDD, 0xDD, 0xDD))
    # 면책
    _, ff = add_textbox(slide, MARGIN_L, SLIDE_H - Inches(1.0), CONTENT_W, Inches(0.7))
    rf = ff.paragraphs[0].add_run()
    rf.text = "투자 판단은 사람의 몫입니다. · 본 분석은 학습용 분석입니다."
    style_run(rf, size=12, color=KB_YELLOW)


# ---- 메인 -------------------------------------------------------------------
def resolve_paths(arg_input, out):
    if arg_input.lower().endswith(".md"):
        in_path = arg_input
        stock = os.path.splitext(os.path.basename(arg_input))[0]
    else:
        stock = arg_input
        in_path = os.path.join("reports", f"{arg_input}.md")
    if out:
        out_path = out
    else:
        out_path = os.path.splitext(in_path)[0] + ".pptx"
    return in_path, out_path, stock


def main():
    ap = argparse.ArgumentParser(description="종목 리서치 .md -> 디자인 PPTX")
    ap.add_argument("input", help="종목명 또는 reports/종목명.md 경로")
    ap.add_argument("--out", default=None, help="출력 pptx 경로(기본: 입력과 동일 위치)")
    ap.add_argument("--date", default=None, help="작성일 YYYY-MM-DD (기본: 오늘)")
    ap.add_argument("--strict", action="store_true", help="출처 없는 수치/표를 제거")
    args = ap.parse_args()

    in_path, out_path, stock = resolve_paths(args.input, args.out)
    if not os.path.exists(in_path):
        print(f"[오류] 입력 파일을 찾을 수 없습니다: {in_path}", file=sys.stderr)
        sys.exit(1)
    date_str = args.date or datetime.date.today().isoformat()

    with open(in_path, encoding="utf-8") as f:
        md = f.read()
    sections, h1 = parse_sections(md)
    if h1:  # H1 제목에 종목명이 있으면 우선 사용
        stock = re.split(r"[:：(\[]", h1)[0].strip() or stock

    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H

    # 고정 순서로 슬라이드 생성
    render_cover(prs, stock, date_str)
    render_content_slide(prs, "종목 개요", "OVERVIEW", find_section(sections, "overview"), args.strict)
    render_content_slide(prs, "재무 요약 (최근 3개년)", "FINANCIALS", find_section(sections, "financial"), args.strict)
    chart_path = os.path.join(os.path.dirname(in_path) or ".", "charts", f"{stock}_price.png")
    render_price_slide(prs, find_section(sections, "price"), args.strict, chart_path)
    render_content_slide(prs, "뉴스 · 심리", "NEWS & SENTIMENT", find_section(sections, "news"), args.strict)
    render_content_slide(prs, "리스크", "RISK", find_section(sections, "risk"), args.strict)
    render_summary_slide(prs, find_section(sections, "summary"), args.strict)
    render_sources_slide(prs, md)

    prs.save(out_path)
    print(f"[완료] {out_path} (슬라이드 {len(prs.slides)}장)")
    if warnings_log:
        print(f"\n[가드레일 경고 {len(warnings_log)}건]", file=sys.stderr)
        for w in warnings_log:
            print("  - " + w, file=sys.stderr)
        print("  ※ 출처 없는 수치/매매 단정 표현은 원본 .md에서 보완하세요. --strict 로 자동 제거 가능.",
              file=sys.stderr)


if __name__ == "__main__":
    main()
