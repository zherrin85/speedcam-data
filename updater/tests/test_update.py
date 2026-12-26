import pathlib, sys, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import update_cameras as u


def cam(i, limit=35, lat=34.0):
    return {"id": f"la-{i:03}", "city": "Los Angeles", "limit": limit, "path": [[lat, -118.3]]}


def feature(**kw):
    a = {"ID": "1-1", "System": "Warning Live", "Street_Seg": "3rd St", "From_": "A", "To_": "B", "Speed_Limi": 35,
         "Address_1": "EB 1 W 3RD ST", "Address_2": "WB 2 W 3RD ST"} | kw
    return {"attributes": a, "geometry": {"x": -118.28, "y": 34.06}}


class Tests(unittest.TestCase):
    def run_one(self, load, previous, **kw):
        return u.update({"Los Angeles": load}, previous, "2026-12-26", **kw)

    def test_newest_layer_sorts_by_year_not_text(self):
        self.assertEqual(u.newest_la_layer(["CameraSystem_120126", "CameraSystem_011527", "CameraLocations_09302027"]),
                         "CameraSystem_011527")

    def test_la_record(self):
        c = u.parse_la({"features": [feature()]})[0]
        self.assertEqual((c["dirs"], c["limit"], c["status"]), (["E", "W"], 35, "warning"))

    def test_reused_id_flagged(self):
        with self.assertRaises(u.Problem):
            u.check("LA", [], u.parse_la({"features": [feature(), feature(Street_Seg="Other St")]}))

    def test_known_mislabelled_camera_fixed_only_at_the_wrong_spot(self):
        wrong, right = feature(ID="12-6", Street_Seg="Tampa Ave"), feature(ID="12-6", Street_Seg="Tampa Ave")
        wrong["geometry"] = {"x": -118.462064, "y": 34.172115}
        right["geometry"] = {"x": -118.553463, "y": 34.251352}
        got = u.parse_la({"features": [wrong, right]})
        self.assertEqual([(c["id"], c["street"]) for c in got], [("la-4-6", "Burbank Blvd"), ("la-12-6", "Tampa Ave")])

    def test_unknown_status_is_not_announced(self):
        self.assertEqual(u.parse_la({"features": [feature(System="Under Construction")]})[0]["status"], "planned")

    def test_renamed_column_is_a_problem(self):
        f = feature(); del f["attributes"]["Speed_Limi"]
        with self.assertRaises(u.Problem):
            u.parse_la({"features": [f]})

    def test_long_beach_row_and_unknown_row(self):
        seg = {"long-beach|2nd St: A Ave to B Way": {"path": [[33.75, -118.1]], "osmLimit": 25}}
        row = "<tr><td>2nd St (E/B &amp; W/B): A Ave to B Way</td><td>October 7, 2026</td><td>December 7, 2026</td></tr>"
        c = u.parse_long_beach(row, seg)[0]
        self.assertEqual((c["dirs"], c["citeFrom"]), (["E", "W"], "2026-12-07"))
        with self.assertRaises(u.Problem):
            u.parse_long_beach(row + row.replace("2nd", "9th"), seg)

    def test_outage_keeps_old_cameras(self):
        prev = {"cameras": [cam(1)]}
        def down(): raise OSError("offline")
        data, changed, problems = self.run_one(down, prev)
        self.assertEqual((data, changed, len(problems)), (prev, False, 1))

    def test_suspicious_changes_held_until_accepted(self):
        prev = {"cameras": [cam(i) for i in range(20)]}
        for new in ([cam(i) for i in range(5)], [cam(i, limit=350) for i in range(20)], [cam(i, lat=34.1) for i in range(20)]):
            self.assertFalse(self.run_one(lambda: new, prev)[1])
        self.assertTrue(self.run_one(lambda: prev["cameras"][:5], prev, accept=True)[1])

    def test_normal_change_published(self):
        prev = {"cameras": [cam(i) for i in range(20)]}
        _, changed, problems = self.run_one(lambda: [cam(i) for i in range(21)], prev)
        self.assertEqual((changed, problems), (True, []))


unittest.main()
