"""A week in the Workspace for EMP1088's two walkthrough Batches: Batch 1 is busy, Batch 3 waits for an answer."""

from apps.evaluations import services as evaluations
from apps.projects import workspace, workspace_hour, workspace_sections, workspace_todos
from apps.projects.models import WorkspaceUpdate

from . import demo_clock as clock
from .demo_media import screenshot, uploaded

K = WorkspaceUpdate.Kind
SHORTLIST = "shortlist-with-scanned-resumes.png"
PARTS, FAILS = "What are the main parts, and how does data move between them?", "What happens when a part fails?"
CHOICE = "What did you choose, and what did you compare it with?"
TESTED, FAILED = "What was tested, with what data?", "What failed, and what did you change?"
ASKED, CHANGED = "What did Northgate ask for?", "What changed because of it?"
SHARED = [
    ("Architecture", "design", [PARTS, FAILS]),
    ("Technology choices", None, [CHOICE]),
    ("Testing", "test", [TESTED, FAILED]),
]
PARTNER = ("Partner feedback", [ASKED, CHANGED])
RESUME_FIRST = (
    "Upload portal, parser, skill extractor, matcher and review screen.\n"
    "The parser turns PDF and DOCX resumes into text. The skill extractor maps phrases to the skill graph.\n"
    "The matcher scores each resume against the job description."
)
RESUME_NOW = (
    "Upload portal, parser, redactor, skill extractor, matcher and review screen.\n"
    "The parser turns PDF and DOCX resumes into text. The redactor removes names, photos, phone numbers and "
    "addresses before anything else reads the text. The skill extractor maps phrases to the skill graph.\n"
    "The matcher scores each resume against the job description and gives a reason for each score."
)
SCANNED = "Scanned resumes have no text layer: they are flagged for a recruiter, not guessed."
HOSTEL = (
    "Resident app (Flutter), complaint API (Node.js, MongoDB), routing rules, staff app and warden dashboard.\n"
    "A complaint goes to the staff member on shift for its category. Electrical and plumbing have a rule; "
    "Wi-Fi, carpentry, cleaning and furniture do not yet."
)


# Each Project Hour task belongs to a named section.
TODOS = {
    1: [
        ("Parse 60 DOCX resumes and list what fails", False, "Testing"),
        ("Compare the matcher's top five with two recruiters' picks", False, "Partner feedback"),
        ("Submit the link to your NPTEL certificate", True, "Technology choices"),
    ],
    3: [
        ("Add routing rules for carpentry, cleaning and furniture", False, "Architecture"),
        ("Agree the night rule for Wi-Fi complaints with the warden", False, "Architecture"),
        ("Write five test cases for one screen", True, "Testing"),
    ],
}
CERTIFICATES = "https://certificates.example.edu/nptel/"


def hour(batch, project, mentor):
    """What the latest Project Hour holds for a Batch that uses the Workspace: its work so far, and the next to-dos."""
    if batch.number not in TODOS:
        return {}
    filled = workspace_hour.fill(project, mentor)
    data = {"next_action": "", "todo_rows": "1", "seen": str(filled["seen"])}
    if filled["work"]:
        data["work_completed"] = filled["values"]["work_completed"]
    sections = {s.title: s.pk for s in filled["sections"]}
    for n, (text, each, section) in enumerate(TODOS[batch.number]):
        data[f"todo-{n}-section"] = str(sections[section])
        data[f"todo-{n}-text"] = text
        data[f"todo-{n}-each"] = "1" if each else ""
    return data


def _save(who, project, section, texts, file=None, at_once=False):
    """Write in a section's boxes, each named by its question, as the page does. `at_once`: from a page opened before
    the last save, so that both texts are kept."""
    boxes = {box["title"]: box for box in workspace_sections.boxes(project, [section])[section.pk]}
    base = {} if at_once else {box["key"]: str(box["revision"]) for box in boxes.values()}
    texts = {boxes[title]["key"]: text for title, text in texts.items()}
    workspace_sections.save(who, project, section.pk, texts, base, [uploaded(project, file)] if file else [])


def _setup(who, semester, title, questions, project=None, **more):
    rows = {f"question-new-{n}": question for n, question in enumerate(questions)}
    return workspace_sections.configure(who, semester, {"title": title, **rows, **more}, project)


