"""The Explorer tab of Artwork: the local catalogue by museum, category and collection. No network."""

import base64
import html
import io
import re
import socket
import threading
from datetime import datetime

import pytest
from PIL import Image

from art_frames import providers
from art_frames.explorer import catalogue as catalogue_module
from art_frames.explorer.listings import Step
from art_frames.providers import STRICT
from art_frames.web import EXPLORER_PAGE, create_app

PASSWORD = "correct horse battery"
AUTH = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}
FRENCH = {"Accept-Language": "fr-CH,fr;q=0.9,en;q=0.8"}


def picture(format):
    output = io.BytesIO()
    Image.new("RGB", (640, 360), "teal").save(output, format)
    return output.getvalue()


def work(source, number, title="River", year=1850, **changes):
    return {
        "source": source, "source_id": str(number), "title": f"{title} {number}", "artist": "Someone",
        "year": str(year), "begin_year": year, "end_year": year, "work_type": "painting", "era": None,
        "license": "CC0", "rights": "Public domain", "source_url": "https://example.org/1",
        "image": "https://example.org/i.jpg", "thumb": "https://example.org/t.jpg",
        "small": f"https://example.org/{number}.jpg", "width": 6000, "height": 4000, "subjects": ["painting"],
        "department": "French", "classification": "Painting", **changes,
    }


def add(app, *works):
    catalogue = app.extensions["explorer"].catalogue
    for source in {item["source"] for item in works}:
        catalogue.progress(source)
        catalogue.save(source, Step({}, [item for item in works if item["source"] == source]), now=1)
    for item in works:
        catalogue.put_thumb(catalogue.get(item["source"], item["source_id"]), picture("WEBP"))


@pytest.fixture
def app(tmp_path):
    app = create_app(tmp_path, password=PASSWORD, testing=True)
    configs = app.extensions["configs"]
    config = configs.load()
    config.art.sources = ["met", "nga"]
    configs.save(config)
    return app


@pytest.fixture
def filled(app):
    add(app, work("nga", 1), work("nga", 2, year=1650, department="Dutch"), work("nga", 3, "Portrait"),
        work("met", 4, department="European Paintings"), work("rijks", 5))
    return app


@pytest.fixture
def imports(app, monkeypatch):
    asked = []

    def import_artwork(library, source, source_id):
        asked.append((source, source_id))
        return library.add(picture("JPEG"), title=f"Work {source_id}", source=source, source_id=source_id)

    monkeypatch.setattr(providers, "import_artwork", import_artwork)
    return asked


def page(app, path, status=200, language=None):
    response = app.test_client().get(path, headers={**AUTH, **(language or FRENCH)})
    assert response.status_code == status, response.text
    return html.unescape(response.text)


def post(app, path, data):
    client = app.test_client()
    client.get("/", headers=AUTH)
    with client.session_transaction() as session:
        token = session["csrf"]
    return client.post(path, headers=AUTH, data={"csrf": token, "back": "explorer", **data})


def titles(text):
    return sorted(re.findall(r"<h2>([^<]+ \d+)</h2>", text))


def tiles(text):
    return re.findall(r"<strong>([^<]+)</strong><span class=\"small\">([^<]+)<", text)


def test_the_tab_opens_on_the_enabled_museums_that_have_works(filled):
    text = page(filled, "/explorer")
    tabs = re.search(r'<nav class="tabs underline page-tabs".*?</nav>', text).group(0)
    assert re.search(r'aria-current="page">Explorer<', tabs)
    assert [label in text for label in ("Par musée", "Par catégorie", "Thèmes")] == [True] * 3
    assert ">Themes</a>" in page(filled, "/explorer", language={"Accept-Language": "en"})
    # The Rijksmuseum has a work but is turned off.
    assert tiles(text) == [(providers.PROVIDERS["nga"], "3 œuvres"), (providers.PROVIDERS["met"], "1 œuvre")]
    assert titles(page(filled, "/explorer?by=museum&museum=nga")) == ["Portrait 3", "River 1", "River 2"]


