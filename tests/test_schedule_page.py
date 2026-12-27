"""The Schedule, Picture, TV settings and Household settings pages: one card per job, each with its own Save."""

import html
import io
import json
import re
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from PIL import Image
from test_app_schedule import three_apps  # noqa: F401  (a fixture)
from test_i18n import ENGLISH, FRENCH
from test_web import PASSWORD, auth, csrf

from art_frames import apps
from art_frames.config import day_names, rule_label, span_label
from art_frames.rotation import Hold, Rotation
from art_frames.web import create_app

WEEKDAY_MORNINGS = {"apps": ["news"], "start": "07:00", "end": "10:00", "days": [0, 1, 2, 3, 4]}


@pytest.fixture
def site(three_apps, tmp_path):  # noqa: F811
    """A test app with Morning, News and Photos installed, News on weekday mornings."""
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    app.extensions["configs"].mutate(lambda raw: raw.update(app_schedule={"windows": [WEEKDAY_MORNINGS]}))
    return app, app.extensions["configs"], app.test_client()


def post(client, path, data, **options):
    return client.post(path, headers=auth(), data={"csrf": csrf(client), **data}, **options)


def version(client):
    """The schedule version that the Schedule page's forms post back."""
    page = client.get("/tv/main/schedule", headers=auth()).text
    return re.search(r'name="schedule_version" value="([0-9a-f]+)"', page).group(1)


def paired(app):
    """Show now needs a paired TV outside demo mode."""
    app.extensions["library"].set_state("tv_status", {"paired": True, "known": True})


# Plain words

def test_rules_and_days_read_as_plain_words():
    assert day_names(range(7)) == "Every day"
    assert day_names([0, 1, 2, 3, 4]) == "Mon to Fri"
    assert day_names([5, 6]) == "Sat and Sun"
    assert day_names([0, 2, 4]) == "Mon, Wed, Fri"
    assert rule_label("07:00", "10:00", [0, 1, 2, 3, 4]) == "7:00 to 10:00 AM, Mon to Fri"
    assert rule_label("18:00", "02:00", range(7)) == "6:00 PM to 2:00 AM, every day"
    assert rule_label("", "10:00", [0]) == "? to 10:00 AM, Mon"  # no double space for a missing time
    assert span_label("22:00", "24:00") == "10:00 PM to 12:00 AM"
    assert span_label("00:00", "07:00") == "12:00 to 7:00 AM"


# The timeline

def plan(configs, blocks=(), wake=None, days=None, swap=None):
    """Save a schedule: every day's blocks and wake, and days with their own plan. Artwork shows outside the blocks."""
    week = {"default": {"blocks": list(blocks), "wake": wake}, "days": days or {}}
    if swap:
        week["swap_seconds"] = swap
    configs.mutate(lambda raw: (raw["tv"].update(ip="192.168.1.50", mac="AA:BB:CC:DD:EE:01"),
                                raw.update(app_schedule={"week": week})))


def block(app, start, end):
    return {"app": app, "start": start, "end": end}


def editor(page, card):
    """One editor of the Schedule page, from id="card" to its end."""
    rest = page[page.index(f'id="{card}"'):]
    return rest[:rest.index("</section>")]


def choices(form):
    """The groups of the one list of choices: {legend: [(value, name)]}."""
    return {html.unescape(legend): [(value, html.unescape(name)) for value, name in re.findall(
        r'<input type="radio" name="show" value="([^"]*)"[^>]*>.*?<span class="pick-name">([^<]*)</span>', body, re.S)]
        for legend, body in re.findall(r'<fieldset class="pick-group">\s*<legend>([^<]*)</legend>(.*?)</fieldset>', form, re.S) if 'name="show"' in body}


def picked(form):
    found = re.findall(r'<input type="radio" name="show" value="([^"]*)"[^>]* checked', form)
    assert len(found) < 2
    return found[0] if found else None


def moment_data(page):
    """What app.js writes the sentence of a moment's form from."""
    return json.loads(re.search(r'<script type="application/json" id="moments-data">(.*?)</script>', page, re.S).group(1))


def moments(page, now=False):
    """The list under the timeline, as (when, what) pairs in its order. Without `now`, what depends on the clock
    ("on now") is left out."""
    return [(html.unescape(when) if now else re.sub(", (now|en ce moment)$", "", html.unescape(when)), html.unescape(what)) for what, when in re.findall(
        r'<strong class="moment-name">([^<]*)</strong>.*?<span class="moment-when">([^<]*)</span>', page, re.S)]


def band(page):
    """What the one continuous strip says."""
    found = re.search(r'<(a|span) class="band-label"[^>]*>([^<]*)</', page)
    return html.unescape(found.group(2))


STALE_TEXT = "This schedule changed after the page opened. Here is the latest version."


def stale(client, response, location="/tv/main/schedule?day=every#timeline"):
    """A refused form opens the latest page at the timeline, where the note shows once."""
    assert response.status_code == 302 and response.location.endswith(location)
    page = client.get(response.location, headers=auth()).text
    return page.count(STALE_TEXT) == 1


def test_the_empty_timeline_shows_artwork_all_day(site):
    _, configs, client = site
    plan(configs)
    page = client.get("/tv/main/schedule", headers=auth()).text
    assert band(page) == "Continuous: My selection" and moments(page) == []
    assert re.search(r'<a class="button add-moment" href="#add-moment"><span aria-hidden="true">\+</span> Add a moment</a>', page)
    # No rest-of-the-time choice: Artwork is always the base layer.
    assert 'id="usually-shows"' not in page and "Over the day" not in page
    # The turns line shows only where apps take turns.
    assert "take turns every" not in page
    assert "Turn on the TV" in page and 'href="#wake-form"' in page
    # One button and one form for every moment, with no chips. It works without JS: it opens by its #id.
    assert page.count('href="#add-moment"') == 1 and "app-chip" not in page
    form = editor(page, "add-moment")
    assert 'action="/tv/main/schedule/every/blocks#add-moment"' in form
    assert 'name="start" step="900" value="07:00"' in form and "data-cancel>Cancel</a>" in form
    assert choices(form) == {"Artwork": [("artwork:selection", "My selection"), ("artwork:discovery", "Discovery")],
                             "Layouts": [("morning", "Morning"), ("news", "News"), ("photos", "Photos")]}
    assert picked(form) == "artwork:selection"
    assert "editor open" not in page
    # The tabs: Every day, then each day. No day has its own plan yet.
    assert re.search(r'href="/tv/main/schedule\?day=every#timeline" aria-current="page">Every day', page)
    assert 'href="/tv/main/schedule?day=mon#timeline"' in page and 'class="custom-dot"' not in page
    assert client.get("/tv/main/schedule?day=someday", headers=auth()).status_code == 404
    assert client.get("/tv/nope/schedule", headers=auth()).status_code == 404


