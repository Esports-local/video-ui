"""공통: 오류 화면, 단계·장르 이름표, 장르 정의 (api GET /genres)."""
from django.shortcuts import render

from .. import api_client as api


def _error(request, e):
    return render(request, "web/error.html", {"error": e.message}, status=e.status)


# ---------------------------------------------------------------- 영상 공통

GAME_STATUS_LABELS = {"pending": "분석 전", "running": "분석 중", "done": "분석 완료", "failed": "실패"}
STAGE_LABELS = {"header": "경기 정보", "preprocess": "전처리", "segments": "화면 종류", "roi_ocr": "화면 OCR",
                "asr": "받아쓰기", "timeline": "이벤트", "context": "바디", "shorts": "추천 장면",
                "characters": "등장인물", "subtitles": "자막 읽기", "voice": "목소리 묶기", "vlm": "장면 설명", "highlights": "추천 장면"}
ROLE_LABELS = {"top": "탑", "jungle": "정글", "mid": "미드", "bot": "원딜", "support": "서포터"}
# 영상 상세 탭: (탭, 이름, 있어야 하는 단계). 영상 장르의 단계 목록(api 장르 정의)에 그 단계가 있을 때만 보인다.
# LoL: 추천 장면 · 컷 검수 · 대사 검수 · 원본 JSON, 드라마: 추천 장면 · 등장인물 · 컷 검수 · 대사 검수 · 원본 JSON
# 추천 장면은 LoL shorts(킬·오브젝트 장면) · 드라마 highlights(LLM 이 대사로 고른 장면) 중 하나가 있으면 (같은 14번 응답 모양)
# 숏폼 만들기(12-01)는 추천 장면 탭과 따로: 장면 골라 세로 숏폼 렌더(15번) · LoL 조건으로 모음 · 만든 숏폼(16·17번)
# 컷 검수는 segments 가 있는 장르 모두 (12-01 드라마도). "숏폼에 반영"(context·shorts 다시 실행)은 LoL 만, 드라마는 검수·수정을 저장만 한다
GAME_TABS = [("shorts", "추천 장면", ("shorts", "highlights")), ("make", "숏폼 만들기", ("shorts", "highlights")), ("characters", "등장인물", "characters"), ("cuts", "컷 검수", "segments"),
             ("lines", "대사 검수", "asr"), ("json", "원본 JSON", None)]
# 분석 진행 화면에서 단계마다 붙이는 설명
STAGE_NOTES = {"header": "op.gg 에서 경기·선수 정보를 가져와요", "preprocess": "영상을 분석하기 좋게 다듬어요",
               "segments": "컷이 바뀌는 지점을 찾아 장면을 나눠요 (LoL 은 경기·리플레이·쉬는 시간까지)", "roi_ocr": "화면의 시간·킬 수를 읽어요",
               "asr": "해설을 글로 옮겨요", "timeline": "킬·오브젝트 이벤트를 영상 시간에 맞춰요",
               "context": "이벤트 앞뒤 해설로 장면 구간을 잡아요", "shorts": "하이라이트에 넣을 장면을 골라 순위를 매겨요",
               "characters": "영상 속 얼굴을 모아 출연진과 맞춰요",
               "vlm": "AI 가 컷마다 화면을 보고 무슨 장면인지 적어요",
               "subtitles": "일본어 같은 외국어 대사의 화면 한국어 자막을 읽어요",
               "voice": "대사마다 목소리를 묶고 누가 말했는지 정해요",
               "highlights": "AI 가 대사를 읽고 하이라이트 장면을 골라 제목을 붙여요"}
# 장르마다 뜻이 다른 단계의 이름·설명 (header: LoL 은 op.gg 경기 정보, 드라마는 TMDB 작품·출연진)
GENRE_STAGE_LABELS = {"drama": {"header": "작품·출연진", "segments": "장면 나누기"}}
GENRE_STAGE_NOTES = {"drama": {"header": "TMDB 에서 작품·출연진·배우 사진을 가져와요", "segments": "컷이 바뀌는 지점을 찾아 장면을 나눠요",
                               "asr": "대사를 글로 옮기고 배역 이름을 바로잡아요"}}


def stage_label(stage, genre=None):
    return GENRE_STAGE_LABELS.get(genre or "lol", {}).get(stage) or STAGE_LABELS.get(stage, stage)


def stage_note(stage, genre=None):
    return GENRE_STAGE_NOTES.get(genre or "lol", {}).get(stage) or STAGE_NOTES.get(stage, "")


