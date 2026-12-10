# Build Log: decisions and reasoning

Why the project is built the way it is, step by step, including what went wrong.

## 0. The goal

Airport GIS teams spend most of their time **keeping asset data correct**: converting
drawings and other formats into GIS layers, maintaining schemas, verifying positions in the
field, and publishing maps and forms. So the project is a small version of that whole
workflow, not just a map:

> get data → define a schema → transform and load → check quality → view / edit / collect → export

## 1. Look at the data before designing anything

Before writing a schema I downloaded what OpenStreetMap has for CYEG and counted the features:
2 runways (with `ref`, `surface`, `width`), 52 taxiways, 13 aprons, 528 buildings, 24 navaids,
and an `aeroway=aerodrome` relation for the airport boundary.

**Why:** a schema should fit the real data. Seeing that runways and taxiways keep their designator in
`ref` (not `name`) changed how I map names.

**Problem:** the usual Overpass API servers were down or blocked, so I switched to the
official OSM API `map` call (everything in a small bounding box). This is also why the cleaned
extract `data/cyeg_assets.geojson` is **committed**: the project must work even when an
external service is down.

## 2. Schema and data dictionary

Key decisions (`assets/models.py`, `docs/data_dictionary.md`):

- **Stable IDs** like `YEG-RWY-0001`: people use IDs on work orders and in conversation.
  Database primary keys aren't meant for humans.
- **`source` + `source_ref` on every asset**: data lineage. A GNSS point, a feature traced
  from a drawing and an OSM import have very different reliability, and you need to know
  which you're looking at.
- **`attributes` keeps the original tags**: never throw away source information you can't
  get back.
- **Edit history table** (`AssetEdit`): one row per changed field. Asset data gets audited,
  and "who changed this and when?" needs an answer.
- **GeoJSON in SQLite + Shapely** instead of PostGIS: a trade-off for portability, so anyone can
  clone and run it in two minutes. The README lists moving to PostGIS as a next step.
- **Required attributes depend on type**: a runway without a surface is a problem, a
  windsock without one isn't. That rule lives in the data dictionary *and* in code.

## 3. Transform and load (the "FME" step)

`assets/osm.py` does what an FME workspace would:

1. **Classify**: map OSM tags to our asset types (`aeroway=parking_position` → `aircraft_stand`).
2. **Build geometry**: an OSM way is a list of node IDs. Look up each node's coordinates.
   A closed way becomes a Polygon if it's an area type (apron, building), otherwise it stays a
   LineString (a taxiway that loops is still a centreline).
3. **Assemble the boundary**: the aerodrome is a multipolygon *relation* made of several
   ways, which get stitched into one polygon with Shapely's `polygonize`.
4. **Clip to the area of interest** (see problem below).

`import_osm` **upserts on `source_ref`**: re-running updates existing records instead of
duplicating them, and it never overwrites fields *we* maintain (condition, inspection date,
notes). Verified: the second run reported `0 created, 871 updated`.

**Problem found by the quality checks:** the first run flagged **487 assets** as outside the
airport. The download area was a rectangle, so it also picked up buildings in Nisku and Leduc.
Fix: clip generic buildings and parking lots to the boundary plus 200 m. Aviation features
(`aeroway=*`) are never clipped, so the boundary check can still catch a real airport feature
drawn in the wrong place. Result: 393 assets, and 9 boundary warnings, a short list a person
can actually review.

## 4. Data quality checks

Each rule in the data dictionary is one function in `assets/quality.py`:

| Check | How |
|---|---|
| Invalid geometry | Shapely `is_valid` / `explain_validity` (e.g. self-intersecting polygons) |
| Duplicates | A spatial index (`STRtree`) finds nearby candidates, then Hausdorff distance < 1 m. Comparing every pair would be ~77,000 comparisons for 393 assets; the index avoids that |
| Missing attributes | Required fields per type |
| Outside boundary | Distance to the boundary polygon, with a 50 m tolerance; navaids exempt (localizers sit past the fence) |
| Inspections | Overdue after 365 days; "never inspected" is info-level |
| GNSS accuracy | Field points worse than 10 m |

**Units:** data is in degrees, but rules are in metres. At 53°N a degree of longitude is only
~67 km while a degree of latitude is ~111 km, so I project to a local metric grid
centred on the airport (`assets/geo.py`). Good enough for QA over a few km. A
production system would use UTM zone 12N or Alberta 3TM.

**Real findings in OSM data:** two separate OSM points tagged as the same holding position in
the same place (a true duplicate), and 50 assets missing required attributes, mostly aprons
with no surface type.

**Simulated inspections:** OSM has no inspection data, so `seed_demo_inspections` adds some
for the demo. It uses a fixed random seed (repeatable), and every touched asset is flagged
`demo_inspection: true` and labelled "simulated" in the UI. Made-up data must never pass as real data.

## 5. Web app

- **Map**: Leaflet + OSM tiles. Filters go to `/api/assets.geojson` as query parameters, and
  **the export buttons reuse the same filters**, so you download exactly what you see.
- **Design fix after testing:** at first, overdue inspections were outlined in red too, and
  ~190 red features hid everything else. Inspection status is maintenance information, not bad
  data, so it now has its own filter and **red only means a data problem**.
- **Asset page**: geometry, source link back to OSM, quality issues, edit form (login required)
  and history.
- **Field form**: the browser Geolocation API gives position *and* reported accuracy, saved as
  `field_gnss` with `gnss_accuracy_m`. Clicking the map instead saves the point as `digitized`
  with no accuracy, because a map click isn't a GNSS measurement.
- **Exports**: a Shapefile can only hold one geometry type and 10-character column names, so
  the export writes three layers (points/lines/polygons) with short field names and a `.prj`.
- **Security basics**: edits and collection require login; popups are built with DOM
  methods instead of HTML strings, so text from external data can't inject markup.

## 6. Testing

22 tests (`python manage.py test assets`) cover: the OSM transform (polygon vs line, missing
nodes, clipping), import idempotency, ID generation, every quality rule, login protection,
per-field edit history, GPS vs map-click collection, and reading the exported Shapefile back.

## 7. What I'd do next

See the README checklist: digitize from a georeferenced drawing, rebuild the pipeline in FME,
real field collection on a public site, ArcGIS Online / Survey123, and PostGIS with a proper
projected CRS.
