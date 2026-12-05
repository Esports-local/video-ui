"""api 호출을 한 곳에 모은다. 주소는 settings.API_URL.

확정 스펙(스펙 시트)에 있는 호출만 부른다.
"""

import requests
from django.conf import settings


class ApiError(Exception):
    def __init__(self, message, status=500):
        super().__init__(message)
        self.message = message
        self.status = status


def _http(method, path, timeout=10, **kwargs):
    url = settings.API_URL.rstrip("/") + path
    try:
        resp = requests.request(method, url, timeout=timeout, **kwargs)
    except requests.RequestException as e:
        raise ApiError(f"api에 연결하지 못했습니다 ({settings.API_URL})", 502) from e
    if resp.status_code >= 400:
        try:
            message = resp.json().get("error")
        except ValueError:
            message = None
        raise ApiError(message or f"api 오류 ({resp.status_code})", resp.status_code)
    return resp.json()


# ---------------------------------------------------------------- LoL 세트 영상 (spec_sheet_lol)

def list_games():
    """GET /games"""
    return _http("GET", "/games")


def get_game(game_id):
    """GET /games/{id} — 단계 상태, 경기 정보(진영별 선수) 포함"""
    return _http("GET", f"/games/{game_id}")


def get_game_lines(game_id, from_sec=None, to_sec=None):
    """GET /games/{id}/lines — 대사 + 그 시점 화면 정보"""
    params = {k: v for k, v in (("from_sec", from_sec), ("to_sec", to_sec)) if v is not None}
    return _http("GET", f"/games/{game_id}/lines", params=params)


def review_line(game_id, line_id, text=None, speaker=None, verdict=None, removed=None, times=None):
    """POST /games/{id}/lines/{line_id}/review — 고친 문장 / 통과 pass·불통 fail("" 이면 지움)
    / 드라마 말한 사람(char id, "" 이면 지움) / 지움 표시 removed / 고친 시간 times {start_sec, end_sec} (None 이면 ASR 시간으로) 저장"""
    body = {k: v for k, v in (("text", text), ("speaker", speaker), ("verdict", verdict),
                              ("removed", removed)) if v is not None}
    body.update(times or {})
    return _http("POST", f"/games/{game_id}/lines/{line_id}/review", json=body)


def merge_line(game_id, line_id):
    """POST /games/{id}/lines/{line_id}/merge — 다음 대사와 합치기 (29번) → {line, merged}"""
    return _http("POST", f"/games/{game_id}/lines/{line_id}/merge")


def unmerge_line(game_id, line_id):
    """POST /games/{id}/lines/{line_id}/unmerge — 합친 대사 풀기 (30번, line_id = 합쳐 지운 대사) → {line(앞 대사), merged}"""
    return _http("POST", f"/games/{game_id}/lines/{line_id}/unmerge")


def add_line(game_id, start_sec, text, end_sec=None, speaker=""):
    """POST /games/{id}/lines — ASR 가 놓친 대사 추가 (26번). 끝을 안 주면 시작 + 2초"""
    body = {"start_sec": start_sec, "text": text, **({"end_sec": end_sec} if end_sec is not None else {}),
            **({"speaker": speaker} if speaker else {})}
    return _http("POST", f"/games/{game_id}/lines", json=body)


def update_added_line(game_id, added_id, **fields):
    """POST /games/{id}/lines/added/{added_id} — 추가한 대사 고치기 (27번: text · start_sec · end_sec · verdict · speaker)"""
    return _http("POST", f"/games/{game_id}/lines/added/{added_id}", json=fields)


def remove_added_line(game_id, added_id):
    """POST /games/{id}/lines/added/{added_id}/remove — 추가한 대사 지우기 (28번)"""
    return _http("POST", f"/games/{game_id}/lines/added/{added_id}/remove")


def create_short(game_id, segments, title="", event_ids=None):
    """POST /games/{id}/shorts — 구간 목록으로 숏폼 만들기. 같은 요청이면 기존 숏폼 (15번)"""
    return _http("POST", f"/games/{game_id}/shorts", json={"segments": segments, "title": title, "event_ids": event_ids or []})


