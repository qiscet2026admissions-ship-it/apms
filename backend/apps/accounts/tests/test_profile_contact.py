"""My profile: mobile number is optional, checked, and saved as 10 digits."""

import pytest
from django.urls import reverse

from apps.accounts.forms import ProfileForm


def _form(user, phone):
    return ProfileForm({"full_name": user.full_name, "email": "", "phone": phone}, instance=user)


@pytest.mark.parametrize(
    "entered", ["9876543210", "98765 43210", "98765-43210", "+91 98765 43210", "09876543210", "(+91) 98765.43210"]
)
def test_mobile_number_is_saved_as_ten_digits(make_user, entered):
    form = _form(make_user(), entered)
    assert form.is_valid(), form.errors
    assert form.cleaned_data["phone"] == "9876543210"


@pytest.mark.parametrize(
    "entered",
    ["12345", "5876543210", "98765432101", "98765abcde", "9\u0668\u0667\u0666\u0665\u0664\u0663\u0662\u0661\u0660"],
)
def test_wrong_mobile_number_is_refused(make_user, entered):
    form = _form(make_user(), entered)
    assert not form.is_valid()
    assert form.errors["phone"] == ["Enter a 10-digit mobile number."]


def test_mobile_number_may_stay_empty(make_user):
    form = _form(make_user(), "")
    assert form.is_valid() and form.cleaned_data["phone"] == ""


def test_unchanged_imported_number_does_not_block_other_edits(make_user):
    user = make_user(phone="0471 2345678 / ext 12")  # a landline from the CSV import
    form = ProfileForm({"full_name": "New Name", "email": "", "phone": user.phone}, instance=user)
    assert form.is_valid(), form.errors
    assert form.cleaned_data["phone"] == "0471 2345678 / ext 12"


def test_profile_page_labels_the_field_mobile_number(client, make_user):
    client.force_login(make_user())
    html = client.get(reverse("accounts:profile")).content.decode()
    assert "Mobile number" in html and 'inputmode="tel"' in html
