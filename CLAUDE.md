# video-ui — 화면 (Django)

> **ui → api 스펙은 구글 스펙 시트 spec_sheet_lol이 기준** (https://docs.google.com/spreadsheets/d/1ktzJNw1eFwdPfRUiwNkzmhVgz8ZyxqiYMk721m9E6C8). 스펙에 없는 호출이 필요하면 먼저 사용자에게 확인한다.

## 스킬 먼저 (esports-dev 플러그인)
아래 작업은 코드를 보거나 명령을 치기 전에 해당 스킬을 먼저 부른다. 이 문서의 구조만 보고 바로 하면 스킬에 적힌 순서와 같이 고칠 곳(스펙 시트, api)을 빠뜨린다.
- 화면에 새 데이터를 보이려고 api 호출을 추가·변경 (`web/api_client.py`) → `esports-dev:add-endpoint`
- 로컬 서버 띄우기·끄기·로그 → `esports-dev:local-up`

## 이 레포의 역할
간단한 웹 화면. 자체 DB 없이 api 를 HTTP로 호출해 렌더링한다 (`API_URL`, 기본 `http://api:8000`).
Django 템플릿 위주, 자바스크립트는 최소로.

## 화면
- 영상 상세 `?tab=shorts`는 "추천 장면" 탭: 추천 장면 목록과 원본 구간 재생만. 숏폼 만들기는 12-01 다시 살려 탭을 따로 뺐다: `?tab=make` "숏폼 만들기"(`_make_context`, 추천 장면이 있는 장르). 화면은 시안 B "3단 작업대"(Claude 디자인 캔버스 "숏폼 만들기 화면 시안"): 왼쪽 1. 장면 고르기(카드 체크, 누르면 가운데에서 그 구간 재생, 합계·3분 기준), 가운데 2. 세로 미리보기(`.mk-phone`, 장르별 화면 구성을 render.py 비율 그대로: LoL 가운데 잘라 y=25%, 드라마 원본 전체 y=34%, 위 제목 2줄 `_short_head` + 입력한 제목이 바로 바뀜, "고른 장면 이어서 보기") + 제목·만들기, 오른쪽 3. 만든 숏폼 목록. 추천 장면 체크(기본 1위만) + 제목 → 15번 `{segments, title, event_ids}`(`game_action` action=short, `_short_segments`), LoL 은 아래 접힌 칸 조건으로 만들기(킬한 선수·종류·팀·태그, 요청 글 `q` → 18번, 리플레이 붙이기, 조건이 있으면 펼침), 드라마는 같은 자리에 인물로 만들기(`_people_context`, 23번 얼굴마다 `scenes`: 인물을 고르면(`?who=`, 기본 가장 오래 나온 인물, 배우를 못 맞춘 얼굴은 빠짐) 그 사람이 나온 구간 목록 → 체크·미리보기 → 15번 `{segments, title}`, 제목 기본 "<이름> 장면 모음", 등장인물 분석 전이면 칸 숨김), 아래 만든 숏폼(16번). 렌더는 analyzer 가 뒤에서 하고, 페이지는 새로고침하지 않는다: 렌더 중인 카드만 화면이 3초마다 `/shorts/<id>/status/`(ui JSON, `short_status` → 17번)로 물어 그 카드만 바꾼다 (12-01). 카드마다 지우기 버튼(확인 후 `/shorts/<id>/remove/` → 25번, 그 카드만 뺌). 자막은 두 장르 다 없다 (드라마 대사 자막은 12-01 넣었다가 뺐다). 만든 숏폼 카드에 BGM 표시는 없다 (12-01 BGM 뺌). 아래 `?tab=shorts` 설명의 하이라이트 만들기·조건 부분은 옛 기록
- 화면 디자인은 Claude 디자인 시안 "VOD 하이라이트 스튜디오 시안"(내 영상 · 영상 올리기 · 분석 진행 · 장면 고르기 · 만든 하이라이트)을 따른다.
- `/` 내 영상: 썸네일 카드 (`GET /games` + 영상마다 `GET /games/{id}`, 받아쓰기가 끝났으면 `/lines`, 16번 숏폼 수): 썸네일(원본 영상 `#t=`), LoL 중계 배지, 길이, 경기 제목, 상태·검수 줄 수·만든 하이라이트 수·해설 언어, 분석 중이면 진행 막대, 다음에 할 일 한 줄. 분석 중이면 10초마다 새로고침. 목록에 진행 정보가 없어 영상마다 따로 부른다 (영상이 많아지면 `GET /games`에 요약 필드를 넣는 스펙 변경이 필요)
- `/videos/new/` 영상 올리기 (`GET /sources`, `GET /genres`, `POST /games`): 위에 장르 탭(`?genre=`, 기본 드라마). 탭마다 받는 정보가 다르다(`GENRE_FORMS`: LoL 경기·세트, 드라마 작품(TMDB)·회차, 예능 없음). 폼에는 고른 탭의 칸만 있어 다른 장르 정보가 같이 가지 않는다. 공통은 영상·제목(언어는 한국어 고정). 분석 단계는 접힌 칸, 고를 수 있는 단계·기본 체크는 api 장르 정의(runnable·default)
- 상단바: "하이라이트 스튜디오", 주 메뉴 내 영상 / 만든 하이라이트 / 스킬 평가 (지금 위치 굵게), 내 영상·만든 하이라이트에서는 오른쪽에 "영상 올리기"
- `/intro/` 타이틀 화면 (포트폴리오 첫 쪽 캡처용, 상단바 없음): 큰 두 줄 제목 "하이라이트 스튜디오" · 짧은 회색 선 · 굵은 부제, 4단계 흐름, 영상 올리기·내 영상 버튼, 오른쪽에 가장 최근 분석을 마친 영상의 추천 장면 1~3위 (`views._intro_game`, 14번). api 가 안 되면 글만
- `/videos/<id>/` 영상 상세 (`GET /games/{id}`. ui 주소는 12-01 `/games/` → `/videos/`로 바꿈, 예전 주소는 307 로 넘겨 POST 도 그대로 감. api 주소는 그대로): "← 내 영상", 배지 + 경기 제목, 해설·길이·영상 링크 한 줄, 오른쪽에 밑줄 탭. 탭은 장르를 따른다(`GAME_TABS`: 탭마다 있어야 하는 단계가 2번 단계 목록에 있을 때만, 첫 탭이 기본): LoL 추천 장면 / 숏폼 만들기 / 컷 검수 / 대사 검수 / 원본 JSON, 드라마 추천 장면(highlights 단계, 14번 같은 모양: 경기 시간 대신 나온 인물 `_people`, 고른 이유 칸에 나온 인물) / 숏폼 만들기 / 등장인물(23·24번, `_characters.html`, 사람마다 접힌 "장면별 얼굴 N장 보기": 장면마다 그 사람으로 묶인 얼굴 썸네일 + 시각, 얼굴 연결이 맞는지 확인용, 예전 `/videos/<id>/characters/` 주소는 이 탭으로) / 컷 검수 / 대사 검수 / 원본 JSON. 원본 JSON 탭의 단계도 장르 단계만. 매치 띠(레드 왼쪽 · 블루 오른쪽) + 포지션별 선수 5칸, 분석 단계 한 줄(실패한 단계는 빨강 "실패", 마우스를 올리면 이유. 분석 다시 실행은 접힌 칸). 단계 결과가 아직 없으면(404) 오류 대신 안내
  - 분석 중이면 탭 대신 분석 진행 화면: 단계 목록(완료·진행 중·대기, 단계 설명 `STAGE_NOTES`)·경과 시간, 옆에 "분석이 끝나면" 안내, 10초마다 새로고침, 분석 중지 (`/cancel`)
  - 분석 다시 실행 (`/analyze`). 번역(조건 A/B/C)은 뺐다
  - `?tab=lines` 대사 검수 (`/lines`): 영상 시간, 게임 시간, 킬, 받아쓴 원문(ASR 한국어). 드라마의 한국어가 아닌 대사는 아래에 "화면 자막"(api `subtitle`, analyzer subtitles 단계)이 붙는다. `only=unreviewed|edited`
    - 대사 검수 (`/lines/{line_id}/review`): O/X 버튼(검수 여부), "고치기"로 문장 수정, 고친 대사는 ASR 원문과 글자 단위 비교(`<del>`/`<ins>`)
  - `?tab=cuts` 컷 검수 (LoL · 드라마 둘 다, segments 단계가 있으면. 5번 `/analysis`(analyzer.json)의 header.transitions 를 `_cut_source`가 전환과 장면으로 바꿈: 장면은 전환마다 붙은 원래 앞뒤 구간 before·after(사람이 고친 컷이 반영된 analyzer.json 컷은 안 씀, 옛 파일만 컷으로 시각 맞춤) + 2번 `video_url` + 19번 검수). 화면은 플레이어 + 타임라인 + 오른쪽 "선택한 전환" 칸 하나 (12-01 전환 목록·앞뒤 프레임 줄은 뺐다: 타임라인과 영상으로 본다). 선택은 타임라인의 전환 클릭 또는 ←/→, 칸에 번호·시각·원래 종류·검은 화면·다음 장면(전환 번호 `transition_in`으로 찾음)·고침 표시. **보기 모드(기본)와 수정 모드**: 위 "수정 모드 켜기" 버튼 또는 키 q(두 모드 다, 브라우저 localStorage `cuts-edit`에 기억), 보기 모드는 재생·이동만 하고 `.edit-only`(검수·수정 버튼, 키 안내, 반영 버튼, 추가 전환 지우기)를 숨기며 키 1·2·0·m·k·x·a·d 도 안 받는다. 수정 모드: 통과·불통(버튼 또는 키 1·2·0, `cut_review` 뷰가 fetch 로 20번), 재생 위치로 옮기기(m, `,` `.` 한 프레임으로 맞춘 뒤)·종류 바꾸기(k)·전환 아님(x)·되돌리기(20번 `fix`), 재생 위치에 전환 추가(a, `cut_add` → 21번)·지우기(`cut_added_remove` → 22번). 지우기 키 d(Delete·Backspace 도): 재생 위치 0.5초 안에 추가한 전환이 있으면 그것을 22번으로, 없으면 선택한 원래 전환을 "전환 아님"으로(x 는 켜고 끄기, d 는 지우기만). 거르기(전체·미검수·불통·고친 것)는 ←/→로 옮겨 갈 전환만 고르고 안 맞는 전환은 타임라인에서 흐리게(선택한 것은 그대로). 고친 전환은 타임라인에 노란 테두리 + 원래 자리 점선, 지운 것은 흐리게, 추가한 것은 노랑, 재생 위치·선택은 빨강, 컷·디졸브(파랑)·와이프(노랑). "숏폼에 반영"(`cut_apply`, 9번, api 가 수정본 cut_fixes 를 analyzer 에 넘김)은 장르마다 다시 돌리는 단계가 다르다(`APPLY_STAGES`): LoL `context`·`shorts`(구간 → 숏폼 후보), 드라마 `vlm`·`highlights`(고친 컷으로 장면을 다시 나누고 바뀐 컷만 화면 설명을 다시 묻고 추천 장면 경계를 맞춤, LLM 다시 부름). 타임라인은 장면 종류 색·전환 표시·재생 위치(⌘/Ctrl+휠 확대), ←/→ 컷 이동(컷 2초 앞, 자동 재생 안 함)·스페이스·Enter 컷 앞뒤 재생·s 배속·, . 한 프레임. 뷰 `views/cuts.py`(`_cuts_context`), 템플릿 `_cuts.html`, 타임라인·재생·키·선택 칸·모드·저장은 `web/static/web/cuts.js`. 링크·버튼에 포커스가 있으면 단축키를 건너뛴다
  - `?tab=shorts` 하이라이트: 왼쪽 원본 영상(장면을 누르면 그 구간만 재생, 렌더 안 함)·전체 길이 위 체크한 구간 막대·고른 이유(이유·경고·이벤트), 오른쪽 길이(1·3·5분, 합계와 비교 문구만, 자르지 않음)·추천 장면 체크 목록(순위순, 기본 전부 체크)·"하이라이트 만들기" → 체크한 장면 `clip` 을 영상 시간순으로 15번 `{segments, title, event_ids}`. 아래 접힌 칸에 조건으로 만들기(킬한 선수·종류·팀·태그로 이벤트 클립을 골라 이어 붙임, 리플레이 붙이기 선택, 요청 칸 `q`: 18번 `POST /shorts/query`로 LLM 이 비어 있는 선택칸을 채우고 제목 제안, 직접 고른 값이 먼저. 거르기는 ui 가 14번 전체 목록에서). 15번 결과물은 지금 api 기준 세로 숏폼(위 제목 + 가운데 1180x1080 + 설명 자막, BGM 이 있으면 카드에 곡 이름)이다. 맨 아래 이 영상으로 만든 하이라이트 목록(`/games/{id}/shorts`)과 영상 재생. 렌더 중인 숏폼은 `/shorts/{id}`로 갱신하고 3초마다 새로고침
  - `?tab=json` 분석 결과 원본 analyzer.json 통째로 (`/analysis`)
- `/skills/` 스킬 선택 평가. 탭 `?tab=` results(결과: 정확도·스킬별 재현율 막대와 비교 결과 표시선·틀린 요청) / run(평가 실행·실행 허용) / cases(테스트 요청 추가) / improve(개선 기록). 탭을 바꿔도 batch·compare·skill 유지
  - 비교할 결과 고르기 (`?compare=`): 스킬별 표에 그 결과의 재현율과 차이(%p)
  - 평가 실행 (`POST /skills/evals/jobs`): 결과 이름은 후보(`EVAL_LABELS`: baseline, after-1~3, recheck)에서 고르고 실제 이름은 `<후보>-<모델>`. 진행 중이면 5초마다 새로고침, 중지 (`/cancel`). 실제 실행은 맥의 `../dev-workflow/evals/worker.py` (`dev.sh up` 때 같이 켜짐). 실행기 연결 상태와 "평가 실행 허용" 켜기·끄기(`POST /skills/evals/runner`, 기본 꺼짐)
  - 테스트 요청 추가 (`POST /skills/cases`): "골라야 하는 스킬"이 시험하는 스킬과 다르면 쓰면 안 되는 요청으로 들어간다
  - 평가 범위: 전체 요청 / 지금 보는 결과에서 틀린 요청만 (`case_ids`)
  - 설명 개선 시도 (`GET /skills/improves`): 시도별 원인 종류·가설·새 설명·채택/기각/무효, 고쳐진·깨진 요청
  - 틀린 요청 표의 "실제로 한 일"에 스킬 대신 고른 첫 도구와 그 입력(Bash 명령, Read 파일 경로)을 보여 준다
  - 틀린 요청마다 "고칠 방법" (`GET /skills/fixes`): 진단(CLAUDE.md 안내 유무, 다른 레포, 다시 재기 결과)과 수정안 버튼(CLAUDE.md 한 줄 적용·커밋, 설명 수정안 받기·평가). 버튼은 `kind`가 붙은 평가 실행 요청이 된다
  - 틀린 요청 표에서 정답 고치기·빼기 (`POST /skills/cases/{id}`): 이미 돈 결과도 새 정답으로 다시 판정. 파일(`evals/cases`) 반영은 실행기가 한다 ("파일 반영 대기")
- 할 것: 케이스셋 검수 화면 (`/cases`)

## 구조
- api 호출은 `web/api_client.py`에만
- 테스트 `tests/` (템플릿 문법·필터, api 없이 돈다). CI: `.github/workflows/ci.yml` (푸시·PR 마다 `check` + 테스트)
- `web/views/`: 화면마다 모듈 — `common`(오류·단계·장르 이름표) · `videos`(목록·올리기·상세·분석 실행·시작/타이틀 화면) · `lines` · `cuts` · `shorts`(추천 장면·숏폼 만들기) · `characters` · `skills`. `__init__.py`가 urls.py 에 내보낸다
- 템플릿 `web/templates/web/` (`games.html`, `game_new.html`, `game.html` + 탭마다 `_shorts.html` · `_make.html` · `_characters.html` · `_cuts.html` · `_lines.html`, `skills.html`), 공통 필터 `web/templatetags/fmt.py` (`tc` 초 → mm:ss, `dur` 초 → 0:28, `get`, `pct` 비율 → %, `num` 천 단위 쉼표)
- 색·글꼴 토큰은 `web/static/web/app.css` 맨 위. 흰 바탕(시안): 강조는 검정 하나(선택·진행·주요 버튼, 변수 이름은 예전 그대로 `--gold`), 회색 `--pencil` 보조, 빨강·파랑은 진영과 문제 표시에만, 완료는 초록. 글꼴 Noto Sans KR, 시간·숫자 IBM Plex Mono
- 진영 순서는 레드(왼쪽) · 블루(오른쪽): 매치 띠, 포지션별 선수, 킬 수 모두 같은 순서

```
cd ../video-api && docker compose up --build   # ui 도 api compose 의 ui 서비스로 같이 뜬다 → http://localhost:8000
```
- ui 만 따로 띄울 때: `docker run --rm --network esports_default -p 8080:8080 -v "$PWD":/app video-ui` (api compose 네트워크에서 http://api:8000 호출)

## 규칙 요약
- 데이터는 api 에서만 읽는다. ui 에 목업 JSON 을 두지 않는다
- api 호출은 GET/POST만, 시간은 초(float)
- 주소는 환경변수, 패키지는 `requirements.txt`에 `==` 고정 후 이미지 재빌드

## 커밋 규칙
- 메시지는 `종류/내용` 한 줄 (`feat/` `refactor/` `fix/` `docs/` `chore/`)
- 작성자는 사용자 본인만. Claude 를 `Co-Authored-By` 등 공동 작성자로 넣지 않는다
