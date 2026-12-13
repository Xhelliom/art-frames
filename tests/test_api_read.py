"""The read routes of the JSON API (api_web.py): state, artworks, tiles and layouts."""

import io
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from PIL import Image

from art_frames import apps, rotation
from art_frames.web import create_app

STATE, ARTWORKS, LAYOUTS = "/api/v1/state", "/api/v1/artworks", "/api/v1/layouts"


@pytest.fixture
def app(tmp_path, monkeypatch):
    def contacted(*args, **kwargs):
        raise AssertionError("the API contacted the TV")

    monkeypatch.setattr("art_frames.television.Television.status", contacted)
    monkeypatch.setattr("art_frames.television.Television.remote", contacted)
    return create_app(tmp_path / "data", password="a-long-test-password-not-a-real-secret", testing=True)


@pytest.fixture
def api(app):
    client = app.test_client()
    client.environ_base["HTTP_AUTHORIZATION"] = "Bearer " + app.extensions["auth"].devices.create("Frame")
    return client


def painting(color="#668877"):
    stream = io.BytesIO()
    Image.new("RGB", (600, 400), color).save(stream, "PNG")
    return stream.getvalue()


def add(app, title="Water Lilies", artist="Claude Monet", **words):
    return app.extensions["library"].add(painting(), title=title, artist=artist, **words)


def tv_status(app, *, awake, playing, known=True, paired=True):
    library = app.extensions["library"]
    library.set_state("tv_status", {"awake": awake, "playing": playing, "paired": paired, "known": known,
                                    "answered": known})
    library.set_state("tv_status_at", "2026-12-05T08:00:00+01:00")


def install_layouts(tmp_path, monkeypatch):
    """Two installed layouts: Weather needs nothing, Photos needs a private link first."""
    sites = tmp_path / "sites"
    manifests = {
        "weather": {"id": "weather", "name": "Weather"},
        "photos": {"id": "photos", "name": "Photos",
                   "settings": [{"key": "album", "label": "Shared album link", "type": "secret"}]},
    }
    for app_id, manifest in manifests.items():
        (sites / "apps" / app_id).mkdir(parents=True)
        (sites / "apps" / app_id / "layout.json").write_text(json.dumps(manifest))
    monkeypatch.setenv("DAYFRAME_DEFAULT_SITE_SOCKET", "/run/none.sock")
    monkeypatch.setenv("DAYFRAME_SITES_DIR", str(sites))
    monkeypatch.setenv("DAYFRAME_APPS", "weather=weather photos=photos")
    assert [item.id for item in apps.installed()] == ["weather", "photos"]


@pytest.mark.parametrize("path", [STATE, ARTWORKS, LAYOUTS, ARTWORKS + "/x/tile.jpg"])
def test_the_read_routes_need_a_token(app, path):
    assert app.test_client().get(path).status_code == 401


def test_state_gives_art_mode_screen_artwork_and_the_day(app, api):
    art_id = add(app)
    tv_status(app, awake=True, playing=False)
    response = api.get(STATE)
    assert response.status_code == 200
    state = response.json
    assert state["tv"]["id"] == "main" and state["tv"]["name"]
    assert (state["power"], state["art_mode"]) == ("on", True)
    assert state["checked_at"] == "2026-12-05T08:00:00+01:00"
    # Without installed layouts the TV shows the starter website: no layout to name.
    assert state["screen"] is None and state["pause"] is None
    day = state["artwork_of_day"]
    assert (day["id"], day["title"], day["artist"]) == (art_id, "Water Lilies", "Claude Monet")
    assert day["tile_url"].startswith(f"/api/v1/artworks/{art_id}/tile.jpg")


@pytest.mark.parametrize("status, expected", [
    (dict(awake=False, playing=True), ("on", False, "watching")),
    (dict(awake=False, playing=False), ("standby", False, "standby")),
    (dict(awake=False, playing=False, known=False), (None, None, "unknown")),
    (None, (None, None, "unknown")),
])
def test_state_reads_the_last_status_only(app, api, tmp_path, monkeypatch, status, expected):
    install_layouts(tmp_path, monkeypatch)
    if status:
        tv_status(app, **status)
    state = api.get(STATE).json
    assert (state["power"], state["art_mode"], state["pause"]["reason"]) == expected


