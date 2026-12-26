"""Projects, for the Chairman and the Principal: every project of a semester as a list to search (BR-346). One
project's page is in chairman_project.py."""

from collections import defaultdict
from dataclasses import dataclass
from urllib.parse import urlencode

from django.core.paginator import Paginator
from django.db.models import BooleanField, Count, ExpressionWrapper, F, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce, Greatest, Lower
from django.urls import reverse

from apps.academics.models import Branch, ProjectDomain, YearDefinition
from apps.achievements.models import Achievement
from apps.batches import hod_scope
from apps.batches.models import Batch, BatchMember
from apps.core import roles
from apps.projects.models import MilestoneProgress, Project
from apps.saved.models import Shortlist, ShortlistEntry

UNTITLED = "Untitled project"
ROWS = 15  # to a page
WON_IN_A_ROW = 3
SEARCHED = 100  # characters of a search that are read


# ------------------------------------------------------------------ where the pages are


@dataclass(frozen=True)
class Pages:
    """The names of the addresses at which a role finds the list, a project and, if it may open one, a Section."""

    listed: str
    project: str
    section: str = ""

    def listed_url(self, query=""):
        return _with_query(reverse(self.listed), query)

    def project_url(self, pk, query=""):
        return _with_query(reverse(self.project, args=[pk]), query)

    def section_url(self, batch):
        """The Batch's Section, with this Batch open."""
        if not self.section:
            return ""
        return f"{reverse(self.section, args=[batch.offering_id])}?batch={batch.pk}#batch-{batch.pk}"


CHAIRMANS = Pages("dashboard:chairman_projects", "dashboard:chairman_project")
PRINCIPALS = Pages("projects:list", "projects:detail", "dashboard:hod_section")


def _with_query(url, query):
    return f"{url}?{query}" if query else url


# ------------------------------------------------------------------ what the pages count


@dataclass(frozen=True)
class Stage:
    key: str
    name: str
    plural: str
    lowest: int  # TRL
    highest: int


STAGES = (
    Stage("idea", "Idea", "Ideas", 1, 3),
    Stage("prototype", "Prototype", "Prototypes", 4, 7),
    Stage("finished", "Finished product", "Finished products", 8, 9),
)


def stage_of(trl):
    return next(stage for stage in STAGES if trl <= stage.highest)


def of_semester(semester):
    return Project.objects.filter(batch__offering__semester=semester)


def section_of(offering):
    return offering.section.label if offering.branch_id is None else f"Section {offering.section.label}"


def place_of(batch):
    """ "Section A · Batch 4", or "Prime · Batch 4": how the college tells the Batches of a Year apart."""
    return f"{section_of(batch.offering)} · Batch {batch.number}"


def earned(year):
    """The academic year's verified patents and papers, and the competitions won or runner-up."""
    kinds, results = Achievement.Kind, Achievement.Result
    prize = Q(kind=kinds.COMPETITION, result__in=(results.WINNER, results.RUNNER_UP))
    return Achievement.objects.filter(
        prize | Q(kind__in=(kinds.PATENT, kinds.PAPER)), academic_year=year, status=Achievement.Status.VERIFIED
    ).order_by("-achieved_on", "-pk")


def earned_as(achievement):
    """ "Winner, National", "Patent published", "Paper, Scopus"; nothing for what is none of the three."""
    a = achievement
    if a.kind == a.Kind.OTHER:
        return ""
    if a.kind == a.Kind.COMPETITION:
        return ", ".join(filter(None, (a.get_result_display(), a.get_level_display()))) or a.get_kind_display()
    if a.kind == a.Kind.PATENT:
        return f"Patent {a.get_patent_status_display().lower()}".strip()
    known = a.indexing and a.indexing not in (a.Indexing.OTHER, a.Indexing.NONE)
    return f"Paper, {a.get_indexing_display()}" if known else "Paper"


def branches_of(batches):
    """{Batch id: its branches by code}. A Prime Batch has every branch its students are from."""
    ids = defaultdict(set)
    for batch, branch in batches.order_by().values_list("pk", "offering__branch"):
        if branch is not None:
            ids[batch].add(branch)
    shared = batches.filter(offering__branch=None).order_by()
    for batch, branch in BatchMember.objects.filter(batch__in=shared).values_list(
        "batch", "enrollment__student__branch"
    ):
        ids[batch].add(branch)
    branches = {b.pk: b for b in Branch.objects.all()}
    return {batch: sorted((branches[pk] for pk in found), key=lambda b: b.code) for batch, found in ids.items()}


