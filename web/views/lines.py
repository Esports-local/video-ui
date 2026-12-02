"""대사 검수 탭 (?tab=lines)."""
import difflib

from django.shortcuts import redirect
from django.utils.html import escape
from django.utils.http import urlencode
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_POST

from .. import api_client as api
from ..api_client import ApiError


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
            · speaker(드라마 말한 사람 정하기, 빈 값이면 지움. 목소리 묶음 칸에서 정하면 back=voice 로 그 칸으로 돌아감)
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
        elif action == "speaker":
            api.review_line(game_id, line_id, speaker=f.get("speaker", ""))
        msg = None
    except ApiError as e:
        msg = e.message
    query = {"tab": "lines", **({"only": f["only"]} if f.get("only") else {}), **({"msg": msg} if msg else {})}
    anchor = "voice-groups" if f.get("back") == "voice" else f"line-{line_id}"
    return redirect(f"/videos/{game_id}/?{urlencode(query)}#{anchor}")
