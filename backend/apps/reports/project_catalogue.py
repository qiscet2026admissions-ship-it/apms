"""The ten project reports and which active role may open each one."""

from dataclasses import dataclass

from apps.core import roles
from apps.core.permissions import ActionNotAllowed


@dataclass(frozen=True)
class ReportDef:
    slug: str
    title: str
    short_title: str
    group: str  # "common" | "performance" | "analysis"
    description: str
    analytics_only: bool = False


GROUP_LABELS = {
    "common": "Common reports",
    "performance": "Performance",
    "analysis": "Analysis",
}

REPORTS = (
    ReportDef(
        slug="profile",
        title="Project Profile",
        short_title="Profile",
        group="common",
        description="Compact row per project with milestones, verified achievements, TRL, overall Batch Rank and status.",
    ),
    ReportDef(
        slug="trl",
        title="Technology Readiness",
        short_title="Readiness",
        group="common",
        description="Projects grouped by current technology readiness level (TRL 1–9) with group counts.",
    ),
    ReportDef(
        slug="achievements",
        title="Achievements",
        short_title="Achievements",
        group="common",
        description="Distinct verified project achievement counts across Papers, Patents, Competitions and Other.",
    ),
    ReportDef(
        slug="branch",
        title="Branch-wise Performance",
        short_title="By Branch",
        group="performance",
        description="Twelve performance measures grouped by participating Branch (Prime projects counted per branch).",
        analytics_only=True,
    ),
    ReportDef(
        slug="year",
        title="Year-wise Performance",
        short_title="By Year",
        group="performance",
        description="Twelve performance measures grouped by Year of Study.",
        analytics_only=True,
    ),
    ReportDef(
        slug="section",
        title="Section-wise Performance",
        short_title="By Section",
        group="performance",
        description="Twelve performance measures grouped by Section (distinguished by Year and Branch).",
        analytics_only=True,
    ),
    ReportDef(
        slug="mentor",
        title="Mentor-wise Performance",
        short_title="By Mentor",
        group="performance",
        description="Twelve performance measures grouped by Mentor identity.",
        analytics_only=True,
    ),
    ReportDef(
        slug="domain",
        title="Domain-wise Analysis",
        short_title="By Domain",
        group="analysis",
        description="Projects, share, completed count, average TRL and verified achievements by Domain.",
        analytics_only=True,
    ),
    ReportDef(
        slug="technology",
        title="Technology-wise Analysis",
        short_title="By Technology",
        group="analysis",
        description="Projects, share, completed count, average TRL and verified achievements by Technology.",
        analytics_only=True,
    ),
    ReportDef(
        slug="project-type",
        title="Project Type Analysis",
        short_title="By Project Type",
        group="analysis",
        description="Projects, share, completed count, average TRL and verified achievements by Project Type.",
        analytics_only=True,
    ),
)

REPORTS_BY_SLUG = {r.slug: r for r in REPORTS}
ANALYTICS_ROLES = frozenset({roles.ADMIN, roles.HEAD, roles.HOD, roles.PRINCIPAL})
COMMON_ROLES = ANALYTICS_ROLES | {roles.MENTOR, roles.REVIEWER, roles.CHAIRMAN}


def available_reports(role: str | None) -> tuple[ReportDef, ...]:
    """Reports visible to the active role: 3 for Mentor/Reviewer, 10 for Head/Admin/HoD/Principal, 0 otherwise."""
    if role in ANALYTICS_ROLES:
        return REPORTS
    if role in COMMON_ROLES:
        return tuple(r for r in REPORTS if not r.analytics_only)
    return ()


def grouped_reports(role: str | None) -> list[tuple[str, str, list[ReportDef]]]:
    allowed = available_reports(role)
    groups = []
    for key in ("common", "performance", "analysis"):
        items = [r for r in allowed if r.group == key]
        if items:
            groups.append((key, GROUP_LABELS[key], items))
    return groups


def get_report_for_role(role: str | None, slug: str) -> ReportDef:
    report = REPORTS_BY_SLUG.get(slug)
    if report is None:
        raise ActionNotAllowed("That report does not exist.")
    if role not in COMMON_ROLES:
        raise ActionNotAllowed("Your role does not allow access to Project Reports.")
    if report.analytics_only and role not in ANALYTICS_ROLES:
        raise ActionNotAllowed("This report is available only to Head of Projects, Admin and Heads of Department.")
    return report
