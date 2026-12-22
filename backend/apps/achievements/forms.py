from django import forms
from django.utils import timezone

from apps.academics.models import Student
from apps.accounts.forms import _tabler

from .models import Achievement
from .services import EDITABLE

# Fields each kind must fill in, beyond the title and date.
REQUIRED_BY_KIND = {
    Achievement.Kind.COMPETITION: ("organiser", "level", "result"),
    Achievement.Kind.PAPER: ("authors", "venue", "venue_type", "indexing"),
    Achievement.Kind.PATENT: ("inventors", "application_number", "patent_office", "patent_status"),
    Achievement.Kind.OTHER: ("description",),
}

# Every field that belongs to one kind only; fields of the other kinds are blanked on save.
KIND_FIELDS = {
    Achievement.Kind.COMPETITION: ("organiser", "level", "result"),
    Achievement.Kind.PAPER: ("authors", "venue", "venue_type", "indexing", "identifier"),
    Achievement.Kind.PATENT: (
        "inventors",
        "application_number",
        "patent_office",
        "patent_status",
        "filed_on",
        "published_on",
        "granted_on",
    ),
    Achievement.Kind.OTHER: (),
}


class AchievementForm(forms.ModelForm):
    students = forms.ModelMultipleChoiceField(
        queryset=Student.objects.none(), required=False, widget=forms.CheckboxSelectMultiple
    )
    proof = forms.FileField(required=False, label="Proof file")

    class Meta:
        model = Achievement
        fields = list(EDITABLE)
        labels = {"proof_url": "Proof URL", "identifier": "DOI or ID"}
        widgets = {
            "achieved_on": forms.DateInput(attrs={"type": "date"}),
            "filed_on": forms.DateInput(attrs={"type": "date"}),
            "published_on": forms.DateInput(attrs={"type": "date"}),
            "granted_on": forms.DateInput(attrs={"type": "date"}),
            "description": forms.Textarea(attrs={"rows": 3}),
            "authors": forms.Textarea(attrs={"rows": 2}),
            "inventors": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, data=None, files=None, *, instance=None, student, project=None, **kwargs):
        super().__init__(data, files, instance=instance, **kwargs)
        self.student = student
        self.project = project
        field = self.fields["students"]
        if project is not None:
            members = Student.objects.filter(enrollments__membership__batch=project.batch).distinct()
            field.queryset = members
            if instance is not None and instance.pk:
                field.initial = list(instance.students.all())
            else:
                field.initial = list(members)
        else:
            del self.fields["students"]  # fixed to the submitter in clean()
        _tabler(self)
        for f in self.fields.values():
            if isinstance(f.widget, forms.Select):
                f.widget.attrs["class"] = "form-select"
            elif isinstance(f.widget, forms.CheckboxSelectMultiple):
                f.widget.attrs["class"] = "form-check-input"

    def clean_achieved_on(self):
        value = self.cleaned_data["achieved_on"]
        if value > timezone.localdate():
            raise forms.ValidationError("The date cannot be in the future.")
        return value

    def clean(self):
        cleaned = super().clean()
        kind = cleaned.get("kind")
        if kind in REQUIRED_BY_KIND:
            label = Achievement.Kind(kind).label
            for name in REQUIRED_BY_KIND[kind]:
                if not cleaned.get(name):
                    self.add_error(name, f"Required for a {label}.")
        if kind in KIND_FIELDS:
            for other, names in KIND_FIELDS.items():
                if other == kind:
                    continue
                for name in names:
                    cleaned[name] = None if name.endswith("_on") else ""
        has_file = cleaned.get("proof") or (self.instance is not None and self.instance.proof_file_id)
        if not has_file and not (cleaned.get("proof_url") or "").strip():
            self.add_error(None, "Add a proof file or a link.")
        if self.project is None:
            cleaned["students"] = [self.student]
        else:
            chosen = list(cleaned.get("students") or [])
            if self.student not in chosen:
                chosen.append(self.student)
            cleaned["students"] = chosen
        return cleaned


class OutsideEventForm(forms.Form):
    title = forms.CharField(max_length=300)
    achieved_on = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    organiser = forms.CharField(max_length=200)
    level = forms.ChoiceField(choices=Achievement.Level.choices)
    students = forms.ModelMultipleChoiceField(
        queryset=Student.objects.none(), required=False, widget=forms.CheckboxSelectMultiple
    )

    def __init__(self, data=None, *, student, project=None, instance=None, **kwargs):
        super().__init__(data, **kwargs)
        self.student = student
        self.project = project
        self.instance = instance
        if instance is not None:
            self.fields["title"].initial = instance.title
            self.fields["achieved_on"].initial = instance.achieved_on
            self.fields["organiser"].initial = instance.organiser
            self.fields["level"].initial = instance.level
        field = self.fields["students"]
        if project is not None:
            members = Student.objects.filter(enrollments__membership__batch=project.batch).distinct()
            field.queryset = members
            field.initial = list(instance.students.all()) if instance is not None else list(members)
        else:
            del self.fields["students"]
        _tabler(self)
        for f in self.fields.values():
            if isinstance(f.widget, forms.Select):
                f.widget.attrs["class"] = "form-select"
            elif isinstance(f.widget, forms.CheckboxSelectMultiple):
                f.widget.attrs["class"] = "form-check-input"

    def clean_achieved_on(self):
        value = self.cleaned_data["achieved_on"]
        if value < timezone.localdate():
            raise forms.ValidationError("The date cannot be in the past.")
        return value

    def clean(self):
        cleaned = super().clean()
        if self.project is None:
            cleaned["students"] = [self.student]
        else:
            chosen = list(cleaned.get("students") or [])
            if self.student not in chosen:
                chosen.append(self.student)
            cleaned["students"] = chosen
        return cleaned


class OutsideResultForm(forms.Form):
    result = forms.ChoiceField(choices=Achievement.Result.choices)
    proof = forms.FileField(required=False, label="File")
    proof_url = forms.URLField(required=False, label="Link")

    def __init__(self, data=None, files=None, *, instance=None, **kwargs):
        super().__init__(data, files, **kwargs)
        self.instance = instance
        if instance is not None and instance.result:
            self.fields["result"].initial = instance.result
            self.fields["proof_url"].initial = instance.proof_url
        _tabler(self)
        self.fields["result"].widget.attrs["class"] = "form-select"

    def clean(self):
        cleaned = super().clean()
        held = self.instance is not None and self.instance.proof_file_id
        if not cleaned.get("proof") and not held and not (cleaned.get("proof_url") or "").strip():
            self.add_error(None, "Add a proof file or a link.")
        return cleaned
