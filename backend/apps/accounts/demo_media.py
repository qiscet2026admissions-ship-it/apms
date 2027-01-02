"""Readable files for the development demo: milestone checklists, handed-in files, and portraits.

The portraits live next to this module as <roll number>.jpg. A student with no matching file is left unchanged.
"""

import io
import zipfile
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile

PHOTO_DIR = Path(__file__).resolve().parent / "demo_photos"
FILE_DIR = PHOTO_DIR.with_name("demo_files")

# Milestone name -> checklist rows: (item name, instructions), plus "URL" for an item handed in as a link.
# Other milestones stay without a checklist.
CHECKLISTS = {
    "Problem Selection": [
        (
            "Problem statement",
            "Who has the problem, what happens today, and how the batch will know the project worked.",
        ),
    ],
    "Literature Survey / Existing-System Study": [
        (
            "Literature survey",
            "Three sources, what each one did, and what the batch is taking from it.",
        ),
    ],
    "Proposed Methodology / System Design": [
        (
            "System design",
            "The parts of the system and how data moves between them.",
        ),
    ],
    "Proof of Concept / Initial Implementation": [
        (
            "Prototype walkthrough",
            "What runs end to end today, and the evidence that it does.",
        ),
    ],
    "Full Implementation / Prototype Development": [
        (
            "Implementation report",
            "Each module, its state, and the issues still open.",
        ),
    ],
    "Testing and Validation": [
        (
            "Test report",
            "What the batch tested, the result, and what is still unverified.",
        ),
        (
            "Demo video",
            "A YouTube link to a short recording of the system working.",
            "URL",
        ),
        (
            "Source code",
            "The link to the repository, with a README that says how to run it.",
            "URL",
        ),
    ],
}
# Every Batch's demo video: a real YouTube video that allows embedding (the sample in YouTube's own player
# documentation), so the Mentor's review shows the player. It stands in for a recording of the project.
DEMO_VIDEO = "https://www.youtube.com/watch?v=M7lc1UVf-VE"


def ensure_checklists(actor, semester):
    """Add the demo checklist to milestones that do not have one yet."""
    from apps.projects import deliverables
    from apps.projects.models import MilestoneProgress

    made = 0
    for milestone in semester.milestones.all():
        rows = CHECKLISTS.get(milestone.name)
        if not rows or milestone.requirements.exists():
            continue
        # An already approved milestone has no place to hang a new file, so leave it.
        if MilestoneProgress.objects.filter(definition=milestone, status=MilestoneProgress.Status.APPROVED).exists():
            continue
        deliverables.save_requirements(
            actor,
            milestone,
            [
                {
                    "name": name,
                    "kind": kind[0] if kind else "FILE",
                    "formats": "" if kind else "pdf",
                    "max_bytes": None,
                    "required": True,
                    "instructions": instructions,
                }
                for name, instructions, *kind in rows
            ],
            max_bytes=semester.deliverable_max_bytes,
            warn_bytes=semester.storage_warn_bytes,
        )
        made += 1
    return made


def attach_photo(student):
    """Store the Admin portrait for this roll number when one is shipped and the student has none."""
    if student.photo_id:
        return False
    path = PHOTO_DIR / f"{student.roll_number}.jpg"
    if not path.is_file():
        return False
    from apps.academics.photos import ADMIN, set_photo
    from apps.accounts.models import User

    admin = User.objects.filter(login_id="EMP0001").first()
    if admin is None:
        return False
    set_photo(admin, student, SimpleUploadedFile(path.name, path.read_bytes(), content_type="image/jpeg"), ADMIN)
    return True


def handed_in(project, requirement):
    """What a batch hands in for a checklist item, as save_item's arguments: a link for a link item, else a file."""
    if requirement.kind == "URL":
        return {"url": link(project, requirement.name)}
    return {"upload": uploaded(project, requirement.name)}


def link(project, label):
    """The link a batch would hand in: the demo video, or else its repository."""
    if "video" in label.lower():
        return DEMO_VIDEO
    title = (getattr(project, "title", None) or "Untitled project").strip()
    return getattr(project, "repository_url", "") or f"https://git.example.edu/{_slug(title)}"


