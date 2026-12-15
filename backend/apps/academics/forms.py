from django import forms
from django.contrib.auth.password_validation import validate_password

from .models import TERM_CHOICES, Branch, Department, Faculty, ProjectDomain, Section, Student, YearDefinition
from .services import FACULTY_TRANSITIONS, STUDENT_TRANSITIONS


def style_fields(form):
    """Give each widget the matching Tabler class."""
    for f in form.fields.values():
        widget = f.widget
        if isinstance(widget, forms.CheckboxInput):
            widget.attrs.setdefault("class", "form-check-input")
        elif isinstance(widget, forms.Select):
            widget.attrs.setdefault("class", "form-select")
        else:
            widget.attrs.setdefault("class", "form-control")


class TablerForm(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_fields(self)


class TablerModelForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_fields(self)


def semester_choices():
    """Every Year has Semester I and II; forms store the course semester (IV Year · Sem I → 7)."""
    return TERM_CHOICES


def _to_course_semester(data):
    if data.get("year") and data.get("semester_no"):
        data["semester_no"] = data["year"].course_semester(data["semester_no"])
    return data


class PlacementMixin(forms.Form):
    year = forms.ModelChoiceField(YearDefinition.objects.all())
    semester_no = forms.TypedChoiceField(label="Semester", coerce=int)
    section = forms.ModelChoiceField(Section.objects.filter(active=True).in_display_order())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["semester_no"].choices = semester_choices()

    def clean(self):
        return _to_course_semester(super().clean())


# ------------------------------------------------------------ master data


class DepartmentForm(TablerModelForm):
    class Meta:
        model = Department
        fields = ["code", "name"]


class ProjectDomainForm(TablerModelForm):
    class Meta:
        model = ProjectDomain
        fields = ["code", "name"]


class BranchForm(TablerModelForm):
    class Meta:
        model = Branch
        fields = ["department", "code", "name"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["department"].queryset = Department.objects.filter(active=True)


class SectionForm(TablerModelForm):
    class Meta:
        model = Section
        fields = ["code", "display_name"]
        help_texts = {"code": "Roman numeral, e.g. IV. A Prime section is P plus the numeral: PI, PII."}

    def clean_code(self):
        return self.cleaned_data["code"].strip().upper()


class YearForm(TablerModelForm):
    class Meta:
        model = YearDefinition
        fields = ["year_number", "display_name", "project_required"]


# --------------------------------------------------------------- students


class StudentCreateForm(PlacementMixin, TablerForm):
    roll_number = forms.CharField(max_length=100)
    full_name = forms.CharField(max_length=200)
    branch = forms.ModelChoiceField(Branch.objects.filter(active=True), help_text="Cannot be changed later.")
    email = forms.EmailField(required=False)
    phone = forms.CharField(max_length=30, required=False)
    password = forms.CharField(label="Default password", widget=forms.PasswordInput, strip=False)

    field_order = ["roll_number", "full_name", "branch", "year", "semester_no", "section", "email", "phone", "password"]

    def clean_roll_number(self):
        return self.cleaned_data["roll_number"].strip().upper()

    def clean_password(self):
        validate_password(self.cleaned_data["password"])
        return self.cleaned_data["password"]


class StudentEditForm(PlacementMixin, TablerForm):
    full_name = forms.CharField(max_length=200)
    email = forms.EmailField(required=False)
    phone = forms.CharField(max_length=30, required=False)

    field_order = ["full_name", "email", "phone", "year", "semester_no", "section"]


# An empty first option, so no status is chosen by accident.
CHOOSE_STATUS = ("", "Choose new status")


class StudentStatusForm(TablerForm):
    status = forms.ChoiceField()
    year = forms.ModelChoiceField(YearDefinition.objects.all(), required=False)
    semester_no = forms.TypedChoiceField(label="Semester", coerce=int, required=False, empty_value=None)
    section = forms.ModelChoiceField(Section.objects.filter(active=True).in_display_order(), required=False)

    def __init__(self, student, *args, **kwargs):
        super().__init__(*args, **kwargs)
        allowed = STUDENT_TRANSITIONS.get(student.status, set())
        self.final = not allowed
        self.fields["status"].label = "New status"
        self.fields["status"].choices = [CHOOSE_STATUS] + [
            (v, label) for v, label in Student.Status.choices if v in allowed
        ]
        self.fields["semester_no"].choices = [("", "---------"), *semester_choices()]
        self.reactivating = student.status == Student.Status.INACTIVE

    def clean(self):
        return _to_course_semester(super().clean())


# ---------------------------------------------------------------- faculty


class FacultyCreateForm(TablerForm):
    employee_id = forms.CharField(max_length=100)
    full_name = forms.CharField(max_length=200)
    department = forms.ModelChoiceField(Department.objects.filter(active=True))
    mentor = forms.BooleanField(required=False, initial=True, label="Mentor")
    reviewer = forms.BooleanField(required=False, initial=True, label="Reviewer")
    email = forms.EmailField(required=False)
    phone = forms.CharField(max_length=30, required=False)
    password = forms.CharField(label="Default password", widget=forms.PasswordInput, strip=False)

    def clean_employee_id(self):
        return self.cleaned_data["employee_id"].strip().upper()

    def clean_password(self):
        validate_password(self.cleaned_data["password"])
        return self.cleaned_data["password"]


class FacultyEditForm(TablerForm):
    full_name = forms.CharField(max_length=200)
    department = forms.ModelChoiceField(Department.objects.filter(active=True))
    mentor = forms.BooleanField(required=False, label="Mentor")
    reviewer = forms.BooleanField(required=False, label="Reviewer")
    email = forms.EmailField(required=False)
    phone = forms.CharField(max_length=30, required=False)


class FacultyStatusForm(TablerForm):
    status = forms.ChoiceField()

    def __init__(self, faculty, *args, **kwargs):
        super().__init__(*args, **kwargs)
        allowed = FACULTY_TRANSITIONS.get(faculty.status, set())
        self.final = not allowed
        self.fields["status"].label = "New status"
        self.fields["status"].choices = [CHOOSE_STATUS] + [
            (v, label) for v, label in Faculty.Status.choices if v in allowed
        ]


# ---------------------------------------------------------- import, promote


class ImportForm(TablerForm):
    kind = forms.ChoiceField(label="Import", choices=[("students", "Students"), ("faculty", "Faculty")])
    file = forms.FileField(help_text="A .csv or .xlsx file with a header row.")
    password = forms.CharField(
        label="Default password",
        widget=forms.PasswordInput,
        strip=False,
        help_text="Everyone imported gets this password and must change it at first sign-in.",
    )


class PromotionFilterForm(TablerForm):
    branch = forms.ModelChoiceField(Branch.objects.filter(active=True), empty_label="Choose a branch")
    year = forms.ModelChoiceField(YearDefinition.objects.all(), required=False, empty_label="All Years")
    semester_no = forms.TypedChoiceField(label="Semester", coerce=int, required=False, empty_value=None)
    section = forms.ModelChoiceField(
        Section.objects.filter(active=True).in_display_order(), required=False, empty_label="All Sections"
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["semester_no"].choices = [("", "All Semesters"), *semester_choices()]
