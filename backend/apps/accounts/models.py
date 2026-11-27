"""Users and roles (Logical Schema §3–5)."""

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models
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
        if roles.head_conflict(self.role_codes() | {code}):
            from apps.core.permissions import ActionNotAllowed

            raise ActionNotAllowed(roles.HEAD_CONFLICT)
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

    def __str__(self):
        return f"{self.user} — {self.role}"
