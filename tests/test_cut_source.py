"""컷 탭 재료: analyzer.json → {segments, transitions} (web/views._cut_source)."""

from django.test import SimpleTestCase

from web.views import _cut_source


def cut(a, b, kind=None, game_time=None):
    return {"type": "cut", "fields": {"from_sec": a, "to_sec": b, "kind": kind, "game_time": game_time}}


class CutSourceTest(SimpleTestCase):
    def test_lol_phases_and_neighbors(self):
        data = {"header": {"transitions": [{"id": 1, "start_sec": 10.0, "end_sec": 10.5, "kind": "wipe"}]},
                "segments": [{"type": "phase", "children": [cut(0, 10, "live", ["01:00", "01:10"])]},
                             {"type": "phase", "children": [cut(10.5, 30, "replay")]}]}
        src = _cut_source(data)
        self.assertEqual(src["transitions"][0]["id"], 1)
        before, after = src["segments"]
        self.assertEqual((before["kind"], before["game_start"], before["transition_out"]), ("live", "01:00", 1))
        self.assertEqual((after["kind"], after["transition_in"]), ("replay", 1))

    def test_drama_cuts_without_kind(self):
        src = _cut_source({"header": {}, "segments": [cut(0, 5), cut(5, 9)]})
        self.assertEqual([(s["start_sec"], s["kind"]) for s in src["segments"]], [(0, None), (5, None)])
        self.assertEqual(src["transitions"], [])
