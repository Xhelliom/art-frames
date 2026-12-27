"""The Now page's banner: the mode, what plays and why, and what changes next, each read on its own."""

import html
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from test_app_schedule import (
    rest,
    three_apps,  # noqa: F401  (a fixture)
)
from test_health_page import identity, paired
from test_now_page import sent, site  # noqa: F401  (a fixture)
from test_playlists import around_today, on_artwork, picture, playlist  # noqa: F401  (fixtures)
from test_web import PASSWORD, auth

from art_frames import apps, artwork
from art_frames.rotation import Hold, Rotation
from art_frames.web import create_app

FRENCH = {"Accept-Language": "fr"}


@pytest.fixture
def app_with_art(tmp_path, on_artwork):  # noqa: F811
    app = create_app(tmp_path / "art", password=PASSWORD, testing=True)
    library = app.extensions["library"]
    library.add(picture(), title="Mine")
    return app, app.test_client(), library


def read(client, headers=None):
    return html.unescape(client.get("/tv/main", headers={**auth(), **(headers or {})}).text)


def banner(page):
    assert page.count('id="now-playing"') == 1
    return re.search(r'<section[^>]*id="now-playing".*?</section>', page, re.S).group()


def words(block):
    return " ".join(re.sub(r"<[^>]+>", " ", block).split())


def parts(block):
    """What the banner says, part by part. Every part but a note comes with a pictogram."""
    def one(pattern):
        found = re.search(pattern, block, re.S)
        return found.group(1) if found else ""

    mode = one(r'<p class="now-banner-mode">(.*?)</p>')
    row = one(r'<div class="now-banner-row">(.*?)</div>')
    cells = re.findall(r'<div class="now-banner-cell">(.*?)</div>', block, re.S)
    for part in (mode, row, *cells):
        assert "<svg" in part, part
    def pair(part):
        return tuple(words(found) for found in re.findall(r"<(?:strong|small)>(.*?)</(?:strong|small)>", part, re.S))

    what = pair(row)
    return {"mode": words(mode), "what": what[0], "why": what[1] if len(what) > 1 else "",
            "cells": [pair(cell) for cell in cells],
            "notes": [words(note) for note in re.findall(r'<p class="now-banner-note">(.*?)</p>', block, re.S)]}


def said(client, headers=None):
    return parts(banner(read(client, headers)))


def hold(app, value):
    Rotation(app.extensions["library"], identity(app)).set_hold(value)


def soon(app):
    return datetime.now(ZoneInfo(app.extensions["configs"].load().timezone)) + timedelta(hours=1)


def test_automatic_says_what_plays_why_and_the_next_changes(site):  # noqa: F811
    app, library, client = site
    paired(library)
    sent(app)
    app.extensions["configs"].mutate(lambda raw: raw.update(app_schedule=rest("news", "photos", swap=600)))
    cfg = app.extensions["configs"].load()
    now = datetime.now(ZoneInfo(cfg.timezone))
    plan = app.extensions["displays"].get("main").controller.plan(cfg, now, apps.installed())
    Rotation(library, identity(app)).record_shown(plan, "news", now)
    block = banner(read(client))
    found = parts(block)
    assert found["mode"] == "Automatic" and found["what"] == "News" and "At set times" in found["why"]
    assert found["cells"][0][1].startswith("Switches to Photos at ") and "data-countdown=" in block
    assert "<form" not in block  # nothing is held, so nothing to undo
    assert re.search(r'href="/tv/main/schedule"', block)
    french = said(client, FRENCH)
    assert french["mode"] == "Automatique" and french["what"] == "News" and "À heures fixes" in french["why"]


def test_automatic_names_the_artwork_s_playlist_and_when_it_changes(app_with_art):
    app, client, library = app_with_art
    playlist_id, _ = playlist(library, "Marines", None, works=1)
    app.extensions["configs"].mutate(lambda raw: raw["art"].update(daily_sources=[playlist_id]))
    found = said(client)
    assert found["what"] == "Marines" and found["why"].startswith("Planned, not on screen yet · Playlist")
    assert "At set times" not in found["why"]
    value, label = found["cells"][0]
    assert re.fullmatch(r"\w+ 12:00 AM", value) and label == "Next artwork"
    french = said(client, FRENCH)
    assert french["cells"][0][0].endswith("00:00") and french["cells"][0][1] == "Prochaine œuvre"
    assert french["why"].startswith("Prévu, pas encore à l’écran")


