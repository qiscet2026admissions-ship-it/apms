from decimal import Decimal

from django import forms

from apps.academics.forms import TablerForm

from .models import Review, RubricSection


class ReviewSettingsForm(TablerForm):
    mentor_score_max = forms.DecimalField(
        label="Mentor marks",
        min_value=0,
        max_digits=6,
        decimal_places=2,
        help_text="0 means the Mentor does not evaluate this review.",
    )
    reviewer_score_max = forms.DecimalField(label="Reviewer marks", min_value=0, max_digits=6, decimal_places=2)
    rubric_mode = forms.ChoiceField(label="Rubric", choices=Review.RubricMode.choices)
    score_decimals = forms.TypedChoiceField(
        label="Round each evaluator's score to",
        choices=Review._meta.get_field("score_decimals").choices,
        coerce=int,
    )
    deadline = forms.DateField(
        label="Evaluation deadline", required=False, widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )
    expected_trl = forms.IntegerField(label="Expected TRL", required=False, min_value=1, max_value=9)
    ranking_weight = forms.DecimalField(
        label="Ranking weight %",
        required=False,
        min_value=0,
        max_value=100,
        max_digits=5,
        decimal_places=2,
        help_text="Used only when Semester Setup → Ranking weights reviews.",
    )

    def clean(self):
        data = super().clean()
        if data.get("mentor_score_max") == Decimal("0") and data.get("reviewer_score_max") == Decimal("0"):
            raise forms.ValidationError("Give the Mentor or the Reviewer some marks.")
        return data


class SectionForm(TablerForm):
    code = forms.CharField(max_length=20, widget=forms.TextInput(attrs={"style": "width:6rem"}))
    name = forms.CharField(max_length=200)
    kind = forms.ChoiceField(choices=RubricSection.Kind.choices)
    weight_pct = forms.DecimalField(
        label="Weight %",
        min_value=0,
        max_value=100,
        max_digits=5,
        decimal_places=2,
        widget=forms.NumberInput(attrs={"style": "width:6rem"}),
    )


class CriterionRowForm(TablerForm):
    name = forms.CharField(max_length=300)
    max_marks = forms.IntegerField(
        label="Max",
        min_value=0,
        max_value=1000,
        widget=forms.NumberInput(attrs={"style": "width:4rem;padding-left:.5rem;padding-right:.5rem"}),
    )


class DocumentRowForm(TablerForm):
    name = forms.CharField(max_length=300, label="Document")
    required = forms.BooleanField(required=False, initial=True)


CriterionFormSet = forms.formset_factory(CriterionRowForm, extra=1, can_delete=True)
DocumentFormSet = forms.formset_factory(DocumentRowForm, extra=1, can_delete=True)
# Once rows exist, "Add" adds more on the page, so no blank row is shown up front.
FilledCriterionFormSet = forms.formset_factory(CriterionRowForm, extra=0, can_delete=True)
FilledDocumentFormSet = forms.formset_factory(DocumentRowForm, extra=0, can_delete=True)


def kept(formset):
    return [f.cleaned_data for f in formset.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]
