"""The radio "More like this": its rhythm, its end, the next work, a restart, a playlist. The TV and the museums are fake."""

import io
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from flask import Flask
from PIL import Image

from art_frames import apps, artwork, i18n, playlists, providers, radio, similar
from art_frames.controller import Controller
from art_frames.displays import DisplayLibrary
from art_frames.explorer import Catalogue
from art_frames.explorer.listings import Step
from art_frames.filters import SearchFilters
from art_frames.library import Library
from art_frames.network import FetchError
from art_frames.rotation import Hold, Rotation
from art_frames.web import create_app

ZONE = ZoneInfo("Europe/Paris")
NOON = datetime(2026, 12, 7, 12, 0, tzinfo=ZONE)
ART_MODE = {"awake": True, "playing": False, "paired": True, "known": True}


def picture(number):
    output = io.BytesIO()
    Image.new("RGB", (64, 36), (number * 9 % 256, 90, 160)).save(output, "JPEG")
    return output.getvalue()


def record(number, title="Vase of flowers", artist=None, year=1880, **changes):
    return {"source": "met", "source_id": str(number), "title": f"{title} {number}", "artist": artist or f"Painter {number}",
            "year": str(year), "begin_year": year, "end_year": year, "work_type": "painting", "era": None,
            "license": "CC0", "rights": "Public domain", "source_url": "https://example.org/1",
            "image": f"https://example.org/{number}.jpg", "thumb": "https://example.org/t.jpg",
            "small": f"https://example.org/{number}s.jpg", "width": 6000, "height": 4000, "subjects": ["x"],
            "department": "", "classification": "Painting", **changes}


class Museum:
    FILTERS, HOSTS = frozenset(), {"example.org"}

    def __init__(self):
        self.works, self.error = {}, None

    def artwork(self, object_id):
        return dict(self.works[object_id])

    def fetch(self, url, **_):
        if self.error:
            raise self.error
        return picture(int(re.search(r"(\d+)\.jpg", url).group(1)))


class TV:
    """A Frame that keeps what it is sent. Waking it, or sending anything outside Art Mode, fails the test."""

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


class Home:
    def __init__(self, configs, library, museum):
        self.configs, self.library, self.museum = configs, library, museum
        self.tv, self.now = TV(), NOON
        self.catalogue = Catalogue(library.root / "explorer")
        self.catalogue.progress("met")
        self.roses = library.add(picture(1), title="Roses", artist="Someone Else", year="1885")
        self.restart()

    def restart(self):
        self.controller = Controller(self.configs, self.library, tv_factory=lambda cfg: self.tv)
        self.controller.recovery = None

    def fill(self, *works):
        self.catalogue.save("met", Step({}, list(works)), now=1)
        for item in works:
            self.museum.works[item["source_id"]] = item
            self.catalogue.put_thumb(self.catalogue.get("met", item["source_id"]), b"a thumbnail")

    def plan(self, start=None, **options):
        return radio.plan(start or self.library.get(self.roses), self.catalogue, self.now, **options)

    def start(self, start=None, **options):
        return self.controller.start_radio(self.plan(start, **options), None, self.catalogue, self.now)

    def run(self, **later):
        """One scheduler pass, as displays.py makes it: the TV first, then what comes next."""
        self.now += timedelta(**later)
        result = self.controller.tick(self.now)
        self.controller.prepare_artwork(None, self.now, catalogue=self.catalogue)
        return result

    def next(self):
        return self.controller.next_in_radio(None, self.catalogue, self.now)

    @property
    def rotation(self):
        return Rotation(self.library, self.configs.load().tv.identity)

    @property
    def hold(self):
        return self.rotation.active_hold(self.now)

    def shown(self):
        image = self.tv.stored[self.tv.current]
        return next(art for art in self.library.all() if self.library.presentation(art["id"])[1] == image)

    def ahead(self):
        return [art for art in self.library.all() if art["search_id"] == "radio" and art["shown_at"] is None]


