"""공통: 오류 화면, 단계·장르 이름표, 장르 정의 (api GET /genres)."""
from django.shortcuts import render

from .. import api_client as api


def _error(request, e):
    return render(request, "web/error.html", {"error": e.message}, status=e.status)


# ---------------------------------------------------------------- 영상 공통

GAME_STATUS_LABELS = {"pending": "분석 전", "running": "분석 중", "done": "분석 완료", "failed": "실패"}
ROLE_LABELS = {"top": "탑", "jungle": "정글", "mid": "미드", "bot": "원딜", "support": "서포터"}
# 영상 상세 탭: (탭, 이름, 있어야 하는 단계). 어떤 탭을 보일지는 장르 정의 tabs (analyzer pipeline/genres.py),
# 그중 필요한 단계가 영상 단계 목록에 있을 때만 보인다. 추천 장면은 LoL shorts · 드라마 highlights 중 하나
# 검수 탭은 컷과 대사를 한 화면에서 본다 (12-04, 전에는 컷 검수 cuts · 대사 검수 lines 두 탭)
GAME_TABS = [("shorts", "추천 장면", ("shorts", "highlights")), ("make", "숏폼 만들기", ("shorts", "highlights")), ("characters", "등장인물", "characters"),
             ("review", "검수", ("segments", "asr")), ("json", "원본 JSON", None)]
OLD_TABS = {"cuts": "review", "lines": "review"}  # 예전 탭 주소


# ---------------------------------------------------------------- 장르 정의 (api GET /genres = analyzer pipeline/genres.py)
# 장르 이름·설명, 영상 올리기 칸, 단계 이름·설명, 탭, 컷 반영 단계는 모두 장르 정의에 있다 (12-04: 전에는 여기 표로 따로 둠).
# ui 에는 장르별 표를 두지 않는다. 장르를 더하면 analyzer 만 고친다

_DEFS_TTL = 30  # 초. 한 화면에서 여러 번 부르지 않게
_defs_cache = {"at": 0.0, "defs": None}


def _genre_defs():
    """api 장르 정의 → {장르: 정의 + run_stages}. (label · clue · stage_info · form · tabs · apply_stages … 는 정의 그대로)

    Raises:
        ApiError: api 가 장르 정의를 못 줌.
    """
    import time

    now = time.monotonic()
    if _defs_cache["defs"] is None or now - _defs_cache["at"] > _DEFS_TTL:
        defs = {g["key"]: {**g, "run_stages": _run_stages(g)} for g in api.list_genres()}
        _defs_cache.update(at=now, defs=defs)
    return _defs_cache["defs"]


def _defs_or_empty():
    try:
        return _genre_defs()
    except api.ApiError:
        return {}


def _info(stage, genre):
    g = _defs_or_empty().get(genre or "lol") or {}
    return (g.get("stage_info") or {}).get(stage) or {}


def stage_label(stage, genre=None):
    return _info(stage, genre).get("label") or stage


def stage_note(stage, genre=None):
    return _info(stage, genre).get("note") or ""


def _run_stages(genre_def):
    """장르 정의 → 단계 고르기 칸 [(단계, 설명, 기본으로 체크)]."""
    info = genre_def.get("stage_info") or {}
    return [(s, (info.get(s) or {}).get("run_label") or s, s in genre_def["default"]) for s in genre_def["runnable"]]


def genre_list():
    """[(장르, 이름, 설명)] 장르 정의 순서. api 가 안 되면 빈 목록."""
    return [(k, g.get("label") or k, g.get("clue") or "") for k, g in _defs_or_empty().items()]


def upload_default(defs):
    """영상 올리기 화면에서 처음 고른 장르 (장르 정의 upload_default, 없으면 첫 장르)."""
    return next((k for k, g in defs.items() if g.get("upload_default")), next(iter(defs), "lol"))


def _genre(g):
    g["genre"] = g.get("genre") or "lol"
    g["genre_label"] = (_defs_or_empty().get(g["genre"]) or {}).get("label") or g["genre"]
    return g


# segments 단계의 장면 종류 (analyzer pipeline/screen/rules.py). 없으면 규칙이 없는 레이아웃이라 모름
CUT_KIND_LABELS = {"live": "경기", "replay": "리플레이", "postgame": "경기 후", "countdown": "카운트다운",
                   "draft": "밴픽", "break": "쉬는 시간"}
SHORT_STATUS_LABELS = {"queued": "대기 중", "rendering": "렌더 중", "done": "완료", "failed": "실패"}
