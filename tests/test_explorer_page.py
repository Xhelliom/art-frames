"""The Explorer tab of Artwork: the local catalogue by museum, category and collection. No network."""

import base64
import html
import io
import json
import re
import shutil
import socket
import subprocess
import threading
from datetime import UTC, datetime
from pathlib import Path

import pytest
from PIL import Image

from art_frames import jobs as jobs_module
from art_frames import providers
from art_frames.explorer import catalogue as catalogue_module
from art_frames.explorer import listings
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
    return re.findall(r"<strong>([^<]+)</strong><span class=\"small\"[^>]*>([^<]+)<", text)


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


def test_each_work_is_a_tile_that_says_yours_and_opens_a_sheet_with_every_action(filled, imports):
    library, address = filled.extensions["library"], "/explorer?by=museum&museum=nga"
    library.add_playlist("Noel")
    library.add_collection("Ma galerie")
    post(filled, "/import?by=museum&museum=nga", {"only": "nga:1"})
    text = page(filled, address)
    # The tile: the picture, named for a screen reader, the box and "Yours" on the work already here.
    tiles_ = re.findall(r'<div class="work-picture art-tile">(.*?)</div>', text, re.S)
    assert len(tiles_) == 3
    assert all('data-work-preview' in tile and 'name="work"' in tile and "<button" not in tile for tile in tiles_)
    assert '<span class="sr-only">River 1 · Someone</span>' in tiles_[0]
    assert ["À vous" in tile and "data-work-owned>" in tile for tile in tiles_] == [True, False, False]
    sheet = re.search(r"<dialog[^>]+data-preview-work.*?</dialog>", text, re.S).group(0)
    for label in ("Ajouter à Ma sélection", "Afficher sur la TV", "Plus comme celle-ci", "Ajouter à une playlist",
                  "Ranger dans une collection", "Fiche du musée", "Noel ou une nouvelle", "Ma galerie ou une nouvelle"):
        assert label in sheet
    assert 'formaction="/screen/show-artwork?' in sheet and 'formaction="/playlists/works?' in sheet


def at(app, hour):
    made = app.extensions["explorer"]
    made.clock = datetime(2026, 12, 12, hour).astimezone().timestamp
    made.settings = lambda: (["met", "nga"], STRICT, "")  # no zone: the computer's
    return made


def test_a_work_without_subjects_says_so_and_can_be_added(app, imports):
    add(app, work("nga", 1), work("nga", 2, subjects=[]))
    assert tiles(page(app, "/explorer")) == [(providers.PROVIDERS["nga"], "2 œuvres")]
    text = page(app, "/explorer?by=museum&museum=nga")
    cards = re.findall(r'<article class="card art-card"( data-undescribed)?>.*?<h2>([^<]+)</h2>', text, re.S)
    assert cards == [("", "River 1"), (" data-undescribed", "River 2")]
    assert 'data-preview-undescribed hidden>Le musée ne décrit pas ce que montre cette image.</p>' in text
    assert post(app, "/import", {"only": "nga:2"}).status_code == 302
    assert imports == [("nga", "2")]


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


def test_the_counts_a_series_changes_are_marked_for_the_script(filled):
    assert re.search(r'data-explorer-count="nga">3 œuvres<', page(filled, "/explorer"))
    assert re.search(r'data-explorer-count="nga">3 œuvres<', page(filled, "/explorer?by=museum&museum=nga"))


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed")
def test_the_counts_of_an_open_page_follow_the_series():
    source = (Path(providers.__file__).parents[1] / "static" / "app.js").read_text()
    block = source[source.index("// BEGIN explorer-grown"):source.index("// END explorer-grown")]
    assert "explorerGrown(document, page);" in source
    program = block + """
    const made = (count, next) => {
      const label = {dataset: {explorerCount: "nga"}, textContent: count};
      const grid = {links: next ? [next] : [], append(link) { this.links.push(link); },
                    querySelector() { return this.links[0] || null; }};
      return {label, grid, importNode: (node) => node, querySelectorAll: () => [label],
              querySelector: (name) => ({"[data-explorer-works]": grid, "[data-explorer-next]": grid.links[0]})[name] || null};
    };
    const open = made("192 works", null), same = made("192 works", null);
    explorerGrown(open, made("200 works", "more"));
    explorerGrown(same, made("192 works", "more"));
    console.log(JSON.stringify([open.label.textContent, open.grid.links, same.grid.links]));
    """
    found = subprocess.run(["node", "-e", program], capture_output=True, text=True, check=True, timeout=30).stdout
    assert json.loads(found) == ["200 works", ["more"], []]


class Stub(listings.Listing):
    """A museum of one work, or that cannot be reached."""

    HOSTS, WORKERS = {"example.org"}, 1

    def __init__(self, key, error=None):
        super().__init__()
        self.KEY, self.error = key, error

    def due(self, progress, now):
        return None if progress["complete_at"] else "complete"

    def step(self, task):
        if self.error:
            raise self.error
        return Step(None, [work(self.KEY, 1)])


