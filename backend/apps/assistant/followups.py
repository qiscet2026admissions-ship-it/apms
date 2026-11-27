"""Useful next questions from the answer's lookup topic and selected role."""

import re

from apps.core import roles

LIMIT = 3


def _normalise(text):
    return re.sub(r"[^\w\s]", "", text.casefold()).strip()


def suggestions(message, question=""):
    if message.failed or message.role != "assistant":
        return []
    role = message.conversation.role
    calls = [call for call in message.tools_used if not call.get("error")]
    # A denied or failed lookup should not invite further probing of those records.
    if message.tools_used and not calls:
        return []
    call = calls[-1] if calls else {}
    name = call.get("name")
    arguments = call.get("arguments") or {}
    arguments = arguments if isinstance(arguments, dict) else {}
    own = role == roles.STUDENT
    leadership = role in (roles.HEAD, roles.ADMIN)
    review_number = arguments.get("review_number")
    review = f"Review {review_number}" if isinstance(review_number, int) and 0 < review_number < 100 else "this review"
    batch = arguments.get("batch")
    section = arguments.get("section")
    project = f"Batch {batch}" if isinstance(batch, int) and 0 < batch < 10000 else "this project"
    if project != "this project" and isinstance(section, str) and section.strip():
        project += " in " + " ".join(section.split())[:80]
    if name == "college_outcomes":
        purpose = arguments.get("purpose", "exhibition")
        choices = {
            "exhibition": [
                "Which candidate has the strongest recorded evidence for a demo?",
                "What evidence is missing before an exhibition?",
                "Draft a short exhibition brief for the strongest candidate.",
            ],
            "startup": [
                "What customer validation evidence is missing for these projects?",
                "Which candidates have verified patents or other achievements?",
                "What should the teams prepare for an incubation discussion?",
            ],
            "proposal": [
                "Draft a concept note for the strongest candidate.",
                "What evidence and documents are missing for a proposal?",
                "What information do you need to assess a specific government call?",
            ],
        }.get(purpose, [])
        if arguments.get("project_id") or own:
            choices = {
                "exhibition": [
                    "What evidence is missing before a live demo?",
                    "Draft an exhibition brief for this project.",
                    "What should our team prepare next?",
                ],
                "startup": [
                    "What customer validation evidence is missing for this project?",
                    "Show this project's verified achievements.",
                    "Prepare an incubation discussion checklist for this project.",
                ],
                "proposal": [
                    "Draft a concept note for this project.",
                    "What evidence is missing from this proposal?",
                    "What information do you need about the government call?",
                ],
            }.get(purpose, [])
    elif name == "results":
        choices = [
            f"Explain how {'my' if own else 'the'} {review} score was calculated.",
            f"What should we improve in {project} before the next review?",
            "When is my next review and what must we upload?" if own else f"Show outcome evidence for {project}.",
        ]
    elif name == "project_status":
        choices = [
            f"What should the team work on next for {project}?",
            f"What documents are still missing for {project}?",
            f"What outcome evidence is missing for {project}?",
        ]
    elif name == "ranking":
        choices = [
            "Which released reviews contributed to my rank?"
            if own
            else "Which released reviews contributed to this rank?",
            "What should I improve in my project next?"
            if own
            else "What recorded outcome evidence supports this project?",
            "Show my project's evidence and gaps."
            if own
            else "Shortlist projects for an exhibition with evidence and gaps.",
        ]
    elif name in ("review_status", "pending_evaluations"):
        choices = (
            [
                f"Which {review} evaluations are overdue?",
                f"What is blocking {review} results from being released?",
                "Which section should I follow up with first?",
            ]
            if leadership
            else [
                "Which of my evaluations can I submit now?",
                "What documents are missing for my assigned batches?",
                "When are my remaining review sessions?",
            ]
        )
    elif name == "find_projects":
        choices = [
            "Compare these projects' recorded outcome evidence.",
            "Which of these projects has unresolved blockers?",
            "Which of these projects merits an exhibition discussion?",
        ]
    elif name == "explain_rule":
        choices = [
            "How does this rule apply to my batch?" if own else "How does this rule apply to the work I oversee?",
            "What is the next step under this rule?",
            "What actions are available to me now?",
        ]
    else:
        choices = (
            [
                "Which blocker should I resolve first?",
                "Shortlist projects for an exhibition with evidence and gaps.",
                "Which projects merit an incubation discussion?",
            ]
            if leadership
            else [
                "What should our team work on next?",
                "When is my next review and what must we upload?",
                "What should our project improve before an exhibition?",
            ]
            if own
            else [
                "Which of my evaluations can I submit now?",
                "Which of my projects needs attention first?",
                "Show outcome evidence for my assigned projects.",
            ]
        )
    asked, seen, result = _normalise(question), set(), []
    for choice in choices:
        key = _normalise(choice)
        if key and key != asked and key not in seen:
            result.append(choice)
            seen.add(key)
    return result[:LIMIT]
