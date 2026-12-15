from django import forms
from django.db.models import Q

from apps.academics.forms import TablerForm
from apps.academics.models import ProjectDomain
from apps.core.permissions import ActionNotAllowed

from . import services
from .models import DEFINITION_FIELDS, Project


class DefinitionForm(TablerForm):
    title = forms.CharField(label="Problem title", max_length=500)
    description = forms.CharField(label="Problem description", widget=forms.Textarea(attrs={"rows": 4}))
    abstract = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 4}))
    objectives = forms.CharField(widget=forms.Textarea(attrs={"rows": 4}))
    scope = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}))


class DomainChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.name} (inactive)" if not obj.active else obj.name


class HttpURLField(forms.URLField):
    default_validators = [services.HTTP_URL]  # replaces Django's own URL check, so one message per bad link


class ProfileForm(TablerForm):
    domain = DomainChoiceField(ProjectDomain.objects.none(), required=False, empty_label="Not set")
    project_type = forms.ChoiceField(choices=[("", "Not set"), *Project.ProjectType.choices], required=False)
    technologies = forms.CharField(max_length=500, required=False, help_text="Separate with commas.")
    keywords = forms.CharField(max_length=300, required=False, help_text="Separate with commas.")
    repository_url = HttpURLField(label="Repository URL", max_length=200, required=False)
    demo_url = HttpURLField(label="Demo URL", max_length=200, required=False)
    industry_partner = forms.CharField(max_length=200, required=False)

    def __init__(self, *args, project, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["domain"].queryset = ProjectDomain.objects.filter(Q(active=True) | Q(pk=project.domain_id))

    def _clean_list(self, field):
        try:
            return services.clean_profile_value(field, self.cleaned_data[field])
        except ActionNotAllowed as exc:
            raise forms.ValidationError(exc.reason) from None

    def clean_technologies(self):
        return self._clean_list("technologies")

    def clean_keywords(self):
        return self._clean_list("keywords")


class ProposalForm(TablerForm):
    field_name = forms.ChoiceField(label="Change", choices=list(DEFINITION_FIELDS.items()))
    proposed_value = forms.CharField(label="Proposed text", widget=forms.Textarea(attrs={"rows": 3}))


class ExtensionForm(TablerForm):
    new_deadline = forms.DateField(
        label="New deadline", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )


class ProjectHourDatesForm(TablerForm):
    date_from = forms.DateField(label="From", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    date_to = forms.DateField(label="To", required=False, widget=forms.DateInput(attrs={"type": "date"}))

    def clean(self):
        data = super().clean()
        start, end = data.get("date_from"), data.get("date_to")
        if start and end and start > end:
            raise forms.ValidationError("The start date must come before or match the end date.")
        return data
