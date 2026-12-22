"""Admin correction pages for one Batch."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404

from apps.core.corrections import serve
from apps.core.permissions import ActionNotAllowed, require

from . import admin_corrections as corrections
from . import workspace
from .changes import reassignment_candidates
from .models import Batch, MentorAssignment


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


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
    back = workspace.safe_back(request)
    view = request.GET.get("view")
    if view == "students" and student is not None:
        return workspace.section_url(
            batch.offering, view=view, back=back, student=student.roll_number, anchor=f"student-{student.pk}"
        )
    if view == "batches":
        return workspace.section_url(batch.offering, view=view, back=back, batch=batch.pk, anchor=f"batch-{batch.pk}")
    return workspace.section_url(batch.offering, back=back)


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
        if member is None:
            return rows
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
                    for other in corrections.move_destinations(batch, member.enrollment.student)
                ],
            }
        )
        if batch.leader_id == member.enrollment.student_id:
            rows.append(
                {
                    "name": "replacement",
                    "label": "New Leader",
                    "kind": "select",
                    "required": True,
                    "value": request.POST.get("replacement", ""),
                    "options": [
                        {"value": str(row.enrollment_id), "label": row.enrollment.student.user.full_name}
                        for row in members
                        if row.pk != member.pk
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
