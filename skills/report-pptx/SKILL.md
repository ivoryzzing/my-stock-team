---
name: report-pptx
description: >-
  reports/{종목명}.md 종목 리서치 리포트를 읽어 디자인된 PPTX/PDF(reports/{종목명}.pptx, .pdf)로 변환합니다.
  사용자가 "리포트를 PPTX/PDF로 만들어/내보내/변환해", "{종목명} 리포트 PPT", "발표자료로 만들어",
  "가격/추세 그래프 만들어" 등 종목 리서치 마크다운을 슬라이드 리포트로 만들고 싶을 때 사용합니다.
---

# report-pptx

`reports/{종목명}.md` 종목 리서치 리포트를 차분한 금융 리포트 톤의 PPTX/PDF로 변환합니다.
플러그인으로 설치된 경우 스크립트 경로는 `${CLAUDE_PLUGIN_ROOT}` 아래에 있습니다.

## 실행

```powershell
$env:PYTHONIOENCODING="utf-8"   # Windows 콘솔 한글 출력용

# 가격/추세 차트(PNG) — 가격 슬라이드에 자동 삽입됨 (선택)
python "${CLAUDE_PLUGIN_ROOT}/skills/report-pptx/make_chart.py" {종목명}

# PPTX
python "${CLAUDE_PLUGIN_ROOT}/skills/report-pptx/build_pptx.py" {종목명}

# PDF (PowerPoint/LibreOffice 불필요, reportlab으로 직접 렌더)
python "${CLAUDE_PLUGIN_ROOT}/skills/report-pptx/build_pdf.py" {종목명}
```

- 입력: `reports/{종목명}.md` → 출력: `reports/{종목명}.pptx` / `.pdf` (실행 위치 기준 상대경로)
- 경로 직접 지정도 가능: `... build_pptx.py reports/삼성전자.md`
- 옵션: `--out 경로` · `--date YYYY-MM-DD`(표지 작성일) · `--strict`(출처 없는 수치/표 자동 제거)

### 의존성 (최초 1회)
```
python -m pip install python-pptx reportlab matplotlib finance-datareader
```
한글 폰트 `맑은 고딕`(malgun.ttf)은 Windows 기본 포함입니다. (다른 OS는 동등 폰트 경로 조정 필요)

## 슬라이드 순서 (항상 고정)
1. 표지(종목명·작성일, 첫머리 "무료 공개 데이터 기반 학습용")
2. 종목 개요 · 3. 재무 요약(표) · 4. 가격/추세(표+차트) · 5. 뉴스·심리 · 6. 리스크 · 7. 한 줄 종합
8. **데이터 출처·기준일** (본문 `(출처: …)` 자동 수집)

## 디자인·가드레일 (코드 내장)
- 포인트색 **KB 옐로우 `#FFBC00`** + 그레이/화이트, 한글 폰트 **`맑은 고딕` 단일**(깨짐 방지)
- 표 행 넘침 시 `… 외 N행 생략`으로 축약(슬라이드 밖 잘림 방지)
- 출처 없는 수치/매매 단정 표현 감지 시 경고(`--strict`는 제거), 학습용 면책 자동 삽입

## 입력 `.md` 작성 팁
각 섹션 표는 GFM 파이프 표로 쓰고 바로 아래 `(출처: …, 기준일: YYYY-MM-DD)` 캡션을 둡니다.
헤딩 제목 키워드(개요/재무/가격·추세·차트/뉴스·심리/리스크/종합)로 슬라이드에 매핑됩니다.