def codes(branches):
    return ", ".join(b.code for b in branches)


def fields_of(projects):
    """The fields these projects chose, by name, with Other last: it says least."""
    found = ProjectDomain.objects.filter(pk__in=projects.order_by().values("domain"))
    return sorted(found, key=lambda d: (d.code == "OTHER", d.name.lower()))


def for_visitors(semester):
    """ShortlistEntry of the lists the Head shares with the Chairman by name: the semester's projects, the latest
    chosen first."""
    return (
        ShortlistEntry.objects.filter(
            shortlist__sharing=Shortlist.Sharing.PEOPLE,
            shortlist__people__user__roles__code=roles.CHAIRMAN,
            shortlist__owner__roles__code=roles.HEAD,
            project__batch__offering__semester=semester,
        )
        .select_related("project")
        .order_by("-added_at", "-pk")
    )


def to_show(semester):
    """[ShortlistEntry]: each project for visitors once."""
    once = {}
    for entry in for_visitors(semester):
        once.setdefault(entry.project_id, entry)
    return list(once.values())


# ------------------------------------------------------------------ the list


EARNED, UNNAMED = "earned", "untitled"  # the last tabs; the others are stages
TABS = [
    ("", "All"),
    *((stage.key, stage.plural) for stage in STAGES),
    (EARNED, "Achievements"),
    (UNNAMED, "Without a title"),
]
ORDERS = {
    "": ("Most advanced", ("-current_trl", "-approved", Lower("title"), "pk")),
    "moved": ("Latest progress", (F("moved_at").desc(nulls_last=True), Lower("title"), "pk")),
    "title": ("Title", (Lower("title"), "pk")),
}


def in_order(projects, order=""):
    """The projects in one of ORDERS, those without a title last."""
    approved = MilestoneProgress.objects.filter(
        project=OuterRef("pk"), definition__active=True, status=MilestoneProgress.Status.APPROVED
    ).order_by()
    last = Subquery(approved.order_by("-approved_at").values("approved_at")[:1])
    return projects.annotate(
        unnamed=ExpressionWrapper(Q(title=""), output_field=BooleanField()),
        approved=Coalesce(Subquery(approved.values("project").annotate(n=Count("pk")).values("n")), 0),
        moved_at=Greatest(Coalesce(last, "completed_at"), Coalesce("completed_at", last)),
    ).order_by("unnamed", *ORDERS[order][1])


class Choices:
    """What is chosen on the Projects page, read from its address. A made-up choice counts as none."""

    def __init__(self, semester, params, pages):
        self.pages = pages
        self.semester, self.semesters = semester, hod_scope.open_semesters()
        self.branches = branches_of(Batch.objects.filter(offering__semester=semester))
        with_batches = {"sectionoffering__semester": semester, "sectionoffering__batches__isnull": False}
        self.offered = {
            "branch": sorted({b for found in self.branches.values() for b in found}, key=lambda b: b.code),
            "year": list(YearDefinition.objects.filter(**with_batches).distinct()),
            "field": fields_of(of_semester(semester)),
        }
        self.picked = {
            name: next((o for o in offered if str(o.pk) == params.get(name)), None)
            for name, offered in self.offered.items()
        }
        stage, order = params.get("stage", ""), params.get("order", "")
        current = not self.semesters or semester == self.semesters[0]
        self.values = {
            "semester": "" if current else semester.pk,
            "q": " ".join(params.get("q", "").replace("\x00", "")[:SEARCHED].split()),
            **{name: picked.pk if picked else "" for name, picked in self.picked.items()},
            "stage": stage if stage in dict(TABS) else "",
            "order": order if order in ORDERS else "",
        }

    def matching(self):
        """The semester's projects that fit the search, the branch, the Year and the field, whatever their stage."""
        projects = of_semester(self.semester)
        for word in self.values["q"].split():
            fits = Q()
            for name in ("title", "description", "abstract", "objectives"):
                fits |= Q(**{f"{name}__icontains": word})
            projects = projects.filter(fits)
        if branch := self.picked["branch"]:
            projects = projects.filter(batch__in=[pk for pk, found in self.branches.items() if branch in found])
        if year := self.picked["year"]:
            projects = projects.filter(batch__offering__year=year)
        if field := self.picked["field"]:
            projects = projects.filter(domain=field)
        return projects

    def in_tab(self, key):
        if key == UNNAMED:
            return Q(title="")
        if key == EARNED:
            return Q(pk__in=earned(self.semester.academic_year).exclude(project=None).order_by().values("project"))
        stage = next((s for s in STAGES if s.key == key), None)
        return Q(current_trl__range=(stage.lowest, stage.highest)) if stage else Q()

    def projects(self):
        """The projects of the list, in its order."""
        return in_order(self.matching().filter(self.in_tab(self.values["stage"])), self.values["order"])

    def query(self, **changes):
        return urlencode({key: value for key, value in (self.values | changes).items() if value})

    def url(self, **changes):
        return self.pages.listed_url(self.query(**changes))


