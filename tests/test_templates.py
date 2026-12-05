"""템플릿 문법과 공통 필터. api 를 부르지 않는다 (CI 에서 api 없이 돈다)."""

import json
from pathlib import Path
from unittest import mock

from django.template.loader import get_template
from django.test import SimpleTestCase

from web.api_client import ApiError
from web.templatetags import fmt
from web.views import _run_stages

TEMPLATES = Path(__file__).resolve().parent.parent / "web" / "templates"


class TemplatesTest(SimpleTestCase):
    def test_all_templates_compile(self):
        names = [str(p.relative_to(TEMPLATES)) for p in TEMPLATES.rglob("*.html")]
        self.assertTrue(names)
        for name in names:
            with self.subTest(template=name):
                get_template(name)


class FiltersTest(SimpleTestCase):
    def test_pct_and_num(self):
        self.assertEqual(fmt.pct(0.5), "50%")
        self.assertEqual(fmt.num(1234567), "1,234,567")


class FmtDurTest(SimpleTestCase):
    def test_dur(self):
        self.assertEqual(fmt.dur(28.4), "0:28")
        self.assertEqual(fmt.dur(65), "1:05")
        self.assertEqual(fmt.dur(None), "-")


# 장르 정의: analyzer pipeline/genres.py export() 를 옮긴 tests/fixtures/genres.json (이름·업로드 칸·단계 설명·탭·컷 반영 단계)
# 에 테스트용 단계 목록을 덮어쓴다
_FIX = {g["key"]: g for g in json.loads((Path(__file__).parent / "fixtures" / "genres.json").read_text(encoding="utf-8"))["genres"]}
GENRE_DEFS = [{**_FIX["lol"], "stages": ["header", "asr", "evaluate"], "runnable": ["header", "asr"], "default": ["header", "asr"]},
              {**_FIX["drama"], "stages": ["preprocess", "segments", "asr", "characters"],
               "runnable": ["preprocess", "segments", "asr", "characters"], "default": ["preprocess", "segments", "asr", "characters"]}]


@mock.patch("web.views.api.list_genres", return_value=GENRE_DEFS)
class GenreStagesTest(SimpleTestCase):
    """장르별 단계는 api GET /genres 를 따른다. 진행 화면은 progress 의 단계를 진행 중으로 표시한다."""

    def test_new_sends_only_picked_genre_fields(self, _):
        with mock.patch("web.views.api.create_game", return_value={"id": 1}) as create:
            # 드라마 탭: 다른 장르 칸(match)을 섞어 보내도 드라마 칸만 간다
            self.client.post("/videos/new/", {"video": "a.mp4", "genre": "drama", "tmdb_query": " 작품 ", "episode": "3",
                                             "match": "32706", "stages": ["asr"]})
            body = create.call_args.args[0]
            self.assertEqual((body["genre"], body["tmdb_query"], body["episode"], body["stages"]), ("drama", "작품", "3", ["asr"]))
            self.assertNotIn("match", body)
            self.client.post("/videos/new/", {"video": "a.mp4", "genre": "lol", "match": "32706", "set": "", "tmdb_query": "x"})
            body = create.call_args.args[0]
            self.assertEqual((body["genre"], body["match"], body["set"], body["stages"]), ("lol", "32706", None, None))
            self.assertNotIn("tmdb_query", body)

    def test_new_form_tab_per_genre(self, _):
        with mock.patch("web.views.api.list_sources", return_value=[]):
            drama = self.client.get("/videos/new/")  # 기본 드라마 탭
            lol = self.client.get("/videos/new/?genre=lol")
            bad = self.client.get("/videos/new/?genre=xx")
        self.assertContains(drama, 'name="tmdb_query"')
        self.assertNotContains(drama, 'name="match"')
        self.assertContains(drama, 'name="stages" value="asr" checked')
        self.assertContains(lol, 'name="match"')
        self.assertNotContains(lol, 'name="tmdb_query"')
        self.assertContains(lol, 'name="stages" value="header" checked')
        self.assertEqual(bad.context["genre"]["key"], "drama")

    def test_run_stages_from_genre_def(self, _):
        self.assertEqual([k for k, _, _ in _run_stages(GENRE_DEFS[1])], ["preprocess", "segments", "asr", "characters"])

    def test_running_stage_marked(self, _):
        game = {"id": 1, "title": "t", "genre": "drama", "analyze_status": "running", "match": None, "video": None,
                "error": None, "duration_sec": 60, "progress": {"current_stage": "asr", "elapsed_sec": 5},
                "stages": [{"stage": "preprocess", "status": "done", "elapsed_sec": 3},
                           {"stage": "asr", "status": "pending", "elapsed_sec": None}]}
        with mock.patch("web.views.api.get_game", return_value=game), \
             mock.patch("web.views.api.get_game_analysis", side_effect=ApiError("없음", 404)):
            r = self.client.get("/videos/1/")
        self.assertEqual(r.context["current_no"], 2)
        self.assertContains(r, "진행 중")


