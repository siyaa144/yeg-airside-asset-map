import io
import json
import tempfile
import zipfile
from datetime import date, timedelta
from pathlib import Path

import shapefile
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from .models import Asset, AssetEdit, Boundary, Condition, Source
from .osm import clip_to_boundary, extract
from .quality import run_checks

# A ~1.1 km x 1.1 km square boundary near YEG.
BOUNDARY = {
    "type": "Polygon",
    "coordinates": [[[-113.60, 53.30], [-113.585, 53.30], [-113.585, 53.31], [-113.60, 53.31], [-113.60, 53.30]]],
}
INSIDE = {"type": "Point", "coordinates": [-113.59, 53.305]}
FAR_OUTSIDE = {"type": "Point", "coordinates": [-113.50, 53.305]}  # ~5.5 km east


def make_asset(**kwargs):
    defaults = {"asset_type": "building", "geometry": INSIDE, "source": Source.OSM}
    defaults.update(kwargs)
    return Asset.objects.create(**defaults)


def checks_for(asset):
    return {i.check for i in run_checks() if i.asset.pk == asset.pk}


class OsmExtractTests(TestCase):
    def osm(self, *elements):
        nodes = [
            {"type": "node", "id": 1, "lat": 53.300, "lon": -113.600},
            {"type": "node", "id": 2, "lat": 53.300, "lon": -113.590},
            {"type": "node", "id": 3, "lat": 53.305, "lon": -113.590},
        ]
        return {"elements": nodes + list(elements)}

    def test_closed_area_way_becomes_polygon(self):
        way = {"type": "way", "id": 10, "nodes": [1, 2, 3, 1], "tags": {"aeroway": "apron"}}
        features, _ = extract(self.osm(way))
        self.assertEqual(features[0]["geometry"]["type"], "Polygon")
        self.assertEqual(features[0]["properties"]["asset_type"], "apron")
        self.assertEqual(features[0]["properties"]["source_ref"], "way/10")

    def test_taxiway_stays_a_line_and_uses_ref_as_name(self):
        way = {"type": "way", "id": 11, "nodes": [1, 2, 3], "tags": {"aeroway": "taxiway", "ref": "A"}}
        features, _ = extract(self.osm(way))
        self.assertEqual(features[0]["geometry"]["type"], "LineString")
        self.assertEqual(features[0]["properties"]["name"], "A")

    def test_way_with_missing_node_is_skipped(self):
        way = {"type": "way", "id": 12, "nodes": [1, 99], "tags": {"aeroway": "taxiway"}}
        features, _ = extract(self.osm(way))
        self.assertEqual(features, [])

    def test_untagged_features_are_skipped(self):
        way = {"type": "way", "id": 13, "nodes": [1, 2], "tags": {"highway": "service"}}
        features, _ = extract(self.osm(way))
        self.assertEqual(features, [])

    def test_clip_drops_far_buildings_but_keeps_aeroway_features(self):
        features = [
            {"geometry": FAR_OUTSIDE, "properties": {"asset_type": "building"}},
            {"geometry": FAR_OUTSIDE, "properties": {"asset_type": "navaid"}},
            {"geometry": INSIDE, "properties": {"asset_type": "building"}},
        ]
        kept = clip_to_boundary(features, BOUNDARY)
        self.assertEqual([f["properties"]["asset_type"] for f in kept], ["navaid", "building"])


