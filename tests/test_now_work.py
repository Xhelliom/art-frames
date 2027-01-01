"""The work on the TV's page: keep a discovery, undo it, or never show it again. The TV and the museums are fake."""

import base64
import html
import io
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from PIL import Image

from art_frames import apps, artwork, providers
from art_frames.explorer import Catalogue
from art_frames.explorer.listings import Step
from art_frames.network import FetchError
from art_frames.rotation import Hold, Rotation
from art_frames.web import create_app

PASSWORD = "correct horse battery"
AUTH = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}
FRENCH = {**AUTH, "Accept-Language": "fr"}
ART_MODE = {"awake": True, "playing": False, "paired": True, "known": True}


def picture(color):
    output = io.BytesIO()
    Image.new("RGB", (640, 360), color).save(output, "JPEG")
    return output.getvalue()


def record(number, **changes):
    return {"source": "met", "source_id": str(number), "title": f"Flowers {number}", "artist": f"Painter {number}",
            "year": "1880", "begin_year": 1880, "end_year": 1880, "work_type": "painting", "era": None, "license": "CC0",
            "rights": "Public domain", "source_url": "https://example.org/1", "image": f"https://example.org/{number}.jpg",
            "thumb": "https://example.org/t.jpg", "small": f"https://example.org/{number}s.jpg", "width": 6000,
            "height": 4000, "subjects": ["Flowers"], "department": "", "classification": "Painting", **changes}


class Museum:
    FILTERS, HOSTS = frozenset(), {"example.org"}

    def __init__(self):
        self.works, self.error = {}, None

    def artwork(self, object_id):
        return dict(self.works[object_id])

    def fetch(self, url, **_):
        if self.error:
            raise self.error
        number = int(re.search(r"(\d+)\.jpg", url).group(1))
        return picture((number * 25 % 256, 90, 160))


class TV:
    """A Frame that keeps what it is sent. Any call that would wake it fails the test."""

    def __init__(self):
        self.state, self.stored, self.current, self.sent = dict(ART_MODE), {}, None, 0

    def status(self):
        return dict(self.state)

    def wake(self):
        raise AssertionError("the TV must not be woken")

    def current_artwork(self):
        return self.current

    def publish(self, image, owned, record_upload, *, keep=()):
        assert self.state["awake"] and not self.state["playing"]
        self.sent += 1
        self.current = f"upload-{self.sent}"
        self.stored[self.current] = image
        record_upload(self.current)
        return self.current, self.remove_old([*owned, self.current], self.current, keep), True

    def remove_old(self, owned, selected, keep=()):
        self.stored = {key: value for key, value in self.stored.items() if key == selected or key in keep}
        return list(self.stored)

    def select(self, content_id):
        assert self.state["awake"] and not self.state["playing"]
        self.current = content_id
        return True


@pytest.fixture
def museum(monkeypatch):
    fake = Museum()
    monkeypatch.setitem(providers.ADAPTERS, "met", fake)
    monkeypatch.setattr(providers, "fetch", fake.fetch)
    return fake


class Home:
    def __init__(self, app, museum):
        self.app, self.client = app, app.test_client()
        self.library, self.displays = app.extensions["library"], app.extensions["displays"]
        self.tvs = {}
        catalogue = Catalogue(self.library.root / "explorer")
        catalogue.progress("met")
        works = [record(number) for number in range(1, 9)]
        catalogue.save("met", Step({}, works), now=1)
        for item in works:
            museum.works[item["source_id"]] = item
            catalogue.put_thumb(catalogue.get("met", item["source_id"]), b"a thumbnail")
        self.catalogue = app.extensions["explorer"].catalogue
        self.roses = self.library.add(picture("#112233"), title="Roses", artist="Someone Else", year="1885")
        self.plug("main")

    def plug(self, tv):
        self.tvs[tv] = TV()
        self.displays.get(tv).controller.tv_factory = lambda cfg: self.tvs[tv]

    def screen(self, tv="main"):
        return self.displays.get(tv)

    def run(self, tv="main"):
        """One scheduler pass: the work is made ready, then sent."""
        self.screen(tv).controller.prepare_artwork(None, catalogue=self.catalogue)
        return self.screen(tv).controller.tick()

    def now(self):
        return datetime.now(ZoneInfo(self.app.extensions["configs"].load().timezone))

    def shown(self, tv="main"):
        """The artwork whose picture the TV has on screen."""
        image = self.tvs[tv].stored[self.tvs[tv].current]
        return next(art for art in self.library.all() if self.library.presentation(art["id"])[1] == image)

    def page(self, path="/tv/main", headers=AUTH):
        response = self.client.get(path, headers=headers)
        assert response.status_code == 200
        return html.unescape(response.text)

    def block(self, path="/tv/main", headers=AUTH):
        found = re.search(r'<div class="now-work">.*?</h2>.*?\n    </div>', self.page(path, headers), re.DOTALL)
        return found.group(0) if found else ""

    def press(self, art_id, action, headers=AUTH, tv="main"):
        csrf = re.search(r'name="csrf" value="([^"]+)"', self.client.get(f"/tv/{tv}", headers=AUTH).text).group(1)
        answer = self.client.post(f"/artwork/{art_id}/{action}?tv={tv}", headers=headers, data={"csrf": csrf, "back": "now"})
        assert answer.status_code == 302 and answer.location.startswith(f"/tv/{tv}?")
        return answer.location


