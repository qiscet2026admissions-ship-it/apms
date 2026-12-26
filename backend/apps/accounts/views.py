import time

from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.audit.services import record
from apps.core import lockdown, roles
from apps.core.navigation import safe_next
from apps.core.permissions import ActionNotAllowed, can, require

from . import refusals, services
from .forms import (
    ChangePasswordForm,
    HodAppointForm,
    HodBranchEditForm,
    LoginForm,
    ProfileForm,
    ResetPasswordForm,
    RollNumberLookupForm,
    normalize_roll_number,
)
from .models import HodAppointment, HodBranchAssignment, Role, User
from .policies import mentor_password_reset_members

PENDING = "lockdown_pending"  # who gave the right password, for which lock, and until when
PENDING_TIME = 5 * 60


class LoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm

    @property
    def redirect_authenticated_user(self):
        """Whoever is signed in skips this page. A form sent from one left open in another tab signs in the person
        typed there."""
        return self.request.method != "POST"

    def form_valid(self, form):
        from apps.core.updates import SEEN_KEY

        state, user = lockdown.current(), form.get_user()
        designated = state is not None and user.pk == state.admin_id
        if state is not None and (designated and not self.request.is_secure() or state.locked and not designated):
            if state.locked:
                record(user, "lockdown.sign_in_refused", lockdown.ENTITY)
            form.add_error(None, form.error_messages["invalid_login"])
            return self.form_invalid(form)
        if state is not None and state.locked:
            self.request.session[PENDING] = [user.pk, state.lock_id, time.time() + PENDING_TIME]
            return redirect("accounts:passphrase")
        response = super().form_valid(form)
        self.request.session.pop(SEEN_KEY, None)
        return response

    def form_invalid(self, form):
        """After a failed sign-in with a Login ID entered, the cursor goes to Password, the field to retype."""
        if form.data.get("username", "").strip():
            form.fields["username"].widget.attrs.pop("autofocus", None)
            form.fields["password"].widget.attrs["autofocus"] = True
        return super().form_invalid(form)


def passphrase(request):
    """The second step for the designated Admin while APMS is locked, after the right password over https."""
    state = lockdown.current()
    user_id, lock_id, until = request.session.get(PENDING, (None, "", 0))
    user = User.objects.filter(pk=user_id, is_active=True).first()
    if user is None or not request.is_secure() or state is None or state.lock_id != lock_id or time.time() > until:
        return redirect("accounts:login")
    error = ""
    if request.method == "POST":
        try:
            lockdown.check_passphrase(user, request.POST.get("passphrase", ""))
        except lockdown.LockdownError as exc:
            error = str(exc)
        else:
            del request.session[PENDING]
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            request.session[lockdown.SESSION_KEY] = lock_id
            record(user, "lockdown.sign_in", lockdown.ENTITY)
            return redirect("core:lockdown")
    return render(request, "accounts/passphrase.html", {"error": error})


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
    """Every account, filtered by name or Login ID, role, status, default password and refused sign-in."""
    require(request.user, "user.list")
    f = request.GET
    query = f.get("q", "").strip()
    users = refusals.locked_out() if f.get("password") == "refused" else User.objects.all()
    users = users.prefetch_related("roles")
    if query:
        users = users.filter(Q(login_id__icontains=query) | Q(full_name__icontains=query))
    role = f.get("role", "")
    # Staff by default (students have /students/); a search or a password filter looks at everyone.
    staff_only = not role and not query and f.get("password") not in ("default", "refused")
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
    back = safe_next(request) or reverse("accounts:user_list")
    form = ResetPasswordForm(target, request.POST or None)
    if request.method == "POST" and form.is_valid():
        services.reset_password(request.user, target, form.cleaned_data["new_password"])
        messages.success(request, f"Password reset for {target.full_name}. They must change it at next sign-in.")
        return redirect(back)
    return render(request, "accounts/reset_password.html", {"form": form, "target": target, "back": back})


