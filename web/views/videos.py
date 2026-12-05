"""영상 목록 · 올리기 · 상세(탭 나누기) · 분석 실행, 시작 화면(/)·타이틀 화면(/intro/)."""
import json

from django.http import HttpResponseRedirect
from django.shortcuts import redirect, render
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from .. import api_client as api
from ..api_client import ApiError
from .common import _error, GAME_STATUS_LABELS, ROLE_LABELS, GAME_TABS, OLD_TABS, stage_label, stage_note, _genre, _genre_defs, genre_list, upload_default
from .cuts import _cut_source, _cuts_context
from .shorts import _shorts_context, _short_segments, _make_context
from .characters import _characters_context, CHARACTER_STATES


def game_new(request):
    """영상 올리기. 장르마다 탭(?genre=)이 따로 있고, 탭마다 받는 정보(장르 정의 form)와 분석 단계가 다르다.
    폼에는 고른 탭의 칸만 있어서 다른 장르 정보가 같이 가지 않는다."""
    try:
        genre_defs = _genre_defs()
    except ApiError as e:
        return _error(request, e)
    genre = request.POST.get("genre") or request.GET.get("genre") or upload_default(genre_defs)
    if genre not in genre_defs:
        genre = upload_default(genre_defs)
    spec = genre_defs[genre].get("form") or {"fields": [], "note": ""}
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
    """분석 실행 / 중지 / 숏폼 만들기 → 영상 상세로 돌아간다."""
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
            return redirect(f"/videos/{game_id}/?tab=make")
    except ApiError as e:
        tab = {"tab": "make"} if action == "short" else {}
        return redirect(f"/videos/{game_id}/?" + urlencode({**tab, "msg": e.message}))
    return redirect("game", game_id=game_id)
