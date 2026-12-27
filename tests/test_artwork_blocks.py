"""A schedule block of the built-in Artwork with its source: "selection" (My works) or a playlist. No network.

Priorities, highest first: a choice by hand, a layout's block, an Artwork block with a named source, the rest.
"""

import base64
import html
import io
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from PIL import Image

from art_frames import apps, artwork, playlists, providers
from art_frames.config import Block, Config, Day
from art_frames.controller import Controller
from art_frames.filters import SearchFilters
from art_frames.rotation import Hold, Rotation
from art_frames.search import Searcher
from art_frames.web import create_app

PASSWORD = "correct horse battery"
AUTH = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}
TV = {"ip": "192.168.1.50", "mac": "AA:BB:CC:DD:EE:FF"}
MONDAY = "2026-12-07"  # inside CHRISTMAS
CHRISTMAS = ((12, 1), (1, 6))
SUMMER = ((7, 1), (7, 31))


def at(clock, day=MONDAY):
    return datetime.fromisoformat(f"{day}T{clock}:00").replace(tzinfo=ZoneInfo("UTC"))


def picture(color="#456789"):
    output = io.BytesIO()
    Image.new("RGB", (640, 360), color).save(output, "JPEG")
    return output.getvalue()


def works_block(source, start="07:00", end="09:00"):
    return {"app": "artwork", "start": start, "end": end, **({"source": source} if source else {})}


def settings(*blocks, **changes):
    """Sequential: outside the blocks My selection shows its oldest work (a playlist's works are in it too)."""
    changes["art"] = {"order": "sequential", **changes.get("art", {})}
    return Config(**{"tv": TV, "app_schedule": {"week": {"default": {"blocks": list(blocks)}}}, **changes})


def add(library, color, title="Work"):
    return library.add(picture(color), title=title)


def playlist(library, name="Marines", period=None, colors=("#112233",)):
    playlist_id = library.add_playlist(name, period)
    ids = [add(library, color, f"{name} {n}") for n, color in enumerate(colors)]
    library.add_to_playlist(playlist_id, ids)
    return playlist_id, ids


def oldest(library, color="#000000"):
    """A work of My selection alone, older than any other: the sequential order starts with it."""
    art_id = add(library, color, "Mine")
    with library.connection() as db:
        db.execute("UPDATE artwork SET created_at='2000-01-01' WHERE id=?", (art_id,))
    return art_id


@pytest.fixture
def layouts(tmp_path, monkeypatch):
    """Morning installed, plus News: a schedule can show them beside the built-in Artwork."""
    sites = tmp_path / "sites"
    for path, manifest in (("installed/layout.json", {"id": "morning", "name": "Morning"}),
                           ("apps/news/layout.json", {"id": "news", "name": "News"})):
        (sites / path).parent.mkdir(parents=True)
        (sites / path).write_text(json.dumps(manifest))
    monkeypatch.setenv("DAYFRAME_LAYOUT_MANIFEST", str(sites / "installed" / "layout.json"))
    monkeypatch.setenv("DAYFRAME_DEFAULT_SITE_SOCKET", "website.sock")
    monkeypatch.setenv("DAYFRAME_SITES_DIR", str(sites))
    monkeypatch.setenv("DAYFRAME_APPS", "news=news-scope")


def shown(cfg, library, when):
    """The work the built-in Artwork shows at `when`, by the schedule."""
    app = apps.plan(cfg, when).app
    return artwork.todays(cfg, library, when, source=app.source if app else None)["id"]


# The settings


def test_without_a_source_the_saved_settings_stay_the_same(configs):
    cfg = settings(works_block(None), {"app": "news", "start": "10:00", "end": "11:00"})
    configs.save(cfg)
    before = configs.overrides.read_text()
    assert '"source"' not in before
    configs.save(configs.load())
    assert configs.overrides.read_text() == before
    assert Block(**works_block("selection")).model_dump()["source"] == "selection"


