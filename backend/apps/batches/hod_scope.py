"""Server-side scope resolution for Heads of Department (HoD plan, phase 3) and the Principal, whose scope is every
active branch.

Resolves the active academic year, eligible semesters, assigned and selected branches,
permitted Batches (including shared Prime Batches), participating-branch overlap counts,
and branch-restricted student memberships once on the server before any aggregation,
pagination, detail view or report export.
"""

from dataclasses import dataclass
from urllib.parse import urlencode

from django.db.models import Exists, OuterRef, Q

from apps.academics.models import Branch, Faculty, Student
from apps.accounts import services as accounts
from apps.core import permissions, roles
from apps.core.permissions import ActionNotAllowed
from apps.years.models import AcademicYear, SemesterProject

from .models import Batch, BatchMember


def _positive_id(raw):
    text = str(raw).strip() if raw is not None else ""
    if text.isascii() and text.isdigit():
        val = int(text)
        return val if val > 0 else None
    return None


def _raw_list(params, key):
    if params is None:
        return []
    if hasattr(params, "getlist"):
        return list(params.getlist(key))
    value = params.get(key)
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return list(value)
    return [value]


def _has_explicit_filters(params):
    if not params:
        return False
    sem = params.get("semester")
    if sem is not None and str(sem).strip() != "":
        return True
    branches = [str(v).strip() for v in _raw_list(params, "branch") if str(v).strip() != ""]
    return bool(branches)


@dataclass(frozen=True)
class BatchParticipation:
    """How one permitted Batch participates in the HoD's currently selected branches."""

    batch_id: int
    is_prime: bool
    branches: tuple[Branch, ...]
    has_other_branch_members: bool = False

    @property
    def branch_codes(self) -> tuple[str, ...]:
        return tuple(b.code for b in self.branches)

    @property
    def branch_label(self) -> str:
        codes = ", ".join(self.branch_codes)
        if not self.is_prime:
            return codes
        if self.has_other_branch_members and len(self.branch_codes) == 1:
            return f"Prime ({codes}, shared)"
        return f"Prime ({codes})"


