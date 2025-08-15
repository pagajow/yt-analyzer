from django import forms
from .models import Collection

class CollectionForm(forms.ModelForm):
    """Create/edit a collection with its own API key."""
    class Meta:
        model = Collection
        fields = ["name", "api_key", "description"]
        widgets = {
            "name": forms.TextInput(attrs={
                "class": "form-input"
            }),
            "api_key": forms.TextInput(attrs={
                "class": "form-input"
            }),
            "description": forms.Textarea(attrs={
                "class": "form-textarea"
            }),
        }

class CollectionSourcesForm(forms.Form):
    """Bulk input of channels (one per line): UC id / @handle / /channel/ URL."""
    raw_inputs = forms.CharField(
        label="Channels list (one per line: @handle, /channel/ URL or UC id.):",
        widget=forms.Textarea(attrs={
            "rows": 8,
            "placeholder": "@handle\nhttps://youtube.com/channel/UC...\nUCxxxxxxxxxxxxxxxxxxxxxx",
            "class": "form-textarea",  # unified style
        })
    )
    update_existing = forms.BooleanField(
        required=False,
        initial=True,
        label="Update existing channels if already present.",
        widget=forms.CheckboxInput(attrs={
            "class": "form-checkbox"
        })
    )
