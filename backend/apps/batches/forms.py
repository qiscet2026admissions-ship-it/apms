from django import forms

from apps.academics.forms import TablerForm
from apps.academics.models import Student

from .changes import members_with_marks, move_targets, reassignment_candidates, students_without_batch
from .models import Batch, BatchChangeRequest, MentorAssignment, StudentEnrollment


class EnrollmentChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, enrollment):
        return f"{enrollment.student.roll_number} · {enrollment.student.user.full_name}"


class BatchChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, batch):
        return f"Batch {batch.number} · {batch.mentor.user.full_name}"


class MentorChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, assignment):
        return f"{assignment.faculty.employee_id} · {assignment.faculty.user.full_name}"


class StudentTransferForm(TablerForm):
    student = EnrollmentChoiceField(StudentEnrollment.objects.none())
    destination = BatchChoiceField(Batch.objects.none(), label="Move to")
    replacement = EnrollmentChoiceField(
        StudentEnrollment.objects.none(),
        label="New leader for this Batch",
        required=False,
        help_text="Required if the current leader moves.",
    )
    reason = forms.CharField(max_length=300, required=False, help_text="Required for a transfer to another Mentor.")

    def __init__(self, batch, *args, **kwargs):
        super().__init__(*args, **kwargs)
        roster = StudentEnrollment.objects.filter(membership__batch=batch).select_related("student__user")
        eligible = roster.filter(eligibility=StudentEnrollment.Eligibility.ELIGIBLE)
        self.fields["student"].queryset = eligible
        self.fields["student"].label_from_instance = lambda e: self.fields["replacement"].label_from_instance(e) + (
            " (Leader)" if e.student_id == batch.leader_id else ""
        )
        self.fields["replacement"].queryset = eligible.exclude(student_id=batch.leader_id)
        self.fields["destination"].queryset = Batch.objects.filter(
            pk__in=[row.pk for row in move_targets(batch)]
        ).select_related("mentor_assignment__faculty__user")


class StudentChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, student):
        return f"{student.roll_number} · {student.user.full_name}"


class StudentRemovalForm(TablerForm):
    student = EnrollmentChoiceField(StudentEnrollment.objects.none())
    cause = forms.ChoiceField(
        label="Reason", choices=[("", "Choose"), *BatchChangeRequest.Cause.choices]
    )
    reason = forms.CharField(label="Details", max_length=300, required=False, help_text="Required for Other.")
    replacement = EnrollmentChoiceField(
        StudentEnrollment.objects.none(),
        label="New Leader",
        required=False,
        help_text="Required if the Leader is removed.",
    )

    def __init__(self, batch, *args, **kwargs):
        super().__init__(*args, **kwargs)
        roster = StudentEnrollment.objects.filter(membership__batch=batch).select_related("student__user")
        self.fields["student"].queryset = roster.exclude(membership__in=members_with_marks([batch]))
        self.fields["student"].label_from_instance = lambda e: self.fields["replacement"].label_from_instance(e) + (
            " (Leader)" if e.student_id == batch.leader_id else ""
        )
        self.fields["replacement"].queryset = roster.filter(
            eligibility=StudentEnrollment.Eligibility.ELIGIBLE
        ).exclude(student_id=batch.leader_id)


class StudentAdditionForm(TablerForm):
    student = StudentChoiceField(Student.objects.none())
    reason = forms.CharField(max_length=300)

    def __init__(self, batch, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["student"].queryset = students_without_batch(batch.offering).select_related("user")


class BatchReassignmentForm(TablerForm):
    mentor = MentorChoiceField(MentorAssignment.objects.none(), label="New Mentor")
    reason = forms.CharField(max_length=300)

    def __init__(self, batch, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["mentor"].queryset = reassignment_candidates(batch).select_related("faculty__user")