def test_without_a_playlist_the_work_comes_from_my_selection(app_with_art):
    _, client, _ = app_with_art
    block = banner(read(client))
    assert parts(block)["what"] == "My selection" and "Mine" not in words(block)  # its title is under the picture
    assert said(client, FRENCH)["what"] == "Ma sélection"


def test_a_playlist_switched_off_today_is_still_named_while_its_work_shows(app_with_art):
    app, client, library = app_with_art
    playlist_id, _ = playlist(library, "Marines", None, works=1)
    app.extensions["configs"].mutate(lambda raw: raw["art"].update(daily_sources=[playlist_id]))
    assert said(client)["what"] == "Marines"
    app.extensions["configs"].mutate(lambda raw: raw["art"].update(daily_sources=["selection"]))
    assert said(client)["what"] == "Marines"  # its work stays until the next change


def test_a_season_says_until_which_day(app_with_art):
    _, client, library = app_with_art
    period, end = around_today(app_with_art[0])
    playlist(library, period=period, works=1)
    found = said(client)
    assert found["what"] == "Noël" and f"Alone until {end.strftime('%B')} {end.day}" in found["why"]
    assert f"Seule jusqu’au {end.day}" in said(client, FRENCH)["why"]


def test_a_playlist_that_showed_nothing_is_not_what_plays(app_with_art):
    app, client, library = app_with_art
    period, _ = around_today(app)
    playlist_id, _ = playlist(library, period=period)  # nothing in it yet
    for held in (False, True):
        if held:
            hold(app, Hold(apps.ARTWORK_ID, playlist_id=playlist_id))
        for headers, mine, waits in ((None, "My selection", "Nothing is ready in the playlist Noël yet"),
                                     (FRENCH, "Ma sélection", "Rien n’est encore prêt dans la playlist Noël")):
            found = said(client, headers)
            assert found["what"] == mine and "Noël" not in found["why"]
            assert any(waits in note for note in found["notes"])


def test_a_held_layout_says_until_when_and_what_follows(site):  # noqa: F811
    app, library, client = site
    paired(library)
    hold(app, Hold("news", soon(app)))
    block = banner(read(client))
    found = parts(block)
    assert found["mode"] == "Chosen by hand" and found["what"] == "News" and found["why"] == "It stays on screen"
    (until, label), (then, after) = found["cells"]
    assert label == "Until" and re.search(r"\d:\d\d", until) and (then, after) == ("Morning", "Then")
    assert 'action="/screen/resume?tv=main"' in block and ">Back to automatic</button>" in block
    french = banner(read(client, FRENCH))
    found = parts(french)
    assert found["mode"] == "Choisi à la main" and found["why"] == "Elle reste à l’écran"
    assert [label for _, label in found["cells"]] == ["Jusqu’à", "Ensuite"]
    assert ">Revenir à l’automatique</button>" in french


def test_a_held_artwork_and_playlist_are_named(app_with_art):
    app, client, library = app_with_art
    art_id = library.add(picture(), title="Impression")
    hold(app, Hold(apps.ARTWORK_ID, soon(app), art_id=art_id))
    block = banner(read(client))
    assert parts(block)["what"] == "One artwork" and "Impression" not in words(block)
    assert said(client, FRENCH)["what"] == "Une œuvre"
    playlist_id, _ = playlist(library, "Marines", None, works=1)
    hold(app, Hold(apps.ARTWORK_ID, playlist_id=playlist_id))
    block = banner(read(client))
    found = parts(block)
    assert found["what"] == "Marines" and found["why"] == "Playlist"
    assert found["cells"] == [("No end time", "Until you resume")]
    assert ">Back to automatic</button>" in block


