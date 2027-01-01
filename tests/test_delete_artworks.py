"""Delete kept artworks from Your artwork: one, or the checked ones, after a confirmation that names what changes."""

import base64
import html
import re

import pytest

from art_frames.library import VARIANTS
from art_frames.web import create_app

PASSWORD = "delete-test-password"
AUTH = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}


@pytest.fixture
def site(tmp_path, image_bytes):
    app = create_app(tmp_path, password=PASSWORD, testing=True)
    library = app.extensions["library"]
    works = [library.add(image_bytes, title=f"Piece {n}") for n in range(3)]
    return app.test_client(), library, works


def read(client, path, **headers):
    response = client.get(path, headers={**AUTH, **headers})
    assert response.status_code == 200, response.text
    return html.unescape(response.text)


def send(client, data, query=""):
    client.get("/", headers=AUTH)
    with client.session_transaction() as session:
        token = session["csrf"]
    return client.post("/gallery/delete" + query, headers=AUTH, data={"csrf": token, "back": "gallery", **data})


def question(client, art_id, **headers):
    """The words of the confirmation on this artwork's page."""
    page = read(client, f"/artwork/{art_id}", **headers)
    card = re.search(rf'name="artwork" value="{art_id}"><input type="hidden" name="confirmed".*?</form>', page, re.S)
    return re.search(r'class="confirm-text">(.*?)</span>', card.group(), re.S).group(1)


def files_of(library, art_id):
    return [variant for variant in VARIANTS if library.path_for(art_id, variant).exists()]


def test_the_page_of_a_work_names_the_playlists_and_collections_of_its_work(site):
    client, library, works = site
    gallery, sea = library.add_collection("Ma galerie"), library.add_collection("Bord de mer")
    library.add_to_collection(gallery, works[:2])
    library.add_to_collection(sea, works[:1])
    by_hand, following = library.add_playlist("Noël & co"), library.add_playlist("Été")
    library.add_to_playlist(by_hand, works[:1])
    library.follow_collections(following, [gallery])  # it plays the work through the collection
    assert question(client, works[0]) == ("Delete “Piece 0”? Its image file is erased for good. "
                                        "Playlists affected: Noël & co and Été. "
                                        "Collections affected: Bord de mer and Ma galerie.")
    assert question(client, works[1]).endswith("Playlist affected: Été. Collection affected: Ma galerie.")
    assert question(client, works[2]) == "Delete “Piece 2”? Its image file is erased for good."


def test_deleting_one_work_takes_it_out_everywhere_and_erases_its_files(site):
    client, library, works = site
    gallery, playlist = library.add_collection("Ma galerie"), library.add_playlist("Noël")
    library.add_to_collection(gallery, works)
    library.add_to_playlist(playlist, works[:2])
    for day in ("2026-12-01", "2026-12-02"):
        library.choose(day, playlist=playlist)  # both works are in the playlist's cycle
    library.tile(works[0])
    assert {"original", "display", "thumb", "tile"} <= set(files_of(library, works[0]))
    response = send(client, {"artwork": works[0], "confirmed": "1"}, f"?collection={gallery}")
    assert response.status_code == 302 and f"collection={gallery}" in response.headers["Location"]
    page = read(client, response.headers["Location"])
    assert "1 work deleted." in page and "Piece 0" not in page
    assert {art["id"] for art in library.all()} == set(works[1:])
    assert library.get_playlist(playlist)["works"] == [works[1]]
    assert library.collections()[0]["count"] == 2
    assert files_of(library, works[0]) == [] and files_of(library, works[1])
    assert library.state("art_cycle:" + playlist) == [works[1]]


def test_the_checked_works_are_deleted_only_once_confirmed(site):
    client, library, works = site
    playlist, gallery = library.add_playlist("Noël"), library.add_collection("Ma galerie")
    library.add_to_playlist(playlist, works[:1])
    library.add_to_collection(gallery, works[1:2])
    assert "choose-actions" in read(client, "/gallery")
    response = send(client, {"artwork": works[:2]})
    asked = html.unescape(response.text)
    assert response.status_code == 200 and "Delete 2 works?" in asked
    assert "Playlist affected: Noël. Collection affected: Ma galerie." in asked
    assert "Piece 0" in asked and "Piece 1" in asked and "Piece 2" not in asked
    assert len(library.all()) == 3 and all(files_of(library, art_id) for art_id in works)
    cancel = re.search(r'<a class="button outline" href="([^"]+)"', asked).group(1)
    assert read(client, cancel).count('form="playlist-pick" checked') == 2  # Cancel keeps them checked
    named = re.findall(r'name="artwork" value="([^"]+)"', asked)
    assert set(named) == set(works[:2])
    response = send(client, {"artwork": named, "confirmed": "1"})
    assert "2 works deleted." in read(client, response.headers["Location"])
    assert [art["id"] for art in library.all()] == [works[2]]
    assert not any(files_of(library, art_id) for art_id in works[:2])


def test_nothing_checked_an_unknown_work_and_a_discovery_delete_nothing(site, image_bytes):
    client, library, _ = site
    found = library.add(image_bytes, title="Found", source="met", source_id="1", kind="discovery")
    assert "Check at least one work." in read(client, send(client, {}).headers["Location"])
    for art_id in ("gone", found):  # a discovery has "Never show again"
        response = send(client, {"artwork": art_id, "confirmed": "1"})
        assert "Artwork was not found" in read(client, response.headers["Location"])
    assert len(library.all()) == 4
    assert "artwork-delete" not in read(client, f"/artwork/{found}")


def test_a_file_that_cannot_be_erased_keeps_the_work_and_says_so(site, monkeypatch):
    client, library, works = site
    delete = library.delete

    def refuse_first(art_id):
        if art_id == works[0]:
            raise PermissionError("read-only")
        delete(art_id)

    monkeypatch.setattr(library, "delete", refuse_first)
    page = read(client, send(client, {"artwork": works[:2], "confirmed": "1"}).headers["Location"])
    assert "1 work deleted." in page and "1 work could not be deleted. Try again." in page
    assert page.count('form="playlist-pick" checked') == 1  # it stays checked
    assert {art["id"] for art in library.all()} == {works[0], works[2]}


def test_the_words_are_french_for_a_french_browser(site):
    client, library, works = site
    library.add_to_playlist(library.add_playlist("Noël"), works[:1])
    assert question(client, works[0], **{"Accept-Language": "fr"}) == ("Supprimer « Piece 0 » ? Son fichier image est effacé pour de bon. "
                                        "Playlist touchée : Noël.")