DRAMA_GAME = {"id": 2, "title": "드라마 1화", "genre": "drama", "analyze_status": "done", "match": None, "video": "d.mp4",
              "error": None, "duration_sec": 60, "progress": None, "episode": 1,
              "stages": [{"stage": "preprocess", "status": "done", "elapsed_sec": 3},
                         {"stage": "segments", "status": "done", "elapsed_sec": 30},
                         {"stage": "asr", "status": "done", "elapsed_sec": 9},
                         {"stage": "characters", "status": "done", "elapsed_sec": None}]}
FACES = {"tmdb": {"id": 1, "name": "작품"}, "cast": [{"id": 7, "role": "주인공", "actor": "배우", "photo_url": None}],
         "faces": [{"id": "char-10", "thumb_url": None, "scene_count": 1, "score": 0.5, "state": "auto",
                    "cast": {"id": 7, "role": "조연", "actor": "배우2", "photo_url": None}},
                   {"id": "char-1", "thumb_url": None, "scene_count": 3, "score": 0.9, "state": "auto",
                    "cast": {"id": 7, "role": "주인공", "actor": "배우", "photo_url": None}},
                   {"id": "char-2", "thumb_url": None, "scene_count": 9, "score": 0.1, "state": "none", "cast": None}]}


@mock.patch("web.views.api.list_genres", return_value=GENRE_DEFS)
class GenreTabsTest(SimpleTestCase):
    """영상 상세 탭은 장르 단계 목록을 따른다 (드라마: 등장인물 · 컷 검수 · 대사 검수 · 원본 JSON)."""

    def test_drama_tabs_and_characters_inside(self, _):
        with mock.patch("web.views.api.get_game", return_value=DRAMA_GAME), \
             mock.patch("web.views.api.get_game_characters", return_value=FACES):
            r = self.client.get("/videos/2/")
        self.assertEqual([k for k, _ in r.context["tabs"]], ["characters", "review", "json"])
        self.assertEqual(r.context["tab"], "characters")  # 첫 탭
        self.assertContains(r, "주인공")
        self.assertEqual([f["id"] for f in r.context["faces"]], ["char-1", "char-10"])  # 맞춘 얼굴만, 많이 나온 순
        self.assertContains(r, "못 맞춘 얼굴 1명은 숨겼어요")
        self.assertNotContains(r, "?tab=shorts")

    def test_drama_ignores_lol_tab_and_json_stages(self, _):
        with mock.patch("web.views.api.get_game", return_value=DRAMA_GAME), \
             mock.patch("web.views.api.get_game_characters", side_effect=ApiError("없음", 404)), \
             mock.patch("web.views.api.get_game_analysis", return_value={"schema_version": "3.1.0"}):
            r = self.client.get("/videos/2/?tab=make")
            self.assertEqual(r.context["tab"], "characters")
            self.assertContains(r, "아직 얼굴 분석 결과가 없어요")
            r = self.client.get("/videos/2/?tab=json")
        self.assertContains(r, "3.1.0")  # analyzer.json 통째로

    def test_drama_cuts_tab_and_apply(self, _):
        """드라마도 검수 탭에 컷이 있고, 숏폼에 반영은 highlights 를 다시 돌린다 (LoL 은 context · shorts).
        예전 ?tab=cuts 주소는 검수 탭으로, 대사는 컷 구간 판단용으로 스크립트 재료에 같이 들어간다."""
        analysis = {"header": {"transitions": [{"id": 1, "start_sec": 5.0, "end_sec": 5.0, "kind": "cut", "black": True,
                                                "before": {"start_sec": 0.0, "end_sec": 5.0, "kind": None},
                                                "after": {"start_sec": 5.0, "end_sec": 9.0, "kind": None}}]}}
        with mock.patch("web.views.api.get_game", return_value=DRAMA_GAME), \
             mock.patch("web.views.api.get_game_analysis", return_value=analysis), \
             mock.patch("web.views.api.get_cut_reviews", return_value={"reviews": [], "added": []}), \
             mock.patch("web.views.api.get_game_lines", return_value=[
                 {"id": 7, "start_sec": 6.0, "end_sec": 7.5, "text": "안녕", "review": {"reviewed": True, "text": None}}]), \
             mock.patch("web.views.api.get_game_characters", return_value={"cast": [], "faces": []}):
            r = self.client.get("/videos/2/?tab=cuts")
        self.assertEqual(r.context["tab"], "review")
        self.assertEqual(r.context["cuts"]["lines"][0]["verdict"], "pass")  # 예전 O 는 통과
        self.assertEqual(r.context["line_summary"], {"total": 1, "pass": 1, "fail": 0, "fixed": 0, "added": 0, "removed": 0})
        self.assertTrue(r.context["cuts"]["transitions"][0]["black"])
        self.assertEqual(r.context["cuts"]["segments"][1]["transition_in"], 1)
        self.assertContains(r, 'id="cut-apply"')
        self.assertNotContains(r, "검수 탭 (12-04")  # 여러 줄 주석이 화면에 나오지 않음
        with mock.patch("web.views.api.get_game", return_value=DRAMA_GAME), \
             mock.patch("web.views.api.analyze_game", return_value={"id": 2}) as run:
            self.client.post("/videos/2/cuts/apply/")
        run.assert_called_once_with(2, ["vlm", "highlights"])

    def test_old_games_url_keeps_post(self, _):
        """예전 /games/ 주소는 307 로 넘겨 POST 가 POST 로 간다."""
        r = self.client.post("/games/2/cuts/3/review/?x=1", {"verdict": "pass"})
        self.assertEqual(r.status_code, 307)
        self.assertEqual(r["Location"], "/videos/2/cuts/3/review/?x=1")

    def test_drama_lines_voice_groups(self, _):
        """드라마 검수 탭: 고른 컷 칸의 "이 컷의 목소리" 재료(묶음 이름 · 정한 사람 · 대사 수), 출연진 고르기 목록,
        목소리 다시 정리 버튼, 위 요약 줄의 이름 붙은 비율. 아래 묶음 상자는 12-04 뺐다."""
        game = {**DRAMA_GAME, "video_url": "http://a/v.mp4", "stages": DRAMA_GAME["stages"] + [{"stage": "voice", "status": "done", "elapsed_sec": 3}]}
        who = {"id": "char-1", "role": "이가경 / 금서희", "actor": "김유정"}
        lines = [{"id": 1, "start_sec": 1.0, "end_sec": 4.0, "text": "안녕", "review": None,
                  "screen": {"speaker": who, "speaker_source": "voice", "voice_group": 1, "on_screen": []}},
                 {"id": 2, "start_sec": 5.0, "end_sec": 6.0, "text": "はい", "subtitle": "네", "review": {"speaker": None},
                  "screen": {"speaker": None, "speaker_source": None, "voice_group": 2, "on_screen": []}}]
        chars = {"cast": [{"id": 3, "char_id": "char-1", "role": "이가경 / 금서희", "actor": "김유정"},
                          {"id": 4, "char_id": "char-7", "role": "스즈키", "actor": "김도현"}],
                 "faces": [{"id": "char-1", "thumb_url": "http://m/best.jpg", "state": "check", "scene_count": 2,
                            "cast": {"id": 3, "char_id": "char-1", "role": "이가경 / 금서희", "actor": "김유정"},
                            "samples": [{"t": 2.0, "cut_id": "cut-001", "thumb_url": "http://m/2.0.jpg"}]}]}
        with mock.patch("web.views.api.get_game", return_value=game), \
             mock.patch("web.views.api.get_game_lines", return_value=lines), \
             mock.patch("web.views.api.get_game_characters", return_value=chars), \
             mock.patch("web.views.api.get_cut_reviews", return_value={"transitions": [], "reviews": [], "added": []}), \
             mock.patch("web.views.api.get_game_analysis", return_value={"header": {}}):
            r = self.client.get("/videos/2/?tab=lines")  # 예전 주소 → 검수 탭
        data = r.context["cuts"]
        self.assertEqual(data["groups"], {"1": {"name": "이가경", "speaker": "char-1", "size": 1},
                                          "2": {"name": None, "speaker": None, "size": 1}})
        self.assertEqual(data["cast"][1], ["char-7", "스즈키 (김도현)"])
        self.assertEqual(data["lines"][0]["speaker"], "이가경")
        self.assertEqual(data["faces"], [{"id": "char-1", "cast_id": 3, "name": "이가경", "state": "check", "state_label": "확인 필요",
                                          "thumb": "http://m/best.jpg", "samples": [{"t": 2.0, "thumb": "http://m/2.0.jpg"}]}])
        self.assertEqual(data["cast_ids"], {"char-1": 3, "char-7": 4})
        self.assertEqual(data["lines"][1]["language"], None)
        self.assertContains(r, 'id="cut-sel-faces"')
        self.assertContains(r, 'id="cut-sel-voices"')
        self.assertContains(r, "목소리 다시 정리")
        self.assertContains(r, "목소리 묶음 1/2 · 이름 붙은 대사 1/2")
        self.assertNotContains(r, 'id="voice-groups"')
        with mock.patch("web.views.api.review_line") as rv:
            res = self.client.post("/videos/2/lines/2/review/", {"action": "speaker", "speaker": "char-7"})
        rv.assert_called_once_with(2, 2, speaker="char-7")
        self.assertIn("tab=review", res["Location"])

    def test_face_fix_json(self, _):
        """검수 탭 "이 컷의 얼굴": 얼굴 묶음 배우 바꾸기를 JSON 으로 (24번)."""
        res = {"id": "char-1", "state": "fixed", "cast": {"id": 4, "char_id": "char-7", "role": "스즈키", "actor": "김도현"}}
        with mock.patch("web.views.api.review_character", return_value=res) as rc:
            r = self.client.post("/videos/2/characters/char-1/", {"cast_id": "4"}, HTTP_ACCEPT="application/json")
        rc.assert_called_once_with(2, "char-1", "4")
        self.assertEqual(r.json()["state"], "fixed")

    def test_line_verdict_json(self, _):
        """검수 탭 스크립트: 대사 통과·불통을 JSON 으로 저장 (Accept: application/json), 오류도 JSON."""
        review = {"id": 3, "text": "안녕", "review": {"text": None, "reviewed": True, "verdict": "fail", "speaker": None}}
        with mock.patch("web.views.api.review_line", return_value=review) as rv:
            r = self.client.post("/videos/2/lines/3/review/", {"action": "verdict", "verdict": "fail"}, HTTP_ACCEPT="application/json")
        rv.assert_called_once_with(2, 3, verdict="fail")
        self.assertEqual(r.json()["review"]["verdict"], "fail")
        with mock.patch("web.views.api.review_line", side_effect=ApiError("대사를 찾을 수 없습니다", 404)):
            r = self.client.post("/videos/2/lines/9/review/", {"action": "verdict", "verdict": ""}, HTTP_ACCEPT="application/json")
        self.assertEqual((r.status_code, r.json()["error"]), (404, "대사를 찾을 수 없습니다"))

    def test_line_add_and_edit_json(self, _):
        """검수 탭 스크립트: 빠진 대사 추가(26번) · 고치기(27번) · 지우기(28번). 추가한 대사는 id "a<추가 id>"."""
        added = {"id": None, "added_id": 5, "start_sec": 30.0, "end_sec": 32.0, "language": None, "text": "빠진 대사",
                 "subtitle": None, "screen": {}, "review": {"text": None, "reviewed": True, "verdict": "pass", "speaker": None}}
        with mock.patch("web.views.api.add_line", return_value=added) as al:
            r = self.client.post("/videos/2/lines/add/", {"start_sec": "30", "text": "빠진 대사"}, HTTP_ACCEPT="application/json")
        al.assert_called_once_with(2, 30.0, "빠진 대사", end_sec=None, speaker="")
        self.assertEqual(r.status_code, 201)
        self.assertEqual((r.json()["id"], r.json()["added"], r.json()["verdict"]), ("a5", 5, "pass"))
        with mock.patch("web.views.api.update_added_line", return_value={**added, "text": "고침"}) as ua:
            r = self.client.post("/videos/2/lines/added/5/", {"action": "save", "text": "고침", "check": "1"})
        ua.assert_called_once_with(2, 5, text="고침", verdict="pass")
        self.assertEqual(r.json()["text"], "고침")
        with mock.patch("web.views.api.remove_added_line", return_value={"added_id": 5, "removed": True}):
            self.assertTrue(self.client.post("/videos/2/lines/added/5/", {"action": "remove"}).json()["removed"])
        r = self.client.post("/videos/2/lines/add/", {"text": "x"})
        self.assertEqual(r.status_code, 400)

    def test_line_time_remove_merge_json(self, _):
        """검수 탭 스크립트: 대사 시간 고치기 · 지움 표시 (13번) · 다음 대사와 합치기 (29번), 12-04."""
        review = {"id": 3, "text": "안녕", "review": {"text": None, "verdict": None, "start_sec": 9.5, "end_sec": None, "removed": False}}
        with mock.patch("web.views.api.review_line", return_value=review) as rv:
            self.client.post("/videos/2/lines/3/review/", {"action": "time", "start_sec": "9.5", "end_sec": ""}, HTTP_ACCEPT="application/json")
            rv.assert_called_once_with(2, 3, times={"start_sec": 9.5, "end_sec": None})  # 빈 값은 ASR 시간으로
            rv.reset_mock()
            self.client.post("/videos/2/lines/3/review/", {"action": "remove", "removed": "1"}, HTTP_ACCEPT="application/json")
            rv.assert_called_once_with(2, 3, removed=True)
        merged = {"line": {"id": 3, "text": "a", "review": {"text": "a b"}}, "merged": {"id": 4, "text": "b", "review": {"removed": True}}}
        with mock.patch("web.views.api.merge_line", return_value=merged) as ml:
            r = self.client.post("/videos/2/lines/3/review/", {"action": "merge"}, HTTP_ACCEPT="application/json")
        ml.assert_called_once_with(2, 3)
        self.assertEqual(r.json()["merged"], {"id": 4, "review": {"removed": True}})
        r = self.client.post("/videos/2/lines/3/review/", {"action": "time", "start_sec": "x"}, HTTP_ACCEPT="application/json")
        self.assertEqual(r.status_code, 400)

    def test_old_characters_url_redirects(self, _):
        r = self.client.get("/videos/2/characters/")
        self.assertRedirects(r, "/videos/2/?tab=characters", fetch_redirect_response=False)