@pytest.fixture
def home(configs, library, monkeypatch):
    museum = Museum()
    monkeypatch.setattr(apps, "sources", lambda cfg, available=None: [apps.ARTWORK])  # as with installed layouts
    monkeypatch.setitem(providers.ADAPTERS, "met", museum)
    monkeypatch.setattr(providers, "fetch", museum.fetch)
    configs.mutate(lambda raw: (raw.update(timezone="Europe/Paris", tv={"ip": "192.168.1.50", "mac": "AA:BB:CC:DD:EE:FF"}),
                                raw["art"].update(sources=["met"])))
    home = Home(configs, library, museum)
    home.fill(*(record(number) for number in range(2, 22)))
    return home


# Its rhythm and its end


def test_it_changes_at_its_own_rhythm_and_leaves_the_household_s_alone(home):
    before = home.configs.load().art
    assert home.run() == "published" and home.shown()["id"] == home.roses
    day = artwork.todays(home.configs.load(), home.library, home.now)["id"]
    assert home.start() == "published"
    first = home.shown()
    assert (first["kind"], first["search_id"], first["close_to"]) == ("discovery", "radio", home.roses)
    assert home.run(minutes=1) == home.run(minutes=13) == "unchanged" and home.shown()["id"] == first["id"]
    seen = [first["id"]]
    for _turn in range(4):
        assert home.run(minutes=15) == "published"
        seen.append(home.shown()["id"])
        assert len(home.tv.stored) == 1  # the picture before left the TV
    assert len(set(seen)) == 5 and home.hold.radio["shown"] == seen
    assert home.configs.load().art == before
    assert artwork.todays(home.configs.load(), home.library, home.now)["id"] == day


def test_every_hour(home):
    home.start(every=60, until="stop")
    first = home.shown()["id"]
    assert home.run(minutes=59) == "unchanged" and home.shown()["id"] == first
    assert home.run(minutes=1) == "published" and home.shown()["id"] != first


def test_it_stops_at_its_time_and_the_tv_goes_back_to_automatic(home):
    home.start()
    home.run(minutes=1)
    assert home.hold.until == NOON + timedelta(hours=2)
    home.run(minutes=118)
    assert home.hold and home.shown()["search_id"] == "radio"
    assert home.run(minutes=1) == "published"
    assert home.hold is None and home.shown()["id"] == home.roses and home.ahead() == []
    assert home.rotation.radio_over(home.now) is None  # it ended as planned: nothing to say


def test_the_ends(home):
    late = datetime(2026, 10, 24, 23, 30, tzinfo=ZONE)
    assert radio.end("midnight", late) == datetime(2026, 10, 25, tzinfo=ZONE) and radio.end("stop", late) is None
    change = datetime(2026, 10, 25, 1, 30, tzinfo=ZONE)  # an hour comes twice that night
    assert radio.end("2h", change).timestamp() - change.timestamp() == 7200


def test_stopped_it_leaves_no_work_ahead_and_these_can_be_found_again(home):
    home.start()
    home.run(minutes=1)
    ready = home.ahead()
    assert ready
    home.controller.resume()
    assert home.hold is None and home.ahead() == []
    assert all(home.library.is_new("met", art["source_id"]) for art in ready)
    assert home.run(seconds=30) == "published" and home.shown()["id"] == home.roses


def test_stopped_while_the_next_work_is_sent_it_does_not_come_back(home):
    home.start()
    home.run(minutes=1)
    publish = home.tv.publish

    def stopped_meanwhile(*args, **options):
        home.controller.resume()
        return publish(*args, **options)

    home.tv.publish = stopped_meanwhile
    home.run(minutes=15)
    home.tv.publish = publish
    assert home.hold is None
    assert home.run(seconds=30) == "published" and home.shown()["id"] == home.roses


def test_another_choice_by_hand_ends_it(home):
    home.start()
    home.run(minutes=1)
    home.controller.show_artwork(home.roses, None, home.now)
    assert home.hold.radio is None and home.hold.art_id == home.roses and home.ahead() == []


# Works ahead, and the next one


def test_only_a_few_works_are_made_ready(home):
    home.start(until="stop")
    for _pass in range(6):
        home.run(seconds=30)
    assert len(home.ahead()) == radio.AHEAD
    home.tv.state["awake"] = False
    for _pass in range(6):  # nor while the TV sleeps for days
        assert home.run(hours=9) == "asleep"
    assert len(home.ahead()) == radio.AHEAD


