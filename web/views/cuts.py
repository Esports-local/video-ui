"""검수 탭 (?tab=review)의 컷 쪽 + 컷 검수 저장. 타임라인·재생·키는 static/web/cuts.js."""
import json

from django.http import JsonResponse
from django.views.decorators.http import require_POST

from .. import api_client as api
from ..api_client import ApiError
from .common import CUT_KIND_LABELS, _genre_defs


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
    """고친 컷 · 대사를 숏폼에 반영: 장르 정의 apply_stages 를 다시 돌린다 (9번, api 가 검수 전체 review 를 같이 넘기고
    analyzer 가 그것을 적용한 analyzer.json 을 뒤 단계가 읽는다, 12-06).
    LoL context · shorts (구간 → 숏폼 후보), 드라마 vlm · highlights (컷 설명 · 추천 장면 경계)."""
    def run():
        genre = api.get_game(game_id).get("genre") or "lol"
        stages = (_genre_defs().get(genre) or {}).get("apply_stages")
        if not stages:
            raise ApiError("이 장르는 컷 수정을 반영할 단계가 없습니다", 400)
        return api.analyze_game(game_id, stages)
    return _cut_json(run)


def _cut_source(data, transitions=None):
    """analyzer.json + 원래 전환(19번 transitions) → 컷 탭 재료 {segments, transitions}.
    장면은 사람이 고친 컷이 반영되기 전 원래 구간으로 만든다 (analyzer.json 의 컷은 사람이 컷을 합치거나 더한 뒤라
    전환과 맞지 않을 수 있다, 코드 리뷰 12-01).
    - LoL: 전환마다 붙은 앞뒤 구간(before·after, 화면 종류·경기 시간 포함)
    - 드라마 (analyzer.json 3.5.0): 전환 시각 사이를 영상 범위(header.video.range) 안에서 잇는다
    - 둘 다 아니면(옛 LoL) analyzer.json 컷으로 만들고 전환은 시각으로 붙인다
    transitions 를 안 주면 analyzer.json header.transitions (옛 결과)."""
    h = data.get("header") or {}
    if transitions is None:
        transitions = h.get("transitions") or []
    if any(tr.get("before") or tr.get("after") for tr in transitions):
        by_start = {}
        for tr in transitions:
            for side, key in (("before", "transition_out"), ("after", "transition_in")):
                s = tr.get(side)
                if s:
                    row = by_start.setdefault(s["start_sec"], {k: s.get(k) for k in ("start_sec", "end_sec", "kind", "game_start", "game_end")})
                    row[key] = tr["id"]
        return {"segments": [by_start[k] for k in sorted(by_start)], "transitions": transitions}
    rng = (h.get("video") or {}).get("range")
    if rng:
        rows, cursor, prev = [], rng["from_sec"], None

        def add(end, out_id):
            row = {"start_sec": cursor, "end_sec": end, "kind": None, "game_start": None, "game_end": None}
            row.update({k: v for k, v in (("transition_in", prev), ("transition_out", out_id)) if v is not None})
            rows.append(row)
        for tr in sorted(transitions, key=lambda t: t["start_sec"]):
            if tr["start_sec"] > cursor:
                add(tr["start_sec"], tr["id"])
            cursor, prev = max(cursor, tr["end_sec"]), tr["id"]
        if rng["to_sec"] > cursor:
            add(rng["to_sec"], None)
        return {"segments": rows, "transitions": transitions}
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


def _line_json(ln):
    """검수 탭 스크립트에 넘길 대사 하나. verdict 는 api 가 준 값 (예전 O 는 통과)."""
    review = ln.get("review") or {}
    s = ln.get("screen") or {}
    added = ln.get("added_id")  # 사람이 추가한 대사 (26번): id 가 없어 "a<추가 id>" 로 부른다
    # 시간은 사람이 고친 것이 있으면 그것 (asr_start/asr_end 는 ASR 시간, 되돌리기용)
    start = review.get("start_sec") if review.get("start_sec") is not None else ln["start_sec"]
    end = review.get("end_sec") if review.get("end_sec") is not None else ln["end_sec"]
    return {"id": ln["id"] if ln.get("id") is not None else f"a{added}", "added": added,
            "start_sec": start, "end_sec": end, "asr_start": ln["start_sec"], "asr_end": ln["end_sec"],
            "removed": bool(review.get("removed")), "merged_into": review.get("merged_into"), "text": ln["text"],
            "fixed": review.get("text"), "language": ln.get("language"), "verdict": review.get("verdict") or ("pass" if review.get("reviewed") else None),
            "subtitle": ln.get("subtitle"), "speaker": ln.get("speaker_label"), "speaker_src": ln.get("speaker_source_label"),
            "human_speaker": review.get("speaker"), "group": s.get("voice_group"), "game_time": s.get("game_time")}