def test_a_category_is_narrowed_by_department_and_epoch(filled):
    assert tiles(page(filled, "/explorer?by=category")) == [("Portraits", "1 œuvre"), ("Paysages", "3 œuvres")]
    address = "/explorer?by=category&category=landscapes"
    text = page(filled, address)
    assert titles(text) == ["River 1", "River 2", "River 4"]
    assert "1600 – 1699 · Siècle d’or et baroque (1)" in text and "European Paintings (1)" in text
    assert titles(page(filled, address + "&epoch=1800-1869")) == ["River 1", "River 4"]
    assert titles(page(filled, address + "&epoch=1800-1869&department=nga:French")) == ["River 1"]
    # Each list keeps the other choices that are possible.
    text = page(filled, address + "&department=nga:French")
    assert titles(text) == ["River 1"] and "Dutch (1)" in text and "1600 – 1699" not in text
    assert "Aucune œuvre ici" in page(filled, address + "&epoch=1600-1699&department=nga:French")


def test_a_collection_is_offered_once_it_is_large_enough(app, monkeypatch):
    add(app, work("nga", 1, "Venice"), work("nga", 2, "Venice"), work("nga", 3))
    assert tiles(page(app, "/explorer?by=collection")) == []
    monkeypatch.setattr(catalogue_module.rules, "COLLECTION_MINIMUM", 2)
    assert tiles(page(app, "/explorer?by=collection")) == [("Venise", "2 œuvres")]
    assert titles(page(app, "/explorer?by=collection&collection=venice")) == ["Venice 1", "Venice 2"]
    assert "← Tous les thèmes" in page(app, "/explorer?by=collection&collection=venice")


def test_the_scroll_gets_the_next_works_alone(app):
    add(app, *(work("nga", number) for number in range(EXPLORER_PAGE + 2)))
    address = "/explorer?by=museum&museum=nga"
    first = page(app, address)
    assert len(titles(first)) == EXPLORER_PAGE
    link = re.search(r'href="([^"]+)" data-explorer-more>', first).group(1)  # also works without JavaScript
    plain, part = page(app, link), page(app, link + "&part=works")
    assert "<html" in plain and "<html" not in part
    assert titles(plain) == titles(part) and len(titles(part)) == 2
    assert not set(titles(part)) & set(titles(first))
    assert "data-explorer-more" not in part


@pytest.mark.parametrize("query", [
    "by=artist", "by=museum&museum=louvre", "by=museum&museum=rijks", "by=category&category=hats",
    "by=collection&collection=none", "by=category&category=sea&epoch=1066", "by=museum&museum=nga&page=x",
    "by=category&category=sea&department=rijks:Any", "by=museum&museum=nga&department=met:French",
    "by=museum&museum=nga&page=99999999999999999999",
])
def test_unknown_values_are_refused(filled, query):
    page(filled, "/explorer?" + query, 400)


def test_a_thumbnail_is_served_from_the_disk_or_not_at_all(filled):
    client = filled.test_client()
    found = client.get("/explorer/thumb/nga/1.webp", headers=AUTH)
    assert (found.status_code, found.mimetype) == (200, "image/webp") and "max-age" in found.headers["Cache-Control"]
    for path in ("nga/99", "nga/abc", "NGA/1"):
        assert client.get(f"/explorer/thumb/{path}.webp", headers=AUTH).status_code == 404
    assert client.get("/explorer/thumb/nga/1.webp").status_code == 401