def test_one_timeline_and_the_list_says_that_overlapping_blocks_take_turns(site):
    _, configs, client = site
    plan(configs, [block("photos", "09:00", "12:00"), block("news", "07:00", "10:00")])
    page = client.get("/tv/main/schedule", headers=auth()).text
    # One strip, named, with every block on it. No lane per layout, no "On the TV" lane.
    assert page.count('class="band"') == 1 and band(page) == "Continuous: My selection"
    assert 'class="lane' not in page and "data-lane" not in page and "On the TV</span>" not in page
    assert re.search(r'<a class="block hue-\d" href="#block-1" data-left="29\.1667" data-width="12\.5" data-row="0" '
                     r'data-block="1" data-start="07:00" data-end="10:00"', page)
    # The blocks that overlap sit on two rows, so both stay visible.
    assert 'data-rows="2"' in page and re.search(r'href="#block-0"[^>]*data-row="1"', page)
    # The list is in hour order, says who takes turns, and each row opens its editor.
    assert moments(page) == [("7:00–10:00 AM", "News"), ("9:00 AM–12:00 PM", "Photos")]
    assert re.findall(r'<a class="moment-row" href="#([^"]+)"', page) == ["block-1", "block-0"]
    assert re.findall(r'<span class="moment-turns">([^<]*)</span>', page) == [
        "Takes turns with Photos", "Takes turns with News"]
    assert "they take turns every 5 min" in page
    assert '<span class="block-text">7–10 AM</span>' in page
    form = editor(page, "block-1")
    assert 'id="block-1-title">Edit News block</h2>' in form
    assert picked(form) == "news" and choices(form)["Layouts"][2] == ("photos", "Photos")
    assert 'action="/tv/main/schedule/every/blocks/1#block-1"' in form
    assert 'name="start" step="900" value="07:00"' in form and 'name="end" step="900" value="10:00"' in form
    assert "Remove this block?" in form and "data-cancel>Cancel</a>" in form


def test_blocks_that_only_touch_share_a_row_and_say_no_turns(site):
    _, configs, client = site
    plan(configs, [block("news", "07:00", "09:00"), block("photos", "09:00", "12:00")])
    page = client.get("/tv/main/schedule", headers=auth()).text
    assert 'data-rows="1"' in page and 'class="moment-turns"' not in page


def test_the_list_says_which_moment_is_on_now(site, monkeypatch):
    _, configs, client = site
    zone = ZoneInfo(configs.load().timezone)
    noon = datetime.combine(date(2026, 12, 7), time(12, 0), zone)

    class Noon(datetime):
        @classmethod
        def now(cls, tz=None):
            return noon.astimezone(tz) if tz else noon.replace(tzinfo=None)

    monkeypatch.setattr("art_frames.web.datetime", Noon)
    plan(configs, [block("news", "07:00", "10:00"), block("photos", "11:00", "13:00")])
    configs.mutate(lambda raw: raw.update(timezone=str(zone)))
    page = client.get("/tv/main/schedule", headers=auth()).text
    assert moments(page, now=True) == [("7:00–10:00 AM", "News"), ("11:00 AM–1:00 PM, now", "Photos")]
    # Another day's tab is not today: nothing is on now there.
    assert ", now<" not in client.get("/tv/main/schedule?day=sat", headers=auth()).text


def test_the_turn_on_time_shows_once_in_its_row(site):
    _, configs, client = site
    plan(configs, [block("news", "09:00", "10:00")], wake="06:30")
    page = client.get("/tv/main/schedule", headers=auth()).text
    assert page.count("6:30 AM") == 1
    assert re.search(r'<a class="more-row" href="#wake-form"><span>Turn on the TV</span>'
                     r'<span class="more-value">6:30 AM</span>', page)
    assert "wake-pin" not in page and "lane-wake" not in page
    assert re.search(r'<a class="more-row" href="/tv/main/plans\?day=every"><span>Start from a template</span>', page)
    plan(configs)
    page = client.get("/tv/main/schedule", headers=auth()).text
    assert '<span class="more-value">Never</span>' in page
    # A day that follows every day's plan shows the time, and cannot change it there.
    plan(configs, wake="06:30")
    page = client.get("/tv/main/schedule?day=sat", headers=auth()).text
    assert 'href="#wake-form"' not in page and '<span class="more-value">6:30 AM</span>' in page


def test_a_missing_layout_and_a_sourceless_artwork_block_are_listed(site):
    _, configs, client = site
    plan(configs, [block("gone", "07:00", "09:00"), block("artwork", "10:00", "11:00"),
                   block("news", "07:00", "08:00")])
    page = client.get("/tv/main/schedule", headers=auth()).text
    assert moments(page) == [("7:00–8:00 AM", "News"), ("7:00–9:00 AM", "gone"),
                             ("10:00–11:00 AM", "Continuous artwork")]
    assert "(not installed)" in page
    # A layout that is not installed takes no turn.
    assert 'class="moment-turns"' not in page
    french = client.get("/tv/main/schedule", headers={**auth(), **FRENCH}).text
    assert moments(french)[-1] == ("10:00–11:00", "Œuvres en continu")


def test_adding_a_block(site):
    _, configs, client = site
    plan(configs, [block("news", "07:00", "10:00")])
    before = configs.load()
    # The fallback form: 12:00 AM as the end is midnight, the end of the day.
    response = post(client, "/tv/main/schedule/every/blocks",
                    {"app": "photos", "start": "18:00", "end": "00:00", "schedule_version": version(client)})
    assert response.status_code == 302 and response.location.endswith("/tv/main/schedule?day=every#timeline")
    after = configs.load()
    assert [(item.app, item.start, item.end) for item in after.app_schedule.week.default.blocks] == [
        ("news", "07:00", "10:00"), ("photos", "18:00", "24:00")]
    assert after.model_dump(exclude={"app_schedule"}) == before.model_dump(exclude={"app_schedule"})
    page = html.unescape(client.get(response.location, headers=auth()).text)
    assert "Added Photos, 6:00 PM to 12:00 AM." in page
    assert ("6:00 PM–12:00 AM", "Photos") in moments(page)


def test_a_wrong_block_keeps_the_typed_times(site):
    _, configs, client = site
    plan(configs)
    before = configs.load()
    drawn = version(client)
    response = post(client, "/tv/main/schedule/every/blocks",
                    {"app": "photos", "start": "10:00", "end": "09:00", "schedule_version": drawn})
    assert response.status_code == 400
    assert 'class="card settings-panel editor open" id="add-moment"' in response.text
    form = editor(response.text, "add-moment")
    assert "Pick an end time after the start time." in form and 'value="10:00"' in form and 'value="09:00"' in form
    for data, text in (({"app": "photos", "start": "", "end": "09:00"}, "Pick a start time."),
                       ({"app": "photos", "start": "08:00", "end": "25:00"}, "Pick an end time."),
                       ({"app": "nope", "start": "08:00", "end": "09:00"}, "Choose an installed layout.")):
        response = post(client, "/tv/main/schedule/every/blocks", {**data, "schedule_version": drawn})
        assert response.status_code == 400 and text in response.text, text
    assert configs.load() == before


