"""Gunicorn settings for the college server (Architecture §39–41)."""

import multiprocessing
import os

bind = os.environ.get("APMS_BIND", "unix:/run/apms/gunicorn.sock")
workers = int(os.environ.get("APMS_WORKERS", multiprocessing.cpu_count() * 2 + 1))
threads = 2
timeout = 120  # exports and backups can take a while
graceful_timeout = 30
max_requests = 5000  # recycle workers now and then to keep memory steady
max_requests_jitter = 1000  # so workers do not all restart at once
accesslog = "-"  # systemd journal
errorlog = "-"
forwarded_allow_ips = "127.0.0.1"
