"""Users and roles (Logical Schema §3–5)."""

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.db.models.signals import m2m_changed
from django.dispatch import receiver
from django.utils import timezone

from apps.core import roles


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, login_id, full_name, password=None, **extra):
        if not login_id:
            raise ValueError("login_id is required")
        user = self.model(login_id=login_id.strip(), full_name=full_name.strip(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, login_id, full_name, password=None, **extra):
        extra.update(is_staff=True, is_superuser=True, must_change_password=False)
        user = self.create_user(login_id, full_name, password, **extra)
        user.grant_role(roles.ADMIN)
        return user


class User(AbstractBaseUser, PermissionsMixin):
    """A person who signs in: Roll Number for students, Employee ID for faculty/Admin (BR-25, BR-26)."""

    login_id = models.CharField(max_length=100, unique=True)
    full_name = models.CharField(max_length=200, db_index=True)
    email = models.EmailField(max_length=200, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    is_active = models.BooleanField("account active", default=True)  # deactivate, never delete (BR-33)
    must_change_password = models.BooleanField(default=True)  # BR-28
    is_staff = models.BooleanField(default=False, help_text="Can open the Django admin site.")
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    roles = models.ManyToManyField("Role", through="UserRole", related_name="users", blank=True)

    objects = UserManager()

    USERNAME_FIELD = "login_id"
    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        ordering = ["full_name"]

    def __str__(self):
        return f"{self.full_name} ({self.login_id})"

    def get_full_name(self):
        return self.full_name

    def get_short_name(self):
        return self.full_name

    def role_codes(self):
        """Set of role codes held, cached per instance."""
        if not hasattr(self, "_role_codes"):
            if not self.pk:
                self._role_codes = set()
            elif "roles" in getattr(self, "_prefetched_objects_cache", {}):
                self._role_codes = {role.code for role in self.roles.all()}
            else:
                self._role_codes = set(self.roles.values_list("code", flat=True))
        return self._role_codes

    def has_role(self, code):
        return code in self.role_codes()

    def grant_role(self, code):
        reason = roles.role_conflict(self.role_codes() | {code})
        if reason:
            from apps.core.permissions import ActionNotAllowed

            raise ActionNotAllowed(reason)
        role = Role.objects.get(code=code)
        UserRole.objects.get_or_create(user=self, role=role)
        self.__dict__.pop("_role_codes", None)


class Role(models.Model):
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class UserRole(models.Model):
    user = models.ForeignKey(User, on_delete=models.PROTECT)
    role = models.ForeignKey(Role, on_delete=models.PROTECT)
    assigned_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "role"], name="uniq_user_role")]

    def save(self, *args, **kwargs):
        existing = set(
            UserRole.objects.filter(user_id=self.user_id).exclude(pk=self.pk).values_list("role__code", flat=True)
        )
        reason = roles.role_conflict(existing | {self.role.code})
        if reason:
            from apps.core.permissions import ActionNotAllowed

            raise ActionNotAllowed(reason)
        super().save(*args, **kwargs)
        if "user" in self._state.fields_cache:
            self.user.__dict__.pop("_role_codes", None)

    def __str__(self):
        return f"{self.user} — {self.role}"


@receiver(m2m_changed, sender=UserRole)
def _check_user_roles_m2m(sender, instance, action, reverse, pk_set, **kwargs):
    if action != "pre_add" or not pk_set:
        return
    from apps.core.permissions import ActionNotAllowed

    if not reverse:
        adding = set(Role.objects.filter(pk__in=pk_set).values_list("code", flat=True))
        existing = set(UserRole.objects.filter(user=instance).values_list("role__code", flat=True))
        reason = roles.role_conflict(existing | adding)
        if reason:
            raise ActionNotAllowed(reason)
        instance.__dict__.pop("_role_codes", None)
    else:
        by_user: dict[int, set[str]] = {}
        for uid, code in UserRole.objects.filter(user_id__in=pk_set).values_list("user_id", "role__code"):
            by_user.setdefault(uid, set()).add(code)
        for uid in pk_set:
            reason = roles.role_conflict(by_user.get(uid, set()) | {instance.code})
            if reason:
                raise ActionNotAllowed(reason)


class HodAppointment(models.Model):
    """Links one dedicated HoD login to one existing Faculty record (never duplicating Faculty)."""

    user = models.OneToOneField(User, on_delete=models.PROTECT, related_name="hod_appointment")
    faculty = models.OneToOneField("academics.Faculty", on_delete=models.PROTECT, related_name="hod_appointment")
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["faculty__employee_id"]
        verbose_name = "HoD appointment"

    def save(self, *args, **kwargs):
        from apps.core.permissions import ActionNotAllowed

        if self.pk is not None:
            previous = HodAppointment.objects.filter(pk=self.pk).values("user_id", "faculty_id").first()
            if previous and (previous["user_id"] != self.user_id or previous["faculty_id"] != self.faculty_id):
                raise ActionNotAllowed("An HoD login cannot be transferred to another faculty member or user.")
        if self.user_id == self.faculty.user_id:
            raise ActionNotAllowed("An HoD appointment requires a dedicated login separate from the teaching account.")
        if self.user.role_codes() != {roles.HOD}:
            raise ActionNotAllowed("An HoD appointment must use a dedicated Head of Department login.")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.faculty.user.full_name} ({self.user.login_id})"


class HodBranchAssignment(models.Model):
    """Explicit branch ownership for an HoD; each branch has at most one current HoD."""

    appointment = models.ForeignKey(HodAppointment, on_delete=models.PROTECT, related_name="branch_assignments")
    branch = models.ForeignKey("academics.Branch", on_delete=models.PROTECT, related_name="hod_assignments")
    assigned_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    assigned_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["branch__code"]
        verbose_name = "HoD branch assignment"
        constraints = [
            models.UniqueConstraint(fields=["branch"], name="one_hod_per_branch"),
        ]

    def __str__(self):
        return f"{self.branch.code} → {self.appointment.user.login_id}"
