"""The pages of the radio "More like this": its form, its buttons on the TV's page, the Schedule. The TV and the museums are fake."""

import base64
import html
import io
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from PIL import Image

from art_frames import apps, providers
from art_frames.explorer import Catalogue
from art_frames.explorer.listings import Step
from art_frames.network import FetchError
from art_frames.rotation import Hold, Rotation
from art_frames.web import create_app

PASSWORD = "correct horse battery"
AUTH = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode(), "Accept-Language": "fr"}


def picture(number):
    output = io.BytesIO()
    Image.new("RGB", (640, 360), (number * 25 % 256, 90, 160)).save(output, "JPEG")
    return output.getvalue()


def record(number):
    return {"source": "met", "source_id": str(number), "title": f"Flowers {number}", "artist": f"Painter {number}",
            "year": "1880", "begin_year": 1880, "end_year": 1880, "work_type": "painting", "era": None, "license": "CC0",
            "rights": "Public domain", "source_url": "https://example.org/1", "image": f"https://example.org/{number}.jpg",
            "thumb": "https://example.org/t.jpg", "small": f"https://example.org/{number}s.jpg", "width": 6000,
            "height": 4000, "subjects": ["Flowers"], "department": "", "classification": "Painting"}


class Museum:
    FILTERS, HOSTS = frozenset(), {"example.org"}
    error = None

    def artwork(self, object_id):
        return record(int(object_id))

    def fetch(self, url, **_):
        if self.error:
            raise self.error
        return picture(int(re.search(r"(\d+)\.jpg", url).group(1)))


class TV:
    def __init__(self):
        self.awake, self.stored, self.current, self.sent = True, {}, None, 0

    def status(self):
        return {"awake": self.awake, "playing": False, "paired": True, "known": True}

    def wake(self):
        raise AssertionError("the TV must not be woken")

    def current_artwork(self):
        return self.current

    def publish(self, image, owned, record_upload, *, keep=()):
        assert self.awake
        self.sent += 1
        self.current = f"upload-{self.sent}"
        self.stored[self.current] = image
        record_upload(self.current)
        return self.current, self.remove_old([*owned, self.current], self.current, keep), True

    def remove_old(self, owned, selected, keep=()):
        self.stored = {key: value for key, value in self.stored.items() if key == selected or key in keep}
        return list(self.stored)

    def select(self, content_id):
        self.current = content_id
        return True


class Home:
    def __init__(self, app, museum):
        self.app, self.museum, self.client = app, museum, app.test_client()
        self.library, self.displays = app.extensions["library"], app.extensions["displays"]
        self.tvs = {}
        catalogue = Catalogue(self.library.root / "explorer")
        catalogue.progress("met")
        catalogue.save("met", Step({}, [record(number) for number in range(1, 9)]), now=1)
        for number in range(1, 9):
            catalogue.put_thumb(catalogue.get("met", str(number)), b"a thumbnail")
        self.roses = self.library.add(picture(0), title="Roses", artist="Someone Else", year="1885")
        self.plug("main")

    def plug(self, tv):
        self.tvs[tv] = TV()
        self.displays.get(tv).controller.tv_factory = lambda cfg: self.tvs[tv]

    def hold(self, tv="main"):
        cfg = self.displays.get(tv).configs.load()
        return Rotation(self.displays.get(tv).library, cfg.tv.identity).active_hold(datetime.now(ZoneInfo(cfg.timezone)))

    def page(self, path="/tv/main", code=200):
        response = self.client.get(path, headers=AUTH)
        assert response.status_code == code
        return html.unescape(response.text)

    def post(self, path, follow=True, **data):
        csrf = re.search(r'name="csrf" value="([^"]+)"', self.page()).group(1)
        response = self.client.post(path, headers=AUTH, data={"csrf": csrf, **data})
        if not follow:
            return response
        assert response.status_code == 302, response.text
        return self.page(response.location)

    def launch(self, **data):
        return self.post("/radio?tv=main", **{"artwork": self.roses, "tag": ["subject:flowers"], "every": "15", "until": "2h", **data})