def test_only_an_artwork_block_takes_a_source():
    with pytest.raises(ValueError):
        Block(app="news", start="07:00", end="09:00", source="selection")
    with pytest.raises(ValueError):
        Block(**works_block("everything"))


def test_two_artwork_blocks_cannot_share_a_time():
    with pytest.raises(ValueError, match="share a time"):
        Day(blocks=[works_block("selection"), works_block(None, "08:00", "10:00")])
    Day(blocks=[works_block("selection"), works_block(None, "09:00", "10:00")])
    # An older save may overlap two blocks without a source: it still loads.
    Day(blocks=[works_block(None), works_block(None, "08:00", "10:00")])


# The plan


def test_the_picture_changes_at_the_start_and_end_of_the_slot(layouts, library):
    add(library, "#000000")
    marines, _ = playlist(library)
    cfg = settings(works_block(marines), works_block(None, "09:00", "10:00"))
    before = apps.plan(cfg, at("06:00"))
    assert (before.app.source, before.next_change) == (None, at("07:00"))
    inside = apps.plan(cfg, at("08:00"))
    assert (inside.app.id, inside.app.source, inside.next_change) == ("artwork", marines, at("09:00"))
    assert inside.next_apps[0].source is None
    assert inside.key != before.key


def test_an_artwork_block_and_a_layout_take_turns(layouts, library):
    cfg = settings(works_block("selection"), {"app": "news", "start": "08:00", "end": "09:00"})
    plan = apps.plan(cfg, at("08:30"))
    assert [(app.id, app.source) for app in plan.apps] == [("artwork", "selection"), ("news", None)]
    assert plan.rotate


def test_a_named_source_plays_without_installed_layouts_too(library):
    add(library, "#000000")
    marines, ids = playlist(library)
    cfg = settings(works_block(marines), art={"enabled": False})
    assert apps.plan(cfg, at("06:00")).apps == []
    assert apps.plan(cfg, at("06:00")).next_change == at("07:00")
    assert shown(cfg, library, at("08:00")) == ids[0]
    assert apps.plan(cfg, at("09:30")).apps == []
    assert apps.plan(settings(works_block(None)), at("08:00")).apps == []


# What the slot shows: before the dates, the switch and the TV's own setting


@pytest.mark.parametrize("period,stopped", [(None, True), (SUMMER, False), (SUMMER, True)])
def test_a_playlist_switched_off_or_out_of_season_plays_in_its_slot(layouts, library, period, stopped):
    mine = oldest(library)
    marines, ids = playlist(library, period=period)
    library.set_playlist_stopped(marines, stopped)
    cfg = settings(works_block(marines))
    assert shown(cfg, library, at("06:00")) == mine
    assert shown(cfg, library, at("08:00")) == ids[0]
    assert shown(cfg, library, at("09:30")) == mine


def test_the_slot_passes_a_season_and_the_tv_setting(layouts, library):
    add(library, "#000000")
    marines, ids = playlist(library)
    _, noel = playlist(library, "Noël", CHRISTMAS, ("#aa0000",))
    cfg = settings(works_block(marines))
    assert shown(cfg, library, at("06:00")) == noel[0]
    assert shown(cfg, library, at("08:00")) == ids[0]
    own = settings(works_block(marines), daily_sources=["selection"], displays=[
        {"id": "a" * 32, "name": "Frame 2"}])
    assert shown(own, library, at("08:00")) == ids[0]


def test_my_works_passes_a_season(layouts, library):
    mine = oldest(library)
    playlist(library, "Noël", CHRISTMAS, ("#aa0000",))
    cfg = settings(works_block("selection"))
    assert shown(cfg, library, at("08:00")) == mine


def test_an_empty_playlist_leaves_my_works(layouts, library):
    mine = oldest(library)
    empty = library.add_playlist("Empty")
    cfg = settings(works_block(empty))
    assert shown(cfg, library, at("08:00")) == mine


def test_a_deleted_playlist_reads_as_everything_that_plays(layouts, library):
    add(library, "#000000")
    _, noel = playlist(library, "Noël", CHRISTMAS, ("#aa0000",))
    marines, _ = playlist(library)
    library.delete_playlist(marines)
    assert shown(settings(works_block(marines)), library, at("08:00")) == noel[0]


