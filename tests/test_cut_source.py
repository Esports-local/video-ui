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


class CutSourceDramaTest(SimpleTestCase):
    """드라마 analyzer.json 3.5.0: 원래 전환은 19번 transitions, 장면은 전환 시각 사이를 영상 범위 안에서 잇는다."""

    def test_spans_between_transitions(self):
        data = {"header": {"video": {"range": {"from_sec": 0.0, "to_sec": 30.0}}}, "segments": [cut(0, 30)]}  # 사람이 합친 뒤 한 컷
        trans = [{"id": 2, "start_sec": 19.5, "end_sec": 20.0, "kind": "dissolve"}, {"id": 1, "start_sec": 10.0, "end_sec": 10.0, "kind": "cut"}]
        rows = _cut_source(data, trans)["segments"]
        self.assertEqual([(r["start_sec"], r["end_sec"], r.get("transition_in"), r.get("transition_out")) for r in rows],
                         [(0.0, 10.0, None, 1), (10.0, 19.5, 1, 2), (20.0, 30.0, 2, None)])


class CutSourceRawSidesTest(SimpleTestCase):
    """전환의 원래 앞뒤 구간(before·after)이 있으면 그것으로 (사람이 컷을 합쳐도 전환과 맞음)."""

    def test_uses_before_after(self):
        side = lambda a, b, k: {"start_sec": a, "end_sec": b, "kind": k, "game_start": None, "game_end": None}
        trans = [{"id": 1, "start_sec": 10.0, "end_sec": 10.0, "kind": "cut", "before": side(0, 10, "live"), "after": side(10, 20, "live")},
                 {"id": 2, "start_sec": 20.0, "end_sec": 20.0, "kind": "cut", "before": side(10, 20, "live"), "after": side(20, 30, "replay")},
                 {"id": 3, "start_sec": 30.0, "end_sec": 30.0, "kind": "wipe", "before": side(20, 30, "replay"), "after": side(30, 40, "live")}]
        # analyzer.json 컷은 사람이 2번 전환을 "전환 아님"으로 합친 뒤 (10~30 한 컷)
        data = {"header": {"transitions": trans},
                "segments": [{"type": "phase", "children": [cut(0, 10, "live"), cut(10, 30, "live"), cut(30, 40, "live")]}]}
        rows = _cut_source(data)["segments"]
        self.assertEqual([(r["start_sec"], r.get("transition_in"), r.get("transition_out")) for r in rows],
                         [(0, None, 1), (10, 1, 2), (20, 2, 3), (30, 3, None)])  # 전환마다 앞뒤가 정확히 하나씩
        self.assertEqual(rows[2]["kind"], "replay")