@dataclass
class HodScope:
    """Single source of truth for everything an HoD's or the Principal's request may query, view or export."""

    user: object
    access_allowed: bool
    denied_reason: str = ""
    appointment: object = None
    academic_year: AcademicYear | None = None
    eligible_semesters: tuple[SemesterProject, ...] = ()
    semester: SemesterProject | None = None
    assigned_branches: tuple[Branch, ...] = ()
    selected_branches: tuple[Branch, ...] = ()
    all_branches_selected: bool = True

    @property
    def assigned_branch_ids(self) -> tuple[int, ...]:
        return tuple(b.pk for b in self.assigned_branches)

    @property
    def selected_branch_ids(self) -> tuple[int, ...]:
        # Always enforce the intersection of assigned and selected branches.
        assigned = set(self.assigned_branch_ids)
        return tuple(b.pk for b in self.selected_branches if b.pk in assigned)

    @property
    def is_historical_semester(self) -> bool:
        return self.semester is not None and self.semester.status in SemesterProject.CLOSED_STATUSES

    def querystring(self, **extra) -> str:
        """URL query parameters preserving the current semester and branch selection."""
        pairs: list[tuple[str, object]] = []
        if self.semester is not None:
            pairs.append(("semester", self.semester.pk))
        if not self.all_branches_selected:
            for b in self.selected_branches:
                pairs.append(("branch", b.pk))
        for key, value in extra.items():
            if value is None or value == "":
                continue
            if isinstance(value, (list, tuple)):
                for item in value:
                    pairs.append((key, item))
            else:
                pairs.append((key, value))
        return urlencode(pairs)

    def batches_queryset(self):
        """Permitted Batches in the selected semester across selected branches (each Batch once)."""
        branch_ids = self.selected_branch_ids
        if not self.access_allowed or self.semester is None or not branch_ids:
            return Batch.objects.none()
        prime_member_match = BatchMember.objects.filter(
            batch_id=OuterRef("pk"),
            enrollment__student__branch_id__in=branch_ids,
        )
        return Batch.objects.filter(offering__semester=self.semester).filter(
            Q(offering__branch_id__in=branch_ids) | (Q(offering__branch__isnull=True) & Exists(prime_member_match))
        )

    def members_queryset(self, batches=None):
        """Permitted BatchMember rows: strictly intersected with assigned & selected branches."""
        branch_ids = self.selected_branch_ids
        if not self.access_allowed or self.semester is None or not branch_ids:
            return BatchMember.objects.none()
        permitted_batches = self.batches_queryset()
        if batches is not None:
            if isinstance(batches, Batch):
                permitted_batches = permitted_batches.filter(pk=batches.pk)
            else:
                ids = [b.pk if hasattr(b, "pk") else int(b) for b in batches]
                permitted_batches = permitted_batches.filter(pk__in=ids)
        return (
            BatchMember.objects.filter(
                batch__in=permitted_batches,
                enrollment__student__branch_id__in=branch_ids,
            )
            .select_related("enrollment__student__user", "enrollment__student__branch", "batch")
            .order_by("batch_id", "enrollment__student__roll_number")
        )

    def students_queryset(self, batches=None):
        """Permitted Student rows in the selected semester and selected branches."""
        members = self.members_queryset(batches)
        if not self.access_allowed or self.semester is None or not self.selected_branch_ids:
            return Student.objects.none()
        return (
            Student.objects.filter(pk__in=members.values("enrollment__student_id"))
            .select_related("user", "branch")
            .order_by("roll_number")
        )

    def mentors_queryset(self):
        """Active responsible Mentors of permitted Batches in the selected semester."""
        if not self.access_allowed or self.semester is None or not self.selected_branch_ids:
            return Faculty.objects.none()
        permitted = self.batches_queryset().filter(mentor_assignment__active=True)
        return (
            Faculty.objects.filter(pk__in=permitted.values("mentor_assignment__faculty_id"))
            .select_related("user", "department")
            .order_by("user__full_name", "employee_id")
        )

    def participation_map(self, batches=None) -> dict[int, BatchParticipation]:
        """Bulk-load participating selected branches for every permitted Batch in at most two queries."""
        selected_map = {b.pk: b for b in self.selected_branches if b.pk in set(self.assigned_branch_ids)}
        if not self.access_allowed or self.semester is None or not selected_map:
            return {}

        if batches is None:
            batch_rows = list(self.batches_queryset().values_list("pk", "offering__branch_id"))
        else:
            permitted_ids = set(self.batches_queryset().values_list("pk", flat=True))
            loaded = list(batches)
            if loaded and all(hasattr(b, "offering_id") and "offering" in b._state.fields_cache for b in loaded):
                batch_rows = [(b.pk, b.offering.branch_id) for b in loaded if b.pk in permitted_ids]
            else:
                target_ids = [
                    pid for pid in (b.pk if hasattr(b, "pk") else int(b) for b in loaded) if pid in permitted_ids
                ]
                batch_rows = list(Batch.objects.filter(pk__in=target_ids).values_list("pk", "offering__branch_id"))

        prime_ids = [bid for bid, offering_branch_id in batch_rows if offering_branch_id is None]
        prime_selected: dict[int, set[int]] = {bid: set() for bid in prime_ids}
        prime_external: set[int] = set()
        if prime_ids:
            for bid, student_branch_id in (
                BatchMember.objects.filter(batch_id__in=prime_ids)
                .values_list("batch_id", "enrollment__student__branch_id")
                .distinct()
            ):
                if student_branch_id in selected_map:
                    prime_selected[bid].add(student_branch_id)
                else:
                    prime_external.add(bid)

        out: dict[int, BatchParticipation] = {}
        for bid, offering_branch_id in batch_rows:
            if offering_branch_id is not None:
                branch = selected_map.get(offering_branch_id)
                if branch is not None:
                    out[bid] = BatchParticipation(
                        batch_id=bid,
                        is_prime=False,
                        branches=(branch,),
                        has_other_branch_members=False,
                    )
            else:
                matched = tuple(b for b in self.selected_branches if b.pk in prime_selected.get(bid, set()))
                if matched:
                    out[bid] = BatchParticipation(
                        batch_id=bid,
                        is_prime=True,
                        branches=matched,
                        has_other_branch_members=bid in prime_external,
                    )
        return out

    def branch_counts(self, batch_ids=None, participation=None) -> dict:
        """Count distinct Batches once per participating selected branch and once overall, with overlap note."""
        part_map = self.participation_map() if participation is None else participation
        if batch_ids is None:
            considered = set(part_map)
        else:
            considered = {(b.pk if hasattr(b, "pk") else int(b)) for b in batch_ids} & set(part_map)

        by_branch = {b.pk: 0 for b in self.selected_branches}
        overlap_batches = 0
        for bid in considered:
            info = part_map[bid]
            for b in info.branches:
                if b.pk in by_branch:
                    by_branch[b.pk] += 1
            if len(info.branches) > 1:
                overlap_batches += 1

        total = len(considered)
        sum_across = sum(by_branch.values())
        overlap_extra = sum_across - total
        note = "A shared Prime Batch counts under each of its branches and once in Overall." if overlap_batches else ""

        return {
            "by_branch": by_branch,
            "total": total,
            "sum_across_branches": sum_across,
            "overlap_batches": overlap_batches,
            "overlap_extra": overlap_extra,
            "overlap_note": note,
        }

    def require_batch(self, batch_id) -> Batch:
        """Return a permitted Batch in this scope, or raise ActionNotAllowed for out-of-scope IDs."""
        if not self.access_allowed:
            raise ActionNotAllowed(self.denied_reason or "Your role does not allow this action.")
        pk = _positive_id(batch_id)
        if pk is None or self.semester is None:
            raise ActionNotAllowed("You do not have access to this Batch.")
        batch = (
            self.batches_queryset()
            .select_related(
                "project",
                "offering__year",
                "offering__branch",
                "offering__section",
                "offering__semester__academic_year",
                "mentor_assignment__faculty__user",
                "mentor_assignment__faculty__department",
                "leader__user",
            )
            .filter(pk=pk)
            .first()
        )
        if batch is None:
            raise ActionNotAllowed("You do not have access to this Batch.")
        return batch

    def require_mentor(self, faculty_id) -> Faculty:
        """Return a Mentor with visible work in this scope, or raise ActionNotAllowed."""
        if not self.access_allowed:
            raise ActionNotAllowed(self.denied_reason or "Your role does not allow this action.")
        pk = _positive_id(faculty_id)
        if pk is None or self.semester is None:
            raise ActionNotAllowed("You do not have access to this Mentor.")
        mentor = self.mentors_queryset().filter(pk=pk).first()
        if mentor is None:
            raise ActionNotAllowed("You do not have access to this Mentor.")
        return mentor


