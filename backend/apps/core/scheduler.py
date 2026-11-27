"""Time-based jobs run by `manage.py apms_tick` every 30 minutes (Architecture §29).

Each module registers its own jobs in AppConfig.ready():
    scheduler.register("Challenge reminders", services.send_due_reminders)
A job is fn(now=None) -> number of things it did.
"""

jobs = {}


def register(label, job):
    jobs[label] = job


def run(now=None):
    return {label: job(now) for label, job in jobs.items()}
