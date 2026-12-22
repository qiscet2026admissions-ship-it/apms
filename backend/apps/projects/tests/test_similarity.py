"""Project idea similarity: which other Batches of the semester have the same idea, counted as the agreed plan says
(analysis/project-idea-similarity-plan.md), from fake model answers. No request leaves the test."""

import json

import pytest

from apps.batches import services as batches
from apps.batches.models import StudentEnrollment
from apps.projects import similarity
from apps.projects import similarity_client as client
from apps.projects import similarity_method as method
from apps.projects.models import ProblemSubmission, Project, SimilarityPair, SimilarityText
from conftest import enrollment_ids

TOPICS = ("parking", "storm", "attendance")


def topic_vector(text):
    """A unit vector for the first topic the text mentions; texts on no topic point elsewhere."""
    hits = [topic for topic in TOPICS if topic in text.lower()]
    vector = [0.0] * (len(TOPICS) + 1)
    vector[TOPICS.index(hits[0]) if hits else len(TOPICS)] = 1.0
    return vector


class FakeModels:
    """Specific unless the text says "vague"; the same idea when two texts share a topic and their users, which differ
    only for texts written "for planners"."""

    def __init__(self, unreadable=()):
        self.asked = []
        self.embedded = []
        self.unreadable = set(unreadable)  # which questions get a reply that is not JSON

    def ask(self, messages, schema, max_tokens):
        system, text = messages[0]["content"], messages[-1]["content"]
        kind = {method.SPECIFIC_SYSTEM: "specific", method.LINES_SYSTEM: "lines", method.JUDGE_SYSTEM: "judge"}[system]
        self.asked.append(kind)
        if kind in self.unreadable:
            return "I cannot tell.", {}, "fake/model:free (reasoning off)"
        if kind == "specific":
            answer = "no" if "vague" in text.lower() else "yes"
            reply = {question: answer for question in method.SPECIFIC_QUESTIONS}
        elif kind == "lines":
            topic = next((t for t in TOPICS if t in text.lower()), "something")
            reply = {"users": f"people with a {topic} problem", "need": topic, "outcome": f"{topic} solved"}
        else:
            a, b = text.split("Proposal B:")
            same_topic = topic_vector(a) == topic_vector(b)
            same_users = ("for planners" in a.lower()) == ("for planners" in b.lower())
            reply = {
                "same_problem": "yes" if same_topic else "no",
                "same_users": "yes" if same_users else "no",
                "same_outcome": "yes" if same_topic else "no",
            }
        return json.dumps(reply), {}, "fake/model:free (reasoning off)"

    def embed(self, texts):
        self.embedded.append(len(texts))
        return [topic_vector(text) for text in texts]


def brief(topic, *, words="", users=""):
    return {
        "title": f"{topic.title()} help {words}".strip(),
        "description": f"Students lose time over {topic} every day {users}".strip(),
        "objectives": f"1. Solve the {topic} problem\n2. Test it {words}".strip(),
    }


def approve(project, fields):
    for key, value in fields.items():
        setattr(project, key, value)
    project.save()


def propose(project, user, fields, number=1):
    return ProblemSubmission.objects.create(project=project, number=number, text=fields, submitted_by=user)


@pytest.fixture
def world(section, batch, make_student):
    """Three Batches of one Section: Kumar's Batch 1 and 3, Menon's Batch 2."""
    o = section["offering"]
    make_student("22CS007")
    batches.sync_enrollments(o)
    menon = section["menon"]
    second = batches.create_batch(menon, o, 2, enrollment_ids(o, "22CS004", "22CS005"), enrollment_ids(o, "22CS004")[0])
    pair = enrollment_ids(o, "22CS006", "22CS007")
    third = batches.create_batch(section["kumar"], o, 3, pair, pair[0])
    leader = section["students"][0].user
    return {"a": batch.project, "b": second.project, "c": third.project, "leader": leader, "section": section}


