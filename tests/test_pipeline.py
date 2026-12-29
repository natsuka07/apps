import io
import struct
import unittest

from algo import algo1, algo2
from algo.algo_base import TouchAction
from chart import Chart
from control import pack_touch_event, parse_server_version
from pathlib import Path
from solve import export_to_json, load_from_json, scale_schedule
from utils import recalc_pos


def sample_chart_v3() -> dict:
    return {
        "formatVersion": 3,
        "offset": 0.0,
        "numOfNotes": 4,
        "judgeLineList": [
            {
                "bpm": 120.0,
                "notesAbove": [
                    {"type": 1, "time": 32, "positionX": -2.0, "holdTime": 0, "speed": 1.0, "floorPosition": 0.0},
                    {"type": 2, "time": 48, "positionX": 0.0, "holdTime": 0, "speed": 1.0, "floorPosition": 1.0},
                    {"type": 3, "time": 64, "positionX": 2.0, "holdTime": 16, "speed": 1.0, "floorPosition": 2.0},
                    {"type": 4, "time": 96, "positionX": 1.0, "holdTime": 0, "speed": 1.0, "floorPosition": 3.0},
                ],
                "notesBelow": [],
                "speedEvents": [{"startTime": 0, "endTime": 1000, "floorPosition": 0.0, "value": 1.0}],
                "judgeLineMoveEvents": [{"startTime": 0, "endTime": 1000, "start": 0.5, "end": 0.5, "start2": 0.2, "end2": 0.2}],
                "judgeLineRotateEvents": [{"startTime": 0, "endTime": 1000, "start": 0.0, "end": 0.0}],
                "judgeLineDisappearEvents": [{"startTime": 0, "endTime": 1000, "start": 1.0, "end": 1.0}],
            }
        ],
    }


class TestUpdatedPipeline(unittest.TestCase):
    def test_chart_v3_and_algo1(self):
        chart = Chart.from_dict(sample_chart_v3())
        ans = algo1.solve(chart)
        self.assertTrue(len(ans) > 0)
        # Every pointer that went DOWN must eventually go UP
        downs = {ev.pointer for evs in ans.values() for ev in evs if ev.action == TouchAction.DOWN}
        ups = {ev.pointer for evs in ans.values() for ev in evs if ev.action == TouchAction.UP}
        self.assertEqual(downs, ups)

    def test_algo2_flick_spread_and_final_release(self):
        chart = Chart.from_dict(sample_chart_v3())
        ans = algo2.solve(chart)
        # Verify flick MOVE events are spread across multiple timestamps (bug fixed from original)
        flick_ts = [ts for ts, evs in ans.items() if ts >= 1450 and any(e.action == TouchAction.MOVE for e in evs)]
        self.assertGreater(len(flick_ts), 5)
        # Verify all active pointers are released at the end
        downs = {ev.pointer for evs in ans.values() for ev in evs if ev.action == TouchAction.DOWN}
        ups = {ev.pointer for evs in ans.values() for ev in evs if ev.action == TouchAction.UP}
        self.assertEqual(downs, ups)

    def test_cache_roundtrip_and_mirror(self):
        chart = Chart.from_dict(sample_chart_v3())
        ans = algo1.solve(chart)
        buf = io.StringIO()
        export_to_json(ans, buf)
        buf.seek(0)
        loaded = load_from_json(buf)
        self.assertEqual(set(ans.keys()), set(loaded.keys()))

        normal = scale_schedule(loaded, (2400, 1080), mirror=False)
        mirrored = scale_schedule(loaded, (2400, 1080), mirror=True)
        ts0 = next(iter(normal))
        x_norm = normal[ts0][0].pos[0]
        x_mirr = mirrored[ts0][0].pos[0]
        self.assertEqual(x_norm + x_mirr, 2400)

    def test_recalc_pos_offscreen(self):
        x, y = recalc_pos((-200.0, 360.0), 0.7071, 0.7071)
        self.assertGreaterEqual(x, 0.0)
        self.assertLessEqual(x, 1280.0)
        self.assertGreaterEqual(y, 0.0)
        self.assertLessEqual(y, 720.0)

    def test_scrcpy_packet_formats(self):
        pkt_v2 = pack_touch_event(500, 300, 2400, 1080, 0, 1000, protocol_major=3)
        self.assertEqual(len(pkt_v2), 32)
        unpacked = struct.unpack("!BBQiiHHHII", pkt_v2)
        self.assertEqual(unpacked[:7], (2, 0, 1000, 500, 300, 2400, 1080))

        pkt_v1 = pack_touch_event(500, 300, 2400, 1080, 0, 1000, protocol_major=1)
        self.assertEqual(len(pkt_v1), 28)

        self.assertEqual(parse_server_version(Path("scrcpy-server-v3.1")), ("3.1", 3))
        self.assertEqual(parse_server_version(Path("scrcpy-server-v1.22")), ("1.22", 1))


if __name__ == "__main__":
    unittest.main()
