"""Academic master data, students and faculty (Logical Schema §6–11)."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Case, Q, When

ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII", 9: "IX", 10: "X"}

SEMESTERS_PER_YEAR = 2


def roman(n):
    return ROMAN.get(n, str(n)) if n else ""


def term_of(semester_no):
    """Semester within its Year (1 or 2) for a stored course semester (1–8): 7 → 1, 8 → 2."""
    return (semester_no - 1) % SEMESTERS_PER_YEAR + 1 if semester_no else None


TERM_CHOICES = [(n, f"Semester {roman(n)}") for n in range(1, SEMESTERS_PER_YEAR + 1)]


_SECTION_NUMERALS = ["X" * (number // 10) + roman(number % 10) for number in range(1, 40)]
_SECTION_ORDER = {
    code: rank for rank, code in enumerate(_SECTION_NUMERALS + [f"P{numeral}" for numeral in _SECTION_NUMERALS])
}


def prime_numeral(code):
    if code in _SECTION_ORDER and code.startswith("P"):
        return code[1:]
    return ""


def section_sort_key(section):
    code = section if isinstance(section, str) else section.code
    return _SECTION_ORDER.get(code, len(_SECTION_ORDER)), code


def section_order_case(field="code"):
    return Case(
        *(When(**{field: code}, then=rank) for code, rank in _SECTION_ORDER.items()),
        default=len(_SECTION_ORDER),
    )


def section_choices(sections):
    """Section filter options: Roman numerals, then Prime."""
    return sorted({s for s in sections if s is not None}, key=section_sort_key)


def branch_choices(branches):
    """Branch filter options. A Prime offering has no Branch."""
    return sorted({b for b in branches if b is not None}, key=lambda b: b.code)


def offering_sort_key(offering):
    """Year, then each Branch, then Prime; Sections in display order."""
    prime = offering.branch_id is None
    return (
        offering.year.year_number,
        prime,
        "" if prime else offering.branch.code,
        *section_sort_key(offering.section),
    )


class SectionQuerySet(models.QuerySet):
    def in_display_order(self):
        return self.order_by(section_order_case(), "code")


def validate_section_code(value):
    if value not in _SECTION_ORDER:
        raise ValidationError("Use an uppercase Roman numeral (I, II, III) or a Prime section (PI, PII).")


class Department(models.Model):
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=200)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return self.name


class ProjectDomain(models.Model):
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=200)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Branch(models.Model):
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="branches")
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=200)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        verbose_name_plural = "branches"

    def __str__(self):
        return self.code


class YearDefinition(models.Model):
    year_number = models.PositiveSmallIntegerField(unique=True)
    display_name = models.CharField(max_length=30)
    project_required = models.BooleanField(
        default=True,
        help_text="Untick to make the semester project optional for this year.",
    )

    class Meta:
        ordering = ["year_number"]

    def __str__(self):
        return self.display_name

    @property
    def semesters(self):
        """Semester numbers that belong to this Year, e.g. IV Year → (7, 8)."""
        first = (self.year_number - 1) * SEMESTERS_PER_YEAR + 1
        return tuple(range(first, first + SEMESTERS_PER_YEAR))

    def course_semester(self, term):
        """Stored course semester for Semester I or II of this Year: IV Year, 1 → 7."""
        return (self.year_number - 1) * SEMESTERS_PER_YEAR + term


class Section(models.Model):
    code = models.CharField(max_length=20, unique=True, validators=[validate_section_code])
    display_name = models.CharField(max_length=50)
    active = models.BooleanField(default=True)

    objects = SectionQuerySet.as_manager()

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return self.display_name

    @property
    def label(self):
        """Text after the word Section: 'II', or 'Prime I' for code PI."""
        numeral = prime_numeral(self.code)
        return f"Prime {numeral}" if numeral else self.code


class Student(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        DETAINED = "DETAINED", "Detained"
        DISCONTINUED = "DISCONTINUED", "Discontinued"
        PASSED_OUT = "PASSED_OUT", "Passed Out"
        INACTIVE = "INACTIVE", "Inactive"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="student")
    roll_number = models.CharField(max_length=100, unique=True)
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="students")  # fixed (BR-14)
    current_year = models.ForeignKey(YearDefinition, null=True, blank=True, on_delete=models.PROTECT)
    current_semester_no = models.PositiveSmallIntegerField(null=True, blank=True)
    current_section = models.ForeignKey(Section, null=True, blank=True, on_delete=models.PROTECT)
    status = models.CharField(max_length=30, choices=Status.choices, default=Status.ACTIVE)
    # Profile photo: the Admin's photo always wins over one the student added (spec 2026-10-09 §1).
    photo = models.ForeignKey("files.FileRecord", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    photo_source = models.CharField(max_length=10, blank=True, choices=[("ADMIN", "Admin"), ("STUDENT", "Student")])
    photo_updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["roll_number"]
        constraints = [
            models.CheckConstraint(
                condition=Q(current_semester_no__isnull=True) | Q(current_semester_no__gte=1),
                name="student_semester_positive",
            ),
        ]

    def __str__(self):
        return f"{self.roll_number} {self.user.full_name}"

    @property
    def term(self):
        """Semester within the current Year: 1 or 2."""
        return term_of(self.current_semester_no)

    @property
    def next_placement(self):
        """Where promotion moves the student, e.g. 'IV Year · Sem II', or None after the final semester."""
        if self.term is None:
            return None
        if self.term < SEMESTERS_PER_YEAR:
            return f"{self.current_year} · Sem {roman(self.term + 1)}"
        following = YearDefinition.objects.filter(year_number=self.current_year.year_number + 1).first()
        return f"{following} · Sem I" if following else None

    @property
    def placement(self):
        """e.g. 'IV Year · Sem I · CSE · Section II'."""
        if not self.current_year:
            return "—"
        return (
            f"{self.current_year} · Sem {roman(self.term)} · "
            f"{self.branch.code} · Section {self.current_section.label if self.current_section else '—'}"
        )


class Faculty(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        INACTIVE = "INACTIVE", "Inactive"
        RETIRED = "RETIRED", "Retired"
        LEFT_INSTITUTION = "LEFT_INSTITUTION", "Left Institution"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="faculty")
    employee_id = models.CharField(max_length=100, unique=True)
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="faculty")
    status = models.CharField(max_length=30, choices=Status.choices, default=Status.ACTIVE)

    class Meta:
        ordering = ["employee_id"]
        verbose_name_plural = "faculty"

    def __str__(self):
        return f"{self.employee_id} {self.user.full_name}"
