"""Load test: 100 concurrent users browsing the common pages (SRS §52, NFR performance).

    .venv/bin/locust -f loadtest/locustfile.py --host http://127.0.0.1:8770 \
        --headless -u 100 -r 10 -t 2m

Uses the demo users (development data only).
"""

import re

from locust import HttpUser, between, task

PASSWORD = "Demo@2026"
CSRF = re.compile(r'name="csrfmiddlewaretoken" value="([^"]+)"')


class SignedInUser(HttpUser):
    abstract = True
    wait_time = between(1, 5)
    username = ""

    def on_start(self):
        page = self.client.get("/login/", name="/login/")
        token = CSRF.search(page.text).group(1)
        with self.client.post(
            "/login/",
            {"username": self.username, "password": PASSWORD, "csrfmiddlewaretoken": token, "next": "/"},
            name="/login/ [post]",
            catch_response=True,
        ) as response:
            if not response.ok or "/login/" in (response.url or ""):
                response.failure("sign-in failed")


class Student(SignedInUser):
    weight = 8
    username = "22CS041"

    @task(4)
    def dashboard(self):
        self.client.get("/", name="dashboard")

    @task(3)
    def my_project(self):
        self.client.get("/projects/mine/", name="my project")

    @task(1)
    def notifications(self):
        self.client.get("/notifications/", name="notifications")

    @task(1)
    def announcements(self):
        self.client.get("/announcements/", name="announcements")


class Mentor(SignedInUser):
    weight = 1
    username = "EMP1088"

    @task(2)
    def dashboard(self):
        self.client.get("/", name="dashboard")

    @task(3)
    def projects(self):
        self.client.get("/projects/", name="projects")


class Head(SignedInUser):
    weight = 1
    username = "EMP1021"

    @task(2)
    def dashboard(self):
        self.client.get("/", name="dashboard")

    @task(2)
    def projects(self):
        self.client.get("/projects/", name="projects")

    @task(1)
    def announcements(self):
        self.client.get("/announcements/", name="announcements")
