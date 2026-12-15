from django import forms
from django.utils import timezone

from apps.academics.forms import TablerForm

from .models import RankingConfiguration


class CreateYearForm(TablerForm):
    start_year = forms.IntegerField(min_value=2000, max_value=2100)
    copy = forms.MultipleChoiceField(required=False, widget=forms.CheckboxSelectMultiple, label="Copy from")

    def __init__(self, *args, copy_choices=None, source=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["copy"].choices = list((copy_choices or {}).items())
        self.fields["copy"].label = f"Copy settings from {source}" if source else "Copy settings"
        self.fields["copy"].widget.attrs = {"class": "form-check-input"}


def _growing(**attrs):
    """A one-line textarea that grows with its text (CSS field-sizing, with a small script fallback in the
    template), so long milestone names and TRL descriptions are never clipped at any width."""
    return forms.Textarea(attrs={"rows": 1, "style": "field-sizing:content;resize:none", "data-autogrow": "", **attrs})


def _one_line(value):
    """Names are single-line: a pasted line break becomes a space."""
    return " ".join(value.splitlines()) if value else value


class MilestoneRowForm(TablerForm):
    id = forms.IntegerField(required=False, widget=forms.HiddenInput)
    order = forms.IntegerField(required=False, min_value=1, widget=forms.NumberInput(attrs={"style": "width:4.5rem"}))
    ranking_weight = forms.DecimalField(
        required=False,
        min_value=0,
        max_digits=6,
        decimal_places=2,
        widget=forms.NumberInput(attrs={"style": "width:5.5rem", "step": "any"}),
    )
    name = forms.CharField(max_length=300, widget=_growing(**{"data-single-line": ""}))
    deadline = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    description = forms.CharField(
        required=False, max_length=1000, widget=_growing(placeholder="Description (optional)")
    )

    def clean_name(self):
        return _one_line(self.cleaned_data["name"])


class ChecklistRowForm(TablerForm):
    id = forms.IntegerField(required=False, widget=forms.HiddenInput)
    item_name = forms.CharField(max_length=300, label="Item")
    required = forms.BooleanField(required=False, initial=True)


class TRLRowForm(TablerForm):
    description = forms.CharField(max_length=300, widget=_growing(**{"data-single-line": ""}))
    expected_evidence = forms.CharField(required=False, widget=_growing())

    def clean_description(self):
        return _one_line(self.cleaned_data["description"])


MilestoneFormSet = forms.formset_factory(MilestoneRowForm, extra=2, can_delete=True)
ChecklistFormSet = forms.formset_factory(ChecklistRowForm, extra=2, can_delete=True)
TRLFormSet = forms.formset_factory(TRLRowForm, extra=0, min_num=9, max_num=9, validate_min=True, validate_max=True)


class SubmissionDeadlineForm(TablerForm):
    deadline = forms.DateField(
        required=False,
        label="Final submission deadline",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    no_reviews_planned = forms.BooleanField(required=False, label="No reviews planned")


class RankingForm(TablerForm):
    review_weight = forms.IntegerField(min_value=0, max_value=100, label="Review marks")
    trl_weight = forms.IntegerField(min_value=0, max_value=100, label="TRL")
    milestone_weight = forms.IntegerField(min_value=0, max_value=100, label="Milestone progress")
    review_combination_method = forms.ChoiceField(
        label="How reviews combine", choices=RankingConfiguration.ReviewMethod.choices
    )
    trl_scale = forms.ChoiceField(label="TRL scale", choices=RankingConfiguration.TRLScale.choices)
    milestone_method = forms.ChoiceField(
        label="Milestone progress", choices=RankingConfiguration.MilestoneMethod.choices
    )
    final_decimals = forms.TypedChoiceField(
        label="Decimals in the final score", coerce=int, choices=[(0, "0 — whole number"), (1, "1"), (2, "2")]
    )
    review_decimals = forms.TypedChoiceField(
        label="Decimals in review rankings", coerce=int, choices=[(2, "2"), (1, "1"), (0, "0 — whole number")]
    )
    # Short option labels so the selects fit a phone; the hint spells the rule out (the model choices stay as they are).
    student_tiebreak = forms.ChoiceField(
        label="Student ties",
        choices=[
            (RankingConfiguration.StudentTieBreak.INDIVIDUAL, "Individual marks"),
            (RankingConfiguration.StudentTieBreak.NONE, "Same rank"),
        ],
        help_text="Students level on the final score: the one with higher Individual marks ranks first, "
        "and if they are still level they share a rank. Same rank: they always share it.",
    )
    batch_tiebreak = forms.ChoiceField(
        label="Batch ties",
        choices=[
            (RankingConfiguration.BatchTieBreak.GROUP, "Group marks"),
            (RankingConfiguration.BatchTieBreak.NONE, "Same rank"),
        ],
        help_text="Batches level on the final score: the one with higher Group marks ranks first, "
        "and if they are still level they share a rank. Same rank: they always share it.",
    )

    WEIGHTS = ("review_weight", "trl_weight", "milestone_weight")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if name not in self.WEIGHTS:
                field.required = False  # a missing option keeps its current value or default

    def options(self):
        """Calculation options that were actually given."""
        return {k: v for k, v in self.cleaned_data.items() if k not in self.WEIGHTS and v not in ("", None)}

    def clean(self):
        data = super().clean()
        values = [data.get(k) for k in self.WEIGHTS]
        if None not in values and sum(values) != 100:
            raise forms.ValidationError(f"Weights must total 100% (now {sum(values)}%).")
        return data


def kept_rows(formset):
    """Filled-in, non-deleted rows of a valid formset, sorted by their Order box (blank keeps position)."""
    rows = [f.cleaned_data for f in formset.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]
    big = len(rows) + 1
    return [r for _, r in sorted(enumerate(rows), key=lambda p: (p[1].get("order") or big + p[0], p[0]))]


def today():
    return timezone.localdate()
