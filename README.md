# esports-ui

LoL 중계 분석 → 숏폼의 화면 (Django 템플릿). [esports-api](https://github.com/Esports-local/esports-api)를 호출해서 보여 준다.

- 계획·결정 사항: [esports-analyzer/docs/PLAN.md](https://github.com/Esports-local/esports-analyzer/blob/main/docs/PLAN.md)
- 함께 쓰는 레포: [esports-api](https://github.com/Esports-local/esports-api) (데이터) · [esports-analyzer](https://github.com/Esports-local/esports-analyzer) (분석)

## 화면

어두운 관전 화면 톤이다. 강조색은 금색 하나(선택·진행·주요 버튼·시간)이고, 빨강·파랑은 진영(레드 왼쪽 · 블루 오른쪽)과 문제 표시에만 쓴다.

**시작 화면** (`/`): 세트마다 카드 하나. 진영, 해설 언어, 대회·세트·길이, 분석 단계, 검수 진행률·고친 대사 수, 다음에 할 일

![시작 화면](docs/images/home.png)

**세트 화면** (`/games/<id>/`): 레드·블루 매치 띠(가운데 대회·세트·해설·영상 링크), 포지션별 선수, 분석 단계, 분석 다시 실행. 보기 탭은 대사 검수 / 컷 / 숏폼 / 원본 JSON

![세트 화면](docs/images/set.png)

**대사 검수** (`?tab=lines`): 받아쓴 해설(ASR 한국어)과 그 시점 게임 시간·킬. O/X 로 검수하고 "고치기"로 문장을 바로잡으면 ASR 원문과 글자 단위로 비교해 보여 준다

**컷** (`?tab=cuts`): analyzer 가 찾은 장면 전환이 맞는지 원본 영상으로 확인하고, 전환마다 통과·불통을 저장한다 (키 1 통과 · 2 불통 · 0 지우기, 미검수·불통만 보기). 전환 종류는 컷·디졸브·와이프를 색으로 구분한다. 화면 구성은 sevenmin_review 스튜디오를 따랐다
- 원본 영상 플레이어 (api 의 `video_url`, analyzer 가 Range 요청으로 내준다)
- 타임라인: 장면 종류(경기·리플레이·경기 후·카운트다운·밴픽·쉬는 시간)별 색, 전환 위치, 재생 위치. 클릭하면 그 시각으로, ⌘/Ctrl+휠로 확대
- 전환 목록: 전환마다 앞뒤 프레임(브라우저가 숨은 video 로 떠서 canvas 에 그림), 전환 종류(cut · wipe · dissolve), 앞뒤 장면 종류, 경기 시각
- 키: ←/→ 이전·다음 컷(컷 2초 앞, 자동 재생 안 함) · 스페이스 재생 · Enter 컷 앞뒤 2초 재생 · s 배속(1·2·4·8×) · , . 한 프레임

**숏폼** (`?tab=shorts`): 추천 장면(해설로 묶은 장면 중 킬·오브젝트가 있는 것)과 조건으로 고른 이벤트 클립(예: 한 선수 킬 모음, 리플레이 붙이기 선택)을 세로 숏폼으로 만든다. 원본 영상으로 구간만 미리 볼 수 있다. 추천 장면 순위·제목·자를 위치와 요청 글("룰러 킬 모음") 해석은 LLM(analyzer Gemini), 결과는 코드가 검사한다. 720x1280 에 위 제목 2줄, 가운데 중계 화면(점수판·KDA 표 보임), 설명 자막, BGM(곡이 있을 때). 같은 장면으로 다시 만들면 렌더하지 않고 기존 숏폼을 보여 준다

**스킬 선택 평가** (`/skills/`): Claude Code 스킬(`esports-dev`)을 써야 할 때 제대로 부르는지. 탭 결과(정확도, 스킬별 재현율 막대와 비교 결과 표시선, 틀린 요청과 정답 고치기) / 평가 실행 / 테스트 요청 / 개선 기록

![스킬 선택 평가](docs/images/skills.png)

**영상 추가** (`/games/new/`): vod 폴더에서 1920x1080 영상을 골라 경기·세트·언어를 지정하고 분석 시작. 고를 수 없는 영상은 이유를 배지로 보여 준다

![영상 추가](docs/images/game_new.png)

스크린샷은 번역 기능을 빼기 전(2026-11-20)에 찍은 것이라 일부 문구가 다르다.

| 주소 | 내용 |
|---|---|
| `/` | 세트 카드 (진영, 해설 언어, 분석 단계, 검수 진행률, 다음에 할 일). 분석 중이면 10초마다 새로고침 |
| `/games/new/` | 영상 추가: vod 폴더에서 1920x1080 영상을 골라 경기·세트·언어를 지정하고 분석 시작 |
| `/games/<id>/` | 세트 화면: 경기 정보, 단계 상태(분석 중이면 10초마다 새로고침·중지), 분석 다시 실행 |
| `/games/<id>/?tab=lines` | 대사 검수: 그 시점 게임 시간·킬. 대사 검수(O/X, 고치기·되돌리기, ASR 원문과 글자 단위 비교), 검수 진행률, 필터 `only=unreviewed\|edited` |
| `/games/<id>/?tab=cuts` | 컷: 원본 영상 + 장면 타임라인 + 전환별 앞뒤 프레임 + 통과·불통 검수 (컷·디졸브·와이프 구분) |
| `/games/<id>/?tab=shorts` | 숏폼: 추천 장면 · 조건으로 만들기(모음) → 세로 숏폼 만들기·재생 |
| `/games/<id>/?tab=json&stage=` | 분석 단계 결과 원본 |
| `/skills/` | Claude Code 스킬(`esports-dev`) 선택 평가. 탭 `?tab=` results(정확도, 스킬별 재현율·정밀도, `compare=`로 다른 결과와 비교, 틀린 요청 정답 고치기·빼기, 첫 도구 입력) / run(실행기 연결 상태, 평가 실행 허용, 평가 요청: 결과 이름·스킬·전체 또는 틀린 요청만·횟수·모델) / cases(테스트 요청 추가) / improve(설명 개선 시도). 평가는 맥에서 [dev-workflow](https://github.com/Esports-local/dev-workflow)의 실행기가 돌린다 (`dev.sh up` 때 같이 켜지고, 화면에서 실행을 허용해야 가져감) |

다음에 할 것: 케이스셋 검수 화면(`/cases`)

## 실행
esports-api 의 compose 에 `ui` 서비스로 들어 있어서 api·analyzer 와 같이 뜬다:
```
cd ../esports-api && docker compose up --build
```
브라우저에서 **http://localhost:8000** (api 는 :8002, analyzer 는 :8001).

ui 만 따로 띄우려면 (api compose 가 떠 있어야 함):
```
docker build -t esports-ui .
docker run --rm --network esports_default -p 8080:8080 -v "$PWD":/app esports-ui   # → http://localhost:8080
```
api 주소는 `API_URL` 환경변수 (기본 `http://api:8000`, compose 네트워크 안의 주소). 컷 탭에서 프레임을 뜨려면 analyzer 의 `VIDEO_ALLOW_ORIGIN`(기본 `http://localhost:8000`)이 이 화면 주소와 같아야 한다.
