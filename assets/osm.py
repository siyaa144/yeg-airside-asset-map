"""Convert raw OpenStreetMap data into clean GeoJSON asset features.

This is the "transform" step of the pipeline (the same job an FME workspace does):

    raw OSM nodes / ways / relations  ->  classify  ->  build geometry  ->  GeoJSON

OSM stores a building as a *way*: an ordered list of node IDs. Each node has a lat/lon.
To get a polygon we look every node up, and if the first and last node are the same
(a closed way) and the feature is an area type, we make a Polygon; otherwise a LineString.
"""

from shapely.geometry import LineString, mapping, shape
from shapely.ops import polygonize, unary_union

from .geo import to_metres

# aeroway=* value -> our asset type
AEROWAY_TYPES = {
    "runway": "runway",
    "taxiway": "taxiway",
    "stopway": "stopway",
    "apron": "apron",
    "parking_position": "aircraft_stand",
    "holding_position": "holding_position",
    "terminal": "terminal",
    "gate": "gate",
    "hangar": "hangar",
    "tower": "tower",
    "control_center": "tower",
    "navigationaid": "navaid",
    "windsock": "windsock",
}

# Generic (non-aviation) types that are clipped to the airport area of interest.
CLIP_TYPES = {"building", "parking_lot"}
CLIP_BUFFER_M = 200.0

# Types that are areas when their way is closed. A closed taxiway loop is still a line.
AREA_TYPES = {"apron", "terminal", "hangar", "tower", "building", "parking_lot"}


def classify(tags):
    """Return our asset_type for a set of OSM tags, or None to skip the feature."""
    if not tags:
        return None
    aeroway = tags.get("aeroway")
    if aeroway in AEROWAY_TYPES:
        return AEROWAY_TYPES[aeroway]
    if "building" in tags:
        return "building"
    if tags.get("amenity") == "parking":
        return "parking_lot"
    return None


def way_geometry(way, nodes, asset_type):
    """Build a GeoJSON geometry for an OSM way, or None if nodes are missing."""
    coords = []
    for node_id in way.get("nodes", []):
        node = nodes.get(node_id)
        if node is None:  # node outside the downloaded area
            return None
        coords.append([node["lon"], node["lat"]])
    if len(coords) < 2:
        return None
    closed = coords[0] == coords[-1]
    is_area = asset_type in AREA_TYPES or way.get("tags", {}).get("area") == "yes"
    if closed and is_area and len(coords) >= 4:
        return {"type": "Polygon", "coordinates": [coords]}
    return {"type": "LineString", "coordinates": coords}


def relation_polygon(relation, ways, nodes):
    """Assemble a multipolygon relation (e.g. the aerodrome boundary) from its outer ways."""
    lines = []
    for member in relation.get("members", []):
        if member.get("type") != "way" or member.get("role") not in ("outer", ""):
            continue
        way = ways.get(member["ref"])
        if way is None:
            continue
        coords = [(nodes[n]["lon"], nodes[n]["lat"]) for n in way["nodes"] if n in nodes]
        if len(coords) >= 2:
            lines.append(LineString(coords))
    if not lines:
        return None
    # unary_union nodes the lines where they touch; polygonize closes them into rings.
    polygons = list(polygonize(unary_union(lines)))
    if not polygons:
        return None
    return mapping(unary_union(polygons))


def feature_name(tags):
    # Runways/taxiways usually carry their designator in `ref` (e.g. "02/20", "A").
    return tags.get("name") or tags.get("ref") or ""


def extract(osm_json):
    """Turn an OSM API JSON response into (asset_features, boundary_feature)."""
    elements = osm_json.get("elements", [])
    nodes = {e["id"]: e for e in elements if e["type"] == "node"}
    ways = {e["id"]: e for e in elements if e["type"] == "way"}

    features = []
    boundary = None

    for element in elements:
        tags = element.get("tags", {})

        if element["type"] == "relation":
            if tags.get("aeroway") == "aerodrome":
                geometry = relation_polygon(element, ways, nodes)
                if geometry:
                    boundary = {
                        "type": "Feature",
                        "geometry": geometry,
                        "properties": {
                            "name": tags.get("name", "Aerodrome boundary"),
                            "source_ref": f"relation/{element['id']}",
                        },
                    }
            continue  # other relations (e.g. multipolygon buildings) are skipped

        asset_type = classify(tags)
        if asset_type is None:
            continue

        if element["type"] == "node":
            geometry = {"type": "Point", "coordinates": [element["lon"], element["lat"]]}
        else:
            geometry = way_geometry(element, nodes, asset_type)
            if geometry is None:
                continue

        features.append(
            {
                "type": "Feature",
                "geometry": geometry,
                "properties": {
                    "asset_type": asset_type,
                    "name": feature_name(tags),
                    "surface": tags.get("surface", ""),
                    "source_ref": f"{element['type']}/{element['id']}",
                    "tags": tags,
                },
            }
        )

    if boundary:
        features = clip_to_boundary(features, boundary["geometry"])
    return features, boundary


def clip_to_boundary(features, boundary_geometry, buffer_m=CLIP_BUFFER_M):
    """Drop generic buildings/parking lots that are not near the airport.

    The download box is a rectangle, so it also catches buildings in Nisku and Leduc.
    Those aren't airport assets. Aviation features (aeroway=*) are always kept, so the
    'outside boundary' quality check can still catch airport features drawn in the
    wrong place.
    """
    area = to_metres(shape(boundary_geometry)).buffer(buffer_m)
    kept = []
    for feature in features:
        if feature["properties"]["asset_type"] in CLIP_TYPES:
            if not to_metres(shape(feature["geometry"])).intersects(area):
                continue
        kept.append(feature)
    return kept
