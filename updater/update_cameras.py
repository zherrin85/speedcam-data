"""Builds data/cameras.json from the cities' own published data.

    python updater/update_cameras.py            # fetch, check, write
    python updater/update_cameras.py --accept   # also accept changes the safety checks held back

Exit code 0: fine (file rewritten only if cameras changed).
Exit code 2: something looks wrong. The previous data for that city is kept and
             the reason is written to data/review.txt for a person to look at.
Standard library only.
"""
import datetime as dt, html, json, math, pathlib, re, sys, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT, REVIEW = ROOT / "data" / "cameras.json", ROOT / "data" / "review.txt"
SEGMENTS = ROOT / "updater" / "segments.json"
LA_SERVICES = "https://services.arcgis.com/G3nmNsarwQblLhip/arcgis/rest/services"
LB_PAGE = "https://www.longbeach.gov/speedsafetysystem"
DIRS = {"NB": "N", "SB": "S", "EB": "E", "WB": "W"}

# Glendale's site refuses automated requests, so this list is maintained by hand.
# Limits: third-party list dated July 2026. Not live yet; the app shows but never announces "planned".
GLENDALE = {
    "Glendale Ave: Monterey Rd to Verdugo Rd": 30, "Brand Blvd: Magnolia Ave to Maple St": 25,
    "Glenoaks Blvd: Kenilworth Ave to Central Ave": 40, "San Fernando Rd: California Ave to Colorado St": 35,
    "Glenoaks Blvd: Rosedale Ave to Cleveland Rd": 40, "Glenoaks Blvd: Allen Ave to Ruberta Ave": 40,
    "Brand Blvd: Harvard St to Lexington Dr": 25, "Central Ave: Broadway to Doran Ave": 35,
    "Chevy Chase Dr: Lilac Ln to Sinclair Ave": 30}

# Mistakes in LA's published layer. Each applies only while the wrong id is still at the wrong spot,
# so it switches itself off once LA corrects the record.
LA_FIXES = [
    # Dec 2026: camera 4-6 on Burbank Blvd carries a copy of Tampa Ave's (12-6) details. The street, cross streets and
    # directions are from LADOT's older layers; the limit is from OpenStreetMap; its true status is unknown.
    {"id": "la-12-6", "path": [[34.172115, -118.462064]],
     "use": {"id": "la-4-6", "street": "Burbank Blvd", "from": "Sepulveda Blvd", "to": "Kester Ave", "limit": 35, "dirs": ["E", "W"]}}]


class Problem(Exception):
    pass


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "speed-camera-data-updater/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def newest_la_layer(names):
    """The layer's name ends in a date (CameraSystem_120126), so a new one may appear at any time."""
    dated = []
    for n in names:
        m = re.fullmatch(r"CameraSystems?_(\d\d)(\d\d)(\d\d)", n)
        if m:
            mo, d, y = m.groups()
            dated.append((y + mo + d, n))
    if not dated:
        raise Problem("LA: no CameraSystem_<date> layer found; it may have been renamed")
    return max(dated)[1]


def parse_la(payload):
    if "error" in payload or payload.get("exceededTransferLimit"):
        raise Problem(f"LA: bad response {str(payload)[:200]}")
    out = []
    for f in payload["features"]:
        a, g = f["attributes"], f.get("geometry")
        try:
            status = {"warning live": "warning", "citation live": "citing"}.get(a["System"].strip().lower(), "planned")
            limit = int(a["Speed_Limi"]) if a["Speed_Limi"] else None
            dirs = sorted({DIRS[m.group()] for k in ("Address_1", "Address_2")
                           if (m := re.match(r"[NSEW]B", (a[k] or "").strip().upper()))})
            out.append({"id": f"la-{a['ID'].strip()}", "city": "Los Angeles", "street": a["Street_Seg"].strip(),
                        "from": a["From_"].strip(), "to": a["To_"].strip(), "limit": limit, "dirs": dirs, "status": status,
                        "path": [[round(g["y"], 6), round(g["x"], 6)]]})
        except (KeyError, TypeError, AttributeError, ValueError) as e:
            raise Problem(f"LA: record {a.get('ID')} could not be read ({e!r}); the layer's columns may have changed")
    for c in out:
        for fix in LA_FIXES:
            if c["id"] == fix["id"] and near(c, fix):
                c.update(fix["use"])
    return out


def near(a, b, metres=50):
    (p, q), (r, s) = a["path"][0], b["path"][0]
    return math.hypot(p - r, (q - s) * 0.83) * 111320 <= metres


