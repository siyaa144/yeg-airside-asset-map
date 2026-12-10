"""Data model for the YEG airside asset inventory.

Design notes
------------
* Geometry is stored as a GeoJSON geometry object (WGS84 lon/lat) in a JSONField.
  This keeps the project runnable on plain SQLite with no PostGIS/GDAL install.
  Spatial maths (validity, distances, boundary checks) is done with Shapely
  in ``assets/geo.py`` and ``assets/quality.py``.
* Every asset records *where its data came from* (``source``). A GIS team trusts
  an RTK GNSS point very differently from a feature traced off an old drawing.
* Edits are never silent: ``AssetEdit`` keeps a field-level change history.

See docs/data_dictionary.md for the full field definitions.
"""

from django.conf import settings
from django.db import models


class AssetType(models.TextChoices):
    RUNWAY = "runway", "Runway"
    TAXIWAY = "taxiway", "Taxiway"
    STOPWAY = "stopway", "Stopway"
    APRON = "apron", "Apron"
    AIRCRAFT_STAND = "aircraft_stand", "Aircraft stand"
    HOLDING_POSITION = "holding_position", "Holding position"
    TERMINAL = "terminal", "Terminal"
    GATE = "gate", "Gate"
    HANGAR = "hangar", "Hangar"
    TOWER = "tower", "Tower / control centre"
    NAVAID = "navaid", "Navigation aid"
    WINDSOCK = "windsock", "Windsock"
    BUILDING = "building", "Building"
    PARKING_LOT = "parking_lot", "Parking lot"
    LIGHT_POLE = "light_pole", "Light pole"
    SIGN = "sign", "Sign"
    OTHER = "other", "Other"


# Short codes used to build human-readable asset IDs, e.g. YEG-RWY-0001.
ASSET_ID_PREFIX = {
    AssetType.RUNWAY: "RWY",
    AssetType.TAXIWAY: "TWY",
    AssetType.STOPWAY: "SWY",
    AssetType.APRON: "APR",
    AssetType.AIRCRAFT_STAND: "STD",
    AssetType.HOLDING_POSITION: "HLD",
    AssetType.TERMINAL: "TRM",
    AssetType.GATE: "GTE",
    AssetType.HANGAR: "HGR",
    AssetType.TOWER: "TWR",
    AssetType.NAVAID: "NAV",
    AssetType.WINDSOCK: "WSK",
    AssetType.BUILDING: "BLD",
    AssetType.PARKING_LOT: "PRK",
    AssetType.LIGHT_POLE: "LPL",
    AssetType.SIGN: "SGN",
    AssetType.OTHER: "OTH",
}


class Condition(models.TextChoices):
    GOOD = "good", "Good"
    FAIR = "fair", "Fair"
    POOR = "poor", "Poor"
    UNKNOWN = "unknown", "Unknown"


class Source(models.TextChoices):
    OSM = "osm", "OpenStreetMap import"
    DIGITIZED = "digitized", "Digitized (drawing / imagery)"
    FIELD_GNSS = "field_gnss", "Field-collected (GNSS)"


class Asset(models.Model):
    asset_id = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=200, blank=True)
    asset_type = models.CharField(max_length=30, choices=AssetType.choices)
    geometry = models.JSONField(help_text="GeoJSON geometry, WGS84 (EPSG:4326)")
    geometry_type = models.CharField(max_length=20, editable=False)

    surface = models.CharField(max_length=50, blank=True)
    condition = models.CharField(
        max_length=10, choices=Condition.choices, default=Condition.UNKNOWN
    )
    last_inspected = models.DateField(null=True, blank=True)

    source = models.CharField(max_length=20, choices=Source.choices)
    source_ref = models.CharField(
        max_length=50, blank=True, help_text="e.g. OSM 'way/4648230'"
    )
    gnss_accuracy_m = models.FloatField(
        null=True, blank=True, help_text="Horizontal accuracy reported by the device"
    )
    attributes = models.JSONField(
        default=dict, blank=True, help_text="Original source tags, kept for traceability"
    )
    notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["asset_id"]
        indexes = [models.Index(fields=["asset_type"]), models.Index(fields=["source_ref"])]

    def __str__(self):
        return f"{self.asset_id} {self.name}".strip()

    def save(self, *args, **kwargs):
        self.geometry_type = (self.geometry or {}).get("type", "")
        if not self.asset_id:
            self.asset_id = Asset.next_asset_id(self.asset_type)
        super().save(*args, **kwargs)

    @staticmethod
    def next_asset_id(asset_type):
        prefix = f"YEG-{ASSET_ID_PREFIX.get(asset_type, 'OTH')}-"
        last = (
            Asset.objects.filter(asset_id__startswith=prefix)
            .order_by("-asset_id")
            .values_list("asset_id", flat=True)
            .first()
        )
        number = int(last.rsplit("-", 1)[1]) + 1 if last else 1
        return f"{prefix}{number:04d}"


class AssetEdit(models.Model):
    """One changed field on one asset: who, when, old value, new value."""

    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="edits")
    edited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    edited_at = models.DateTimeField(auto_now_add=True)
    field_name = models.CharField(max_length=50)
    old_value = models.TextField(blank=True)
    new_value = models.TextField(blank=True)

    class Meta:
        ordering = ["-edited_at", "-id"]

    def __str__(self):
        return f"{self.asset.asset_id}.{self.field_name}: {self.old_value!r} -> {self.new_value!r}"


class Boundary(models.Model):
    """The airport property boundary, used by the 'outside boundary' check."""

    name = models.CharField(max_length=200)
    geometry = models.JSONField()
    source_ref = models.CharField(max_length=50, blank=True)

    class Meta:
        verbose_name_plural = "boundaries"

    def __str__(self):
        return self.name
