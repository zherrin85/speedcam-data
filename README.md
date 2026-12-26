# LA County speed camera data

Speed safety camera locations in Los Angeles, Long Beach and Glendale, California, checked daily.

**Data:** [`data/cameras.json`](data/cameras.json)

This is an unofficial compilation. It can be wrong or out of date. Posted signs always come first.

| City | Source | Speed limits |
|---|---|---|
| Los Angeles | Public ArcGIS camera layer | From the layer, with one correction noted in `update_cameras.py` |
| Long Beach | Schedule table on [longbeach.gov](https://www.longbeach.gov/speedsafetysystem) | OpenStreetMap; `null` where unknown |
| Glendale | List kept by hand; planned, not active | Third-party list, July 2026 |

## Fields

- `path`: one `[lat, lon]` point, or a line for a stretch of street
- `dirs`: directions of travel enforced (`N`, `S`, `E`, `W`)
- `limit`: posted limit in mph, or `null` if unknown
- `status`: `planned`, `warning`, `citing`, or `scheduled` (then use `warnFrom` and `citeFrom`)

## Updating

`python updater/update_cameras.py` (standard library only). GitHub runs it daily.
If a city's data disappears or changes suspiciously, the old data is kept, the reason is written to
`data/review.txt`, and the run fails so the owner is emailed. After checking, run it with `--accept`.

## Credit

Street shapes and some speed limits © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright),
available under the [Open Database License](https://opendatacommons.org/licenses/odbl/).
