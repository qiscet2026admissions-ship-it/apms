"""The whole-rubric form: every section and its criteria on one form with one Save.

Each section is a block with prefix s<i> (SectionForm) and s<i>-cr (criteria formset); "sections-TOTAL"
counts the blocks, and blocks added on the page use the template block with prefix s__sec__.
"""

from . import services
from .forms import CriterionFormSet, FilledCriterionFormSet, SectionForm, kept

MAX_SECTIONS = 50
TEMPLATE = "__sec__"


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _block(index, section, data=None):
    prefix = f"s{index}"
    if data is not None:
        return {
            "index": index,
            "section": section,
            "form": SectionForm(data, prefix=prefix),
            "criteria": CriterionFormSet(data, prefix=f"{prefix}-cr"),
            "removed": data.get(f"{prefix}-DELETE") == "on",
        }
    if section is None:
        initial = {"kind": "GROUP", "weight_pct": 0}
        criteria = CriterionFormSet(prefix=f"{prefix}-cr")
    else:
        initial = {
            "code": section.code,
            "name": section.name,
            "kind": section.kind,
            "weight_pct": services.plain(section.weight_pct),
        }
        rows = [{"name": c.name, "max_marks": c.max_marks} for c in section.criteria.all()]
        criteria = (FilledCriterionFormSet if rows else CriterionFormSet)(prefix=f"{prefix}-cr", initial=rows)
    return {
        "index": index,
        "section": section,
        "form": SectionForm(prefix=prefix, initial=initial),
        "criteria": criteria,
        "removed": False,
    }


def blocks_for(rubric, data=None):
    """The blocks for a rubric: its sections as saved, or as posted when `data` is given."""
    if data is None:
        return [_block(i, s) for i, s in enumerate(rubric.sections.prefetch_related("criteria"))]
    existing = {s.pk: s for s in rubric.sections.all()}
    count = min(max(_int(data.get("sections-TOTAL")) or 0, 0), MAX_SECTIONS)
    return [_block(i, existing.get(_int(data.get(f"s{i}-id"))), data) for i in range(count)]


def empty_block():
    """The block "Add section" copies on the page."""
    return _block(TEMPLATE, None)


def cleaned(blocks):
    """(sections for services.save_rubric, every kept block valid?) Removed blocks are left out."""
    sections, valid = [], True
    for b in blocks:
        if b["removed"]:
            continue
        if b["form"].is_valid() and b["criteria"].is_valid():
            rows = [(c["name"], c["max_marks"]) for c in kept(b["criteria"])]
            sections.append({"section": b["section"], "criteria": rows, **b["form"].cleaned_data})
        else:
            valid = False
    return sections, valid