def _resolve_selected_branches(assigned_branches: tuple[Branch, ...], params) -> tuple[tuple[Branch, ...], bool]:
    raw_values = [str(v).strip() for v in _raw_list(params, "branch") if str(v).strip() != ""]
    if not raw_values or raw_values == ["all"]:
        return assigned_branches, True

    assigned_map = {b.pk: b for b in assigned_branches}
    requested_ids: set[int] = set()
    for raw in raw_values:
        bid = _positive_id(raw)
        if bid is None or bid not in assigned_map:
            raise ActionNotAllowed("You do not have access to the requested branch.")
        requested_ids.add(bid)

    selected = tuple(b for b in assigned_branches if b.pk in requested_ids)
    return selected, len(selected) == len(assigned_branches)


def _resolve_semester(eligible_semesters: tuple[SemesterProject, ...], params) -> SemesterProject | None:
    raw_sem = params.get("semester") if params else None
    raw_text = str(raw_sem).strip() if raw_sem is not None else ""
    if raw_text != "":
        sid = _positive_id(raw_text)
        matched = next((s for s in eligible_semesters if s.pk == sid), None) if sid is not None else None
        if matched is None:
            raise ActionNotAllowed("You do not have access to the requested semester.")
        return matched

    if not eligible_semesters:
        return None
    active = next((s for s in eligible_semesters if s.status == SemesterProject.Status.ACTIVE), None)
    return active if active is not None else eligible_semesters[-1]


def _branches(user):
    """The branches the person looks at: an HoD's own, or every active one for the Principal and the Chairman."""
    if user.role_codes() & set(roles.LEADERS):
        return Branch.objects.filter(active=True).order_by("code")
    return accounts.active_hod_branches(user)


