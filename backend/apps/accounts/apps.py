from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = "apps.accounts"
    verbose_name = "Accounts"

    def ready(self):
        from apps.academics import services as academics

        from . import policies, services  # noqa: F401  (registers account permissions)

        if services.hod_duties not in academics.faculty_duty_checks:
            academics.faculty_duty_checks.append(services.hod_duties)