def parse_long_beach(page, segments):
    out, unknown = [], []
    for row in re.findall(r"<tr.*?</tr>", page, re.S):
        c = [" ".join(html.unescape(re.sub(r"<[^>]+>", " ", x)).split()) for x in re.findall(r"<t[dh].*?</t[dh]>", row, re.S)]
        m = len(c) == 3 and re.fullmatch(r"(.+?) \(([^)]*)\): (.+?) to (.+)", c[0])
        if not m:
            continue
        street, dirs, a, b = m.groups()
        seg = segments.get(f"long-beach|{street}: {a} to {b}")
        if not seg:
            unknown.append(c[0])
            continue
        ds = re.findall(r"([NSEW])/B", dirs)
        dates = [dt.datetime.strptime(x, "%B %d, %Y").date().isoformat() for x in c[1:]]
        slug = re.sub(r"[^a-z0-9]+", "-", f"{street} {a} {b} {''.join(ds)}".lower())
        out.append({"id": f"lb-{slug}", "city": "Long Beach", "street": street, "from": a, "to": b, "limit": seg["osmLimit"],
                    "dirs": sorted(ds), "status": "scheduled", "warnFrom": dates[0], "citeFrom": dates[1], "path": seg["path"]})
    if not out:
        raise Problem("Long Beach: schedule table not found; the page may have changed")
    if unknown:
        raise Problem("Long Beach: new locations need coordinates (see build_segments.py): " + "; ".join(unknown))
    return out


def glendale(segments):
    return [{"id": "gl-" + re.sub(r"[^a-z0-9]+", "-", k.lower()), "city": "Glendale", "street": k.split(": ")[0],
             "from": k.split(": ")[1].split(" to ")[0], "to": k.split(" to ")[1], "limit": v, "dirs": [], "status": "planned",
             "path": segments[f"glendale|{k}"]["path"]} for k, v in GLENDALE.items()]


def check(city, old, new):
    """Changes too odd to publish without a person looking."""
    bad = []
    if len({c["id"] for c in new}) != len(new):
        bad.append("duplicate ids")
    for c in new:
        if not all(33.3 < la < 34.9 and -119.0 < lo < -117.3 for la, lo in c["path"]):
            bad.append(f"{c['id']} is outside LA/Orange County")
        if c["limit"] is not None and not 15 <= c["limit"] <= 65:
            bad.append(f"{c['id']} has limit {c['limit']}")
    before = {c["id"]: c for c in old}
    if old and len(new) < 0.9 * len(old):
        bad.append(f"count fell from {len(old)} to {len(new)}")
    changed = [i for i in new if i["id"] in before and i["limit"] != before[i["id"]]["limit"]]
    if len(changed) > 10:
        bad.append(f"{len(changed)} speed limits changed at once")
    for c in new:
        if c["id"] in before:
            if not near(before[c["id"]], c, 500):
                bad.append(f"{c['id']} moved more than 500 m")
    if bad:
        raise Problem(f"{city}: " + "; ".join(bad[:10]))


def load_la():
    names = [s["name"] for s in json.loads(fetch(f"{LA_SERVICES}?f=json"))["services"]]
    layer = newest_la_layer(names)
    return parse_la(json.loads(fetch(f"{LA_SERVICES}/{layer}/FeatureServer/0/query?where=1%3D1&outFields=*&outSR=4326&f=json")))


def update(sources, previous, today, accept=False):
    cams, problems = [], []
    for city, load in sources.items():
        old = [c for c in previous.get("cameras", []) if c["city"] == city]
        try:
            new = load()
            if not accept:
                check(city, old, new)
        except Exception as e:      # one city failing must not take down the others
            problems.append(str(e) if isinstance(e, Problem) else f"{city}: {e!r}")
            new = old
        cams += new
    cams.sort(key=lambda c: c["id"])
    changed = cams != previous.get("cameras")
    return ({"schema": 1, "updated": today, "attribution": "City of Los Angeles; City of Long Beach; © OpenStreetMap contributors",
             "cameras": cams} if changed else previous), changed, problems


def main():
    segments = json.loads(SEGMENTS.read_text(encoding="utf8"))
    previous = json.loads(OUT.read_text(encoding="utf8")) if OUT.exists() else {}
    data, changed, problems = update(
        {"Los Angeles": load_la, "Long Beach": lambda: parse_long_beach(fetch(LB_PAGE), segments),
         "Glendale": lambda: glendale(segments)},
        previous, dt.date.today().isoformat(), "--accept" in sys.argv)
    if changed:
        OUT.parent.mkdir(exist_ok=True)
        OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf8", newline="\n")
    if problems:
        REVIEW.write_text("\n".join(problems) + "\n", encoding="utf8")
    else:
        REVIEW.unlink(missing_ok=True)
    print(f"{len(data['cameras'])} cameras, {'changed' if changed else 'no change'}", *problems, sep="\n")
    return 2 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
