"""The project idea similarity method, as the pilot validated it (analysis/similarity-pilot, stage 3).

Three questions decide whether two definitions are the same idea: the same problem, for the same users, with the same
main outcome. A language model first sets aside definitions too vague to compare. For the rest it writes three short
lines (users, need, outcome). Five texts per definition are turned into vectors: the problem, the objectives and the
three lines. Pairs whose five similarities average at least CANDIDATE_CUTOFF go to the model, which answers the three
questions. Only three yes answers count. On the pilot's fictional cases this gave 100% precision and 97.8% recall.

The prompts, examples and answer formats are copied word for word. tests/test_similarity_method.py holds their
fingerprints, so an edit here cannot pass unnoticed: changing them means validating the method again.
"""

import hashlib
import json
import re

LINES_VERSION = "lines-v2"
SPECIFIC_VERSION = "specific-v3"
JUDGE_VERSION = "judge-v1"
CANDIDATE_CUTOFF = 0.68  # on the mean of the five similarities, with Voyage 4 (results/frozen-nemotron-voyage4.json)

ORDER = ("title", "description", "objectives", "abstract", "scope")
REQUIRED = ("title", "description", "objectives")
LINE_FIELDS = ("users", "need", "outcome")
SPECIFIC_QUESTIONS = ("users_clear", "problem_clear", "result_clear")
JUDGE_QUESTIONS = ("same_problem", "same_users", "same_outcome")

_LABELS = (
    ("title", "Title"),
    ("description", "Problem description"),
    ("objectives", "Objectives"),
    ("abstract", "Abstract"),
    ("scope", "Scope"),
)
_LIST_MARK = re.compile(r"^\s*(?:\d+[.)]|[-*•])\s*")


def definition_text(fields):
    """The definition as the language model reads it: each nonblank field under its label."""
    parts = []
    for name, label in _LABELS:
        value = (fields.get(name) or "").strip()
        if not value:
            continue
        if name == "objectives":
            lines = (" ".join(line.split()) for line in value.splitlines())
            parts.append(f"{label}:\n" + "\n".join(line for line in lines if line))
        else:
            parts.append(f"{label}: {' '.join(value.split())}")
    return "\n".join(parts)


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _sentence(text):
    text = " ".join(text.split())
    if text and text[-1] not in ".!?":
        text += "."
    return text


def problem_text(fields):
    """The title and the description, as sentences."""
    return " ".join(part for part in (_sentence(fields.get(name) or "") for name in ("title", "description")) if part)


def outcome_text(fields):
    """The objectives as written, one sentence each, without list numbers."""
    lines = (_LIST_MARK.sub("", line) for line in (fields.get("objectives") or "").splitlines())
    return " ".join(part for part in (_sentence(line) for line in lines) if part)


def compared_texts(fields, lines):
    """The five texts whose vectors are compared, always in this order."""
    return [problem_text(fields), outcome_text(fields), *(lines[field] for field in LINE_FIELDS)]


# -- the three lines (lines-v2)

LINES_SYSTEM = """You help Mentors compare student engineering project proposals. Describe the proposal in three short \
fields, so that two proposals with the same purpose get the same description even when their technology or \
wording differs.

users: the people the project is for, who will use its result or benefit from it directly. Be specific about their \
role and situation. If the proposal makes the users clear without naming them, infer them.
need: the problem or task those users have, in plain everyday words.
outcome: the main change for those users when the project succeeds.

Rules:
- Never name a technology, device, sensor, app, software, algorithm, model or method. Describe the need and the \
outcome as if the project could be built in any way.
- The users are always people, never vehicles, machines or places.
- Describe the main purpose only, not side features.
- If the proposal gives no basis for a field, write "not stated" for it. Do not guess. A topic alone, or a vague \
aim such as "improve services", "make it smart" or "analyse the data", is no basis for a need or an outcome.
- Write in plain English only, with at most 15 words per field."""

LINES_EXAMPLES = (
    (
        "Title: Sea weather warnings for fishing boats\n"
        "Problem description: Small-boat fishermen from our coastal village go out to sea for the whole night and "
        "have no way to learn that a storm is coming once they leave the shore. We send the coast guard's storm "
        "warnings to a receiver on each boat with a loud alarm.\n"
        "Objectives:\n1. Receive storm warnings on boats at sea\n2. Sound an alarm on the boat\n"
        "3. Get boats back to shore before storms arrive",
        {
            "users": "small-boat fishermen from a coastal village who fish overnight",
            "need": "learning that a storm is coming while they are out at sea",
            "outcome": "fishermen return to shore before storms reach them",
        },
    ),
    (
        "Title: Smart fishing system\n"
        "Problem description: Fishing is an important occupation. This project uses IoT to make fishing smart.\n"
        "Objectives:\n1. Use IoT\n2. Make fishing smart",
        {"users": "fishermen", "need": "not stated", "outcome": "not stated"},
    ),
)

LINES_SCHEMA = {
    "type": "object",
    "properties": {  # printable ASCII only, and short, so a reply can neither switch language nor ramble
        field: {"type": "string", "pattern": "^[ -~]*$", "maxLength": 120} for field in LINE_FIELDS
    },
    "required": list(LINE_FIELDS),
    "additionalProperties": False,
}

# -- too vague to compare? (specific-v3)

