"""Reports for the Principal and the Chairman: every project in one data grid (BR-347). Its figures are those of the
Project Profile the other roles read (project_services.py)."""

from dataclasses import dataclass
from urllib.parse import urlencode

from django.core.paginator import Paginator
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import roman
from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.dashboard import chairman_projects as listed

from .project_catalogue import REPORTS_BY_SLUG
from .project_services import DASH, NOT_SET, build_report, context_for

ROWS = 50  # to a page
FILTERS = ("semester", "branch", "year", "domain")
ORDER = "-trl"  # until a heading is clicked


@dataclass(frozen=True)
class Column:
    key: str
    name: str
    number: bool = False
    whole: bool = False  # never broken over two lines

    @property
    def look(self):
        return "is-number" if self.number else "is-whole" if self.whole else ""


COLUMNS = (
    Column("title", "Project"),
    Column("branch", "Branch"),
    Column("year", "Year"),
    Column("section", "Section"),
    Column("batch", "Batch", number=True),
    Column("mentor", "Mentor", whole=True),
    Column("trl", "TRL", number=True),
    Column("updated", "TRL updated", whole=True),
    Column("milestones", "Milestones", number=True),
    Column("achievements", "Achievements", number=True),
    Column("rank", "Batch Rank", number=True),
    Column("status", "Status"),
)


@dataclass(frozen=True)
class Cell:
    text: object
    value: object = None  # what it sorts by; None, for what is not known, always comes last


@dataclass(frozen=True)
class Row:
    project: int
    title: str
    cells: dict

    @property
    def beside(self):
        """[(text, its column)] of the row, without its name."""
        return [(self.cells[column.key].text, column) for column in COLUMNS[1:]]


class Grid:
    """The projects with what is chosen in the address."""

    def __init__(self, user, role, params):
        self.chosen = {name: params.get(name) for name in FILTERS if params.get(name)}
        self.q = " ".join(params.get("q", "").replace("\x00", "")[: listed.SEARCHED].split())
        self.ctx = context_for(user, role, "profile", self.chosen)
        for name in ("year", "domain"):  # a made-up choice counts as none
            if name not in self.ctx.filters:
                self.chosen.pop(name, None)
        orders = {sign + column.key for column in COLUMNS for sign in ("", "-")}
        self.sort = params.get("sort", "") if params.get("sort") in orders else ""
        self.rows = self._sorted([row for row in self._all() if self._found(row)])

    def _all(self):
        for batch, cells in zip(self.ctx.batches, build_report(self.ctx).rows, strict=True):
            _, branch, section, mentor, number, _, milestones, achievements, trl, rank, status = cells
            title, year = batch.project.title.strip(), batch.offering.year.year_number
            updated = batch.project.trl_updated_at
            done, _, planned = str(milestones).partition("/")
            yield Row(
                batch.project.pk,
                title,
                {
                    "title": Cell(title or listed.UNTITLED, title.casefold() or None),
                    "branch": Cell(branch, branch),
                    "year": Cell(roman(year), year),
                    "section": Cell(section, batch.offering.section.code),
                    "batch": Cell(number, number),
                    "mentor": Cell("") if mentor == DASH else Cell(mentor, mentor.casefold()),
                    "trl": Cell(trl, trl),
                    "updated": Cell(f"{timezone.localtime(updated):%d %b %Y}" if updated else "", updated),
                    "milestones": Cell(milestones, int(done) if planned else None),
                    "achievements": Cell(achievements, achievements),
                    "rank": Cell(rank, rank if isinstance(rank, int) else None),
                    "status": Cell(status, status),
                },
            )

    def _found(self, row):
        text = f"{row.title} {row.cells['mentor'].text}".casefold()
        return all(word in text for word in self.q.casefold().split())

    def _sorted(self, rows):
        """By one column; rows that are equal in it stand by title."""

        def by(rows, key, *, down=False):
            known = [row for row in rows if row.cells[key].value is not None]
            unknown = [row for row in rows if row.cells[key].value is None]
            return sorted(known, key=lambda row: row.cells[key].value, reverse=down) + unknown

        order = self.sort or ORDER
        return by(by(rows, "title"), order.removeprefix("-"), down=order.startswith("-"))

    # ---------------------------------------------------------------- the page

    def query(self, **changes):
        now = {**self.chosen, "q": self.q, "sort": self.sort} | changes
        return urlencode({name: value for name, value in now.items() if value})

    def url(self, **changes):
        address, query = reverse("reports:project_reports"), self.query(**changes)
        return f"{address}?{query}" if query else address

    def project_query(self):
        """What a project's address says about the grid it was opened from."""
        return "&".join(filter(None, ("list=reports", self.query())))

    def headings(self):
        order = self.sort or ORDER
        for column in COLUMNS:
            down = order == f"-{column.key}"
            current = down or order == column.key
            # Numbers open with the highest, words with A; a second click turns the order round.
            turned = f"-{column.key}" if (not down if current else column.number) else column.key
            yield {
                "name": column.name,
                "look": column.look,
                "url": self.url(sort=turned),
                "sorted": ("descending" if down else "ascending") if current else "",
            }

    def selects(self):
        ctx = self.ctx
        rows = [
            ("branch", "Branch", "All branches", [(str(b.pk), f"{b.code} · {b.name}") for b in ctx.branches]),
            ("year", "Year", "All years", [(str(y.pk), y.display_name) for y in ctx.year_levels]),
            ("domain", "Field", "All fields", [*((str(d.pk), d.name) for d in ctx.domains), ("none", NOT_SET)]),
        ]
        if len(ctx.semesters) > 1:
            now, *earlier = sorted(ctx.semesters, key=lambda s: (s.is_closed, -s.semester_no))
            rows.insert(0, ("semester", "Semester", now.label, [(str(s.pk), s.label) for s in earlier]))
        return [
            {"name": name, "label": label, "none": none, "options": options, "chosen": self.chosen.get(name, "")}
            for name, label, none, options in rows
        ]


def report_view(request, slug):
    """Every address of the ten reports this grid replaces opens it."""
    if slug not in REPORTS_BY_SLUG:
        raise ActionNotAllowed("That report does not exist.")
    role = roles.current_role(request)
    grid = Grid(request.user, role, request.GET)
    page = Paginator(grid.rows, ROWS).get_page(request.GET.get("page"))
    pages = listed.PRINCIPALS if role == roles.PRINCIPAL else listed.CHAIRMANS
    query = grid.project_query()
    return render(
        request,
        "reports/leader_report.html",
        {
            "grid": grid,
            "semester": grid.ctx.semester,
            "rows": [
                {"name": row.cells["title"].text, "url": pages.project_url(row.project, query), "cells": row.beside}
                for row in page
            ],
            "page": page,
            "previous_url": grid.url(page=listed.page_number(page.number - 1)) if page.has_previous() else "",
            "next_url": grid.url(page=page.number + 1) if page.has_next() else "",
            "all_url": reverse("reports:project_reports"),
        },
    )


def opened_from(user, params):
    """The grid a project was opened from, or None."""
    role = next((code for code in roles.LEADERS if user.has_role(code)), None)
    return Grid(user, role, params) if role and params.get("list") == "reports" else None