def list_game_shorts(game_id):
    """GET /games/{id}/shorts — 영상의 숏폼 목록, 최근순 (16번)"""
    return _http("GET", f"/games/{game_id}/shorts")["shorts"]


def get_short(short_id):
    """GET /shorts/{id} — 숏폼 상태와 결과. 끝나지 않았으면 api 가 analyzer 상태로 갱신 (17번)"""
    return _http("GET", f"/shorts/{short_id}")


def remove_short(short_id):
    """POST /shorts/{id}/remove — 숏폼 지우기 (25번). {id, removed}"""
    return _http("POST", f"/shorts/{short_id}/remove")


def search_scenes(game_id, text):
    """POST /games/{id}/scenes/search — 장면 검색 (18번, 두 장르). 문장 → 조건(LLM) → 장면.
    {text, conditions{people, action, tags, group, rest, title}, dropped, scenes[{id, start, end, people, action, tags, text, source, matched_by}],
     total, note, llm_calls}"""
    return _http("POST", f"/games/{game_id}/scenes/search", json={"text": text}, timeout=130)


def get_game_events(game_id):
    """GET /games/{id}/events — 경기 이벤트(킬·타워·오브젝트, 해설 기준 클립) + 추천 장면 (14번).
    {"events": [...], "scenes": [...]}. 조건으로 거르기는 ui 가 한다"""
    return _http("GET", f"/games/{game_id}/events")










def get_game_analysis(game_id):
    """GET /games/{id}/analysis — 분석 결과 원본 (analyzer.json 통째로)"""
    return _http("GET", f"/games/{game_id}/analysis")


def list_genres():
    """GET /genres — 장르 정의 [{key, stages, runnable, default}]. 장르별 단계는 api 가 기준 (ui 에 따로 두지 않음)"""
    return _http("GET", "/genres")


def list_sources():
    """GET /sources — 원본 영상 목록 (1920x1080 만 selectable)"""
    return _http("GET", "/sources", timeout=120)


def create_game(body):
    """POST /games — 영상 등록 + 분석 시작. body: {video, title, language, match, set, stages}"""
    return _http("POST", "/games", json=body, timeout=60)


def analyze_game(game_id, stages):
    """POST /games/{id}/analyze — 단계 다시 실행"""
    body = {"stages": stages}
    return _http("POST", f"/games/{game_id}/analyze", json=body, timeout=60)


def cancel_game(game_id):
    """POST /games/{id}/cancel"""
    return _http("POST", f"/games/{game_id}/cancel")


# ---------------------------------------------------------------- Claude Code 스킬 사용·선택 평가

def get_skills(batch=None, compare=None, rejudge=False, common=False):
    """GET /skills — 스킬별 집계 (사용 기록 + 선택 평가), 결과 이름 목록, 진행 중인 평가 실행. compare: 비교할 결과 이름
    rejudge: 지금 정답으로 다시 판정 (기본은 실행 당시 판정) · common: 비교 결과와 공통 요청만"""
    params = {k: v for k, v in (("batch", batch), ("compare", compare),
                                ("rejudge", "1" if rejudge else None), ("common", "1" if common else None)) if v}
    return _http("GET", "/skills", params=params or None)


def get_skill_evals(batch=None, skill=None, only="failed", rejudge=False):
    """GET /skills/evals — 평가 요청별 결과 (기본: 틀린 적 있는 요청만, 실행 당시 판정)"""
    params = {k: v for k, v in (("batch", batch), ("skill", skill), ("only", only),
                                ("rejudge", "1" if rejudge else None)) if v}
    return _http("GET", "/skills/evals", params=params)["cases"]


def list_eval_jobs():
    """GET /skills/evals/jobs — 최근 평가 실행"""
    return _http("GET", "/skills/evals/jobs")["jobs"]


