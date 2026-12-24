from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = "apps.accounts"
    verbose_name = "Accounts"

    def ready(self):
        from django.contrib.auth.signals import user_login_failed

        from apps.academics import services as academics

        from . import policies, refusals, services  # noqa: F401  (registers account permissions)

        user_login_failed.connect(refusals.note, dispatch_uid="accounts.refusals")

        if services.hod_duties not in academics.faculty_duty_checks:
            academics.faculty_duty_checks.append(services.hod_duties)
