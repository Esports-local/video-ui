# esports-ui

LoL 중계 분석 → 숏폼 프로젝트의 **화면 (Django 템플릿)**. 자체 DB 없이 esports-api 를 HTTP 로 불러 보여 주고, 사람이 검수(대사·장면 전환)하고 숏폼을 만드는 곳이다.

**하지 않는 일**: 데이터 저장은 esports-api, 분석·렌더는 esports-analyzer. ui 는 api 만 부른다 (analyzer 는 영상 재생 주소로만 브라우저가 직접 닿는다).

## 세 레포
| 레포 | 역할 | 포트 |
|---|---|---|
| [esports-analyzer](https://github.com/Esports-local/esports-analyzer) | 분석 파이프라인 (영상 → 경기 데이터 → 숏폼 렌더), FastAPI | :8001 |
| [esports-api](https://github.com/Esports-local/esports-api) | 저장 · 검수 · 숏폼 요청, ui 에 데이터 제공 | :8002 |
| **esports-ui** (여기) | 화면 (Django 템플릿, DB 없음) | :8000 |

## 기준 문서
- 전체 계획·결정: [esports-analyzer/docs/PLAN.md](https://github.com/Esports-local/esports-analyzer/blob/main/docs/PLAN.md)
- 부르는 api 스펙: 구글 스펙 시트 `spec_sheet_lol` (링크는 PLAN.md 6장). 스펙에 없는 호출이 필요하면 먼저 확인
- 화면별 상세 동작·작업 규칙: [`CLAUDE.md`](CLAUDE.md)

## 화면
| 주소 | 내용 |
|---|---|
| `/` | 세트 카드 (진영, 분석 단계, 검수 진행률, 다음에 할 일) |
| `/games/new/` | 영상 추가: 원본 영상(1920x1080)을 골라 경기·세트를 지정하고 분석 시작 |
| `/games/<id>/` | 세트 화면: 경기 정보, 분석 단계·다시 실행·중지. 탭 아래 |
| `?tab=lines` | 대사 검수: 받아쓴 해설 O/X, 문장 고치기 |
| `?tab=cuts` | 컷: 원본 영상 + 타임라인 + 전환별 앞뒤 프레임, 전환마다 통과·불통, 컷 고치기(위치·종류·전환 아님·추가) → "숏폼에 반영" |
| `?tab=shorts` | 숏폼: 추천 장면 · 조건으로 고른 이벤트 클립(요청 글 해석은 LLM) → 세로 숏폼 만들기·재생 |
| `?tab=json` | 분석 단계 결과 원본 |
| `/skills/` | Claude Code 스킬(`esports-dev`) 선택 평가 (경기와 무관, 실행은 dev-workflow 실행기) |

스크린샷: `docs/images/` (2026-11-20, 번역 기능을 빼기 전).

## 구조
| 파일 | 내용 |
|---|---|
| `web/api_client.py` | api 호출은 여기에만 (함수마다 docstring 에 `GET /경로`) |
| `web/views.py` | 운영 화면 뷰 |
| `web/templates/web/` | 템플릿 (`game.html` 세트 화면, `_cuts.html` 컷 탭 …) |
| `web/static/web/` | `app.css`, 컷 탭 재생·타임라인·단축키 `cuts.js` |

목업 JSON 을 두지 않는다. 자바스크립트는 최소로.

## 실행
esports-api 의 compose 에 `ui` 서비스로 들어 있다:
```
cd ../esports-api && docker compose up --build      # → http://localhost:8000
docker compose exec ui python manage.py test
```
api 주소는 `API_URL` (기본 `http://api:8000`). 컷 탭에서 프레임을 뜨려면 analyzer 의 `VIDEO_ALLOW_ORIGIN`(기본 `http://localhost:8000`)이 이 화면 주소와 같아야 한다.