def test_each_museum_says_how_its_filling_went(app):
    made = app.extensions["explorer"]
    now = [datetime(2026, 12, 12, 12, tzinfo=UTC).timestamp()]
    made.clock = lambda: now[0]
    made.settings = lambda: (["met", "nga"], STRICT, "UTC")  # the household's, as the app's settings
    made.fetch, made.free = lambda url, **_: picture("JPEG"), lambda folder: 10**12
    made.listings = {"met": Stub("met", TimeoutError()), "nga": Stub("nga")}
    post(app, "/explorer/fill", {})
    for _ in range(3):
        made.tick()
    text = page(app, "/explorer")
    assert "data-running" in text and "1 œuvre" in museum_state(text, "nga")
    assert museum_state(text, "met") == "en attente, nouvel essai à 12:02"
    for _ in range(30):
        if made.series is not None:
            now[0] += 120
            made.tick()
    text = page(app, "/explorer")
    assert museum_state(text, "met") == "ne répond pas" and museum_state(text, "nga") == "1 œuvre"
    assert "Remplissage incomplet : 1 œuvre ajoutée." in text and "1 musée n’a pas répondu." in text
    assert "Remplissage terminé" not in text
    assert museum_empty(text) == ["nga"]  # it has no other work; the one that did not answer is not said empty
    made.listings["met"].error = None
    post(app, "/explorer/fill", {})
    for _ in range(5):
        made.tick()
    text = page(app, "/explorer")
    assert museum_state(text, "met") == "1 œuvre" and "Remplissage terminé : 1 œuvre ajoutée." in text


def museum_empty(text):
    """The museums the page says have nothing more to add."""
    return [key for key, line in re.findall(r'<li data-museum="(\w+)">(.*?)</li>', text, re.S)
            if "plus rien à ajouter pour l’instant" in html.unescape(line)]


def museum_state(text, key):
    found = re.search(rf'data-museum="{key}">.*?<span class="museum-state">(.*?)</span>', text, re.S)
    return html.unescape(found[1]).strip()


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


def test_the_bar_of_the_chosen_works_and_its_panels(filled, imports):
    library, address = filled.extensions["library"], "/explorer?by=museum&museum=nga"
    library.add_playlist("Noel")
    library.add_collection("Ma galerie")
    text = page(filled, address)
    # "Choose" is a link to the same page in the mode; out of it the style hides the boxes and the bar.
    assert 'class="explorer-page chosen" data-choose' in text and "choose=1" in text
    assert 'class="explorer-page chosen choosing"' in page(filled, address + "&choose=1")
    bar = re.search(r'<div class="choose-actions".*?</form>', text, re.S).group(0)
    assert [word in bar for word in ("Ajouter", "Playlist", "Ranger", "Afficher")] == [True] * 4
    assert bar.count("Elles rejoignent aussi Ma sélection.") == 2 and "data-collection-into" not in bar
    # A row of the "File" panel adds the works, then files them; one that is yours is only filed.
    shelf = library.collections()[0]["id"]
    post(filled, "/import?by=museum&museum=nga", {"only": "nga:1"})
    post(filled, "/import?by=museum&museum=nga", {"work": ["nga:1", "nga:2"], "into": shelf})
    post(filled, "/import?by=museum&museum=nga", {"work": ["nga:1", "nga:2"], "into_name": "Eaux"})
    assert imports == [("nga", "1"), ("nga", "2")]
    assert [item["count"] for item in library.collections()] == [2, 2]
    post(filled, "/playlists/works?by=museum&museum=nga", {"work": ["nga:1", "nga:2"], "playlist": library.playlists()[0]["id"]})
    assert len(library.playlists()[0]["works"]) == 2 and len(imports) == 2


def test_a_work_that_fails_is_named_in_the_job_and_the_others_are_added(filled, monkeypatch):
    def import_artwork(library, source, source_id):
        if source_id == "2":
            raise OSError("museum down")
        return library.add(picture("JPEG"), title=f"Work {source_id}", source=source, source_id=source_id)

    monkeypatch.setattr(providers, "import_artwork", import_artwork)
    response = post(filled, "/import?by=museum&museum=nga", {"work": ["nga:1", "nga:2", "nga:3"]})
    # The choice is over: no work stays chosen.
    assert "work=" not in response.headers["Location"] and "job=" in response.headers["Location"]
    assert filled.extensions["displays"].jobs.history[0].public()["progress"]["missed"] == ["nga:2"]
    assert len(filled.extensions["library"].all()) == 2


def test_a_full_queue_is_said_and_the_works_stay_chosen(filled, imports, monkeypatch):
    monkeypatch.setattr(jobs_module, "QUEUE_LIMIT", 0)
    response = post(filled, "/import?by=museum&museum=nga", {"work": ["nga:1", "nga:3"]})
    assert "work=nga:1&work=nga:3" in response.headers["Location"].replace("%3A", ":")
    assert imports == []