def test_next_shows_another_work_at_once_even_without_one_ready(home):
    home.start()
    seen = [home.shown()["id"]]
    for _press in range(3):
        assert home.next() == "published"
        seen.append(home.shown()["id"])
    assert len(set(seen)) == 4
    # The new one gets its full time.
    assert home.run(minutes=14) == "unchanged" and home.run(minutes=1) == "published"


def test_next_without_a_radio(home):
    with pytest.raises(radio.NoRadio):
        home.next()


def test_a_museum_that_does_not_answer_leaves_the_work_on_screen(home):
    home.start()
    first = home.shown()["id"]
    home.museum.error = FetchError("down", status=503)
    assert home.next() == "unchanged" and home.shown()["id"] == first
    home.museum.error = None
    home.run(minutes=1)
    assert not home.ahead()  # the museum is left in peace a moment
    home.run(minutes=5)
    assert home.run(seconds=30) == "published" and home.shown()["id"] != first


def test_a_work_never_to_show_again_gives_way_to_the_next(home):
    home.start()
    home.run(minutes=1)
    first = home.shown()
    home.library.reject(first["id"])
    assert home.run(seconds=30) == "published"
    assert home.shown()["search_id"] == "radio" and home.hold.radio["start"]["title"] == "Roses"
    # From the TV's page, also when none was ready.
    for art in [home.shown(), *home.ahead()]:
        home.library.reject(art["id"])
    assert home.controller.replace_artwork((), None, home.catalogue, home.now) == "published"
    assert home.shown()["search_id"] == "radio"


# The TV's own life


@pytest.mark.parametrize("state, said", [({"awake": False}, "asleep"), ({"awake": False, "playing": True}, "watching")])
def test_it_never_wakes_the_tv_nor_leaves_a_programme(home, state, said):
    home.tv.state.update(state)
    assert home.start() == said and home.hold is None and home.ahead() == []
    home.tv.state = dict(ART_MODE)
    home.start(until="stop")
    first, sent = home.shown()["id"], home.tv.sent
    home.tv.state.update(state)
    assert home.run(hours=1) == home.next() == said and home.tv.sent == sent
    home.tv.state = dict(ART_MODE)
    assert home.run(minutes=1) == "published" and home.shown()["id"] != first


def test_it_goes_on_after_a_restart(home):
    home.start()
    home.run(minutes=1)
    first, ready = home.shown()["id"], home.hold.radio["ready"]
    home.library = Library(home.library.root)
    home.restart()
    assert home.run(minutes=1) == "unchanged" and home.shown()["id"] == first
    assert home.run(minutes=13) == "published" and home.shown()["id"] == ready[0]
    assert home.hold.until == NOON + timedelta(hours=2)


def test_it_is_one_tv_s_own(home):
    home.start()
    other = Rotation(DisplayLibrary(home.library, "b" * 32), "other")
    assert other.active_hold(home.now) is None


# What it looks for


def test_the_labels_offered_and_those_kept(home):
    start = {"source": "upload", "source_id": "1", "id": "x", "title": "Roses by the sea", "year": "1890",
             "artist": "Vincent van Gogh (Dutch, 1853–1890)"}
    offers = dict(radio.tags(start, home.catalogue))
    assert offers["artist:gogh van vincent"] and offers["subject:flowers"] and offers["subject:sea"]
    assert offers["epoch:1870-1914"] is False
    assert similar.tag_text("artist:gogh van vincent", start["artist"]) == "Vincent van Gogh"
    planned, _until = home.plan(start, kept=["subject:sea", "subject:unheard"])
    assert planned["tags"] == ["subject:sea"]
    with pytest.raises(ValueError, match="Keep at least one"):
        home.plan(start, kept=[])
    with pytest.raises(ValueError, match="Too little"):
        home.plan({**start, "title": "IMG 2034", "artist": "", "year": ""})
    with pytest.raises(ValueError):
        home.plan(start, every=5)


def test_only_the_labels_kept_count(home):
    home.fill(*(record(number, "Rough sea") for number in range(31, 41)))
    start = {**home.library.get(home.roses), "title": "Roses by the sea"}
    home.start(start, kept=["subject:sea"])
    for _press in range(3):
        assert "sea" in home.shown()["title"] and home.shown()["reason"] == "subject:sea"
        home.next()


