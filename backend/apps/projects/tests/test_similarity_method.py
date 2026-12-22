"""The similarity method is the one the pilot validated (analysis/similarity-pilot, stage 3): same texts, same prompts,
same rules. The fingerprints below were taken from the pilot's own code on 18 December 2026."""

import hashlib
import json

import pytest

from apps.projects import similarity_method as method

FIELDS = {
    "title": "Campus  parking guidance",
    "description": "Drivers circle the campus\nlooking for space",
    "objectives": "1. Detect free bays\n- Guide drivers to them\n\n3) Cut search time",
    "abstract": "Cameras over each area",
    "scope": "",
}


def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def test_the_texts_are_built_as_the_pilot_built_them():
    assert method.definition_text(FIELDS) == (
        "Title: Campus parking guidance\nProblem description: Drivers circle the campus looking for space\n"
        "Objectives:\n1. Detect free bays\n- Guide drivers to them\n3) Cut search time\n"
        "Abstract: Cameras over each area"
    )
    assert method.problem_text(FIELDS) == "Campus parking guidance. Drivers circle the campus looking for space."
    assert method.outcome_text(FIELDS) == "Detect free bays. Guide drivers to them. Cut search time."


def test_the_prompts_and_answer_formats_are_the_validated_ones():
    assert fingerprint(method.lines_messages("TEXT")) == (
        "2583de72af4c49f0aae2e86c845b69b00df568745620b68b2f0f8c7f236a05cc"
    )
    assert fingerprint(method.specific_messages("TEXT")) == (
        "72640b3b8a8a874ca210fbecf7f47873cfa644d8a8553aa227b2053bdd29544e"
    )
    assert fingerprint(method.judge_messages("A", "B")) == (
        "03a08470d1733955964ae3a8498491e1da23fac4e6917ddae2010a0d2e6a9f3f"
    )
    assert fingerprint(method.LINES_SCHEMA) == "e5ce6b7787c80143100e2c146213504c86390cf1c14e64b71d67a3e04261e657"
    assert fingerprint(method.SPECIFIC_SCHEMA) == "11fca8e081a30981f4b382a21714d80fa0af28a0d7f6b61c942af67ddd158858"
    assert fingerprint(method.JUDGE_SCHEMA) == "03574335cb8a57d1e7857926111bca3045cc180ee6e04170c493863f955d6236"
    assert method.CANDIDATE_CUTOFF == 0.68  # Voyage 4 (results/frozen-nemotron-voyage4.json)


def test_replies_are_read_from_the_json_object_in_them():
    assert method.read_lines('Sure: {"users": " campus  drivers", "need": "a space", "outcome": "parked"} ok') == {
        "users": "campus drivers",
        "need": "a space",
        "outcome": "parked",
    }
    assert method.read_specific('{"users_clear": "Yes", "problem_clear": "yes", "result_clear": "no"}') == {
        "users_clear": "yes",
        "problem_clear": "yes",
        "result_clear": "no",
    }
    with pytest.raises(ValueError):
        method.read_judgement('{"same_problem": "maybe", "same_users": "yes", "same_outcome": "yes"}')
    with pytest.raises(ValueError):
        method.read_lines("no JSON here")


def test_only_three_yes_answers_make_a_text_specific_or_two_texts_the_same():
    assert method.is_specific({"users_clear": "yes", "problem_clear": "yes", "result_clear": "yes"})
    assert not method.is_specific({"users_clear": "yes", "problem_clear": "no", "result_clear": "yes"})
    assert method.judged_same({"same_problem": "yes", "same_users": "yes", "same_outcome": "yes"})
    assert not method.judged_same({"same_problem": "yes", "same_users": "unclear", "same_outcome": "yes"})


def test_the_five_compared_texts_are_the_problem_the_objectives_and_the_three_lines():
    lines = {"users": "campus drivers", "need": "finding a space", "outcome": "parked sooner"}
    assert method.compared_texts(FIELDS, lines) == [
        "Campus parking guidance. Drivers circle the campus looking for space.",
        "Detect free bays. Guide drivers to them. Cut search time.",
        "campus drivers",
        "finding a space",
        "parked sooner",
    ]
