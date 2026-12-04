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

    action: verdict(통과 pass · 불통 fail · 빈 값이면 지움) · mark(예전 O/X) · save(고친 문장 저장, check 가 있으면 통과도)
            · revert(ASR 원문으로 되돌리기) · speaker(드라마 말한 사람 정하기, 빈 값이면 지움)
    검수 탭 스크립트(Accept: application/json)는 JSON {review} 를 받고, 폼으로 보내면 검수 탭으로 돌아간다.
    """
    f = request.POST
    action = f.get("action")
    res = None
    try:
        if action == "verdict":
            res = api.review_line(game_id, line_id, verdict=f.get("verdict", ""))
        elif action == "mark":
            res = api.review_line(game_id, line_id, reviewed=f.get("reviewed") == "1")
        elif action == "save":
            res = api.review_line(game_id, line_id, text=f.get("text", ""), verdict="pass" if f.get("check") else None)
        elif action == "revert":
            res = api.review_line(game_id, line_id, text=f.get("asr_text", ""))
        elif action == "speaker":
            res = api.review_line(game_id, line_id, speaker=f.get("speaker", ""))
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