class CardNextTest(SimpleTestCase):
    """내 영상 카드의 다음에 할 일: 장르 단계에 맞게."""

    def card(self, stages, lines=(), runnable=("preprocess", "segments", "asr", "characters")):
        from web.views import _card
        g = {"id": 2, "genre": "drama", "analyze_status": "done", "duration_sec": 60}
        detail = {**DRAMA_GAME, "stages": [{"stage": s, "status": st, "elapsed_sec": None} for s, st in stages]}
        with mock.patch("web.views.api.get_game", return_value=detail), \
             mock.patch("web.views.api.get_game_lines", return_value=list(lines)):
            _card(g, list(runnable))
        return g["next"]

    def test_drama(self):
        done_line = {"review": {"reviewed": True}}
        self.assertEqual(self.card([("preprocess", "pending"), ("asr", "pending"), ("characters", "pending")]), "분석 단계를 실행하세요")
        self.assertEqual(self.card([("preprocess", "done"), ("asr", "done"), ("characters", "pending")], [{"review": None}]), "대사 검수 1줄 남음")
        # 돌릴 수 있는 단계를 다 돌고 검수도 끝 (실행할 수 없는 단계는 남아도 됨)
        self.assertEqual(self.card([("preprocess", "done"), ("asr", "done"), ("evaluate", "pending")], [done_line],
                                   runnable=("preprocess", "asr")), "검수 끝")
        self.assertEqual(self.card([("preprocess", "done"), ("asr", "done"), ("characters", "done")], [done_line]), "등장인물 확인")


