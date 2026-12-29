"""How hot does this home get, and what would help most?

  python tool.py house.json weather.epw            compare the home with the improvements in the file
  python tool.py --make-weather example.epw        write an invented hot year to try the tool

Created and owned by Shoukhin."""
import argparse, copy, json, math, sys
from pathlib import Path
import heat, weather

DEFAULT = {"height": 3.0, "mass": "medium", "air_changes": 1.0, "gain_day": 4.0, "gain_night": 2.0, "cool_to": 26.0, "walls": [], "windows": []}


def check(b):
    def number(data, name, low, high, what):
        v = data.get(name)
        if type(v) not in (int, float) or not math.isfinite(v) or not low <= v <= high:
            raise ValueError(f"{what}: {name} must be a number from {low} to {high}")
    number(b, "floor_area", 1, 1e5, "home")
    number(b, "height", 1.5, 20, "home")
    number(b, "air_changes", 0, 50, "home")
    number(b, "gain_day", 0, 200, "home")
    number(b, "gain_night", 0, 200, "home")
    number(b, "cool_to", 15, 35, "home")
    if b["mass"] not in heat.MASS:
        raise ValueError("mass must be light, medium or heavy")
    for name, items in (("roof", [b["roof"]]), ("wall", b["walls"])):
        for i in items:
            number(i, "area", 0, 1e5, name)
            number(i, "u", 0.05, 10, name)
            number(i, "absorptance", 0, 1, name)
    for w in b["windows"]:
        w.setdefault("shade", 1.0)
        number(w, "area", 0, 1e4, "window")
        number(w, "u", 0.3, 10, "window")
        number(w, "g", 0, 1, "window")
        number(w, "shade", 0, 1, "window")
    for w in b["walls"] + b["windows"]:
        number(w, "facing", -360, 360, "wall or window")
    if b.get("night_air"):
        for k, high in (("from", 23), ("to", 23), ("changes", 50)):
            number(b["night_air"], k, 0, high, "night_air")
    return b


def change(base, edit):
    """Apply one improvement. For walls and windows, the change is applied to every one of them."""
    b = copy.deepcopy(base)
    for key, value in edit.items():
        if key in ("walls", "windows"):
            for item in b[key]:
                item.update(value)
        elif key == "roof":
            b["roof"].update(value)
        elif key in DEFAULT or key == "night_air":
            b[key] = value
        else:
            raise ValueError("unknown change: " + key)
    return b


def study(data, hours):
    base = check({**DEFAULT, **{k: v for k, v in data.items() if k not in ("options", "name")}})
    cases = [("As it is", base)] + [(str(o["name"])[:40], check(change(base, o["change"]))) for o in data.get("options", [])]
    if len(cases) > 2:
        together = base
        for o in data["options"]:
            together = change(together, o["change"])
        cases.append(("All together", check(together)))
    return [{"name": n, **heat.judge(heat.year(b, hours), hours)} for n, b in cases]


def main(argv=None):
    p = argparse.ArgumentParser(description="Yearly overheating check for a simple home")
    p.add_argument("home", nargs="?")
    p.add_argument("weather", nargs="?")
    p.add_argument("--json", type=Path, help="write the full result")
    p.add_argument("--make-weather", type=Path, metavar="FILE")
    a = p.parse_args(argv)
    try:
        if a.make_weather:
            weather.made_up(a.make_weather)
            print("wrote invented weather to", a.make_weather)
            return 0
        if not a.home or not a.weather:
            p.error("give a home file and a weather file")
        data = json.loads(Path(a.home).read_text(encoding="utf-8"))
        place, hours = weather.read(a.weather)
        rows = study(data, hours)
        if a.json:
            a.json.write_text(json.dumps({"home": data.get("name"), "weather": place, "cases": rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print("error:", ("missing " + str(e)) if isinstance(e, KeyError) else e, file=sys.stderr)
        return 2
    print(f"{data.get('name', 'Home')}, weather: {place}\n")
    print(f"{'':32}{'Too hot':>9}{'at night':>10}{'Peak':>8}{'Cooling to ' + format(rows and data.get('cool_to', 26), 'g') + ' C':>18}")
    for r in rows:
        print(f"{r['name']:32}{r['too_hot_hours']:7} h{r['too_hot_night_hours']:8} h{r['peak']:6} C{r['cooling_kwh']:14} kWh")
    s = rows[0]["sources_kwh"]
    total = sum(s.values()) or 1
    print("\nHeat added as it is: " + ", ".join(f"{k} {100 * v / total:.0f} %" for k, v in sorted(s.items(), key=lambda x: -x[1])))
    print("Too hot means above the adaptive comfort limit for that week's weather, without cooling.")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