def test_editing_and_removing_a_block(site):
    _, configs, client = site
    plan(configs, [block("news", "07:00", "10:00"), block("photos", "18:00", "21:00")])
    response = post(client, "/tv/main/schedule/every/blocks/1",
                    {"start": "17:15", "end": "22:45", "schedule_version": version(client)})
    assert response.status_code == 302 and response.location.endswith("/tv/main/schedule?day=every#timeline")
    blocks = configs.load().app_schedule.week.default.blocks
    assert [(item.app, item.start, item.end) for item in blocks] == [
        ("news", "07:00", "10:00"), ("photos", "17:15", "22:45")]
    assert "Saved: 5:15 to 10:45 PM." in html.unescape(client.get(response.location, headers=auth()).text)
    # The editor's app select moves a block to another app.
    response = post(client, "/tv/main/schedule/every/blocks/1",
                    {"app": "morning", "start": "17:15", "end": "22:45", "schedule_version": version(client)})
    assert response.status_code == 302 and configs.load().app_schedule.week.default.blocks[1].app == "morning"
    response = post(client, "/tv/main/schedule/every/blocks/0/delete", {"schedule_version": version(client)})
    assert response.status_code == 302
    assert [item.app for item in configs.load().app_schedule.week.default.blocks] == ["morning"]
    assert "Removed the block." in client.get(response.location, headers=auth()).text


def test_a_form_from_an_older_page_saves_nothing(site):
    _, configs, client = site
    plan(configs, [block("news", "07:00", "10:00")])
    drawn = version(client)
    assert post(client, "/tv/main/schedule/every/blocks/0/delete", {"schedule_version": drawn}).status_code == 302
    before = configs.load()
    for path, data in (("/tv/main/schedule/every/blocks/0", {"start": "06:00", "end": "08:00"}),
                       ("/tv/main/schedule/every/blocks/0/delete", {}),
                       ("/tv/main/schedule/every/wake", {"at": "06:30"}),
                       ("/tv/main/schedule/every/blocks", {"app": "photos", "start": "06:00", "end": "08:00"}),
                       ("/tv/main/schedule/turns", {"swap": "120"})):
        assert stale(client, post(client, path, {"schedule_version": drawn, **data})), path
    # A block past the end is from an older page too.
    assert stale(client, post(client, "/tv/main/schedule/every/blocks/4",
                              {"schedule_version": version(client), "start": "06:00", "end": "08:00"}))
    assert configs.load() == before


def test_a_day_uses_every_days_plan_until_it_is_customized(site):
    _, configs, client = site
    plan(configs, [block("news", "07:00", "10:00")], wake="07:00")
    page = client.get("/tv/main/schedule?day=sat", headers=auth()).text
    assert "Saturday uses every day's plan." in page and 'href="#customize">Customize Saturday…' in page
    assert ("7:00–10:00 AM", "News") in moments(page)
    # Its timeline shows every day's plan, but cannot change it: no chips, no editors.
    assert 'href="#add-moment"' not in page and 'id="block-0"' not in page and "timeline readonly" in page
    # A change from an older page says what to do first.
    before = configs.load()
    response = post(client, "/tv/main/schedule/sat/blocks",
                    {"app": "photos", "start": "18:00", "end": "21:00", "schedule_version": version(client)})
    assert response.status_code == 302 and response.location.endswith("/tv/main/schedule?day=sat#timeline")
    assert "Saturday uses every day's plan. Customize it first." in html.unescape(
        client.get(response.location, headers=auth()).text)
    assert configs.load() == before
    # Customize copies every day's plan.
    response = post(client, "/tv/main/schedule/sat/customize", {"schedule_version": version(client)})
    assert response.status_code == 302 and response.location.endswith("/tv/main/schedule?day=sat#timeline")
    week = configs.load().app_schedule.week
    assert week.days["sat"] == week.default and week.custom(5) and not week.custom(6)
    page = html.unescape(client.get(response.location, headers=auth()).text)
    assert "Saturday has its own plan now." in page and "Use Every day's plan" in page
    # Use every day's plan asks first.
    assert "Remove Saturday's own plan? Saturday will use every day's plan." in page
    assert re.search(r'day=sat#timeline" aria-current="page">Sat<span class="custom-dot"', page)
    # A change to Saturday changes only Saturday.
    response = post(client, "/tv/main/schedule/sat/blocks",
                    {"app": "photos", "start": "18:00", "end": "21:00", "schedule_version": version(client)})
    assert response.status_code == 302
    week = configs.load().app_schedule.week
    assert [item.app for item in week.days["sat"].blocks] == ["news", "photos"]
    assert [item.app for item in week.default.blocks] == ["news"] and week.day(6) == week.default
    response = post(client, "/tv/main/schedule/sat/wake", {"at": "09:00", "schedule_version": version(client)})
    assert response.status_code == 302
    week = configs.load().app_schedule.week
    assert (week.day(5).wake, week.day(6).wake) == ("09:00", "07:00")
    # Use every day's plan removes the day's own plan.
    response = post(client, "/tv/main/schedule/sat/reset", {"schedule_version": version(client)})
    assert response.status_code == 302 and configs.load().app_schedule.week.days["sat"] is None
    assert "Saturday uses every day's plan again." in html.unescape(client.get(response.location, headers=auth()).text)
    for path in ("/tv/main/schedule/every/customize", "/tv/main/schedule/every/reset", "/tv/main/schedule/sun1/blocks"):
        assert post(client, path, {"schedule_version": version(client)}).status_code == 404


def test_the_turn_on_time(site):
    _, configs, client = site
    plan(configs)
    before = configs.load()
    response = post(client, "/tv/main/schedule/every/wake", {"at": "06:30", "schedule_version": version(client)})
    assert response.status_code == 302 and response.location.endswith("/tv/main/schedule?day=every#timeline")
    after = configs.load()
    assert all(after.app_schedule.week.day(weekday).wake == "06:30" for weekday in range(7))
    assert after.model_dump(exclude={"app_schedule"}) == before.model_dump(exclude={"app_schedule"})
    page = client.get(response.location, headers=auth()).text
    assert "Frame 1 turns on at 6:30 AM." in page and '<span class="more-value">6:30 AM</span>' in page
    assert "Remove the turn-on time?" in editor(page, "wake-form")
    response = post(client, "/tv/main/schedule/every/wake", {"at": "6:30", "schedule_version": version(client)})
    assert response.status_code == 400 and "Pick a turn-on time." in editor(response.text, "wake-form")
    assert 'class="card settings-panel editor open" id="wake-form"' in response.text
    response = post(client, "/tv/main/schedule/every/wake/delete", {"schedule_version": version(client)})
    assert response.status_code == 302 and not configs.load().app_schedule.week.has_wake()
    page = client.get(response.location, headers=auth()).text
    assert "Removed the turn-on time." in page and '<span class="more-value">Never</span>' in page
    # A turn-on time needs the TV's address.
    configs.mutate(lambda raw: raw["tv"].update(mac=""))
    response = post(client, "/tv/main/schedule/every/wake", {"at": "06:30", "schedule_version": version(client)})
    assert response.status_code == 400
    assert "A turn-on time needs the TV's IP and MAC address" in html.unescape(editor(response.text, "wake-form"))


def test_there_is_no_rest_of_the_time_to_save(site):
    _, configs, client = site
    plan(configs, [block("news", "07:00", "10:00")])
    before = configs.load()
    response = post(client, "/tv/main/schedule/default", {"apps": ["photos"], "schedule_version": version(client)})
    assert response.status_code in (404, 405) and configs.load() == before


def test_taking_turns_saves_the_switch_time(site):
    _, configs, client = site
    plan(configs, [block("news", "07:00", "10:00"), block("photos", "08:00", "09:00")])
    response = post(client, "/tv/main/schedule/turns", {"swap": "120", "schedule_version": version(client)})
    assert response.status_code == 302 and configs.load().app_schedule.week.swap_seconds == 120
    assert "take turns every 2 min" in client.get(response.location, headers=auth()).text
    before = configs.load()
    response = post(client, "/tv/main/schedule/turns", {"swap": "5", "schedule_version": version(client)})
    assert response.status_code == 400 and "Take turns:" in editor(response.text, "turns")
    assert configs.load() == before


