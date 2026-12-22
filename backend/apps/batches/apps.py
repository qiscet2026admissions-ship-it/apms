from django.apps import AppConfig


class BatchesConfig(AppConfig):
    name = "apps.batches"
    verbose_name = "Mentors and Batches"

    def ready(self):
        from apps.academics import services as academics
        from apps.years import services as years

        from apps.core import scheduler

        from . import policies  # noqa: F401  (registers permissions)
        from .services import carry_mentors_forward, mentor_duties, send_scheduled_formation_reminders

        academics.faculty_duty_checks.append(mentor_duties)
        years.semester_two_starters.append(carry_mentors_forward)
        scheduler.register("Formation reminders", send_scheduled_formation_reminders)