def games(request):
    try:
        items = api.list_games()
    except ApiError as e:
        return _error(request, e)
    for g in items:
        _genre(g)
    pick = request.GET.get("genre", "")
    chips = [("", "전체", len(items))] + [(k, label, n) for k, label, _ in genre_list()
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

    목록 엔드포인트(GET /games)에는 이 값이 없어서 영상마다 상세·대사·숏폼을 따로 부른다 (영상 수가 적을 때만 괜찮음).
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


SPEAKER_SOURCES = {"human": "사람", "voice": "목소리", "face": "얼굴"}


def _voice_context(game_id, all_lines, game):
    """드라마 검수 탭: 말한 사람 고르기 목록(출연진)과 목소리 묶음 (묶음마다 대사 수·이름(목소리 단계가 붙인 이름 또는 모름)).
    묶음 이름은 고른 컷 칸에서 그 컷의 묶음 대사에 말한 사람을 저장하고 "목소리 다시 정리"(9번 voice, 지문은 다시 안 뽑아 몇 초)로
    묶음 전체에 퍼뜨린다. 이름이 붙은 비율(voice_stats)은 위 요약 줄에."""
    try:
        chars = api.get_game_characters(game_id)
    except ApiError:
        chars = {}
    cast = [c for c in (chars.get("cast") or []) if c.get("char_id")]
    names = {c["char_id"]: (c.get("role") or c.get("actor") or "").split("/")[0].strip() for c in cast}
    groups = {}
    for ln in all_lines:
        s = ln.get("screen") or {}
        ln["speaker_label"] = names.get((s.get("speaker") or {}).get("id")) if s.get("speaker") else None
        ln["speaker_source_label"] = SPEAKER_SOURCES.get(s.get("speaker_source") or "")
        ln["human_speaker"] = (ln.get("review") or {}).get("speaker")
        g = s.get("voice_group")
        if g is None:
            continue
        x = groups.setdefault(g, {"id": g, "lines": [], "speaker": None})
        x["lines"].append(ln)
        if s.get("speaker_source") in ("voice", "human") and s.get("speaker"):
            x["speaker"] = s["speaker"]["id"]
    out = []
    for g in sorted(groups.values(), key=lambda x: -len(x["lines"])):
        g["size"] = len(g["lines"])
        g["name"] = names.get(g["speaker"]) if g["speaker"] else None
        g["samples"] = sorted(g["lines"], key=lambda ln: -(ln["end_sec"] - ln["start_sec"]))[:3]
        out.append(g)
    voice_done = any(s["stage"] == "voice" and s["status"] == "done" for s in game["stages"])
    # 이름이 붙은 비율 (정확도 아님). analyzer scripts/voice_stats.py 와 같은 값
    named = [ln for ln in all_lines if ln["speaker_label"]]
    by_source = {label: sum(1 for ln in named if ln["speaker_source_label"] == label) for label in SPEAKER_SOURCES.values()}
    voice_stats = {"groups": len(out), "named_groups": sum(1 for g in out if g["name"]), "lines": len(all_lines),
                   "named_lines": len(named), "by_source": [(k, n) for k, n in by_source.items() if n]}
    return {"voice_stats": voice_stats, "cast_options": [(c["char_id"], f"{names[c['char_id']]} ({c.get('actor')})") for c in cast],
            "voice_groups": out, "voice_done": voice_done, "voice_unknown": sum(1 for g in out if not g["name"]),
            "faces": _review_faces(chars.get("faces") or [], names), "cast_ids": {c["char_id"]: c["id"] for c in cast if c.get("id")}}


def _review_faces(faces, names):
    """검수 탭 "이 컷의 얼굴" 재료: 얼굴 묶음마다 지금 배우·상태와 장면별 얼굴 사진 (23번 faces · samples).
    배우는 묶음 단위로 고친다 (24번, 묶음 전체가 바뀜)."""
    out = []
    for f in faces:
        c = f.get("cast") or {}
        out.append({"id": f["id"], "cast_id": c.get("id"), "name": names.get(c.get("char_id")) or c.get("role"),
                    "state": f.get("state"), "state_label": CHARACTER_STATES.get(f.get("state"), f.get("state")),
                    "thumb": f.get("thumb_url"),
                    "samples": [{"t": s["t"], "thumb": s.get("thumb_url")} for s in f.get("samples") or [] if s.get("t") is not None]})
    return out


def _review_context(game_id, game):
    """검수 탭: 컷(장면 전환) + 대사를 한 화면에서. 컷을 고르면 그 컷 구간의 대사만 보이고, 컷 · 대사 모두 통과 · 불통 (12-04).
    컷이 없으면(segments 안 돌림) 영상 전체를 한 컷으로, 대사가 없으면(asr 안 돌림) 컷만."""
    done = {s["stage"] for s in game["stages"] if s["status"] == "done"}
    seg, reviews = {"segments": [], "transitions": []}, None
    if "segments" in done:
        reviews = api.get_cut_reviews(game_id)  # 원래 전환(transitions) + 검수
        seg = _cut_source(api.get_game_analysis(game_id), reviews.get("transitions"))
    all_lines = api.get_game_lines(game_id) if "asr" in done else []
    voice = _voice_context(game_id, all_lines, game) if game.get("genre") == "drama" and all_lines else {}
    ctx = _cuts_context(game, seg, reviews, lines=all_lines, cast=voice.get("cast_options"))
    ctx.update(voice)
    if voice:  # 고른 컷 칸의 "이 컷의 얼굴" · "이 컷의 목소리" (12-04, 아래 묶음 상자는 뺌)
        ctx["cuts"]["groups"] = {str(g["id"]): {"name": g["name"], "speaker": g["speaker"], "size": g["size"]} for g in voice["voice_groups"]}
        ctx["cuts"]["voice_done"] = voice["voice_done"]
        ctx["cuts"]["faces"] = voice["faces"]
        ctx["cuts"]["cast_ids"] = voice["cast_ids"]
        ctx["cuts"]["face_states"] = CHARACTER_STATES
        ctx["cuts"]["face_url"] = f"/videos/{game_id}/characters/0/"  # 0 자리에 얼굴 id
    return ctx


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
def _game_tabs(game):
    """이 영상 장르에 맞는 탭 [(탭, 이름)]: 장르 정의 tabs 중 필요한 단계가 있는 것 (정의를 못 받으면 단계로만)."""
    have = {s["stage"] for s in game["stages"]}
    try:
        allowed = (_genre_defs().get(game.get("genre") or "lol") or {}).get("tabs")
    except ApiError:
        allowed = None
    if allowed is not None:  # 예전 장르 정의(cuts · lines)도 검수 탭으로
        allowed = {OLD_TABS.get(k, k) for k in allowed}
    return [(k, label) for k, label, need in GAME_TABS
            if (allowed is None or k in allowed)
            and (need is None or (need in have if isinstance(need, str) else bool(have & set(need))))]


def game_detail(request, game_id):
    try:
        game = api.get_game(game_id)
    except ApiError as e:
        return _error(request, e)
    tabs = _game_tabs(game)
    tab = request.GET.get("tab", "")
    tab = OLD_TABS.get(tab, tab)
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
           "run_stages": genre_def["run_stages"] if genre_def else [],
           "apply_labels": [stage_label(x, game["genre"]) for x in (genre_def or {}).get("apply_stages") or []], "stages_done": sum(1 for s in game["stages"] if s["status"] == "done"),
           "current_no": next((i for i, s in enumerate(game["stages"], 1) if s["status"] == "running"), None),
           "done_stages": {s["stage"] for s in game["stages"] if s["status"] == "done"},
           # 분석 단계 줄 (12-04 다크 개편: 접힌 한 줄 요약 + 펼치면 단계별 시간)
           "stages_sec": sum(s.get("elapsed_sec") or 0 for s in game["stages"]),
           "stages_failed": sum(1 for s in game["stages"] if s["status"] == "failed")}
    if game["progress"]:
        game["progress"]["label"] = stage_label(game["progress"]["current_stage"], game["genre"]) if game["progress"]["current_stage"] else "준비 중"
    try:
        if tab == "review":
            ctx.update(_review_context(game_id, game))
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
    return render(request, "web/landing.html", {"tiles": tiles, "recent": recent, "genres": genre_list()})


def intro(request):
    """타이틀 화면: 서비스 이름·한 줄 소개 + 가장 최근에 분석을 마친 영상의 추천 장면 1~3위 (14번).
    분석된 영상이 없거나 api 가 안 되면 그림 없이 글만 보인다."""
    hero = None
    try:
        gid = _latest_game_id()
        if gid:
            hero = _intro_game(gid)
            hero["top"] = hero["scenes"][:3]
    except ApiError:
        hero = None
    return render(request, "web/intro.html", {"hero": hero})


def old_games_url(request, rest):
    """예전 ui 주소 /games/... → /videos/... (12-01). 307 이라 POST 는 POST 그대로 간다
    (주소를 바꾸기 전에 열어 둔 화면의 저장 요청이 302 로 GET 이 되어 405 가 나지 않게)."""
    url = f"/videos/{rest}"
    if request.META.get("QUERY_STRING"):
        url += "?" + request.META["QUERY_STRING"]
    return HttpResponseRedirect(url, status=307)
