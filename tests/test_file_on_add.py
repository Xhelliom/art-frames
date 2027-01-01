"""Filing works in a collection as they are added: the bulk import, Find art and Explorer. No network."""

import base64
import html
import io
import re

import pytest
from PIL import Image

from art_frames import providers
from art_frames.web import create_app

PASSWORD = "file-on-add-password"
AUTH = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}
JSON = {"Accept": "application/json"}


def picture(color, size=(3840, 2160)):
    output = io.BytesIO()
    Image.new("RGB", size, color).save(output, "JPEG")
    return output.getvalue()


@pytest.fixture
def app(tmp_path, monkeypatch):
    def import_artwork(library, source, source_id):
        if source_id == "bad":
            raise OSError("museum down")
        return library.add(picture("teal", (640, 360)), title=f"Work {source_id}", source=source, source_id=source_id)

    monkeypatch.setattr(providers, "import_artwork", import_artwork)
    app = create_app(tmp_path, password=PASSWORD, testing=True)
    configs = app.extensions["configs"]
    config = configs.load()
    config.art.sources = ["met", "nga"]
    configs.save(config)
    return app


@pytest.fixture
def library(app):
    return app.extensions["library"]


@pytest.fixture
def client(app):
    return app.test_client()


def read(client, path):
    response = client.get(path, headers=AUTH)
    assert response.status_code == 200, response.text
    return html.unescape(response.text)


def post(client, path, data, headers=None):
    client.get("/", headers=AUTH)
    with client.session_transaction() as session:
        token = session["csrf"]
    return client.post(path, headers={**AUTH, **(headers or {})}, data={"csrf": token, **data})


def images(*files):
    return {"images": [(io.BytesIO(body), name) for name, body in files]}


def filed(library):
    """{collection name: the titles in it}."""
    return {item["name"]: {art["title"] for art in library.collection_works(item["id"])}
            for item in library.collections()}


def chosen(page):
    """The collection each "File in" of the page has chosen."""
    return [re.findall(r'<option value="([^"]+)" selected>', choice)
            for choice in re.findall(r'<select name="into">(.*?)</select>', page, re.S)]


# The bulk import


def test_the_bulk_import_offers_the_collections_and_files_in_the_chosen_one(client, library):
    shelf = library.add_collection("Ma galerie")
    form = re.search(r"<form[^>]+data-bulk-import.*?</form>", read(client, "/gallery"), re.S).group()
    assert f'<option value="{shelf}">Ma galerie</option>' in form and 'name="into_name"' in form
    response = post(client, "/gallery/import", {"into": shelf, **images(("a.jpg", picture("red")), ("b.jpg", picture("blue")))})
    assert f"collection={shelf}" in response.location
    assert "2 imported. Collection: Ma galerie." in read(client, response.location)
    assert filed(library) == {"Ma galerie": {"a", "b"}}


def test_the_bulk_import_creates_a_new_collection_once(client, library):
    """The page sends one image at a time: the second request finds the collection the first one made."""
    for name, color in (("a.jpg", "red"), ("b.jpg", "blue")):
        answer = post(client, "/gallery/import", {"into": "new", "into_name": "Vacances", **images((name, picture(color)))}, JSON)
    (made,) = library.collections()
    assert answer.get_json()["collection"] == made["id"] and filed(library) == {"Vacances": {"a", "b"}}
    summary = client.get(f"/gallery/import/summary?imported=2&into={made['id']}", headers=AUTH).get_json()
    assert summary["text"] == "2 imported. Collection: Vacances." and f"collection={made['id']}" in summary["url"]


def test_an_image_already_there_is_filed_and_a_small_one_is_not(client, library):
    shelf, known = library.add_collection("Ma galerie"), picture("red")
    post(client, "/gallery/import", images(("a.jpg", known)), JSON)
    assert filed(library) == {"Ma galerie": set()}
    files = images(("a.jpg", known), ("small.jpg", picture("blue", (800, 600))))
    answer = post(client, "/gallery/import", {"into": shelf, **files}, JSON)
    assert [item["status"] for item in answer.get_json()["results"]] == ["duplicate", "small"]
    assert filed(library) == {"Ma galerie": {"a"}}


