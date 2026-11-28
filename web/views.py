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
                "asr": "받아쓰기", "timeline": "이벤트", "context": "바디", "shorts": "숏폼 후보", "evaluate": "평가"}
ROLE_LABELS = {"top": "탑", "jungle": "정글", "mid": "미드", "bot": "원딜", "support": "서포터"}
JSON_STAGES = ["asr", "roi_ocr", "timeline", "segments", "preprocess"]
GAME_TABS = [("lines", "대사 검수"), ("cuts", "컷"), ("shorts", "숏폼"), ("json", "원본 JSON")]
# segments 단계의 장면 종류 (analyzer pipeline/screen/rules.py). 없으면 규칙이 없는 레이아웃이라 모름
CUT_KIND_LABELS = {"live": "경기", "replay": "리플레이", "postgame": "경기 후", "countdown": "카운트다운",
                   "draft": "밴픽", "break": "쉬는 시간"}
SHORT_STATUS_LABELS = {"queued": "대기 중", "rendering": "렌더 중", "done": "완료", "failed": "실패"}
LINE_FILTERS = [("", "전체"), ("unreviewed", "미검수 (X)"), ("edited", "고친 대사")]


RUN_STAGES = [("header", "경기 정보 (op.gg, 경기·세트가 있을 때)"), ("preprocess", "전처리"), ("segments", "화면 종류 (경기·하이라이트·쉬는 시간, LCK)"), ("roi_ocr", "화면 OCR"), ("asr", "받아쓰기"), ("timeline", "이벤트 (op.gg, 화면 OCR 뒤)"), ("context", "바디 (이벤트 뒤)"), ("shorts", "숏폼 후보 (받아쓰기·바디 뒤)")]
def game_new(request):
    error = None
    if request.method == "POST":
        f = request.POST
        body = {"video": f.get("video"), "title": f.get("title"), "language": f.get("language", "ko"),
                "stages": f.getlist("stages") or None}
        if f.get("match") or f.get("set"):
            body.update(match=f.get("match"), set=f.get("set"))
        try:
            game = api.create_game(body)
            return redirect("game", game_id=game["id"])
        except ApiError as e:
            error = e.message
    try:
        sources = api.list_sources()
    except ApiError as e:
        return _error(request, e)
    return render(request, "web/game_new.html", {"sources": sources, "error": error, "run_stages": RUN_STAGES,
                                                 "form": request.POST if request.method == "POST" else None})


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
            return redirect(f"/games/{game_id}/?tab=shorts")
    except ApiError as e:
        tab = {"tab": "shorts"} if action == "short" else {}
        return redirect(f"/games/{game_id}/?" + urlencode({**tab, "msg": e.message}))
    return redirect("game", game_id=game_id)


def games(request):
    try:
        items = api.list_games()
    except ApiError as e:
        return _error(request, e)
    for g in items:
        g["status_label"] = GAME_STATUS_LABELS.get(g["analyze_status"], g["analyze_status"])
        _card(g)
    any_running = any(g["analyze_status"] == "running" for g in items)
    return render(request, "web/games.html", {"games": items, "any_running": any_running})


def _card(g):
    """세트 카드에 쓸 진행 상황: 단계, 경기 정보, 검수 수, 다음에 할 일.

    목록 엔드포인트(GET /games)에는 이 값이 없어서 세트마다 상세와 대사를 따로 부른다 (세트 수가 적을 때만 괜찮음).
    """
    try:
        detail = api.get_game(g["id"])
    except ApiError:
        return
    g["match"] = detail.get("match")
    g["stages"] = [{**x, "label": STAGE_LABELS.get(x["stage"], x["stage"])} for x in detail["stages"]]
    g["stages_done"] = sum(1 for x in g["stages"] if x["status"] == "done")
    if detail.get("progress"):
        g["progress_label"] = STAGE_LABELS.get(detail["progress"].get("current_stage") or "", "준비 중")
    g["counts"] = None
    if any(x["stage"] == "asr" and x["status"] == "done" for x in detail["stages"]):
        try:
            lines = api.get_game_lines(g["id"])
        except ApiError:
            lines = []
        reviewed = sum(1 for x in lines if (x["review"] or {}).get("reviewed"))
        g["counts"] = {"all": len(lines), "reviewed": reviewed,
                       "edited": sum(1 for x in lines if (x["review"] or {}).get("text")),
                       "review_pct": round(reviewed * 100 / len(lines)) if lines else 0}
    # 다음에 할 일 한 줄
    if g["analyze_status"] == "running":
        g["next"] = f"분석 중: {g.get('progress_label', '준비 중')}"
    elif g["analyze_status"] == "failed":
        g["next"] = "실패한 단계를 다시 실행하세요"
    elif not g["counts"]:
        g["next"] = "받아쓰기가 끝나면 검수할 수 있어요"
    elif g["counts"]["reviewed"] < g["counts"]["all"]:
        g["next"] = f"대사 검수 {g['counts']['all'] - g['counts']['reviewed']}줄 남음"
    else:
        g["next"] = "검수를 마쳤어요"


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


