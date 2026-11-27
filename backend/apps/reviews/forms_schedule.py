from django import forms

from apps.academics.forms import TablerForm, TablerModelForm

from .models import Venue


class VenueForm(TablerForm):
    name = forms.CharField(max_length=200)
    capacity = forms.IntegerField(required=False, min_value=1)


class VenueModelForm(TablerModelForm):
    """Add or edit a Venue from Academic Master Data."""

    capacity = forms.IntegerField(
        label="Seats", required=False, min_value=1, help_text="Leave blank if it does not matter."
    )

    class Meta:
        model = Venue
        fields = ["name", "capacity"]

    def clean_name(self):
        return self.cleaned_data["name"].strip()


class SessionForm(TablerForm):
    date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    # Chrome draws a time input a few px taller than the other fields; pin it to the date field's height.
    start_time = forms.TimeField(
        label="Start",
        widget=forms.TimeInput(attrs={"type": "time", "style": "height:2.5rem"}, format="%H:%M"),
    )
    minutes = forms.IntegerField(label="Minutes", min_value=15, max_value=600, initial=120)
    venue = forms.ModelChoiceField(Venue.objects.filter(active=True), empty_label="Choose a venue…")