@pytest.fixture
def home(tmp_path, museum, monkeypatch):
    # As with installed layouts, outside their blocks.
    monkeypatch.setattr(apps, "sources", lambda cfg, available=None: [apps.ARTWORK])
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    app.extensions["configs"].mutate(lambda raw: (
        raw.update(tv={"ip": "192.168.1.50", "mac": "AA:BB:CC:DD:EE:FF"}),
        raw["art"].update(sources=["met"], daily_sources=["discovery"])))
    return Home(app, museum)


def test_a_discovery_on_the_tv_says_what_it_is_and_why(home):
    assert home.block() == ""  # nothing sent yet
    assert home.run() == "published"
    art, block = home.shown(), home.block()
    assert art["kind"] == "discovery"
    assert f"<h2>{art['title']}</h2>" in block and f"<p>{art['artist']}, 1880</p>" in block
    assert "Discovery: close to “Roses”, which you kept · Flowers" in block
    assert "Keep</button>" in block and "Never show again</button>" in block and "My selection" not in block
    french = home.block(headers=FRENCH)
    assert "Découverte : proche de « Roses », que vous avez gardée · Fleurs" in french
    assert "Garder</button>" in french and "Ne plus montrer</button>" in french


def test_the_same_artist_is_named(home):
    home.run()
    with home.library.connection() as db:
        db.execute("UPDATE artwork SET reason='artist' WHERE kind='discovery'")
    assert "proche des œuvres de Someone Else que vous avez gardées" in home.block(headers=FRENCH)


def test_keep_stays_on_the_page_and_can_be_undone(home):
    home.run()
    art = home.shown()
    back = home.press(art["id"], "keep")
    assert home.library.get(art["id"])["kind"] == "selection"
    block = home.block(back.partition("#")[0], FRENCH)
    assert "Gardée" in block and "Annuler</button>" in block and "Ne plus montrer" not in block
    assert home.run() == "unchanged" and home.shown()["id"] == art["id"]
    assert "In My selection" in home.block() and "Undo" not in home.block()
    home.press(art["id"], "unkeep")
    assert home.library.get(art["id"])["kind"] == "discovery"
    assert "Keep</button>" in home.block()
    assert home.run() == "unchanged"


def test_undo_never_touches_a_work_added_by_hand_or_filed_since(home):
    home.run()
    art = home.shown()
    home.library.keep(art["id"])
    home.library.add_to_collection(home.library.add_collection("Mine"), [art["id"]])
    for art_id in (art["id"], home.roses, "gone"):
        assert "Nothing was done" in home.page(home.press(art_id, "unkeep"))
    assert [home.library.get(art_id)["kind"] for art_id in (art["id"], home.roses)] == ["selection"] * 2


def test_never_show_again_brings_another_discovery_at_once(home):
    home.run()
    art = home.shown()
    text = home.page(home.press(art["id"], "reject"))
    assert "It will never show again. The picture on" in text and "has changed." in text
    other = home.shown()
    assert other["kind"] == "discovery" and other["search_id"] == "discovery" and other["id"] != art["id"]
    assert len(home.tvs["main"].stored) == 1  # the deleted picture left the TV
    assert home.library.is_blacklisted("met", art["source_id"])
    assert f"<h2>{other['title']}</h2>" in home.block()
    assert home.run() == "unchanged"


def test_with_nothing_else_to_discover_my_selection_shows(home, museum):
    home.run()
    museum.error = FetchError("The museum did not answer", status=503)
    home.press(home.shown()["id"], "reject")
    assert home.shown()["id"] == home.roses
    assert "In My selection" in home.block()


def test_a_playlist_goes_on_with_its_own_source(home):
    library = home.library
    playlist = library.add_playlist("Bouquets")
    home.app.extensions["configs"].mutate(lambda raw: raw["art"].update(daily_sources=[playlist]))
    found = [providers.import_discovery(library, "met", number, search_id="x") for number in ("1", "2")]
    library.add_to_playlist(playlist, found, ready=True)
    home.screen().controller.tick()
    art = home.shown()
    assert art["id"] in found and "Discovery</p>" in home.block()
    home.press(art["id"], "reject")
    assert home.shown()["id"] in set(found) - {art["id"]}


