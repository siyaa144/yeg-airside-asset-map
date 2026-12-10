"""Load data/cyeg_assets.geojson into the database.

Re-running is safe: records are matched on `source_ref` (e.g. "way/4648230"), so an
existing asset is updated in place – it keeps its asset_id, condition, inspection date
and edit history – instead of being duplicated.
"""

import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from assets.models import Asset, AssetType, Boundary, Source

DEFAULT_FILE = Path(settings.BASE_DIR) / "data" / "cyeg_assets.geojson"
VALID_TYPES = set(AssetType.values)


class Command(BaseCommand):
    help = "Import (or update) assets from the OSM GeoJSON extract"

    def add_arguments(self, parser):
        parser.add_argument("--file", default=str(DEFAULT_FILE))

    @transaction.atomic
    def handle(self, *args, **options):
        path = Path(options["file"])
        if not path.exists():
            raise CommandError(f"{path} not found – run `python manage.py fetch_osm` first")

        collection = json.loads(path.read_text())
        created = updated = skipped = 0

        for feature in collection["features"]:
            props = feature["properties"]
            asset_type = props.get("asset_type")

            if asset_type == "aerodrome_boundary":
                Boundary.objects.update_or_create(
                    source_ref=props["source_ref"],
                    defaults={"name": props["name"], "geometry": feature["geometry"]},
                )
                continue

            if asset_type not in VALID_TYPES:
                skipped += 1
                continue

            asset = Asset.objects.filter(source_ref=props["source_ref"], source=Source.OSM).first()
            if asset is None:
                asset = Asset(source=Source.OSM, source_ref=props["source_ref"])
                created += 1
            else:
                updated += 1

            # Only overwrite fields that come from OSM. Condition, inspection date and
            # notes are maintained by us and must survive a re-import.
            asset.asset_type = asset_type
            asset.name = props.get("name", "")
            asset.surface = props.get("surface", "")
            asset.geometry = feature["geometry"]
            asset.attributes = props.get("tags", {})
            asset.save()

        self.stdout.write(
            self.style.SUCCESS(
                f"Import complete: {created} created, {updated} updated, {skipped} skipped. "
                f"Boundaries: {Boundary.objects.count()}"
            )
        )
