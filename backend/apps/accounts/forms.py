import re

from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.contrib.auth.password_validation import password_validators_help_text_html, validate_password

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