def test_a_new_work_of_a_playlist_gives_way_to_another_from_the_same_search(home, monkeypatch):
    library, asked = home.library, []
    playlist = library.add_playlist("Bouquets")

    def discover(cfg, shelf, searcher, search_id, **_):
        asked.append(search_id)
        return providers.import_discovery(library, "met", str(len(asked)), search_id=search_id)

    monkeypatch.setattr(artwork, "discover", discover)
    home.app.extensions["configs"].mutate(lambda raw: raw["art"].update(daily_sources=[playlist]))
    search = library.add_search("Flowers", ["met"], {"query": "flowers"})
    library.update_playlist(playlist, "Bouquets", None, [search])
    day = artwork.art_period(home.app.extensions["configs"].load(), home.now())
    first = discover(None, None, None, search)
    library.add_to_playlist(playlist, [first])
    library.set_art_turn(day, playlist, via=search, artwork_id=first, done=True)
    home.screen().controller.tick()
    assert home.shown()["id"] == first
    home.press(first, "reject")
    assert asked == [search, search] and home.shown()["source_id"] == "2"


@pytest.mark.parametrize("state", [{"awake": False}, {"playing": True}])
def test_a_tv_that_is_off_or_in_tv_mode_is_left_alone(home, state):
    home.run()
    art, tv = home.shown(), home.tvs["main"]
    tv.state.update(state)
    home.library.set_state("tv_status", tv.state)
    before = (tv.current, tv.sent)
    text = home.page(home.press(art["id"], "reject"), FRENCH)
    assert (tv.current, tv.sent) == before
    assert "Cette œuvre ne sera plus montrée." in text and "à son retour en mode Art" in text
    tv.state.update(ART_MODE)
    assert home.run() == "published"  # the work was made ready meanwhile
    assert home.shown()["kind"] == "discovery" and len(tv.stored) == 1


def test_it_never_wakes_a_tv_in_its_wake_window(home):
    home.run()
    art, tv, now = home.shown(), home.tvs["main"], home.now()
    tv.state.update(awake=False)
    controller = home.screen().controller
    controller._wake_due = lambda *_, **__: True  # tick(force=True) would wake it now
    assert controller.replace_artwork(home.library.turns_of(art["id"]), None, home.catalogue, now) == "asleep"


def test_every_tv_that_has_it_changes(home):
    second = home.displays.add("Bedroom", "192.168.1.51", "AA:BB:CC:DD:EE:00")
    home.plug(second)
    home.run()
    art = home.shown()
    held = home.screen(second)
    assert held.controller.show_artwork(art["id"], home.now() + timedelta(hours=1)) == "published"
    assert home.shown(second)["id"] == art["id"] and "Keep</button>" in home.block(f"/tv/{second}")
    home.press(art["id"], "reject")
    for tv in ("main", second):
        assert len(home.tvs[tv].stored) == 1 and home.shown(tv)["id"] != art["id"]


def test_a_layout_or_the_remote_shows_no_work(home):
    home.run()
    upload = home.library.state("last_upload")
    home.library.set_state("tv_artwork", {"device": upload["device"], "content_id": "MY_OWN", "image_sha256": "x",
                                          "checked_at": (home.now() + timedelta(minutes=1)).isoformat()})
    assert home.block() == ""
    home.library.delete_state("tv_artwork")
    assert home.block()
    home.library.set_state("last_upload", {**upload, "app": "weather"})
    assert home.block() == ""


def test_without_any_layout_the_starter_page_names_its_work(home, monkeypatch):
    monkeypatch.setattr(apps, "sources", lambda cfg, available=None: [])
    home.app.extensions["configs"].mutate(lambda raw: raw["site"].update(providers=["art"]))
    home.screen().controller.capture = lambda cfg, library, now, **_: library.presentation(
        artwork.todays(cfg, library, now)["id"])[1]
    assert home.run() == "published"
    art = home.shown()
    assert f"<h2>{art['title']}</h2>" in home.block() and "Keep</button>" in home.block()
    home.press(art["id"], "reject")
    assert home.shown()["kind"] == "discovery" and home.shown()["id"] != art["id"]


def test_held_discovery_is_replaced_and_stays_held(home):
    home.app.extensions["configs"].mutate(lambda raw: raw["art"].update(daily_sources=["selection"]))
    controller = home.screen().controller
    assert controller.show_discovery(None, home.catalogue, None) == "published"
    art = home.shown()
    assert "Keep</button>" in home.block()
    home.press(art["id"], "reject")
    assert home.shown()["kind"] == "discovery" and home.shown()["id"] != art["id"]
    device = home.app.extensions["configs"].load().tv.identity
    assert Rotation(home.library, device).active_hold(home.now()) == Hold("artwork", None, playlist_id="discovery")


def test_no_stand_in_is_sent_while_another_work_is_looked_for(home, monkeypatch):
    home.run()
    controller, seen = home.screen().controller, []
    monkeypatch.setattr(artwork, "refill", lambda *_: seen.append(controller.tick()))
    home.press(home.shown()["id"], "reject")
    assert seen == ["busy"]


def test_a_second_press_says_that_it_is_gone(home):
    home.run()
    art = home.shown()
    home.press(art["id"], "reject")
    for action in ("reject", "keep"):
        assert "Nothing was done" in home.page(home.press(art["id"], action))