@login_required
def mentor_password_lookup(request):
    require(request.user, "user.reset_student_password")
    form = RollNumberLookupForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        roll_number = form.cleaned_data["roll_number"]
        members = mentor_password_reset_members(request.user).values_list(
            "enrollment__student_id", "enrollment__student__roll_number", "pk"
        )
        matches = {student_id: pk for student_id, roll, pk in members if normalize_roll_number(roll) == roll_number}
        if len(matches) == 1:
            return redirect("accounts:mentor_student_password_reset", pk=next(iter(matches.values())))
        form.add_error("roll_number", "Ask Admin for help resetting the password for this roll number.")
    return render(request, "accounts/mentor_password_lookup.html", {"form": form})


@login_required
def mentor_student_password_reset(request, pk):
    require(request.user, "user.reset_student_password")
    members = mentor_password_reset_members(request.user).select_related(
        "enrollment__student__user", "batch__offering__branch", "batch__offering__section", "batch__offering__year"
    )
    membership = get_object_or_404(members, pk=pk)
    target = membership.enrollment.student.user
    form = ResetPasswordForm(target, request.POST if request.method == "POST" else None)
    if form.is_valid():
        services.reset_student_password(request.user, membership, form.cleaned_data["new_password"])
        messages.success(request, f"Password reset for {target.full_name}. They must change it at next sign-in.")
        return redirect("accounts:mentor_password_lookup")
    return render(request, "accounts/reset_password.html", {"form": form, "target": target, "membership": membership})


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


def _hod_branch_rows(branches, selected_ids, current_appointment=None):
    assignments = {
        row.branch_id: row.appointment
        for row in HodBranchAssignment.objects.filter(branch__in=branches).select_related(
            "appointment__user", "appointment__faculty__user"
        )
    }
    rows = []
    for branch in branches:
        owner = assignments.get(branch.pk)
        rows.append(
            {
                "branch": branch,
                "owner": owner,
                "is_current_target": current_appointment is not None and owner == current_appointment,
                "checked": branch.pk in selected_ids,
            }
        )
    return rows


@login_required
def hod_list(request):
    """Overview of branch HoD ownership and dedicated HoD accounts for Admin and Head of Projects."""
    from apps.academics.models import Branch

    require(request.user, "hod.manage")
    branches = list(Branch.objects.filter(active=True).select_related("department").order_by("code"))
    owner_by_branch = {
        row.branch_id: row.appointment
        for row in HodBranchAssignment.objects.filter(branch__in=branches).select_related(
            "appointment__user", "appointment__faculty__user", "appointment__faculty__department"
        )
    }
    appointments = list(
        HodAppointment.objects.select_related("user", "faculty__user", "faculty__department")
        .prefetch_related("branch_assignments__branch")
        .order_by("faculty__user__full_name", "user__login_id")
    )
    for appt in appointments:
        appt.assigned_branches = sorted(
            (a.branch for a in appt.branch_assignments.all()),
            key=lambda b: b.code,
        )
    return render(
        request,
        "accounts/hod_list.html",
        {
            "unassigned": [b for b in branches if b.pk not in owner_by_branch],
            "appointments": appointments,
        },
    )


