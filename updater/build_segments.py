"""Rarely-run helper: turns "Street: A St to B St" into map coordinates.

Uses OpenStreetMap (ODbL). Writes updater/segments.json, which update_cameras.py
reads daily, so the daily job never has to query OpenStreetMap.

    python updater/build_segments.py <long_beach_osm.json> <glendale_osm.json>

The two inputs are Overpass responses ("out tags geom") of named streets.
"""
import collections, heapq, json, math, pathlib, re, sys

HERE = pathlib.Path(__file__).parent
ABBR = {"blvd": "boulevard", "ave": "avenue", "st": "street", "rd": "road", "dr": "drive", "ln": "lane",
        "pch": "pacific coast highway"}
# Places the cities name that are not in OpenStreetMap under that name.
LANDMARKS = {"la river": (33.88270, -118.18850)}        # where Atlantic Ave crosses the river
ALIASES = {("artesia boulevard", "harbor street"): "harbor avenue", ("central avenue", "doran avenue"): "doran street"}

LONG_BEACH = [
    "Artesia Blvd: Harbor St to Butler Ave", "2nd St: Bay Shore Ave to Appian Way", "Pacific Ave: Willow St to PCH",
    "E 7th St: Cherry Ave to Termino Ave", "Atlantic Ave: LA River to Artesia Blvd",
    "Long Beach Blvd: Victoria St to Market St", "Long Beach Blvd: San Antonio Dr to 45th St",
    "Long Beach Blvd: Artesia Blvd to 70th St", "Willow St: Pacific Ave to Atlantic Ave",
    "Anaheim St: Redondo Ave to Termino Ave", "Anaheim St: Atlantic Ave to Walnut Ave", "Santa Fe Ave: PCH to 21st St",
    "Ocean Blvd: Pacific Ave to Atlantic Ave", "E 7th St: Park Ave to Santiago Ave", "Shoreline Dr: Pine Ave to Ocean Blvd",
    "Cherry Ave: Wardlow Rd to Bixby Rd", "Ocean Blvd: Alamitos Ave to Orange Ave", "Bellflower Blvd: Stearns St to Willow St"]
GLENDALE = [
    "Glendale Ave: Monterey Rd to Verdugo Rd", "Brand Blvd: Magnolia Ave to Maple St", "Glenoaks Blvd: Kenilworth Ave to Central Ave",
    "San Fernando Rd: California Ave to Colorado St", "Glenoaks Blvd: Rosedale Ave to Cleveland Rd",
    "Glenoaks Blvd: Allen Ave to Ruberta Ave", "Brand Blvd: Harvard St to Lexington Dr", "Central Ave: Broadway to Doran Ave",
    "Chevy Chase Dr: Lilac Ln to Sinclair Ave"]


def norm(name):
    words = [ABBR.get(w, w) for w in name.lower().replace(".", "").split()]
    if len(words) > 1 and words[0] in ("e", "w", "n", "s", "east", "west", "north", "south"):
        words = words[1:]
    return " ".join(words)


def metres(a, b):
    k = math.cos(math.radians(a[0]))
    return math.hypot((a[0] - b[0]) * 111320, (a[1] - b[1]) * 111320 * k)


def solve(ways, street, a, b):
    nodes, graph = set(), collections.defaultdict(list)
    for w in ways[street]:
        mph = re.match(r"\d+", w["tags"].get("maxspeed", ""))
        pts = [(g["lat"], g["lon"]) for g in w["geometry"]]
        for p, q in zip(pts, pts[1:]):
            d = metres(p, q)
            graph[p].append((q, d, mph and int(mph.group())))
            graph[q].append((p, d, mph and int(mph.group())))
        nodes.update(pts)

    def crossings(name):
        if name in LANDMARKS:
            n = min(nodes, key=lambda p: metres(p, LANDMARKS[name]))
            return {n} if metres(n, LANDMARKS[name]) < 150 else set()
        name = ALIASES.get((street, name), name)
        others = {(g["lat"], g["lon"]) for w in ways[name] for g in w["geometry"]}
        # Within 40 m, not only shared nodes: divided roads have one line per direction.
        return {n for n in nodes if any(abs(n[0] - o[0]) < 5e-4 and metres(n, o) < 40 for o in others)}

    starts, ends = crossings(a), crossings(b)
    if not starts or not ends:
        return None, None, f"no crossing: {a if not starts else b}"
    best = None
    for s in starts:                       # Dijkstra to the nearest end crossing
        dist, prev, heap = {s: 0}, {}, [(0, s)]
        while heap:
            d, n = heapq.heappop(heap)
            if d > dist[n]:
                continue
            if n in ends:
                if best is None or d < best[0]:
                    path, speeds = [n], collections.Counter()
                    while n in prev:
                        n, seg, mph = prev[n]
                        path.append(n)
                        if mph:
                            speeds[mph] += seg
                    best = (d, path[::-1], speeds)
                break
            for m, seg, mph in graph[n]:
                if d + seg < dist.get(m, 1e9):
                    dist[m], prev[m] = d + seg, (n, seg, mph)
                    heapq.heappush(heap, (d + seg, m))
    if not best:
        return None, None, "crossings not connected"
    d, path, speeds = best
    return path, speeds, f"{d:.0f} m, limits by length {dict((k, round(v)) for k, v in speeds.items())}"


def load(path):
    ways = collections.defaultdict(list)
    for w in json.load(open(path, encoding="utf8"))["elements"]:
        ways[norm(w["tags"]["name"])].append(w)
    return ways


def main():
    out = {}
    for city, path, segs in (("long-beach", sys.argv[1], LONG_BEACH), ("glendale", sys.argv[2], GLENDALE)):
        ways = load(path)
        for seg in segs:
            street, ends = seg.split(": ")
            a, b = ends.split(" to ")
            pts, speeds, note = solve(ways, norm(street), norm(a), norm(b))
            print(f"{city:11}{seg:50}{note}")
            if pts:
                out[f"{city}|{seg}"] = {"path": [[round(x, 6), round(y, 6)] for x, y in pts],
                                        "osmLimit": speeds.most_common(1)[0][0] if speeds else None}
    (HERE / "segments.json").write_text(json.dumps(out, indent=1), encoding="utf8")


if __name__ == "__main__":
    main()
