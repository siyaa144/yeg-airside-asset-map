"""Download CYEG features from OpenStreetMap and write a clean GeoJSON extract.

Usage:
    python manage.py fetch_osm                 # download, then build the extract
    python manage.py fetch_osm --from-raw      # rebuild the extract from the saved raw file

Uses the official OSM API "map" call (all data inside a small bounding box), which
needs no API key. The raw response is cached in data/raw/ (git-ignored) and the much
smaller, cleaned extract is written to data/cyeg_assets.geojson (committed).
"""

import json
import urllib.request
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from assets.osm import extract

# min_lon, min_lat, max_lon, max_lat – covers the airfield plus a margin around it
CYEG_BBOX = (-113.65, 53.27, -113.53, 53.34)
OSM_MAP_URL = "https://api.openstreetmap.org/api/0.6/map.json?bbox={},{},{},{}"
USER_AGENT = "yeg-airside-asset-map/0.1 (student portfolio project)"

DATA_DIR = Path(settings.BASE_DIR) / "data"
RAW_FILE = DATA_DIR / "raw" / "cyeg_osm_api.json"
EXTRACT_FILE = DATA_DIR / "cyeg_assets.geojson"


class Command(BaseCommand):
    help = "Download CYEG airport features from OpenStreetMap and build data/cyeg_assets.geojson"

    def add_arguments(self, parser):
        parser.add_argument(
            "--from-raw", action="store_true", help="Skip the download and reuse data/raw/"
        )

    def handle(self, *args, **options):
        if not options["from_raw"]:
            url = OSM_MAP_URL.format(*CYEG_BBOX)
            self.stdout.write(f"Downloading {url}")
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            try:
                with urllib.request.urlopen(request, timeout=180) as response:
                    payload = response.read()
            except OSError as exc:
                raise CommandError(f"Download failed: {exc}") from exc
            RAW_FILE.parent.mkdir(parents=True, exist_ok=True)
            RAW_FILE.write_bytes(payload)
            self.stdout.write(f"Saved raw data ({len(payload) / 1e6:.1f} MB) to {RAW_FILE}")

        if not RAW_FILE.exists():
            raise CommandError(f"{RAW_FILE} not found – run without --from-raw first")

        features, boundary = extract(json.loads(RAW_FILE.read_text()))
        if boundary:
            boundary["properties"]["asset_type"] = "aerodrome_boundary"
            features = [boundary] + features

        collection = {
            "type": "FeatureCollection",
            "attribution": "© OpenStreetMap contributors, ODbL 1.0",
            "features": features,
        }
        EXTRACT_FILE.write_text(json.dumps(collection, separators=(",", ":")))
        self.stdout.write(
            self.style.SUCCESS(
                f"Wrote {len(features)} features to {EXTRACT_FILE} "
                f"(boundary {'found' if boundary else 'NOT found'})"
            )
        )