def test_a_choice_by_hand_passes_the_slot(layouts, library):
    add(library, "#000000")
    marines, _ = playlist(library)
    chosen = add(library, "#00ff00", "Chosen")
    cfg = settings(works_block(marines))
    rotation = Rotation(library, "tv")
    rotation.set_hold(Hold(apps.ARTWORK_ID, None, chosen))
    plan = rotation.apply_hold(apps.plan(cfg, at("08:00")), at("08:00"), apps.sources(cfg))
    assert (plan.app.art_id, plan.app.source) == (chosen, None)


# The TV


class Screen:
    def __init__(self):
        self.publications = []

    def status(self):
        return {"awake": True, "playing": False, "paired": True, "known": True}

    def publish(self, image, owned_ids, record_upload, keep=()):
        self.publications.append(image)
        content_id = f"app-{len(self.publications)}"
        record_upload(content_id)
        return content_id, [content_id], True


def test_the_tv_gets_a_new_picture_at_each_end_of_the_slot(layouts, configs, library):
    mine = oldest(library)
    marines, ids = playlist(library, colors=("#112233",))
    library.set_playlist_stopped(marines, True)
    configs.save(settings(works_block(marines)))
    screen = Screen()
    controller = Controller(configs, library, tv_factory=lambda _: screen)
    for clock in ("06:59", "07:00", "07:30", "09:00"):
        controller.tick(at(clock))
    frames = [library.presentation(art_id, mat=True)[1] for art_id in (mine, ids[0], mine)]
    assert screen.publications == frames


# A playlist named by a block only gets new works


class Museum:
    """A simulated provider: one page of works."""

    FILTERS = frozenset()
    HOSTS = {"example.org"}
    OFFERS, OFFERS_4K = ("painting", "photograph"), True

    def __init__(self):
        self.works = {str(n): {
            "source": "met", "source_id": str(n), "title": f"Found {n}", "artist": "Jane Doe", "year": "1870",
            "work_type": "painting", "era": None, "subjects": ["Landscapes"], "image": f"https://example.org/{n}.jpg",
            "thumb": "https://example.org/t.jpg", "source_url": "https://example.org", "license": "CC0",
            "rights": "Public domain", "width": 5000, "height": 3000} for n in range(1, 6)}

    def search(self, criteria, cursor=None):
        return [dict(item) for item in self.works.values()], None

    def artwork(self, object_id):
        return dict(self.works[object_id])


@pytest.fixture
def searcher(monkeypatch):
    fake = Museum()
    monkeypatch.setitem(providers.ADAPTERS, "met", fake)
    monkeypatch.setattr(providers, "fetch", lambda url, **_: picture())
    ticks = iter(range(0, 10**9, 10**5))
    return Searcher({"met": fake}, clock=lambda: next(ticks))


def fed(library, searcher, cfg, days=2):
    """Each evening the scheduler prepares, then the slot shows on the morning after."""
    works = []
    for number in range(days):
        morning = at("08:00") + timedelta(days=number)
        artwork.prepare(cfg, library, searcher, morning - timedelta(hours=9))
        works.append(shown(cfg, library, morning))
    return works


def followed(library, name="Marines", period=None):
    criteria = SearchFilters(query="a").to_dict()
    search_id = library.add_search("Meadows", criteria.pop("museums"), criteria)
    playlist_id = library.add_playlist(name, period)
    library.update_playlist(playlist_id, name, period, [search_id])
    return playlist_id


@pytest.mark.parametrize("enabled", [True, False])
def test_a_playlist_named_by_one_block_only_gets_new_works(layouts, library, searcher, enabled):
    mine = oldest(library)
    marines = followed(library)
    cfg = settings(works_block(marines), art={"sources": ["met"], "enabled": enabled})
    works = fed(library, searcher, cfg)
    assert mine not in works and len(set(works)) == 2
    assert library.get_playlist(marines)["works"] == works
    assert {library.get(art_id)["kind"] for art_id in works} == {"discovery"}


