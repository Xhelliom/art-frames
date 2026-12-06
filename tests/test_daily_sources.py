"""Daily artwork from My selection and saved searches: turns, one new work per change, the fallback. No network."""

import base64
import html
import io
import re
from datetime import UTC, datetime, timedelta

import pytest
from PIL import Image

from art_frames import artwork, providers
from art_frames.config import Config
from art_frames.controller import Controller
from art_frames.displays import Displays
from art_frames.filters import SearchFilters
from art_frames.network import FetchError
from art_frames.search import Searcher
from art_frames.web import create_app

PASSWORD = "correct horse battery"
AUTH = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}
TV = {"ip": "192.168.1.50", "mac": "AA:BB:CC:DD:EE:FF"}
DAY = datetime(2026, 12, 7, tzinfo=UTC)  # changes at 00:00, so it is prepared on the evening before


def picture(color="#456789"):
    output = io.BytesIO()
    Image.new("RGB", (640, 360), color).save(output, "JPEG")
    return output.getvalue()


class Museum:
    """A simulated provider: one page of works, and a count of the images downloaded."""

    FILTERS = frozenset()
    HOSTS = {"example.org"}

    def __init__(self, count=9):
        self.works = {str(n): self.work(str(n)) for n in range(1, count + 1)}
        self.downloads, self.search_error, self.image_error = [], None, None

    @staticmethod
    def work(ident):
        return {"source": "met", "source_id": ident, "title": f"Found {ident}", "artist": "Jane Doe",
                "year": "1870", "work_type": "painting", "era": None, "subjects": ["Landscapes"],
                "image": f"https://example.org/{ident}.jpg", "thumb": "https://example.org/t.jpg",
                "source_url": "https://example.org", "license": "CC0", "rights": "Public domain",
                "width": 5000, "height": 3000}

    def search(self, criteria, cursor=None):
        if self.search_error:
            raise self.search_error
        return [dict(item) for item in self.works.values()], None

    def artwork(self, object_id):
        return dict(self.works[object_id])

    def fetch(self, url, **_):
        if self.image_error:
            raise self.image_error
        self.downloads.append(url)
        return picture()


@pytest.fixture
def museum(monkeypatch):
    fake = Museum()
    monkeypatch.setitem(providers.ADAPTERS, "met", fake)
    monkeypatch.setattr(providers, "fetch", fake.fetch)
    return fake


@pytest.fixture
def searcher(museum):
    # A clock far apart at each call: no answer is reused between two preparations.
    ticks = iter(range(0, 10**9, 10**5))
    return Searcher({"met": museum}, clock=lambda: next(ticks))


def search(library, name="Meadows"):
    criteria = SearchFilters(query="a").to_dict()
    return library.add_search(name, criteria.pop("museums"), criteria)


def settings(*daily, **art):
    return Config(tv=TV, art={"sources": ["met"], "daily_sources": list(daily), **art})


def evening(day, hours=1):
    return day - timedelta(hours=hours)


def discoveries(library):
    return [art for art in library.all() if art["kind"] == "discovery"]


def key(day):
    return day.date().isoformat()


def test_the_setting_is_selection_alone_by_default_and_is_then_not_saved():
    assert Config().art.daily_sources == ["selection"]
    assert "daily_sources" not in Config().model_dump()["art"]
    for bad in ([], ["nothing"], ["selection", "selection"]):
        with pytest.raises(ValueError):
            Config(art={"daily_sources": bad})


def test_one_new_work_is_made_ready_hours_before_the_change_and_shown_once(library, museum, searcher):
    mine = library.add(picture("#112233"), title="Mine")
    cfg = settings(search(library))
    artwork.prepare(cfg, library, searcher, evening(DAY, 12))
    assert museum.downloads == []  # too early
    for hours in (3, 2, 1):
        artwork.prepare(cfg, library, searcher, evening(DAY, hours))
    assert len(museum.downloads) == 1
    (found,) = discoveries(library)
    assert found["search_id"] == cfg.art.daily_sources[0] and found["shown_at"] is None
    assert library.path_for(found["id"], "display").exists()  # already framed
    assert library.choose(key(evening(DAY)))["id"] == mine  # not before its day
    assert library.choose(key(DAY))["id"] == found["id"]
    assert library.choose(key(DAY))["id"] == found["id"]
    assert library.get(found["id"])["shown_at"]
    for offset in range(1, 4):  # no preparation: never the same discovery again
        assert library.choose(key(DAY + timedelta(days=offset)))["id"] == mine


