from django.contrib import admin

from .models import Asset, AssetEdit, Boundary


class AssetEditInline(admin.TabularInline):
    model = AssetEdit
    extra = 0
    readonly_fields = ("edited_at", "edited_by", "field_name", "old_value", "new_value")
    can_delete = False


@admin.register(Asset)
class AssetAdmin(admin.ModelAdmin):
    list_display = ("asset_id", "name", "asset_type", "condition", "last_inspected", "source")
    list_filter = ("asset_type", "condition", "source")
    search_fields = ("asset_id", "name", "source_ref")
    readonly_fields = ("geometry_type", "created_at", "updated_at")
    inlines = [AssetEditInline]


@admin.register(AssetEdit)
class AssetEditAdmin(admin.ModelAdmin):
    list_display = ("asset", "field_name", "old_value", "new_value", "edited_by", "edited_at")
    list_filter = ("field_name",)


admin.site.register(Boundary)
