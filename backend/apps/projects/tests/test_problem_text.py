"""How the plain text of a problem definition is laid out for reading on Project → Overview and Project → Problem.
The shapes come from texts Batches had written by December 2026."""

import re
import time
from html import unescape

import pytest
from django.urls import reverse

from apps.projects import problem
from apps.projects.models import Project
from apps.projects.problem_text import text_html

LONG = "The monitor reads the temperature, the voltage and the current of the pack and reduces manual"


def _paragraphs(*texts):
    return "".join(f"<p>{text}</p>" for text in texts)


def _items(*texts):
    return "".join(f"<li><p>{text}</p></li>" for text in texts)


# ------------------------------------------------------------------------------------------------- paragraphs


def test_each_line_is_a_paragraph_of_its_own():
    assert text_html("Lights stay on.\nNobody dims them.\r\n\r\nAll night.") == _paragraphs(
        "Lights stay on.", "Nobody dims them.", "All night."
    )
    assert text_html("") == ""


def test_a_line_broken_in_mid_sentence_is_joined():
    assert text_html(f"{LONG}\n checks.") == _paragraphs(f"{LONG} checks.")
    assert text_html("After every bottle,\nthe machine pays.") == _paragraphs("After every bottle, the machine pays.")


def test_short_lines_without_capitals_stay_apart():
    assert text_html("voice control\nlow cost") == _paragraphs("voice control", "low cost")


# ------------------------------------------------------------------------------------------------------ lists


def test_numbered_lines_make_a_list_after_a_paragraph():
    html = text_html("The scope includes:\n\n1. Sense\n\n2) Dim\n3.Test\n\nMore may follow.")
    numbered = f'<ol class="pd-list">{_items("Sense", "Dim", "Test")}</ol>'
    assert html == f"<p>The scope includes:</p>{numbered}<p>More may follow.</p>"


def test_bulleted_lines_make_a_list():
    assert text_html("- Roads\n* Parks\n•Halls\n•\tYards") == (
        f'<ul class="pd-list">{_items("Roads", "Parks", "Halls", "Yards")}</ul>'
    )


def test_a_bullet_alone_on_its_line_takes_the_next_line():
    assert text_html("•\nRoads\n•\nParks") == f'<ul class="pd-list">{_items("Roads", "Parks")}</ul>'


def test_a_list_keeps_the_numbers_it_was_given():
    assert text_html("2. Grid\n3. Sun\n7. Wind") == (
        '<ol class="pd-list"><li value="2"><p>Grid</p></li><li><p>Sun</p></li><li value="7"><p>Wind</p></li></ol>'
    )


def test_a_quantity_at_the_start_of_a_line_is_not_a_list_mark():
    assert text_html("1.5 V cells\n-5 degrees at night") == _paragraphs("1.5 V cells", "-5 degrees at night")


def test_bullets_under_a_number_belong_to_it():
    assert text_html("1. Charging\n- No cables\n- Two coils\n2. Safety\n- Fuse") == (
        '<ol class="pd-list">'
        f'<li><p><b>Charging</b></p><ul class="pd-list">{_items("No cables", "Two coils")}</ul></li>'
        f'<li><p><b>Safety</b></p><ul class="pd-list">{_items("Fuse")}</ul></li></ol>'
    )


def test_lines_under_a_number_belong_to_it():
    html = text_html("1. Road Sensing\nReads the surface.\nReads the air.\n2. Heating\nHeats one zone.\nSaves power.")
    assert html == (
        '<ol class="pd-list"><li><p><b>Road Sensing</b></p><p>Reads the surface.</p><p>Reads the air.</p></li>'
        "<li><p><b>Heating</b></p><p>Heats one zone.</p><p>Saves power.</p></li></ol>"
    )


def test_titles_of_a_list_stand_out_together_or_not_at_all():
    assert "<b>" not in text_html("1. Voice commands\n- Stop.\n2. Safety\n- Fuse.")


def test_an_indented_line_continues_the_last_item():
    assert text_html("1. To sense.\n2. To dim.\n   Only at night.") == (
        '<ol class="pd-list"><li><p>To sense.</p></li><li><p>To dim.</p><p>Only at night.</p></li></ol>'
    )


def test_an_item_broken_in_mid_sentence_is_joined():
    assert text_html("1. To dim the lamps\n   at night\n- To save\npower") == (
        '<ol class="pd-list"><li><p>To dim the lamps at night</p>'
        f'<ul class="pd-list">{_items("To save power")}</ul></li></ol>'
    )


def test_a_line_in_small_letters_never_makes_a_title_of_the_line_above():
    assert "<b>" not in text_html("1. Sense\n2. Dim\n   at night")
    assert "pd-subhead" not in text_html("Automatic Braking\nstops the car.")


def test_a_closing_sentence_stays_outside_the_list():
    assert text_html("1. Position\n2. Alerts\nThe chair is tested on campus.") == (
        f'<ol class="pd-list">{_items("Position", "Alerts")}</ol><p>The chair is tested on campus.</p>'
    )


def test_a_list_typed_on_one_line_is_taken_apart():
    assert text_html("1.   To sense. 2. To dim. 3. To test.") == (
        f'<ol class="pd-list">{_items("To sense.", "To dim.", "To test.")}</ol>'
    )
    assert text_html("1. Uses version 2. The rest follows.") == (
        f'<ol class="pd-list">{_items("Uses version 2. The rest follows.")}</ol>'
    )