@pytest.fixture
def home(tmp_path, monkeypatch):
    museum = Museum()
    monkeypatch.setitem(providers.ADAPTERS, "met", museum)
    monkeypatch.setattr(providers, "fetch", museum.fetch)
    monkeypatch.setattr(apps, "sources", lambda cfg, available=None: [apps.ARTWORK])  # as with installed layouts
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    app.extensions["configs"].mutate(lambda raw: (
        raw.update(tv={"ip": "192.168.1.50", "mac": "AA:BB:CC:DD:EE:FF"}), raw["art"].update(sources=["met"])))
    return Home(app, museum)


def links(page):
    return [url for url in re.findall(r'href="([^"]+)" data-radio-open>(?:<svg.*?</svg>)?Plus comme celle-ci', page, re.S)]


def checked(page, name):
    return re.findall(rf'name="{name}" value="([^"]+)" checked', page)


# The form


def test_it_opens_from_the_tv_your_artwork_and_explorer(home):
    assert home.displays.get("main").controller.tick() == "published"
    for path in ("/tv/main", f"/artwork/{home.roses}"):
        (url,) = links(home.page(path))
        form = home.page(url)
        assert "Roses, Someone Else, 1885" in form and f"/artwork/{home.roses}/thumb.jpg" in form
    found = links(home.page("/explorer?by=museum&museum=met"))
    assert len(found) == 8
    form = home.page(found[0])
    assert "/explorer/thumb/met/" in form and "Lancer sur" in form


def test_the_labels_come_off_and_one_must_stay(home):
    form = home.page(f"/radio?artwork={home.roses}")
    assert checked(form, "tag") == ["artist:else someone", "subject:flowers", "theme:bouquets"] and "Fleurs" in form
    assert checked(form, "every") == ["15"] and checked(form, "until") == ["2h"]
    refused = home.launch(follow=False, tag=[], every="60", until="stop")
    text = html.unescape(refused.text)
    assert refused.status_code == 400 and "Gardez au moins une étiquette." in text and home.hold() is None
    assert checked(text, "tag") == [] and checked(text, "every") == ["60"] and checked(text, "until") == ["stop"]
    home.launch()
    assert home.hold().radio["tags"] == ["subject:flowers"]


def test_what_it_cannot_start_from(home):
    unknown = home.library.add(picture(9), title="Untitled", artist="")
    assert "On en sait trop peu" in home.page(f"/radio?artwork={unknown}")
    for wrong in ("", "?artwork=gone", "?work=met:999", "?work=nga:1", "?work=met"):
        home.page("/radio" + wrong, code=404)
    for wrong in ({"every": "5"}, {"every": "x"}, {"until": "never"}):
        assert home.launch(follow=False, **wrong).status_code == 400


def test_cancel_goes_back_to_the_page_it_came_from_on_this_site_only(home):
    def cancel(referrer):
        page = home.client.get(f"/radio?artwork={home.roses}", headers={**AUTH, "Referer": referrer}).text
        return html.unescape(re.search(r'href="([^"]+)" data-radio-cancel', page).group(1))
    assert cancel("http://localhost/explorer?by=museum&museum=met") == "/explorer?by=museum&museum=met"
    assert cancel("https://evil.example/gallery") == cancel("") == "/tv/main"


def test_on_the_tv_chosen(home):
    other = home.displays.add("Bedroom", "192.168.1.51")
    home.plug(other)
    form = home.page(f"/radio?artwork={home.roses}")
    assert "Sur quelle télé" in form and checked(form, "tv") == ["main"]
    page = home.launch(tv=other)
    assert "<strong>Plus comme celle-ci</strong>" in page and "<strong>Roses</strong>" in page and "Bedroom" in page
    assert home.hold(other).radio and home.hold() is None