def _line_summary(lines):
    v = [x["verdict"] for x in lines]
    return {"total": len(lines), "pass": v.count("pass"), "fail": v.count("fail"), "fixed": sum(1 for x in lines if x["fixed"]),
            "added": sum(1 for x in lines if x.get("added")), "removed": sum(1 for x in lines if x.get("removed"))}


def _cuts_context(game, seg, cut_reviews=None, lines=(), cast=None):
    """검수 탭. 타임라인·재생·컷 고르기·컷과 그 컷 대사의 검수는 web/cuts.js 가 한다.
    컷은 디졸브로 나누지 않는다 (디졸브 앞뒤는 한 컷, 12-04). 대사는 가장 많이 겹치는 컷에 붙는다 (cuts.js)."""
    verdicts = {r["transition_id"]: r["verdict"] for r in (cut_reviews or {}).get("reviews", [])}
    fixes = {r["transition_id"]: r.get("fix") for r in (cut_reviews or {}).get("reviews", []) if r.get("fix")}
    added = (cut_reviews or {}).get("added") or []
    segments = seg.get("segments") or []
    transitions = seg.get("transitions") or []
    lo, hi = (segments[0]["start_sec"], segments[-1]["end_sec"]) if segments else (None, None)
    line_rows = [_line_json(x) for x in lines]
    if line_rows:  # 컷이 없거나 대사가 컷 밖까지 있으면 범위를 넓힌다
        lo = min(lo if lo is not None else line_rows[0]["start_sec"], min(x["start_sec"] for x in line_rows))
        hi = max(hi if hi is not None else 0, max(x["end_sec"] for x in line_rows))
    kinds = {}
    for s in segments:
        k = s.get("kind") or "unknown"
        kinds[k] = kinds.get(k, 0) + 1
    # 스크립트에는 타임라인에 필요한 것만
    data = {"video_url": game.get("video_url"), "range": [lo, hi] if lo is not None and hi > lo else None,
            "lines": line_rows, "cast": [list(c) for c in cast or []],
            "line_url": f"/videos/{game['id']}/lines/0/review/",  # 0 자리에 대사 id
            "line_add_url": f"/videos/{game['id']}/lines/add/",
            "line_added_url": f"/videos/{game['id']}/lines/added/0/",  # 0 자리에 추가 id
            "labels": CUT_KIND_LABELS,
            "segments": [{k: s.get(k) for k in ("start_sec", "end_sec", "kind", "game_start", "game_end", "transition_in")} for s in segments],
            "transitions": [{**{k: tr.get(k) for k in ("id", "start_sec", "end_sec", "kind", "black")},
                             "verdict": verdicts.get(tr["id"]), "fix": fixes.get(tr["id"])} for tr in transitions],
            "added": [{k: a.get(k) for k in ("id", "start_sec", "end_sec", "kind")} for a in added],
            "review_url": f"/videos/{game['id']}/cuts/0/review/",  # 0 자리에 전환 id
            "add_url": f"/videos/{game['id']}/cuts/add/",
            "added_remove_url": f"/videos/{game['id']}/cuts/added/0/remove/",  # 0 자리에 추가한 전환 id
            "apply_url": f"/videos/{game['id']}/cuts/apply/",
            "game_url": f"/videos/{game['id']}/"}
    tkinds = {}
    for tr in transitions:
        tkinds[tr["kind"]] = tkinds.get(tr["kind"], 0) + 1
    summary = (cut_reviews or {}).get("summary") or {"total": len(transitions), "pass": 0, "fail": 0,
                                                      "unchecked": len(transitions), "fixed": 0, "added": 0}
    return {"cuts": data, "cut_count": len(transitions), "segment_count": len(segments),
            "cut_kinds": [(k, CUT_KIND_LABELS.get(k, "모름"), n) for k, n in kinds.items()],
            "transition_kinds": [(k, TRANSITION_LABELS.get(k, k), n) for k, n in tkinds.items()],
            "cut_summary": summary, "line_summary": _line_summary(line_rows), "line_count": len(line_rows)}