HIGHLIGHT_LENGTHS = [(60, "1분"), (180, "3분"), (300, "5분")]
# segments 단계의 장면 종류 (analyzer pipeline/screen/rules.py). 없으면 규칙이 없는 레이아웃이라 모름
CUT_KIND_LABELS = {"live": "경기", "replay": "리플레이", "postgame": "경기 후", "countdown": "카운트다운",
                   "draft": "밴픽", "break": "쉬는 시간"}
SHORT_STATUS_LABELS = {"queued": "대기 중", "rendering": "렌더 중", "done": "완료", "failed": "실패"}
LINE_FILTERS = [("", "전체"), ("unreviewed", "미검수 (X)"), ("edited", "고친 대사")]


# 장르 이름표·설명 (화면 문구만). 어떤 장르가 있고 장르마다 어떤 단계를 돌리는지는 api GET /genres 가 기준.
# api 가 genre 를 안 주면 LoL 중계로 본다
GENRES = [("lol", "LoL 중계", "킬 피드 · 점수판 · 해설로 장면을 찾아요"),
          ("drama", "드라마", "등장인물 · 대사 흐름으로 장면을 찾아요")]
GENRE_LABELS = {k: v for k, v, _ in GENRES}
GENRE_CLUES = {k: c for k, _, c in GENRES}


def _genre(g):
    g["genre"] = g.get("genre") or "lol"
    g["genre_label"] = GENRE_LABELS.get(g["genre"], g["genre"])
    return g


# 단계 고르기 칸의 설명 (화면 문구만, 어떤 단계를 고를 수 있는지는 장르 정의의 runnable)
RUN_STAGE_LABELS = {"header": "경기 정보 (op.gg, 경기·세트가 있을 때)", "preprocess": "전처리",
                    "segments": "장면 나누기 (컷 전환, LCK 는 경기·리플레이·쉬는 시간까지)", "roi_ocr": "화면 OCR", "asr": "받아쓰기",
                    "timeline": "이벤트 (op.gg, 화면 OCR 뒤)", "context": "바디 (이벤트 뒤)",
                    "shorts": "숏폼 후보 (받아쓰기·바디 뒤)", "vlm": "장면 설명 (AI 가 컷마다 화면을 봄, Gemini 비용 있음)",
                    "characters": "등장인물 (얼굴 묶기 · TMDB 배우 맞추기, 장면 나누기 뒤)"}
GENRE_RUN_STAGE_LABELS = {"drama": {"header": "작품·출연진 (TMDB, 작품 이름이 있을 때)", "segments": "장면 나누기 (컷 전환)"}}


def _run_stages(genre_def):
    """장르 정의 → 단계 고르기 칸 [(단계, 설명, 기본으로 체크)]."""
    labels = {**RUN_STAGE_LABELS, **GENRE_RUN_STAGE_LABELS.get(genre_def["key"], {})}
    return [(s, labels.get(s, stage_label(s, genre_def["key"])), s in genre_def["default"]) for s in genre_def["runnable"]]


def _genre_defs():
    """api 장르 정의 → {장르: 정의 + label · clue · run_stages}."""
    return {g["key"]: {**g, "label": GENRE_LABELS.get(g["key"], g["key"]), "clue": GENRE_CLUES.get(g["key"], ""),
                       "run_stages": _run_stages(g)} for g in api.list_genres()}


# 영상 올리기 탭마다 받는 정보 (POST /games 의 장르별 칸). 공통 칸(영상·제목·언어)은 템플릿에 따로.
# 칸: name(api 필드) · label · hint(이름 옆 회색) · type · placeholder · min · max · grow(넓게)
GENRE_FORMS = {
    "lol": {"fields": [{"name": "match", "label": "경기", "hint": "op.gg 경기 번호", "type": "number", "placeholder": "32706", "min": 1},
                       {"name": "set", "label": "세트", "type": "number", "placeholder": "1", "min": 1, "max": 5}],
            "note": "경기 번호는 esports.op.gg/matches/32706/… 주소의 숫자예요. 넣으면 선수·킬 정보를 op.gg 에서 가져와요. 비워도 돼요."},
    "drama": {"fields": [{"name": "tmdb_query", "label": "작품 찾기", "hint": "TMDB", "type": "search", "placeholder": "작품 이름", "grow": True},
                         {"name": "episode", "label": "회차", "type": "number", "placeholder": "1", "min": 1}],
              "note": "작품을 고르면 출연진과 배우 사진을 불러와 등장인물 얼굴에 이름을 자동으로 붙여요."},
}
DEFAULT_UPLOAD_GENRE = "drama"