def test_checked_sources_take_turns(library, museum, searcher):
    mine = library.add(picture("#112233"), title="Mine")
    first, second = search(library, "One"), search(library, "Two")
    cfg = settings("selection", first, second)
    shown = []
    for offset in range(6):
        day = DAY + timedelta(days=offset)
        artwork.prepare(cfg, library, searcher, evening(day))
        art = library.choose(key(day))
        shown.append("selection" if art["id"] == mine else art["search_id"])
    assert shown == ["selection", first, second] * 2
    assert len(museum.downloads) == 4


def test_shorter_periods_prepare_the_next_change(library, museum, searcher):
    library.add(picture("#112233"), title="Mine")
    cfg = settings(search(library), change_every="6h")
    now = DAY.replace(hour=4)
    artwork.prepare(cfg, library, searcher, now)
    artwork.prepare(cfg, library, searcher, now + timedelta(minutes=30))
    assert len(museum.downloads) == 1
    assert library.choose("2026-12-07T06:00")["kind"] == "discovery"


@pytest.mark.parametrize("broken", ["search", "image", "nothing new"])
def test_a_failed_preparation_shows_my_selection(library, museum, searcher, broken):
    mine = library.add(picture("#112233"), title="Mine")
    cfg = settings(search(library))
    if broken == "search":
        museum.search_error = OSError("down")
    elif broken == "image":
        museum.image_error = TimeoutError("slow")
    else:
        museum.works = {}
    artwork.prepare(cfg, library, searcher, evening(DAY))
    assert discoveries(library) == []
    assert library.choose(key(DAY))["id"] == mine


def test_a_failure_is_tried_again_later_and_not_at_every_pass(library, museum, searcher):
    cfg = settings(search(library))
    museum.image_error = TimeoutError("slow")
    artwork.prepare(cfg, library, searcher, evening(DAY, 3))
    museum.image_error = None
    artwork.prepare(cfg, library, searcher, evening(DAY, 3) + timedelta(seconds=30))
    assert museum.downloads == []
    artwork.prepare(cfg, library, searcher, evening(DAY, 3) + artwork.RETRY)
    assert [art["source_id"] for art in discoveries(library)] == ["1"]  # a slow museum loses no work


@pytest.mark.parametrize("error", [FetchError("Source exceeds the download size limit"), KeyError("image")])
def test_a_work_that_cannot_be_imported_is_not_asked_for_again(library, museum, searcher, error):
    cfg = settings(search(library))
    museum.image_error = error
    artwork.prepare(cfg, library, searcher, evening(DAY, 3))
    museum.image_error = None
    artwork.prepare(cfg, library, searcher, evening(DAY, 3) + artwork.RETRY)
    assert [art["source_id"] for art in discoveries(library)] == ["2"]


def test_a_ready_work_that_was_never_shown_serves_the_next_turn(library, museum, searcher):
    cfg = settings(search(library))
    artwork.prepare(cfg, library, searcher, evening(DAY))
    later = DAY + timedelta(days=3)  # nothing was shown meanwhile
    artwork.prepare(cfg, library, searcher, evening(later))
    assert len(museum.downloads) == 1
    assert library.choose(key(later))["source_id"] == "1"


def test_todays_ready_work_is_not_taken_for_tomorrow(library, museum, searcher):
    cfg = settings(search(library))
    artwork.prepare(cfg, library, searcher, evening(DAY))
    artwork.prepare(cfg, library, searcher, evening(DAY + timedelta(days=1)))  # DAY has not asked for it yet
    assert len(museum.downloads) == 2
    assert [library.choose(key(DAY + timedelta(days=n)))["source_id"] for n in (0, 1)] == ["1", "2"]


