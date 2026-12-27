"""Discovery and the radio "More like this" in the JSON API (api_web.py). The TV and the museums are fake."""

import io
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from PIL import Image

from art_frames import apps, providers
from art_frames.explorer import Catalogue
from art_frames.explorer.listings import Step
from art_frames.network import FetchError
from art_frames.web import create_app

API = "/api/v1"


def picture(number):
    output = io.BytesIO()
    Image.new("RGB", (640, 360), (number * 25 % 256, 90, 160)).save(output, "JPEG")
    return output.getvalue()


def record(number):
    return {"source": "met", "source_id": str(number), "title": f"Flowers {number}", "artist": f"Painter {number}",
            "year": "1880", "begin_year": 1880, "end_year": 1880, "work_type": "painting", "era": None, "license": "CC0",
            "rights": "Public domain", "source_url": "https://example.org/1", "image": f"https://example.org/{number}.jpg",
            "thumb": "https://example.org/t.jpg", "small": f"https://example.org/{number}s.jpg", "width": 6000,
            "height": 4000, "subjects": ["Flowers"], "department": "", "classification": "Painting"}


class Museum:
    FILTERS, HOSTS = frozenset(), {"example.org"}
    error = None

    def artwork(self, object_id):
        return record(int(object_id))

    def fetch(self, url, **_):
        if self.error:
            raise self.error
        return picture(int(re.search(r"(\d+)\.jpg", url).group(1)))


class TV:
    def __init__(self):
        self.awake, self.playing, self.current, self.sent = True, False, None, 0

    def status(self):
        return {"awake": self.awake, "playing": self.playing, "paired": True, "known": True}

    def current_artwork(self):
        return self.current

    def publish(self, image, owned, record_upload, *, keep=()):
        assert self.awake
        self.sent += 1
        self.current = f"upload-{self.sent}"
        record_upload(self.current)
        return self.current, [self.current], True

    def remove_old(self, owned, selected, keep=()):
        return [selected]

    def select(self, content_id):
        self.current = content_id
        return True


class Remote:
    """A device with a token, as Cimaise."""

    def __init__(self, app, museum):
        self.app, self.museum, self.tv, self.library = app, museum, TV(), app.extensions["library"]
        app.extensions["controller"].tv_factory = lambda cfg: self.tv
        self.client = app.test_client()
        self.client.environ_base["HTTP_AUTHORIZATION"] = "Bearer " + app.extensions["auth"].devices.create("Cimaise")
        self.client.environ_base["HTTP_ACCEPT_LANGUAGE"] = "fr"
        self.roses = self.library.add(picture(0), title="Roses", artist="Someone Else", year="1885")

    def state(self):
        return self.client.get(API + "/state").json

    def post(self, path, code=202, **body):
        response = self.client.post(API + path, json=body)
        assert response.status_code == code, response.json
        return response.json

    def job(self, job_id):
        return self.client.get(f"{API}/jobs/{job_id}").json

    def run(self, path, **body):
        return self.job(self.post(path, **body)["job"])


@pytest.fixture
def remote(tmp_path, monkeypatch):
    museum = Museum()
    monkeypatch.setitem(providers.ADAPTERS, "met", museum)
    monkeypatch.setattr(providers, "fetch", museum.fetch)
    monkeypatch.setattr(apps, "sources", lambda cfg, available=None: [apps.ARTWORK])  # as with installed layouts
    app = create_app(tmp_path / "data", password="correct horse battery", testing=True)
    app.extensions["configs"].mutate(lambda raw: (
        raw.update(tv={"ip": "192.168.1.50", "mac": "AA:BB:CC:DD:EE:FF"}), raw["art"].update(sources=["met"])))
    catalogue = Catalogue(app.extensions["library"].root / "explorer")
    catalogue.progress("met")
    catalogue.save("met", Step({}, [record(number) for number in range(1, 9)]), now=1)
    for number in range(1, 9):
        catalogue.put_thumb(catalogue.get("met", str(number)), b"a thumbnail")
    return Remote(app, museum)


@pytest.mark.parametrize("path", ["/radio", "/radio/next"])
def test_the_radio_routes_need_a_token(remote, path):
    assert remote.app.test_client().post(API + path, json={}).status_code == 401


def test_a_work_of_my_selection_has_no_reason_and_no_radio_plays(remote):
    state = remote.state()
    assert (state["artwork_of_day"]["kind"], state["artwork_of_day"]["reason"]) == ("selection", None)
    assert state["radio"] is None


def test_a_discovery_says_why_it_is_there_until_it_is_kept(remote):
    art_id = remote.library.add(picture(1), title="Wheat", artist="Someone Else", kind="discovery", search_id="discovery",
                                reason="artist", close_to=remote.roses)
    assert remote.run("/show", artwork=art_id)["state"] == "shown"
    shown = remote.state()["artwork"]
    assert (shown["id"], shown["kind"]) == (art_id, "discovery")
    assert shown["reason"] == "Découverte : proche des œuvres de Someone Else que vous avez gardées"
    kept = remote.post(f"/artworks/{art_id}/keep", 200)
    assert set(kept["artwork"]) == {"id", "title", "artist", "year", "museum", "tile_url", "picture_url"}
    shown = remote.state()["artwork"]
    assert (shown["kind"], shown["reason"]) == ("selection", None)


