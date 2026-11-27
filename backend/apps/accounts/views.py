from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.core import roles
from apps.core.permissions import ActionNotAllowed, require

from . import services
from .forms import ChangePasswordForm, LoginForm, ProfileForm, ResetPasswordForm
from .models import Role, User


class LoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        from apps.core.updates import SEEN_KEY

        response = super().form_valid(form)
        self.request.session.pop(SEEN_KEY, None)
        return response

    def form_invalid(self, form):
        """After a failed sign-in with a Login ID entered, the cursor goes to Password, the field to retype."""
        if form.data.get("username", "").strip():
            form.fields["username"].widget.attrs.pop("autofocus", None)
            form.fields["password"].widget.attrs["autofocus"] = True
        return super().form_invalid(form)


@login_required
def password_change(request):
    forced = request.user.must_change_password
    form = ChangePasswordForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        services.password_changed(user)
        update_session_auth_hash(request, user)  # stay signed in on this device
        messages.success(request, "Your password has been changed.")
        return redirect("dashboard:home")
    template = "accounts/password_change_forced.html" if forced else "accounts/password_change.html"
    return render(request, template, {"form": form})


@login_required
def profile(request):
    student = getattr(request.user, "student", None) if request.user.has_role(roles.STUDENT) else None
    if request.method == "POST" and request.POST.get("action") == "photo":
        from apps.academics import photos

        try:
            if student is None or not request.FILES.get("photo"):
                raise ActionNotAllowed("Choose a JPEG or PNG photo.")
            photos.set_photo(request.user, student, request.FILES["photo"], photos.STUDENT)
            messages.success(request, "Photo saved.")
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        return redirect("accounts:profile")
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profile saved.")
        return redirect("accounts:profile")
    return render(request, "accounts/profile.html", {"form": form, "student": student})


@login_required
@require_POST
def switch_role(request):
    """Faculty with several roles switch the menu between them (BR-22)."""
    code = request.POST.get("role")
    if code in request.user.role_codes():
        request.session["active_role"] = code
    target = request.POST.get("next", "")  # e.g. the worklist's "switch to Mentor" button returns to the worklist
    if url_has_allowed_host_and_scheme(target, {request.get_host()}, require_https=request.is_secure()):
        return redirect(target)
    return redirect("dashboard:home")


USERS_PER_PAGE = 50
STATUS_FILTERS = {"active": {"is_active": True}, "inactive": {"is_active": False}}


@login_required
def user_list(request):
    """Every account, filtered by name or Login ID, role, status and default password."""
    require(request.user, "user.list")
    f = request.GET
    query = f.get("q", "").strip()
    users = User.objects.prefetch_related("roles")
    if query:
        users = users.filter(Q(login_id__icontains=query) | Q(full_name__icontains=query))
    role = f.get("role", "")
    # Staff by default (students have /students/); a search or the default-password filter looks at everyone.
    staff_only = not role and not query and f.get("password") != "default"
    if staff_only:
        users = users.exclude(userrole__role__code=roles.STUDENT)
    elif role and role != "all":
        users = users.filter(userrole__role__code=role)
    if f.get("status") in STATUS_FILTERS:
        users = users.filter(**STATUS_FILTERS[f["status"]])
    if f.get("password") == "default":
        users = users.filter(is_active=True, must_change_password=True)
    page = Paginator(users.distinct(), USERS_PER_PAGE).get_page(f.get("page"))
    params = f.copy()
    params.pop("page", None)
    return render(
        request,
        "accounts/user_list.html",
        {
            "page": page,
            "query": query,
            "filters": f,
            "staff_only": staff_only,
            "roles": Role.objects.exclude(code=roles.STUDENT).order_by("name"),
            "student_role": roles.STUDENT,
            "querystring": params.urlencode(),
            "HEAD": roles.HEAD,
        },
    )


@login_required
def reset_password(request, pk):
    target = get_object_or_404(User, pk=pk)
    require(request.user, "user.reset_password", target)
    form = ResetPasswordForm(target, request.POST or None)
    if request.method == "POST" and form.is_valid():
        services.reset_password(request.user, target, form.cleaned_data["new_password"])
        messages.success(request, f"Password reset for {target.full_name}. They must change it at next sign-in.")
        return redirect("accounts:user_list")
    return render(request, "accounts/reset_password.html", {"form": form, "target": target})


@login_required
@require_POST
def assign_head(request, pk):
    target = get_object_or_404(User, pk=pk)
    try:
        services.assign_head(request.user, target)
    except ActionNotAllowed as exc:
        messages.error(request, exc.reason)
    else:
        messages.success(request, f"{target.full_name} is now Head of Projects.")
    return redirect("accounts:user_list")
