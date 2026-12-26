"""The Principal's first page: where Batches need attention, then the results of every branch (BR-345).

A row opens the branch as its HoD sees it, so its red number is the one on that page: a Prime Batch counts in each
branch it has students from, and once in the college's number.
"""

from collections import Counter
from dataclasses import dataclass

from django.db.models import Q

from apps.academics.models import Branch
from apps.accounts.models import User
from apps.batches import hod_scope
from apps.batches.models import SectionOffering

from . import hod, hod_results


@dataclass
class BranchRow:
    branch: Branch
    hod: User | None
    batches: int
    attention: int

    @property
    def share(self):
        return hod_results.share(self.attention, self.batches)


def context(request):
    params = {"semester": request.GET.get("semester")}
    scope = hod_scope.resolve_hod_scope(request.user, params, require_access=False)
    ctx = {"hod_scope": scope, "qs": ""}
    if not scope.access_allowed or scope.semester is None:
        return ctx
    rows = hod.batches(scope)
    sections = SectionOffering.objects.filter(semester=scope.semester).filter(
        Q(branch__in=scope.selected_branch_ids) | Q(branch__isnull=True)
    )
    figures, types = hod_results.by_branch(scope, rows)
    return ctx | {
        "qs": scope.querystring(),
        "sections": sections.count(),
        "batches": len(rows),
        "attention": sum(r.needs_attention for r in rows),
        "branches": _branches(scope, rows, sections),
        "figures": figures,
        "columns": next((figure.cells for figure in figures if figure.cells), []),
        "types": types,
    }


def _branches(scope, rows, sections):
    """A row for each branch with a Section or a Batch: the most Batches needing attention first, and of two with as
    many, the one with fewer Batches."""
    batches = Counter(b.pk for r in rows for b in r.participation.branches)
    attention = Counter(b.pk for r in rows if r.needs_attention for b in r.participation.branches)
    at_work = set(sections.values_list("branch", flat=True)) | set(batches)
    hods = hod.of_branches(scope.selected_branches)
    found = [
        BranchRow(b, hods.get(b.pk), batches[b.pk], attention[b.pk]) for b in scope.selected_branches if b.pk in at_work
    ]
    return sorted(found, key=lambda row: (-row.attention, row.batches, row.branch.code))