def test_browsing_never_uses_the_network(filled, monkeypatch):
    calls, here = [], threading.get_ident()

    def watch(owner, name):
        real = getattr(owner, name)

        def call(*args, **kwargs):
            # Another test of this worker may have left a TV search running: only the pages' own calls count.
            if threading.get_ident() != here:
                return real(*args, **kwargs)
            calls.append((name, args))
            raise OSError("network")
        monkeypatch.setattr(owner, name, call)

    for name in ("connect", "connect_ex"):
        watch(socket.socket, name)
    for name in ("getaddrinfo", "create_connection"):
        watch(socket, name)
    for path in ("", "?by=category", "?by=collection", "?by=museum&museum=nga", "?by=museum&museum=nga&part=works",
                 "?by=category&category=landscapes&epoch=1800-1869&department=nga:French"):
        text = page(filled, "/explorer" + path)
        assert not re.search(r'<img[^>]+src="(?!/)', text)  # nor does the browser
    page(filled, "/explorer/thumb/nga/99.webp", 404)
    assert calls == []


def test_an_empty_catalogue_says_when_it_fills(app):
    assert "Rien à explorer pour l’instant" in page(app, "/explorer")


def test_each_work_is_added_put_in_a_playlist_or_shown(filled, imports):
    library, address = filled.extensions["library"], "?by=museum&museum=nga"
    text = page(filled, "/explorer" + address)
    for label in ("Ajouter à Ma sélection", "Ajouter à une playlist", "Afficher maintenant"):
        assert text.count(label + '<span class="sr-only">') == 3
    response = post(filled, "/import" + address, {"only": "nga:1"})
    assert response.headers["Location"].startswith("/explorer?") and "museum=nga" in response.headers["Location"]
    post(filled, "/playlists/works" + address, {"only": "nga:2", "do": "create", "playlist_name": "Fleuves"})
    response = post(filled, "/screen/show-artwork" + address, {"only": "nga:3"})
    assert response.headers["Location"].startswith("/explorer?") and "job=" in response.headers["Location"]
    assert imports == [("nga", "1"), ("nga", "2"), ("nga", "3")]
    assert [(item["name"], len(item["works"])) for item in library.playlists()] == [("Fleuves", 1)]
    text = page(filled, "/explorer" + address)
    assert text.count("data-work-owned>") == 3  # all three now say "In My selection"


def at(app, hour):
    made = app.extensions["explorer"]
    made.clock = datetime(2026, 12, 12, hour).astimezone().timestamp
    made.settings = lambda: (["met", "nga"], STRICT, "")  # no zone: the computer's
    return made


def test_the_empty_tab_offers_to_fill_now_and_shows_the_series(app):
    made = at(app, 12)
    text = page(app, "/explorer")
    assert "Rien à explorer pour l’instant" in text and ">Remplir maintenant</button>" in text
    response = post(app, "/explorer/fill", {})
    assert response.status_code == 302 and response.headers["Location"].startswith("/explorer")
    assert made.series == {"met": 0, "nga": 0}
    made.series["nga"] = 12
    text = page(app, "/explorer")
    assert "Remplissage en cours : 12 œuvres sur 400" in text and "data-running" in text
    assert "Remplir maintenant" not in text
    post(app, "/explorer/fill", {})  # a second click starts nothing
    assert made.series == {"met": 0, "nga": 12}


def test_the_foot_of_a_filled_tab_offers_to_fill_now(filled):
    at(filled, 12)
    for address in ("/explorer", "/explorer?by=museum&museum=nga"):
        assert page(filled, address).count(">Remplir maintenant</button>") == 1
    response = post(filled, "/explorer/fill?by=museum&museum=nga", {})
    assert response.headers["Location"].startswith("/explorer?by=museum&museum=nga")


def test_at_night_the_tab_says_the_filling_runs(app):
    made = at(app, 2)
    text = page(app, "/explorer")
    assert "Remplir maintenant" not in text and "Le remplissage de nuit est en cours." in text
    post(app, "/explorer/fill", {})
    assert made.series is None


def test_the_demo_never_asks_a_museum(tmp_path):
    app = create_app(tmp_path, demo=True, testing=True)
    client = app.test_client()
    assert "Fill now" not in client.get("/explorer").text
    with client.session_transaction() as session:
        token = session["csrf"]
    assert client.post("/explorer/fill", data={"csrf": token}).status_code == 404