@mock.patch("web.views.api.list_genres", return_value=GENRE_DEFS)
class StageLabelTest(SimpleTestCase):
    def test_header_label_per_genre(self, _):
        from web import views
        self.assertEqual(views.stage_label("header", "lol"), "경기 정보")
        self.assertEqual(views.stage_label("header", "drama"), "작품·출연진")
        self.assertEqual(views.stage_label("asr", "drama"), "받아쓰기")
        drama = views._run_stages({**_FIX["drama"], "runnable": ["header", "asr"], "default": ["header"]})
        self.assertEqual(drama[0], ("header", "작품·출연진 (TMDB, 작품 이름이 있을 때)", True))
        self.assertIn("op.gg", views._run_stages({**_FIX["lol"], "runnable": ["header"], "default": []})[0][1])


@mock.patch("web.views.api.list_genres", return_value=GENRE_DEFS)
class DramaHighlightsTabTest(SimpleTestCase):
    """드라마도 highlights 단계가 있으면 추천 장면 탭 (14번 scenes, 경기 시간 대신 나온 인물)."""

    def test_tab_and_scene_meta(self, _):
        game = {**DRAMA_GAME, "stages": DRAMA_GAME["stages"] + [{"stage": "highlights", "status": "done", "elapsed_sec": 4}]}
        body = {"events": [], "scenes": [{"id": "h1", "rank": 1, "start_sec": 10.0, "end_sec": 40.0, "duration_sec": 30.0,
                                          "cuts": [], "events": [], "title": "가경의 거짓말", "titles": [], "reason": "반전",
                                          "clip": {"start_sec": 10.0, "end_sec": 40.0}, "source": "llm", "warnings": [],
                                          "characters": [{"id": "char-1", "actor": "김유정", "role": "이가경 / 금서희"},
                                                         {"id": "char-2", "actor": "진영", "role": "김태웅"},
                                                         {"id": "char-3", "actor": "진선규", "role": "강지훈"}]}]}
        with mock.patch("web.views.api.get_game", return_value=game), \
             mock.patch("web.views.api.get_game_events", return_value=body):
            r = self.client.get("/videos/2/?tab=shorts")
        self.assertEqual([k for k, _ in r.context["tabs"]], ["shorts", "make", "characters", "review", "json"])
        self.assertEqual(r.context["scenes"][0]["meta"], "이가경 · 김태웅 외 1명")
        self.assertContains(r, "가경의 거짓말")
        self.assertNotContains(r, "경기 -")
        self.assertNotContains(r, "하이라이트 길이")  # 1·3·5분 고르기는 12-04 뺐다

    def test_empty_message(self, _):
        game = {**DRAMA_GAME, "stages": DRAMA_GAME["stages"] + [{"stage": "highlights", "status": "pending", "elapsed_sec": None}]}
        with mock.patch("web.views.api.get_game", return_value=game), \
             mock.patch("web.views.api.get_game_events", side_effect=ApiError("없음", 404)):
            r = self.client.get("/videos/2/?tab=shorts")
        self.assertContains(r, "AI 가 대사를 읽고")



