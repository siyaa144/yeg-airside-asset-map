import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from . import exports
from .forms import AssetEditForm, FieldCollectForm
from .models import Asset, AssetEdit, AssetType, Boundary, Condition, Source
from .quality import CHECK_LABELS, inspection_cutoff, issues_by_asset, run_checks, summarize


# --- Filtering (shared by the map API and every export) ---------------------

def filtered_assets(request):
    """Apply the map's filters from the query string. Returns (assets, issue_map)."""
    qs = Asset.objects.all()
    params = request.GET

    if params.get("type"):
        qs = qs.filter(asset_type__in=params.getlist("type"))
    if params.get("condition"):
        qs = qs.filter(condition=params["condition"])
    if params.get("source"):
        qs = qs.filter(source=params["source"])
    if params.get("overdue") == "1":
        cutoff = inspection_cutoff()
        qs = qs.filter(last_inspected__lt=cutoff) | qs.filter(last_inspected__isnull=True)

    assets = list(qs.order_by("asset_id"))
    # Quality checks need the whole dataset (duplicates/boundary compare assets).
    issue_map = issues_by_asset(run_checks())
    if params.get("issues") == "1":
        assets = [a for a in assets if any(i.is_data_problem for i in issue_map.get(a.pk, []))]
    return assets, issue_map


# --- Pages ------------------------------------------------------------------

def map_view(request):
    return render(
        request,
        "assets/map.html",
        {
            "asset_types": AssetType.choices,
            "conditions": Condition.choices,
            "sources": Source.choices,
            "total": Asset.objects.count(),
        },
    )


def asset_detail(request, asset_id):
    asset = get_object_or_404(Asset, asset_id=asset_id)

    if request.method == "POST":
        if not request.user.is_authenticated:
            return redirect(f"{reverse('login')}?next={request.path}")
        form = AssetEditForm(request.POST, instance=asset)
        if form.is_valid():
            changed = save_with_history(form, request.user)
            if changed:
                messages.success(request, f"Saved {len(changed)} change(s): {', '.join(changed)}")
            else:
                messages.info(request, "No changes to save")
            return redirect("asset_detail", asset_id=asset.asset_id)
    else:
        form = AssetEditForm(instance=asset)

    asset_issues = [i for i in run_checks() if i.asset.pk == asset.pk]
    return render(
        request,
        "assets/asset_detail.html",
        {
            "asset": asset,
            "form": form,
            "issues": asset_issues,
            "edits": asset.edits.select_related("edited_by")[:50],
            "geometry_json": json.dumps(asset.geometry),
            "attributes_json": json.dumps(asset.attributes, indent=2, sort_keys=True),
        },
    )


@transaction.atomic
def save_with_history(form, user):
    """Save the form and write one AssetEdit row per changed field."""
    def as_text(value):
        return "" if value is None else str(value)

    old_values = {field: as_text(form.initial.get(field)) for field in form.changed_data}
    asset = form.save()
    changed = []
    for field in form.changed_data:
        new_value = as_text(getattr(asset, field))
        if new_value != old_values[field]:
            AssetEdit.objects.create(
                asset=asset,
                edited_by=user,
                field_name=field,
                old_value=old_values[field],
                new_value=new_value,
            )
            changed.append(field)
    return changed


@login_required
def collect(request):
    if request.method == "POST":
        form = FieldCollectForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            is_gnss = data["method"] == "gnss"
            asset = Asset.objects.create(
                asset_type=data["asset_type"],
                name=data["name"],
                condition=data["condition"],
                surface=data["surface"],
                notes=data["notes"],
                geometry={
                    "type": "Point",
                    "coordinates": [round(data["longitude"], 7), round(data["latitude"], 7)],
                },
                source=Source.FIELD_GNSS if is_gnss else Source.DIGITIZED,
                gnss_accuracy_m=data["accuracy_m"] if is_gnss else None,
            )
            AssetEdit.objects.create(
                asset=asset, edited_by=request.user, field_name="created",
                new_value=f"Collected via {'device GPS' if is_gnss else 'map placement'}",
            )
            messages.success(request, f"Created {asset.asset_id}")
            return redirect("asset_detail", asset_id=asset.asset_id)
    else:
        form = FieldCollectForm()
    return render(request, "assets/collect.html", {"form": form})


def quality_report(request):
    issues = run_checks()
    selected = request.GET.get("check", "")
    shown = [i for i in issues if i.check == selected] if selected else issues
    return render(
        request,
        "assets/quality.html",
        {
            "summary": summarize(issues),
            "issues": shown[:500],
            "shown_count": len(shown),
            "total": len(issues),
            "asset_count": Asset.objects.count(),
            "selected": selected,
            "selected_label": CHECK_LABELS.get(selected, ""),
        },
    )


# --- API + exports -----------------------------------------------------------

def assets_geojson(request):
    assets, issue_map = filtered_assets(request)

    def extra(asset):
        found = [i for i in issue_map.get(asset.pk, []) if i.is_data_problem]
        return {
            "type_label": asset.get_asset_type_display(),
            "issues": [f"{i.label}: {i.message}" for i in found],
            "worst": found[0].severity if found else None,
            "simulated": bool(asset.attributes.get("demo_inspection")),
        }

    return JsonResponse(exports.to_feature_collection(assets, extra))


def boundary_geojson(request):
    features = [
        {"type": "Feature", "geometry": b.geometry, "properties": {"name": b.name}}
        for b in Boundary.objects.all()
    ]
    return JsonResponse({"type": "FeatureCollection", "features": features})


def export_geojson(request):
    assets, _ = filtered_assets(request)
    response = JsonResponse(exports.to_feature_collection(assets))
    response["Content-Disposition"] = 'attachment; filename="yeg_assets.geojson"'
    return response


def export_csv(request):
    assets, _ = filtered_assets(request)
    response = HttpResponse(exports.to_csv(assets), content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="yeg_assets.csv"'
    return response


def export_shapefile(request):
    assets, _ = filtered_assets(request)
    response = HttpResponse(exports.to_shapefile_zip(assets), content_type="application/zip")
    response["Content-Disposition"] = 'attachment; filename="yeg_assets_shapefile.zip"'
    return response