def run(models):
    current = similarity.sync_all()
    while similarity.work_once(models.ask, models.embed, current):
        pass


def test_a_repeat_in_another_batch_counts_once_whatever_its_wording(world):
    approve(world["a"], brief("parking", words="with cameras"))
    propose(world["b"], world["leader"], brief("parking", words="with floor sensors"))
    approve(world["c"], brief("storm"))
    run(FakeModels())
    repeated = similarity.result(world["a"], similarity.APPROVED)
    assert (repeated.state, repeated.count, repeated.others, repeated.percent) == ("counted", 1, 2, "50%")
    assert [(m.batch_id, m.kinds) for m in repeated.matches] == [(world["b"].batch_id, {similarity.PROPOSED})]
    alone = similarity.result(world["c"], similarity.APPROVED)
    assert (alone.state, alone.count, alone.others, alone.percent) == ("counted", 0, 2, "0%")


def test_the_selected_batch_never_counts_itself_and_another_batch_counts_once_for_both_versions(world):
    approve(world["a"], brief("parking"))
    propose(world["a"], world["leader"], brief("parking", words="revised"))
    approve(world["b"], brief("parking", words="as approved"))
    propose(world["b"], world["leader"], brief("parking", words="as proposed"))
    run(FakeModels())
    result = similarity.result(world["a"], similarity.PROPOSED)
    assert (result.count, result.others) == (1, 1)
    assert result.matches[0].kinds == {similarity.APPROVED, similarity.PROPOSED}


def test_identical_texts_match_without_asking_the_model(world):
    approve(world["a"], brief("parking"))
    approve(world["b"], brief("parking"))
    models = FakeModels()
    run(models)
    assert similarity.result(world["a"], similarity.APPROVED).count == 1
    assert "judge" not in models.asked
    assert SimilarityText.objects.count() == 1


def test_a_vague_text_is_set_aside_unread_and_never_matches(world):
    approve(world["a"], brief("parking", words="vague"))
    approve(world["b"], brief("parking"))
    models = FakeModels()
    run(models)
    assert similarity.result(world["a"], similarity.APPROVED).state == "vague"
    assert (similarity.result(world["b"], similarity.APPROVED).count, models.asked.count("lines")) == (0, 1)


def test_different_users_do_not_count(world):
    approve(world["a"], brief("parking"))
    approve(world["b"], brief("parking", users="for planners"))
    run(FakeModels())
    assert similarity.result(world["a"], similarity.APPROVED).count == 0
    assert SimilarityPair.objects.get().same is False


def test_nothing_is_counted_until_every_comparison_is_done(world):
    approve(world["a"], brief("parking"))
    approve(world["b"], brief("parking", words="again"))
    assert similarity.result(world["a"], similarity.APPROVED).state == "checking"
    models = FakeModels()
    current = similarity.sync_all()
    assert similarity.work_once(models.ask, models.embed, current)
    checking = similarity.result(world["a"], similarity.APPROVED)
    assert (checking.state, checking.count) == ("checking", 0)
    run(models)
    assert similarity.result(world["a"], similarity.APPROVED).state == "counted"


def test_an_incomplete_version_names_its_missing_sections_and_a_lone_idea_has_nothing_to_compare(world):
    approve(world["a"], {"title": "Parking help", "description": "", "objectives": ""})
    result = similarity.result(world["a"], similarity.APPROVED)
    assert (result.state, result.missing) == ("incomplete", ["description", "objectives"])
    approve(world["b"], brief("parking"))
    assert similarity.result(world["b"], similarity.APPROVED).state == "none"
    assert similarity.result(world["b"], similarity.PROPOSED) is None


