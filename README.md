# YEG Airside Asset Map

A small GIS asset inventory for **Edmonton International Airport (CYEG)**: import airport
infrastructure from OpenStreetMap, store it with a documented schema, run automated data
quality checks, view and filter it on a web map, update inspections with a full edit history,
collect new points in the field with device GPS, and export to GeoJSON, CSV or Shapefile.

Built with **Django, Shapely, Leaflet and pyshp**. It runs on plain SQLite, with no PostGIS or GDAL install.

> **Data note:** Base data © OpenStreetMap contributors (ODbL 1.0). This is a personal portfolio
> project and is **not affiliated with Edmonton Airports**. Condition and inspection values are
> **simulated** by `seed_demo_inspections` and are flagged as such in the app.

## What it does

| Feature | Where |
|---|---|
| **Import pipeline**: OSM nodes/ways/relations → classified GeoJSON features, clipped to the airport area, re-runnable without duplicates | `assets/osm.py`, `fetch_osm`, `import_osm` |
| **Schema + data dictionary**: asset types, required attributes, condition domain, data source / lineage | `assets/models.py`, [`docs/data_dictionary.md`](docs/data_dictionary.md) |
| **Data quality checks**: invalid geometry, duplicates (spatial index + Hausdorff distance), missing required attributes, features outside the airport boundary, overdue inspections, low GNSS accuracy | `assets/quality.py`, `/quality/`, `check_quality` |
| **Web map**: filter by type, condition, source, inspection status and data problems; popups; boundary overlay | `/`, `assets/static/assets/map.js` |
| **Edit history**: every changed field saved as who / when / old / new | `AssetEdit`, `/assets/<id>/` |
| **Field collection form**: device GPS position and reported accuracy, or click-to-digitize | `/collect/`, `assets/static/assets/collect.js` |
| **Exports**: GeoJSON, CSV with WKT, zipped Shapefile (one layer per geometry type, with .prj) | `assets/exports.py` |
| **Tests**: 22 tests covering the transform, checks, history and exports | `assets/tests.py` |

Current dataset: **393 assets** (2 runways, 52 taxiways, 13 aprons, 3 terminals, 15 hangars,
24 navaids, buildings, parking, gates, holding positions…). The checks find real issues in
the source data: one duplicated holding position, 50 assets missing required attributes, and
9 features just outside the mapped boundary.

## Run it

```bash
git clone https://github.com/siyaa144/yeg-airside-asset-map.git
cd yeg-airside-asset-map
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python manage.py migrate
python manage.py import_osm              # loads data/cyeg_assets.geojson (included)
python manage.py seed_demo_inspections   # optional: SIMULATED inspection data for the demo
python manage.py createsuperuser         # needed to edit assets / collect points
python manage.py runserver
```

Open http://localhost:8000.

Other commands:

```bash
python manage.py check_quality                 # quality report in the terminal
python manage.py check_quality --fail-on-error # exit 1 if any errors (used in CI)
python manage.py fetch_osm                     # re-download fresh data from OpenStreetMap
python manage.py seed_demo_inspections --clear # remove simulated values
python manage.py test assets                   # run the tests
```

> Browsers only allow GPS on `https://` or `localhost`. To test field collection on a phone,
> deploy it or use an HTTPS tunnel.

## How it's built

```
OpenStreetMap API ──fetch_osm──▶ data/raw/ (cached, git-ignored)
                                   │  classify · build geometry · clip to boundary
                                   ▼
                     data/cyeg_assets.geojson (committed extract)
                                   │  import_osm (upsert on source_ref)
                                   ▼
          SQLite: Asset ── AssetEdit (history)      Boundary
                                   │
            ┌──────────────┬───────┴───────┬──────────────────┐
            ▼              ▼               ▼                  ▼
       quality.py      web map        field form         exports
     (Shapely checks)  (Leaflet)   (GPS / digitize)  (GeoJSON/CSV/SHP)
```

See [`docs/BUILD_LOG.md`](docs/BUILD_LOG.md) for the reasoning behind each step.

## Next steps (planned)

- [ ] Georeference a public engineering/site drawing and digitize assets from it (QGIS/ArcGIS Pro)
- [ ] Rebuild the import/clip/validate pipeline as an **FME** workspace and compare with the Python version
- [ ] Field-collect 30–50 points on a public site (e.g. NAIT campus) and report positional accuracy
- [ ] Publish a layer to **ArcGIS Online** and build a Survey123 version of the field form
- [ ] Move to PostGIS + a projected CRS (UTM 12N / 3TM) for production-grade spatial queries
- [ ] Add screenshots to this README