def uploaded(project, label, review=None):
    """A file a batch would actually hand in for this checklist or review slot.

    The four walkthrough projects get multi-page documents with figures from their dossier; any other project
    gets a plain one-page note.
    """
    from .demo_projects import document, for_project, source_zip

    title = (getattr(project, "title", None) or "Untitled project").strip()
    dossier = for_project(project)
    if "source" in label.lower():
        body = source_zip(dossier) if dossier else _plain_zip(title)
        return SimpleUploadedFile("source-code.zip", body, content_type="application/zip")
    slug = "demo-running-order" if label == "Demo video" else _slug(label)
    body = document(dossier, label, review) if dossier else None
    if body is None:
        body = pdf_bytes(f"{label} - {title}", _paragraphs(title, label))
    return SimpleUploadedFile(f"{slug}.pdf", body, content_type="application/pdf")


def screenshot(name):
    """A sample screenshot, as a student pastes one."""
    return SimpleUploadedFile(name, (FILE_DIR / name).read_bytes(), content_type="image/png")


def revised(project, label):
    """The file sent again after the Mentor asked for each module's state and the open issues."""
    title = (getattr(project, "title", None) or "Untitled project").strip()
    paragraphs = _paragraphs(title, label) + [
        "Revised after the Mentor's note: each module now has its state.",
        "Sign-in and roles: done. Records and search: done. Notifications: partly done; the SMS gateway is "
        "still in test mode. Reports: not started.",
        "Open issues: retrying a message that fails, and the export for the weekly report.",
    ]
    body = pdf_bytes(f"{label} (revised) - {title}", paragraphs)
    return SimpleUploadedFile(f"{_slug(label)}-revised.pdf", body, content_type="application/pdf")


def _slug(label):
    return "-".join(part for part in "".join(ch.lower() if ch.isalnum() else " " for ch in label).split())


def _paragraphs(title, label):
    return [
        f"{title}: {label.lower()}.",
        "The batch recorded what they decided, what they built, and what is still open.",
        "The full write-up is on the project page; this note is the summary handed in for the checklist.",
    ]


def pdf_bytes(title, paragraphs):
    """A real PDF (Helvetica, one or more pages) whose text a viewer can select."""
    lines = []
    for paragraph in paragraphs:
        lines.extend(_wrap(paragraph, 84))
        lines.append("")
    while lines and lines[-1] == "":
        lines.pop()
    pages, chunk, limit = [], [], 38
    for line in lines or [""]:
        chunk.append(line)
        if len(chunk) >= limit:
            pages.append(chunk)
            chunk, limit = [], 46
    if chunk:
        pages.append(chunk)

    font_id = 3 + 2 * len(pages)
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        font_id: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }
    kids = []
    for index, page_lines in enumerate(pages):
        page_id = 3 + index * 2
        content_id = page_id + 1
        kids.append(f"{page_id} 0 R")
        stream = ["BT"]
        if index == 0:
            stream += ["/F1 16 Tf", "48 748 Td", f"({_escape(title)}) Tj", "/F1 11 Tf", "0 -28 Td"]
        else:
            stream += ["/F1 11 Tf", "48 748 Td"]
        for number, line in enumerate(page_lines):
            if number:
                stream.append("0 -14 Td")
            stream.append(f"({_escape(line)}) Tj")
        stream.append("ET")
        data = "\n".join(stream).encode("latin-1", "replace")
        objects[content_id] = b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream"
        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {content_id} 0 R "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>"
        ).encode()
    objects[2] = f"<< /Type /Pages /Count {len(pages)} /Kids [{' '.join(kids)}] >>".encode()

    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for number in range(1, font_id + 1):
        offsets[number] = len(out)
        out += f"{number} 0 obj\n".encode()
        out += objects[number]
        out += b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {font_id + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for number in range(1, font_id + 1):
        out += f"{offsets[number]:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {font_id + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def _escape(text):
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap(text, width):
    lines, current = [], ""
    for word in text.split():
        trial = word if not current else f"{current} {word}"
        if len(trial) <= width:
            current = trial
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]


def _plain_zip(title):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("README.md", f"{title}\n\nSource snapshot handed in with the final report.\n")
    return buffer.getvalue()