def semester_in(params):
    """The semester chosen in the address, or the current one. None before any has started."""
    semesters = hod_scope.open_semesters()
    return next((s for s in semesters if str(s.pk) == params.get("semester")), next(iter(semesters), None))


def projects_page(semester, params, pages=CHAIRMANS):
    choices = Choices(semester, params, pages)
    listed = choices.projects().select_related("domain", "batch__offering__year", "batch__offering__section")
    page = Paginator(listed, ROWS).get_page(params.get("page"))
    counts = choices.matching().aggregate(**{f"n_{key}": Count("pk", filter=choices.in_tab(key)) for key, _ in TABS})
    won = defaultdict(list)
    for a in earned(semester.academic_year).filter(project__in=[p.pk for p in page]):
        won[a.project_id].append(earned_as(a))
    return {
        "semester": semester,
        "chosen": choices.values,
        "filtered": bool(choices.query(order="", semester="")),
        "all_url": choices.url(**dict.fromkeys(("q", "branch", "year", "field", "stage", "order"), "")),
        "selects": _selects(choices),
        "tabs": [
            {
                "name": name,
                "n": counts[f"n_{key}"],
                "url": choices.url(stage=key),
                "current": key == choices.values["stage"],
            }
            for key, name in TABS
            if key != UNNAMED or counts[f"n_{key}"] or key == choices.values["stage"]
        ],
        "rows": [
            {
                "title": p.title or UNTITLED,
                "batch": "" if p.title else place_of(p.batch),
                "url": pages.project_url(p.pk, choices.query()),
                "stage": stage_of(p.current_trl),
                "field": p.domain.name if p.domain else "",
                "branches": codes(choices.branches.get(p.batch_id, [])),
                "year": str(p.batch.offering.year),
                "milestones": p.approved,
                "earned": won[p.pk][:WON_IN_A_ROW],
                "more_earned": len(won[p.pk][WON_IN_A_ROW:]),
            }
            for p in page
        ],
        "all_milestones": semester.milestones.filter(active=True).count(),
        "page": page,
        "previous_url": choices.url(page=page_number(page.number - 1)) if page.has_previous() else "",
        "next_url": choices.url(page=page.number + 1) if page.has_next() else "",
    }


def page_number(number):
    return number if number > 1 else ""  # the first page has the plain address


def _selects(choices):
    offered = choices.offered
    rows = [
        ("branch", "Branch", "All branches", [(b.pk, f"{b.code} · {b.name}") for b in offered["branch"]]),
        ("year", "Year", "All years", [(y.pk, str(y)) for y in offered["year"]]),
        ("field", "Field", "All fields", [(f.pk, f.name) for f in offered["field"]]),
        ("order", "Order", ORDERS[""][0], [(key, words) for key, (words, _) in ORDERS.items() if key]),
    ]
    if len(choices.semesters) > 1:
        now, *earlier = choices.semesters
        rows.insert(0, ("semester", "Semester", now.label, [(s.pk, s.label) for s in earlier]))
    return [
        {"name": name, "label": label, "none": none, "options": options, "chosen": choices.values[name]}
        for name, label, none, options in rows
    ]
