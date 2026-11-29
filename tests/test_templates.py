"""템플릿 문법과 공통 필터. api 를 부르지 않는다 (CI 에서 api 없이 돈다)."""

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


GENRE_DEFS = [{"key": "lol", "stages": ["header", "asr", "evaluate"], "runnable": ["header", "asr"], "default": ["header", "asr"]},
              {"key": "drama", "stages": ["preprocess", "asr", "characters"], "runnable": ["preprocess", "asr"],
               "default": ["preprocess", "asr"]}]


@mock.patch("web.views.api.list_genres", return_value=GENRE_DEFS)
class GenreStagesTest(SimpleTestCase):
    """장르별 단계는 api GET /genres 를 따른다. 진행 화면은 progress 의 단계를 진행 중으로 표시한다."""

    def test_new_sends_only_picked_genre_stages(self, _):
        with mock.patch("web.views.api.create_game", return_value={"id": 1}) as create:
            self.client.post("/games/new/", {"video": "a.mp4", "genre": "drama", "stages_lol": ["header"]})
            self.assertIsNone(create.call_args.args[0]["stages"])  # 숨긴 LoL 칸은 안 보냄 → api 기본 단계
            self.client.post("/games/new/", {"video": "a.mp4", "genre": "lol", "stages_lol": ["asr"], "stages_drama": ["asr"]})
            self.assertEqual(create.call_args.args[0]["stages"], ["asr"])

    def test_new_form_renders_genre_pickers(self, _):
        with mock.patch("web.views.api.list_sources", return_value=[]):
            r = self.client.get("/games/new/")
        self.assertContains(r, 'name="stages_lol" value="header" checked')
        self.assertContains(r, 'name="stages_drama" value="asr" checked')
        self.assertNotContains(r, 'name="stages_drama" value="roi_ocr"')

    def test_run_stages_from_genre_def(self, _):
        self.assertEqual([k for k, _, _ in _run_stages(GENRE_DEFS[1])], ["preprocess", "asr"])

    def test_running_stage_marked(self, _):
        game = {"id": 1, "title": "t", "genre": "drama", "analyze_status": "running", "match": None, "video": None,
                "error": None, "duration_sec": 60, "progress": {"current_stage": "asr", "elapsed_sec": 5},
                "stages": [{"stage": "preprocess", "status": "done", "elapsed_sec": 3},
                           {"stage": "asr", "status": "pending", "elapsed_sec": None}]}
        with mock.patch("web.views.api.get_game", return_value=game), \
             mock.patch("web.views.api.get_game_analysis", side_effect=ApiError("없음", 404)):
            r = self.client.get("/games/1/")
        self.assertEqual(r.context["current_no"], 2)
        self.assertContains(r, "진행 중")
