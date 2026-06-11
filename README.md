# my-stock-team

국내(코스피/코스닥) 주식 리서치 팀을 묶은 **Claude Code 플러그인**입니다.
개인투자자 단기·기술적/수급 중심 관점으로, 종목명을 입력하면 분석→검증→리포트(PPTX/PDF)까지 수행합니다.

## 구성

| 종류 | 이름 | 역할 |
|---|---|---|
| 커맨드 | `/my-stock-team:research [종목명]` | 전체 흐름 실행(병렬 분석→리스크 종합→리포트→검증→내보내기) |
| 에이전트 | `market-technical-analyst` | 차트·수급 (FinanceDataReader) |
| 에이전트 | `fundamental-analyst` | 재무·공시 (DART OpenAPI) |
| 에이전트 | `news-sentiment-analyst` | 뉴스·시장심리 (웹서치) |
| 에이전트 | `risk-manager-synthesizer` | 리스크 종합·유동성 (pykrx) |
| 에이전트 | `report-verifier` | 완성 리포트 품질 검증(QA, 읽기 전용) |
| 스킬 | `report-pptx` | 리포트 `.md` → PPTX/PDF + 가격/추세 차트 |

## 설치

```
/plugin marketplace add <이 저장소 경로 또는 URL>
/plugin install my-stock-team
```

## 사전 준비 (각자 환경에서)

1. **Python 의존성**
   ```
   python -m pip install python-pptx reportlab matplotlib finance-datareader opendartreader python-dotenv pykrx
   ```
2. **DART API 키** — 재무 분석(`fundamental-analyst`)에 필요합니다.
   프로젝트 루트에 `.env`를 만들고 본인 키를 넣으세요. **키는 플러그인에 포함돼 있지 않습니다.**
   ```
   DART_KEY=발급받은_본인_키
   ```
   DART 키는 https://opendart.fss.or.kr 에서 무료 발급합니다.
3. 한글 폰트 `맑은 고딕`(Windows 기본). 다른 OS는 스크립트의 폰트 경로를 조정하세요.

## 사용 예

```
/my-stock-team:research 삼성전자
```
→ `reports/삼성전자.md` 생성 → 검증 통과 시 `reports/삼성전자.pptx` / `.pdf` 내보내기.

## 가드레일 (모든 산출물 공통)
- 모든 수치에 `(출처: 데이터명, 연도/날짜)` — 출처 없는 수치 금지
- 데이터 못 구하면 "확인 불가", 출처 없는 뉴스는 "미확인"
- 매수/매도/목표가 등 투자 행동 단정 금지 — 판단 근거까지만
- 리포트 첫머리 "무료 공개 데이터 기반 학습용", 끝에 출처 목록
- **학습용 도구입니다. 투자 판단은 사람의 몫입니다.**