SCENES = {"events": [], "scenes": [{"id": "h1", "rank": 1, "start_sec": 10.0, "end_sec": 40.0, "duration_sec": 30.0, "cuts": [],
                                    "events": [], "title": "가경의 거짓말", "titles": [], "reason": "반전",
                                    "clip": {"start_sec": 10.0, "end_sec": 40.0}, "source": "llm", "warnings": [],
                                    "characters": [{"id": "char-1", "actor": "김유정", "role": "이가경"}]}]}


@mock.patch("web.views.api.list_genres", return_value=GENRE_DEFS)
class MakeShortsTabTest(SimpleTestCase):
    """숏폼 만들기 탭 (추천 장면 탭과 따로): 장면 고르기 · 만든 숏폼 · 렌더 중이면 새로고침."""

    def game(self):
        return {**DRAMA_GAME, "stages": DRAMA_GAME["stages"] + [{"stage": "highlights", "status": "done", "elapsed_sec": 4}]}

    def test_drama_make_tab(self, _):
        made = [{"id": 7, "status": "rendering", "title": "가경의 거짓말", "duration_sec": 30, "event_ids": [], "attempts": 1,
                 "render_sec": None, "video_url": None, "error": None}]
        with mock.patch("web.views.api.get_game", return_value=self.game()), \
             mock.patch("web.views.api.get_game_events", return_value=SCENES), \
             mock.patch("web.views.api.list_game_shorts", return_value=made), \
             mock.patch("web.views.api.get_game_characters", side_effect=ApiError("없음", 404)), \
             mock.patch("web.views.api.get_short") as gs:
            r = self.client.get("/videos/2/?tab=make")
        self.assertEqual(r.context["tab"], "make")
        self.assertNotContains(r, "인물로 만들기")  # 등장인물 분석 전이면 숨김
        self.assertContains(r, 'name="scene" value="10.0~40.0|"')
        self.assertNotContains(r, "대사 자막")  # 드라마도 자막 없음 (12-01 뺌)
        self.assertNotContains(r, "조건으로 고르기")  # LoL 만
        self.assertContains(r, "장면 검색")  # 두 장르 공통 (18번)
        self.assertEqual((gs.call_count, r.context["shorts_pending"]), (0, True))  # 페이지는 17번을 부르지 않음 (화면이 따로 물음)
        self.assertNotContains(r, 'http-equiv="refresh"')  # 렌더 중이어도 새로고침하지 않음
        self.assertContains(r, 'data-short="7" data-status="rendering"')

    def test_scene_search(self, _):
        """장면 검색: ?q= → 18번, 찾은 조건 · 장면 체크 목록 → 고른 장면은 clip 으로 15번."""
        res = {"text": "가경이 걷는 장면", "total": 138, "llm_calls": 1, "note": None, "dropped": ["인물 없는사람"],
               "conditions": {"people": [{"name": "이가경", "role": None}], "action": "walk", "tags": ["tension"], "group": None,
                              "rest": None, "title": "가경 걷기"},
               "scenes": [{"id": "drama-cut-002", "start": 6.2, "end": 15.1, "people": [{"name": "이가경", "role": "on_screen"}],
                           "action": "walk", "tags": ["tension"], "group": None, "text": "이가경이 걷는다",
                           "source": {"kind": "cut", "id": "cut-002"}, "matched_by": "conditions"}]}
        with mock.patch("web.views.api.get_game", return_value=self.game()), \
             mock.patch("web.views.api.get_game_events", return_value=SCENES), \
             mock.patch("web.views.api.list_game_shorts", return_value=[]), \
             mock.patch("web.views.api.get_game_characters", side_effect=ApiError("없음", 404)), \
             mock.patch("web.views.api.search_scenes", return_value=res) as ss:
            r = self.client.get("/videos/2/?tab=make&q=가경이 걷는 장면")
            self.assertEqual(ss.call_args.args, (2, "가경이 걷는 장면"))
            self.assertContains(r, 'name="clip" value="|6.2~15.1|" checked')
            self.assertContains(r, "이가경 (화면)")  # 값 이름은 장르 정의 scene_labels
            self.assertContains(r, "걷기 · 긴장")
            self.assertContains(r, "인물 없는사람")
            self.assertContains(r, 'value="가경 걷기"')
            ss.side_effect = ApiError("LLM 호출 실패", 502)
            self.assertContains(self.client.get("/videos/2/?tab=make&q=x"), "검색하지 못했어요: LLM 호출 실패")
        with mock.patch("web.views.api.create_short") as cs:
            self.client.post("/videos/2/action/", {"action": "short", "clip": ["|6.2~15.1|", "3|20.0~30.0|", "4|20.0~34.0|"], "title": "t"})
        # 겹치는 클립(같은 한타)은 이어서 한 번만
        self.assertEqual(cs.call_args.args[1:], ([{"start_sec": 6.2, "end_sec": 15.1}, {"start_sec": 20.0, "end_sec": 34.0}], "t", [3, 4]))

    def test_drama_people_short(self, _):
        """인물로 만들기: 가장 오래 나온 인물이 기본, ?who= 로 바꾸고, 고른 구간을 clip 으로 보낸다."""
        chars = {"faces": [
            {"id": "char-1", "cast": {"role": "이가경 / 금서희", "actor": "김유정"},
             "scenes": [{"start_sec": 0.0, "end_sec": 18.0, "lines": 3, "speaks": 1, "text": "안녕"}]},
            {"id": "char-2", "cast": {"role": "사토", "actor": "진선규"},
             "scenes": [{"start_sec": 30.0, "end_sec": 80.0, "lines": 5, "speaks": 0, "text": "응"}]},
            {"id": "char-3", "cast": None, "scenes": [{"start_sec": 1.0, "end_sec": 5.0, "lines": 0, "speaks": 0, "text": None}]}]}
        with mock.patch("web.views.api.get_game", return_value=self.game()), \
             mock.patch("web.views.api.get_game_events", return_value=SCENES), \
             mock.patch("web.views.api.list_game_shorts", return_value=[]), \
             mock.patch("web.views.api.get_game_characters", return_value=chars):
            r = self.client.get("/videos/2/?tab=make")
            self.assertEqual([p["id"] for p in r.context["people"]], ["char-2", "char-1"])  # 오래 나온 순, 배우 없는 얼굴은 빠짐
            self.assertContains(r, "인물로 만들기")
            self.assertContains(r, 'name="clip" value="|30.0~80.0|" data-len="50.0" checked')
            self.assertContains(r, 'id="person-total"')
            self.assertEqual(r.context["person_title"], "사토 장면 모음")
            r = self.client.get("/videos/2/?tab=make&who=char-1")
        self.assertEqual(r.context["person_title"], "이가경 장면 모음")
        with mock.patch("web.views.api.create_short") as cs:
            self.client.post("/videos/2/action/", {"action": "short", "clip": ["|0.0~18.0|"], "title": "이가경 장면 모음"})
        self.assertEqual(cs.call_args.args, (2, [{"start_sec": 0.0, "end_sec": 18.0}], "이가경 장면 모음", []))

    def test_short_status_json(self, _):
        done = {"id": 7, "status": "done", "video_url": "http://s/a.mp4", "render_sec": 9.9, "attempts": 1, "error": None,
                "duration_sec": 30, "title": "t"}
        with mock.patch("web.views.api.get_short", return_value=done):
            body = self.client.get("/shorts/7/status/").json()
        self.assertEqual((body["status"], body["status_label"], body["video_url"]), ("done", "완료", "http://s/a.mp4"))
        with mock.patch("web.views.api.get_short", side_effect=ApiError("숏폼을 찾을 수 없습니다", 404)):
            self.assertEqual(self.client.get("/shorts/99/status/").status_code, 404)

    def test_make_action_posts_segments(self, _):
        with mock.patch("web.views.api.create_short") as cs:
            r = self.client.post("/videos/2/action/", {"action": "short", "scene": ["40.0~50.0|3,4", "10.0~20.0|"], "title": "모음"})
        self.assertEqual(r.status_code, 302)
        self.assertIn("tab=make", r["Location"])
        self.assertEqual(cs.call_args.args, (2, [{"start_sec": 40.0, "end_sec": 50.0}, {"start_sec": 10.0, "end_sec": 20.0}], "모음", [3, 4]))
        with mock.patch("web.views.api.create_short") as cs:
            r = self.client.post("/videos/2/action/", {"action": "short", "title": "x"})
        self.assertIn("msg=", r["Location"])
        cs.assert_not_called()



