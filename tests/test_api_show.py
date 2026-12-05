"""The command routes of the JSON API (api_web.py): show an artwork or a layout, resume, follow the job."""

import io
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from PIL import Image
from test_app_schedule import RotationScreen, three_apps, write  # noqa: F401  (a fixture)
from test_web import PASSWORD, auth, csrf

from art_frames import apps, artwork
from art_frames.config import Config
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
    assert page.status_code == 200 and "until you resume" in page.text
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