def test_other_semesters_are_outside_the_comparison(world, head, master):
    approve(world["a"], brief("parking"))
    approve(world["b"], brief("storm"))
    later = world["a"].semester.academic_year.semesters.get(semester_no=2)
    later.status = later.Status.ACTIVE  # its Batches form only once it runs
    later.save()
    kumar = world["section"]["kumar"].faculty
    batches.assign_mentor(head, later, master["years"][4], master["cse"], master["sections"]["II"], kumar)
    offering = later.offerings.get()
    pair = [StudentEnrollment.objects.create(student=s, offering=offering).pk for s in world["section"]["students"][:2]]
    other = batches.create_batch(kumar.user, offering, 1, pair, pair[0])
    approve(other.project, brief("parking"))
    run(FakeModels())
    assert similarity.result(world["a"], similarity.APPROVED).count == 0


def test_a_pair_the_model_cannot_judge_three_times_counts_as_different(world):
    approve(world["a"], brief("parking"))
    approve(world["b"], brief("parking", words="again"))
    run(FakeModels(unreadable={"judge"}))
    assert SimilarityPair.objects.get().same is False
    assert similarity.result(world["a"], similarity.APPROVED).count == 0


def test_the_account_limit_stops_the_work_and_nothing_is_lost(world):
    approve(world["a"], brief("parking"))
    approve(world["b"], brief("parking", words="again"))
    models = FakeModels()

    def limited(messages, schema, max_tokens):
        raise client.AccountStopped("the day's limit is reached", resume_at=0)

    current = similarity.sync_all()
    with pytest.raises(client.AccountStopped):
        similarity.work_once(limited, models.embed, current)
    assert set(SimilarityText.objects.values_list("state", flat=True)) == {SimilarityText.State.WAITING}
    run(models)
    assert similarity.result(world["a"], similarity.APPROVED).count == 1


def test_a_preview_counts_like_a_submission_and_stores_nothing(world):
    approve(world["a"], brief("parking"))
    approve(world["b"], brief("parking", words="again"))
    approve(world["c"], brief("storm"))
    models = FakeModels()
    run(models)
    stored = (SimilarityText.objects.count(), SimilarityPair.objects.count())
    preview = similarity.Preview(world["c"], brief("parking", words="our draft"), user_id=1)
    while similarity.advance_preview(preview, models.ask, models.embed):
        pass
    assert (preview.result.state, preview.result.count, preview.result.others) == ("counted", 2, 2)
    assert (SimilarityText.objects.count(), SimilarityPair.objects.count()) == stored


def test_a_preview_of_a_stored_text_sends_nothing(world):
    approve(world["a"], brief("parking"))
    approve(world["b"], brief("parking", words="again"))
    models = FakeModels()
    run(models)
    asked = len(models.asked)
    preview = similarity.Preview(world["b"], brief("parking", words="again"), user_id=1)
    while similarity.advance_preview(preview, models.ask, models.embed):
        pass
    assert (preview.result.state, preview.result.count) == ("counted", 1)
    assert len(models.asked) == asked


def test_opening_a_result_puts_its_own_comparisons_first(world):
    approve(world["a"], brief("parking"))
    approve(world["b"], brief("parking", words="again"))
    approve(world["c"], brief("storm"))
    propose(world["b"], world["leader"], brief("storm", words="instead"))
    models = FakeModels()
    current = similarity.sync_all()
    while SimilarityText.objects.exclude(state__in=SimilarityText.DONE).exists():
        similarity.work_once(models.ask, models.embed, current)
    pairs = list(SimilarityPair.objects.order_by("-score", "pk"))
    assert len(pairs) == 2 and all(pair.same is None for pair in pairs)
    last = pairs[-1]  # the pair the backlog would judge last
    versions = similarity.semester_versions(world["a"].semester)
    texts = {last.first.digest, last.second.digest}
    opened = next(v for v in versions if v.digest in texts and v.batch_id != world["b"].batch_id)
    similarity.result(Project.objects.get(pk=opened.project_id), opened.kind)  # someone opens that idea
    similarity.work_once(models.ask, models.embed, current)
    last.refresh_from_db()
    assert last.same is not None