SPECIFIC_SYSTEM = """You check whether a student engineering project proposal is specific enough for a Mentor to \
compare it with other proposals. Answer three questions about the proposal:

users_clear: Is it clear who will use the result or benefit from it: a particular group of people? Users who are \
not named still count as clear when the proposal's output makes them obvious; for example, printed timetables imply \
the staff who arrange classes. "People", "society", "users" or a place alone is not enough.
problem_clear: Does it state a particular problem or task those people have, or the particular jobs the project \
will do for them? A topic alone, such as "parking", "waste management" or "health monitoring", is not enough.
result_clear: Does it state what will concretely change for those people, or the concrete outputs they will get, \
such as a schedule, an alert or a printed slip? A general aim is not enough: "help", "support", "better care", \
"better use", "improve services", "make it smart", "make it efficient", "monitor", "analyse the data" or "provide \
information". Naming a technology or method to apply is not a result either.

Answer each with "yes" or "no"."""

SPECIFIC_EXAMPLES = (
    (LINES_EXAMPLES[0][0], {"users_clear": "yes", "problem_clear": "yes", "result_clear": "yes"}),
    (LINES_EXAMPLES[1][0], {"users_clear": "no", "problem_clear": "no", "result_clear": "no"}),
    (
        "Title: Fish catch monitoring\n"
        "Problem description: Fishermen face many difficulties. This project monitors the fish catch using sensors "
        "and provides the data for better fishing.\n"
        "Objectives:\n1. Monitor the catch\n2. Provide the data\n3. Support better fishing",
        {"users_clear": "yes", "problem_clear": "no", "result_clear": "no"},
    ),
    (
        "Title: Linear programming for harbour berth allocation\n"
        "Problem description: We model the allocation of berths in the fishing harbour as a linear program that "
        "minimises how long boats wait to unload. The output is a berth schedule for every tide.\n"
        "Objectives:\n1. Formulate berth allocation as a linear program\n2. Minimise waiting time for boats\n"
        "3. Output a berth schedule for every tide",
        {"users_clear": "yes", "problem_clear": "yes", "result_clear": "yes"},
    ),
    (
        "Title: Harbour office software\n"
        "Problem description: Our software runs the fishing harbour office. It books berths for arriving boats, "
        "records each boat's catch at the auction, prints the auction slips and calculates the harbour fees.\n"
        "Objectives:\n1. Book berths for arriving boats\n2. Record the catch at the auction\n"
        "3. Print auction slips and calculate harbour fees",
        {"users_clear": "yes", "problem_clear": "yes", "result_clear": "yes"},
    ),
)

SPECIFIC_SCHEMA = {
    "type": "object",
    "properties": {question: {"type": "string", "enum": ["yes", "no"]} for question in SPECIFIC_QUESTIONS},
    "required": list(SPECIFIC_QUESTIONS),
    "additionalProperties": False,
}

# -- the same idea? (judge-v1)

_ANSWER = {"type": "string", "enum": ["yes", "no", "unclear"]}
JUDGE_SCHEMA = {
    "type": "object",
    "properties": {question: _ANSWER for question in JUDGE_QUESTIONS},
    "required": list(JUDGE_QUESTIONS),
    "additionalProperties": False,
}

JUDGE_SYSTEM = """You help a Mentor decide whether two student engineering project proposals are the same idea. Answer \
three questions about the two proposals:

same_problem: Do both address the same problem or task?
same_users: Are both for the same kind of people in the same situation?
same_outcome: Do both aim for the same main result for those people?

Answer each with "yes", "no" or "unclear".
- Different technology, wording, scale or side features do not make the ideas different. Judge the purpose.
- Answer "no" when the proposals clearly differ on that question.
- Answer "unclear" when either proposal is too vague to tell."""


def _with_examples(system, examples, text):
    messages = [{"role": "system", "content": system}]
    for example, answer in examples:
        messages += [
            {"role": "user", "content": example},
            {"role": "assistant", "content": json.dumps(answer)},
        ]
    return messages + [{"role": "user", "content": text}]


def lines_messages(text):
    return _with_examples(LINES_SYSTEM, LINES_EXAMPLES, text)


def specific_messages(text):
    return _with_examples(SPECIFIC_SYSTEM, SPECIFIC_EXAMPLES, text)


def judge_messages(text_a, text_b):
    return [
        {"role": "system", "content": JUDGE_SYSTEM},
        {"role": "user", "content": f"Proposal A:\n{text_a}\n\nProposal B:\n{text_b}"},
    ]


# -- reading the replies


def reply_json(content):
    """The JSON object in a reply, even when a model wraps it in words or a code fence."""
    start, end = content.find("{"), content.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in the reply")
    return content[start : end + 1]


def _object(content):
    data = json.loads(reply_json(content))
    if not isinstance(data, dict):
        raise ValueError("the reply is not a JSON object")
    return data


def read_lines(content):
    data = _object(content)
    missing = [field for field in LINE_FIELDS if not isinstance(data.get(field), str)]
    if missing:
        raise ValueError(f"the reply lacks {', '.join(missing)}")
    return {field: " ".join(data[field].split()) for field in LINE_FIELDS}


def _answers(content, questions, allowed):
    data = _object(content)
    answers = {question: str(data.get(question, "")).strip().lower() for question in questions}
    bad = [question for question, answer in answers.items() if answer not in allowed]
    if bad:
        raise ValueError(f"no allowed answer for {', '.join(bad)}")
    return answers


def read_specific(content):
    return _answers(content, SPECIFIC_QUESTIONS, ("yes", "no"))


def read_judgement(content):
    return _answers(content, JUDGE_QUESTIONS, ("yes", "no", "unclear"))


def is_specific(answers):
    return all(answers.get(question) == "yes" for question in SPECIFIC_QUESTIONS)


def judged_same(answers):
    return all(str(answers.get(question, "")).startswith("yes") for question in JUDGE_QUESTIONS)