@pytest.mark.parametrize("choice", [{"into": "gone"}, {"into": "new", "into_name": " "}])
def test_a_collection_that_cannot_be_used_stops_the_import(client, library, choice):
    answer = post(client, "/gallery/import", {**choice, **images(("a.jpg", picture("red")))}, JSON)
    assert answer.status_code == 400 and answer.get_json()["error"]
    assert post(client, "/gallery/import", {**choice, **images(("a.jpg", picture("red")))}).status_code == 302
    assert library.all() == [] and library.collections() == []


# Find art and Explorer


@pytest.mark.parametrize("back", ["discover", "explorer"])
def test_the_added_works_are_filed(client, library, back):
    shelf = library.add_collection("Ma galerie")
    response = post(client, "/import?by=museum&museum=met", {"back": back, "work": ["met:1", "nga:2"], "into": shelf})
    assert response.location.startswith(f"/{back}?") and f"into={shelf}" in response.location
    post(client, "/import", {"back": back, "only": "met:3", "work": ["met:9"], "into": shelf})  # a card's own button
    post(client, "/import", {"back": back, "only": "met:4", "into": ""})
    assert filed(library) == {"Ma galerie": {"Work 1", "Work 2", "Work 3"}}
    assert len(library.all()) == 4


def test_a_new_collection_is_made_once_and_the_result_names_it(app, client, library):
    for work in ("met:1", "met:bad"):
        response = post(client, "/import", {"back": "discover", "work": [work, "nga:2"], "into": "new", "into_name": "Marines"})
    assert filed(library) == {"Marines": {"Work 1", "Work 2"}}
    assert "1 work added to your artwork. Collection: Marines. 1 work could not be added." in read(client, response.location)


def test_a_playlist_and_show_now_file_too(client, library):
    shelf = library.add_collection("Ma galerie")
    post(client, "/playlists/works", {"back": "explorer", "only": "met:1", "do": "create", "playlist_name": "Salon", "into": shelf})
    post(client, "/screen/show-artwork", {"back": "discover", "work": "nga:2", "into": shelf})
    assert filed(library) == {"Ma galerie": {"Work 1", "Work 2"}}
    assert len(library.playlists()[0]["works"]) == 1


@pytest.mark.parametrize("path", ["/import", "/playlists/works", "/screen/show-artwork"])
def test_a_collection_deleted_meanwhile_adds_nothing(client, library, path):
    response = post(client, path, {"back": "discover", "work": "met:1", "do": "create", "playlist_name": "Salon", "into": "gone"})
    assert "Collection was not found" in read(client, response.location)
    assert library.all() == [] and library.playlists() == []


def test_the_pages_offer_the_collections_and_keep_the_choice(client, library, monkeypatch):
    shelf = library.add_collection("Ma galerie")
    item = {"source": "met", "source_id": "1", "title": "Meadow", "artist": "Someone", "year": "1870", "era": None,
            "work_type": "painting", "subjects": ["Landscapes"], "image": "https://example.org/a.jpg",
            "thumb": "https://example.org/a.jpg", "source_url": "https://example.org", "license": "CC0",
            "rights": "Public domain", "width": 5000, "height": 3000}
    for source in ("met", "nga"):
        monkeypatch.setattr(providers.ADAPTERS[source], "search",
                            lambda criteria, cursor=None, source=source: ([dict(item)] if source == "met" else [], None))
    page = read(client, "/discover?q=a")
    assert chosen(page) == [[]] and page.count(f'<option value="{shelf}">Ma galerie</option>') == 1  # the work's sheet
    assert re.search(rf'name="into" value="{shelf}" formaction="/import', page)  # the bar's "File"
    page = read(client, f"/discover?q=a&into={shelf}")
    assert chosen(page) == [[shelf]]
    assert f"into={shelf}" in re.search(r'href="([^"]+)" id="view-mosaic"', page).group(1)
    assert chosen(read(client, "/discover?q=a&into=gone")) == [[]]