class ShortRemoveTest(SimpleTestCase):
    def test_remove_json(self):
        with mock.patch("web.views.api.remove_short", return_value={"id": 7, "removed": True}) as rs:
            r = self.client.post("/shorts/7/remove/")
        self.assertEqual((r.status_code, r.json(), rs.call_args.args), (200, {"id": 7, "removed": True}, (7,)))
        with mock.patch("web.views.api.remove_short", side_effect=ApiError("숏폼을 찾을 수 없습니다", 404)):
            self.assertEqual(self.client.post("/shorts/9/remove/").status_code, 404)
        self.assertEqual(self.client.get("/shorts/7/remove/").status_code, 405)


class SkillsPageTest(SimpleTestCase):
    """스킬 화면: 결과 이름 옆 날짜·실행 수, 지금 정답으로 다시 판정·공통 요청만 토글 (12-04)."""

    DATA = {"batch": "baseline-sonnet", "compare": "after-2-sonnet", "rejudge": False, "common": True, "days": 30,
            "batches": [{"batch": "baseline-sonnet", "runs": 90, "first_ran_at": "2026-11-16T23:32:38+00:00",
                         "last_ran_at": "2026-11-17T23:57:08+00:00"},
                        {"batch": "after-2-sonnet", "runs": 106, "first_ran_at": "2026-11-22T17:36:30+00:00",
                         "last_ran_at": "2026-11-22T17:41:15+00:00"}],
            "totals": {"eval_runs": 90, "correct": 72, "miss": 18, "wrong": 0, "accuracy": 0.8, "models": ["sonnet"],
                       "usage_calls": 0},
            "skills": [{"skill": "esports-dev:add-endpoint", "usage": None, "compare": None,
                        "eval": {"runs": 12, "should": 12, "picked": 5, "hit": 4, "precision": 0.8, "recall": 0.3333,
                                 "miss": 8, "wrong": 1}},
                       {"skill": "esports-dev:docs-sync", "usage": None, "compare": None, "eval": None}],
            "job": None, "runner": {}}

    def get(self, url):
        with mock.patch("web.views.api.get_skills", return_value=self.DATA) as get_skills, \
             mock.patch("web.views.api.list_improve_tries", return_value=[]), \
             mock.patch("web.views.api.list_fixes", return_value=[]), \
             mock.patch("web.views.api.get_skill_evals", return_value=[]), \
             mock.patch("web.views.api.list_eval_jobs", return_value=[]), \
             mock.patch("web.views.api.list_eval_cases", return_value=[]):
            return self.client.get(url), get_skills

    def test_batch_dates_and_toggles(self):
        r, get_skills = self.get("/skills/?batch=baseline-sonnet&compare=after-2-sonnet&common=1&rejudge=1")
        get_skills.assert_called_once_with("baseline-sonnet", "after-2-sonnet", rejudge=True, common=True)
        self.assertContains(r, "baseline-sonnet · 11-16~11-17 · 90번")
        self.assertContains(r, "after-2-sonnet · 11-22 · 106번")
        self.assertContains(r, "지금 정답으로 다시 판정")
        self.assertContains(r, "공통 요청만")
        self.assertEqual([s["name"] for s in r.context["data"]["skills"]], ["add-endpoint"])  # 지운 스킬은 숨김
        self.assertNotContains(r, 'value="baseline">')  # 새 평가는 고정 결과(baseline)에 붙이지 않는다
