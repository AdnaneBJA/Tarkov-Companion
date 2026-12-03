import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core import (RaidState, MapInfo, Position, Projection, guess_map_by_bounds,  # noqa: E402
                  map_from_log_text, parse_screenshot_name)

CUSTOMS = {
    "key": "customs", "transform": [0.239, 168.65, 0.239, 136.35], "rotation": 180,
    "bounds": [[698, -307], [-372, 237]],
    "base": {"file": "customs/base.png", "box": [0, 0, 1, 1]},
    "layers": [{"name": "2nd Floor", "file": "x", "box": [0, 0, 1, 1],
                "extents": [{"height": [2.7, 6.5], "bounds": [[[243, 190], [165, 125], "dorms"]]}]}],
}


class TestParse(unittest.TestCase):
    def test_standard_name(self):
        p = parse_screenshot_name("2024-01-02[13-37]_-118.46, 1.03, 132.39_0.00, -0.47, 0.00, 0.88_19.81 (0).png")
        self.assertIsNotNone(p)
        self.assertAlmostEqual(p.x, -118.46)
        self.assertAlmostEqual(p.y, 1.03)
        self.assertAlmostEqual(p.z, 132.39)
        self.assertAlmostEqual(p.qy, -0.47)
        self.assertAlmostEqual(p.qw, 0.88)

    def test_without_suffix(self):
        p = parse_screenshot_name("2025-06-01[09-05]_200.10, 4.50, 150.00_0.0, 0.0, 0.0, 1.0 (1).png")
        self.assertAlmostEqual(p.x, 200.10)

    def test_rejects_other_files(self):
        self.assertIsNone(parse_screenshot_name("desktop.ini"))
        self.assertIsNone(parse_screenshot_name("2024-01-02[13-37] (0).png"))


class TestProjection(unittest.TestCase):
    def test_box_and_heading(self):
        pr = Projection((0.239, 168.65, 0.239, 136.35), 180)
        x0, y0, x1, y1 = pr.box([[698, -307], [-372, 237]])
        self.assertAlmostEqual(x1 - x0, 1070 * 0.239, places=3)
        # looking toward +z on a map rotated 180° = toward the bottom of the screen
        self.assertAlmostEqual(pr.heading_deg(Position(0, 0, 0)), 180.0, places=3)


class TestDetection(unittest.TestCase):
    def test_log(self):
        log = ("2025-01-01 20:00:00.000|1.0|Info|application|TRACE-NetworkGameCreate profileStatus: "
               "'Profileid: abc, Status: Busy, RaidMode: Online, Ip: x, Port: 1, Location: RezervBase, Sid: y'")
        self.assertEqual(map_from_log_text(log), "reserve")
        self.assertEqual(map_from_log_text("Location: bigmap,"), "customs")
        self.assertEqual(map_from_log_text("Location: factory4_night,"), "factory")

    def test_bounds_and_layer(self):
        m = MapInfo.from_json(CUSTOMS)
        p = Position(200, 4.0, 150)
        self.assertEqual(guess_map_by_bounds([m], p), "customs")
        self.assertEqual(m.layer_for(p)["name"], "2nd Floor")
        self.assertIsNone(m.layer_for(Position(200, 0.5, 150)))
        self.assertIsNone(guess_map_by_bounds([m], Position(5000, 0, 0)))


class TestRaid(unittest.TestCase):
    def test_lifecycle(self):
        r = RaidState()
        L = "2025-01-01 20:0{}:00.000 +01:00|1.0|Info|application|"
        r.feed(L.format(0) + "scene preset path:maps/customs_preset.bundle")
        self.assertEqual(r.state, r.LOADING)
        r.feed(L.format(1) + "TRACE-NetworkGameCreate profileStatus: 'Location: bigmap, shortId: ABC123'")
        self.assertEqual((r.map, r.raid_counter), ("customs", 1))
        r.feed(L.format(2) + "GameStarted:1.0 real:1.0")
        self.assertEqual(r.state, r.ACTIVE)
        r.feed("2025-01-01 20:07:30.000|1.0|Info|push-notifications|Got notification | UserMatchOver")
        self.assertEqual(r.state, r.ENDED)
        self.assertAlmostEqual(r.elapsed(), 330, delta=1)
        r.feed(L.format(8) + "TRACE-NetworkGameCreate profileStatus: 'Location: Woods, shortId: XYZ789'")
        self.assertEqual((r.map, r.raid_counter, r.elapsed()), ("woods", 2, None))


if __name__ == "__main__":
    unittest.main()
