from django import forms

from apps.academics.forms import TablerForm

from .changes import move_targets, reassignment_candidates
from .models import Batch, MentorAssignment, StudentEnrollment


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
    destination = BatchChoiceField(Batch.objects.none(), label="Destination Batch")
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
        self.fields["replacement"].queryset = eligible.exclude(student_id=batch.leader_id)
        self.fields["destination"].queryset = Batch.objects.filter(
            pk__in=[row.pk for row in move_targets(batch)]
        ).select_related("mentor_assignment__faculty__user")


class BatchReassignmentForm(TablerForm):
    mentor = MentorChoiceField(MentorAssignment.objects.none(), label="Incoming Mentor")
    reason = forms.CharField(max_length=300)

    def __init__(self, batch, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["mentor"].queryset = reassignment_candidates(batch).select_related("faculty__user")
