import difflib
import json

from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils.html import escape
from django.utils.http import urlencode
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_POST

from . import api_client as api
from .api_client import ApiError


def _error(request, e):
    return render(request, "web/error.html", {"error": e.message}, status=e.status)


# ---------------------------------------------------------------- LoL 세트 영상

GAME_STATUS_LABELS = {"pending": "분석 전", "running": "분석 중", "done": "분석 완료", "failed": "실패"}
STAGE_LABELS = {"header": "경기 정보", "preprocess": "전처리", "segments": "화면 종류", "roi_ocr": "화면 OCR",
                "asr": "받아쓰기", "timeline": "이벤트", "context": "바디", "shorts": "추천 장면", "evaluate": "평가",
                "characters": "등장인물", "highlights": "추천 장면"}
ROLE_LABELS = {"top": "탑", "jungle": "정글", "mid": "미드", "bot": "원딜", "support": "서포터"}
# 영상 상세 탭: (탭, 이름, 있어야 하는 단계). 영상 장르의 단계 목록(api 장르 정의)에 그 단계가 있을 때만 보인다.
# LoL: 추천 장면 · 컷 검수 · 대사 검수 · 원본 JSON, 드라마: 추천 장면 · 등장인물 · 대사 검수 · 원본 JSON
# 추천 장면은 LoL shorts(킬·오브젝트 장면) · 드라마 highlights(LLM 이 대사로 고른 장면) 중 하나가 있으면 (같은 14번 응답 모양)
# 숏폼 만들기(12-01)는 추천 장면 탭과 따로: 장면 골라 세로 숏폼 렌더(15번) · LoL 조건으로 모음 · 만든 숏폼(16·17번)
# 컷 검수는 고친 컷이 context(LoL 바디)로 숏폼에 반영되므로 context 가 있는 장르만 (드라마는 segments 가 있어도 안 보임)
GAME_TABS = [("shorts", "추천 장면", ("shorts", "highlights")), ("make", "숏폼 만들기", ("shorts", "highlights")), ("characters", "등장인물", "characters"), ("cuts", "컷 검수", "context"),
             ("lines", "대사 검수", "asr"), ("json", "원본 JSON", None)]