def test_a_radio_on_one_artist_stays_on_that_artist(home):
    home.fill(*(record(number, "A field", "Homer, Winslow") for number in range(31, 36)))
    start = {**home.library.get(home.roses), "artist": "Winslow Homer (American, 1836–1910)"}
    home.start(start, kept=["artist:homer winslow"])
    for _press in range(4):
        assert home.shown()["artist"] == "Homer, Winslow"
        home.next()


def test_a_work_of_explorer_can_start_one(home):
    home.start(home.catalogue.get("met", "5"))
    assert home.shown()["close_to"] == "met:5" and home.shown()["source_id"] != "5"


def test_with_nothing_close_left_it_widens_then_says_it_stops(home, configs):
    home.catalogue = Catalogue(home.library.root / "small")
    home.catalogue.progress("met")
    home.fill(record(50), record(51, "Mountains"), record(52, "Portrait of a lady", year=1700))
    home.start(kept=["subject:flowers"], until="stop")
    assert home.shown()["source_id"] == "50"
    assert home.next() == "published" and home.shown()["source_id"] == "51"  # wider: a genre next to it
    assert home.next() == "published" and home.shown()["id"] == home.roses
    assert home.hold is None and home.rotation.radio_over(home.now)["start"]["title"] == "Roses"
    assert home.rotation.radio_over(home.now + timedelta(hours=7)) is None
    with pytest.raises(radio.NothingClose) as error:
        home.start()
    assert error.value.miss == "close"


def test_a_radio_on_christmas(home):
    home.fill(record(50, "Christmas Eve"), record(51, "Trees"))
    tree = {"source": "unsplash", "source_id": "abcdefg", "id": "x", "title": "a christmas tree with lights", "year": "",
            "artist": "Jane Doe"}
    assert dict(radio.tags(tree, home.catalogue))["subject:christmas"]
    assert "subject:forests" not in dict(radio.tags(tree, home.catalogue))
    start = {**tree, "source": "upload", "title": "Christmas Eve at home", "year": "1885"}
    planned, _until = home.plan(start, kept=["subject:christmas"])
    assert planned["tags"] == ["subject:christmas"] and similar.tag_text("subject:christmas") == "Christmas"
    found, step = radio._closest(home.configs.load(), home.library, None, home.catalogue, planned, 0, similar.STRICT)
    assert (found["source_id"], found["reason"], step) == ("50", "subject:christmas", 0)


def test_the_last_work_keeps_its_time_before_the_end(home):
    home.catalogue = Catalogue(home.library.root / "small")
    home.catalogue.progress("met")
    home.fill(record(50))
    home.start(until="stop")
    assert home.run(minutes=1) == home.run(minutes=10) == "unchanged" and home.hold.radio["dry"]
    assert home.run(minutes=5) == "published" and home.hold is None and home.shown()["id"] == home.roses


def test_the_filters_and_the_museums_still_apply(home):
    home.catalogue = Catalogue(home.library.root / "small")
    home.catalogue.progress("met")
    home.fill(record(50, "Flowers and a nude"), record(51, width=2000, height=1500), record(52, width=4000, height=6000),
              record(53, license=None), record(54), record(55))
    home.library.mark_seen("met", "54")
    home.start()
    assert home.shown()["source_id"] == "55"
    home.next()
    assert home.hold is None
    home.configs.mutate(lambda raw: raw["art"].update(sources=["nga"]))
    with pytest.raises(radio.NothingClose) as error:
        home.start()
    assert error.value.miss == "catalogue"


# A playlist


def test_made_a_playlist_it_keeps_its_works_and_goes_on_filling(home):
    home.start(until="stop")
    kept = home.shown()["id"]
    home.library.keep(kept)
    home.next()
    playlist_id = home.controller.radio_playlist()
    item = home.library.get_playlist(playlist_id)
    assert item["name"] == "More like “Roses”" and item["works"] == [kept]
    assert item["explorer"] == ["collection:bouquets"] and not item["stopped"]
    cfg = home.configs.load()
    assert playlist_id in cfg.art.daily_sources and cfg.art.change_every == "day"
    assert home.hold.radio["playlist"] == playlist_id  # the radio goes on
    later = home.shown()["id"]
    home.library.keep(later)
    assert home.controller.radio_playlist() == playlist_id and len(home.library.playlists()) == 1
    assert home.library.get_playlist(playlist_id)["works"] == [kept, later]
    # Its turns bring new works, at the household's rhythm.
    home.controller.resume()
    home.configs.mutate(lambda raw: raw["art"].update(daily_sources=[playlist_id]))
    for _day in range(6):
        home.run(hours=11)
        home.run(hours=13)
    assert len(home.library.get_playlist(playlist_id)["works"]) > 2


