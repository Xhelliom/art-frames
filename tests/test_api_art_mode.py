"""artMode on POST /api/v1/show: the one explicit exception to "never leave a programme".

The image goes to a TV in TV mode and is selected without being shown, then one Art Mode request follows,
after power and Art Mode are read again on the same connection. Never a key, never from standby or an
unknown state, and a request without a reply is "unconfirmed", not tried again.
"""

import base64
import io
import json
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from PIL import Image
from samsungtvws.exceptions import ConnectionFailure, ResponseError

from art_frames import artwork, television
from art_frames.config import Config, private_write
from art_frames.television import Television
from art_frames.web import create_app

SHOW, JOBS, STATE = "/api/v1/show", "/api/v1/jobs/", "/api/v1/state"
PASSWORD = "a-long-test-password-not-a-real-secret"
PAGE = {"Authorization": "Basic " + base64.b64encode(b"dayframe:" + PASSWORD.encode()).decode()}


class Clock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class FrameTV:
    """A Frame behind Television.remote(). `power` and `mode` are what it reports now.

    `fail` maps a call name to the exception that call raises. `switches` is False for a TV that
    ignores set_artmode. `after` maps a call name to a change of the TV right after that call.
    """

    def __init__(self, power="on", mode="off"):
        self.power, self.mode = power, mode
        self.requests, self.keys, self.fail, self.after = [], [], {}, {}
        self.switches, self.silent = True, False
        self.current = "old"

    def call(self, name, *details):
        self.requests.append((name, *details))
        try:
            if name in self.fail:
                raise self.fail[name]
        finally:
            if name in self.after:
                self.after.pop(name)()

    def remote(self, **kwargs):
        tv = self

        def info():
            if tv.power is None:
                raise OSError("no route to the TV")
            return {"device": {"PowerState": tv.power}}

        def get_artmode():
            if tv.silent:
                raise ConnectionFailure("no reply")
            return tv.mode

        def upload(image, **options):
            tv.call("upload")
            return "new"

        def select_image(content_id, show=True):
            tv.call("select", content_id, show)
            tv.current = content_id

        def set_artmode(value):
            def switch():
                if tv.switches:
                    tv.mode = "on"
            if "set_artmode" not in tv.fail:
                switch()
            tv.call("set_artmode", value)

        def art(**options):
            return SimpleNamespace(
                get_artmode=get_artmode, upload=upload, select_image=select_image, set_artmode=set_artmode,
                get_current=lambda: {"content_id": tv.current}, delete_list=lambda ids: True,
                close=lambda: None,
            )

        return SimpleNamespace(
            rest_device_info=info, art=art, close=lambda: None,
            hold_key=lambda *args: tv.keys.append(args),
            send_key=lambda *args, **options: tv.keys.append(args),
        )

    def names(self):
        return [request[0] for request in self.requests]


def painting(color):
    stream = io.BytesIO()
    Image.new("RGB", (1600, 900), color).save(stream, "PNG")
    return stream.getvalue()


def install_layouts(sites, monkeypatch):
    """The built-in morning layout, plus News."""
    for folder, manifest in (("installed", {"id": "morning", "name": "Morning", "artwork": True}),
                             ("apps/news", {"id": "news", "name": "News"})):
        path = sites / folder / "layout.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(manifest))
    monkeypatch.setenv("DAYFRAME_LAYOUT_MANIFEST", str(sites / "installed" / "layout.json"))
    monkeypatch.setenv("DAYFRAME_DEFAULT_SITE_SOCKET", "website.sock")
    monkeypatch.setenv("DAYFRAME_SITES_DIR", str(sites))
    monkeypatch.setenv("DAYFRAME_APPS", "news=news-scope")


def hold_of(app):
    return app.extensions["controller"].rotation_status().hold


def other_color(app):
    """The color of the artwork that is not today's."""
    cfg = app.extensions["configs"].load()
    today = artwork.todays(cfg, app.extensions["library"], datetime.now(ZoneInfo("UTC")))
    return "blue" if today["title"] == "Red" else "red"