def resolve_hod_scope(user, params=None, *, require_access=True, rule="hod.view") -> HodScope:
    """Resolve and validate the permitted academic year, semester and branch scope on the server."""
    decision = permissions.decide(user, rule)
    if not decision.allowed:
        if require_access or _has_explicit_filters(params):
            raise ActionNotAllowed(decision.reason)
        return HodScope(user=user, access_allowed=False, denied_reason=decision.reason)

    appointment = accounts.active_hod_appointment(user)
    assigned_branches = tuple(_branches(user).select_related("department"))
    if not assigned_branches:
        reason = "No branches are currently assigned to your Head of Department account."
        if require_access or _has_explicit_filters(params):
            raise ActionNotAllowed(reason)
        return HodScope(user=user, access_allowed=False, denied_reason=reason)

    selected_branches, all_selected = _resolve_selected_branches(assigned_branches, params)

    academic_year = AcademicYear.objects.filter(status=AcademicYear.Status.ACTIVE).first()
    if academic_year is None:
        raw_sem = params.get("semester") if params else None
        if raw_sem is not None and str(raw_sem).strip() != "":
            raise ActionNotAllowed("No active academic year is available.")
        return HodScope(
            user=user,
            access_allowed=True,
            appointment=appointment,
            academic_year=None,
            eligible_semesters=(),
            semester=None,
            assigned_branches=assigned_branches,
            selected_branches=selected_branches,
            all_branches_selected=all_selected,
        )

    eligible_semesters = tuple(
        SemesterProject.objects.filter(
            academic_year=academic_year,
            status__in=(SemesterProject.Status.ACTIVE, *SemesterProject.CLOSED_STATUSES),
        )
        .select_related("academic_year")
        .order_by("semester_no")
    )
    semester = _resolve_semester(eligible_semesters, params)

    return HodScope(
        user=user,
        access_allowed=True,
        appointment=appointment,
        academic_year=academic_year,
        eligible_semesters=eligible_semesters,
        semester=semester,
        assigned_branches=assigned_branches,
        selected_branches=selected_branches,
        all_branches_selected=all_selected,
    )


# ------------------------------------------------------------- read-only project access (HoD Sections plan)


def _eligible_semesters_q(prefix=""):
    """Semesters an HoD may look into: active or completed, in the active academic year."""
    return Q(
        **{
            f"{prefix}status__in": (SemesterProject.Status.ACTIVE, *SemesterProject.CLOSED_STATUSES),
            f"{prefix}academic_year__status": AcademicYear.Status.ACTIVE,
        }
    )


def open_semesters():
    """The active year's semesters that have started: the one now running first, then the latest completed."""
    found = SemesterProject.objects.filter(_eligible_semesters_q()).select_related("academic_year")
    return sorted(found, key=lambda s: (s.status != SemesterProject.Status.ACTIVE, -s.semester_no))


def current_semester():
    """The semester now running, or the last completed one until the next starts."""
    return next(iter(open_semesters()), None)


def _assigned_branch_ids(user):
    if not roles.is_viewer(user):
        return []
    return list(_branches(user).values_list("pk", flat=True))


def permitted_batches(user):
    """Every Batch an active HoD or the Principal may open, in every eligible semester of the active year.

    A Batch of an assigned branch, or a Prime Batch with at least one member from an assigned branch.
    Never a Batch only because it shares a Section or a Mentor with one that is permitted.
    """
    branch_ids = _assigned_branch_ids(user)
    if not branch_ids:
        return Batch.objects.none()
    own_member = BatchMember.objects.filter(batch_id=OuterRef("pk"), enrollment__student__branch_id__in=branch_ids)
    return Batch.objects.filter(_eligible_semesters_q("offering__semester__")).filter(
        Q(offering__branch_id__in=branch_ids) | (Q(offering__branch__isnull=True) & Exists(own_member))
    )


def permits_project(user, project):
    """The HoD, the Principal or the Chairman may open this project's page and files, read-only."""
    if not roles.is_viewer(user):
        return False
    return permitted_batches(user).filter(pk=project.batch_id).exists()


def permits_semester(user, semester):
    """The HoD or the Principal may open this semester's shared files, such as milestone templates."""
    if not _assigned_branch_ids(user):
        return False
    return SemesterProject.objects.filter(_eligible_semesters_q(), pk=semester.pk).exists()


def permits_student(user, student):
    """The student is in a Batch the HoD or the Principal may open: a shared Prime Batch shows all its members."""
    if not roles.is_viewer(user):
        return False
    return BatchMember.objects.filter(
        enrollment__student=student, batch__in=permitted_batches(user).values("pk")
    ).exists()
