"""Pausing artworks: never picked by itself, playlists and collections untouched (docs/using.md)."""

import base64
import html
import re

import pytest

from art_frames.web import create_app

PASSWORD = "pause-artworks-test-password"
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


def post(client, path, data=None, **options):
    client.get("/", headers=AUTH)
    with client.session_transaction() as session:
        token = session["csrf"]
    headers = {**AUTH, **options.pop("headers", {})}
    return client.post(path, headers=headers, data={"csrf": token, "back": "gallery", **(data or {})}, **options)


def picked(library, playlist=None):
    return {library.choose(f"2027-01-{day:02}", playlist=playlist)["id"] for day in range(1, 13)}


@pytest.mark.parametrize("in_playlist", [False, True])
def test_a_paused_work_is_never_picked_and_comes_back_with_its_places(site, in_playlist):
    client, library, works = site
    playlist, shelf = library.add_playlist("Noël"), library.add_collection("Ma galerie")
    library.add_to_playlist(playlist, works[:2])
    library.add_to_collection(shelf, works)
    name = playlist if in_playlist else None
    kept = library.get_playlist(playlist)["works"]
    post(client, "/gallery/pause", {"artwork": works[:1]})
    assert works[0] not in picked(library, name)
    assert library.get_playlist(playlist)["works"] == kept and len(library.collection_works(shelf)) == 3
    post(client, "/gallery/resume", {"artwork": works[:1]})
    for day in range(1, 13):
        library.forget_art(f"2027-01-{day:02}")
    assert works[0] in picked(library, name)


def test_several_works_pause_in_one_write_without_new_pictures(site):
    client, library, works = site
    before = [library.revision(art_id) for art_id in works]
    statements = []
    connect = library.connection

    def traced():
        from contextlib import contextmanager

        @contextmanager
        def wrapped():
            with connect() as db:
                db.set_trace_callback(statements.append)
                yield db
        return wrapped()

    library.connection = traced
    assert library.set_paused(works[:2], True) == 2
    assert len([text for text in statements if text.startswith("UPDATE")]) == 1
    assert [library.revision(art_id) for art_id in works] == before
    assert [library.get(art_id)["selected"] for art_id in works] == [0, 0, 1]


def test_the_filter_shows_the_paused_works_and_goes_with_the_last(site):
    client, library, works = site
    assert "collection=paused" not in read(client, "/gallery")
    response = post(client, "/gallery/pause", {"artwork": works[:2]})
    assert "2 works paused." in read(client, response.headers["Location"])
    page = read(client, "/gallery")
    chip = r'<a class="chip" href="[^"]*collection=paused[^>]*>'
    assert re.search(chip + r'.*?Paused <span>2</span>', page, re.S)
    assert page.count('class="art-tile paused"') == 2
    page = read(client, "/gallery?collection=paused&choose=1")
    assert page.count('name="artwork"') == 2 and "data-choose-resume" in page and "data-choose-pause" not in page
    assert "Rename" not in page  # a filter, not a collection
    # Just put back, they stay in sight while checked; the next visit goes back to all the works.
    response = post(client, "/gallery/resume?collection=paused", {"artwork": works[:2]})
    page = read(client, response.headers["Location"])
    assert page.count('form="playlist-pick" checked') == 2 and not re.search(chip, page)
    assert client.get("/gallery?collection=paused", headers=AUTH).headers["Location"].startswith("/gallery") and "paused" not in client.get("/gallery?collection=paused", headers=AUTH).headers["Location"]


def test_saving_a_framing_never_changes_the_pause(site):
    client, library, works = site
    for paused in (True, False):
        library.set_paused(works[:1], paused)
        for extra in ({}, {"selected": "on"}, {"paused": "1"}):
            post(client, f"/artwork/{works[0]}", {"fit": "crop", "x": ".2", "y": ".5", **extra})
            assert library.get(works[0])["selected"] == (not paused)


def test_the_switch_of_the_page_with_and_without_javascript(site):
    client, library, works = site
    path = f"/artwork/{works[0]}/pause"
    sheet = {"back": f"artwork:{works[0]}"}
    response = post(client, path, {**sheet, "paused": "1"})
    assert response.headers["Location"].startswith(f"/artwork/{works[0]}") and not library.get(works[0])["selected"]
    assert re.search(r'name="paused" value="1" autocomplete="off" checked', read(client, f"/artwork/{works[0]}"))
    answer = post(client, path, sheet, headers={"Accept": "application/json"})
    assert answer.json == {"status": "saved"} and library.get(works[0])["selected"]
    missing = post(client, "/artwork/gone/pause", {"paused": "1"}, headers={"Accept": "application/json"})
    assert missing.status_code == 400


def test_works_switched_off_before_the_update_are_paused(site):
    client, library, works = site
    library.update(works[0], selected=False, fit="contain", x=.5, y=.5)
    assert 'class="art-tile paused"' in read(client, "/gallery")
    assert "collection=paused" in read(client, "/gallery")


@pytest.mark.parametrize(("language", "word"), [("en", "Paused"), ("fr", "En pause")])
def test_the_playlists_page_says_a_work_is_paused(site, language, word):
    client, library, works = site
    library.add_to_playlist(library.add_playlist("Noël"), works[:1])
    headers = {**AUTH, "Accept-Language": language}
    assert f"<p>{word}</p>" not in client.get("/playlists", headers=headers).text
    library.set_paused(works[:1], True)
    assert f"<p>{word}</p>" in client.get("/playlists", headers=headers).text
