"""추천 장면 탭 (?tab=shorts) · 숏폼 만들기 탭 (?tab=make) · 숏폼 상태·지우기."""
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from .. import api_client as api
from ..api_client import ApiError
from .common import SHORT_STATUS_LABELS, _genre_defs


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
    ctx.update(events=events, scenes=scenes)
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
    last_clip = None
    for v in post.getlist("clip"):
        eid, clip, replay = (v.split("|") + ["", "", ""])[:3]
        if (s := _span(clip)):
            ids += [int(eid)] if eid.isdigit() else []
            if last_clip is not None and last_clip["start_sec"] <= s["start_sec"] <= last_clip["end_sec"]:
                last_clip["end_sec"] = max(last_clip["end_sec"], s["end_sec"])  # 같은 한타처럼 겹치는 클립은 이어서 한 번만
                continue
            segments.append(s)
            last_clip = s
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
    """숏폼 만들기 탭: 추천 장면 고르기 · 장면 검색(두 장르, 18번) · 조건으로 고르기(LoL) · 인물로 만들기(드라마) · 만든 숏폼."""
    made = api.list_game_shorts(game_id)  # 렌더 중인 것은 화면이 short_status 로 따로 물어 갱신한다
    for x in made:
        x["status_label"] = SHORT_STATUS_LABELS.get(x["status"], x["status"])
    drama = game.get("genre") == "drama"
    ctx = {"shorts": made, "shorts_pending": any(x["status"] in ("queued", "rendering") for x in made),
           "events": None, "drama": drama, "preview_url": game.get("video_url"),
           "short_layout": "drama" if drama else "lol", "short_head": _short_head(game)}
    ctx.update(_search_context(game_id, game, query))  # 장면 검색은 추천 장면이 없어도 된다 (장면 목록만 있으면)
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
        ctx.update(_people_context(game_id, query))
        return ctx
    filters = {k: (query.get(k) or "").strip() for k in SHORT_FILTERS}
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
    title = f"{killers[filters['killer']].split(' (')[0]} 킬 모음" if filters["killer"] in killers else ""
    ctx.update(picked=picked, short_filters=filters,
               killer_options=sorted(killers.items()), tag_options=list(TAG_LABELS.items()),
               event_type_options=[("kill", "킬"), ("objective", "오브젝트"), ("tower", "타워")],
               compile_title=title, has_replay=any(e.get("replay") for e in picked))
    return ctx


def _group_label(group, word):
    """'teamfight-2' → '한타 2'."""
    name, _, num = group.rpartition("-")
    return f"{word(name)} {num}" if name and num.isdigit() else group


def _search_context(game_id, game, query):
    """장면 검색 (?q=): 문장 → api 18번 → 찾은 장면 체크 목록. 고른 장면은 clip "이벤트|시작~끝|" 으로 15번 숏폼."""
    q = (query.get("q") or "").strip()
    if not q:
        return {"search_q": ""}
    try:
        res = api.search_scenes(game_id, q)
    except ApiError as e:
        return {"search_q": q, "search_error": e.message}
    try:
        labels = (_genre_defs().get(game.get("genre") or "lol") or {}).get("scene_labels") or {}
    except ApiError:
        labels = {}
    word = lambda v: labels.get(v, v)
    for s in res["scenes"]:
        src = s.get("source") or {}
        s["event_id"] = src["id"] if src.get("kind") == "event" else ""
        s["who"] = ", ".join(dict.fromkeys(f'{p["name"]}' + (f' ({word(p["role"])})' if p.get("role") and word(p["role"]) else "")
                                           for p in s.get("people") or []))
        s["what"] = " · ".join(x for x in [word(s.get("action") or "")] + [word(t) for t in s.get("tags") or []] if x)
        s["length"] = s["end"] - s["start"]
    c = res["conditions"]
    chips = ([f'{p["name"]}' + (f' ({word(p["role"])})' if p.get("role") else "") for p in c["people"]]
             + [word(x) for x in [c.get("action")] + c.get("tags", []) if x]
             + ([_group_label(c["group"], word)] if c.get("group") else []) + ([f'“{c["rest"]}” (AI 가 설명을 읽고 고름)'] if c.get("rest") else []))
    return {"search_q": q, "search": res, "search_chips": chips, "search_total": sum(s["length"] for s in res["scenes"])}


PEOPLE_TARGET_SEC = 90  # 인물로 만들기 기본 체크 길이 (숏폼 한 편)


def _first_name(cast):
    """배역 이름 "이가경 / 금서희" → "이가경" (없으면 배우 이름)."""
    return ((cast or {}).get("role") or (cast or {}).get("actor") or "").split("/")[0].strip()


def _people_context(game_id, query):
    """숏폼 만들기 탭 드라마 "인물로 만들기": 인물을 고르면 그 사람이 나온 구간(23번 scenes)을 이어 붙인다.
    LoL 의 "조건으로 만들기"(킬한 선수)와 같은 자리. 등장인물 분석 전이면(404) 칸을 숨긴다. 기본은 가장 오래 나온 인물."""
    try:
        data = api.get_game_characters(game_id)
    except ApiError:  # 등장인물 전(404)이든 api 오류든 이 칸만 숨긴다 (추천 장면·만든 숏폼은 그대로 보이게)
        return {"people": None}
    people = []
    for f in data.get("faces") or []:
        scenes = [{**s, "length": s["end_sec"] - s["start_sec"]} for s in f.get("scenes") or []]
        if not f.get("cast") or not scenes:
            continue
        people.append({"id": f["id"], "name": _first_name(f["cast"]), "actor": f["cast"].get("actor"), "scenes": scenes,
                       "total": sum(s["end_sec"] - s["start_sec"] for s in scenes)})
    people.sort(key=lambda p: -p["total"])
    who = (query.get("who") or "").strip()
    picked = next((p for p in people if p["id"] == who), None) or (people[0] if people else None)
    if picked:  # 기본 체크는 앞에서부터 PEOPLE_TARGET_SEC 까지 (전부 체크하면 주인공은 수십 분짜리가 된다). 첫 구간은 항상
        used = 0.0
        for s in picked["scenes"]:
            s["checked"] = used == 0 or used + s["length"] <= PEOPLE_TARGET_SEC
            used += s["length"] if s["checked"] else 0
    return {"people": people, "person": picked, "person_open": bool(who),
            "person_title": f"{picked['name']} 장면 모음"[:30] if picked else ""}


def _people(chars):
    """드라마 추천 장면에 나온 인물 → "가경 · 태웅 외 2명" (배역 이름 "이가경 / 금서희" 는 앞 이름만). 없으면 "-"."""
    names = [(c.get("role") or c.get("actor") or "").split("/")[0].strip() for c in chars or []]
    names = [n for n in names if n]
    if not names:
        return "-"
    return " · ".join(names[:2]) + (f" 외 {len(names) - 2}명" if len(names) > 2 else "")