@pytest.fixture
def house(tmp_path, monkeypatch):
    """An app with two artworks, and a real Television in front of a fake Frame."""
    install_layouts(tmp_path / "sites", monkeypatch)
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    app.extensions["configs"].save(Config(tv={"ip": "192.0.2.10"}, timezone="UTC"))
    library = app.extensions["library"]
    ids = {color: library.add(painting(color), title=color.title()) for color in ("red", "blue")}
    client = app.test_client()
    client.environ_base["HTTP_AUTHORIZATION"] = "Bearer " + app.extensions["auth"].devices.create("Frame")
    controller = app.extensions["controller"]
    controller.capture = lambda cfg, library, now, *, app=None, **kw: ("layout " + app.id if app else "site").encode()
    cfg = app.extensions["configs"].load()
    device = Television(cfg.tv, app.extensions["configs"].root)
    private_write(device.token, b"synthetic-token")
    tv = FrameTV()
    monkeypatch.setattr(device, "remote", tv.remote)
    clock = Clock()
    monkeypatch.setattr(television.time, "monotonic", clock.monotonic)
    monkeypatch.setattr(television.time, "sleep", clock.sleep)
    controller.tv_factory = lambda cfg: device
    return app, client, tv, ids


def show(client, **body):
    response = client.post(SHOW, json={"tv": "main", **body})
    assert response.status_code == 202, response.json
    return client.get(JOBS + response.json["job"]).json


@pytest.mark.parametrize("what", ["artwork", "layout"])
def test_a_tv_in_tv_mode_is_switched_once_and_shows_the_choice(house, what):
    app, client, tv, ids = house
    body = {"artwork": ids[other_color(app)]} if what == "artwork" else {"layout": "news"}
    job = show(client, artMode=True, **body)
    assert (job["state"], job["reason"], job["art_mode"]) == ("shown", None, "switched")
    assert tv.requests == [("upload",), ("select", "new", False), ("set_artmode", True), ("select", "new", True)]
    assert tv.keys == []
    assert hold_of(app) is not None
    assert client.get(STATE).json["art_mode"] is True


@pytest.mark.parametrize("extra", [{}, {"artMode": False}])
def test_without_art_mode_a_tv_in_tv_mode_gets_nothing(house, extra):
    app, client, tv, ids = house
    job = show(client, artwork=ids["red"], **extra)
    assert (job["state"], job["reason"]) == ("refused", "watching")
    assert "art_mode" not in job
    assert tv.requests == [] and tv.keys == [] and hold_of(app) is None


@pytest.mark.parametrize("power, mode, silent, reason", [
    ("standby", "off", False, "asleep"),
    ("standby", "on", False, "asleep"),
    ("off", "off", False, "asleep"),
    (None, "off", False, "unknown"),
    ("on", "", False, "unknown"),
    ("on", "off", True, "unknown"),
])
def test_a_tv_in_standby_or_in_an_unknown_state_gets_no_request(house, power, mode, silent, reason):
    app, client, tv, ids = house
    tv.power, tv.mode, tv.silent = power, mode, silent
    job = show(client, artwork=ids["red"], artMode=True)
    assert (job["state"], job["reason"], job["art_mode"]) == ("refused", reason, None)
    assert tv.requests == [] and tv.keys == [] and hold_of(app) is None


def test_a_tv_already_in_art_mode_says_so_and_gets_no_art_mode_request(house):
    app, client, tv, ids = house
    tv.mode = "on"
    job = show(client, artwork=ids["red"], artMode=True)
    assert (job["state"], job["art_mode"]) == ("shown", "already")
    assert tv.requests == [("upload",), ("select", "new", True)] and tv.keys == []


def test_a_tv_that_stays_in_tv_mode_says_so(house):
    app, client, tv, ids = house
    tv.switches = False
    job = show(client, artwork=ids[other_color(app)], artMode=True)
    assert (job["state"], job["reason"], job["art_mode"]) == ("refused", "tv-mode", "tv-mode")
    assert tv.names() == ["upload", "select", "set_artmode"] and tv.keys == []
    assert hold_of(app) is None
    # The TV holds the unshown choice as its current picture: the next pass in Art Mode sends the schedule's.
    tv.mode, tv.requests = "on", []
    app.extensions["controller"].tick()
    assert tv.names() == ["upload", "select"]