def test_an_older_weekday_rule_becomes_every_days_plan(site):
    _, configs, client = site  # site saves News on weekday mornings, as an older time rule
    week = configs.load().app_schedule.week
    # The most common day, Mon to Fri, is every day's plan. Sat and Sun get their own, empty plan.
    assert [(item.app, item.start, item.end) for item in week.default.blocks] == [("news", "07:00", "10:00")]
    assert [week.custom(day) for day in range(7)] == [False] * 5 + [True] * 2 and week.days["sat"].blocks == []
    page = html.unescape(client.get("/tv/main/schedule?day=every", headers=auth()).text)
    assert page.count('class="custom-dot"') == 2 and "Used on Mon to Fri. Sat and Sun have their own plans." in page
    page = html.unescape(client.get("/tv/main/schedule?day=wed", headers=auth()).text)
    assert "Wednesday uses every day's plan." in page and ("7:00–10:00 AM", "News") in moments(page)
    page = html.unescape(client.get("/tv/main/schedule?day=sun", headers=auth()).text)
    assert "Sunday has its own plan." in page and 'href="#copy-plan">Copy to other days…' in page


def test_a_custom_website_has_no_timeline_to_change(tmp_path):
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    app.extensions["configs"].mutate(lambda raw: raw["site"].update(path="my-site"))
    client = app.test_client()
    page = client.get("/tv/main/schedule", headers=auth()).text
    assert "Frame 1 shows your custom page. Only an Artwork block with My selection or a playlist takes its place." in page
    assert re.search(r'<a href="/household[^"]*#website">Change it in the advanced settings</a>', page)
    assert 'id="usually-shows"' not in page and 'data-app="morning"' not in page
    response = post(client, "/tv/main/schedule/every/blocks",
                    {"app": "morning", "start": "07:00", "end": "09:00", "schedule_version": version(client)})
    assert response.status_code == 400 and "Choose an installed layout." in response.text


def test_schedule_with_no_app(tmp_path, monkeypatch):
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    client = app.test_client()
    monkeypatch.setattr(apps, "usable", lambda cfg: [])
    monkeypatch.setattr(apps, "supported", lambda: True)
    page = client.get("/tv/main/schedule", headers=auth()).text
    assert "Install a layout to also show weather or news on Frame 1." in page and "How to install layouts" in page
    monkeypatch.setattr(apps, "supported", lambda: False)
    page = client.get("/tv/main/schedule", headers=auth()).text
    assert "No layouts are installed on Frame 1 yet. Add your first artwork" in html.unescape(page)
    assert "starter website" not in page
    assert "How to install layouts" in page and "static profile" not in page


# Show now and the hold banner

def test_show_now_menu_and_hold_banner_on_now_home_and_schedule(site):
    app, configs, client = site
    paired(app)
    for path, start, end in (("/tv/main", 'id="show-block"', "</section>"),
                             ("/", 'class="dropdown show-now"', "</details>")):
        page = client.get(path, headers=auth()).text
        menu = page[page.index(start):]
        menu = menu[:menu.index(end)]
        assert "For how long?" in menu and "For 1 hour" in menu and "Until I resume" in menu
        assert re.search(r"Until the next slot \(.+\)|4 hours, then back to automatic \(.+\)", menu)
        assert 'name="app" value="news"' in menu and "/screen/show-app?tv=main" in menu
        assert "hold-banner" not in page
    Rotation(app.extensions["library"], configs.load().tv.identity).set_hold(Hold("photos"))
    for path, words in (("/", "Holding Photos until you resume."), ("/tv/main/schedule", "On screen: Photos, until you go back")):
        page = client.get(path, headers=auth()).text
        assert words in page and ">Back to automatic</button>" in page, path
    page = client.get("/tv/main", headers=auth()).text
    assert "<strong>Chosen by hand</strong>" in page and "<strong>Photos</strong>" in page
    assert "Until you resume" in page and "Back to automatic" in page
    # A choice with no end: what comes next is the return to automatic.
    french = {**auth(), "Accept-Language": "fr"}
    assert "<dd>When you go back to automatic</dd>" in client.get("/", headers=auth()).text
    assert "<dd>Quand vous reviendrez à l’automatique</dd>" in client.get("/", headers=french).text
    Rotation(app.extensions["library"], configs.load().tv.identity).set_hold(Hold("photos", datetime(2099, 1, 1, tzinfo=UTC)))
    page = client.get("/tv/main", headers=auth()).text
    assert re.search(r"<strong>\w{3} [^<]+</strong><small>Until</small>", page) and "<small>Then</small>" in page


# The first choice of Show now, on a Monday: News starts at 7:00 on weekdays.
@pytest.mark.parametrize(("clock_time", "french", "english"), [
    # The next slot is within 4 hours: the choice names it.
    (time(5, 0), "Jusqu’au prochain créneau (News à 07:00)", "Until the next slot (News at 7:00 AM)"),
    # Exactly 4 hours away still counts.
    (time(3, 0), "Jusqu’au prochain créneau (News à 07:00)", "Until the next slot (News at 7:00 AM)"),
    # The next slot is further away: the choice says the 4 hours and when they end.
    (time(12, 0), "4 heures, puis retour à l’automatique (jusqu’à 16:00)",
     "4 hours, then back to automatic (until 4:00 PM)"),
])
def test_the_first_show_now_choice_says_when_the_schedule_resumes(site, monkeypatch, clock_time, french, english):
    app, configs, client = site
    paired(app)
    moment = datetime.combine(date(2026, 12, 7), clock_time, ZoneInfo(configs.load().timezone))

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return moment.astimezone(tz) if tz else moment.replace(tzinfo=None)

    monkeypatch.setattr("art_frames.web.datetime", Frozen)
    for headers, words in ((FRENCH, french), (ENGLISH, english)):
        page = html.unescape(client.get("/tv/main", headers={**auth(), **headers}).text)
        choice = re.search(r'value="next-change" checked>([^<]*)</label>', page).group(1)
        assert choice == words


# The Now page's side panel: the label over the value.


def test_a_timed_hold_names_the_plan_at_its_end_on_now_and_schedule(site):
    app, configs, client = site
    paired(app)
    zone = ZoneInfo(configs.load().timezone)
    end = datetime.combine(datetime.now(zone).date() + timedelta(days=1), time(12, 0), zone)
    # Every day at noon a rule shows Photos; Morning shows the rest of the day.
    configs.mutate(lambda raw: raw.update(app_schedule={"default": {"apps": ["morning"]}, "windows": [
        {"apps": ["photos"], "start": "11:00", "end": "13:00", "days": list(range(7))}]}))
    Rotation(app.extensions["library"], configs.load().tv.identity).set_hold(Hold("news", end))
    photos = apps.find("photos", apps.installed()).name
    page = html.unescape(client.get("/tv/main", headers=auth()).text)
    assert re.search(rf"<strong>\w{{3}} 12:00 PM</strong><small>Until</small>", page)
    assert f"<strong>{photos}</strong><small>Then</small>" in page
    page = html.unescape(client.get("/tv/main/schedule", headers=auth()).text)
    assert re.search(rf"On screen: News, until \w{{3}} 12:00 PM, then {photos}\.", page)