def steps(head, semester, batches):
    """(when, label, action) for each entry, in the shape Story.build() runs. The latest Project Hour, which gives
    the to-dos, is six days ago."""
    first, third = batches[1], batches[3]
    resume, hostel = first.project, third.project
    kumar = first.mentor_assignment.faculty.user
    priya, *others = [m.enrollment.student.user for m in evaluations.members(first)]
    aditi, second, last = others[-3:]
    leader = third.leader.user
    made = {}

    def shared():
        for title, milestone, questions in SHARED:
            linked = semester.milestones.filter(active=True, name__icontains=milestone).first() if milestone else None
            made[title] = _setup(head, semester, title, questions, milestone=str(linked.pk) if linked else "")

    def partner():
        made[PARTNER[0]] = _setup(kumar, semester, *PARTNER, resume)

    def ask_hostel():
        shared = str(made["Architecture"].pk)
        _setup(kumar, semester, "", ["Who gets a Wi-Fi complaint, by day and by night?"], hostel, section=shared)

    def save(who, project, title, texts, **more):
        return lambda: _save(who, project, made[title], texts, **more)

    def write(who, project, kind, text, section="", picture=""):
        data = {"text": text, "section": made[section].pk if section else ""}
        return lambda: workspace.write(who, project, kind, data, [screenshot(picture)] if picture else [])

    def ask_redaction():
        data = {"text": "Should redaction run before or after skill extraction?", "section": made["Architecture"].pk}
        workspace.write(priya, resume, K.ASK, data)

    def reply(project, text):
        return lambda: workspace.reply(kumar, project, project.workspace_updates.filter(kind=K.ASK).first().pk, text)

    def finish(who, project, number, text=""):
        def run():
            todo = project.todos.get(text=TODOS[1 if project == resume else 3][number][0])
            workspace_todos.finish(who, project, todo.pk, {"text": text})

        return run

    repository = "https://git.example.edu/cse-4-ii/resume-screening"
    entries = [
        (-20, 10, shared),
        (-19, 11, partner),
        (-18, 16, save(priya, resume, "Architecture", {PARTS: RESUME_FIRST}, file="System design")),
        (-17, 10, ask_hostel),
        (-15, 17, ask_redaction),
        (-14, 9, reply(resume, "Before. Nothing after the parser should see a name.")),
        (
            -9,
            12,
            save(
                last,
                resume,
                "Technology choices",
                {
                    CHOICE: "spaCy rule matcher for skills: every match can be explained to a recruiter.\n"
                    "Compared with TF-IDF similarity: 69% agreement with the recruiters, against 81% for the graph."
                },
            ),
        ),
        (
            -5,
            16,
            save(priya, resume, "Architecture", {PARTS: RESUME_NOW, FAILS: SCANNED, "Other notes": repository}),
        ),
        (-5, 19, finish(second, resume, 2, f"{CERTIFICATES}2214")),
        (-4, 10, finish(priya, resume, 2, f"{CERTIFICATES}2187")),
        (-4, 15, save(leader, hostel, "Architecture", {PARTS: HOSTEL}, file="System design")),
        (
            -4,
            17,
            write(last, resume, K.NOTE, "Scanned resumes wait for a recruiter now.", picture=SHORTLIST),
        ),
        (-4, 18, lambda: workspace.mark_read(kumar, resume, workspace.show(kumar, [resume])[resume.pk])),
        (
            -3,
            11,
            save(
                last,
                resume,
                "Partner feedback",
                {
                    ASKED: "Northgate wants to see why a candidate is ranked, not only the score.",
                    CHANGED: "The top five matched skills now show beside each name.",
                },
            ),
        ),
        (
            -3,
            11,
            save(
                aditi,
                resume,
                "Partner feedback",
                {CHANGED: "Each name now shows its top five skills and the line of the resume they come from."},
                at_once=True,
            ),
        ),
        (-3, 12, finish(priya, resume, 0, "All 60 parsed. Three had tables that needed a second pass.")),
        (-3, 16, finish(leader, hostel, 0, "All seven categories have a rule and a person on shift.")),
        (-2, 10, write(second, resume, K.ASK, "Should resumes be deleted after a semester?")),
        (
            -2,
            18,
            write(
                leader,
                hostel,
                K.ASK,
                "Should a Wi-Fi complaint at night wait for the network team or go to the warden?",
            ),
        ),
        (-1, 9, reply(resume, "Yes. Say so on the upload page.")),
        (
            -1,
            17,
            save(
                priya,
                resume,
                "Testing",
                {
                    TESTED: "200 PDF resumes: 196 parsed, 4 scanned images flagged.\n60 DOCX resumes: all parsed.\n"
                    "Redaction audit on 100 resumes: no names or phone numbers left."
                },
            ),
        ),
        (
            -1,
            18,
            lambda: workspace_todos.add(
                second, resume, "Ask Northgate for 20 scanned samples", section_id=made["Partner feedback"].pk
            ),
        ),
        (-1, 18, lambda: workspace_sections.suggest(second, resume, "User trials")),
        (
            -1,
            19,
            write(priya, resume, K.ASK, "Northgate has Hindi resumes too. Add them now or list them as future work?"),
        ),
    ]
    return [
        (clock.moment(clock.day(offset), hour_of_day), f"Workspace entry {n}", action)
        for n, (offset, hour_of_day, action) in enumerate(entries, start=1)
    ]
