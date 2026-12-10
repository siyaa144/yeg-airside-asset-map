from django.urls import path

from . import views

urlpatterns = [
    path("", views.map_view, name="map"),
    path("assets/<str:asset_id>/", views.asset_detail, name="asset_detail"),
    path("collect/", views.collect, name="collect"),
    path("quality/", views.quality_report, name="quality"),
    path("api/assets.geojson", views.assets_geojson, name="assets_geojson"),
    path("api/boundary.geojson", views.boundary_geojson, name="boundary_geojson"),
    path("export/assets.geojson", views.export_geojson, name="export_geojson"),
    path("export/assets.csv", views.export_csv, name="export_csv"),
    path("export/assets_shapefile.zip", views.export_shapefile, name="export_shapefile"),
]