def test_an_unpaired_tv_has_no_show_now_and_home_says_how_to_pair(site):
    _, _, client = site
    page = client.get("/", headers=auth()).text
    assert 'class="dropdown show-now"' not in page
    # Home says it once: the health line, with the fix as a button.
    assert page.count("is not paired") == 1 and "Pair Frame 1 to show apps on it" not in page
    # While the setup checklist shows, its Start is the one primary button, so the tile's Pair is outline.
    style = "button outline sm" if "checklist-title" in page else "button sm"
    assert re.search(rf'Frame 1 is not paired</span><a class="{style}" href="[^"]+">Pair Frame 1</a>', page)


def test_show_now_goes_through_the_controller_and_returns_to_its_page(site, monkeypatch):
    app, _, client = site
    calls = []
    monkeypatch.setattr(app.extensions["controller"], "show_app", lambda app_id, until: calls.append((app_id, until)))
    for back, target in (("home", "/?job="), ("schedule", "/tv/main/schedule?job="), ("", "/tv/main?job=")):
        response = post(client, "/screen/show-app?tv=main", {"app": "photos", "hold": "resumed", "back": back})
        assert response.status_code == 302 and response.location.startswith(target), (back, response.location)
    assert response.location.endswith("&view=tv")
    assert calls and all(call == ("photos", None) for call in calls)


def test_resume_returns_to_the_page_it_came_from(site):
    app, configs, client = site
    rotation = Rotation(app.extensions["library"], configs.load().tv.identity)
    for back, target in (("home", "/"), ("schedule", "/tv/main/schedule"), ("", "/tv/main?view=tv")):
        rotation.set_hold(Hold("photos", datetime(2099, 1, 1, tzinfo=UTC)))
        response = post(client, "/screen/resume?tv=main", {"back": back})
        assert response.status_code == 302 and response.location == target, back
    page = client.get("/", headers=auth()).text
    assert "The schedule decides what Frame 1 shows again." in page


# Moved pages and per-card saves elsewhere

def test_the_display_page_moved_to_picture(site):
    _, _, client = site
    response = client.get("/tv/main/display?x=1", headers=auth())
    assert response.status_code == 301 and response.location == "/tv/main/picture?x=1"
    assert client.get("/tv/nope/display", headers=auth()).status_code == 404


def test_mats_save_on_the_picture_page(site):
    _, configs, client = site
    before = configs.load()
    response = post(client, "/tv/main/picture/mats", {"mats": "never"})
    assert response.status_code == 302 and response.location.endswith("/tv/main/picture#mats")
    after = configs.load()
    assert after.mats == "never" and after.model_dump(exclude={"mats"}) == before.model_dump(exclude={"mats"})
    post(client, "/tv/main/picture/mats", {"mats": "sometimes"})
    assert configs.load().mats == "never"


def test_old_settings_anchors_point_to_their_new_pages(site):
    _, _, client = site
    page = client.get("/tv/main/settings", headers=auth()).text
    moves = re.search(r"data-hash-moves='([^']+)'", page).group(1)
    for anchor, target in (("app-schedule", "/tv/main/schedule"), ("wake", "/tv/main/schedule#wake-form"),
                           ("mats", "/tv/main/picture#mats"), ("artwork", "#artwork")):
        assert f'"{anchor}": "' in moves and target in moves


def test_tv_settings_saves_only_the_name_and_connection(site):
    _, configs, client = site
    before = configs.load()
    response = post(client, "/tv/main/settings", {"tv_name": "Living Room", "tv_ip": "192.168.1.148",
                                                  "tv_mac": "", "broadcast": ""})
    assert response.status_code == 302 and response.location.endswith("/tv/main/settings#connection")
    after = configs.load()
    assert (after.tv_name, after.tv.ip, after.tv.broadcast) == ("Living Room", "192.168.1.148", "255.255.255.255")
    assert after.app_schedule == before.app_schedule and after.wake == before.wake and after.mats == before.mats


def test_tv_settings_keeps_the_typed_values_on_an_error(site):
    _, configs, client = site
    before = configs.load()
    response = post(client, "/tv/main/settings", {"tv_name": "Den", "tv_ip": "not an address", "tv_mac": ""})
    assert response.status_code == 400
    assert 'value="Den"' in response.text and 'value="not an address"' in response.text
    assert configs.load() == before


def test_household_cards_save_only_their_part(site):
    _, configs, client = site
    before = configs.load()
    response = post(client, "/household/refresh", {"refresh": "30"})
    assert response.status_code == 302 and "#refresh" in response.location
    after = configs.load()
    assert after.site.refresh_minutes == 30
    assert after.model_dump(exclude={"site"}) == before.model_dump(exclude={"site"})
    response = post(client, "/household/refresh", {"refresh": "nope"})
    assert response.status_code == 400 and configs.load().site.refresh_minutes == 30
    response = post(client, "/household/artwork", {"order": "sequential", "change_at": "05:00"})
    assert response.status_code == 302
    assert post(client, "/household/museums", {"sources": ["met"]}).status_code == 302
    art = configs.load().art
    assert (art.enabled, art.order, art.change_at, art.sources) == (False, "sequential", "05:00", ["met"])
    assert configs.load().site == after.site.model_copy(update={"refresh_minutes": 30})


def test_household_page_has_one_card_per_job(site):
    _, _, client = site
    response = client.get("/household", headers=auth())
    assert response.status_code == 200
    for card in ("timezone", "refresh", "artwork", "website", "museum-sources"):
        assert f'id="{card}"' in response.text
    assert "Ready selector and page data. For custom websites." in response.text and "Website build folder" not in response.text


# Days with their own plan

def test_customize_gives_the_picked_days_their_own_plan(site):
    _, configs, client = site
    plan(configs, [block("news", "07:00", "10:00")], days={"mon": {"blocks": []}})
    # Started from Saturday: Saturday and Sunday are picked. Monday has its own plan already: it can't be picked.
    form = editor(client.get("/tv/main/schedule?day=sat", headers=auth()).text, "customize")
    assert 'name="days" value="5" checked' in form and 'name="days" value="6" checked' in form
    assert 'name="days" value="0"  disabled' in form and 'name="days" value="2" >' in form
    # Started from a weekday: only that day.
    form = editor(client.get("/tv/main/schedule?day=tue", headers=auth()).text, "customize")
    assert 'name="days" value="1" checked' in form and 'value="5" checked' not in form
    # A day that has its own plan already keeps it.
    response = post(client, "/tv/main/schedule/sat/customize",
                    {"days_shown": "1", "days": ["0", "5", "6"], "schedule_version": version(client)})
    assert response.status_code == 302 and response.location.endswith("/tv/main/schedule?day=sat#timeline")
    week = configs.load().app_schedule.week
    assert week.days["sat"] == week.days["sun"] == week.default and week.days["mon"].blocks == []
    assert "have their own plan now." in client.get(response.location, headers=auth()).text
    # No day picked: nothing changes.
    before = configs.load()
    response = post(client, "/tv/main/schedule/tue/customize", {"days_shown": "1", "schedule_version": version(client)})
    assert response.status_code == 400 and "Pick at least one day." in editor(response.text, "customize")
    assert configs.load() == before


