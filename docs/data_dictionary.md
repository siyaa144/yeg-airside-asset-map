# Data Dictionary – YEG Airside Asset Inventory

**Coordinate system:** WGS 84 geographic (EPSG:4326), longitude/latitude in decimal degrees.
Distances in quality checks are computed in a local metric approximation centred on the airport
(latitude 53.31°N), which is accurate to well under 1% over the airport's extent.

## Table: `Asset`

| Field | Type | Required | Description / rules |
|---|---|---|---|
| `asset_id` | text (20) | yes, unique | Stable human-readable ID, `YEG-<TYPE CODE>-<4-digit number>`, e.g. `YEG-RWY-0001`. Assigned automatically and never reused. |
| `name` | text (200) | depends on type (see below) | Name or designator, e.g. runway `02/20`, taxiway `A`, gate `52`. |
| `asset_type` | domain | yes | One of the asset type codes listed below. |
| `geometry` | GeoJSON | yes | Point, LineString or Polygon (MultiPolygon allowed for the boundary). Must be valid: no self-intersections, no zero-length lines. |
| `geometry_type` | text | auto | Derived from `geometry` on save. |
| `surface` | text (50) | depends on type | Pavement or ground surface: `concrete`, `asphalt`, `grass`, `gravel`, … |
| `condition` | domain | yes (default `unknown`) | `good`, `fair`, `poor`, `unknown`. |
| `last_inspected` | date | no | Date of last field inspection. Assets with no inspection in the last **365 days** are flagged. |
| `source` | domain | yes | `osm` (OpenStreetMap import), `digitized` (traced from drawing/imagery or placed on the map), `field_gnss` (collected on site with a GNSS receiver or phone). |
| `source_ref` | text (50) | for `osm` | Reference back to the source record, e.g. `way/4648230`. Used to update records on re-import instead of duplicating them. |
| `gnss_accuracy_m` | decimal | for `field_gnss` | Horizontal accuracy (metres) reported by the device. Values over **10 m** are flagged. |
| `attributes` | JSON | no | Original tags from the source, kept unchanged for traceability. |
| `notes` | text | no | Free-text comments. |
| `created_at` / `updated_at` | timestamp | auto | Record audit timestamps. |

### Asset type domain

| Code | ID prefix | Expected geometry | Required attributes |
|---|---|---|---|
| `runway` | RWY | LineString (centreline) or Polygon | `name`, `surface` |
| `taxiway` | TWY | LineString (centreline) | `name` |
| `stopway` | SWY | LineString / Polygon | – |
| `apron` | APR | Polygon | `surface` |
| `aircraft_stand` | STD | LineString (lead-in line) | – |
| `holding_position` | HLD | Point / LineString | – |
| `terminal` | TRM | Polygon | `name` |
| `gate` | GTE | Point | `name` |
| `hangar` | HGR | Polygon | – |
| `tower` | TWR | Point / Polygon | – |
| `navaid` | NAV | Point | `name` |
| `windsock` | WSK | Point | – |
| `building` | BLD | Polygon | – |
| `parking_lot` | PRK | Polygon | – |
| `light_pole` | LPL | Point | – |
| `sign` | SGN | Point | – |
| `other` | OTH | any | – |

## Table: `AssetEdit` (edit history)

| Field | Description |
|---|---|
| `asset` | The asset that changed. |
| `edited_by` | User who made the change. |
| `edited_at` | When the change was saved. |
| `field_name` | Which field changed. |
| `old_value` / `new_value` | Value before and after the change, stored as text. |

One row is written per changed field, so a single save that changes `condition` and
`last_inspected` creates two history rows.

## Table: `Boundary`

The airport property boundary (OSM relation `relation/6690050`, `aeroway=aerodrome`, ICAO `CYEG`).
Used by the *outside boundary* quality check.

## Data quality rules

| Check | Severity | Rule |
|---|---|---|
| Invalid geometry | error | Geometry is empty, self-intersecting, or a zero-length line. |
| Duplicate | error | Two assets of the same type whose geometries are within 1 m of each other everywhere (Hausdorff distance < 1 m). |
| Missing attribute | warning | A required attribute for the asset type (table above) is blank. |
| Outside boundary | warning | Asset is more than 50 m outside the airport boundary. Navigation aids are exempt, because localizers and approach lights are often located beyond the property line. |
| Inspection overdue | warning | `last_inspected` is more than 365 days ago. |
| Never inspected | info | `last_inspected` is blank. |
| Low GNSS accuracy | warning | `source = field_gnss` and `gnss_accuracy_m` is blank or over 10 m. |
