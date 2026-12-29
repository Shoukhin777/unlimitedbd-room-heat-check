"""Read an EnergyPlus weather file (EPW), or make up a hot year for trying the tool out."""
import csv, datetime, math
import sun


def read(path):
    with open(path, encoding="utf-8", errors="replace", newline="") as f:
        lines = list(csv.reader(f))
    if not lines or lines[0][0].strip().upper() != "LOCATION" or len(lines) < 8768:
        raise ValueError("this is not a full-year EPW weather file")
    place = lines[0][1].strip()
    latitude, longitude, offset = (float(x) for x in lines[0][6:9])
    zone = datetime.timezone(datetime.timedelta(hours=offset))
    out = []
    for r in lines[8:]:
        if len(r) < 16:
            continue
        month, day, hour = int(r[1]), int(r[2]), int(r[3]) - 1       # EPW hour 1 is 00:00 to 01:00
        if (month, day) == (2, 29):
            continue
        air, sky, total, direct, diffuse = (float(r[i]) for i in (6, 12, 13, 14, 15))
        if not 50 < sky < 700:                                      # missing in some files
            sky = 5.670e-8 * (air + 273.15) ** 4 - 63               # usual value for a clear sky (ASHRAE)
        if not (-70 < air < 70 and all(0 <= v < 9999 for v in (total, direct, diffuse))):
            raise ValueError(f"missing or impossible weather value on {month:02d}-{day:02d} at {hour:02d}:00")
        middle = datetime.datetime(2026, month, day, hour, 30, tzinfo=zone)
        out.append({"month": month, "day": day, "hour": hour, "air": air, "sky": sky, "global": total, "direct": direct, "diffuse": diffuse,
                    "sun": sun.position(middle, latitude, longitude)})
    if len(out) != 8760:
        raise ValueError(f"expected 8760 hours, found {len(out)}")
    return place, out


def made_up(path):
    """Write an invented hot and humid year. It is for trying the tool, not for design."""
    zone, rows = datetime.timezone(datetime.timedelta(hours=6)), []
    for n in range(8760):
        t = datetime.datetime(2026, 1, 1, tzinfo=zone) + datetime.timedelta(hours=n)
        up = max(0.0, math.sin(math.radians(sun.position(t + datetime.timedelta(minutes=30), 24, 90)[0])))
        wet = 0.5 - 0.5 * math.cos(2 * math.pi * (t.timetuple().tm_yday - 15) / 365)
        air = 19 + 10 * wet ** 0.7 + (5.5 - 2.5 * wet) * math.sin(2 * math.pi * (t.hour - 8.5) / 24)
        direct = (800 - 450 * wet) * up ** 0.4 if up else 0.0
        diffuse = (110 + 190 * wet) * up ** 0.7
        v = ["0"] * 35
        v[:6] = [2026, t.month, t.day, t.hour + 1, 0, "made-up"]
        v[6], v[12] = f"{air:.1f}", round(5.670e-8 * (air + 273.15) ** 4 * (0.80 + 0.12 * wet))
        v[13], v[14], v[15] = round(direct * up + diffuse), round(direct), round(diffuse)
        rows.append(v)
    head = [["LOCATION", "Made-up hot town", "-", "-", "example", "0", "24.0", "90.0", "6.0", "10.0"], ["DESIGN CONDITIONS", 0],
            ["TYPICAL/EXTREME PERIODS", 0], ["GROUND TEMPERATURES", 0], ["HOLIDAYS/DAYLIGHT SAVINGS", "No", 0, 0, 0],
            ["COMMENTS 1", "Invented weather for examples"], ["COMMENTS 2", "Not for design"], ["DATA PERIODS", 1, 1, "Data", "Sunday", "1/1", "12/31"]]
    with open(path, "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(head + rows)
