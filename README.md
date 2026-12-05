# video-ui

LoL 중계와 드라마에서 볼 장면을 골라 숏폼을 만드는 프로젝트의 **화면 (Django 템플릿)**. 자체 DB 없이 video-api 를 HTTP 로 불러 보여 주고, 사람이 검수(대사·장면 전환)하고 숏폼을 만드는 곳이다.

**하지 않는 일**: 데이터 저장은 video-api, 분석·렌더는 video-analyzer. ui 는 api 만 부른다 (analyzer 는 영상 재생 주소로만 브라우저가 직접 닿는다).

## 세 레포
| 레포 | 역할 | 포트 |
|---|---|---|
| [video-analyzer](https://github.com/Video-local/video-analyzer) | 분석 파이프라인 (영상 → 경기 데이터 → 숏폼 렌더), FastAPI | :8001 |
| [video-api](https://github.com/Video-local/video-api) | 저장 · 검수 · 숏폼 요청, ui 에 데이터 제공 | :8002 |
| **video-ui** (여기) | 화면 (Django 템플릿, DB 없음) | :8000 |

## 기준 문서
- 부르는 api 스펙: 구글 스펙 시트 `spec_sheet_lol` ([링크](https://docs.google.com/spreadsheets/d/1ktzJNw1eFwdPfRUiwNkzmhVgz8ZyxqiYMk721m9E6C8)). 스펙에 없는 호출이 필요하면 먼저 확인
- 화면별 상세 동작·작업 규칙: [`CLAUDE.md`](CLAUDE.md)

## 화면
| 주소 | 내용 |
|---|---|
| `/` | 첫 화면 |
| `/videos/` | 내 영상: 썸네일 카드, 분석 상태, 다음에 할 일 |
| `/videos/new/` | 영상 올리기: 장르(LoL · 드라마)를 고르고 분석 시작 |
| `/videos/<id>/` | 영상 상세: 작품·경기 정보, 분석 단계·다시 실행·중지. 탭 아래 |
| `?tab=shorts` | 추천 장면: 목록과 원본 구간 재생 |
| `?tab=make` | 숏폼 만들기: 장면 고르기, 세로 미리보기, 만든 숏폼. **장면 검색**(문장으로 찾아 고르기, 두 장르), LoL 은 조건으로, 드라마는 인물로도 고름 |
| `?tab=characters` | 등장인물 (드라마): 얼굴과 배우 맞추기, 장면별 얼굴 |
| `?tab=review` | 검수 (컷 + 대사): 컷을 고르면 그 구간만 재생하고 컷과 그 컷 대사만 통과·불통 · 문장 고치기 · 드라마 말한 사람. 디졸브는 컷을 나누지 않음. 드라마는 그 컷의 목소리 묶음마다 누구인지 고르기 · 위에 이름 붙은 비율 |
| `?tab=json` | 분석 단계 결과 원본 |
| `/skills/` | Claude Code 스킬(`esports-dev`) 선택 평가 (경기와 무관, 실행은 dev-workflow 실행기) |

## 구조
| 파일 | 내용 |
|---|---|
| `web/api_client.py` | api 호출은 여기에만 (함수마다 docstring 에 `GET /경로`) |
| `web/views/` | 화면 뷰 (영상 · 숏폼 · 컷 · 스킬 …) |
| `web/templates/web/` | 템플릿 (`game.html` 영상 상세, `_review.html` 검수 탭 …) |
| `web/static/web/` | `app.css`, 컷 탭 재생·타임라인·단축키 `cuts.js` |

목업 JSON 을 두지 않는다. 자바스크립트는 최소로.

## 실행
video-api 의 compose 에 `ui` 서비스로 들어 있다:
```
cd ../video-api && docker compose up --build      # → http://localhost:8000
docker compose exec ui python manage.py test
```
api 주소는 `API_URL` (기본 `http://api:8000`). 컷 탭에서 프레임을 뜨려면 analyzer 의 `VIDEO_ALLOW_ORIGIN`(기본 `http://localhost:8000`)이 이 화면 주소와 같아야 한다.