def test_a_days_plan_copies_to_other_days(site):
    _, configs, client = site
    plan(configs, days={"sat": {"blocks": [block("photos", "08:00", "12:00")], "wake": "09:00"}})
    page = html.unescape(client.get("/tv/main/schedule?day=sat", headers=auth()).text)
    assert "Saturday has its own plan." in page and 'name="days" value="5"  disabled' in editor(page, "copy-plan")
    response = post(client, "/tv/main/schedule/sat/copy", {"days": ["5", "6"], "schedule_version": version(client)})
    assert response.status_code == 302 and response.location.endswith("/tv/main/schedule?day=sat#timeline")
    week = configs.load().app_schedule.week
    assert week.days["sun"] == week.days["sat"] and week.day(6).wake == "09:00" and not week.custom(4)
    assert "Copied Saturday's plan to Sunday. Change each day on its own." in html.unescape(
        client.get(response.location, headers=auth()).text)
    assert "Later changes apply to one day only." in html.unescape(editor(page, "copy-plan"))
    response = post(client, "/tv/main/schedule/sat/copy", {"days": ["5"], "schedule_version": version(client)})
    assert response.status_code == 400 and "Pick at least one other day." in response.text
    # Only a day with its own plan copies it.
    response = post(client, "/tv/main/schedule/mon/copy", {"days": ["1"], "schedule_version": version(client)})
    assert response.status_code == 302 and not configs.load().app_schedule.week.custom(1)


def test_the_page_opens_on_today_when_today_has_its_own_plan(site):
    _, configs, client = site
    today = datetime.now(UTC).strftime("%a").lower()
    plan(configs)
    assert re.search(r'day=every#timeline" aria-current="page">Every day',
                     client.get("/tv/main/schedule", headers=auth()).text)
    plan(configs, days={today: {"blocks": [block("photos", "08:00", "12:00")]}})
    page = client.get("/tv/main/schedule", headers=auth()).text
    assert re.search(rf'day={today}#timeline" aria-current="page">', page)
    # The Every day tab still opens every day's plan.
    page = client.get("/tv/main/schedule?day=every", headers=auth()).text
    assert re.search(r'day=every#timeline" aria-current="page">Every day', page)


def test_a_note_says_once_that_apps_take_turns_at_one_speed(site):
    _, configs, client = site
    configs.mutate(lambda raw: raw.update(app_schedule={"windows": [
        {"apps": ["news", "photos"], "swap_seconds": 120, "start": "07:00", "end": "09:00"},
        {"apps": ["news", "photos"], "swap_seconds": 600, "start": "18:00", "end": "20:00"}]}))
    note = "Your older time rules used different speeds. Layouts now take turns at one speed on every day: every 2 min."
    page = client.get("/tv/main/schedule", headers=auth()).text
    assert note in page
    assert re.search(r'class="turns-note-actions"><a href="#turns">Change</a>', page)
    response = post(client, "/tv/main/schedule/turns-note", {"day": "every"})
    assert response.status_code == 302 and configs.load().app_schedule.turns_note is False
    assert note not in client.get("/tv/main/schedule", headers=auth()).text


def test_the_turns_line_shows_only_where_apps_take_turns(site):
    _, configs, client = site
    plan(configs, [block("news", "07:00", "10:00")])
    assert "take turns every" not in client.get("/tv/main/schedule", headers=auth()).text
    # A saved rest-of-the-time list from an older version is ignored: it never makes apps take turns.
    configs.mutate(lambda raw: raw["app_schedule"].update(default={"apps": ["morning", "photos"]}))
    assert "take turns every" not in client.get("/tv/main/schedule", headers=auth()).text
    plan(configs, [block("news", "07:00", "10:00"), block("photos", "09:00", "11:00")])
    page = client.get("/tv/main/schedule", headers=auth()).text
    assert "Where two or more layouts share a time, they take turns every 5 min." in page


def test_a_day_takes_at_most_24_blocks_from_the_page(site):
    _, configs, client = site
    plan(configs, [block("news", f"{hour:02d}:00", f"{hour:02d}:30") for hour in range(24)])
    response = post(client, "/tv/main/schedule/every/blocks",
                    {"app": "photos", "start": "08:00", "end": "09:00", "schedule_version": version(client)})
    assert response.status_code == 400
    assert "This day has 24 blocks. Use at most 24. Remove a block first." in response.text
    assert len(configs.load().app_schedule.week.default.blocks) == 24


def test_a_block_moves_only_to_an_installed_app(site):
    _, configs, client = site
    plan(configs, [block("news", "07:00", "10:00")])
    response = post(client, "/tv/main/schedule/every/blocks/0",
                    {"app": "gone", "start": "07:00", "end": "10:00", "schedule_version": version(client)})
    assert response.status_code == 400 and "Choose an installed layout." in editor(response.text, "block-0")
    assert [item.app for item in configs.load().app_schedule.week.default.blocks] == ["news"]
    response = post(client, "/tv/main/schedule/every/blocks/0",
                    {"app": "photos", "start": "07:00", "end": "10:00", "schedule_version": version(client)})
    assert response.status_code == 302
    assert [item.app for item in configs.load().app_schedule.week.default.blocks] == ["photos"]


# Artwork blocks

def marines(app, works=True):
    """A playlist, with one work unless `works` is False."""
    library = app.extensions["library"]
    playlist_id = library.add_playlist("Marines", None)
    if works:
        output = io.BytesIO()
        Image.new("RGB", (640, 360), "#123456").save(output, "JPEG")
        library.add_to_playlist(playlist_id, [library.add(output.getvalue(), title="Sea")])
    return playlist_id


def saved_blocks(configs):
    return [block.model_dump() for block in configs.load().app_schedule.week.default.blocks]


def block_text(page, index):
    """What is written on a block of the timeline."""
    return html.unescape(re.search(rf'data-block="{index}".*?<span class="block-text">([^<]*)</span>', page).group(1))


@pytest.mark.parametrize("choice, name", [("selection", "My selection"), ("discovery", "Discovery"),
                                          ("playlist", "Marines")])
def test_a_playlist_is_added_moved_and_changed(site, choice, name):
    app, configs, client = site
    playlist_id = marines(app)
    source = playlist_id if choice == "playlist" else choice
    stored = {"app": "artwork", "source": source}
    plan(configs)
    page = client.get("/tv/main/schedule", headers=auth()).text
    assert choices(editor(page, "add-moment"))["Artwork"] == [("artwork:selection", "My selection"),
                                                             ("artwork:discovery", "Discovery"),
                                                             (f"artwork:{playlist_id}", "Marines")]
    assert "Everything that plays" not in page

    response = post(client, "/tv/main/schedule/every/blocks", {
        "show": f"artwork:{source}", "start": "18:00", "end": "20:00", "schedule_version": version(client)})
    assert response.status_code == 302
    assert saved_blocks(configs) == [{"start": "18:00", "end": "20:00", **stored}]
    page = client.get(response.location, headers=auth()).text
    assert f"Added {name}, 6:00 to 8:00 PM." in html.unescape(page)
    assert block_text(page, 0) == name and ("6:00–8:00 PM", name) in moments(page)
    assert picked(editor(page, "block-0")) == f"artwork:{source}"

    # Moving it (the drag posts the editor's form), then a form without a choice: the source stays.
    for data in ({"show": f"artwork:{source}"}, {}):
        response = post(client, "/tv/main/schedule/every/blocks/0",
                        {**data, "start": "19:00", "end": "21:00", "schedule_version": version(client)})
        assert response.status_code == 302
        assert saved_blocks(configs) == [{"start": "19:00", "end": "21:00", **stored}]

    # An existing moment changes to a layout, then back to a playlist.
    for show, saved in (("news", {"app": "news"}), ("artwork:selection", {"app": "artwork", "source": "selection"})):
        post(client, "/tv/main/schedule/every/blocks/0",
             {"show": show, "start": "19:00", "end": "21:00", "schedule_version": version(client)})
        assert saved_blocks(configs) == [{"start": "19:00", "end": "21:00", **saved}]
    post(client, "/tv/main/schedule/every/blocks/0/delete", {"schedule_version": version(client)})
    assert saved_blocks(configs) == []