def create_eval_job(batch, skills, repeat, model, case_ids=None, kind="eval", params=None):
    """POST /skills/evals/jobs — 작업 요청 (맥의 실행기가 가져가 돌린다). case_ids 를 주면 그 요청만.
    kind: eval(선택 평가) | apply_line | propose | evaluate_try | commit_line (고칠 방법 버튼)"""
    return _http("POST", "/skills/evals/jobs", json={"batch": batch, "skills": skills, "repeat": repeat, "model": model,
                                                     "case_ids": case_ids or [], "kind": kind, "params": params or {}})


def list_fixes():
    """GET /skills/fixes — 정답이 맞는데도 틀린 요청의 진단과 고칠 방법 (실행기가 만듦)"""
    return _http("GET", "/skills/fixes")["fixes"]


def cancel_eval_job(job_id):
    """POST /skills/evals/jobs/{id}/cancel"""
    return _http("POST", f"/skills/evals/jobs/{job_id}/cancel")


def list_eval_cases(skill=None, origin=None):
    """GET /skills/cases — 선택 평가 테스트 요청"""
    params = {k: v for k, v in (("skill", skill), ("origin", origin)) if v}
    return _http("GET", "/skills/cases", params=params)["cases"]


def create_eval_case(body):
    """POST /skills/cases — 테스트 요청 추가. body: {skill, kind, split, repo, prompt, expect}"""
    return _http("POST", "/skills/cases", json=body)


def update_eval_case(case_id, expect=None, remove=False):
    """POST /skills/cases/{id} — 정답 바꾸기(expect, 빈칸 = 스킬 없음) 또는 빼기(remove). 이미 돈 결과도 다시 판정된다"""
    body = {"remove": True} if remove else {"expect": expect or ""}
    return _http("POST", f"/skills/cases/{case_id}", json=body)


def list_improve_tries(skill=None):
    """GET /skills/improves — 설명 자동 개선 시도 (dev-workflow evals/improve.py)"""
    return _http("GET", "/skills/improves", params={"skill": skill} if skill else None)["tries"]


def set_eval_runner(enabled):
    """POST /skills/evals/runner — 평가 실행 허용 켜기·끄기 (맥의 실행기가 요청을 가져갈지)"""
    return _http("POST", "/skills/evals/runner", json={"enabled": bool(enabled)})


def get_cut_reviews(game_id):
    """GET /games/{id}/cuts/reviews — 원래 장면 전환과 검수·수정 {transitions, reviews: [{transition_id, verdict, fix}], added, summary} (19번)"""
    return _http("GET", f"/games/{game_id}/cuts/reviews")


def review_cut(game_id, transition_id, body):
    """POST /games/{id}/cuts/{transition_id}/review — body {verdict?, fix?}: 보낸 키만 바꾼다, null 이면 지움 (20번)"""
    return _http("POST", f"/games/{game_id}/cuts/{transition_id}/review", json=body)


def add_cut(game_id, start_sec, kind="cut", end_sec=None):
    """POST /games/{id}/cuts — 놓친 장면 전환 추가 (21번)"""
    body = {"start_sec": start_sec, "kind": kind, **({"end_sec": end_sec} if end_sec is not None else {})}
    return _http("POST", f"/games/{game_id}/cuts", json=body)


def remove_added_cut(game_id, added_id):
    """POST /games/{id}/cuts/added/{added_id}/remove — 추가한 장면 전환 지우기 (22번)"""
    return _http("POST", f"/games/{game_id}/cuts/added/{added_id}/remove")


# ---------------------------------------------------------------- 드라마 등장인물 (TMDB, 23·24번)

def get_game_characters(game_id):
    """GET /games/{id}/characters — {tmdb: {id, name} | null, cast: [{id, role, actor, photo_url}],
    faces: [{id, thumb_url, scene_count, score, state: auto|check|none|fixed, cast: {id, role, actor, photo_url} | null}]}"""
    return _http("GET", f"/games/{game_id}/characters")


def review_character(game_id, face_id, cast_id):
    """POST /games/{id}/characters/{face_id} {cast_id} — cast_id 없으면 지금 맞춘 배우로 확정. → {id, state, cast}"""
    return _http("POST", f"/games/{game_id}/characters/{face_id}", json={"cast_id": cast_id})
