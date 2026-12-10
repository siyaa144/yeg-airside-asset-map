"""Small geometry helpers built on Shapely.

Data is stored in WGS84 degrees, but quality rules are written in metres
("duplicates within 1 m", "50 m outside the boundary"). A degree of longitude is
much shorter than a degree of latitude this far north, so we project to a simple
local metric grid centred on the airport (an equirectangular projection).
Over a few kilometres this is accurate to well under 1% – good enough for QA.
A production system would use a proper projected CRS such as UTM zone 12N
(EPSG:32612) or Alberta 3TM.
"""

import math

from shapely.geometry import shape
from shapely.ops import transform

REF_LAT = 53.31  # roughly the centre of YEG
M_PER_DEG_LAT = 111_320.0
M_PER_DEG_LON = 111_320.0 * math.cos(math.radians(REF_LAT))


def to_shape(geojson_geometry):
    """GeoJSON dict -> Shapely geometry (None if it can't be parsed)."""
    try:
        return shape(geojson_geometry)
    except (ValueError, TypeError, KeyError, AttributeError):
        return None


def _to_metres(x, y, z=None):
    return x * M_PER_DEG_LON, y * M_PER_DEG_LAT


def to_metres(geom):
    """Project a lon/lat Shapely geometry into the local metric grid."""
    return transform(_to_metres, geom)
