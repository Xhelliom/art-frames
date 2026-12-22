"""The Now page's status banner: one line for what plays, why, until when and what comes next."""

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

from art_frames import apps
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
    return re.search(r'<div[^>]*id="now-playing".*?</div>', page, re.S).group()


def words(block):
    return " ".join(re.sub(r"<[^>]+>", " ", block).split())


def hold(app, value):
    Rotation(app.extensions["library"], identity(app)).set_hold(value)


def soon(app):
    return datetime.now(ZoneInfo(app.extensions["configs"].load().timezone)) + timedelta(hours=1)


def test_automatic_says_what_plays_where_it_comes_from_and_the_next_change(site):  # noqa: F811
    app, library, client = site
    paired(library)
    sent(app)
    app.extensions["configs"].mutate(lambda raw: raw.update(app_schedule=rest("news", "photos", swap=600)))
    cfg = app.extensions["configs"].load()
    now = datetime.now(ZoneInfo(cfg.timezone))
    plan = app.extensions["displays"].get("main").controller.plan(cfg, now, apps.installed())
    Rotation(library, identity(app)).record_shown(plan, "news", now)
    block = banner(read(client))
    assert "On screen: News · on the schedule" in words(block) and "Automatic" not in words(block)
    assert "Switches to Photos at " in block and "data-countdown=" in block
    assert "<form" not in block  # nothing is held, so nothing to undo
    french = words(banner(read(client, FRENCH)))
    assert "À l’écran : News · au planning" in french


def test_automatic_names_the_artwork_s_playlist_and_when_it_changes(app_with_art):
    app, client, library = app_with_art
    playlist_id, _ = playlist(library, "Marines", None, works=1)
    app.extensions["configs"].mutate(lambda raw: raw["art"].update(daily_sources=[playlist_id]))
    block = banner(read(client))
    assert "· playlist Marines" in words(block) and "on the schedule" not in words(block) and re.search(r"next artwork on \w+ at 12:00 AM", words(block))
    french = words(banner(read(client, FRENCH)))
    assert "· playlist Marines" in french and re.search(r"prochaine œuvre \S+.* à 00:00", french)


def test_without_a_playlist_the_work_comes_from_my_selection(app_with_art):
    _, client, _ = app_with_art
    assert "« Mine » · My selection" in words(banner(read(client))) or "Artwork · My selection" in words(banner(read(client)))
    assert "· Ma sélection" in words(banner(read(client, FRENCH)))


def test_a_playlist_switched_off_today_is_still_named_while_its_work_shows(app_with_art):
    app, client, library = app_with_art
    playlist_id, _ = playlist(library, "Marines", None, works=1)
    app.extensions["configs"].mutate(lambda raw: raw["art"].update(daily_sources=[playlist_id]))
    assert "playlist Marines" in words(banner(read(client)))
    app.extensions["configs"].mutate(lambda raw: raw["art"].update(daily_sources=["selection"]))
    assert "playlist Marines" in words(banner(read(client)))  # its work stays until the next change


def test_a_season_says_until_which_day(app_with_art):
    _, client, library = app_with_art
    period, end = around_today(app_with_art[0])
    playlist(library, period=period, works=1)
    block = words(banner(read(client)))
    assert f"· playlist Noël, alone until {end.strftime('%B')} {end.day}" in block
    assert f"playlist Noël, seule jusqu’au {end.day}" in words(banner(read(client, FRENCH)))


def test_a_playlist_that_showed_nothing_is_not_in_the_title(app_with_art):
    app, client, library = app_with_art
    period, _ = around_today(app)
    playlist_id, _ = playlist(library, period=period)  # nothing in it yet
    for held in (False, True):
        if held:
            hold(app, Hold(apps.ARTWORK_ID, playlist_id=playlist_id))
        for headers, mine, waits in ((None, "My selection", "Nothing is ready in the playlist Noël yet"),
                                     (FRENCH, "Ma sélection", "Rien n’est encore prêt dans la playlist Noël")):
            block = banner(read(client, headers))
            title = words(re.search(r"<strong>(.*?)</strong>", block, re.S).group(1))
            assert "Noël" not in title and mine in title, title
            assert waits in words(block)


def test_a_held_layout_says_chosen_by_hand_and_offers_the_way_back(site):  # noqa: F811
    app, library, client = site
    paired(library)
    hold(app, Hold("news", soon(app)))
    block = banner(read(client))
    assert "On screen: News · chosen by hand" in words(block)
    assert re.search(r"until [^,]+, then the schedule resumes \(Morning\)", words(block))
    assert 'action="/screen/resume?tv=main"' in block and ">Back to automatic</button>" in block
    french = banner(read(client, FRENCH))
    assert "choisi à la main" in french and ">Revenir à l’automatique</button>" in french


def test_a_held_artwork_and_playlist_are_named(app_with_art):
    app, client, library = app_with_art
    art_id = library.add(picture(), title="Impression")
    hold(app, Hold(apps.ARTWORK_ID, soon(app), art_id=art_id))
    assert "On screen: « Impression » · chosen by hand" in words(banner(read(client)))
    playlist_id, _ = playlist(library, "Marines", None, works=1)
    hold(app, Hold(apps.ARTWORK_ID, playlist_id=playlist_id))
    block = banner(read(client))
    assert "On screen: playlist Marines · chosen by hand" in words(block) and "until you resume" in words(block)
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
        assert page.count("chosen by hand") == int(held)
        assert page.count("/screen/resume") == int(held)


def test_a_tv_without_installed_layouts_has_the_banner_too(tmp_path):
    app = create_app(tmp_path / "art", password=PASSWORD, testing=True)
    client, library = app.test_client(), app.extensions["library"]
    library.add(picture(), title="Mine")
    playlist_id, _ = playlist(library, "Marines", None, works=1)
    app.extensions["configs"].mutate(lambda raw: raw["art"].update(daily_sources=[playlist_id]))
    block = words(banner(read(client)))
    assert "Starter page · Automatic" in block and "redrawn every 15 min" in block
    app.extensions["configs"].mutate(lambda raw: raw["site"].update(providers=["art"]))
    block = words(banner(read(client)))
    assert "Artwork · playlist Marines" in block and "next artwork" in block
    hold(app, Hold(apps.ARTWORK_ID, soon(app), art_id=library.add(picture(), title="Impression")))
    assert re.search(r"until [^,]+, then back to automatic", words(banner(read(client))))
