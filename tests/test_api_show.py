"""The command routes of the JSON API (api_web.py): show an artwork or a layout, resume, follow the job."""

import html
import io
import json
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from PIL import Image
from test_app_schedule import RotationScreen, three_apps, write  # noqa: F401  (a fixture)
from test_web import PASSWORD, auth, csrf

from art_frames import apps, artwork, providers
from art_frames.config import Config
from art_frames.explorer.listings import Step
from art_frames.library import KEEP_DISCOVERY
from art_frames.network import FetchError
from art_frames.rotation import MAX_HOLD
from art_frames.web import create_app

SHOW, RESUME, JOBS, STATE = "/api/v1/show", "/api/v1/resume", "/api/v1/jobs/", "/api/v1/state"


def painting(color):
    stream = io.BytesIO()
    Image.new("RGB", (1600, 900), color).save(stream, "PNG")
    return stream.getvalue()


def color_of(data):
    with Image.open(io.BytesIO(data)) as image:
        pixel = image.convert("RGB").getpixel((image.width // 2, image.height // 2))
    return "red" if pixel[0] > pixel[2] else "blue"


def build(tmp_path):
    """An app with two artworks and a fake TV in Art Mode."""
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    app.extensions["configs"].save(Config(tv={"ip": "192.168.1.50"}, timezone="UTC"))
    screen = RotationScreen()
    controller = app.extensions["controller"]
    controller.tv_factory = lambda cfg: screen
    controller.capture = lambda cfg, library, now, *, app=None, **kw: ("layout " + app.id if app else "site").encode()
    library = app.extensions["library"]
    ids = {color: library.add(painting(color), title=color.title()) for color in ("red", "blue")}
    client = app.test_client()
    client.environ_base["HTTP_AUTHORIZATION"] = "Bearer " + app.extensions["auth"].devices.create("Frame")
    return app, client, screen, ids


@pytest.fixture
def house(three_apps, tmp_path):  # noqa: F811
    return build(tmp_path)


def now():
    return datetime.now(ZoneInfo("UTC"))


def day_color(app):
    cfg = app.extensions["configs"].load()
    return artwork.todays(cfg, app.extensions["library"], now())["title"].lower()


def other_color(app):
    return "blue" if day_color(app) == "red" else "red"


def hold_of(app):
    return app.extensions["controller"].rotation_status().hold


def show(client, **body):
    response = client.post(SHOW, json={"tv": "main", **body})
    assert response.status_code == 202, response.json
    return client.get(JOBS + response.json["job"]).json


@pytest.mark.parametrize("method, path", [("post", SHOW), ("post", RESUME), ("get", JOBS + "x")])
def test_the_command_routes_need_a_token(house, method, path):
    app, _, screen, _ = house
    assert getattr(app.test_client(), method)(path).status_code == 401
    assert screen.publications == []


def test_show_an_artwork_sends_it_and_holds_it_until_the_next_change(house):
    app, client, screen, ids = house
    chosen = other_color(app)
    before = now()
    job = show(client, artwork=ids[chosen])
    assert (job["state"], job["reason"], job["tv"]) == ("shown", None, "main")
    assert job["message"]
    assert [color_of(image) for image in screen.publications] == [chosen]
    hold = hold_of(app)
    assert (hold.app, hold.art_id) == (apps.ARTWORK_ID, ids[chosen])
    assert before < hold.until <= now() + MAX_HOLD  # the default: until the next change, 4 hours at most
    state = client.get(STATE).json
    assert state["screen"]["id"] == "artwork" and state["artwork"]["id"] == ids[chosen]
    assert state["artwork_of_day"]["id"] != ids[chosen]
    assert state["pause"] == {"reason": "hold", "until": hold.until.isoformat()}
    # A scheduler pass keeps the chosen piece on the TV.
    app.extensions["controller"].tick()
    assert len(screen.publications) == 1


@pytest.mark.parametrize("word, length", [("hour", timedelta(hours=1)), ("resumed", None)])
def test_show_sets_the_hold_that_was_asked(house, word, length):
    app, client, _, ids = house
    before = now()
    assert show(client, artwork=ids["red"], hold=word)["state"] == "shown"
    until = hold_of(app).until
    if length is None:
        assert until is None
    else:
        assert before + length <= until <= now() + length


def test_a_scheduler_pass_after_the_hold_ends_shows_the_day_again(house):
    app, client, screen, ids = house
    # The pass below runs 1 h 01 from now: keep the next artwork change far from it, so the day is the same.
    cfg = app.extensions["configs"].load()
    cfg.art.change_at = (now() + timedelta(hours=12)).strftime("%H:%M")
    app.extensions["configs"].save(cfg)
    day = day_color(app)
    show(client, artwork=ids[other_color(app)], hold="hour")
    app.extensions["controller"].tick(now() + timedelta(hours=1, minutes=1))
    assert color_of(screen.publications[-1]) == day and hold_of(app) is None


def test_show_a_layout_does_what_show_now_does(house):
    app, client, screen, _ = house
    assert show(client, layout="news", hold="resumed")["state"] == "shown"
    assert screen.publications == [b"layout news"]
    hold = hold_of(app)
    assert (hold.app, hold.art_id, hold.until) == ("news", None, None)
    state = client.get(STATE).json
    assert state["screen"] == {"id": "news", "name": "News"} and state["artwork"] is None


def test_resume_gives_the_schedule_back(house):
    app, client, screen, ids = house
    day = day_color(app)
    show(client, artwork=ids[other_color(app)], hold="resumed")
    response = client.post(RESUME, json={"tv": "main"})
    assert response.status_code == 200 and response.json == {"status": "resumed"}
    assert hold_of(app) is None and len(screen.publications) == 1  # resume itself sends nothing
    app.extensions["controller"].tick()
    assert color_of(screen.publications[-1]) == day
    assert client.get(STATE).json["pause"] is None


@pytest.mark.parametrize("playing, awake, reason", [(True, True, "watching"), (False, False, "asleep")])
def test_a_job_says_why_it_was_refused_and_nothing_is_held(house, playing, awake, reason):
    app, client, screen, ids = house
    screen.playing, screen.awake = playing, awake
    for body in ({"artwork": ids["red"]}, {"layout": "news"}):
        job = show(client, **body)
        assert (job["state"], job["reason"]) == ("refused", reason) and job["message"]
    assert screen.publications == [] and screen.wakes == 0 and hold_of(app) is None


def test_a_tv_that_leaves_art_mode_during_the_send_is_a_refusal(house):
    app, client, screen, ids = house
    screen.publish = lambda *args, **kwargs: None
    job = show(client, artwork=ids["red"])
    assert (job["state"], job["reason"]) == ("refused", "changed") and hold_of(app) is None


def test_a_failed_send_is_a_refusal(house):
    app, client, screen, ids = house

    def broken(*args, **kwargs):
        raise OSError("no reply")

    screen.publish = broken
    job = show(client, artwork=ids["red"])
    assert (job["state"], job["reason"]) == ("refused", "failed") and hold_of(app) is None


def test_a_lost_original_is_a_refusal_not_a_plain_frame(house):
    app, client, screen, ids = house
    library = app.extensions["library"]
    for variant in ("original", "display"):
        library.path_for(ids["red"], variant).unlink()
    assert show(client, artwork=ids["red"])["state"] == "refused"
    assert screen.publications == [] and hold_of(app) is None


def test_a_job_is_queued_then_running_then_shown(house):
    app, client, screen, ids = house
    jobs = app.extensions["jobs"]
    jobs.mode = "manual"
    response = client.post(SHOW, json={"tv": "main", "artwork": ids["red"]})
    job_id = response.json["job"]
    queued = client.get(JOBS + job_id).json
    assert (queued["id"], queued["state"], queued["reason"]) == (job_id, "queued", None)
    seen = []
    screen.during_publish = lambda: seen.append(client.get(JOBS + job_id).json["state"])
    jobs.drain()
    assert seen == ["running"] and client.get(JOBS + job_id).json["state"] == "shown"


def test_a_cancelled_job_is_refused(house):
    app, client, _, ids = house
    app.extensions["jobs"].mode = "manual"
    job_id = client.post(SHOW, json={"tv": "main", "artwork": ids["red"]}).json["job"]
    app.extensions["jobs"].cancel(job_id)
    job = client.get(JOBS + job_id).json
    assert (job["state"], job["reason"]) == ("refused", "cancelled")


def test_an_unknown_job_is_not_found(house):
    response = house[1].get(JOBS + "nope")
    assert response.status_code == 404 and response.json == {"status": "unknown-job"}


@pytest.mark.parametrize("body, code, status", [
    (None, 400, "bad-request"),
    ([], 400, "bad-request"),
    ({"tv": "main"}, 400, "bad-request"),
    ({"tv": "main", "artwork": "x", "layout": "news"}, 400, "bad-request"),
    ({"tv": "main", "artwork": 3}, 400, "bad-request"),
    ({"tv": "main", "work": 3}, 400, "bad-request"),
    ({"tv": "main", "work": "met:7", "artwork": "x"}, 400, "bad-request"),
    ({"tv": "main", "work": "met:7"}, 404, "unknown-work"),
    ({"tv": "main", "work": "upload:7"}, 404, "unknown-work"),
    ({"tv": "main", "layout": "news", "hold": "forever"}, 400, "bad-hold"),
    ({"tv": "main", "layout": "news", "hold": ["hour"]}, 400, "bad-hold"),
    ({"tv": "nope", "layout": "news"}, 404, "unknown-tv"),
    ({"tv": "main", "layout": "nope"}, 404, "unknown-layout"),
    ({"tv": "main", "artwork": "nope"}, 404, "unknown-artwork"),
])
def test_a_bad_show_is_refused_and_nothing_is_queued(house, body, code, status):
    app, client, screen, _ = house
    response = client.post(SHOW, json=body)
    assert (response.status_code, response.json) == (code, {"status": status})
    assert screen.publications == [] and not app.extensions["jobs"].history


def test_a_layout_that_needs_setup_is_refused(three_apps, tmp_path):  # noqa: F811
    write(three_apps / "apps" / "photos" / "layout.json", {"id": "photos", "name": "Photos", "settings": [
        {"key": "album", "label": "Shared album link", "type": "secret"}]})
    _, client, screen, _ = build(tmp_path)
    response = client.post(SHOW, json={"tv": "main", "layout": "photos"})
    assert (response.status_code, response.json) == (409, {"status": "needs-setup"})
    assert screen.publications == []


def test_a_full_queue_is_refused(house):
    app, client, _, ids = house
    app.extensions["jobs"].mode = "manual"
    codes = [client.post(SHOW, json={"artwork": ids[color], "hold": hold}).status_code
             for _ in range(2) for hold in ("hour", "resumed", "next-change") for color in ("red", "blue")]
    assert codes[:10] == [202] * 10 and codes[10] == 429


def test_resume_of_an_unknown_tv_is_refused(house):
    response = house[1].post(RESUME, json={"tv": "nope"})
    assert (response.status_code, response.json) == (404, {"status": "unknown-tv"})


def test_each_tv_has_its_own_hold(house):
    app, client, _, ids = house
    other = app.extensions["displays"].add("Kitchen")
    kitchen = RotationScreen()
    app.extensions["displays"].get(other).controller.tv_factory = lambda cfg: kitchen
    assert show(client, tv=other, artwork=ids["blue"])["state"] == "shown"
    assert [color_of(image) for image in kitchen.publications] == ["blue"]
    assert hold_of(app) is None
    assert client.get(STATE, query_string={"tv": other}).json["artwork"]["id"] == ids["blue"]


def test_an_artwork_shows_on_a_tv_without_installed_layouts(tmp_path):
    app, client, screen, ids = build(tmp_path)
    assert show(client, artwork=ids["blue"])["state"] == "shown"
    assert color_of(screen.publications[-1]) == "blue"
    app.extensions["controller"].tick()
    assert len(screen.publications) == 1  # the starter website does not take its place
    state = client.get(STATE).json
    assert state["artwork"]["id"] == ids["blue"] and state["pause"]["reason"] == "hold"
    browser = app.test_client()
    for page in ("/", "/tv/main", "/tv/main/health", "/tv/main/schedule"):
        assert browser.get(page, headers=auth()).status_code == 200, page
    client.post(RESUME, json={"tv": "main"})
    app.extensions["controller"].tick()
    assert screen.publications[-1] == b"site"


def test_the_web_page_names_the_hold_and_still_shows_now(house):
    app, client, screen, ids = house
    show(client, artwork=ids["red"], hold="resumed")
    browser = app.test_client()
    page = browser.get("/tv/main", headers=auth())
    assert page.status_code == 200 and "Until you resume" in page.text
    response = browser.post("/screen/show-app", headers=auth(), data={"csrf": csrf(browser), "app": "artwork"})
    assert response.status_code == 302
    assert hold_of(app).art_id is None  # "Show now" of Artwork is the day's piece, as before
    assert color_of(screen.publications[-1]) == day_color(app)


def test_an_old_hold_record_still_loads(house):
    app, _, _, _ = house
    controller = app.extensions["controller"]
    device = controller._identity(controller.configs.load())
    app.extensions["library"].set_state("rotation:" + device, json.loads('{"hold_app": "news"}'))
    assert (hold_of(app).app, hold_of(app).art_id) == ("news", None)


# "Show on TV" on the pages: the same send and hold as POST /api/v1/show with artMode.

WEB_SHOW = "/screen/show-artwork"
FRENCH = {"Accept-Language": "fr"}


def post(browser, path, data, headers=None, **options):
    return browser.post(path, headers={**auth(), **(headers or {})}, data={"csrf": csrf(browser), **data}, **options)


def read(browser, path, headers=None):
    response = browser.get(path, headers={**auth(), **(headers or {})})
    assert response.status_code == 200, response.text
    return html.unescape(response.text)


def add_kitchen(app):
    other = app.extensions["displays"].add("Kitchen")
    screen = RotationScreen()
    controller = app.extensions["displays"].get(other).controller
    controller.tv_factory = lambda cfg: screen
    return other, screen


def tv_choice(page):
    """(value, selected) of the first TV choice on a page."""
    select = re.search(r'<select name="tv"[^>]*>(.*?)</select>', page, re.S).group(1)
    return [(value, bool(chosen)) for value, chosen in re.findall(r'<option value="([^"]+)"( selected)?', select)]


def test_each_artwork_has_a_show_on_tv_button(house):
    app, ids = house[0], house[3]
    browser = app.test_client()
    for art_id in ids.values():
        page = read(browser, f"/artwork/{art_id}")
        assert page.count(">Show on TV</button>") == 1 and 'name="tv"' not in page  # one TV: nothing to choose
        assert read(browser, f"/artwork/{art_id}", FRENCH).count(">Afficher sur la TV</button>") == 1


def test_show_on_tv_sends_the_piece_holds_it_and_says_until_when(house):
    app, _, screen, ids = house
    browser = app.test_client()
    chosen = other_color(app)
    before = now()
    response = post(browser, WEB_SHOW, {"artwork": ids[chosen], "back": "gallery"})
    assert response.status_code == 302 and response.location.startswith("/gallery?")
    assert [color_of(image) for image in screen.publications] == [chosen]
    hold = hold_of(app)
    assert (hold.app, hold.art_id) == (apps.ARTWORK_ID, ids[chosen])
    assert before < hold.until <= now() + MAX_HOLD
    name = app.extensions["configs"].load().tv_name
    page = read(browser, response.location)
    assert f"Shown on {name} until " in page and ">Back to automatic</button>" in page
    french = read(browser, "/gallery", FRENCH)
    assert f"Affiché sur {name} jusqu’à " in french and ">Revenir à l’automatique</button>" in french
    # The TV's own page names the chosen piece, not the daily artwork.
    overview = read(browser, "/tv/main")
    assert "<strong>Chosen by hand</strong>" in overview and "<strong>One artwork</strong>" in overview
    assert f"<h2>{chosen.title()}</h2>" in overview and ">Back to automatic</button>" in overview
    assert f"Shown on {name} until " in read(browser, "/")


def test_the_current_tv_is_the_default_and_another_can_be_chosen(house):
    app, _, screen, ids = house
    other, kitchen = add_kitchen(app)
    browser = app.test_client()
    assert tv_choice(read(browser, f"/artwork/{ids['blue']}")) == [("main", True), (other, False)]
    assert tv_choice(read(browser, f"/artwork/{ids['blue']}?tv={other}")) == [("main", False), (other, True)]
    response = post(browser, WEB_SHOW, {"artwork": ids["blue"], "tv": other, "back": "gallery"})
    assert [color_of(image) for image in kitchen.publications] == ["blue"] and screen.publications == []
    assert hold_of(app) is None
    assert "tv=main" in response.location  # the page stays on the current TV
    page = read(browser, response.location)
    assert "Shown on Kitchen until " in page and "The TV confirmed" in page
    resume = re.search(rf'action="(/screen/resume\?[^"]*tv={other}[^"]*)"', page).group(1)
    back = post(browser, resume, {"back": "gallery"})
    assert back.location == "/gallery?tv=main"
    assert app.extensions["displays"].get(other).controller.rotation_status().hold is None


def test_without_a_tv_field_the_tv_of_the_address_gets_the_piece(house):
    app, _, screen, ids = house
    other, kitchen = add_kitchen(app)
    post(app.test_client(), f"{WEB_SHOW}?tv={other}", {"artwork": ids["red"]})
    assert len(kitchen.publications) == 1 and screen.publications == []


@pytest.mark.parametrize("data, code", [({"tv": "nope"}, 404), ({"artwork": "nope"}, 302)])
def test_a_bad_show_on_tv_sends_nothing(house, data, code):
    app, _, screen, ids = house
    response = post(app.test_client(), WEB_SHOW, {"artwork": ids["red"], "back": "gallery", **data})
    assert response.status_code == code
    assert screen.publications == [] and not app.extensions["jobs"].history


def test_a_refused_send_says_why_and_claims_nothing(house):
    app, _, screen, ids = house
    screen.awake = False
    browser = app.test_client()
    response = post(browser, WEB_SHOW, {"artwork": ids["red"], "back": "gallery"})
    page = read(browser, response.location)
    assert "The TV is asleep." in page and "Shown on" not in page


def test_a_queued_show_reloads_the_page_when_it_ends(house):
    app, _, _, ids = house
    app.extensions["jobs"].mode = "manual"
    browser = app.test_client()
    other, _ = add_kitchen(app)
    response = post(browser, WEB_SHOW, {"artwork": ids["red"], "tv": other, "back": "gallery"})
    page = read(browser, response.location)
    assert 'data-job-place="artwork"' in page and "Queued: Show Red now" in page


FOUND = {"source": "met", "source_id": "7", "title": "Green", "artist": "A", "year": "1900",
         "thumb": "https://images.metmuseum.org/t.jpg", "source_url": "https://example.org/7", "rights": "CC0",
         "license": "CC0", "subjects": ["Landscapes"], "width": 5000, "height": 3000}


def search(monkeypatch, library, failing=False):
    # The record is of the type and era asked for, so that it passes the filters.
    monkeypatch.setattr(providers.ADAPTERS["met"], "search", lambda criteria, cursor: (
        [{**FOUND, "work_type": criteria.work_type or "painting", "era": criteria.era}], None))

    def import_artwork(target, source, source_id):
        if failing:
            raise OSError("museum down")
        return library.add(painting("green"), title="Green", source=source, source_id=source_id)

    monkeypatch.setattr(providers, "import_artwork", import_artwork)


def test_show_now_on_a_search_result_imports_it_then_shows_it(house, monkeypatch):
    app, _, screen, _ = house
    library = app.extensions["library"]
    search(monkeypatch, library)
    browser = app.test_client()
    page = read(browser, "/discover?source=met&q=green")
    action = re.search(r'formaction="(/screen/show-artwork\?[^"]+)"[^>]*><svg.*?</svg>Show on TV</button>', page).group(1)
    assert "</svg>Afficher sur la TV</button>" in read(browser, "/discover?source=met&q=green", FRENCH)
    response = post(browser, action, {"source": "met", "source_id": "7", "back": "discover"})
    assert response.status_code == 302 and response.location.startswith("/discover?")
    assert "q=green" in response.location and "museum=met" in response.location
    added = next(art for art in library.all() if art["title"] == "Green")
    assert hold_of(app).art_id == added["id"] and len(screen.publications) == 1
    assert "Shown on " in read(browser, response.location)


@pytest.mark.parametrize("source, failing", [("met", True), ("nowhere", False)])
def test_an_import_that_fails_shows_nothing(house, monkeypatch, source, failing):
    app, _, screen, _ = house
    search(monkeypatch, app.extensions["library"], failing)
    browser = app.test_client()
    response = post(browser, f"{WEB_SHOW}?q=green&source=met", {"source": source, "source_id": "7", "back": "discover"})
    assert response.location.startswith("/discover?") and "q=green" in response.location
    assert screen.publications == [] and not app.extensions["jobs"].history
    assert "That action could not be completed." in read(browser, response.location)


def test_show_now_offers_every_artwork_and_keeps_the_chosen_length(house):
    app, _, screen, ids = house
    app.extensions["library"].set_state("tv_status", {"paired": True, "known": True, "awake": True})
    browser = app.test_client()
    for path, found in (("/", r'<select name="artwork"[^>]*>(.*?)</select>'), ("/tv/main", r'<ul class="pick-works">(.*?)</ul>')):
        page = read(browser, path)
        offered = re.search(found, page, re.S).group(1)
        assert all(f'value="{art_id}"' in offered for art_id in ids.values()), path
        assert 'formaction="/screen/show-artwork?tv=main"' in page, path
    before = now()
    response = post(browser, f"{WEB_SHOW}?tv=main", {"artwork": ids["blue"], "hold": "hour", "back": "home"})
    assert response.location.startswith("/?")
    assert before + timedelta(hours=1) <= hold_of(app).until <= now() + timedelta(hours=1)
    assert color_of(screen.publications[-1]) == "blue"


def test_a_tv_without_installed_layouts_still_offers_to_resume(tmp_path):
    app, _, _, ids = build(tmp_path)
    browser = app.test_client()
    post(browser, WEB_SHOW, {"artwork": ids["blue"], "back": "gallery"})
    assert ">Back to automatic</button>" in read(browser, "/tv/main")


def test_show_now_from_a_filtered_search_returns_to_the_same_search(house, monkeypatch):
    app, _, screen, _ = house
    search(monkeypatch, app.extensions["library"])
    browser = app.test_client()
    page = read(browser, "/discover?source=met&q=green&era=old&filtered=1&hide_painting=nudity&hide_painting=violence")
    action = re.search(r'formaction="(/screen/show-artwork\?[^"]+)"', page).group(1)
    response = post(browser, action, {"source": "met", "source_id": "7", "back": "discover"})
    assert len(screen.publications) == 1
    for kept in ("era=old", "filtered=1", "hide_painting=nudity", "hide_painting=violence", "q=green"):
        assert kept in response.location, kept


# A playlist held on a TV: POST /show with "playlist"

def playlist_of(app, ids, *colors, name="Marines"):
    library = app.extensions["library"]
    playlist_id = library.add_playlist(name)
    library.add_to_playlist(playlist_id, [ids[color] for color in colors])
    return playlist_id


def test_show_a_playlist_sends_one_of_its_works_and_holds_the_playlist(house):
    app, client, screen, ids = house
    playlist_id = playlist_of(app, ids, "blue")
    before = now()
    job = show(client, playlist=playlist_id)
    assert (job["state"], job["reason"], job["tv"]) == ("shown", None, "main")
    assert [color_of(image) for image in screen.publications] == ["blue"]
    hold = hold_of(app)
    assert (hold.app, hold.playlist_id, hold.art_id) == (apps.ARTWORK_ID, playlist_id, None)
    assert before < hold.until <= now() + MAX_HOLD
    state = client.get(STATE).json
    assert state["screen"]["id"] == "artwork" and state["playlist"] == {"id": playlist_id, "name": "Marines"}
    assert state["pause"] == {"reason": "hold", "until": hold.until.isoformat()}
    assert client.get(STATE + "?tv=main").json["artwork"]["id"] == ids["blue"]
    app.extensions["controller"].tick()
    assert len(screen.publications) == 1


def prepare_discovery(app, day_of_now):
    """A discovery made ready, outside the playlist, for the period the TV is in."""
    library, cfg = app.extensions["library"], app.extensions["configs"].load()
    found = library.add(painting("blue"), title="Find", source="met", source_id="9", kind="discovery", search_id="s1")
    library.set_art_turn(artwork.art_period(cfg, day_of_now), "s1", artwork_id=found, done=True)
    return found


def test_every_change_during_the_pause_takes_a_work_of_the_playlist(house):
    app, client, screen, ids = house
    playlist_id = playlist_of(app, ids, "red")
    cfg, library = app.extensions["configs"].load(), app.extensions["library"]
    found = prepare_discovery(app, now())  # a discovery ready for this very change, not in the playlist
    show(client, playlist=playlist_id, hold="resumed")
    for days in range(0, 6):
        later = now() + timedelta(days=days)
        if days:
            app.extensions["controller"].tick(later)
        assert artwork.piece(cfg, library, later, playlist_id=hold_of(app).playlist_id)["title"] == "Red"
        assert hold_of(app).playlist_id == playlist_id
    assert {color_of(image) for image in screen.publications} == {"red"}
    assert library.get(found)["shown_at"] is None  # it waits for its own turn


def test_resume_and_the_end_of_the_pause_give_the_automatic_choice_back(house):
    app, client, screen, ids = house
    playlist_id = playlist_of(app, ids, "red")
    cfg, library = app.extensions["configs"].load(), app.extensions["library"]
    automatic = artwork.todays(cfg, library, now())["id"]
    # Held and resumed again, and held for an hour then ended: the day's choice is the one it was.
    show(client, playlist=playlist_id, hold="hour")
    assert client.get(STATE + "?tv=main").json["artwork"]["id"] == ids["red"]
    app.extensions["controller"].tick(now() + timedelta(hours=1, minutes=1))
    assert hold_of(app) is None
    assert artwork.todays(cfg, library, now())["id"] == automatic
    show(client, playlist=playlist_id, hold="resumed")
    assert client.post(RESUME, json={"tv": "main"}).json == {"status": "resumed"}
    assert hold_of(app) is None and client.get(STATE).json["playlist"] is None
    assert artwork.todays(cfg, library, now())["id"] == automatic
    assert client.get(STATE).json["artwork_of_day"]["id"] == automatic
    assert app.extensions["configs"].load().art.daily_sources == ["selection"]


def test_a_playlist_hold_leaves_the_other_tvs_and_the_daily_sources_alone(house):
    app, client, screen, ids = house
    playlist_id = playlist_of(app, ids, "red")
    other, kitchen = add_kitchen(app)
    cfg, library = app.extensions["configs"].load(), app.extensions["library"]
    kitchen_library = app.extensions["displays"].get(other).library
    kitchen_before = artwork.todays(cfg, kitchen_library, now())["id"]
    main_before = artwork.todays(cfg, library, now())["id"]
    show(client, playlist=playlist_id, hold="resumed")
    for days in range(0, 4):
        later = now() + timedelta(days=days)
        app.extensions["controller"].tick(later)
        assert artwork.todays(cfg, kitchen_library, later)["id"] in set(ids.values())
    assert artwork.todays(cfg, kitchen_library, now())["id"] == kitchen_before
    assert kitchen.publications == [] and app.extensions["displays"].get(other).controller.rotation_status().hold is None
    assert artwork.todays(cfg, library, now())["id"] == main_before
    assert client.get(STATE + "?tv=" + other).json["playlist"] is None
    assert app.extensions["configs"].load().art.daily_sources == ["selection"]
    assert [item["id"] for item in library.playlists()] == [playlist_id]


@pytest.mark.parametrize("body", [{"playlist": 3}, {"playlist": "x", "artwork": "y"}, {"playlist": "x", "layout": "news"}])
def test_a_playlist_is_exclusive_with_an_artwork_or_a_layout(house, body):
    _, client, _, _ = house
    response = client.post(SHOW, json={"tv": "main", **body})
    assert (response.status_code, response.json) == (400, {"status": "bad-request"})


def test_the_web_form_shows_a_playlist_and_names_it(house):
    app, _, screen, ids = house
    playlist_id = playlist_of(app, ids, "blue")
    browser = app.test_client()
    response = post(browser, "/screen/show-playlist", {"playlist": playlist_id, "back": "gallery"})
    assert response.status_code == 302
    assert [color_of(image) for image in screen.publications] == ["blue"]
    assert hold_of(app).playlist_id == playlist_id
    assert "Marines" in read(browser, "/tv/main")
    empty = playlist_of(app, ids, name="Vide")
    post(browser, "/screen/resume", {})
    assert hold_of(app) is None
    published = len(screen.publications)
    refused = post(browser, "/screen/show-playlist", {"playlist": empty, "back": "gallery"}, follow_redirects=True)
    assert refused.status_code == 200 and hold_of(app) is None
    assert "This playlist has no artwork ready to show." in html.unescape(refused.text)
    assert len(screen.publications) == published


def test_an_unknown_playlist_is_refused_and_nothing_is_held(house):
    app, client, screen, _ = house
    response = client.post(SHOW, json={"tv": "main", "playlist": "nope"})
    assert (response.status_code, response.json) == (404, {"status": "unknown-playlist"})
    assert hold_of(app) is None and screen.publications == []
    state = client.get(STATE).json
    assert state["playlist"] is None and (state["pause"] or {}).get("reason") != "hold"


def test_an_empty_playlist_or_one_without_work_ready_is_refused_and_nothing_is_held(house):
    app, client, screen, ids = house
    library = app.extensions["library"]
    empty = library.add_playlist("Vide")
    pending = library.add_playlist("En attente")
    found = library.add(painting("red"), title="Find", source="met", source_id="9", kind="discovery", search_id="s1")
    library.add_to_playlist(pending, [found])  # a discovery not shown yet is not ready
    for playlist_id in (empty, pending):
        response = client.post(SHOW, json={"tv": "main", "playlist": playlist_id})
        assert (response.status_code, response.json) == (409, {"status": "empty-playlist"})
        assert hold_of(app) is None and screen.publications == []
        state = client.get(STATE).json
        assert state["playlist"] is None and (state["pause"] or {}).get("reason") != "hold"


def test_a_playlist_holds_the_second_tv_alone(house):
    app, client, screen, ids = house
    library = app.extensions["library"]
    ids["dark red"] = library.add(painting("darkred"), title="Dark red")
    playlist_id = playlist_of(app, ids, "red", "dark red")
    reds = {ids["red"], ids["dark red"]}
    other, kitchen = add_kitchen(app)
    display = app.extensions["displays"].get(other)
    cfg, main_cfg = display.configs.load(), app.extensions["configs"].load()
    main_before = artwork.todays(main_cfg, library, now())["id"]
    automatic = artwork.todays(cfg, display.library, now())["id"]

    assert show(client, tv=other, playlist=playlist_id, hold="resumed")["state"] == "shown"
    assert [color_of(image) for image in kitchen.publications] == ["red"]
    state = client.get(STATE, query_string={"tv": other}).json
    assert state["playlist"]["id"] == playlist_id and state["artwork"]["id"] in reds

    later = now() + timedelta(days=1)  # the next change of work, still during the pause
    display.controller.tick(later)
    assert [color_of(image) for image in kitchen.publications] == ["red", "red"]
    changed = artwork.piece(cfg, display.library, later, playlist_id=playlist_id)["id"]
    assert changed in reds - {state["artwork"]["id"]}

    assert client.post(RESUME, json={"tv": other}).json == {"status": "resumed"}
    display.controller.tick()
    assert client.get(STATE, query_string={"tv": other}).json["playlist"] is None
    assert artwork.todays(cfg, display.library, now())["id"] == automatic
    assert color_of(kitchen.publications[-1]) == ("blue" if automatic == ids["blue"] else "red")

    assert screen.publications == [] and hold_of(app) is None
    assert artwork.todays(main_cfg, library, now())["id"] == main_before


def test_the_web_form_shows_a_playlist_on_the_second_tv(house):
    app, _, screen, ids = house
    playlist_id = playlist_of(app, ids, "blue")
    other, kitchen = add_kitchen(app)
    browser = app.test_client()
    response = post(browser, "/screen/show-playlist", {"playlist": playlist_id, "tv": other, "back": "gallery"})
    assert response.status_code == 302
    assert [color_of(image) for image in kitchen.publications] == ["blue"] and screen.publications == []
    assert "Marines" in read(browser, f"/tv/{other}")


def hold_banners(page):
    return re.findall(r'<div class="alert banner hold-banner.*?</div>', page, re.S)


def test_the_playlists_page_says_where_a_playlist_plays_and_goes_back_to_automatic(house):
    app, _, screen, ids = house
    playlist_id = playlist_of(app, ids, "blue")
    other, kitchen = add_kitchen(app)
    browser = app.test_client()
    assert hold_banners(read(browser, "/playlists")) == []

    response = post(browser, "/screen/show-playlist", {"playlist": playlist_id, "tv": other, "back": "playlists"})
    assert response.status_code == 302 and response.location.startswith("/playlists")
    assert [color_of(image) for image in kitchen.publications] == ["blue"] and screen.publications == []
    (banner,) = hold_banners(read(browser, "/playlists"))
    assert re.search(r"Marines plays on Kitchen until .*\d:\d\d", banner)
    assert "Back to automatic" in banner and f"/screen/resume?tv={other}" in banner
    (french,) = hold_banners(read(browser, "/playlists", FRENCH))
    assert "Marines joue sur Kitchen jusqu’à" in french and "Revenir à l’automatique" in french

    back = post(browser, f"/screen/resume?tv={other}&current=main", {"back": "playlists"})
    assert back.location == "/playlists?tv=main"
    assert hold_banners(read(browser, "/playlists")) == []


def test_the_playlists_page_says_a_playlist_plays_until_resumed(house):
    app, client, _, ids = house
    show(client, playlist=playlist_of(app, ids, "blue"), hold="resumed")
    (banner,) = hold_banners(read(app.test_client(), "/playlists"))
    assert re.search(r"Marines plays on .+ until you resume", banner)


# A work of Explorer, named "museum:number". The museum is fake.

KEEP = "/api/v1/explorer/keep"


class Museum:
    """The Met with two works: 7 says nothing of its subject, 8 has a title that hurtful() refuses."""

    FILTERS, HOSTS = frozenset(), {"example.org"}

    def __init__(self):
        self.error, self.fetched = None, 0

    def artwork(self, object_id):
        title = {"7": "Untitled", "8": "Two Negroes"}[object_id]
        return {"source": "met", "source_id": object_id, "title": title, "artist": "Someone", "year": "1880",
                "begin_year": 1880, "end_year": 1880, "work_type": "painting", "era": None, "license": "CC0",
                "rights": "Public domain", "source_url": "https://example.org/1", "image": "https://example.org/i.jpg",
                "thumb": "https://example.org/t.jpg", "small": "https://example.org/s.jpg", "width": 6000, "height": 4000,
                "subjects": [], "department": "", "classification": ""}

    def fetch(self, url, **options):
        self.fetched += 1
        if self.error:
            raise self.error
        return painting("blue")


@pytest.fixture
def museum(house, monkeypatch):
    fake = Museum()
    monkeypatch.setitem(providers.ADAPTERS, "met", fake)
    monkeypatch.setattr(providers, "fetch", fake.fetch)
    app = house[0]
    app.extensions["configs"].mutate(lambda raw: raw["art"].update(sources=["met"]))
    catalogue = app.extensions["explorer"].catalogue
    catalogue.progress("met")
    catalogue.save("met", Step({}, [fake.artwork(number) for number in ("7", "8")]), now=1)
    return fake


def keep(client, work, **headers):
    response = client.post(KEEP, json={"work": work})
    assert response.status_code == 202, response.json
    return client.get(JOBS + response.json["job"], headers=headers).json


def works_of(app, number="7"):
    return [art for art in app.extensions["library"].all() if (art["source"], art["source_id"]) == ("met", number)]


@pytest.mark.parametrize("number", ["7", "8"])
def test_show_a_work_of_explorer_makes_it_a_discovery(house, museum, number):
    app, client, screen, _ = house
    work = {"source": "met", "source_id": number}
    with pytest.raises(providers.Filtered):  # Art Frames would not choose it by itself
        providers.import_discovery(app.extensions["library"], *work.values())
    job = show(client, work=f"met:{number}")
    (art,) = works_of(app, number)
    assert (job["state"], job["artwork"], art["kind"]) == ("shown", art["id"], "discovery")
    assert "art_mode" not in job and hold_of(app).art_id == art["id"] and len(screen.publications) == 1
    assert client.get(STATE).json["artwork"]["kind"] == "discovery"


def test_the_download_of_a_shown_work_is_in_the_job(house, museum):
    app, client, _, _ = house
    app.extensions["jobs"].mode = "manual"
    job_id = client.post(SHOW, json={"work": "met:7", "artMode": True}).json["job"]
    assert museum.fetched == 0 and "artwork" not in client.get(JOBS + job_id).json
    app.extensions["jobs"].drain()
    job = client.get(JOBS + job_id).json
    assert museum.fetched == 1 and (job["state"], job["art_mode"]) == ("shown", "already")
    assert job["artwork"] == works_of(app)[0]["id"]


def test_showing_a_work_twice_makes_no_duplicate(house, museum):
    app, client, _, _ = house
    first, second = show(client, work="met:7"), show(client, work="met:7", hold="hour")
    assert first["artwork"] == second["artwork"] and len(works_of(app)) == 1 and museum.fetched == 1


def test_showing_a_kept_work_leaves_it_in_my_selection(house, museum):
    app, client, _, _ = house
    kept = keep(client, "met:7")
    assert show(client, work="met:7")["artwork"] == kept["artwork"]
    assert works_of(app)[0]["kind"] == "selection" and museum.fetched == 1


@pytest.mark.parametrize("awake", [True, False])
def test_a_work_only_shown_goes_after_30_days(house, museum, awake):
    app, client, screen, _ = house
    screen.awake = awake
    job = show(client, work="met:7")
    assert (job["state"] == "shown") is awake and job["artwork"]  # it can be kept even when the TV refused it
    library = app.extensions["library"]
    assert library.purge(now() + KEEP_DISCOVERY - timedelta(hours=1)) == []
    assert library.purge(now() + KEEP_DISCOVERY + timedelta(hours=1)) == [job["artwork"]]


def test_a_shown_work_can_be_kept_or_hidden_with_the_id_of_its_job(house, museum):
    app, client, _, _ = house
    first = show(client, work="met:7")["artwork"]
    assert client.post(f"/api/v1/artworks/{first}/keep").status_code == 200
    second = show(client, work="met:8")["artwork"]
    assert client.post(f"/api/v1/artworks/{second}/hide").status_code == 200
    assert works_of(app)[0]["kind"] == "selection" and not works_of(app, "8")
    assert show(client, work="met:8")["state"] == "shown"  # "Never show again" binds Art Frames, not a person


def test_keep_a_work_of_explorer(house, museum):
    app, client, screen, _ = house
    app.extensions["jobs"].mode = "manual"
    job_id = client.post(KEEP, json={"work": "met:7"}).json["job"]
    assert museum.fetched == 0 and client.get(JOBS + job_id).json["state"] == "queued"
    app.extensions["jobs"].drain()
    job = client.get(JOBS + job_id, headers=FRENCH).json
    (art,) = works_of(app)
    assert (job["state"], job["reason"], job["artwork"], art["kind"]) == ("kept", None, art["id"], "selection")
    assert job["message"] == "« Untitled » est dans Ma sélection." and screen.publications == []


def test_keep_a_work_that_is_a_discovery(house, museum):
    app, client, _, _ = house
    shown = show(client, work="met:7")["artwork"]
    assert keep(client, "met:7")["artwork"] == shown == keep(client, "met:7")["artwork"]
    assert [art["kind"] for art in works_of(app)] == ["selection"] and museum.fetched == 1


@pytest.mark.parametrize("error, reason, words", [
    (FetchError("busy", status=503), "museum-failed", "Un musée n’a pas répondu"),
    (TimeoutError(), "museum-failed", "Un musée n’a pas répondu"),
    (FetchError("gone", status=404), "no-image", "Le musée ne donne pas"),
])
def test_a_museum_that_fails_gives_a_clear_reason(house, museum, error, reason, words):
    app, client, screen, _ = house
    museum.error = error
    for path in (SHOW, KEEP):
        job_id = client.post(path, json={"work": "met:7"}).json["job"]
        job = client.get(JOBS + job_id, headers=FRENCH).json
        assert (job["state"], job["reason"], job["artwork"]) == ("refused", reason, None) and words in job["message"]
    assert screen.publications == [] and hold_of(app) is None and not works_of(app)


@pytest.mark.parametrize("body, code, status", [
    (None, 400, "bad-request"), ({}, 400, "bad-request"), ({"work": 7}, 400, "bad-request"),
    ({"work": "met:99"}, 404, "unknown-work"), ({"work": "rijks:7"}, 404, "unknown-work")])
def test_what_keep_refuses(house, museum, body, code, status):
    response = house[1].post(KEEP, json=body)
    assert (response.status_code, response.json) == (code, {"status": status})


def test_keep_needs_a_token(house):
    assert house[0].test_client().post(KEEP, json={}).status_code == 401