def test_a_playlist_no_block_names_gets_nothing(layouts, library, searcher):
    add(library, "#000000")
    marines = followed(library)
    cfg = settings(works_block(None), art={"sources": ["met"]})
    artwork.prepare(cfg, library, searcher, at("23:00"))
    assert library.get_playlist(marines)["works"] == []


# Deleted playlists


def test_a_deleted_playlist_leaves_every_block(configs, library):
    marines, _ = playlist(library)
    block = works_block(marines)
    day = {"blocks": [block]}
    configs.save(Config(tv=TV, app_schedule={"week": {"default": day, "days": {"sat": day}}}, displays=[
        {"id": "a" * 32, "name": "Frame 2", "app_schedule": {"week": {"default": day}}}]))
    playlists.forget(configs, marines)
    cfg = configs.load()
    for week in (cfg.app_schedule.week, cfg.displays[0].app_schedule.week):
        assert [week.day(n).blocks[0].source for n in range(7)] == [None] * 7
    assert marines not in configs.overrides.read_text()


# The pages and the API


@pytest.fixture
def site(layouts, tmp_path):
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    app.extensions["configs"].mutate(lambda raw: (raw.update(tv=TV), raw["art"].update(order="sequential")))
    return app


def plan_block(app, source):
    app.extensions["configs"].mutate(lambda raw: raw.update(app_schedule={"week": {"default": {"blocks": [
        works_block(source, "00:00", "24:00")]}}}))


def get(app, path, headers=AUTH):
    response = app.test_client().get(path, headers=headers)
    assert response.status_code == 200, response.text
    return response


def test_the_banner_says_an_empty_playlist_leaves_my_works(site):
    library = site.extensions["library"]
    add(library, "#000000")
    plan_block(site, library.add_playlist("Marines"))
    page = html.unescape(get(site, "/tv/main").text)
    assert "Nothing is ready in the playlist Marines yet, so My selection shows." in page


def test_the_banner_and_the_api_name_the_slot_s_playlist(site):
    library = site.extensions["library"]
    oldest(library)
    marines, ids = playlist(library)
    library.set_playlist_stopped(marines, True)
    plan_block(site, marines)
    library.set_state("tv_status", {"awake": True, "playing": False, "paired": True, "known": True})
    page = html.unescape(get(site, "/tv/main").text)
    assert ">Marines</a></strong>" in page
    client = site.test_client()
    token = site.extensions["auth"].devices.create("Frame")
    state = client.get("/api/v1/state", headers={"Authorization": "Bearer " + token}).get_json()
    assert state["playlist"] == {"id": marines, "name": "Marines"}
    assert state["artwork"]["id"] == ids[0]
    assert state["artwork_of_day"]["id"] != ids[0]


def test_deleting_a_playlist_on_its_page_clears_the_blocks(site):
    library = site.extensions["library"]
    marines, _ = playlist(library)
    plan_block(site, marines)
    client = site.test_client()
    client.get("/", headers=AUTH)
    with client.session_transaction() as session:
        token = session["csrf"]
    client.post(f"/playlists/{marines}/delete", headers=AUTH, data={"csrf": token})
    assert site.extensions["configs"].load().app_schedule.week.default.blocks[0].source is None


def test_saving_a_block_s_times_keeps_its_source(site):
    plan_block(site, "selection")
    client = site.test_client()
    page = client.get("/tv/main/schedule?day=every", headers=AUTH).text
    with client.session_transaction() as session:
        token = session["csrf"]
    version = page.split('name="schedule_version" value="')[1].split('"')[0]
    client.post("/tv/main/schedule/every/blocks/0", headers=AUTH, data={
        "csrf": token, "schedule_version": version, "start": "07:00", "end": "09:00"})
    block = site.extensions["configs"].load().app_schedule.week.default.blocks[0]
    assert (block.start, block.source) == ("07:00", "selection")
