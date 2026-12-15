from django import forms

from . import services
from .models import Note, Report


class ReportForm(forms.Form):
    kind = forms.ChoiceField(
        label="Type", choices=Report.Kind.choices, widget=forms.Select(attrs={"class": "form-select"})
    )
    title = forms.CharField(strip=False, widget=forms.TextInput(attrs={"class": "form-control", "maxlength": 120}))
    body = forms.CharField(
        label="Description",
        strip=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 7,
                "maxlength": 4000,
                "aria-describedby": "feedback-description-hint",
            }
        ),
    )
    page = forms.Field(required=False, widget=forms.HiddenInput)


class ReplyForm(forms.Form):
    body = forms.CharField(
        label="Reply",
        required=False,
        strip=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 4, "maxlength": 2000}),
    )


class TriageForm(ReplyForm):
    visibility = forms.ChoiceField(
        choices=[(Note.Visibility.PUBLIC, "Submitter and admins"), (Note.Visibility.INTERNAL, "Admins only")],
        initial=Note.Visibility.PUBLIC,
        widget=forms.RadioSelect(attrs={"class": "form-check-input"}),
    )
    status = forms.ChoiceField(widget=forms.Select(attrs={"class": "form-select"}))
    duplicate_of = forms.IntegerField(
        label="Duplicate report number",
        min_value=1,
        required=False,
        widget=forms.NumberInput(attrs={"class": "form-control"}),
        help_text="Required when marking a duplicate.",
    )

    def __init__(self, report, *args, **kwargs):
        super().__init__(*args, **kwargs)
        statuses = services.status_options(report)
        self.fields["status"].choices = statuses
        self.initial["status"] = report.status
        if not any(code == Report.Status.DUPLICATE for code, _ in statuses[1:]):
            del self.fields["duplicate_of"]


class RedactForm(forms.Form):
    confirm = forms.BooleanField(
        label="Remove the report text, replies, and attachments.",
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )
