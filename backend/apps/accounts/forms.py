import re

from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.contrib.auth.password_validation import password_validators_help_text_html, validate_password
from django.db import transaction
from django.template.defaultfilters import pluralize

from . import sign_in_limit
from .models import User


def _tabler(form):
    for field in form.fields.values():
        field.widget.attrs.setdefault("class", "form-control")
    return form


class LoginForm(AuthenticationForm):
    error_messages = {
        "invalid_login": "Login ID or password is incorrect.",
        "inactive": "This account is not active. Contact the Admin office.",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Login ID"
        self.fields["username"].widget.attrs.update(placeholder="Roll Number or Employee ID", autofocus=True)
        _tabler(self)

    def clean(self):
        login_id = self.cleaned_data.get("username")
        if not sign_in_limit.applies_to(login_id):
            return super().clean()
        with transaction.atomic():
            user = sign_in_limit.lock(login_id)
            if not sign_in_limit.minutes_left(user):
                try:
                    return super().clean()
                except forms.ValidationError as exc:
                    refusal = exc  # raised after the block: raised here, it would undo the count
            if minutes := sign_in_limit.minutes_left(user):
                refusal = forms.ValidationError(
                    f"Too many wrong passwords. Try again in {minutes} minute{pluralize(minutes)}, "
                    "or ask Admin to reset the password."
                )
        raise refusal


class ChangePasswordForm(PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["new_password1"].help_text = password_validators_help_text_html()
        _tabler(self)


class ResetPasswordForm(forms.Form):
    new_password = forms.CharField(label="New default password", widget=forms.PasswordInput, strip=False)

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        _tabler(self)

    def clean_new_password(self):
        password = self.cleaned_data["new_password"]
        validate_password(password, self.user)
        return password


def normalize_roll_number(roll_number):
    return "".join(roll_number.split()).casefold()


class RollNumberLookupForm(forms.Form):
    roll_number = forms.CharField(label="Roll number", widget=forms.TextInput(attrs={"autofocus": True}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _tabler(self)

    def clean_roll_number(self):
        return normalize_roll_number(self.cleaned_data["roll_number"])


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["full_name", "email", "phone"]  # login ID is never editable (BR-30)
        labels = {"phone": "Mobile number"}
        widgets = {"phone": forms.TextInput(attrs={"inputmode": "tel", "autocomplete": "tel"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _tabler(self)

    def clean_phone(self):
        """Optional; Indian mobile saved as 10 digits, with spaces, dashes, +91 or a leading 0 dropped.

        An unchanged number (e.g. a landline from the CSV import) is kept as is, so it never blocks other edits.
        """
        raw = self.cleaned_data["phone"]
        if raw == self.instance.phone:
            return raw
        phone = re.sub(r"[\s().-]", "", raw)
        if not phone:
            return ""
        phone = re.sub(r"^(\+91|0)", "", phone)
        if not re.fullmatch(r"[6-9][0-9]{9}", phone):
            raise forms.ValidationError("Enter a 10-digit mobile number.")
        return phone


class LeaderForm(ProfileForm):
    """A new login for the Principal or the Chairman (accounts.leaders)."""

    initial_password = forms.CharField(
        label="Initial password",
        widget=forms.PasswordInput(render_value=True, attrs={"autocomplete": "new-password"}),
        strip=False,
        help_text=password_validators_help_text_html(),
    )

    class Meta(ProfileForm.Meta):
        fields = ["full_name", "phone", "login_id"]
        labels = {**ProfileForm.Meta.labels, "login_id": "Login ID"}

    def clean_login_id(self):
        login_id = self.cleaned_data["login_id"]
        if User.objects.filter(login_id__iexact=login_id).exists():
            raise forms.ValidationError(f"Login ID {login_id} is already in use.")
        return login_id

    def clean_initial_password(self):
        password = self.cleaned_data["initial_password"]
        validate_password(password)
        return password


class _FacultyChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.user.full_name} · {obj.employee_id} · {obj.department.code}"


class HodAppointForm(forms.Form):
    faculty = _FacultyChoiceField(
        queryset=None,
        label="Faculty member",
        empty_label="Select faculty member",
    )
    login_id = forms.CharField(
        max_length=100,
        label="HoD login ID",
    )
    initial_password = forms.CharField(
        label="Initial password",
        widget=forms.PasswordInput(render_value=True),
        strip=False,
        help_text=password_validators_help_text_html(),
    )
    branches = forms.ModelMultipleChoiceField(
        queryset=None,
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="Branches",
    )
    snapshot = forms.CharField(widget=forms.HiddenInput, required=False)

    def __init__(self, *args, faculty_qs=None, branch_qs=None, **kwargs):
        from apps.academics.models import Branch, Faculty

        super().__init__(*args, **kwargs)
        self.fields["faculty"].queryset = (
            faculty_qs
            if faculty_qs is not None
            else Faculty.objects.filter(status="ACTIVE", user__is_active=True, hod_appointment__isnull=True)
            .select_related("user", "department")
            .order_by("employee_id")
        )
        self.fields["branches"].queryset = (
            branch_qs
            if branch_qs is not None
            else Branch.objects.filter(active=True).select_related("department").order_by("code")
        )
        self.fields["faculty"].widget.attrs.setdefault("class", "form-select")
        self.fields["login_id"].widget.attrs.setdefault("class", "form-control")
        self.fields["initial_password"].widget.attrs.setdefault("class", "form-control")


class HodBranchEditForm(forms.Form):
    branches = forms.ModelMultipleChoiceField(
        queryset=None,
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="Branches",
    )
    snapshot = forms.CharField(widget=forms.HiddenInput, required=False)

    def __init__(self, *args, branch_qs=None, **kwargs):
        from apps.academics.models import Branch

        super().__init__(*args, **kwargs)
        self.fields["branches"].queryset = (
            branch_qs
            if branch_qs is not None
            else Branch.objects.filter(active=True).select_related("department").order_by("code")
        )
