import contextlib, io, json, math, tempfile, unittest
from pathlib import Path
import heat, tool, weather

HERE = Path(__file__).resolve().parent


def box(**change):
    b = {**tool.DEFAULT, "floor_area": 10, "height": 3, "air_changes": 0, "gain_day": 0, "gain_night": 0,
         "roof": {"area": 10, "u": 2, "absorptance": 0.5}, **change}
    return tool.check(b)


def hours(air, total=0, direct=0, diffuse=0, sun=(-10, 0), sky=0):
    return [{"month": 1 + n // 24 // 31, "day": 1 + n // 24 % 31, "hour": n % 24, "air": air(n) if callable(air) else air,
             "sky": 5.670e-8 * ((air(n) if callable(air) else air) + 273.15) ** 4 - sky,
             "global": total, "direct": direct, "diffuse": diffuse, "sun": sun} for n in range(24 * 60)]


class PhysicsTest(unittest.TestCase):
    def test_no_heat_means_outside_temperature(self):
        self.assertAlmostEqual(heat.year(box(), hours(20))["inside"][-1], 20)

    def test_sun_on_the_roof_by_hand(self):
        """0.5 of 500 W/m2 over 25 W/m2K makes the roof act as if it were 10 C warmer outside."""
        self.assertAlmostEqual(heat.year(box(), hours(20, total=500))["inside"][-1], 30, places=6)

    def test_clear_sky_cools_the_roof(self):
        self.assertAlmostEqual(heat.year(box(), hours(20, sky=100))["inside"][-1], 20 - 0.9 * 100 / 25, places=6)

    def test_heat_in_equals_heat_out(self):
        """In a steady state, all heat added must leave through the roof, the glass and the air."""
        b = box(air_changes=1, gain_day=20, gain_night=20, windows=[{"facing": 0, "area": 3, "u": 5, "g": 0.6}])
        act, mass = heat.loads(b, hours(20, total=300, diffuse=300)[0]), 20.0
        for _ in range(2000):
            mass, air, surface = heat.step(b, act, 1, 20, mass, 0)
        behind = 1 / (1 / 20 - 1 / (9.1 * 25))
        out = behind * (mass - act["solid_out"]) + 15 * (surface - act["glass_out"]) + 0.33 * 30 * (air - 20)
        spread = 100 + act["source"]["window sun"]
        straight_out = 15 / (9.1 * 45) * spread                         # ISO 13790 sends this part of it directly out through the glass
        self.assertAlmostEqual(out + straight_out, 100 + spread, places=6)

    def test_daily_swing_against_small_steps(self):
        """The same network solved separately in steps of 4 seconds."""
        b = box(roof={"area": 10, "u": 4, "absorptance": 0}, air_changes=2)

        def outside(h):
            return 25 + 5 * math.sin(2 * math.pi * h / 24)
        got = heat.year(b, hours(lambda n: outside(n + 0.5)))["inside"][-24:]
        to_mass, to_air, vent, mass, want = 9.1 * 25, 3.45 * 45, 0.33 * 2 * 30, 25.0, []
        behind, through = 1 / (1 / 40 - 1 / to_mass), vent * to_air / (vent + to_air)
        for n in range(24 * 40 * 900):
            t = outside((n + 0.5) / 900)
            surface = (to_mass * mass + through * t) / (to_mass + through)
            mass += (behind * (t - mass) + to_mass * (surface - mass)) * 4 / 1.65e6
            if n >= 24 * 39 * 900:
                want.append(0.7 * surface + 0.3 * (to_air * surface + vent * t) / (to_air + vent))
        want = [sum(want[h * 900:h * 900 + 900]) / 900 for h in range(24)]
        self.assertLess(max(abs(x - y) for x, y in zip(got, want)), 0.05)

    def test_cooling_energy_by_hand(self):
        """Air at 26, 36 outside: 10 C across the roof (20 W/K) and the inside air film (3.45 * 45 W/K)."""
        got = heat.year(box(), hours(36))["cooling_kwh"]
        self.assertAlmostEqual(got, 10 / (1 / 20 + 1 / 155.25) / 1000 * 24 * 60, places=5)

    def test_sun_on_surfaces(self):
        h = {"sun": (1e-9, 90.0), "direct": 100, "diffuse": 0, "global": 0}
        self.assertAlmostEqual(heat.on_surface(h, 90), 100)
        self.assertAlmostEqual(heat.on_surface(h, 150), 50)
        self.assertAlmostEqual(heat.on_surface(h, 270), 0)
        self.assertAlmostEqual(heat.on_surface({**h, "direct": 0, "diffuse": 100, "global": 100}, 0), 60)

    def test_night_air_only_cools(self):
        b = box(air_changes=1, night_air={"from": 22, "to": 6, "changes": 10})
        self.assertEqual([heat.air_changes(b, {"hour": h, "air": 20}, 25) for h in (21, 22, 5, 6)], [1, 10, 10, 1])
        self.assertEqual(heat.air_changes(b, {"hour": 23, "air": 30}, 25), 1)
        b["night_air"].update({"from": 1, "to": 5})
        self.assertEqual([heat.air_changes(b, {"hour": h, "air": 20}, 25) for h in (0, 1, 4, 12)], [1, 10, 10, 1])

    def test_comfort_limit(self):
        self.assertAlmostEqual(heat.comfort_limits(hours(25))[-1], 29.05)       # 0.31 * 25 + 21.3
        self.assertAlmostEqual(heat.comfort_limits(hours(40))[-1], 31.685)      # held at 33.5


class CommandTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.epw = Path(cls.folder.name, "x.epw")
        weather.made_up(cls.epw)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def run_tool(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            return tool.main([str(a) for a in args]), out.getvalue()

    def test_example(self):
        report = Path(self.folder.name, "r.json")
        code, text = self.run_tool(HERE / "example.json", self.epw, "--json", report)
        self.assertEqual(code, 0, text)
        cases = {c["name"]: c for c in json.loads(report.read_text(encoding="utf-8"))["cases"]}
        self.assertEqual(len(cases), 6)
        base = cases["As it is"]
        for name in ("White roof", "Insulated roof, 50 mm", "Window shades", "Windows open at night"):
            self.assertLess(cases[name]["cooling_kwh"], base["cooling_kwh"], name)
        self.assertEqual(min(cases.values(), key=lambda c: c["too_hot_hours"])["name"], "All together")
        self.assertIn("invented", self.run_tool("--make-weather", Path(self.folder.name, "y.epw"))[1])

    def test_weather_file(self):
        place, h = weather.read(self.epw)
        self.assertEqual((place, len(h), h[0]["hour"], h[-1]["month"]), ("Made-up hot town", 8760, 0, 12))
        self.assertTrue(all(x["sun"][0] > 0 for x in h if x["direct"] > 50))
        broken = Path(self.folder.name, "b.epw")
        lines = self.epw.read_text(encoding="utf-8").splitlines()
        broken.write_text("\n".join(lines[:100]), encoding="utf-8")
        self.assertEqual(self.run_tool(HERE / "example.json", broken)[0], 2)
        fields = lines[20].split(",")
        fields[6] = "99.9"                                   # EPW code for a missing value
        broken.write_text("\n".join([*lines[:20], ",".join(fields), *lines[21:]]), encoding="utf-8")
        self.assertIn("missing or impossible", self.run_tool(HERE / "example.json", broken)[1])

    def test_wrong_home_files(self):
        good = json.loads((HERE / "example.json").read_text(encoding="utf-8"))
        path = Path(self.folder.name, "h.json")
        for edit, word in (({"floor_area": -1}, "floor_area"), ({"mass": "soft"}, "mass"), ({"options": [{"name": "x", "change": {"rof": {}}}]}, "unknown change"),
                           ({"windows": [{"facing": 0, "area": 2, "u": 5}]}, "g must be")):
            path.write_text(json.dumps({**good, **edit}), encoding="utf-8")
            code, text = self.run_tool(path, self.epw)
            self.assertEqual(code, 2)
            self.assertIn(word, text)


if __name__ == "__main__":
    unittest.main()