class ImportTests(TestCase):
    def test_reimport_updates_instead_of_duplicating(self):
        collection = {
            "type": "FeatureCollection",
            "features": [
                {"type": "Feature", "geometry": BOUNDARY,
                 "properties": {"asset_type": "aerodrome_boundary", "name": "Test", "source_ref": "relation/1"}},
                {"type": "Feature", "geometry": INSIDE,
                 "properties": {"asset_type": "gate", "name": "52", "surface": "", "source_ref": "node/5", "tags": {}}},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "extract.geojson"
            path.write_text(json.dumps(collection))
            call_command("import_osm", file=str(path), stdout=io.StringIO())
            asset = Asset.objects.get()
            asset.condition = Condition.POOR  # our own data…
            asset.save()
            call_command("import_osm", file=str(path), stdout=io.StringIO())

        self.assertEqual(Asset.objects.count(), 1)
        self.assertEqual(Boundary.objects.count(), 1)
        asset = Asset.objects.get()
        self.assertEqual(asset.asset_id, "YEG-GTE-0001")
        self.assertEqual(asset.condition, Condition.POOR)  # …survives a re-import


class AssetIdTests(TestCase):
    def test_ids_increment_per_type(self):
        self.assertEqual(make_asset(asset_type="runway").asset_id, "YEG-RWY-0001")
        self.assertEqual(make_asset(asset_type="runway").asset_id, "YEG-RWY-0002")
        self.assertEqual(make_asset(asset_type="gate").asset_id, "YEG-GTE-0001")


class QualityCheckTests(TestCase):
    def setUp(self):
        Boundary.objects.create(name="Test", geometry=BOUNDARY)

    def test_self_intersecting_polygon_is_invalid(self):
        bowtie = {"type": "Polygon", "coordinates": [[[-113.6, 53.3], [-113.59, 53.31], [-113.59, 53.3], [-113.6, 53.31], [-113.6, 53.3]]]}
        self.assertIn("invalid_geometry", checks_for(make_asset(geometry=bowtie)))

    def test_duplicate_points_same_type(self):
        make_asset(asset_type="gate", name="1")
        dup = make_asset(asset_type="gate", name="1")
        self.assertIn("duplicate", checks_for(dup))

    def test_same_location_different_type_is_not_duplicate(self):
        make_asset(asset_type="gate", name="1")
        other = make_asset(asset_type="sign")
        self.assertNotIn("duplicate", checks_for(other))

    def test_outside_boundary_flagged_but_navaids_exempt(self):
        self.assertIn("outside_boundary", checks_for(make_asset(geometry=FAR_OUTSIDE)))
        self.assertNotIn("outside_boundary", checks_for(make_asset(asset_type="navaid", name="ILS", geometry=FAR_OUTSIDE)))
        self.assertNotIn("outside_boundary", checks_for(make_asset(asset_type="sign")))

    def test_runway_requires_name_and_surface(self):
        runway = make_asset(asset_type="runway", geometry={"type": "LineString", "coordinates": [[-113.6, 53.3], [-113.59, 53.31]]})
        messages = [i.message for i in run_checks() if i.asset.pk == runway.pk and i.check == "missing_attribute"]
        self.assertEqual(len(messages), 2)

    def test_inspection_overdue_and_never(self):
        old = make_asset(last_inspected=date.today() - timedelta(days=400))
        recent = make_asset(asset_type="sign", last_inspected=date.today() - timedelta(days=10))
        never = make_asset(asset_type="hangar")
        self.assertIn("inspection_overdue", checks_for(old))
        self.assertEqual(checks_for(recent), set())
        self.assertIn("never_inspected", checks_for(never))

    def test_gnss_accuracy(self):
        good = make_asset(asset_type="sign", source=Source.FIELD_GNSS, gnss_accuracy_m=3, last_inspected=date.today())
        bad = make_asset(asset_type="light_pole", source=Source.FIELD_GNSS, gnss_accuracy_m=25, last_inspected=date.today())
        self.assertNotIn("gnss_accuracy", checks_for(good))
        self.assertIn("gnss_accuracy", checks_for(bad))


class ViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("inspector", password="test-pass-123")
        Boundary.objects.create(name="Test", geometry=BOUNDARY)
        self.gate = make_asset(asset_type="gate", name="52")
        self.apron = make_asset(
            asset_type="apron", surface="concrete",
            geometry=BOUNDARY,
        )
        self.taxiway = make_asset(
            asset_type="taxiway", name="A",
            geometry={"type": "LineString", "coordinates": [[-113.6, 53.3], [-113.59, 53.31]]},
        )

    def test_public_pages_load(self):
        for name in ("map", "quality"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        self.assertEqual(self.client.get(reverse("asset_detail", args=[self.gate.asset_id])).status_code, 200)

    def test_geojson_filters(self):
        data = self.client.get(reverse("assets_geojson"), {"type": "gate"}).json()
        self.assertEqual([f["properties"]["asset_id"] for f in data["features"]], [self.gate.asset_id])
        data = self.client.get(reverse("assets_geojson"), {"overdue": "1"}).json()
        self.assertEqual(len(data["features"]), 3)  # none inspected yet

    def test_edit_requires_login(self):
        url = reverse("asset_detail", args=[self.gate.asset_id])
        response = self.client.post(url, {"condition": "poor"})
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])
        self.gate.refresh_from_db()
        self.assertEqual(self.gate.condition, Condition.UNKNOWN)

    def test_edit_writes_history_per_changed_field(self):
        self.client.login(username="inspector", password="test-pass-123")
        url = reverse("asset_detail", args=[self.gate.asset_id])
        self.client.post(url, {"name": "52", "condition": "poor", "surface": "", "last_inspected": "2026-11-01", "notes": ""})
        edits = {e.field_name: e for e in AssetEdit.objects.filter(asset=self.gate)}
        self.assertEqual(set(edits), {"condition", "last_inspected"})
        self.assertEqual(edits["condition"].old_value, "unknown")
        self.assertEqual(edits["condition"].new_value, "poor")
        self.assertEqual(edits["condition"].edited_by, self.user)

    def test_collect_creates_gnss_point(self):
        self.assertEqual(self.client.get(reverse("collect")).status_code, 302)  # login required
        self.client.login(username="inspector", password="test-pass-123")
        response = self.client.post(reverse("collect"), {
            "asset_type": "light_pole", "name": "", "condition": "good", "surface": "", "notes": "",
            "latitude": "53.305", "longitude": "-113.59", "accuracy_m": "4.2", "method": "gnss",
        })
        asset = Asset.objects.get(asset_type="light_pole")
        self.assertRedirects(response, reverse("asset_detail", args=[asset.asset_id]))
        self.assertEqual(asset.source, Source.FIELD_GNSS)
        self.assertEqual(asset.gnss_accuracy_m, 4.2)
        self.assertEqual(asset.geometry, {"type": "Point", "coordinates": [-113.59, 53.305]})

    def test_collect_map_click_has_no_accuracy(self):
        self.client.login(username="inspector", password="test-pass-123")
        self.client.post(reverse("collect"), {
            "asset_type": "sign", "condition": "good",
            "latitude": "53.305", "longitude": "-113.59", "accuracy_m": "4.2", "method": "map",
        })
        asset = Asset.objects.get(asset_type="sign")
        self.assertEqual(asset.source, Source.DIGITIZED)
        self.assertIsNone(asset.gnss_accuracy_m)

    def test_csv_export(self):
        body = self.client.get(reverse("export_csv")).content.decode()
        self.assertIn("geometry_wkt", body.splitlines()[0])
        self.assertIn("POINT (-113.59 53.305)", body)

    def test_shapefile_export_has_one_layer_per_geometry_type(self):
        content = self.client.get(reverse("export_shapefile")).content
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            names = set(zf.namelist())
            for layer in ("points", "lines", "polygons"):
                for ext in ("shp", "shx", "dbf", "prj"):
                    self.assertIn(f"yeg_assets_{layer}.{ext}", names)
            reader = shapefile.Reader(
                shp=io.BytesIO(zf.read("yeg_assets_points.shp")),
                shx=io.BytesIO(zf.read("yeg_assets_points.shx")),
                dbf=io.BytesIO(zf.read("yeg_assets_points.dbf")),
            )
            self.assertEqual(len(reader), 1)
            self.assertEqual(reader.record(0)["ASSET_ID"], self.gate.asset_id)