def test_the_state_is_written_only_once(site):  # noqa: F811
    app, library, client = site
    paired(library)
    sent(app)
    for held in (False, True):
        if held:
            hold(app, Hold("news"))
        page = re.search(r"<main.*</main>", read(client), re.S).group()
        page = re.sub(r"<(details|dialog)\b.*?</\1>", "", page, flags=re.S)  # menus offer choices, not state
        assert "now-caption" not in page and "hold-banner" not in page and 'id="now-playlist"' not in page
        for label in (">Why</p>", ">Playlist</p>", ">Next</p>", "Showing "):
            assert label not in page, label
        assert page.count("Chosen by hand") == int(held)
        assert page.count("/screen/resume") == int(held)


def test_a_tv_without_installed_layouts_has_the_banner_too(tmp_path):
    app = create_app(tmp_path / "art", password=PASSWORD, testing=True)
    client, library = app.test_client(), app.extensions["library"]
    library.add(picture(), title="Mine")
    playlist_id, _ = playlist(library, "Marines", None, works=1)
    app.extensions["configs"].mutate(lambda raw: raw["art"].update(daily_sources=[playlist_id]))
    found = said(client)
    assert found["mode"] == "Automatic" and found["what"] == "Starter page"
    assert "Planned, not on screen yet" in found["why"] and "redrawn every 15 min" in found["why"]
    assert found["cells"] == [("No change planned",)]
    app.extensions["configs"].mutate(lambda raw: raw["site"].update(providers=["art"]))
    found = said(client)
    assert found["what"] == "Marines" and "Continuous artwork" in found["why"]
    assert found["cells"][0][1] == "Next artwork"
    assert "Œuvres en continu" in said(client, FRENCH)["why"]
    hold(app, Hold(apps.ARTWORK_ID, soon(app), art_id=library.add(picture(), title="Impression")))
    assert said(client)["cells"][1] == ("Marines", "Then")


def test_after_a_choice_that_ends_outside_a_block_the_artworks_come_back_by_name(app_with_art):
    app, client, library = app_with_art
    art_id = library.add(picture(), title="Impression")
    hold(app, Hold(apps.ARTWORK_ID, soon(app), art_id=art_id))
    assert said(client)["cells"][1] == ("My selection", "Then")
    assert said(client, FRENCH)["cells"][1] == ("Ma sélection", "Ensuite")
    playlist_id, _ = playlist(library, "Marines", None, works=1)
    app.extensions["configs"].mutate(lambda raw: raw["art"].update(daily_sources=["selection", playlist_id]))
    assert said(client)["cells"][1] == ("My selection and Marines", "Then")


def test_a_choice_that_ends_on_an_artwork_block_names_its_playlist(site):  # noqa: F811
    app, library, client = site
    paired(library)
    playlist_id, _ = playlist(library, "Marines", None, works=1)
    schedule = rest("morning")
    for block in schedule["week"]["default"]["blocks"]:
        block.update(app=apps.ARTWORK_ID, source=playlist_id)
    app.extensions["configs"].mutate(lambda raw: raw.update(app_schedule=schedule))
    hold(app, Hold("news", soon(app)))
    assert said(client)["cells"][1] == ("Marines", "Then")


def test_show_now_marks_what_was_chosen_by_hand(site):  # noqa: F811
    app, library, client = site
    paired(library)
    art_id = library.add(picture(), title="Impression")
    playlist_id, _ = playlist(library, "Marines", None, works=1)

    def marked():
        found = re.search(r'<section class="card show-block".*?</section>', read(client), re.S).group()
        return [re.search(r'value="([^"]*)"', tag).group(1)
                for tag in re.findall(r"<button[^>]*>", found) if 'aria-current="true"' in tag]

    assert marked() == []
    for held, value in ((Hold("news"), "news"), (Hold(apps.ARTWORK_ID, art_id=art_id), art_id),
                        (Hold(apps.ARTWORK_ID, playlist_id=playlist_id), playlist_id)):
        hold(app, held)
        assert marked() == [value]