def game_detail(request, game_id):
    tab = request.GET.get("tab", "lines")
    if tab not in dict(GAME_TABS):
        tab = "lines"
    try:
        game = api.get_game(game_id)
    except ApiError as e:
        return _error(request, e)
    for s in game["stages"]:
        s["label"] = STAGE_LABELS.get(s["stage"], s["stage"])
    ctx = {"game": game, "tab": tab, "tabs": GAME_TABS, "roster": _roster(game["match"]),
           "status_label": GAME_STATUS_LABELS.get(game["analyze_status"], game["analyze_status"]),
           "running": game["analyze_status"] == "running", "msg": request.GET.get("msg"),
           "run_stages": RUN_STAGES,
           "done_stages": {s["stage"] for s in game["stages"] if s["status"] == "done"}}
    if game["progress"]:
        game["progress"]["label"] = STAGE_LABELS.get(game["progress"]["current_stage"] or "", "준비 중")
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
            ctx.update(_cuts_context(game, api.get_game_analysis(game_id, "segments")["result"],
                                     api.get_cut_reviews(game_id)))
        elif tab == "shorts":
            ctx.update(_shorts_context(game_id, game, request.GET))
        else:
            stage = request.GET.get("stage", "asr")
            if stage not in JSON_STAGES:
                stage = "asr"
            ctx.update(stage=stage, json_stages=JSON_STAGES,
                       raw=json.dumps(api.get_game_analysis(game_id, stage), ensure_ascii=False, indent=1))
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


def _short_segments(post) -> tuple[list[dict], list[int]]:
    """숏폼 폼 → (구간 목록, 이벤트 번호). 값은 "시작~끝" 또는 "이벤트|시작~끝|리플레이 시작~끝"."""
    def span(text):
        a, _, b = (text or "").partition("~")
        try:
            return {"start_sec": float(a), "end_sec": float(b)}
        except ValueError:
            return None
    segments, ids = [], []
    for v in post.getlist("seg_full" if post.get("full") == "1" else "seg"):
        if (s := span(v)):
            segments.append(s)
    with_replay = post.get("with_replay") == "1"
    for v in post.getlist("clip"):
        eid, clip, replay = (v.split("|") + ["", "", ""])[:3]
        if (s := span(clip)):
            segments.append(s)
            ids += [int(eid)] if eid.isdigit() else []
        if with_replay and (r := span(replay)) and r not in segments:
            segments.append(r)
    return segments, ids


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


def _shorts_context(game_id, game, query):
    """숏폼 탭: 추천 장면, 조건으로 고른 이벤트 클립, 만든 숏폼. 끝나지 않은 숏폼은 17번으로 상태를 갱신한다."""
    shorts = api.list_game_shorts(game_id)
    shorts = [api.get_short(x["id"]) if x["status"] in ("queued", "rendering") else x for x in shorts]
    for x in shorts:
        x["status_label"] = SHORT_STATUS_LABELS.get(x["status"], x["status"])
    filters = {k: (query.get(k) or "").strip() for k in SHORT_FILTERS}
    q = (query.get("q") or "").strip()
    try:
        body = api.get_game_events(game_id)
    except ApiError as e:
        if e.status != 404:
            raise
        body = None  # 이벤트 단계를 아직 안 돌림
    ctx = {"shorts": shorts, "shorts_pending": any(x["status"] in ("queued", "rendering") for x in shorts),
           "events": None, "short_filters": filters, "preview_url": game.get("video_url"), "short_q": q}
    if body is None:
        return ctx
    parsed = api.parse_short_query(game_id, q) if q else None
    if parsed:  # 요청 글을 LLM 이 조건으로 바꾼 것 → 비어 있는 선택칸을 채운다 (직접 고른 값이 먼저)
        for k, v in (parsed.get("filter") or {}).items():
            if k in filters and not filters[k]:
                filters[k] = v
        ctx["short_query"] = parsed
    events = [_decorate(e) for e in body["events"]]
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
    by_id = {e["id"]: e for e in events}
    for s in body.get("scenes") or []:
        s["events"] = [by_id.get(x["id"], _decorate(x)) for x in s["events"]]
    title = (parsed or {}).get("title") or (f"{killers[filters['killer']].split(' (')[0]} 킬 모음"
                                             if filters["killer"] in killers else "")
    ctx.update(events=events, picked=picked, scenes=body.get("scenes") or [],
               killer_options=sorted(killers.items(), key=lambda kv: kv[0]), tag_options=list(TAG_LABELS.items()),
               event_type_options=[("kill", "킬"), ("objective", "오브젝트"), ("tower", "타워")],
               compile_title=title, has_replay=any(e.get("replay") for e in picked))
    return ctx


# ---------------------------------------------------------------- Claude Code 스킬 사용·선택 평가

JOB_STATUS_LABELS = {"queued": "대기 중", "running": "실행 중", "done": "완료", "failed": "실패", "cancelled": "중지됨"}
EVAL_MODELS = ["sonnet", "haiku"]
EVAL_REPEATS = [1, 2, 3]
CASES_PER_SKILL = 12  # dev-workflow evals/cases: 스킬마다 요청 12개 (화면에서 추가하면 늘어난다)
EVAL_REPOS = ["esports-analyzer", "esports-api", "esports-ui"]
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


def skills(request):
    """스킬별 사용 기록과 선택 평가 결과, 틀린 요청 목록, 평가 실행."""
    batch, skill = request.GET.get("batch") or None, request.GET.get("skill") or None
    compare = request.GET.get("compare") or None
    tab = request.GET.get("tab") if request.GET.get("tab") in dict(SKILL_TABS) else "results"
    try:
        data = api.get_skills(batch, compare)
        tries = api.list_improve_tries(skill)
        fixes = {f["case_id"]: f for f in api.list_fixes()}
        all_tries = tries if not skill else api.list_improve_tries()
        cases = api.get_skill_evals(data["batch"], skill) if data["batch"] else []
        jobs = api.list_eval_jobs()
        all_cases = api.list_eval_cases()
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