def test_nothing_close_or_a_silent_museum_is_said_in_french(home):
    home.museum.error = FetchError("down")
    assert "Un musée n’a pas répondu" in home.launch() and home.hold() is None


# While it plays


def test_the_tv_s_page_says_what_plays_until_when_and_then(home):
    page = home.launch(work="met:3")
    banner = re.search(r'id="now-playing">.*?</section>', page, re.S).group()
    assert "<strong>Plus comme celle-ci</strong>" in banner and "<strong>Flowers 3</strong><small>Point de départ</small>" in banner
    assert re.search(r"<strong>\d\d:\d\d</strong><small>Jusqu’à</small>", banner)
    assert "<strong>Ma sélection</strong><small>Ensuite</small>" in banner
    for button in ("Garder", "Ne plus montrer", "Suivante", "Arrêter", "En faire une playlist"):
        assert f"{button}</button>" in page
    assert not links(page)
    assert "<strong>Sans heure de fin</strong><small>Jusqu’à l’arrêt</small>" in home.launch(until="stop")


def test_next_then_stop(home):
    home.launch()
    first = home.hold().art_id
    assert "a changé." in home.post("/screen/radio/next?tv=main")
    assert home.hold().art_id != first
    home.tvs["main"].awake = False
    assert "reste comme elle est" in home.post("/screen/radio/next?tv=main")
    page = home.post("/screen/resume?tv=main")
    assert home.hold() is None and "Suivante</button>" not in page
    for path in ("next", "playlist"):  # from a page drawn before
        assert "déjà terminée" in home.post(f"/screen/radio/{path}?tv=main")


def test_next_without_another_work_ready(home):
    home.launch()
    home.museum.error = FetchError("down")
    assert "Aucune autre œuvre n’est encore prête" in home.post("/screen/radio/next?tv=main")
    assert home.hold().radio


def test_keep_and_never_show_again(home):
    home.launch()
    kept = home.hold().art_id
    assert "Gardée" in home.post(f"/artwork/{kept}/keep?tv=main", back="now")
    home.post("/screen/radio/next?tv=main")
    second = home.hold().art_id
    page = home.post(f"/artwork/{second}/reject?tv=main", back="now")
    assert "ne sera plus montrée" in page and home.hold().radio and home.hold().art_id not in (kept, second)


def test_made_a_playlist_it_offers_the_works_kept_since(home):
    home.launch()
    page = home.post("/screen/radio/playlist?tv=main")
    assert "Dans vos playlists : Plus comme « Roses »" in page
    assert "En faire une playlist" not in page and "gardées depuis" not in page
    kept = home.hold().art_id
    assert "gardées depuis" in home.post(f"/artwork/{kept}/keep?tv=main", back="now")
    assert "gardées depuis" not in home.post("/screen/radio/playlist?tv=main")
    (made,) = home.library.playlists()
    assert kept in made["works"]


@pytest.mark.parametrize("layouts", [True, False])
def test_the_schedule_says_that_a_radio_plays(home, monkeypatch, layouts):
    if not layouts:
        monkeypatch.setattr(apps, "sources", lambda cfg, available=None: [])
    home.launch()
    page = home.page("/tv/main/schedule")
    assert re.search(r"Radio en cours : Plus comme « Roses », jusqu’à \d\d:\d\d, puis ", page)
    assert "En ce moment, automatique" not in page


def test_without_layouts_the_schedule_names_any_choice_by_hand(home, monkeypatch):
    monkeypatch.setattr(apps, "sources", lambda cfg, available=None: [])
    cfg = home.displays.get("main").configs.load()
    Rotation(home.library, cfg.tv.identity).set_hold(Hold(apps.ARTWORK_ID, None, home.roses), datetime.now(ZoneInfo(cfg.timezone)))
    assert "« Roses »" in re.search(r'hold-banner.*?</form>', home.page("/tv/main/schedule"), re.S).group()
