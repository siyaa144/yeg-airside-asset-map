"""Export assets to GeoJSON, CSV (with WKT geometry) and zipped Shapefiles."""

import csv
import io
import zipfile

import shapefile  # pyshp

from .geo import to_shape

FIELDS = [
    "asset_id",
    "name",
    "asset_type",
    "surface",
    "condition",
    "last_inspected",
    "source",
    "source_ref",
    "gnss_accuracy_m",
]

WGS84_PRJ = (
    'GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,'
    '298.257223563]],PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]'
)


def asset_properties(asset):
    props = {field: getattr(asset, field) for field in FIELDS}
    props["last_inspected"] = asset.last_inspected.isoformat() if asset.last_inspected else None
    return props


def to_feature_collection(assets, extra_properties=None):
    features = []
    for asset in assets:
        props = asset_properties(asset)
        if extra_properties:
            props.update(extra_properties(asset))
        features.append({"type": "Feature", "geometry": asset.geometry, "properties": props})
    return {"type": "FeatureCollection", "features": features}


def to_csv(assets):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(FIELDS + ["geometry_wkt"])
    for asset in assets:
        props = asset_properties(asset)
        geom = to_shape(asset.geometry)
        writer.writerow([props[f] if props[f] is not None else "" for f in FIELDS] + [geom.wkt if geom else ""])
    return buffer.getvalue()


# A shapefile can only hold one geometry type, so we write one layer per type.
LAYERS = {
    "points": (shapefile.POINT, {"Point"}),
    "lines": (shapefile.POLYLINE, {"LineString", "MultiLineString"}),
    "polygons": (shapefile.POLYGON, {"Polygon", "MultiPolygon"}),
}

# DBF column names are limited to 10 characters.
DBF_FIELDS = [
    ("ASSET_ID", "C", 20, 0, "asset_id"),
    ("NAME", "C", 100, 0, "name"),
    ("TYPE", "C", 30, 0, "asset_type"),
    ("SURFACE", "C", 50, 0, "surface"),
    ("CONDITION", "C", 10, 0, "condition"),
    ("INSPECTED", "C", 10, 0, "last_inspected"),
    ("SOURCE", "C", 20, 0, "source"),
    ("SOURCE_REF", "C", 50, 0, "source_ref"),
    ("GNSS_ACC_M", "N", 8, 2, "gnss_accuracy_m"),
]


def to_shapefile_zip(assets):
    assets = list(assets)
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for layer, (shape_type, geometry_types) in LAYERS.items():
            members = [a for a in assets if a.geometry.get("type") in geometry_types]
            if not members:
                continue
            shp, shx, dbf = io.BytesIO(), io.BytesIO(), io.BytesIO()
            writer = shapefile.Writer(shp=shp, shx=shx, dbf=dbf, shapeType=shape_type)
            for name, kind, size, decimals, _ in DBF_FIELDS:
                writer.field(name, kind, size=size, decimal=decimals)
            for asset in members:
                props = asset_properties(asset)
                writer.shape(asset.geometry)  # pyshp accepts GeoJSON-style dicts
                writer.record(*[props[source] if props[source] is not None else ("" if kind == "C" else None)
                                for _, kind, _, _, source in DBF_FIELDS])
            writer.close()
            base = f"yeg_assets_{layer}"
            zf.writestr(f"{base}.shp", shp.getvalue())
            zf.writestr(f"{base}.shx", shx.getvalue())
            zf.writestr(f"{base}.dbf", dbf.getvalue())
            zf.writestr(f"{base}.prj", WGS84_PRJ)
            zf.writestr(f"{base}.cpg", "UTF-8")
    return archive.getvalue()
