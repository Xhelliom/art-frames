"""The Schedule timeline's pure helpers in app.js (timelineMath): snap, hhmm, the drop place and the block label.
Run them under Node. The labels must match the server's (web.span_text and web.tight_span)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from art_frames.web import hhmm, span_text, tight_span

SCRIPT = Path(__file__).resolve().parents[1] / "art_frames" / "static" / "app.js"
NODE = shutil.which("node")


def run(expression):
    source = SCRIPT.read_text()
    blocks = "".join(source[source.index(f"// BEGIN {name}"):source.index(f"// END {name}")]
                     for name in ("i18n", "timeline-math"))
    english = "const document = {getElementById: () => null};"  # no injected catalog
    program = english + blocks + f"console.log(JSON.stringify({expression}));"
    result = subprocess.run([NODE, "-e", program], capture_output=True, text=True, check=True, timeout=30)
    return json.loads(result.stdout)


@pytest.mark.skipif(NODE is None, reason="Node is not installed")
def test_snap_rounds_to_15_minutes():
    assert run("[0, 7, 8, 22, 23, 1433, 1440].map(timelineMath.snap)") == [0, 0, 15, 15, 30, 1440, 1440]


@pytest.mark.skipif(NODE is None, reason="Node is not installed")
def test_hhmm_matches_the_server():
    values = [0, 5, 60, 615, 1439]
    assert run(f"{values}.map(timelineMath.hhmm)") == [hhmm(value) for value in values]


@pytest.mark.skipif(NODE is None, reason="Node is not installed")
def test_block_labels_match_the_server():
    spans = [(360, 540), (690, 780), (1320, 1440), (0, 1440), (465, 1215)]

    def text(minute):
        return "24:00" if minute == 1440 else hhmm(minute)
    found = run(f"{json.dumps(spans)}.map(([a, b]) => [timelineMath.tightSpan(a, b), timelineMath.spanText(a, b)])")
    assert found == [[tight_span(text(a), text(b)), span_text(text(a), text(b))] for a, b in spans]
    assert found[0][0] == "6–9 AM"
    assert found[1][0] == "11:30 AM–1 PM"


@pytest.mark.skipif(NODE is None, reason="Node is not installed")
def test_a_narrow_block_label_steps_down_to_the_start_hour():
    found = run('["7–9 AM", "11:30 AM–1 PM", "10 PM–12 AM"].map(timelineMath.labelSteps)')
    assert found == [["7–9 AM", "7–9", "7"], ["11:30 AM–1 PM", "11:30–1", "11:30"], ["10 PM–12 AM", "10–12", "10"]]


def sentence(start, end, choice=("fleurs", True, "f"), index=None, empty=False, **data):
    """The sentence of a moment's form, without the marks around the bold names."""
    data = {"moments": [], "midnight": None, "rest": "My selection", "several": False, "custom": False, **data}
    name, artwork, source = choice
    form = {"start": start, "end": end, "index": index, "name": name, "artwork": artwork, "source": source,
            "empty": empty}
    return run(f"timelineMath.momentSummary({json.dumps(data)}, {json.dumps(form)})").replace("\ue000", "")


def moment(name, start, end, artwork=False, source="", index=0):
    return {"index": index, "name": name, "start": start, "end": end, "artwork": artwork, "source": source}


@pytest.mark.skipif(NODE is None, reason="Node is not installed")
def test_the_sentence_says_what_shows_and_what_follows():
    shows = "From 8:00 PM to 11:00 PM, the TV shows fleurs. "
    assert sentence("20:00", "23:00") == shows + "Then back to My selection."
    assert sentence("20:00", "23:00", rest="My selection and Noel", several=True) == (
        shows + "Then back to My selection and Noel, taking turns.")
    assert sentence("20:00", "23:00", custom=True) == shows + "Then back to your custom page."
    assert sentence("20:00", "23:00", moments=[moment("News", "23:00", "24:00")]) == shows + "Then News."
    # An older block without a source shows the continuous artwork.
    older = moment("Continuous artwork", "23:00", "24:00", artwork=True)
    assert sentence("20:00", "23:00", moments=[older]) == shows + "Then back to My selection."
    # The moment being edited does not follow itself.
    assert sentence("20:00", "23:00", index=0, moments=[moment("News", "20:00", "23:30")]) == (
        shows + "Then back to My selection.")


@pytest.mark.skipif(NODE is None, reason="Node is not installed")
def test_the_sentence_at_midnight_and_over_other_moments():
    first = moment("News", "00:00", "01:00")
    assert sentence("23:00", "00:00", moments=[first]).endswith("Then News.")
    assert sentence("23:00", "00:00", moments=[first], midnight=[]).endswith("Then back to My selection.")
    assert sentence("00:00", "00:00") == "From 12:00 AM to 12:00 AM, the TV shows fleurs."
    assert sentence("08:00", "09:00", moments=[moment("News", "07:00", "12:00")]) == (
        "From 8:00 AM to 9:00 AM, the TV shows fleurs, taking turns with News. Then News.")


@pytest.mark.skipif(NODE is None, reason="Node is not installed")
def test_the_sentence_refuses_two_artwork_moments_at_once():
    other = moment("Noel", "21:00", "22:00", artwork=True, source="n")
    assert sentence("20:00", "23:00", moments=[other]) == (
        "Two Artwork blocks cannot share a time. Noel is already set from 9:00 PM to 10:00 PM.")
    assert sentence("23:00", "20:00") == ""
    assert sentence("20:00", "23:00", empty=True).endswith(
        "Nothing is in this playlist yet, so My selection shows.")
