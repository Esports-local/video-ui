"""대사 검수 저장 (검수 탭 ?tab=review 의 대사 칸·목소리 묶음 칸)."""

from django.http import JsonResponse
from django.shortcuts import redirect
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from .. import api_client as api
from ..api_client import ApiError


@require_POST
def line_review(request, game_id, line_id):
    """대사 검수 저장 → 같은 대사 위치로 돌아간다.

    action: verdict(통과 pass · 불통 fail · 빈 값이면 지움) · save(고친 문장 저장, check 가 있으면 통과도)
            · revert(ASR 원문으로 되돌리기) · speaker(드라마 말한 사람 정하기, 빈 값이면 지움)
            · time(start_sec · end_sec, 빈 값이면 ASR 시간으로) · remove(removed=1 지움 표시, 0 되살리기) · merge(다음 대사와 합치기, 29번)
            · unmerge(합친 대사 풀기, 30번: 이 대사를 되살리고 앞 대사를 합치기 전으로)
    검수 탭 스크립트(Accept: application/json)는 JSON {review} 를 받고, 폼으로 보내면 검수 탭으로 돌아간다.
    """
    f = request.POST
    action = f.get("action")
    res = None
    try:
        if action == "verdict":
            res = api.review_line(game_id, line_id, verdict=f.get("verdict", ""))
        elif action == "save":
            res = api.review_line(game_id, line_id, text=f.get("text", ""), verdict="pass" if f.get("check") else None)
        elif action == "revert":
            res = api.review_line(game_id, line_id, text=f.get("asr_text", ""))
        elif action == "speaker":
            res = api.review_line(game_id, line_id, speaker=f.get("speaker", ""))
        elif action == "time":
            res = api.review_line(game_id, line_id, times={k: _float(f, k) for k in ("start_sec", "end_sec") if k in f})
        elif action == "remove":
            res = api.review_line(game_id, line_id, removed=f.get("removed") == "1")
        elif action in ("merge", "unmerge"):
            res = (api.merge_line if action == "merge" else api.unmerge_line)(game_id, line_id)
            if "application/json" in request.headers.get("Accept", ""):
                return JsonResponse({k: res[k] and {"id": res[k]["id"], "review": res[k]["review"]} for k in ("line", "merged")})  # 30번 line 은 null 일 수 있음
        else:
            raise ApiError("action 이 없습니다", 400)
        msg = None
    except ApiError as e:
        msg = e.message
        if "application/json" in request.headers.get("Accept", ""):
            return JsonResponse({"error": msg}, status=e.status or 502)
    if "application/json" in request.headers.get("Accept", ""):
        return JsonResponse({"id": line_id, "review": (res or {}).get("review")})
    query = {"tab": "review", **({"msg": msg} if msg else {})}
    return redirect(f"/videos/{game_id}/?{urlencode(query)}")


def _float(f, name):
    try:
        return float(f[name]) if f.get(name) not in (None, "") else None
    except ValueError:
        raise ApiError(f"{name} 는 숫자입니다", 400)


@require_POST
def line_add(request, game_id):
    """검수 탭 스크립트: ASR 가 놓친 대사 추가 (26번) → 검수 탭 대사 모양 JSON."""
    from .cuts import _line_json

    f = request.POST
    try:
        start = _float(f, "start_sec")
        if start is None:
            raise ApiError("start_sec 가 없습니다", 400)
        res = api.add_line(game_id, start, f.get("text", ""), end_sec=_float(f, "end_sec"), speaker=f.get("speaker", ""))
    except ApiError as e:
        return JsonResponse({"error": e.message}, status=e.status or 502)
    return JsonResponse(_line_json(res), status=201)


@require_POST
def line_added(request, game_id, added_id):
    """검수 탭 스크립트: 추가한 대사 고치기·지우기 (27·28번). action 은 line_review 와 같은 이름
    (verdict · save(+check 면 통과) · speaker · time) + remove."""
    from .cuts import _line_json

    f = request.POST
    action = f.get("action")
    try:
        if action == "remove":
            return JsonResponse(api.remove_added_line(game_id, added_id))
        if action == "verdict":
            res = api.update_added_line(game_id, added_id, verdict=f.get("verdict", ""))
        elif action == "save":
            res = api.update_added_line(game_id, added_id, text=f.get("text", ""), **({"verdict": "pass"} if f.get("check") else {}))
        elif action == "speaker":
            res = api.update_added_line(game_id, added_id, speaker=f.get("speaker", ""))
        elif action == "time":
            res = api.update_added_line(game_id, added_id, **{k: _float(f, k) for k in ("start_sec", "end_sec") if f.get(k)})
        else:
            raise ApiError("action 이 없습니다", 400)
    except ApiError as e:
        return JsonResponse({"error": e.message}, status=e.status or 502)
    return JsonResponse({**_line_json(res), "review": res.get("review")})
