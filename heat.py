"""Hourly heat balance of a simple home for one year, with the 5R1C network of ISO 13790 (three temperatures: air,
surfaces, mass). Sun and sky act on walls and roof through the usual equivalent outside temperature."""
import math

OUTSIDE = 25.0                        # W/m2K, outside surface (ISO 6946: 0.04 m2K/W)
MASS = {"light": (110e3, 2.5), "medium": (165e3, 2.5), "heavy": (260e3, 3.0)}      # J/K and m2 of mass surface, per m2 of floor
GROUND = 0.2                          # share of sunlight that the ground reflects
AIR = 0.33                            # Wh/m3K
GLAZE = 0.9                           # daily sun reaches glass at a slant and passes less than the rated g
EMIT = 0.9                            # heat radiation from outside surfaces


def on_surface(hour, facing):
    """Sunlight on a vertical surface, W/m2: direct, half of the sky, and light from the ground."""
    elevation, azimuth = hour["sun"]
    direct = 0.0
    if elevation > 0:
        direct = hour["direct"] * max(0.0, math.cos(math.radians(elevation)) * math.cos(math.radians(azimuth - facing)))
    return direct + 0.5 * hour["diffuse"] + 0.5 * GROUND * hour["global"]


def to_sky(hour):
    """Heat that a horizontal surface at air temperature loses to the colder sky, W/m2."""
    return EMIT * (5.670e-8 * (hour["air"] + 273.15) ** 4 - hour["sky"])


def loads(b, hour):
    """What acts on the home in this hour, apart from its own temperature."""
    sky = to_sky(hour) / OUTSIDE
    r = b["roof"]
    solid, glass = r["u"] * r["area"], 0.0
    source = {"roof sun": solid * r["absorptance"] * hour["global"] / OUTSIDE, "wall sun": 0.0, "window sun": 0.0}
    lost, glass_lost = solid * sky, 0.0
    for w in b["walls"]:
        ua = w["u"] * w["area"]
        solid += ua
        lost += ua * 0.5 * sky                                          # a wall sees half of the sky
        source["wall sun"] += ua * w["absorptance"] * on_surface(hour, w["facing"]) / OUTSIDE
    for w in b["windows"]:
        ua = w["u"] * w["area"]
        glass += ua
        glass_lost += ua * 0.5 * sky
        source["window sun"] += GLAZE * w["g"] * w["shade"] * w["area"] * on_surface(hour, w["facing"])
    source["people and devices"] = b["floor_area"] * (b["gain_day"] if 8 <= hour["hour"] < 23 else b["gain_night"])
    return {"solid": solid, "glass": glass, "source": source,
            "solid_out": hour["air"] + ((source["roof sun"] + source["wall sun"] - lost) / solid if solid else 0.0),
            "glass_out": hour["air"] - (glass_lost / glass if glass else 0.0)}


def air_changes(b, hour, inside):
    """Night ventilation counts only while it is cooler outside."""
    night = b.get("night_air")
    if night and hour["air"] < inside:
        start, end, now = night["from"], night["to"], hour["hour"]
        if start <= now < end if start < end else now >= start or now < end:
            return max(b["air_changes"], night["changes"])
    return b["air_changes"]


def step(b, act, changes, outside, mass, cooling):
    """One hour of the network. `cooling` is heat added to the air in W (negative cools).
    Return (mass temperature at the end, air, surface)."""
    floor = b["floor_area"]
    capacity, share = MASS[b["mass"]]
    all_surface, mass_surface = 4.5 * floor, share * floor
    to_air, to_mass = 3.45 * all_surface, 9.1 * mass_surface
    vent = AIR * changes * floor * b["height"]
    solid = min(act["solid"], 0.95 * to_mass)
    behind = 1 / (1 / solid - 1 / to_mass) if solid else 0.0
    people, sun = act["source"]["people and devices"], act["source"]["window sun"]
    air_heat = 0.5 * people + cooling
    spread = 0.5 * people + sun
    mass_heat = mass_surface / all_surface * spread
    surface_heat = max(0.0, 1 - mass_surface / all_surface - act["glass"] / (9.1 * all_surface)) * spread
    through_air = vent * to_air / (vent + to_air)
    air_side = to_air / (vent + to_air) * (air_heat + vent * outside)       # what the air passes on to the surfaces
    two = through_air + act["glass"]
    three = two * to_mass / (two + to_mass)
    surface_in = surface_heat + act["glass"] * act["glass_out"] + air_side
    total = mass_heat + behind * act["solid_out"] + to_mass / (two + to_mass) * surface_in
    c = capacity * floor / 3600
    end = (mass * (c - 0.5 * (three + behind)) + total) / (c + 0.5 * (three + behind))
    middle = (mass + end) / 2
    surface = (to_mass * middle + surface_in) / (to_mass + two)
    air = (to_air * surface + vent * outside + air_heat) / (to_air + vent)
    return end, air, surface


def year(b, weather):
    """Run the year twice and keep the second, so that the start temperature does not matter."""
    free = cooled = weather[0]["air"]
    free_air = cooled_air = free
    inside, sources, cooling = [], {}, 0.0
    for final in (False, True):
        for hour in weather:
            act = loads(b, hour)
            free, free_air, surface = step(b, act, air_changes(b, hour, free_air), hour["air"], free, 0.0)
            changes = air_changes(b, hour, cooled_air)
            end, air, _ = step(b, act, changes, hour["air"], cooled, 0.0)
            need = 0.0
            if air > b["cool_to"]:
                trial = -10.0 * b["floor_area"]
                _, lower, _ = step(b, act, changes, hour["air"], cooled, trial)
                need = trial * (b["cool_to"] - air) / (lower - air)         # the network is linear
                end, air, _ = step(b, act, changes, hour["air"], cooled, need)
            cooled, cooled_air = end, air
            if final:
                cooling -= need / 1000
                for k, v in act["source"].items():
                    sources[k] = sources.get(k, 0.0) + v / 1000
                inside.append(0.3 * free_air + 0.7 * surface)               # felt temperature, as in ISO 13790
    return {"inside": inside, "cooling_kwh": cooling, "sources_kwh": sources}


def comfort_limits(weather):
    """Upper limit of the adaptive comfort range for each hour (ASHRAE 55, 80 % acceptability).

    It uses a running mean of earlier days, held inside the range the model was made for (10 to 33.5 C)."""
    days = [sum(h["air"] for h in weather[i:i + 24]) / 24 for i in range(0, len(weather), 24)]
    mean, out = sum(days[-7:]) / 7, []
    for d in days:
        out += [0.31 * max(10.0, min(33.5, mean)) + 21.3] * 24
        mean = 0.8 * mean + 0.2 * d
    return out


def judge(result, weather):
    limits, inside = comfort_limits(weather), result["inside"]
    top = max(range(len(inside)), key=inside.__getitem__)
    return {"too_hot_hours": sum(t > m for t, m in zip(inside, limits)),
            "too_hot_night_hours": sum(t > m for t, m, h in zip(inside, limits, weather) if h["hour"] >= 22 or h["hour"] < 6),
            "peak": round(inside[top], 1), "peak_at": f"{weather[top]['month']:02d}-{weather[top]['day']:02d} {weather[top]['hour']:02d}:00",
            "mean": round(sum(inside) / len(inside), 1), "cooling_kwh": round(result["cooling_kwh"]),
            "sources_kwh": {k: round(v) for k, v in result["sources_kwh"].items()}}
