"""드라마 등장인물 탭 (?tab=characters, TMDB)."""
from django.http import JsonResponse
from django.shortcuts import redirect
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from .. import api_client as api
from ..api_client import ApiError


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
    return redirect(f"/videos/{game_id}/?tab=characters")


@require_POST
def character_fix(request, game_id, face_id):
    """얼굴 하나의 배우를 맞아요(확정)·바꾸기(출연진에서 고르기). 검수 탭 스크립트(Accept: application/json)는 JSON 으로 받는다."""
    wants_json = "application/json" in request.headers.get("Accept", "")
    try:
        res = api.review_character(game_id, face_id, request.POST.get("cast_id") or None)
    except ApiError as e:
        if wants_json:
            return JsonResponse({"error": e.message}, status=e.status or 502)
        return redirect(f"/videos/{game_id}/?" + urlencode({"tab": "characters", "msg": e.message}))
    if wants_json:
        return JsonResponse(res)
    return redirect(f"/videos/{game_id}/?tab=characters")
