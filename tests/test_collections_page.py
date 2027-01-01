"""Your artwork, My selection: the collection filters, "File" and one collection open (docs/collections.md)."""

import base64
import html
import re

import pytest

from art_frames.web import create_app

PASSWORD = "collections-test-password"
AUTH = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}


@pytest.fixture
def site(tmp_path, image_bytes):
    app = create_app(tmp_path, password=PASSWORD, testing=True)
    library = app.extensions["library"]
    works = [library.add(image_bytes, title=f"Piece {n}") for n in range(3)]
    return app.test_client(), library, works


def read(client, path):
    response = client.get(path, headers=AUTH)
    assert response.status_code == 200, response.text
    return html.unescape(response.text)


def post(client, path, data=None):
    """Send a form and return the page it leads to."""
    client.get("/", headers=AUTH)
    with client.session_transaction() as session:
        token = session["csrf"]
    response = client.post(path, headers=AUTH, data={"csrf": token, **(data or {})})
    assert response.status_code == 302
    return read(client, response.headers["Location"])


def chips(page):
    """The filters as {words: current or not}, without "+ New"."""
    bar = re.search(r'<div class="collection-bar"><nav.*?</nav>', page, re.S).group()
    return {" ".join(re.sub(r"<[^>]+>", "", words).split()): "aria-current" in attributes
            for attributes, words in re.findall(r"<a ([^>]*)>(.*?)</a>", bar, re.S)}


def titles(page):
    return set(re.findall(r"<h2>(Piece \d)</h2>", page))


def checked(page):
    return set(re.findall(r'name="artwork" value="([^"]+)" form="playlist-pick" checked', page))


def test_the_filters_count_the_works_and_narrow_the_page(site):
    client, library, works = site
    gallery, sea = library.add_collection("Ma galerie"), library.add_collection("Bord de mer")
    library.add_to_collection(gallery, works[:2])
    library.add_to_collection(sea, works[:1])
    page = read(client, "/gallery")
    assert chips(page) == {"All 3": True, "Ma galerie 2": False, "Bord de mer 1": False, "No collection 1": False}
    assert titles(page) == {"Piece 0", "Piece 1", "Piece 2"} and "+ New" in page
    page = read(client, f"/gallery?collection={gallery}")
    assert chips(page)["Ma galerie 2"] and not chips(page)["All 3"]
    assert titles(page) == {"Piece 0", "Piece 1"}
    page = read(client, "/gallery?collection=none")
    assert chips(page)["No collection 1"] and titles(page) == {"Piece 2"}
    assert "Remove from" not in page
    assert "collection-bar" not in read(client, "/gallery?view=discoveries")
    assert client.get("/gallery?collection=gone", headers=AUTH).status_code == 302


def test_a_new_collection_opens_empty_and_a_taken_name_is_refused(site):
    client, library, _ = site
    page = post(client, "/collections", {"name": "Ma galerie"})
    assert chips(page)["Ma galerie 0"] and "Nothing filed here yet" in page
    assert "Another collection already has this name" in post(client, "/collections", {"name": "MA GALERIE"})
    assert len(library.collections()) == 1


def test_filing_the_checked_works_keeps_them_checked(site):
    client, library, works = site
    gallery = library.add_collection("Ma galerie")
    page = read(client, "/gallery")
    assert "<span>File</span>" in page and checked(page) == set()
    page = post(client, "/collections/works", {"back": "gallery", "collection": gallery, "artwork": works[:2]})
    assert "2 works filed in Ma galerie." in page and checked(page) == set(works[:2])
    assert chips(page)["Ma galerie 2"] is False and chips(page)["All 3"]
    page = post(client, "/collections/works", {"back": "gallery", "collection": gallery, "artwork": works[:2]})
    assert "Already in Ma galerie." in page
    # From "No collection", the work filed stays in sight, checked, until the next visit.
    page = post(client, "/collections/works?collection=none",
                {"back": "gallery", "collection": gallery, "artwork": works[2:]})
    assert chips(page)["No collection 0"] and checked(page) == {works[2]}
    assert titles(read(client, "/gallery?collection=none")) == set()


def test_filing_in_a_new_collection(site):
    client, library, works = site
    form = {"back": "gallery", "do": "create", "collection_name": "Bord de mer", "artwork": works[:1]}
    page = post(client, "/collections/works", form)
    assert "1 work filed in Bord de mer." in page and checked(page) == {works[0]}
    page = post(client, "/collections/works", form)  # the name is taken now: nothing is lost
    assert "Another collection already has this name" in page and checked(page) == {works[0]}
    form = {**form, "collection_name": "Vide", "artwork": []}
    assert "Check at least one work." in post(client, "/collections/works", form)
    assert [(item["name"], item["count"]) for item in library.collections()] == [("Bord de mer", 1)]


def test_renaming_and_deleting_a_collection(site):
    client, library, works = site
    gallery = library.add_collection("Ma galerie")
    library.add_collection("Bord de mer")
    library.add_to_collection(gallery, works)
    page = post(client, f"/collections/{gallery}/rename", {"name": "Mes & trouvailles"})
    assert chips(page)["Mes & trouvailles 3"]
    assert "Delete “Mes & trouvailles”? No work is deleted: they all stay in Your artwork." in page
    assert "Mes &amp; trouvailles" in client.get(f"/gallery?collection={gallery}", headers=AUTH).text
    assert "Another collection already has this name" in post(client, f"/collections/{gallery}/rename",
                                                              {"name": "bord de mer"})
    page = post(client, f"/collections/{gallery}/delete")
    assert "Collection deleted. Its works are still in Your artwork." in page
    assert chips(page) == {"All 3": True, "Bord de mer 0": False, "No collection 3": False}
    assert len(library.all()) == 3


def test_removing_from_a_collection_leaves_the_work_in_your_artwork(site):
    client, library, works = site
    gallery = library.add_collection("Ma galerie")
    library.add_to_collection(gallery, works)
    assert "Remove from Ma galerie" in read(client, f"/artwork/{works[0]}?collection={gallery}")
    page = post(client, f"/collections/{gallery}/remove", {"artwork": works[0]})
    assert chips(page)["Ma galerie 2"] and titles(page) == {"Piece 1", "Piece 2"}
    assert "The work is still in Your artwork." in page
    assert "Piece 0" in titles(read(client, "/gallery?collection=none"))