def test_what_fills_the_playlist(home):
    cfg = home.configs.load()
    start = {"source": "upload", "source_id": "1", "id": "x", "title": "Horses by a bridge", "year": "1890",
             "artist": "Winslow Homer (American, 1836–1910)"}
    themes, searches = radio.feeds(cfg, home.plan(start)[0])
    asked = {name: SearchFilters.from_dict({**criteria, "museums": []}) for name, criteria in searches}
    assert {name: (found.query, found.artist) for name, found in asked.items() if name in ("Winslow Homer", "Horses")} == {
        "Winslow Homer": ("Winslow Homer", True), **({} if themes else {"Horses": ("horse", False)})}
    assert all(found.uhd and found.orientation == "landscape" for found in asked.values())
    planned, _until = home.plan(start, kept=["epoch:1870-1914"])
    themes, [(_name, criteria)] = radio.feeds(cfg, planned)
    assert themes == [] and (criteria["query"], criteria["date_begin"], criteria["date_end"]) == ("painting", 1870, 1914)


def test_every_subject_and_genre_has_a_search(home):
    start = home.library.get(home.roses)
    for tag in [*(f"subject:{key}" for key in similar.SUBJECTS), *(f"genre:{key}" for key in similar.NEIGHBOURS), "genre:asia"]:
        _themes, searches = radio.feeds(home.configs.load(), {**home.plan(start)[0], "tags": [tag]})
        assert searches and searches[0][1]["query"]


# The pages


def test_the_pages_name_the_radio_and_say_when_it_stops_early(tmp_path, monkeypatch):
    monkeypatch.setattr(apps, "sources", lambda cfg, available=None: [apps.ARTWORK])
    app = create_app(tmp_path / "data", password="correct horse battery", testing=True)
    library, screen = app.extensions["library"], app.extensions["displays"].get("main")
    app.extensions["configs"].mutate(lambda raw: raw.update(tv={"ip": "192.168.1.50", "mac": "AA:BB:CC:DD:EE:FF"}, language="fr"))
    now = datetime.now(ZoneInfo(screen.configs.load().timezone))
    roses = library.get(library.add(picture(1), title="Roses", artist="Someone", year="1885"))
    found = library.add(picture(2), title="Tulips", kind="discovery", search_id=playlists.RADIO, reason="subject:flowers",
                        source="met", source_id="2")
    planned, until = radio.plan(roses, None, now)
    held = Rotation(library, screen.configs.load().tv.identity)
    held.set_hold(Hold(apps.ARTWORK_ID, until, found, radio=planned), now)
    client = app.test_client()

    def page(path):
        answer = client.get(path, headers={"Authorization": "Basic ZGF5ZnJhbWU6Y29ycmVjdCBob3JzZSBiYXR0ZXJ5"})
        assert answer.status_code == 200
        return answer.text

    assert "<strong>Roses</strong>" in page("/tv/main") and "« Plus comme" not in page("/tv/main")
    for path in ("/", "/gallery"):
        assert "Plus comme « Roses »" in page(path)
    library.delete(found)  # until the next one is found
    assert "<strong>Plus comme celle-ci</strong>" in page("/tv/main")
    held.change_radio(planned["id"], dry=True)
    held.radio_next(now)
    assert "Plus comme « Roses » s’est arrêtée : plus rien d’autre n’en est proche. Retour à l’automatique." in page("/tv/main")


def test_its_name_fits_a_playlist():
    app = Flask(__name__)
    i18n.init_app(app, lambda: "fr")
    with app.test_request_context():
        assert radio.name({"start": {"title": "Roses"}}) == "Plus comme « Roses »"
        assert len(radio.name({"start": {"title": "x" * 300}})) == 80
