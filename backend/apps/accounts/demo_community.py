"""Announcements, resources, questions, achievements and feedback around the walkthrough Section."""

from django.core.files.uploadedfile import SimpleUploadedFile

from apps.accounts.models import User
from apps.core import roles

from . import demo_clock as clock
from .demo_documents import document_pdf


def _pdf(name, title, blocks):
    return SimpleUploadedFile(name, document_pdf(title, blocks), content_type="application/pdf")


def _user(login_id):
    return User.objects.get(login_id=login_id)


# What the Head has chosen for the Chairman, in the order it shows, each with the Head's remark.
SHOWN = [
    ("Resume Screening Assistant", "Demonstration with partner data"),
    ("Face-Recognition Attendance Kiosk", "Demonstration at the lab door"),
    ("Hostel Complaint Management App", "Demonstration on a phone"),
]


def steps(story):
    head = story.head
    main = story.main
    by_number = {b.number: b for b in story.main_batches}
    out = []

    def announce(title, message, targets):
        def run():
            from apps.announcements import services as announcements

            announcements.save(head, None, title=title, message=message, targets=targets)

        return run

    review_one = clock.day(-21).strftime("%A %d %B")
    review_two = clock.day(-2).strftime("%A %d %B")
    deadline_two = clock.day(5).strftime("%A %d %B")
    out += [
        (
            story.day(-29, 9),
            "Announce Review 1",
            announce(
                "Review 1 starts next week",
                f"Review 1 for IV Year begins on {review_one} in Lab 3. Upload your slides the evening before; "
                "the schedule for your Section is on the Reviews page.",
                [("ALL", None, None)],
            ),
        ),
        (
            story.day(-9, 10),
            "Announce Review 2",
            announce(
                "Review 2 schedule for IV CSE Section II",
                f"Review 2 is on {review_two} at 10:00 in Lab 3. Bring the design document and a working build. "
                "Batches that are behind on M5 should speak to their Mentor before the review.",
                [("SECTION", None, main)],
            ),
        ),
        (
            story.day(-1, 9),
            "Remind Mentors to mark",
            announce(
                "Review 2 marks due",
                f"Please submit Review 2 marks by {deadline_two}. Results are released once every evaluation "
                "for a Section is in.",
                [("MENTORS", None, None), ("REVIEWERS", None, None)],
            ),
        ),
    ]

    def resources():
        from apps.resources import services as resources_

        template = _pdf(
            "final-report-template.pdf",
            "Final Project Report: template",
            [
                ("h", "How to use this template"),
                ("p", "Keep the section order. Replace each paragraph in brackets with your own text."),
                (
                    "table",
                    "Sections and suggested length",
                    ["Section", "What goes in it", "Pages"],
                    [
                        ("Abstract", "Problem, method, the main number", "0.5"),
                        ("Introduction", "Who has the problem and why it matters", "1-2"),
                        ("Related work", "What others did and what you take", "2-3"),
                        ("Design", "Overview figure, components, data", "3-5"),
                        ("Results", "Tests, measurements, what is unverified", "3-4"),
                        ("Conclusion", "What worked, limits, next steps", "1"),
                    ],
                ),
            ],
        )
        resources_.save(
            head,
            None,
            title="Final report template",
            summary="Section order and suggested lengths for the final project report.",
            audience="BOTH",
            semester=story.semester,
            pinned=True,
            links=[],
            new_files=[template],
        )
        resources_.save(
            head,
            None,
            title="IEEE reference style",
            summary="How to cite papers, datasets and websites in the report and slides.",
            audience="STUDENTS",
            semester=None,
            pinned=False,
            links=[("IEEE Author Center: reference guide", "https://ieeeauthorcenter.ieee.org/")],
        )
        rubric = _pdf(
            "how-reviews-are-marked.pdf",
            "How Reviews are marked",
            [
                (
                    "p",
                    "Mentor and Reviewer mark separately. Group criteria take one mark for the Batch; individual "
                    "criteria take one mark per student. A student marked absent gets no individual marks.",
                ),
                (
                    "table",
                    "Review 2 at a glance",
                    ["What", "Looks for"],
                    [
                        ("Design", "A clear overview and components that match it"),
                        ("Progress", "Working parts shown live, not on slides"),
                        ("Individual", "Each student explains their own module"),
                    ],
                ),
            ],
        )
        resources_.save(
            head,
            None,
            title="How Reviews are marked",
            summary="For Mentors and Reviewers: group and individual criteria, absences, and what Review 2 looks for.",
            audience="MENTORS",
            semester=story.semester,
            pinned=False,
            links=[],
            new_files=[rubric],
        )

    out.append((story.day(-40, 11), "Publish resources", resources))

    def questions():
        from apps.questions import services as questions_

        priya = _user("22CS041")
        cite = questions_.ask(
            priya,
            title="How do we cite data our industry partner gave us?",
            body="Our resumes come from Northgate under an agreement. Do we cite the company, the agreement, or "
            "nothing in the reference list?",
            tags="citations, final-report",
            author_role=roles.STUDENT,
        )
        kumar = _user("EMP1088")
        answer = questions_.answer(
            kumar,
            cite,
            "Cite it as a dataset: the company, the title you agreed, the year, and 'provided under agreement'. "
            "Say in the Data section that it is not public. Do not attach the data to the report.",
            author_role=roles.MENTOR,
        )
        questions_.accept(priya, answer)
        questions_.vote(_user("22CS101"), question=cite)

        research_student = story.members(by_number[4])[0].user
        change = questions_.ask(
            research_student,
            title="Can we change our dataset after Review 1?",
            body="We planned 3,000 claims but labelling is slow. Can we use a public dataset for part of it?",
            tags="dataset, review",
            author_role=roles.STUDENT,
        )
        questions_.answer(
            _user("EMP1021F"),
            change,
            "Yes, if you say so in the Review 2 slides and keep the same test split for every model. Mixing "
            "sources is fine; changing the split between models is not.",
            author_role=roles.MENTOR,
        )
        questions_.ask(
            story.members(by_number[3])[0].user,
            title="Does the implementation report need screenshots?",
            body="The checklist says 'each module, its state, and the issues still open'. Are screenshots expected?",
            tags="milestones",
            author_role=roles.STUDENT,
        )

    out.append((story.day(-12, 20), "Questions", questions))

    def achievements():
        from apps.achievements import services as achievements_

        industry = by_number[1]
        students = story.members(industry)
        hackathon = achievements_.submit(
            students[0].user,
            {
                "kind": "COMPETITION",
                "title": "TechFest 2026 hackathon",
                "description": "Built the resume ranking demo in 24 hours on the partner's sample data.",
                "achieved_on": clock.day(-26),
                "organiser": "Department of CSE, TechFest committee",
                "level": "COLLEGE",
                "result": "RUNNER_UP",
            },
            students,
            proof_file=_pdf("certificate.pdf", "Certificate of merit", [("p", "Runner-up, TechFest 2026 hackathon.")]),
            project=industry.project,
        )
        achievements_.verify(story.mentor(industry), hackathon)
        kiosk = by_number[2]
        achievements_.submit(
            story.members(kiosk)[0].user,
            {
                "kind": "PAPER",
                "title": "Face recognition attendance on a Raspberry Pi: a lab study",
                "achieved_on": clock.day(-6),
                "authors": ", ".join(s.user.full_name for s in story.members(kiosk)),
                "venue": "National Conference on Emerging Computing 2026 (demo venue)",
                "venue_type": "CONFERENCE",
                "indexing": "NONE",
            },
            story.members(kiosk),
            proof_file=_pdf("acceptance.pdf", "Paper accepted", [("p", "Accepted for oral presentation.")]),
            project=kiosk.project,
        )

    out.append((story.day(-6, 18), "Achievements", achievements))

    def more_achievements():
        """A patent, a paper and a prize of three ECE projects, so the college's page has one of each."""
        from apps.achievements import services as achievements_

        section = next(o for o in story.reviewed if o.branch.code == "ECE")
        one, two, three = section.batches.select_related("project").order_by("number")[:3]

        def earned(batch, what, proof, **data):
            students = story.members(batch)
            names = ", ".join(s.user.full_name for s in students)
            people = {"PATENT": {"inventors": names}, "PAPER": {"authors": names}}.get(data["kind"], {})
            found = achievements_.submit(
                students[0].user,
                {"title": what, **people, **data},
                students,
                proof_file=_pdf("proof.pdf", proof, [("p", f"Demo proof for {batch.project.title}.")]),
                project=batch.project,
            )
            achievements_.verify(story.mentor(batch), found)

        earned(
            one,
            "Sensor housing with quick mounting",
            "Application receipt",
            kind="PATENT",
            achieved_on=clock.day(-14),
            application_number="DEMO-2026-001",
            patent_office="INDIA",
            patent_status="FILED",
        )
        earned(
            two,
            "Sensor readings over four weeks of continuous use",
            "Paper accepted",
            kind="PAPER",
            achieved_on=clock.day(-11),
            venue="Journal of Applied Electronics (demo venue)",
            venue_type="JOURNAL",
            indexing="SCOPUS",
        )
        earned(
            three,
            "State Project Expo 2026",
            "Certificate of merit",
            kind="COMPETITION",
            achieved_on=clock.day(-8),
            organiser="State Project Expo (demo)",
            level="STATE",
            result="WINNER",
        )

    out.append((story.day(-5, 11), "Achievements in ECE", more_achievements))

    def for_the_chairman():
        """The Head's shortlist for the Chairman. The one added last shows first."""
        from apps.accounts import leaders
        from apps.projects.models import Project
        from apps.saved import services as saved

        shortlist = saved.save_shortlist(
            head, None, name="Projects for visitors", sharing="PEOPLE", people=[leaders.holder(roles.CHAIRMAN)]
        )
        for title, line in reversed(SHOWN):
            project = Project.objects.get(batch__offering=main, title=title)
            saved.set_shortlists(head, project, [shortlist.pk])
            saved.save_remark(head, shortlist.entries.get(project=project), line)

    out.append((story.day(-4, 12), "Projects for the Chairman", for_the_chairman))

    def feedback():
        from django.conf import settings

        from apps.feedback import services as feedback_

        if not settings.APMS_FEEDBACK_ENABLED:
            return
        feedback_.create(
            story.members(by_number[3])[1].user,
            kind="BUG",
            title="Upload stops at 99% on hostel Wi-Fi",
            body="Uploading the implementation report from the hostel stopped at 99% twice. It worked on mobile data.",
            page_path="/projects/",
            active_role=roles.STUDENT,
            user_agent="Demo browser",
        )
        idea = feedback_.create(
            _user("EMP1088"),
            kind="SUGGESTION",
            title="Show attendance percentage on project hours",
            body="On the Project Hours tab, a percentage per student would save counting the ticks by hand.",
            page_path="/projects/",
            active_role=roles.MENTOR,
            user_agent="Demo browser",
        )
        feedback_.reply(
            _user("EMP0001"), idea, body="Thanks, we are looking at this for the next update.", status="ACKNOWLEDGED"
        )

    out.append((story.day(-3, 16), "Feedback", feedback))
    return out
