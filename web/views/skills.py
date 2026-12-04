"""Claude Code 스킬 사용·선택 평가 (/skills/)."""
from django.shortcuts import redirect, render
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from .. import api_client as api
from ..api_client import ApiError
from .common import _error


# ---------------------------------------------------------------- Claude Code 스킬 사용·선택 평가

JOB_STATUS_LABELS = {"queued": "대기 중", "running": "실행 중", "done": "완료", "failed": "실패", "cancelled": "중지됨"}
EVAL_MODELS = ["sonnet", "haiku"]
EVAL_REPEATS = [1, 2, 3]
CASES_PER_SKILL = 12  # dev-workflow evals/cases: 스킬마다 요청 12개 (화면에서 추가하면 늘어난다)
EVAL_REPOS = ["video-analyzer", "video-api", "video-ui"]
# 평가 결과에 붙이는 이름 후보. 실제 이름은 "<후보>-<모델>" (예: baseline-sonnet). 설명을 고친 뒤에는 after-N 으로 돌려 비교한다
# 화면에서 새로 돌리는 평가의 결과 이름. baseline-* · after-* 는 그때 설명으로 잰 고정 결과라 덧붙이지 않는다 (api 가 거절)
EVAL_LABELS = [("current", "지금 설명 (current)"), ("recheck", "다시 재기 (확인용)")]
# "고칠 방법" 버튼 → 실행기 작업 종류
FIX_ACTIONS = {"fix_apply": "apply_line", "fix_propose": "propose", "fix_evaluate": "evaluate_try", "fix_commit": "commit_line"}
SKILL_TABS = [("results", "결과"), ("run", "평가 실행"), ("cases", "테스트 요청"), ("improve", "개선 기록")]
EVAL_SCOPES = [("all", "전체 요청"), ("failed", "지금 보는 결과에서 틀린 요청만")]
SAME_SKILL = "same"  # 테스트 요청 추가: 기대 스킬 = 시험하는 스킬


def _short(skill):
    """esports-dev:local-up → local-up"""
    return (skill or "").split(":")[-1]


# dev-workflow/plugins/esports-dev/skills 에 있는 스킬. 스킬을 더하거나 빼면 같이 고친다
CURRENT_SKILLS = ["esports-dev:add-endpoint", "esports-dev:add-stage", "esports-dev:import-game", "esports-dev:local-up",
                  "esports-dev:rebundle", "esports-dev:run-tests"]


def skills(request):
    """스킬별 사용 기록과 선택 평가 결과, 틀린 요청 목록, 평가 실행."""
    batch, skill = request.GET.get("batch") or None, request.GET.get("skill") or None
    compare = request.GET.get("compare") or None
    rejudge, common = request.GET.get("rejudge") == "1", request.GET.get("common") == "1"
    tab = request.GET.get("tab") if request.GET.get("tab") in dict(SKILL_TABS) else "results"
    try:
        data = api.get_skills(batch, compare, rejudge=rejudge, common=common)
        # 지금 플러그인에 있는 스킬만 (지운 스킬의 예전 평가 기록은 숨김, 데이터는 그대로)
        data["skills"] = [x for x in data["skills"] if x["skill"] in CURRENT_SKILLS]
        tries = api.list_improve_tries(skill)
        fixes = {f["case_id"]: f for f in api.list_fixes() if f.get("skill", "esports-dev:") in CURRENT_SKILLS or not str(f.get("skill", "")).startswith("esports-dev:")}
        all_tries = tries if not skill else api.list_improve_tries()
        cases = api.get_skill_evals(data["batch"], skill, rejudge=rejudge) if data["batch"] else []
        cases = [c for c in cases if c.get("skill") in CURRENT_SKILLS]
        jobs = api.list_eval_jobs()
        all_cases = [c for c in api.list_eval_cases() if c.get("skill") in CURRENT_SKILLS]
    except ApiError as e:
        return _error(request, e)
    for b in data["batches"]:  # 결과 이름 옆에 실행 날짜와 수 (11-16~17 기준에 11-25 실행이 섞였던 것을 바로 보이게)
        first, last = (b.get("first_ran_at") or "")[5:10], (b.get("last_ran_at") or "")[5:10]
        b["label"] = f"{b['batch']} · {first}{'~' + last if last and last != first else ''} · {b['runs']}번"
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
        "rejudge": rejudge, "common": common,
        "keep": urlencode({k: v for k, v in (("batch", batch), ("compare", compare), ("skill", skill),
                                             ("rejudge", "1" if rejudge else ""), ("common", "1" if common else "")) if v}),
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