def test_a_removed_ready_work_leaves_the_day_to_my_selection(library, museum, searcher):
    mine = library.add(picture("#112233"), title="Mine")
    cfg = settings(search(library))
    artwork.prepare(cfg, library, searcher, evening(DAY))
    library.reject(discoveries(library)[0]["id"])
    artwork.prepare(cfg, library, searcher, evening(DAY) + artwork.RETRY)
    assert len(museum.downloads) == 1  # one new work for this change, no more
    assert library.choose(key(DAY))["id"] == mine


def test_nothing_is_prepared_without_a_search_a_tv_or_daily_artwork(library, museum, searcher):
    found = search(library)
    for cfg in (settings("selection"), settings(found, enabled=False),
                Config(art={"sources": ["met"], "daily_sources": [found]})):
        artwork.prepare(cfg, library, searcher, evening(DAY))
    library.delete_search(found)
    artwork.prepare(settings(found), library, searcher, evening(DAY))
    assert museum.downloads == []


def test_each_screen_gets_its_own_new_work(configs, library, museum, searcher, monkeypatch):
    soon = (datetime.now(UTC) + timedelta(hours=1)).strftime("%H:%M")
    configs.save(settings(search(library), change_at=soon))
    displays = Displays(configs, library, Controller(configs, library), searcher=searcher)
    other = displays.add("Bedroom", "192.168.1.51", "AA:BB:CC:DD:EE:00")
    for screen in ("main", other):
        item = displays.get(screen).controller
        monkeypatch.setattr(item, "run_wake", lambda: None)
        monkeypatch.setattr(item, "run_once", lambda: None)
    monkeypatch.setattr("art_frames.analytics.sample_if_due", lambda _: None)
    displays.tick()
    displays.tick()
    assert len(museum.downloads) == 2
    assert len({art["source_id"] for art in discoveries(library)}) == 2
    day = (datetime.now(UTC) + timedelta(hours=1)).date().isoformat()  # the day of the next change
    chosen = {displays.get(screen).library.choose(day)["id"] for screen in ("main", other)}
    assert chosen == {art["id"] for art in discoveries(library)}


# The Daily artwork card


@pytest.fixture
def app(tmp_path):
    return create_app(tmp_path, password=PASSWORD, testing=True)


def save(client, daily):
    client.get("/", headers=AUTH)
    with client.session_transaction() as session:
        token = session["csrf"]
    data = {"csrf": token, "enabled": "on", "order": "shuffle", "change_at": "00:00", "daily_shown": "1",
            "daily": daily}
    return client.post("/household/artwork", headers=AUTH, data=data)


def card(client, headers=None):
    response = client.get("/household", headers={**AUTH, **(headers or {})})
    return html.unescape(response.text).split('action="/household/artwork')[1].split("</form>")[0]


def checked(text):
    boxes = re.findall(r'<input type="checkbox" name="daily" value="([^"]+)"( checked)?', text)
    return {value: bool(mark) for value, mark in boxes}


def test_the_daily_artwork_card_checks_my_selection_and_searches(app):
    client, library = app.test_client(), app.extensions["library"]
    first, second = search(library, "One <3"), search(library, "Two")
    text = card(client)
    assert checked(text) == {"selection": True, first: False, second: False}
    assert "My selection" in text and "One <3" in text
    assert save(client, [first, second, "gone"]).status_code == 302
    assert app.extensions["configs"].load().art.daily_sources == [first, second]
    assert checked(card(client)) == {"selection": False, first: True, second: True}
    response = save(client, [])
    assert response.status_code == 400 and "Check My selection or at least one saved search." in html.unescape(response.text)
    assert app.extensions["configs"].load().art.daily_sources == [first, second]
    library.delete_search(first)
    library.delete_search(second)
    assert checked(card(client)) == {"selection": True}  # the checked searches are gone
    assert "Ma sélection" in card(client, {"Accept-Language": "fr"})


def test_the_scheduler_asks_find_arts_searcher(app):
    assert app.extensions["displays"].searcher is app.extensions["searcher"]
