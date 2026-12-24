"""Time-based jobs run by `manage.py apms_tick` every 30 minutes (Architecture §29).

Each module registers its own jobs in AppConfig.ready():
    scheduler.register("Challenge reminders", services.send_due_reminders)
A job is fn(now=None) -> number of things it did.
"""

import datetime

from .backup import backup_root

jobs = {}


def register(label, job):
    jobs[label] = job


def run(now=None):
    results = {label: job(now) for label, job in jobs.items()}
    marker = _marker()
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.touch()
    return results


def _marker():
    return backup_root() / "jobs-last-run"


def last_run():
    """When every job last ran to the end, or None; Admin's dashboard shows when they stop."""
    try:
        return datetime.datetime.fromtimestamp(_marker().stat().st_mtime, tz=datetime.UTC)
    except FileNotFoundError:
        return None