def test_an_older_artwork_block_keeps_no_source_until_it_is_changed(site):
    app, configs, client = site
    marines(app)
    plan(configs, [{"app": "artwork", "start": "07:00", "end": "09:00"}])
    page = client.get("/tv/main/schedule", headers=auth()).text
    form = editor(page, "block-0")
    # Only this block's editor offers what it already is.
    assert picked(form) == "artwork:" and choices(form)["Artwork"][0] == ("artwork:", "Continuous artwork")
    assert 'value="artwork:"' not in editor(page, "add-moment") and "Everything that plays" not in page
    post(client, "/tv/main/schedule/every/blocks/0",
         {"show": "artwork:", "start": "08:00", "end": "10:00", "schedule_version": version(client)})
    assert saved_blocks(configs) == [{"app": "artwork", "start": "08:00", "end": "10:00"}]


def test_the_sentence_knows_what_follows(site):
    app, configs, client = site
    playlist_id = marines(app)
    plan(configs, [block("news", "07:00", "10:00"), {"app": "artwork", "start": "11:00", "end": "12:00"}],
         days={"tue": {"blocks": [block("photos", "00:00", "01:00")], "wake": None},
               "mon": {"blocks": [], "wake": None}})
    page = client.get("/tv/main/schedule?day=every", headers=auth()).text
    data = moment_data(page)
    assert data["rest"] == "My selection" and data["several"] is False and data["midnight"] is None
    assert data["moments"] == [
        {"index": 0, "name": "News", "start": "07:00", "end": "10:00", "artwork": False, "source": ""},
        {"index": 1, "name": "Continuous artwork", "start": "11:00", "end": "12:00", "artwork": True, "source": ""}]
    assert 'data-summary' in editor(page, "add-moment") and 'data-summary' in editor(page, "block-0")
    # A day with its own plan is followed by the next day's.
    data = moment_data(client.get("/tv/main/schedule?day=mon", headers=auth()).text)
    assert [item["name"] for item in data["midnight"]] == ["Photos"]
    configs.mutate(lambda raw: raw["art"].update(daily_sources=["selection", playlist_id]))
    data = moment_data(client.get("/tv/main/schedule?day=every", headers=auth()).text)
    assert data["rest"] == "My selection and Marines" and data["several"] is True


def test_a_link_from_another_page_picks_its_layout(site):
    _, configs, client = site
    plan(configs)
    page = client.get("/tv/main/schedule?show=photos", headers=auth()).text
    assert picked(editor(page, "add-moment")) == "photos"


def test_an_artwork_block_refuses_a_missing_playlist_and_a_shared_time(site):
    _, configs, client = site
    plan(configs, [{"app": "artwork", "start": "07:00", "end": "09:00", "source": "selection"}])
    before = configs.load()
    for data, text in (({"show": "artwork:00000000-0000-0000-0000-000000000000", "start": "10:00", "end": "11:00"},
                        "Choose My selection or a playlist."),
                       ({"show": "artwork:selection", "start": "08:00", "end": "10:00"},
                        "Two Artwork blocks cannot share a time. My selection is already set, 7:00 to 9:00 AM.")):
        response = post(client, "/tv/main/schedule/every/blocks", {**data, "schedule_version": version(client)})
        assert response.status_code == 400 and text in editor(response.text, "add-moment"), text
    assert configs.load() == before


def test_an_artwork_block_and_a_layout_take_turns_and_an_empty_playlist_says_so(site):
    app, configs, client = site
    playlist_id = marines(app, works=False)
    plan(configs, [block("news", "07:00", "10:00"),
                   {"app": "artwork", "start": "09:00", "end": "11:00", "source": playlist_id}])
    page = client.get("/tv/main/schedule", headers=auth()).text
    assert block_text(page, 1) == "Marines (empty)"
    assert "Takes turns with Marines (empty)" in page
    assert "Nothing is in this playlist yet, so My selection shows." in editor(page, "block-1")
    assert (f"artwork:{playlist_id}", "Marines (empty)") in choices(editor(page, "add-moment"))["Artwork"]


def test_the_timeline_takes_artwork_blocks_without_any_layout(tmp_path, monkeypatch):
    monkeypatch.setattr(apps, "usable", lambda cfg: [])
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    configs, client = app.extensions["configs"], app.test_client()
    page = client.get("/tv/main/schedule", headers=auth()).text
    assert band(page) == "Continuous: My selection"
    assert choices(editor(page, "add-moment")) == {"Artwork": [("artwork:selection", "My selection"),
                                                              ("artwork:discovery", "Discovery")]}
    response = post(client, "/tv/main/schedule/every/blocks", {
        "app": "artwork", "source": "selection", "start": "18:00", "end": "20:00",
        "schedule_version": version(client)})
    assert response.status_code == 302
    page = client.get("/tv/main/schedule", headers=auth()).text
    assert block_text(page, 0) == "My selection" and ("6:00–8:00 PM", "My selection") in moments(page)
    assert post(client, "/tv/main/schedule/every/blocks/0/delete",
                {"schedule_version": version(client)}).status_code == 302
    assert saved_blocks(configs) == []


def test_a_custom_website_has_artwork_blocks_only(site):
    _, configs, client = site
    plan(configs, [block("news", "07:00", "10:00"),
                   {"app": "artwork", "start": "11:00", "end": "12:00"},
                   {"app": "artwork", "start": "18:00", "end": "20:00", "source": "selection"}])
    configs.mutate(lambda raw: raw["site"].update(path="my-site"))
    page = client.get("/tv/main/schedule", headers=auth()).text
    assert list(choices(editor(page, "add-moment"))) == ["Artwork"] and band(page) == "Custom page"
    # Only a block that names its works takes the screen from the website.
    assert moments(page) == [("11:00 AM–12:00 PM", "Continuous artwork"), ("6:00–8:00 PM", "My selection")]


def test_a_template_preview_names_the_artwork_blocks(site):
    app, configs, client = site
    plan(configs, [{"app": "artwork", "start": "18:00", "end": "20:00", "source": marines(app)}])
    page = html.unescape(client.get("/tv/main/plans?plan=art", headers=auth()).text)
    assert "Marines" in page and "artwork " not in page.split("Marines")[0][-80:]


# « Continuous artwork »: the first card to set, and the banner of a choice by hand.