def test_start_next_and_stop_a_radio(remote):
    before = datetime.now(ZoneInfo("UTC"))
    assert remote.run("/radio", artwork=remote.roses)["state"] == "shown"
    state = remote.state()
    first = state["artwork"]
    assert state["radio"]["name"] == "Plus comme « Roses »"
    until = datetime.fromisoformat(state["radio"]["until"])
    assert timedelta(hours=2) <= until - before < timedelta(hours=2, minutes=1)
    assert state["pause"] == {"reason": "hold", "until": state["radio"]["until"]}
    assert state["screen"]["id"] == "artwork" and state["playlist"] is None
    assert first["kind"] == "discovery" and first["reason"]
    held = remote.app.extensions["controller"].rotation_status().hold.radio
    assert held["every"] == 15 and "subject:flowers" in held["tags"]
    assert remote.run("/radio/next", tv="main")["state"] == "shown"
    state = remote.state()
    assert state["radio"] and state["artwork"]["id"] != first["id"]
    assert remote.post("/resume", 200, tv="main") == {"status": "resumed"}
    assert remote.state()["radio"] is None
    assert remote.post("/radio/next", 409) == {"status": "no-radio"}


def test_hide_replaces_the_work_on_screen_at_once(remote):
    remote.run("/radio", artwork=remote.roses)
    hidden = remote.state()["artwork"]["id"]
    sent = remote.tv.sent
    answer = remote.post(f"/artworks/{hidden}/hide", 200)
    (item,) = answer["jobs"]
    assert answer["status"] == "hidden" and item["tv"] == "main"
    assert remote.job(item["job"])["state"] == "shown" and remote.tv.sent == sent + 1
    state = remote.state()
    assert state["radio"] and state["artwork"]["id"] != hidden
    assert remote.post(f"/artworks/{hidden}/hide", 404) == {"status": "unknown-artwork"}


def test_hide_elsewhere_sends_nothing(remote):
    away = remote.library.add(picture(1), title="Away", kind="discovery")
    assert remote.post(f"/artworks/{away}/hide", 200) == {"status": "hidden"} and remote.tv.sent == 0


def test_no_other_work_ready_or_a_silent_museum(remote):
    remote.run("/radio", artwork=remote.roses)
    remote.museum.error = FetchError("down")
    job = remote.run("/radio/next")
    assert (job["state"], job["reason"]) == ("refused", "not-ready") and "Aucune autre œuvre" in job["message"]
    assert remote.state()["radio"]
    remote.post("/resume", 200)
    job = remote.run("/radio", artwork=remote.roses)
    assert (job["state"], job["reason"]) == ("refused", "museum-failed") and remote.state()["radio"] is None


def test_the_tv_is_left_alone_when_off_or_watched(remote):
    remote.tv.awake, remote.tv.playing = False, True
    assert remote.run("/radio", artwork=remote.roses)["reason"] == "watching"
    assert remote.state()["radio"] is None and remote.tv.sent == 0
    remote.tv.awake, remote.tv.playing = True, False
    remote.run("/radio", artwork=remote.roses)
    remote.tv.awake = False
    assert remote.run("/radio/next")["reason"] == "asleep" and remote.state()["radio"]


@pytest.mark.parametrize("body, code, status", [
    ({}, 400, "bad-request"), ({"artwork": 3}, 400, "bad-request"), ({"artwork": "ROSES", "artMode": "yes"}, 400, "bad-request"),
    ({"artwork": "gone"}, 404, "unknown-artwork"), ({"artwork": "ROSES", "tv": "nope"}, 404, "unknown-tv")])
def test_what_it_refuses(remote, body, code, status):
    body = {key: remote.roses if value == "ROSES" else value for key, value in body.items()}
    assert remote.post("/radio", code, **body) == {"status": status}


def test_a_radio_from_a_work_of_explorer_does_not_import_that_work(remote):
    assert remote.run("/radio", work="met:3")["state"] == "shown"
    state = remote.state()
    assert state["radio"]["name"] == "Plus comme « Flowers 3 »" and state["artwork"]["title"] != "Flowers 3"
    assert remote.library.find("met", "3") is None


def test_a_radio_from_a_work_of_explorer_already_in_the_library(remote):
    remote.library.add(picture(3), title="Flowers 3", artist="Painter 3", source="met", source_id="3", kind="discovery")
    remote.app.extensions["configs"].mutate(lambda raw: raw["art"].update(sources=["met", "rijks"]))
    assert remote.run("/radio", work="met:3")["state"] == "shown"
    assert remote.state()["radio"]["name"] == "Plus comme « Flowers 3 »"


def test_a_radio_starts_from_one_known_work_only(remote):
    for work in ("met:99", "rijks:1", "nowhere:1", "met", ""):
        assert remote.post("/radio", 404, work=work) == {"status": "unknown-work"}
    for body in ({"work": 3}, {"work": "met:3", "artwork": remote.roses}):
        assert remote.post("/radio", 400, **body) == {"status": "bad-request"}


def test_a_work_too_little_known(remote):
    unknown = remote.library.add(picture(9), title="Untitled", artist="")
    refused = remote.post("/radio", 409, artwork=unknown)
    assert refused["status"] == "too-little-known" and "On en sait trop peu" in refused["message"]