# --------------------------------------------------------------------------------------- headings and labels


def test_a_title_case_line_above_other_text_is_a_heading():
    head = '<p class="pd-subhead">{}</p>'.format
    assert text_html("Scope of the Project\n\nOne panel.") == head("Scope of the Project") + "<p>One panel.</p>"
    assert text_html("### Project Abstract\nOne panel.") == head("Project Abstract") + "<p>One panel.</p>"
    assert text_html("1. It warns early.\nWhere It Helps:\n- Roads") == (
        f'<ol class="pd-list">{_items("It warns early.")}</ol>{head("Where It Helps:")}'
        f'<ul class="pd-list">{_items("Roads")}</ul>'
    )


def test_ordinary_short_lines_are_not_headings():
    assert text_html("Automatic Braking") == "<p>Automatic Braking</p>"  # nothing under it
    assert text_html("Gas Sensor\nCooling Fan\nBoth are cheap.") == _paragraphs(
        "Gas Sensor", "Cooling Fan", "Both are cheap."
    )
    assert "pd-subhead" not in text_html("The project covers:\n1. Roads")


def test_a_title_case_label_before_a_colon_stands_out():
    assert text_html("Keywords: light, road") == "<p><b>Keywords:</b> light, road</p>"
    assert text_html("Cost and Energy Savings: To use less.") == "<p><b>Cost and Energy Savings:</b> To use less.</p>"
    assert text_html("It has two parts: a lamp and a sensor.") == "<p>It has two parts: a lamp and a sensor.</p>"


def test_labels_in_sentence_case_stand_out_when_every_item_has_one():
    assert text_html("1. Donor alert: Send an SMS.\n2. Speed: Send it at once.") == (
        f'<ol class="pd-list">{_items("<b>Donor alert:</b> Send an SMS.", "<b>Speed:</b> Send it at once.")}</ol>'
    )
    assert "<b>" not in text_html("1. We need two parts: a lamp and a sensor.\n2. We test both.")


# ----------------------------------------------------------------------------------------- what never changes


def test_markup_in_the_text_is_shown_and_never_run():
    html = text_html("Note: <b>x</b>\n1. <script>alert(1)</script>\n- <img src=x onerror=y>\n<i>End</i>")
    assert "<script" not in html and "<img" not in html and "<i>" not in html
    assert html.count("<b>") == 1 and "<b>Note:</b> &lt;b&gt;x&lt;/b&gt;" in html


@pytest.mark.parametrize(
    "text",
    [
        f"Scope of the Project\n \n{LONG}\n checks.\n1. Sense: Reads it.\nMore.\n2. Dim\n- a\n- b\nSummary\nThe end.",
        "- a\n1. b\n- c\n\nd\n5. e\n\n\n- f\n   g\nh",
        "\u200b\n1. To sense. \u200b\r\n\r\n\u200b",
        "1. \u2022 1. Wide-Angle Detection\n2. Objective:180\u00b0 array\n#hashtag\n3 . x\n12",
        "\U0001f50b Shows the level.\n\U0001f4e1 Sends the position.",
    ],
)
def test_every_word_stays_as_written_and_in_order(text):
    words = unescape(re.sub(r"<[^>]+>", " ", text_html(text))).split()
    lines = [re.sub(r"^\s*(?:\d+[.)]\s+|[-\u2022]\s+)", "", line) for line in text.replace("\u200b", "").splitlines()]
    assert words == " ".join(lines).split()


# ----------------------------------------------------------------------------------------------- on the page


@pytest.mark.parametrize(
    "text",
    [
        "a" + " " * 19998 + "b",
        "1. a,\n" + "b,\n" * 6664,
        "1. a\n" + "B.\n" * 6665,
        "1. " + "A" * 9990 + "\n" + "b\n" * 5000,
    ],
    ids=["spaces", "lines that run on", "lines under one number", "lines after a long word"],
)
def test_the_longest_text_allowed_is_laid_out_quickly(text):
    assert len(text) <= problem.TEXT_LIMIT
    start = time.process_time()
    text_html(text)
    assert time.process_time() - start < 0.15


def test_objectives_are_numbered_even_when_written_with_bullets():
    assert problem.section_html("objectives", "* To sense.\n\n* To dim.") == (
        f'<ol class="pd-list">{_items("To sense.", "To dim.")}</ol>'
    )
    assert "<ul" in problem.section_html("scope", "* Roads.\n* Parks.")


def test_a_title_is_never_laid_out_as_a_list():
    assert problem.section_html("title", "2. Smart helmet") == "<p>2. Smart helmet</p>"


@pytest.mark.parametrize("tab", ["overview", "problem"])
def test_both_tabs_lay_out_the_scope(client, batch, section, tab):
    Project.objects.filter(pk=batch.project.pk).update(
        title="Smart lights",
        description="Lights stay on.",
        objectives="Dim them.",
        scope="It covers:\n1. Roads\n2. Parks",
    )
    client.force_login(section["kumar"])
    html = client.get(reverse("projects:detail", args=[batch.project.pk]) + f"?tab={tab}").content.decode()
    assert f'<p>It covers:</p><ol class="pd-list">{_items("Roads", "Parks")}</ol>' in html
