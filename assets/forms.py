from django import forms

from .models import Asset, AssetType, Condition

# Fields an inspector is allowed to change from the asset page. Geometry, type and
# source are deliberately NOT editable here – those change through a re-import or
# a GIS edit, not a quick web form.
EDITABLE_FIELDS = ["name", "condition", "surface", "last_inspected", "notes"]


class AssetEditForm(forms.ModelForm):
    class Meta:
        model = Asset
        fields = EDITABLE_FIELDS
        widgets = {
            "last_inspected": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }


class FieldCollectForm(forms.Form):
    """Digital field form. Location comes from the device GPS or a click on the map."""

    METHOD_CHOICES = [("gnss", "Device GPS"), ("map", "Placed on map")]

    asset_type = forms.ChoiceField(choices=AssetType.choices, initial=AssetType.LIGHT_POLE)
    name = forms.CharField(max_length=200, required=False)
    condition = forms.ChoiceField(choices=Condition.choices, initial=Condition.UNKNOWN)
    surface = forms.CharField(max_length=50, required=False)
    notes = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), required=False)

    latitude = forms.FloatField(min_value=-90, max_value=90, widget=forms.HiddenInput)
    longitude = forms.FloatField(min_value=-180, max_value=180, widget=forms.HiddenInput)
    accuracy_m = forms.FloatField(min_value=0, required=False, widget=forms.HiddenInput)
    method = forms.ChoiceField(choices=METHOD_CHOICES, widget=forms.HiddenInput)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("method") == "map":
            cleaned["accuracy_m"] = None  # a map click has no GNSS accuracy
        return cleaned