@login_required
def hod_appoint(request):
    """Issue a new dedicated HoD login and initial branch assignments."""
    from apps.academics.models import Branch, Faculty

    require(request.user, "hod.manage")
    faculty_qs = (
        Faculty.objects.filter(status="ACTIVE", user__is_active=True, hod_appointment__isnull=True)
        .select_related("user", "department")
        .order_by("user__full_name", "employee_id")
    )
    branches = list(Branch.objects.filter(active=True).select_related("department").order_by("code"))
    branch_qs = Branch.objects.filter(pk__in=[b.pk for b in branches]).select_related("department").order_by("code")
    fresh_snapshot = services.encode_branch_snapshot(services.branch_owner_map(branches))
    pending_transfers = []

    if request.method == "POST":
        data = request.POST.copy()
        form = HodAppointForm(data, faculty_qs=faculty_qs, branch_qs=branch_qs)
        if form.is_valid():
            cleaned = form.cleaned_data
            try:
                expected = services.decode_branch_snapshot(cleaned.get("snapshot") or "")
                appt = services.appoint_hod(
                    request.user,
                    faculty=cleaned["faculty"],
                    login_id=cleaned["login_id"],
                    initial_password=cleaned["initial_password"],
                    branches=cleaned["branches"],
                    expected_owners=expected,
                    confirm_transfer=request.POST.get("confirm_transfer") == "1",
                )
            except services.HandoverConfirmationRequired as exc:
                pending_transfers = exc.transfers
            except services.ConcurrentAssignmentChange as exc:
                data["snapshot"] = services.encode_branch_snapshot(services.branch_owner_map(branches))
                form = HodAppointForm(data, faculty_qs=faculty_qs, branch_qs=branch_qs)
                form.add_error(None, exc.reason)
            except ActionNotAllowed as exc:
                form.add_error(None, exc.reason)
            else:
                codes = ", ".join(b.code for b in sorted(cleaned["branches"], key=lambda b: b.code))
                messages.success(
                    request,
                    f"Appointed {appt.faculty.user.full_name} as HoD for {codes}.",
                )
                return redirect("accounts:hod_list")
        selected_ids = {int(v) for v in data.getlist("branches") if str(v).isdigit()}
    else:
        preselected = {int(v) for v in request.GET.getlist("branch") if str(v).isdigit()}
        form = HodAppointForm(
            initial={"snapshot": fresh_snapshot, "branches": list(preselected)},
            faculty_qs=faculty_qs,
            branch_qs=branch_qs,
        )
        selected_ids = preselected

    return render(
        request,
        "accounts/hod_form.html",
        {
            "form": form,
            "creating": True,
            "appointment": None,
            "branch_rows": _hod_branch_rows(branches, selected_ids),
            "pending_transfers": pending_transfers,
        },
    )


@login_required
def hod_edit(request, pk):
    """Manage branch assignments and handovers for an existing dedicated HoD account."""
    from apps.academics.models import Branch

    appointment = get_object_or_404(
        HodAppointment.objects.select_related("user", "faculty__user", "faculty__department"),
        pk=pk,
    )
    require(request.user, "hod.manage", appointment)
    held_ids = set(appointment.branch_assignments.values_list("branch_id", flat=True))
    branch_qs = Branch.objects.filter(Q(active=True) | Q(pk__in=held_ids)).select_related("department").order_by("code")
    branches = list(branch_qs)
    fresh_snapshot = services.encode_branch_snapshot(services.branch_owner_map(branches))
    pending_transfers = []

    if request.method == "POST":
        data = request.POST.copy()
        form = HodBranchEditForm(data, branch_qs=branch_qs)
        if form.is_valid():
            cleaned = form.cleaned_data
            try:
                expected = services.decode_branch_snapshot(cleaned.get("snapshot") or "")
                services.update_hod_branches(
                    request.user,
                    appointment,
                    branches=cleaned["branches"],
                    expected_owners=expected,
                    confirm_transfer=request.POST.get("confirm_transfer") == "1",
                )
            except services.HandoverConfirmationRequired as exc:
                pending_transfers = exc.transfers
            except services.ConcurrentAssignmentChange as exc:
                data["snapshot"] = services.encode_branch_snapshot(services.branch_owner_map(branches))
                form = HodBranchEditForm(data, branch_qs=branch_qs)
                form.add_error(None, exc.reason)
            except ActionNotAllowed as exc:
                form.add_error(None, exc.reason)
            else:
                codes = [b.code for b in sorted(cleaned["branches"], key=lambda b: b.code)]
                if codes:
                    messages.success(
                        request,
                        f"Saved. {appointment.faculty.user.full_name} now has {', '.join(codes)}.",
                    )
                else:
                    messages.success(
                        request,
                        f"Saved. {appointment.faculty.user.full_name} has no branches and no access.",
                    )
                return redirect("accounts:hod_list")
        selected_ids = {int(v) for v in data.getlist("branches") if str(v).isdigit()}
    else:
        form = HodBranchEditForm(
            initial={"branches": sorted(held_ids), "snapshot": fresh_snapshot},
            branch_qs=branch_qs,
        )
        selected_ids = set(held_ids)

    return render(
        request,
        "accounts/hod_form.html",
        {
            "form": form,
            "creating": False,
            "appointment": appointment,
            "branch_rows": _hod_branch_rows(branches, selected_ids, current_appointment=appointment),
            "pending_transfers": pending_transfers,
            "may_reset_password": can(request.user, "user.reset_password", appointment.user),
        },
    )