# 분석 진행 화면에서 단계마다 붙이는 설명
STAGE_NOTES = {"header": "op.gg 에서 경기·선수 정보를 가져와요", "preprocess": "영상을 분석하기 좋게 다듬어요",
               "segments": "컷이 바뀌는 지점을 찾아 장면을 나눠요 (LoL 은 경기·리플레이·쉬는 시간까지)", "roi_ocr": "화면의 시간·킬 수를 읽어요",
               "asr": "해설을 글로 옮겨요", "timeline": "킬·오브젝트 이벤트를 영상 시간에 맞춰요",
               "context": "이벤트 앞뒤 해설로 장면 구간을 잡아요", "shorts": "하이라이트에 넣을 장면을 골라 순위를 매겨요",
               "evaluate": "결과를 평가해요", "characters": "영상 속 얼굴을 모아 출연진과 맞춰요",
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
                    "shorts": "숏폼 후보 (받아쓰기·바디 뒤)",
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


def game_new(request):
    """영상 올리기. 장르마다 탭(?genre=)이 따로 있고, 탭마다 받는 정보(GENRE_FORMS)와 분석 단계(api 장르 정의)가 다르다.
    폼에는 고른 탭의 칸만 있어서 다른 장르 정보가 같이 가지 않는다."""
    try:
        genre_defs = _genre_defs()
    except ApiError as e:
        return _error(request, e)
    genre = request.POST.get("genre") or request.GET.get("genre") or DEFAULT_UPLOAD_GENRE
    if genre not in genre_defs:
        genre = DEFAULT_UPLOAD_GENRE if DEFAULT_UPLOAD_GENRE in genre_defs else next(iter(genre_defs))
    spec = GENRE_FORMS.get(genre, {"fields": [], "note": ""})
    error = None
    if request.method == "POST":
        f = request.POST
        body = {"video": f.get("video"), "title": f.get("title"), "language": "ko",  # 지금은 한국어 영상만
                "genre": genre, "stages": f.getlist("stages") or None}
        body.update({x["name"]: (f.get(x["name"]) or "").strip() or None for x in spec["fields"]})
        try:
            game = api.create_game(body)
            return redirect("game", game_id=game["id"])
        except ApiError as e:
            error = e.message
    try:
        sources = api.list_sources()
    except ApiError as e:
        return _error(request, e)
    form = request.POST if request.method == "POST" else {}
    fields = [{**x, "value": form.get(x["name"], "")} for x in spec["fields"]]
    return render(request, "web/game_new.html", {"sources": sources, "error": error, "genres": list(genre_defs.values()),
                                                 "genre": genre_defs[genre], "fields": fields, "note": spec["note"],
                                                 "form": form or None})


@require_POST
def game_action(request, game_id):
    """분석 실행 / 중지 / 숏폼 만들기 → 세트 화면으로 돌아간다."""
    action = request.POST.get("action")
    try:
        if action == "analyze":
            api.analyze_game(game_id, request.POST.getlist("stages"))
        elif action == "cancel":
            api.cancel_game(game_id)
        elif action == "short":
            segments, ids = _short_segments(request.POST)
            if not segments:
                raise ApiError("숏폼에 넣을 장면을 하나 이상 고르세요", 400)
            api.create_short(game_id, segments, request.POST.get("title", "").strip(), ids)
            return redirect(f"/games/{game_id}/?tab=make")
    except ApiError as e:
        tab = {"tab": "make"} if action == "short" else {}
        return redirect(f"/games/{game_id}/?" + urlencode({**tab, "msg": e.message}))
    return redirect("game", game_id=game_id)


def games(request):
    try:
        items = api.list_games()
    except ApiError as e:
        return _error(request, e)
    for g in items:
        _genre(g)
    pick = request.GET.get("genre", "")
    chips = [("", "전체", len(items))] + [(k, label, n) for k, label, _ in GENRES
                                          if (n := sum(1 for g in items if g["genre"] == k))]
    if pick:
        items = [g for g in items if g["genre"] == pick]
    try:
        runnable = {k: d["runnable"] for k, d in _genre_defs().items()}
    except ApiError:
        runnable = {}
    for g in items:
        g["status_label"] = GAME_STATUS_LABELS.get(g["analyze_status"], g["analyze_status"])
        _card(g, runnable.get(g["genre"]))
    any_running = any(g["analyze_status"] == "running" for g in items)
    return render(request, "web/games.html", {"games": items, "any_running": any_running,
                                              "chips": chips if len(chips) > 2 else [], "pick": pick})


def _card(g, runnable=None):
    """영상 카드에 쓸 진행 상황: 썸네일 주소, 단계, 경기 정보, 검수 수, 만든 숏폼 수, 다음에 할 일.

    목록 엔드포인트(GET /games)에는 이 값이 없어서 세트마다 상세·대사·숏폼을 따로 부른다 (세트 수가 적을 때만 괜찮음).
    """
    try:
        detail = api.get_game(g["id"])
    except ApiError:
        return
    g["match"] = detail.get("match")
    g["video_url"] = detail.get("video_url")
    g["thumb_sec"] = min(120.0, (g.get("duration_sec") or 0) / 3)  # 썸네일 api 가 없어 그 시점 프레임
    g["stages"] = [{**x, "label": stage_label(x["stage"], g.get("genre"))} for x in detail["stages"]]
    g["stages_done"] = sum(1 for x in g["stages"] if x["status"] == "done")
    g["stage_pct"] = round(g["stages_done"] * 100 / len(g["stages"])) if g["stages"] else 0
    if detail.get("progress"):
        g["progress_label"] = stage_label(detail["progress"]["current_stage"], g.get("genre")) if detail["progress"].get("current_stage") else "준비 중"
    g["counts"] = None
    done = {x["stage"] for x in detail["stages"] if x["status"] == "done"}
    if "asr" in done:
        try:
            lines = api.get_game_lines(g["id"])
        except ApiError:
            lines = []
        reviewed = sum(1 for x in lines if (x["review"] or {}).get("reviewed"))
        g["counts"] = {"all": len(lines), "reviewed": reviewed,
                       "edited": sum(1 for x in lines if (x["review"] or {}).get("text"))}
    # 다음에 할 일 한 줄
    if g["analyze_status"] == "running":
        g["next"] = None
    elif g["analyze_status"] == "failed":
        g["next"] = "실패한 단계를 다시 실행하세요"
    elif "shorts" in done or "highlights" in done:  # 장르에 있는 단계만 오므로 장르를 따로 묻지 않는다 (LoL shorts, 드라마 highlights·characters)
        g["next"] = "추천 장면 고르기"
    elif "characters" in done:
        g["next"] = "등장인물 확인"
    elif g["counts"] and g["counts"]["reviewed"] < g["counts"]["all"]:
        g["next"] = f"대사 검수 {g['counts']['all'] - g['counts']['reviewed']}줄 남음"
    elif runnable is not None and not (set(runnable) - done - {"header"}):  # 돌릴 수 있는 단계를 다 돌림 (header 는 경기가 있을 때만)
        g["next"] = "검수 끝" if g["counts"] else None
    else:
        g["next"] = "분석 단계를 실행하세요"


def _roster(match):
    """경기 정보 → 포지션별 [역할, 블루 선수, 레드 선수] 행."""
    if not match:
        return []
    rows = []
    for role, label in ROLE_LABELS.items():
        blue = match["blue"]["players"].get(role)
        red = match["red"]["players"].get(role)
        if blue or red:
            rows.append({"role": label, "blue": blue, "red": red})
    return rows


def _diff(before, after):
    """(ASR 원문 html, 고친 문장 html). 지운 글자는 <del>, 넣은 글자는 <ins>."""
    old, new = [], []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        a, b = escape(before[i1:i2]), escape(after[j1:j2])
        if op == "equal":
            old.append(a)
            new.append(b)
            continue
        if a:
            old.append(f"<del>{a}</del>")
        if b:
            new.append(f"<ins>{b}</ins>")
    return mark_safe("".join(old)), mark_safe("".join(new))


def _filter_lines(lines, only):
    if only == "unreviewed":
        return [x for x in lines if not (x["review"] or {}).get("reviewed")]
    if only == "edited":
        return [x for x in lines if (x["review"] or {}).get("text")]
    return lines


@require_POST
def line_review(request, game_id, line_id):
    """대사 검수 저장 → 같은 대사 위치로 돌아간다.

    action: mark(검수 O/X 바꾸기) · save(고친 문장 저장, check 가 있으면 O 도) · revert(ASR 원문으로 되돌리기)
    """
    f = request.POST
    action = f.get("action")
    try:
        if action == "mark":
            api.review_line(game_id, line_id, reviewed=f.get("reviewed") == "1")
        elif action == "save":
            api.review_line(game_id, line_id, text=f.get("text", ""), reviewed=True if f.get("check") else None)
        elif action == "revert":
            api.review_line(game_id, line_id, text=f.get("asr_text", ""))
        msg = None
    except ApiError as e:
        msg = e.message
    query = {"tab": "lines", **({"only": f["only"]} if f.get("only") else {}), **({"msg": msg} if msg else {})}
    return redirect(f"/games/{game_id}/?{urlencode(query)}#line-{line_id}")


def _game_tabs(game):
    """이 영상 장르에 맞는 탭 [(탭, 이름)]."""
    have = {s["stage"] for s in game["stages"]}
    return [(k, label) for k, label, need in GAME_TABS
            if need is None or (need in have if isinstance(need, str) else bool(have & set(need)))]


def game_detail(request, game_id):
    try:
        game = api.get_game(game_id)
    except ApiError as e:
        return _error(request, e)
    tabs = _game_tabs(game)
    tab = request.GET.get("tab", "")
    if tab not in dict(tabs):
        tab = tabs[0][0]  # 장르의 첫 탭 (LoL 추천 장면, 드라마 등장인물)
    current = (game.get("progress") or {}).get("current_stage")  # api 단계 상태는 done·pending 뿐, 도는 단계는 progress 에
    for s in game["stages"]:
        s["label"] = stage_label(s["stage"], game.get("genre"))
        s["note"] = stage_note(s["stage"], game.get("genre"))
        if game["analyze_status"] == "running" and s["stage"] == current and s["status"] != "done":
            s["status"] = "running"
    _genre(game)
    try:
        genre_def = _genre_defs().get(game["genre"])
    except ApiError:
        genre_def = None  # 장르 정의를 못 받으면 다시 실행 칸만 숨긴다
    ctx = {"game": game, "tab": tab, "tabs": tabs, "roster": _roster(game["match"]),
           "status_label": GAME_STATUS_LABELS.get(game["analyze_status"], game["analyze_status"]),
           "running": game["analyze_status"] == "running", "msg": request.GET.get("msg"),
           "run_stages": genre_def["run_stages"] if genre_def else [], "stages_done": sum(1 for s in game["stages"] if s["status"] == "done"),
           "current_no": next((i for i, s in enumerate(game["stages"], 1) if s["status"] == "running"), None),
           "done_stages": {s["stage"] for s in game["stages"] if s["status"] == "done"}}
    if game["progress"]:
        game["progress"]["label"] = stage_label(game["progress"]["current_stage"], game["genre"]) if game["progress"]["current_stage"] else "준비 중"
    try:
        if tab == "lines":
            only = request.GET.get("only", "")
            if only not in dict(LINE_FILTERS):
                only = ""
            all_lines = api.get_game_lines(game_id)
            counts = {"all": len(all_lines),
                      "reviewed": sum(1 for x in all_lines if (x["review"] or {}).get("reviewed")),
                      "edited": sum(1 for x in all_lines if (x["review"] or {}).get("text"))}
            lines = _filter_lines(all_lines, only)
            for line in lines:
                review = line["review"] or {}
                line["reviewed"] = bool(review.get("reviewed"))
                line["fixed"] = review.get("text")
                if line["fixed"]:
                    line["asr_html"], line["fixed_html"] = _diff(line["text"], line["fixed"])
            ctx.update(lines=lines, only=only, counts=counts, line_filters=LINE_FILTERS)
        elif tab == "cuts":
            ctx.update(_cuts_context(game, _cut_source(api.get_game_analysis(game_id)), api.get_cut_reviews(game_id)))
        elif tab == "shorts":
            ctx.update(_shorts_context(game_id, game, request.GET))
        elif tab == "make":
            ctx.update(_make_context(game_id, game, request.GET))
        elif tab == "characters":
            ctx.update(_characters_context(game_id))
        else:
            ctx.update(raw=json.dumps(api.get_game_analysis(game_id), ensure_ascii=False, indent=1))
    except ApiError as e:
        ctx["tab_error"], ctx["tab_empty"] = e.message, e.status == 404  # 404 = 아직 그 단계 결과가 없음
    return render(request, "web/game.html", ctx)


GRAB_PAD = 0.2  # 전환 앞뒤 프레임을 전환에서 이만큼 떨어져 뜬다 (전환 프레임 자체를 집지 않게)


def _mmss(sec):
    """초 → 15:03.4 (컷 확인은 0.1초 단위가 필요해 tc 필터 대신)"""
    m, s = divmod(float(sec), 60)
    return f"{int(m)}:{s:04.1f}"


TRANSITION_LABELS = {"cut": "컷", "dissolve": "디졸브", "wipe": "와이프"}


def _cut_json(call):
    """컷 탭 fetch 용: api 응답을 그대로, 오류는 {error} + 상태 코드."""
    try:
        return JsonResponse(call())
    except ApiError as e:
        return JsonResponse({"error": e.message}, status=e.status or 502)


@require_POST
def cut_review(request, game_id, transition_id):
    """컷 탭에서 전환 하나의 통과·불통(verdict)과 수정(fix: JSON 문자열)을 저장한다. 보낸 칸만 바꾼다
    (cuts.js 가 fetch 로 부른다, 화면을 다시 읽지 않음)."""
    body = {}
    if "verdict" in request.POST:
        body["verdict"] = request.POST["verdict"] or None
        if body["verdict"] not in (None, "pass", "fail"):
            return JsonResponse({"error": "verdict 는 pass · fail · 빈 값"}, status=400)
    if "fix" in request.POST:
        try:
            body["fix"] = json.loads(request.POST["fix"] or "null")
        except ValueError:
            return JsonResponse({"error": "fix 는 JSON 입니다"}, status=400)
    if not body:
        return JsonResponse({"error": "verdict 나 fix 를 보내야 합니다"}, status=400)
    return _cut_json(lambda: api.review_cut(game_id, transition_id, body))


@require_POST
def cut_add(request, game_id):
    """컷 탭에서 재생 위치에 전환 추가 (21번)."""
    try:
        start = float(request.POST.get("start_sec", ""))
    except ValueError:
        return JsonResponse({"error": "start_sec 는 숫자입니다"}, status=400)
    return _cut_json(lambda: api.add_cut(game_id, start, request.POST.get("kind") or "cut"))


@require_POST
def cut_added_remove(request, game_id, added_id):
    """추가한 전환 지우기 (22번)."""
    return _cut_json(lambda: api.remove_added_cut(game_id, added_id))


@require_POST
def cut_apply(request, game_id):
    """고친 컷을 숏폼에 반영: context · shorts 를 다시 돌린다 (9번, api 가 수정본을 analyzer 에 같이 넘긴다)."""
    return _cut_json(lambda: api.analyze_game(game_id, ["context", "shorts"]))


def _fix_label(fix):
    """수정 표시 문구: 전환 아님 / → 15:03.4 디졸브."""
    if not fix:
        return None
    if fix.get("removed"):
        return "전환 아님"
    return f"→ {_mmss(fix['start_sec'])} {TRANSITION_LABELS.get(fix['kind'], fix['kind'])}"


def _cut_source(data):
    """analyzer.json → 컷 탭 재료 {segments, transitions}. 전환은 header.transitions.
    장면은 전환마다 붙은 원래 앞뒤 구간(before·after, segments 단계, 사람이 고친 컷이 반영되기 전)으로 만든다.
    analyzer.json 의 컷은 사람이 컷을 합치거나 더한 뒤라 전환과 맞지 않을 수 있다 (코드 리뷰 12-01).
    before·after 가 없는 옛 analyzer.json 만 컷으로 만들고 시각으로 붙인다."""
    transitions = (data.get("header") or {}).get("transitions") or []
    if any(tr.get("before") or tr.get("after") for tr in transitions):
        by_start = {}
        for tr in transitions:
            for side, key in (("before", "transition_out"), ("after", "transition_in")):
                s = tr.get(side)
                if s:
                    row = by_start.setdefault(s["start_sec"], {k: s.get(k) for k in ("start_sec", "end_sec", "kind", "game_start", "game_end")})
                    row[key] = tr["id"]
        return {"segments": [by_start[k] for k in sorted(by_start)], "transitions": transitions}
    rows = []
    for node in data.get("segments") or []:
        for c in (node.get("children") or []) if node.get("type") == "phase" else [node]:
            f = c["fields"]
            gt = f.get("game_time") or [None]
            rows.append({"start_sec": f["from_sec"], "end_sec": f["to_sec"], "kind": f.get("kind"),
                         "game_start": gt[0], "game_end": gt[-1]})
    for tr in transitions:
        before = [r for r in rows if r["start_sec"] < tr["start_sec"]]
        after = [r for r in rows if r["start_sec"] >= tr["start_sec"]]
        if before:
            before[-1].setdefault("transition_out", tr["id"])
        if after:
            after[0].setdefault("transition_in", tr["id"])
    return {"segments": rows, "transitions": transitions}


def _cuts_context(game, seg, cut_reviews=None):
    """컷 탭. 전환 목록은 여기서 만들어 템플릿이 그리고, 타임라인·재생·프레임 뜨기·검수 버튼은 web/cuts.js 가 한다."""
    verdicts = {r["transition_id"]: r["verdict"] for r in (cut_reviews or {}).get("reviews", [])}
    fixes = {r["transition_id"]: r.get("fix") for r in (cut_reviews or {}).get("reviews", []) if r.get("fix")}
    added = (cut_reviews or {}).get("added") or []
    segments = seg.get("segments") or []
    transitions = seg.get("transitions") or []
    lo, hi = (segments[0]["start_sec"], segments[-1]["end_sec"]) if segments else (None, None)
    before = {s["transition_out"]: s for s in segments if s.get("transition_out") is not None}
    after = {s["transition_in"]: s for s in segments if s.get("transition_in") is not None}

    def grab_at(x):  # 프레임 뜰 시각: 분석 구간 안으로
        return round(min(max(x, lo), max(lo, hi - 0.05)), 3) if segments else round(x, 3)

    items = []
    for i, tr in enumerate(transitions):
        b, a = before.get(tr["id"]) or {}, after.get(tr["id"]) or {}
        dur = tr["end_sec"] - tr["start_sec"]
        items.append({
            "i": i, "id": tr["id"], "kind": tr["kind"], "kind_label": TRANSITION_LABELS.get(tr["kind"], tr["kind"]),
            "black": tr.get("black"), "verdict": verdicts.get(tr["id"]), "fix": _fix_label(fixes.get(tr["id"])),
            "start_sec": tr["start_sec"], "clock": _mmss(tr["start_sec"]), "dur": dur if dur > 0.05 else None,
            "game_clock": a.get("game_start"),
            "before": {"kind": b.get("kind") or "unknown", "label": CUT_KIND_LABELS.get(b.get("kind"), "모름"),
                       "t": grab_at(tr["start_sec"] - GRAB_PAD), "at": _mmss(tr["start_sec"] - GRAB_PAD)},
            "after": {"kind": a.get("kind") or "unknown", "label": CUT_KIND_LABELS.get(a.get("kind"), "모름"),
                      "t": grab_at(tr["end_sec"] + GRAB_PAD), "at": _mmss(tr["end_sec"] + GRAB_PAD)},
        })
    kinds = {}
    for s in segments:
        k = s.get("kind") or "unknown"
        kinds[k] = kinds.get(k, 0) + 1
    # 스크립트에는 타임라인에 필요한 것만
    data = {"video_url": game.get("video_url"), "range": [lo, hi] if segments and hi > lo else None,
            "labels": CUT_KIND_LABELS,
            "segments": [{k: s.get(k) for k in ("start_sec", "end_sec", "kind", "game_start", "game_end")} for s in segments],
            "transitions": [{**{k: tr.get(k) for k in ("id", "start_sec", "end_sec", "kind")},
                             "verdict": verdicts.get(tr["id"]), "fix": fixes.get(tr["id"])} for tr in transitions],
            "added": [{k: a.get(k) for k in ("id", "start_sec", "end_sec", "kind")} for a in added],
            "review_url": f"/games/{game['id']}/cuts/0/review/",  # 0 자리에 전환 id
            "add_url": f"/games/{game['id']}/cuts/add/",
            "added_remove_url": f"/games/{game['id']}/cuts/added/0/remove/",  # 0 자리에 추가한 전환 id
            "apply_url": f"/games/{game['id']}/cuts/apply/",
            "game_url": f"/games/{game['id']}/"}
    tkinds = {}
    for tr in transitions:
        tkinds[tr["kind"]] = tkinds.get(tr["kind"], 0) + 1
    summary = (cut_reviews or {}).get("summary") or {"total": len(transitions), "pass": 0, "fail": 0,
                                                      "unchecked": len(transitions), "fixed": 0, "added": 0}
    return {"cuts": data, "cut_items": items, "cut_count": len(transitions), "segment_count": len(segments),
            "cut_kinds": [(k, CUT_KIND_LABELS.get(k, "모름"), n) for k, n in kinds.items()],
            "transition_kinds": [(k, TRANSITION_LABELS.get(k, k), n) for k, n in tkinds.items()],
            "cut_summary": summary}


AREA_LABELS = {"top_lane": "탑", "mid_lane": "미드", "bot_lane": "바텀", "river": "강", "blue_jungle": "블루 정글",
               "red_jungle": "레드 정글", "dragon_pit": "용 둥지", "baron_pit": "바론 둥지", "blue_base": "블루 기지",
               "red_base": "레드 기지"}
OBJECT_LABELS = {"grubs": "유충", "herald": "전령", "baron": "바론", "elder": "장로", "atakhan": "아타칸", "dragon": "용"}
DRAKE_LABELS = {"water": "바다", "fire": "화염", "earth": "대지", "air": "바람", "hextech": "마법공학", "chemtech": "화학공학"}
TAG_LABELS = {"first_blood": "퍼스트 블러드", "multikill": "연속 킬", "teamfight": "한타"}
SHORT_FILTERS = ("killer", "type", "team", "tag")




def _who_label(w):
    return f"{w.get('name') or w.get('slot')} ({w['champion']})" if w and w.get("champion") else (w or {}).get("name") or ""


def _event_label(e):
    if e["type"] == "kill":
        return "킬"
    if e["type"] == "tower":
        return "타워"
    kind, _, drake = (e.get("subtype") or "").partition(":")
    return f"{DRAKE_LABELS.get(drake, '')} 용".strip() if kind == "dragon" else OBJECT_LABELS.get(kind, "오브젝트")


def _decorate(e):
    e["label"] = _event_label(e)
    if isinstance(e.get("killer"), dict):  # shorts 단계 결과 (선수 정보 붙음)
        victims = ", ".join(_who_label(w) for w in e.get("victims") or [])
        e["who"] = " → ".join(x for x in (_who_label(e["killer"]), victims) if x)
        e["assists_label"] = ", ".join((w or {}).get("name") or "" for w in e.get("assists") or [])
    else:  # 예전 timeline 이벤트
        players = e.get("players") or {}
        e["who"] = " → ".join(", ".join(players[k]) for k in ("killer", "victims") if players.get(k))
        e["assists_label"] = ", ".join(players.get("assists") or [])
    e["area_label"] = AREA_LABELS.get(e.get("area") or "", "")
    e["tag_labels"] = [TAG_LABELS.get(t, t) for t in e.get("tags") or []]
    return e


def _highlight_title(game):
    m = game.get("match")
    base = f"{m.get('tournament') or ''} {m.get('game') or 1}세트".strip() if m else game["title"]
    return f"{base} 하이라이트"[:30]


def _shorts_context(game_id, game, query):
    """추천 장면 탭: 경기 이벤트와 추천 장면 (14번). 원본 영상에서 장면 구간만 재생한다 (렌더 안 함)."""
    try:
        body = api.get_game_events(game_id)
    except ApiError as e:
        if e.status != 404:
            raise
        body = None  # 이벤트 단계를 아직 안 돌림
    ctx = {"events": None, "preview_url": game.get("video_url"), "drama": game.get("genre") == "drama"}
    if body is None:
        return ctx
    events = [_decorate(e) for e in body["events"]]
    by_id = {e["id"]: e for e in events}
    scenes = sorted(body.get("scenes") or [], key=lambda s: s.get("rank") or 99)
    total = game.get("duration_sec") or max([s["end_sec"] for s in scenes] or [1])
    for s in scenes:
        s["events"] = [by_id.get(x["id"], _decorate(x)) for x in s["events"]]
        clip = s.get("clip") or {"start_sec": s["start_sec"], "end_sec": s["end_sec"]}
        s["span"] = clip
        s["length"] = clip["end_sec"] - clip["start_sec"]
        s["thumb_sec"] = round((clip["start_sec"] + clip["end_sec"]) / 2, 1)
        s["game_time"] = next((e["game_time"] for e in s["events"] if e.get("game_time")), None)
        s["meta"] = f"경기 {s['game_time']}" if s["game_time"] else _people(s.get("characters"))
        s["event_ids"] = ",".join(str(e["id"]) for e in s["events"])
        s["left_pct"] = round(clip["start_sec"] * 100 / total, 2)
        s["width_pct"] = max(0.6, round(s["length"] * 100 / total, 2))
    ctx.update(events=events, scenes=scenes, lengths=HIGHLIGHT_LENGTHS)
    return ctx


def _span(text):
    """"시작~끝" → {start_sec, end_sec} (못 읽으면 None)."""
    a, _, b = (text or "").partition("~")
    try:
        return {"start_sec": float(a), "end_sec": float(b)}
    except ValueError:
        return None


def _short_segments(post) -> tuple[list[dict], list[int]]:
    """숏폼 만들기 폼 → (구간 목록, 이벤트 번호).
    scene: "시작~끝|이벤트,이벤트" (추천 장면), clip: "이벤트|시작~끝|리플레이 시작~끝" (LoL 조건으로 고른 이벤트 클립)."""
    segments, ids = [], []
    for v in post.getlist("scene"):
        span, _, evs = v.partition("|")
        if (s := _span(span)):
            segments.append(s)
            ids += [int(x) for x in evs.split(",") if x.isdigit()]
    with_replay = post.get("with_replay") == "1"
    for v in post.getlist("clip"):
        eid, clip, replay = (v.split("|") + ["", "", ""])[:3]
        if (s := _span(clip)):
            segments.append(s)
            ids += [int(eid)] if eid.isdigit() else []
        if with_replay and (r := _span(replay)) and r not in segments:
            segments.append(r)
    return segments, sorted(set(ids))


def short_status(request, short_id):
    """숏폼 하나의 상태 (17번) JSON. 숏폼 만들기 탭이 렌더 중인 카드만 3초마다 물어 페이지 새로고침 없이 바꾼다."""
    try:
        s = api.get_short(short_id)
    except ApiError as e:
        return JsonResponse({"error": e.message}, status=e.status or 502)
    keys = ("id", "status", "video_url", "render_sec", "attempts", "error", "duration_sec")
    return JsonResponse({**{k: s.get(k) for k in keys}, "status_label": SHORT_STATUS_LABELS.get(s["status"], s["status"])})


@require_POST
def short_remove(request, short_id):
    """숏폼 지우기 (25번) JSON. 숏폼 만들기 탭의 지우기 버튼이 fetch 로 부르고 그 카드만 뺀다."""
    try:
        return JsonResponse(api.remove_short(short_id))
    except ApiError as e:
        return JsonResponse({"error": e.message}, status=e.status or 502)


def _short_head(game):
    """세로 미리보기 위 첫 줄 (api 숏폼 head_line 과 같은 모양): 드라마 "작품 N화", LoL "LCK 2026 결승 1세트". 모르면 영상 이름."""
    if game.get("genre") == "drama":
        return f"{game['title']} {game['episode']}화" if game.get("episode") else game["title"]
    m = game.get("match")
    if not m:
        return game["title"]
    final = "결승" if "final" in (m.get("name") or "").lower() else ""
    return " ".join(str(x) for x in (m.get("tournament"), final, f"{m['game']}세트" if m.get("game") else "") if x)


def _make_context(game_id, game, query):
    """숏폼 만들기 탭: 추천 장면 고르기(두 장르) · 조건으로 모음(LoL) · 만든 숏폼. 끝나지 않은 숏폼은 17번으로 갱신한다."""
    made = api.list_game_shorts(game_id)  # 렌더 중인 것은 화면이 short_status 로 따로 물어 갱신한다
    for x in made:
        x["status_label"] = SHORT_STATUS_LABELS.get(x["status"], x["status"])
    drama = game.get("genre") == "drama"
    ctx = {"shorts": made, "shorts_pending": any(x["status"] in ("queued", "rendering") for x in made),
           "events": None, "drama": drama, "preview_url": game.get("video_url"),
           "short_layout": "drama" if drama else "lol", "short_head": _short_head(game)}
    try:
        body = api.get_game_events(game_id)
    except ApiError as e:
        if e.status != 404:
            raise
        return ctx  # 추천 장면 단계를 아직 안 돌림
    events = [_decorate(e) for e in body["events"]]
    by_id = {e["id"]: e for e in events}
    scenes = sorted(body.get("scenes") or [], key=lambda s: s.get("rank") or 99)
    for s in scenes:
        s["events"] = [by_id.get(x["id"], _decorate(x)) for x in s["events"]]
        s["span"] = s.get("clip") or {"start_sec": s["start_sec"], "end_sec": s["end_sec"]}
        s["length"] = s["span"]["end_sec"] - s["span"]["start_sec"]
        game_time = next((e["game_time"] for e in s["events"] if e.get("game_time")), None)
        s["meta"] = f"경기 {game_time}" if game_time else _people(s.get("characters"))
        s["event_ids"] = ",".join(str(e["id"]) for e in s["events"])
    ctx.update(events=events, scenes=scenes, scene_title=scenes[0]["title"] if scenes else "")
    if drama:
        return ctx
    filters = {k: (query.get(k) or "").strip() for k in SHORT_FILTERS}
    q = (query.get("q") or "").strip()
    parsed = api.parse_short_query(game_id, q) if q else None
    if parsed:  # 요청 글을 LLM 이 조건으로 바꾼 것 → 비어 있는 선택칸을 채운다 (직접 고른 값이 먼저)
        for k, v in (parsed.get("filter") or {}).items():
            if k in filters and not filters[k]:
                filters[k] = v
    killers = {}
    for e in events:
        k = e.get("killer")
        if isinstance(k, dict) and k.get("slot"):
            killers[k["slot"]] = _who_label(k)
    picked = [e for e in events
              if (not filters["killer"] or (isinstance(e.get("killer"), dict) and e["killer"].get("slot") == filters["killer"]))
              and (not filters["type"] or e["type"] == filters["type"])
              and (not filters["team"] or e.get("team") == filters["team"])
              and (not filters["tag"] or filters["tag"] in (e.get("tags") or []))]
    title = (parsed or {}).get("title") or (f"{killers[filters['killer']].split(' (')[0]} 킬 모음"
                                             if filters["killer"] in killers else "")
    ctx.update(picked=picked, short_filters=filters, short_q=q, short_query=parsed,
               killer_options=sorted(killers.items()), tag_options=list(TAG_LABELS.items()),
               event_type_options=[("kill", "킬"), ("objective", "오브젝트"), ("tower", "타워")],
               compile_title=title, has_replay=any(e.get("replay") for e in picked))
    return ctx


def _people(chars):
    """드라마 추천 장면에 나온 인물 → "가경 · 태웅 외 2명" (배역 이름 "이가경 / 금서희" 는 앞 이름만). 없으면 "-"."""
    names = [(c.get("role") or c.get("actor") or "").split("/")[0].strip() for c in chars or []]
    names = [n for n in names if n]
    if not names:
        return "-"
    return " · ".join(names[:2]) + (f" 외 {len(names) - 2}명" if len(names) > 2 else "")


# 타이틀 화면용: 경기 + 이벤트 + 추천 장면 (예전 팬 화면에서 옮겨 옴)
TEAM_COLORS = {"HLE": "#F37321", "GEN": "#C9A100", "T1": "#E2012D", "KT": "#E73223", "DK": "#1EC8B4"}


def _side(match, side):
    t = match[side]
    return {"side": side, "team": t["team"], "won": match.get("winner") == side,
            "color": TEAM_COLORS.get(t["team"], "#9CA3AF")}


def _players(match):
    """slot(blue_jungle) → {slot, name, champion, team, side, role}"""
    out = {}
    for side in ("blue", "red"):
        for role, p in match[side]["players"].items():
            slot = f"{side}_{role}"
            out[slot] = {"slot": slot, "name": p["name"], "champion": p.get("champion_ko") or p["champion"],
                         "team": match[side]["team"], "side": side, "role": ROLE_LABELS.get(role, role)}
    return out


def _intro_game(game_id):
    """경기 + 이벤트 + 추천 장면. 화면마다 같은 모양으로 쓴다."""
    game = api.get_game(game_id)
    match = game.get("match")
    if not match:
        raise ApiError("경기 정보가 아직 없어요", 404)
    body = api.get_game_events(game_id)
    events = body["events"]
    kills = [e for e in events if e["type"] == "kill"]
    score = (kills[-1].get("score") if kills else None) or {"blue": 0, "red": 0}
    # 이긴 팀을 위에
    order = ["red", "blue"] if match.get("winner") == "red" else ["blue", "red"]
    teams = [{**_side(match, s), "kills": score.get(s, 0)} for s in order]
    scenes = sorted(body.get("scenes") or [], key=lambda s: s.get("rank") or 99)
    for s in scenes:
        clip = s.get("clip") or {"start_sec": s["start_sec"], "end_sec": s["end_sec"]}
        s["clip"] = clip
        s["length"] = clip["end_sec"] - clip["start_sec"]
        s["thumb_sec"] = round((clip["start_sec"] + clip["end_sec"]) / 2, 1)
        s["game_time"] = next((e["game_time"] for e in s.get("events") or [] if e.get("game_time")), None)
    final = "final" in (match.get("name") or "").lower()
    label = f"{match.get('tournament') or ''}{' 결승' if final else ''} · {match.get('game') or 1}세트".strip(" ·")
    date = (match.get("date") or "")[:10].split("-")
    date_label = f"{int(date[1])}월 {int(date[2])}일" if len(date) == 3 else ""
    return {"game": game, "match": match, "label": label, "date_label": date_label, "teams": teams, "events": events, "kills": kills,
            "scenes": scenes, "players": _players(match), "video_url": game.get("video_url")}


def _latest_game_id():
    """분석이 끝나고 경기 정보가 있는 가장 최근 세트"""
    for g in sorted(api.list_games(), key=lambda g: g["id"], reverse=True):
        if g["analyze_status"] == "done":
            try:
                if api.get_game(g["id"]).get("match"):
                    return g["id"]
            except ApiError:
                continue
    return None



def landing(request):
    """메인(시작) 화면: 어두운 전면 배경에 올린 영상들의 프레임을 모자이크로 깔고 가운데 큰 문구 + 시작 버튼.
    아래에 최근 영상 한 줄, 장르 소개. api 가 안 되면 배경 없이 글만."""
    tiles, recent = [], []
    try:
        games = sorted(api.list_games(), key=lambda g: g["id"], reverse=True)[:8]
        for g in games:
            _genre(g)
            try:
                g["video_url"] = api.get_game(g["id"]).get("video_url")
            except ApiError:
                g["video_url"] = None
            if not g["video_url"]:
                continue
            d = g.get("duration_sec") or 600
            g["thumb_sec"] = min(120.0, d / 3)
            recent.append(g)
            tiles += [{"src": g["video_url"], "t": round(d * k / 9, 1)} for k in range(1, 9)]
    except ApiError:
        pass
    # 모자이크는 18칸: 영상이 적으면 돌려 쓴다
    tiles = [tiles[i % len(tiles)] for i in range(18)] if tiles else []
    return render(request, "web/landing.html", {"tiles": tiles, "recent": recent, "genres": GENRES})


def intro(request):
    """타이틀 화면: 서비스 이름·한 줄 소개 + 가장 최근에 분석을 마친 세트의 추천 장면 1~3위 (14번).
    분석된 세트가 없거나 api 가 안 되면 그림 없이 글만 보인다."""
    hero = None
    try:
        gid = _latest_game_id()
        if gid:
            hero = _intro_game(gid)
            hero["top"] = hero["scenes"][:3]
    except ApiError:
        hero = None
    return render(request, "web/intro.html", {"hero": hero})




# ---------------------------------------------------------------- Claude Code 스킬 사용·선택 평가

JOB_STATUS_LABELS = {"queued": "대기 중", "running": "실행 중", "done": "완료", "failed": "실패", "cancelled": "중지됨"}
EVAL_MODELS = ["sonnet", "haiku"]
EVAL_REPEATS = [1, 2, 3]
CASES_PER_SKILL = 12  # dev-workflow evals/cases: 스킬마다 요청 12개 (화면에서 추가하면 늘어난다)
EVAL_REPOS = ["video-analyzer", "video-api", "video-ui"]
# 평가 결과에 붙이는 이름 후보. 실제 이름은 "<후보>-<모델>" (예: baseline-sonnet). 설명을 고친 뒤에는 after-N 으로 돌려 비교한다
EVAL_LABELS = [("baseline", "기준 (지금 설명)"), ("after-1", "수정 후 1차"), ("after-2", "수정 후 2차"),
               ("after-3", "수정 후 3차"), ("recheck", "다시 재기 (확인용)")]
# "고칠 방법" 버튼 → 실행기 작업 종류
FIX_ACTIONS = {"fix_apply": "apply_line", "fix_propose": "propose", "fix_evaluate": "evaluate_try", "fix_commit": "commit_line"}
SKILL_TABS = [("results", "결과"), ("run", "평가 실행"), ("cases", "테스트 요청"), ("improve", "개선 기록")]
EVAL_SCOPES = [("all", "전체 요청"), ("failed", "지금 보는 결과에서 틀린 요청만")]
SAME_SKILL = "same"  # 테스트 요청 추가: 기대 스킬 = 시험하는 스킬


def _short(skill):
    """esports-dev:local-up → local-up"""
    return (skill or "").split(":")[-1]


# dev-workflow/plugins/esports-dev/skills 에 있는 스킬. 스킬을 더하거나 빼면 같이 고친다
CURRENT_SKILLS = ["esports-dev:add-endpoint", "esports-dev:add-stage", "esports-dev:import-game", "esports-dev:local-up"]


def skills(request):
    """스킬별 사용 기록과 선택 평가 결과, 틀린 요청 목록, 평가 실행."""
    batch, skill = request.GET.get("batch") or None, request.GET.get("skill") or None
    compare = request.GET.get("compare") or None
    tab = request.GET.get("tab") if request.GET.get("tab") in dict(SKILL_TABS) else "results"
    try:
        data = api.get_skills(batch, compare)
        # 지금 플러그인에 있는 스킬만 (지운 스킬의 예전 평가 기록은 숨김, 데이터는 그대로)
        data["skills"] = [x for x in data["skills"] if x["skill"] in CURRENT_SKILLS]
        tries = api.list_improve_tries(skill)
        fixes = {f["case_id"]: f for f in api.list_fixes() if f.get("skill", "esports-dev:") in CURRENT_SKILLS or not str(f.get("skill", "")).startswith("esports-dev:")}
        all_tries = tries if not skill else api.list_improve_tries()
        cases = api.get_skill_evals(data["batch"], skill) if data["batch"] else []
        cases = [c for c in cases if c.get("skill") in CURRENT_SKILLS]
        jobs = api.list_eval_jobs()
        all_cases = [c for c in api.list_eval_cases() if c.get("skill") in CURRENT_SKILLS]
    except ApiError as e:
        return _error(request, e)
    for s in data["skills"]:
        s["name"] = _short(s["skill"])
        if s["eval"] and s["eval"]["recall"] is not None:
            s["eval"]["recall_width"] = round(s["eval"]["recall"] * 100)
        a, b = (s["eval"] or {}).get("recall"), (s["compare"] or {}).get("recall")
        s["recall_diff"] = None if a is None or b is None else round((a - b) * 100)
        s["compare_width"] = None if b is None else round(b * 100)
    for t in tries:
        t["name"] = _short(t["skill"])
    for c in cases:
        c["expect_name"] = _short(c["expect"]) or "스킬 없음"
        c["bad"] = c["miss"] + c["wrong"]
        c["did_text"] = ", ".join(f"{_short(d['name'])} {d['count']}번" for d in c["did"])
        # 틀린 실행에서 한 일: 고른 스킬 이름이나 첫 도구 이름 (괄호 없이). 스킬을 고른 경우 입력은 스킬 이름뿐이라 숨긴다
        c["did_names"] = ", ".join(_short(d["name"]).strip("()") for d in c["did"])
        c["inputs"] = [x for x in c.get("inputs") or [] if not x.startswith("esports-dev:")]
        c["fix"] = fixes.get(c["id"])
        if c["fix"]:
            f = c["fix"]
            f["skill_name"], f["others_text"] = _short(f["skill"]), ", ".join(f.get("others") or [])
            # 그 스킬의 가장 최근 설명 개선 시도 (수정안만 받았거나, 받아 둔 수정안을 평가한 결과)
            f["latest_try"] = next((t for t in all_tries if t["skill"] == f["skill"] and not t.get("invalid")), None)
    known = sorted({c["skill"] for c in all_cases} | {s["skill"] for s in data["skills"]})
    added = [c for c in all_cases if c["origin"] == "ui"]
    for c in added:
        c["skill_name"], c["expect_name"] = _short(c["skill"]), _short(c["expect"]) or "스킬 없음"
    job = data["job"]
    last = next((j for j in jobs if j["status"] not in ("queued", "running")), None)
    for j in (job, last):
        if j:
            j["status_label"] = JOB_STATUS_LABELS.get(j["status"], j["status"])
            j["skills_text"] = ", ".join(j["skills"]) or "전체"
    return render(request, "web/skills.html", {
        "data": data, "totals": data["totals"], "cases": cases, "skill": skill, "skill_name": _short(skill),
        "job": job, "last_job": last, "models": EVAL_MODELS, "repeats": EVAL_REPEATS,
        "cases_per_skill": CASES_PER_SKILL, "error": request.GET.get("error"),
        "skill_options": [(s, _short(s)) for s in known], "repos": EVAL_REPOS, "added": added,
        "labels": EVAL_LABELS, "same_skill": SAME_SKILL, "scopes": EVAL_SCOPES, "tries": tries,
        "compare": data.get("compare"), "runner": data.get("runner") or {},
        "case_count": len(all_cases), "tab": tab, "tabs": SKILL_TABS,
        "has_usage": bool(data["totals"].get("usage_calls")),
        "compare_accuracy": _compare_accuracy(data),
        # 탭을 바꿔도 보던 결과 이름·비교·스킬을 유지한다
        "keep": urlencode({k: v for k, v in (("batch", batch), ("compare", compare), ("skill", skill)) if v}),
        "query": urlencode({"batch": data["batch"]}) if batch else ""})


def _compare_accuracy(data):
    """비교할 결과의 스킬별 집계로 전체 재현율 차이를 낸다 (지금 결과 - 비교 결과, %p). 없으면 None."""
    pairs = [(s["eval"], s["compare"]) for s in data["skills"] if s.get("eval") and s.get("compare")]
    now = [e for e, _ in pairs if e["should"]]
    before = [c for _, c in pairs if c["should"]]
    if not now or not before:
        return None
    rate = lambda xs: sum(x["hit"] for x in xs) / sum(x["should"] for x in xs)
    return round((rate(now) - rate(before)) * 100)


@require_POST
def skills_action(request):
    """평가 실행 요청 / 중지, 테스트 요청 추가 / 정답 바꾸기 / 빼기 → 스킬 화면으로 돌아간다."""
    f = request.POST
    try:
        if f.get("action") == "cancel":
            api.cancel_eval_job(f.get("job_id"))
        elif f.get("action") in FIX_ACTIONS:
            kind = FIX_ACTIONS[f["action"]]
            params = {k: f.get(k, "") for k in ("repo", "skill", "line", "try", "baseline") if f.get(k)}
            if kind == "evaluate_try":
                params["try"] = int(params.get("try") or 0)
            case_ids = [f["case_id"]] if kind == "apply_line" and f.get("case_id") else []
            api.create_eval_job(kind, [], 1, f.get("model", "sonnet"), case_ids, kind=kind, params=params)
        elif f.get("action") in ("runner_on", "runner_off"):
            api.set_eval_runner(f.get("action") == "runner_on")
        elif f.get("action") in ("edit_case", "remove_case"):
            api.update_eval_case(f.get("case_id", ""), expect=f.get("expect", ""),
                                 remove=f.get("action") == "remove_case")
        elif f.get("action") == "add_case":
            skill = f.get("skill", "")
            expect = skill if f.get("expect") == SAME_SKILL else f.get("expect", "")
            api.create_eval_case({"skill": skill, "expect": expect, "kind": "should" if expect == skill else "should_not",
                                  **{k: f.get(k, "") for k in ("split", "repo", "prompt")}})
        else:
            model = f.get("model", "sonnet")
            if f.get("label") not in dict(EVAL_LABELS):
                raise ValueError
            case_ids = []
            if f.get("scope") == "failed":  # 지금 보는 결과(source)에서 틀린 적 있는 요청만 다시 돌린다
                failed = api.get_skill_evals(f.get("source") or None, f.get("skill") or None, "failed")
                case_ids = [c["id"] for c in failed]
                if not case_ids:
                    raise ApiError("다시 돌릴 틀린 요청이 없습니다", 400)
            api.create_eval_job(f"{f['label']}-{model}", [f["skill"]] if f.get("skill") else [],
                                int(f.get("repeat") or 1), model, case_ids)
    except (ApiError, ValueError) as e:
        return redirect(f"/skills/?{urlencode({'error': getattr(e, 'message', '입력값이 올바르지 않습니다')})}")
    back = f.get("back", "")
    return redirect(back if back.startswith("/skills/") else "skills")  # 보던 탭·결과 이름·스킬 그대로


# ---------------------------------------------------------------- 드라마 등장인물 (TMDB)

CHARACTER_STATES = {"auto": "자동으로 맞춤", "check": "확인 필요", "none": "못 맞춤", "fixed": "고침"}


def _characters_context(game_id):
    """등장인물 탭: 영상 속 인물(analyzer 가 배우를 맞춘 사람, id char-<배우 id>)과 TMDB 출연진. 틀린 것만 고친다.

    Raises:
        ApiError: 404 외의 api 오류 (404 는 아직 얼굴 분석 전이라 탭 안에서 안내).
    """
    try:
        data = api.get_game_characters(game_id)
    except ApiError as e:
        if e.status != 404:
            raise
        data = None
    every = (data or {}).get("faces", [])
    # 배우를 맞춘 얼굴만 보인다 (못 맞춘 얼굴은 엑스트라·흐린 얼굴이 대부분이라 숨김). 많이 나온 순
    faces = sorted((f for f in every if f.get("cast")), key=lambda f: -(f.get("scene_count") or 0))
    for f in faces:
        f["state_label"] = CHARACTER_STATES.get(f.get("state"), f.get("state"))
    counts = [(label, sum(1 for f in faces if f.get("state") == k)) for k, label in CHARACTER_STATES.items()]
    return {"data": data, "faces": faces, "hidden": len(every) - len(faces), "counts": [c for c in counts if c[1]],
            "cast": (data or {}).get("cast", [])}


def characters(request, game_id):
    """예전 등장인물 화면 주소 → 영상 상세의 등장인물 탭."""
    return redirect(f"/games/{game_id}/?tab=characters")


@require_POST
def character_fix(request, game_id, face_id):
    """얼굴 하나의 배우를 맞아요(확정)·바꾸기(출연진에서 고르기)."""
    try:
        api.review_character(game_id, face_id, request.POST.get("cast_id") or None)
    except ApiError as e:
        return redirect(f"/games/{game_id}/?" + urlencode({"tab": "characters", "msg": e.message}))
    return redirect(f"/games/{game_id}/?tab=characters")