def continuous(page):
    return re.search(r'<section[^>]*id="rest-of-time".*?</section>', page, re.S).group()


def shown(client, headers=ENGLISH):
    return html.unescape(client.get("/tv/main/schedule", headers={**auth(), **headers}).text)


def test_continuous_artwork_comes_first_and_replaces_what_changes(site):
    _, configs, client = site
    plan(configs, [block("news", "07:00", "10:00")])
    for headers, title, rhythm in ((ENGLISH, "Continuous artwork", "New artwork"),
                                   (FRENCH, "Œuvres en continu", "Nouvelle œuvre")):
        page = shown(client, headers)
        card = continuous(page)
        assert title in card and rhythm in card
        assert page.index('class="schedule-now"') < page.index('id="rest-of-time"') < page.index('class="tabs day-tabs"')
        assert "what-changes" not in page and "play-order" not in page
        assert "What changes" not in page and "Ce qui change" not in page
        assert "First what you choose" not in page and "D’abord le choix" not in page
        assert "redrawn" not in page and "redessinée" not in page


@pytest.mark.parametrize(("change_every", "english", "french"), [
    ("day", "every day at 12:00 AM", "chaque jour à 00:00"),
    ("1h", "every hour", "chaque heure"),
    ("3h", "every 3 h", "toutes les 3 h"),
])
def test_the_card_says_how_often_the_artwork_changes_and_links_to_it(site, change_every, english, french):
    _, configs, client = site
    plan(configs)
    configs.mutate(lambda raw: raw["art"].update(change_every=change_every))
    for headers, words in ((ENGLISH, english), (FRENCH, french)):
        row = re.search(r'<a class="rhythm-row" href="/household[^"]*#artwork">.*?</a>', continuous(shown(client, headers)), re.S)
        assert row and words in row.group()


def test_a_source_row_says_a_state_only_when_it_helps(site):
    app, _, client = site
    plain = app.extensions["library"].add_playlist("Marines")
    card = continuous(shown(client))
    for source in ("selection", plain):
        row = re.search(rf'id="rest-{source}".*?</li>', card, re.S).group()
        assert 'role="switch"' in row and " · " not in row


def test_the_card_warns_only_when_artwork_is_off_or_missing(site, image_bytes):
    app, configs, client = site
    assert "No artwork is included yet." in continuous(shown(client))
    app.extensions["library"].add(image_bytes, title="Piece")
    card = continuous(shown(client))
    assert "No artwork is included yet." not in card and "Artwork is off" not in card
    configs.mutate(lambda raw: raw["art"].update(enabled=False))
    assert "Artwork is off, so the TV shows a plain frame." in continuous(shown(client))


def test_the_strip_names_what_rotates_in_the_free_hours(site):
    app, configs, client = site
    plan(configs)
    flowers = app.extensions["library"].add_playlist("Flowers")
    configs.mutate(lambda raw: raw["art"].update(daily_sources=["selection", flowers]))
    assert band(shown(client)) == "Continuous: My selection and Flowers, taking turns"
    assert band(shown(client, FRENCH)) == "En continu : Ma sélection et Flowers, à tour de rôle"
    assert "rest of the time" not in shown(client).lower() and "reste du temps" not in shown(client, FRENCH).lower()


def banner(page):
    return re.search(r'class="alert banner hold-banner".*?</form>', page, re.S).group()


def test_the_banner_names_what_is_on_until_when_and_what_follows(site):
    app, configs, client = site
    plan(configs)
    library = app.extensions["library"]
    rotation = Rotation(library, configs.load().tv.identity)
    rotation.set_hold(Hold("photos"))
    page = shown(client)
    assert "On screen: Photos, until you go back to automatic, then My selection." in banner(page)
    assert 'class="schedule-now"' not in page and ">Back to automatic</button>" in banner(page)
    assert "À l’écran : Photos, " in banner(shown(client, FRENCH))
    assert ", puis Ma sélection." in banner(shown(client, FRENCH))
    marine = library.add_playlist("Marines")
    zone = ZoneInfo(configs.load().timezone)
    end = datetime.combine(datetime.now(zone).date() + timedelta(days=1), time(12, 0), zone)
    plan(configs, [block("news", "11:00", "13:00")])
    rotation.set_hold(Hold(apps.ARTWORK.id, end, playlist_id=marine))
    assert re.search(r"On screen: playlist Marines, until \w{3} 12:00 PM, then News\.", banner(shown(client)))


def origin(card, source):
    """The line under one source's name in the Continuous artwork card."""
    row = re.search(rf'id="rest-{source}".*?</li>', card, re.S).group()
    found = re.search(r'<p class="small playing-origin">(.*?)</p>', row, re.S)
    return " ".join(re.sub(r"<[^>]+>", "", found.group(1)).split())


def test_each_continuous_source_says_where_its_works_come_from(site):
    app, _, client = site
    library = app.extensions["library"]
    by_hand, keywords, fed, dated = (library.add_playlist(name) for name in ("Hand", "Fir", "Venice", "Xmas"))
    search = library.add_search("fir", [], {"query": "fir"})
    library.update_playlist(keywords, "Fir", None, [search])
    library.follow_explorer(fed, ["collection:venice"])
    library.update_playlist(dated, "Xmas", ((12, 1), (1, 6)), [])
    library.set_playlist_stopped(dated, True)
    for headers, kept, itself, chosen, stopped in (
            (ENGLISH, "Only the works you kept", "Fills by itself", "Works chosen by hand", "Stopped"),
            (FRENCH, "Seulement les œuvres que vous avez gardées", "Se remplit seule", "Œuvres choisies à la main",
             "Arrêtée")):
        card = continuous(shown(client, headers))
        assert origin(card, "selection") == kept
        assert origin(card, keywords) == itself and origin(card, fed) == itself
        assert origin(card, by_hand) == chosen
        # The state stays beside it.
        assert origin(card, dated).startswith(f"{chosen} · {stopped}")


def test_the_now_banner_says_continuous_artwork_in_the_free_hours(site):
    app, configs, client = site
    plan(configs)
    for headers, words in ((ENGLISH, "Continuous artwork"), (FRENCH, "Œuvres en continu")):
        page = html.unescape(client.get("/tv/main", headers={**auth(), **headers}).text)
        assert words in re.search(r'id="now-playing".*?</section>', page, re.S).group()


def test_no_page_calls_the_continuous_artwork_the_old_way(site):
    app, _, client = site
    app.extensions["library"].add_playlist("Marines")
    pages = ("/", "/tv/main", "/tv/main/schedule", "/tv/main/plans", "/playlists", "/household", "/apps")
    for headers in (ENGLISH, FRENCH):
        for path in pages:
            page = html.unescape(client.get(path, headers={**auth(), **headers}).text).lower()
            for old in ("rest of the time", "reste du temps", "what plays", "ce qui tourne", "tout ce qui tourne",
                        "everything that plays"):
                assert old not in page, (path, old)


@pytest.mark.parametrize("path", ["/playlists", "/household"])
def test_the_other_pages_say_continuous_artwork(site, path):
    app, _, client = site
    app.extensions["library"].add_playlist("Marines")
    for headers, words in ((ENGLISH, "continuous artwork"), (FRENCH, "œuvres en continu")):
        assert words in html.unescape(client.get(path, headers={**auth(), **headers}).text).lower()
