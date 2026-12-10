"""Data quality checks for the asset inventory.

Each check turns one rule from docs/data_dictionary.md into code and returns
``Issue`` objects. ``run_checks()`` runs them all. The same results feed the
/quality/ report page, the map's "has issues" filter and the `check_quality`
management command.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from django.conf import settings
from shapely.strtree import STRtree
from shapely.validation import explain_validity

from .geo import to_metres, to_shape
from .models import Asset, AssetType, Boundary, Source

ERROR, WARNING, INFO = "error", "warning", "info"

CHECK_LABELS = {
    "invalid_geometry": "Invalid geometry",
    "duplicate": "Duplicate feature",
    "missing_attribute": "Missing required attribute",
    "outside_boundary": "Outside airport boundary",
    "inspection_overdue": "Inspection overdue",
    "never_inspected": "Never inspected",
    "gnss_accuracy": "Low GNSS accuracy",
}

# Inspection checks describe maintenance status, not bad data. The map keeps them
# separate so "red = data problem" stays meaningful.
MAINTENANCE_CHECKS = {"inspection_overdue", "never_inspected"}

# Required attributes per asset type (see the data dictionary).
REQUIRED_ATTRIBUTES = {
    AssetType.RUNWAY: ["name", "surface"],
    AssetType.TAXIWAY: ["name"],
    AssetType.APRON: ["surface"],
    AssetType.TERMINAL: ["name"],
    AssetType.GATE: ["name"],
    AssetType.NAVAID: ["name"],
}

DUPLICATE_TOLERANCE_M = 1.0
BOUNDARY_BUFFER_M = 50.0
# Localizers, glide paths and approach lights often sit beyond the property line.
BOUNDARY_EXEMPT_TYPES = {AssetType.NAVAID}


@dataclass
class Issue:
    asset: Asset
    check: str
    severity: str
    message: str

    @property
    def label(self):
        return CHECK_LABELS[self.check]

    @property
    def is_data_problem(self):
        return self.check not in MAINTENANCE_CHECKS


def check_geometry(asset, geom):
    if geom is None:
        return Issue(asset, "invalid_geometry", ERROR, "Geometry could not be read")
    if geom.is_empty:
        return Issue(asset, "invalid_geometry", ERROR, "Geometry is empty")
    if not geom.is_valid:
        return Issue(asset, "invalid_geometry", ERROR, explain_validity(geom))
    if geom.geom_type == "LineString" and geom.length == 0:
        return Issue(asset, "invalid_geometry", ERROR, "Line has zero length")
    return None


def check_missing_attributes(asset):
    issues = []
    for field in REQUIRED_ATTRIBUTES.get(asset.asset_type, []):
        if not str(getattr(asset, field) or "").strip():
            issues.append(
                Issue(
                    asset,
                    "missing_attribute",
                    WARNING,
                    f"'{field}' is required for {asset.get_asset_type_display().lower()}s",
                )
            )
    return issues


def check_inspection(asset, today):
    if asset.last_inspected is None:
        return Issue(asset, "never_inspected", INFO, "No inspection on record")
    age = (today - asset.last_inspected).days
    if age > settings.INSPECTION_INTERVAL_DAYS:
        return Issue(
            asset, "inspection_overdue", WARNING, f"Last inspected {age} days ago"
        )
    return None


def check_gnss(asset):
    if asset.source != Source.FIELD_GNSS:
        return None
    limit = settings.GNSS_MAX_ACCURACY_M
    if asset.gnss_accuracy_m is None:
        return Issue(asset, "gnss_accuracy", WARNING, "No accuracy recorded for GNSS point")
    if asset.gnss_accuracy_m > limit:
        return Issue(
            asset,
            "gnss_accuracy",
            WARNING,
            f"Reported accuracy {asset.gnss_accuracy_m:.1f} m exceeds {limit:.0f} m",
        )
    return None


def find_duplicates(valid):
    """valid: list of (asset, metric_geometry). Uses a spatial index so we don't
    compare every pair (871 assets would be ~380,000 comparisons)."""
    issues = []
    geoms = [g for _, g in valid]
    tree = STRtree(geoms)
    for i, (asset, geom) in enumerate(valid):
        for j in tree.query(geom.buffer(DUPLICATE_TOLERANCE_M)):
            if j <= i:
                continue  # each pair once
            other, other_geom = valid[j]
            if other.asset_type != asset.asset_type:
                continue
            if geom.hausdorff_distance(other_geom) < DUPLICATE_TOLERANCE_M:
                issues.append(
                    Issue(other, "duplicate", ERROR, f"Duplicates {asset.asset_id}")
                )
    return issues


def check_boundary(valid, boundary_geom):
    if boundary_geom is None:
        return []
    fence = boundary_geom.buffer(BOUNDARY_BUFFER_M)
    issues = []
    for asset, geom in valid:
        if asset.asset_type in BOUNDARY_EXEMPT_TYPES:
            continue
        if not geom.intersects(fence):
            distance = geom.distance(boundary_geom)
            issues.append(
                Issue(
                    asset,
                    "outside_boundary",
                    WARNING,
                    f"{distance:,.0f} m outside the airport boundary",
                )
            )
    return issues


def load_boundary():
    boundary = Boundary.objects.first()
    if boundary is None:
        return None
    geom = to_shape(boundary.geometry)
    return to_metres(geom) if geom is not None else None


def run_checks(assets=None, today=None):
    """Run every check and return a list of Issues."""
    assets = list(Asset.objects.all() if assets is None else assets)
    today = today or date.today()
    issues = []
    valid = []

    for asset in assets:
        geom = to_shape(asset.geometry)
        problem = check_geometry(asset, geom)
        if problem:
            issues.append(problem)
        else:
            valid.append((asset, to_metres(geom)))

        issues.extend(check_missing_attributes(asset))
        for check in (check_inspection(asset, today), check_gnss(asset)):
            if check:
                issues.append(check)

    if valid:
        issues.extend(find_duplicates(valid))
        issues.extend(check_boundary(valid, load_boundary()))

    severity_rank = {ERROR: 0, WARNING: 1, INFO: 2}
    issues.sort(key=lambda i: (severity_rank[i.severity], i.check, i.asset.asset_id))
    return issues


def issues_by_asset(issues):
    grouped = {}
    for issue in issues:
        grouped.setdefault(issue.asset.pk, []).append(issue)
    return grouped


def summarize(issues):
    """{check: {"label", "severity", "count"}} in a stable display order."""
    summary = {}
    for issue in issues:
        entry = summary.setdefault(
            issue.check, {"label": issue.label, "severity": issue.severity, "count": 0}
        )
        entry["count"] += 1
    return summary


def inspection_cutoff(today=None):
    today = today or date.today()
    return today - timedelta(days=settings.INSPECTION_INTERVAL_DAYS)
