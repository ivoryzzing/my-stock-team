#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
가격/추세 차트 생성 : FinanceDataReader로 가격·거래량을 받아 PNG 차트를 만듭니다.
- 상단: 종가 + 20·60일 이동평균선 (KB 옐로우 악센트)
- 하단: 거래량 막대
- 한글 폰트 '맑은 고딕' 고정, 차분한 금융 리포트 톤

사용법:
    python make_chart.py 삼성전자 --date 2026-06-11
    python make_chart.py SK하이닉스 --code 000660 --months 6
출력: reports/charts/{종목명}_price.png  (build_pptx/build_pdf 가 자동으로 가격 슬라이드에 삽입)
"""
import os
import sys
import argparse
import datetime

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
import FinanceDataReader as fdr

# 한글 폰트 고정
plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False

KB_YELLOW = "#FFBC00"
DARK = "#333333"
GRAY = "#9A9A9A"
GRID = "#E6E6E6"

# 자주 쓰는 종목 코드 매핑
CODE_MAP = {
    "삼성전자": "005930",
    "SK하이닉스": "000660",
    "sk하이닉스": "000660",
}


def resolve_code(name, code):
    if code:
        return code
    if name in CODE_MAP:
        return CODE_MAP[name]
    # 이름이 6자리 숫자면 그대로 코드로 사용
    if name.isdigit() and len(name) == 6:
        return name
    raise SystemExit(f"[오류] '{name}'의 종목코드를 알 수 없습니다. --code 로 6자리 코드를 지정하세요.")


def won(x, _):
    return f"{int(x):,}"


def main():
    ap = argparse.ArgumentParser(description="가격/추세 차트 PNG 생성")
    ap.add_argument("name", help="종목명")
    ap.add_argument("--code", default=None, help="6자리 종목코드(미지정 시 매핑 사용)")
    ap.add_argument("--months", type=int, default=6, help="표시 기간(개월), 기본 6")
    ap.add_argument("--date", default=None, help="기준일(끝일) YYYY-MM-DD, 기본 오늘")
    ap.add_argument("--out", default=None, help="출력 PNG 경로")
    args = ap.parse_args()

    code = resolve_code(args.name, args.code)
    end = datetime.date.fromisoformat(args.date) if args.date else datetime.date.today()
    # 60일선 워밍업 위해 표시기간 + 약 4개월 더 받음
    start = end - datetime.timedelta(days=args.months * 31 + 130)

    df = fdr.DataReader(code, start.isoformat(), end.isoformat())
    if df is None or df.empty:
        raise SystemExit(f"[오류] 데이터를 가져오지 못했습니다: {args.name}({code})")

    df["SMA20"] = df["Close"].rolling(20).mean()
    df["SMA60"] = df["Close"].rolling(60).mean()
    # 표시 구간만 자르기
    disp_start = end - datetime.timedelta(days=args.months * 31)
    view = df[df.index >= str(disp_start)]
    last_date = view.index[-1].strftime("%Y-%m-%d")

    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(7.6, 4.4), sharex=True,
        gridspec_kw={"height_ratios": [3, 1], "hspace": 0.08}, dpi=150,
    )

    # 가격 + 이동평균
    ax1.plot(view.index, view["Close"], color=DARK, linewidth=1.8, label="종가")
    ax1.plot(view.index, view["SMA20"], color=KB_YELLOW, linewidth=1.6, label="20일선")
    ax1.plot(view.index, view["SMA60"], color=GRAY, linewidth=1.4, linestyle="--", label="60일선")
    ax1.yaxis.set_major_formatter(FuncFormatter(won))
    ax1.legend(loc="upper left", fontsize=8, frameon=False, ncol=3)
    ax1.grid(True, color=GRID, linewidth=0.7)
    ax1.set_axisbelow(True)
    for s in ("top", "right"):
        ax1.spines[s].set_visible(False)
    ax1.tick_params(labelsize=8, colors=DARK)
    # 마지막 종가 강조
    last_close = view["Close"].iloc[-1]
    ax1.scatter([view.index[-1]], [last_close], color=KB_YELLOW, zorder=5, s=28,
                edgecolor=DARK, linewidth=0.6)
    ax1.annotate(f"{int(last_close):,}원", (view.index[-1], last_close),
                 textcoords="offset points", xytext=(-8, 8), fontsize=8.5,
                 color=DARK, ha="right", fontweight="bold")
    ax1.set_title(f"{args.name} ({code}) 가격 · 추세", fontsize=12, color=DARK,
                  fontweight="bold", loc="left", pad=8)

    # 거래량
    ax2.bar(view.index, view["Volume"], color=KB_YELLOW, alpha=0.55, width=1.0)
    ax2.yaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x/1e6:.0f}M"))
    ax2.grid(True, color=GRID, linewidth=0.7)
    ax2.set_axisbelow(True)
    for s in ("top", "right"):
        ax2.spines[s].set_visible(False)
    ax2.tick_params(labelsize=8, colors=DARK)
    ax2.set_ylabel("거래량", fontsize=8, color=GRAY)

    fig.text(0.99, 0.01, f"출처: FinanceDataReader, 기준일 {last_date} (일별·지연)",
             ha="right", fontsize=7, color=GRAY)
    fig.tight_layout(rect=(0, 0.02, 1, 1))

    out = args.out or os.path.join("reports", "charts", f"{args.name}_price.png")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    fig.savefig(out, dpi=150, facecolor="white")
    print(f"[완료] {out}  (기준일 {last_date}, 현재가 {int(last_close):,}원)")


if __name__ == "__main__":
    main()
