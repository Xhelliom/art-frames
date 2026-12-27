"""GET /api/v1/playlists (api_web.py): the playlists a remote can offer to POST /show. The TV is never contacted."""

import io

import pytest
from PIL import Image

from art_frames.web import create_app

API = "/api/v1"
PLAYLISTS = API + "/playlists"


@pytest.fixture
def app(tmp_path, monkeypatch):
    def contacted(*args, **kwargs):
        raise AssertionError("the API contacted the TV")

    monkeypatch.setattr("art_frames.television.Television.status", contacted)
    monkeypatch.setattr("art_frames.television.Television.remote", contacted)
    app = create_app(tmp_path / "data", password="a-long-test-password-not-a-real-secret", testing=True)
    # The command stays in the queue: only the answer of /show counts here.
    app.extensions["tv_command"] = lambda *args, **kwargs: type("Job", (), {"id": "queued"})()
    return app


@pytest.fixture
def api(app):
    client = app.test_client()
    client.environ_base["HTTP_AUTHORIZATION"] = "Bearer " + app.extensions["auth"].devices.create("Cimaise")
    return client


def add(app, color="#668877", **words):
    stream = io.BytesIO()
    Image.new("RGB", (600, 400), color).save(stream, "PNG")
    return app.extensions["library"].add(stream.getvalue(), title="Water Lilies", artist="Claude Monet", **words)


def listed(api):
    response = api.get(PLAYLISTS)
    assert response.status_code == 200
    return {item["id"]: item for item in response.json["playlists"]}


def test_it_needs_a_token(app):
    response = app.test_client().get(PLAYLISTS)
    assert response.status_code == 401 and response.json["status"] == "signed-out"


def test_each_playlist_has_what_a_row_needs(app, api):
    library = app.extensions["library"]
    full, empty = library.add_playlist("Flowers"), library.add_playlist("Nothing yet")
    art_id = add(app)
    library.add_to_playlist(full, [art_id])
    found = listed(api)
    assert list(found) == ["discovery", full, empty]
    tile_url = api.get(API + "/artworks").json["artworks"][0]["tile_url"]
    assert found[full] == {"id": full, "name": "Flowers", "ready": True, "on": False, "tile_url": tile_url}
    assert found[empty] == {"id": empty, "name": "Nothing yet", "ready": False, "on": False, "tile_url": None}


def test_ready_agrees_with_show(app, api):
    library = app.extensions["library"]
    full, empty, waiting = (library.add_playlist(name) for name in ("Full", "Empty", "Not shown yet"))
    library.add_to_playlist(full, [add(app)])
    # A discovery no TV has shown is a work of the playlist, but cannot show yet.
    library.add_to_playlist(waiting, [add(app, "#112233", kind="discovery")])
    found = listed(api)
    assert [found[item]["ready"] for item in (full, empty, waiting)] == [True, False, False]
    assert found[waiting]["tile_url"]
    for item in found.values():
        response = api.post(API + "/show", json={"playlist": item["id"]})
        assert response.status_code == (202 if item["ready"] else 409), (item, response.json)


def test_on_is_the_switch_of_the_household(app, api):
    library = app.extensions["library"]
    plain, dated = library.add_playlist("Plain"), library.add_playlist("Winter", ((12, 1), (1, 31)))
    stopped = library.add_playlist("Stopped", ((7, 1), (7, 31)))
    library.set_playlist_stopped(stopped, True)
    app.extensions["configs"].mutate(lambda raw: raw["art"].update(daily_sources=["selection", plain]))
    found = listed(api)
    assert [found[item]["on"] for item in (plain, dated, stopped, "discovery")] == [True, True, False, False]
    app.extensions["configs"].mutate(lambda raw: raw["art"].update(daily_sources=["discovery"]))
    found = listed(api)
    assert (found["discovery"]["on"], found[plain]["on"]) == (True, False)


def test_discovery_is_named_in_the_household_language(app, api):
    assert listed(api)["discovery"] == {"id": "discovery", "name": "Discovery", "ready": True, "on": False,
                                        "tile_url": None}
    app.extensions["configs"].mutate(lambda raw: raw.update(language="fr"))
    assert listed(api)["discovery"]["name"] == "Découverte"


def test_discovery_shows_the_last_work_it_brought(app, api):
    add(app, kind="discovery", search_id="discovery")
    art_id = add(app, "#112233", kind="discovery", search_id="discovery")
    assert listed(api)["discovery"]["tile_url"].startswith(f"{API}/artworks/{art_id}/tile.jpg")


def works(api, playlist_id):
    """The IDs of every page, and the size of each page."""
    ids, sizes, cursor = [], [], None
    while True:
        response = api.get(f"{PLAYLISTS}/{playlist_id}/artworks", query_string={"cursor": cursor} if cursor else {})
        assert response.status_code == 200
        page, cursor = response.json["artworks"], response.json["next_cursor"]
        ids += [item["id"] for item in page]
        sizes.append(len(page))
        if cursor is None:
            return ids, sizes


def test_the_works_of_a_playlist_come_in_its_order_page_by_page(app, api):
    library = app.extensions["library"]
    playlist, collection = library.add_playlist("Flowers"), library.add_collection("Roses")
    ids = [add(app) for _ in range(50)]
    added, followed = ids[:30][::-1], ids[29:]  # one work is in both: listed once
    library.add_to_playlist(playlist, added)
    library.add_to_collection(collection, followed)
    library.follow_collections(playlist, [collection])
    found, sizes = works(api, playlist)
    assert found == library.get_playlist(playlist)["works"]
    assert found[:30] == added and sorted(found) == sorted(ids) and sizes == [24, 24, 2]
    # The same fields as in GET /artworks.
    shapes = {frozenset(api.get(path).json["artworks"][0]) for path in (f"{PLAYLISTS}/{playlist}/artworks", API + "/artworks")}
    assert len(shapes) == 1


def test_a_full_last_page_and_an_empty_playlist_have_no_next_page(app, api):
    library = app.extensions["library"]
    full, empty = library.add_playlist("Full"), library.add_playlist("Empty")
    library.add_to_playlist(full, [add(app) for _ in range(24)])
    assert works(api, full)[1] == [24]
    assert api.get(f"{PLAYLISTS}/{empty}/artworks").json == {"artworks": [], "next_cursor": None}


def test_discovery_lists_all_it_found_that_is_still_here_newest_first(app, api):
    library = app.extensions["library"]
    assert works(api, "discovery") == ([], [0])
    found = [add(app, kind="discovery", search_id="discovery", source="met", source_id=str(number))
             for number in range(30)]
    add(app)
    add(app, kind="discovery", search_id="radio", source="met", source_id="radio")
    library.keep(found[3])  # a kept work was still found by Discovery
    library.reject(found[4])
    del found[4]
    assert works(api, "discovery") == (found[::-1], [24, 5])


def test_an_unknown_playlist_or_cursor_is_refused(app, api):
    playlist, other = app.extensions["library"].add_playlist("Flowers"), add(app)
    response = api.get(f"{PLAYLISTS}/nope/artworks")
    assert response.status_code == 404 and response.json == {"status": "unknown-playlist"}
    for source in (playlist, "discovery"):
        response = api.get(f"{PLAYLISTS}/{source}/artworks", query_string={"cursor": other})
        assert response.status_code == 400 and response.json == {"status": "bad-cursor"}
    assert app.test_client().get(f"{PLAYLISTS}/{playlist}/artworks").status_code == 401
