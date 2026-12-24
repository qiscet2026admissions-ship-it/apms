"""Admin correction pages for one Batch."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404

from apps.core.corrections import serve
from apps.core.navigation import safe_next
from apps.core.permissions import ActionNotAllowed, require

from . import admin_corrections as corrections
from . import workspace
from .changes import reassignment_candidates
from .models import Batch, MentorAssignment, StudentEnrollment
from .workspace import to_int as _int


def _batch(pk):
    return get_object_or_404(
        Batch.objects.select_related(
            "offering__year",
            "offering__branch",
            "offering__section",
            "offering__semester",
            "mentor_assignment__faculty__user",
            "leader__user",
            "project",
        ),
        pk=pk,
    )


def _back(request, batch, student=None):
    if target := safe_next(request):  # opened from a list that wants its reader back
        return target
    back = workspace.safe_back(request)
    if request.GET.get("view") == "students" and student is not None:  # opened from a student search
        return workspace.student_url(batch.offering, student, back)
    return workspace.section_url(batch.offering, view="batches", back=back, batch=batch.pk)


def _selected_member(request, members):
    student_id = _int(request.GET.get("student"))
    return next((member for member in members if member.enrollment.student_id == student_id), None)


@login_required
def mentor(request, pk):
    batch = _batch(pk)
    require(request.user, "batch.correct", batch)
    options = [
        {"value": str(row.pk), "label": row.faculty.user.full_name}
        for row in reassignment_candidates(batch).select_related("faculty__user")
    ]

    def fields():
        return [
            {
                "name": "mentor",
                "label": "New Mentor",
                "kind": "select",
                "required": True,
                "value": request.POST.get("mentor", ""),
                "options": options,
            }
        ]

    def build(post):
        assignment = MentorAssignment.objects.filter(pk=_int(post.get("mentor"))).first()
        if assignment is None:
            raise ActionNotAllowed("Choose an eligible Mentor assigned to this Section.")
        return corrections.preview_mentor(batch, assignment, post.get("reason"))

    def commit(built):
        assignment = MentorAssignment.objects.get(pk=built["assignment_id"])
        corrections.admin_reassign_mentor(request.user, batch, assignment, built["reason"], built["old_mentor"])

    selected = None
    if request.GET.get("student"):
        selected = _selected_member(request, batch.members.select_related("enrollment__student"))
    return serve(
        request,
        title=f"Change Mentor of Batch {batch.number}",
        pretitle=str(batch.offering),
        back=_back(request, batch, selected.enrollment.student if selected else None),
        fields=fields,
        build=build,
        commit=commit,
        success=lambda built: f"Batch {batch.number} has a new Mentor.",
        page_class="batch-screen",
        current=workspace.current_settings(batch, "mentor"),
        batch=batch,
    )


@login_required
def leader(request, pk):
    batch = _batch(pk)
    require(request.user, "batch.correct", batch)
    members = list(batch.members.select_related("enrollment__student__user"))
    selected = _selected_member(request, members)
    initial = str(selected.enrollment_id) if selected and selected.enrollment.student_id != batch.leader_id else ""

    def fields():
        return [
            {
                "name": "leader",
                "label": "New Leader",
                "kind": "select",
                "required": True,
                "value": request.POST.get("leader", initial),
                "options": [
                    {"value": str(member.enrollment_id), "label": member.enrollment.student.user.full_name}
                    for member in members
                    if member.enrollment.student_id != batch.leader_id
                ],
            }
        ]

    def build(post):
        return corrections.preview_leader(batch, _int(post.get("leader")), post.get("reason"))

    def commit(built):
        corrections.admin_set_leader(request.user, batch, built["enrollment_id"], built["reason"], built["old_leader"])

    return serve(
        request,
        title=f"Change Leader of Batch {batch.number}",
        pretitle=str(batch.offering),
        back=_back(request, batch, selected.enrollment.student if selected else None),
        fields=fields,
        build=build,
        commit=commit,
        success=lambda built: f"Batch {batch.number} has a new Leader.",
        page_class="batch-screen",
        current=workspace.current_settings(batch, "leader"),
        batch=batch,
    )


@login_required
def move(request, pk):
    batch = _batch(pk)
    require(request.user, "batch.correct", batch)
    members = list(batch.members.select_related("enrollment__student__user", "enrollment__student__branch"))
    selected = _selected_member(request, members)
    initial = str(selected.enrollment_id) if selected else ""

    def fields():
        enrollment_id = request.POST.get("student", initial)
        member = next((row for row in members if str(row.enrollment_id) == enrollment_id), None)
        rows = [
            {
                "name": "student",
                "label": "Student",
                "kind": "select",
                "required": True,
                "value": enrollment_id,
                "options": [
                    {
                        "value": str(row.enrollment_id),
                        "label": f"{row.enrollment.student.roll_number} {row.enrollment.student.user.full_name}"
                        + (" (Leader)" if row.enrollment.student_id == batch.leader_id else ""),
                    }
                    for row in members
                ],
            }
        ]
        # Before a student is chosen, offer what any member could move to; the preview checks the choice.
        candidates = {row.enrollment.student.branch_id: row.enrollment.student for row in members}
        if member is not None:
            candidates = {member.enrollment.student.branch_id: member.enrollment.student}
        destinations = {
            other.pk: other
            for student in candidates.values()
            for other in corrections.move_destinations(batch, student)
        }
        rows.append(
            {
                "name": "destination",
                "label": "Move to",
                "kind": "select",
                "required": True,
                "value": request.POST.get("destination", request.GET.get("to", "")),
                "options": [
                    {
                        "value": str(other.pk),
                        "label": f"{other} · {other.mentor_assignment.faculty.user.full_name}",
                    }
                    for other in destinations.values()
                ],
            }
        )
        leader_moves = member is not None and batch.leader_id == member.enrollment.student_id
        if member is None or leader_moves:
            rows.append(
                {
                    "name": "replacement",
                    "label": "New Leader" if leader_moves else "New Leader, if the Leader moves",
                    "kind": "select",
                    "required": leader_moves,
                    "value": request.POST.get("replacement", ""),
                    "options": [
                        {"value": str(row.enrollment_id), "label": row.enrollment.student.user.full_name}
                        for row in members
                        if row.enrollment.student_id != batch.leader_id
                        and row.enrollment.eligibility == StudentEnrollment.Eligibility.ELIGIBLE
                    ],
                }
            )
        return rows

    def build(post):
        destination = Batch.objects.filter(pk=_int(post.get("destination"))).first()
        if destination is None:
            raise ActionNotAllowed("Choose a Batch.")
        return corrections.preview_move(
            batch,
            destination,
            _int(post.get("student")),
            _int(post.get("replacement")),
            post.get("reason"),
        )

    def commit(built):
        destination = Batch.objects.get(pk=built["destination_id"])
        corrections.admin_move_student(
            request.user,
            batch,
            destination,
            built["enrollment_id"],
            built["replacement_id"],
            built["reason"],
        )

    return serve(
        request,
        title=f"Move a student from Batch {batch.number}",
        pretitle=str(batch.offering),
        back=_back(request, batch, selected.enrollment.student if selected else None),
        fields=fields,
        build=build,
        commit=commit,
        success=lambda built: "The student has moved.",
        page_class="batch-screen",
        current=workspace.current_settings(batch, "mentor", "leader"),
        batch=batch,
    )