@pytest.mark.parametrize("change, reason", [
    ({"power": "standby"}, "asleep"),
    ({"silent": True}, "no-reply"),
])
def test_the_state_is_read_again_just_before_the_request(house, change, reason):
    app, client, tv, ids = house
    tv.after["select"] = lambda: vars(tv).update(change)
    job = show(client, artwork=ids["red"], artMode=True)
    assert job["reason"] == reason
    assert tv.names() == ["upload", "select"] and tv.keys == []
    assert hold_of(app) is None


def test_a_tv_that_reached_art_mode_during_the_upload_gets_no_request(house):
    app, client, tv, ids = house
    tv.after["select"] = lambda: setattr(tv, "mode", "on")
    job = show(client, artwork=ids["red"], artMode=True)
    assert (job["state"], job["art_mode"]) == ("shown", "already")
    assert tv.requests == [("upload",), ("select", "new", False), ("select", "new", True)]


@pytest.mark.parametrize("error, state, reason, art_mode", [
    (ConnectionFailure("no reply"), "unconfirmed", "no-reply", "unconfirmed"),
    (ResponseError("refused"), "refused", "tv-mode", "tv-mode"),
])
def test_an_upload_that_fails_leads_to_no_art_mode_request(house, error, state, reason, art_mode):
    app, client, tv, ids = house
    tv.fail["upload"] = error
    job = show(client, artwork=ids["red"], artMode=True)
    assert (job["state"], job["reason"], job["art_mode"]) == (state, reason, art_mode)
    assert tv.names() == ["upload"] and hold_of(app) is None


def test_a_request_without_a_reply_is_unconfirmed_and_sent_once(house):
    app, client, tv, ids = house
    tv.fail["set_artmode"] = ConnectionFailure("no reply")
    tv.after["set_artmode"] = lambda: setattr(tv, "silent", True)
    job = show(client, artwork=ids["red"], artMode=True)
    assert (job["state"], job["reason"], job["art_mode"]) == ("unconfirmed", "unconfirmed", "unconfirmed")
    assert tv.names() == ["upload", "select", "set_artmode"] and tv.keys == []
    assert hold_of(app) is not None  # the TV may show the choice: the schedule must not replace it


def test_a_lost_reply_with_a_tv_that_switched_counts_as_switched(house):
    app, client, tv, ids = house
    tv.fail["set_artmode"] = ConnectionFailure("no reply")
    tv.after["set_artmode"] = lambda: setattr(tv, "mode", "on")
    job = show(client, artwork=ids["red"], artMode=True)
    assert (job["state"], job["art_mode"]) == ("shown", "switched")
    assert tv.names().count("set_artmode") == 1


@pytest.mark.parametrize("value", ["yes", 1, None])
def test_art_mode_must_be_true_or_false(house, value):
    _, client, tv, ids = house
    response = client.post(SHOW, json={"tv": "main", "artwork": ids["red"], "artMode": value})
    assert (response.status_code, response.json["status"]) == (400, "bad-request")
    assert tv.requests == []


def test_nothing_is_sent_before_the_art_channel_is_ready(monkeypatch):
    """The Frame sometimes accepts the connection and then stays silent."""
    sent = []

    def silent():
        raise ConnectionFailure("no ms.channel.ready")

    def connect(self):
        self.connection = SimpleNamespace(recv=silent, send=sent.append, close=lambda: None,
                                          settimeout=lambda seconds: None)
        return self.connection

    monkeypatch.setattr("art_frames.tv_artwork.BoundedArt._connect_bounded", connect)
    channel = television.Remote(host="192.0.2.10", port=8002, timeout=1).art()
    with pytest.raises(ConnectionFailure):
        channel.set_artmode(True)
    assert sent == []


def test_show_on_tv_from_the_pages_switches_a_tv_in_tv_mode_once(house):
    app, _, tv, ids = house
    browser = app.test_client()
    browser.get("/gallery", headers=PAGE)
    with browser.session_transaction() as session:
        token = session["csrf"]
    response = browser.post("/screen/show-artwork", headers=PAGE,
                            data={"csrf": token, "artwork": ids[other_color(app)], "back": "gallery"})
    assert response.status_code == 302
    assert tv.requests == [("upload",), ("select", "new", False), ("set_artmode", True), ("select", "new", True)]
    assert tv.keys == [] and hold_of(app).art_id == ids[other_color(app)]