def test_state_names_the_screen_and_the_artwork_on_it(app, api, tmp_path, monkeypatch):
    install_layouts(tmp_path, monkeypatch)
    art_id = add(app)
    tv_status(app, awake=True, playing=False)
    state = api.get(STATE).json  # outside the blocks: the built-in Artwork
    assert state["screen"] == {"id": "artwork", "name": "Artwork"}
    assert state["artwork"]["id"] == art_id and state["artwork"] == state["artwork_of_day"]
    assert state["pause"] is None
    controller = app.extensions["controller"]
    until = datetime.now(ZoneInfo(controller.configs.load().timezone)).replace(microsecond=0) + timedelta(hours=1)
    device = controller._identity(controller.configs.load())
    rotation.Rotation(app.extensions["library"], device).set_hold(rotation.Hold("weather", until))
    state = api.get(STATE).json
    assert state["screen"] == {"id": "weather", "name": "Weather"}
    assert state["artwork"] is None and state["artwork_of_day"]["id"] == art_id
    assert state["pause"] == {"reason": "hold", "until": until.isoformat()}


def test_state_is_per_tv(app, api, tmp_path, monkeypatch):
    install_layouts(tmp_path, monkeypatch)
    add(app)
    other = app.extensions["displays"].add("Kitchen")
    tv_status(app, awake=True, playing=False)
    state = api.get(STATE, query_string={"tv": other}).json
    assert state["tv"] == {"id": other, "name": "Kitchen"}
    assert state["art_mode"] is None and state["checked_at"] is None
    missing = api.get(STATE, query_string={"tv": "nope"})
    assert missing.status_code == 404 and missing.json == {"status": "unknown-tv"}


def test_state_without_artwork(app, api):
    state = api.get(STATE).json
    assert state["artwork_of_day"] is None and state["artwork"] is None


def test_artworks_come_in_pages_of_24_with_a_tile_url(app, api):
    ids = {add(app, title=f"Piece {number}") for number in range(50)}
    hidden = add(app, title="Hidden")
    app.extensions["library"].update(hidden, selected=False, fit="contain", x=0.5, y=0.5)
    pages, cursor = [], None
    while True:
        response = api.get(ARTWORKS, query_string={"cursor": cursor} if cursor else {})
        assert response.status_code == 200
        pages.append(response.json["artworks"])
        cursor = response.json["next_cursor"]
        if cursor is None:
            break
    assert [len(page) for page in pages] == [24, 24, 2]
    listed = [item for page in pages for item in page]
    assert {item["id"] for item in listed} == ids  # each selected piece once
    assert [item["id"] for item in listed] == [item["id"] for item in app.extensions["library"].all()
                                               if item["selected"]]  # the order of the Artwork page
    first = listed[0]
    assert sorted(first) == ["artist", "id", "tile_url", "title"] and first["artist"] == "Claude Monet"
    assert api.get(first["tile_url"]).status_code == 200


def test_a_full_last_page_has_no_next_cursor(app, api):
    for number in range(24):
        add(app, title=f"Piece {number}")
    page = api.get(ARTWORKS).json
    assert len(page["artworks"]) == 24 and page["next_cursor"] is None


def test_a_cursor_survives_its_artwork_leaving_the_selection(app, api):
    for number in range(30):
        add(app, title=f"Piece {number}")
    cursor = api.get(ARTWORKS).json["next_cursor"]
    app.extensions["library"].update(cursor, selected=False, fit="contain", x=0.5, y=0.5)
    assert len(api.get(ARTWORKS, query_string={"cursor": cursor}).json["artworks"]) == 6


def test_an_unknown_cursor_is_refused(api):
    response = api.get(ARTWORKS, query_string={"cursor": "nope"})
    assert response.status_code == 400 and response.json == {"status": "bad-cursor"}


def test_a_tile_is_480_by_270_made_on_demand_and_cached_for_good(app, api):
    art_id = add(app)
    library = app.extensions["library"]
    assert not library.path_for(art_id, "tile").exists()
    url = api.get(ARTWORKS).json["artworks"][0]["tile_url"]
    response = api.get(url)
    assert response.status_code == 200 and response.mimetype == "image/jpeg"
    with Image.open(io.BytesIO(response.data)) as image:
        assert image.size == (480, 270) and image.format == "JPEG"
    assert response.headers["Cache-Control"] == "private, max-age=31536000, immutable"
    assert library.path_for(art_id, "tile").read_bytes() == response.data


def test_a_new_framing_gives_a_new_tile_url(app, api):
    art_id = add(app)
    old_url = api.get(ARTWORKS).json["artworks"][0]["tile_url"]
    old = api.get(old_url).data
    app.extensions["library"].update(art_id, selected=True, fit="crop", x=0.5, y=0.5)
    new_url = api.get(ARTWORKS).json["artworks"][0]["tile_url"]
    assert new_url != old_url and api.get(new_url).data != old
    # Only the address of the current framing may be kept for good.
    for url in (old_url, f"{ARTWORKS}/{art_id}/tile.jpg"):
        response = api.get(url)
        assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("art_id", ["nope", "00000000-0000-0000-0000-000000000000"])
def test_a_tile_of_no_artwork_is_not_found(api, art_id):
    response = api.get(f"{ARTWORKS}/{art_id}/tile.jpg")
    assert response.status_code == 404 and response.json == {"status": "unknown-artwork"}
    assert response.headers["Cache-Control"] == "no-store"


def test_layouts_lists_the_installed_screens_and_whether_they_are_ready(app, api, tmp_path, monkeypatch):
    assert api.get(LAYOUTS).json == {"layouts": []}
    install_layouts(tmp_path, monkeypatch)
    assert api.get(LAYOUTS).json == {"layouts": [
        {"id": "weather", "name": "Weather", "ready": True},
        {"id": "photos", "name": "Photos", "ready": False},
    ]}
    photos = apps.find("photos")
    store = photos.store(app.extensions["configs"].root)
    store.set_values({"album": "https://photos.example/album"})
    assert api.get(LAYOUTS).json["layouts"][1]["ready"] is True


def discovery(app, title="Found", number="1"):
    return add(app, title=title, source="met", source_id=number, kind="discovery")


def listed(api, kind=None):
    return [item["id"] for item in api.get(ARTWORKS, query_string={"kind": kind} if kind else {}).json["artworks"]]


def test_kind_lists_the_discoveries_or_my_selection(app, api):
    mine, found = add(app, title="Mine"), discovery(app)
    assert listed(api, "discovery") == [found]
    assert listed(api, "selection") == [mine] and listed(api) == [mine]
    response = api.get(ARTWORKS, query_string={"kind": "nope"})
    assert response.status_code == 400 and response.json == {"status": "bad-kind"}


def test_discoveries_come_in_pages_and_an_unshown_one_is_listed_as_in_the_gallery(app, api):
    ids = {discovery(app, title=f"Piece {number}", number=str(number)) for number in range(30)}
    add(app, title="Mine")
    # The web gallery lists every discovery, also one whose framing form was saved as not selected.
    app.extensions["library"].update(min(ids), selected=False, fit="contain", x=0.5, y=0.5)
    first = api.get(ARTWORKS, query_string={"kind": "discovery"}).json
    second = api.get(ARTWORKS, query_string={"kind": "discovery", "cursor": first["next_cursor"]}).json
    assert len(first["artworks"]) == 24 and second["next_cursor"] is None
    assert {item["id"] for item in first["artworks"] + second["artworks"]} == ids


def test_keep_moves_a_discovery_to_my_selection(app, api):
    found = discovery(app)
    for _ in range(2):  # a retry is safe
        response = api.post(f"{ARTWORKS}/{found}/keep")
        assert response.status_code == 200
        assert response.json["status"] == "kept" and response.json["artwork"]["id"] == found
    assert listed(api, "discovery") == [] and listed(api, "selection") == [found]
    assert app.extensions["library"].get(found)["kind"] == "selection"


def test_hide_deletes_a_discovery_and_keeps_it_away(app, api):
    found = discovery(app)
    library = app.extensions["library"]
    response = api.post(f"{ARTWORKS}/{found}/hide")
    assert response.status_code == 200 and response.json == {"status": "hidden"}
    assert listed(api, "discovery") == [] and listed(api, "selection") == []
    with pytest.raises(ValueError):
        library.get(found)
    assert library.is_blacklisted("met", "1") and not library.is_new("met", "1")
    assert api.post(f"{ARTWORKS}/{found}/hide").status_code == 404


def test_hide_never_deletes_a_work_of_my_selection(app, api):
    mine = add(app, source="met", source_id="1")
    response = api.post(f"{ARTWORKS}/{mine}/hide")
    assert response.status_code == 404 and response.json == {"status": "unknown-artwork"}
    assert listed(api) == [mine] and not app.extensions["library"].is_blacklisted("met", "1")


@pytest.mark.parametrize("action", ["keep", "hide"])
def test_keep_and_hide_need_a_token_and_a_known_artwork(app, api, action):
    found = discovery(app)
    assert app.test_client().post(f"{ARTWORKS}/{found}/{action}").status_code == 401
    assert listed(api, "discovery") == [found]
    response = api.post(f"{ARTWORKS}/nope/{action}")
    assert response.status_code == 404 and response.json == {"status": "unknown-artwork"}
