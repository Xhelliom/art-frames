"""Device tokens for the JSON API (auth.py, api_web.py, the Devices card of the Server page)."""

import base64
import hashlib
import html
import json
import re

import pytest

from art_frames.web import create_app

PASSWORD = "a-long-test-password-not-a-real-secret"
PING = "/api/v1/ping"


def sign_in(client):
    with client.session_transaction() as saved:
        token = saved.setdefault("form_token", "test-form-token")
    return client.post("/sign-in", data={"form_token": token, "password": PASSWORD})


def csrf_of(client):
    with client.session_transaction() as saved:
        return saved["csrf"]


@pytest.fixture
def app(tmp_path):
    return create_app(tmp_path / "data", password=PASSWORD, testing=True)


@pytest.fixture
def browser(app):
    client = app.test_client()
    sign_in(client)
    client.get("/server")
    return client


def create(browser, name="Living room frame"):
    return browser.post("/server/devices", data={"csrf": csrf_of(browser), "name": name})


def token_in(response):
    found = re.search(r"afd_[A-Za-z0-9_-]{40,}", response.text)
    assert found, response.text
    return found.group(0)


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def stored(app):
    return json.loads((app.extensions["configs"].root / "devices.json").read_text())["devices"]


def test_a_new_token_is_shown_once_and_only_its_sha256_is_stored(app, browser):
    response = create(browser)
    assert response.status_code == 200
    token = token_in(response)
    page = browser.get("/server").text
    assert "Living room frame" in page and token not in page
    root = app.extensions["configs"].root
    assert not any(token.encode() in path.read_bytes() for path in root.rglob("*") if path.is_file())
    [record] = stored(app)
    assert record["sha256"] == hashlib.sha256(token.encode()).hexdigest()
    assert sorted(record) == ["created", "id", "last_used", "name", "sha256"]
    assert record["created"] and record["last_used"] is None
    assert (root / "devices.json").stat().st_mode & 0o077 == 0
    # The token is not kept in the session cookie either.
    with browser.session_transaction() as saved:
        assert token not in json.dumps(dict(saved), default=str)


def test_ping_needs_a_token_that_is_not_revoked(app, browser):
    token = token_in(create(browser))
    device = app.test_client()
    response = device.get(PING, headers=bearer(token))
    assert response.status_code == 200 and response.json == {"status": "ok"}
    assert "Set-Cookie" not in response.headers
    assert not any(name.startswith("Access-Control-") for name, _ in response.headers)  # no CORS
    assert stored(app)[0]["last_used"]
    for headers in ({}, bearer("afd_" + "x" * 43), bearer(""), {"Authorization": token}):
        refused = device.get(PING, headers=headers)
        assert refused.status_code == 401 and refused.is_json
        assert "Set-Cookie" not in refused.headers
    revoke = browser.post(f"/server/devices/{stored(app)[0]['id']}/revoke", data={"csrf": csrf_of(browser)})
    assert revoke.status_code == 302 and stored(app) == []
    assert device.get(PING, headers=bearer(token)).status_code == 401


def test_only_a_token_opens_the_api(app, browser):
    basic = {"Authorization": "Basic " + base64.b64encode(f"art-frames:{PASSWORD}".encode()).decode()}
    assert app.test_client().get(PING, headers=basic).status_code == 401
    assert browser.get(PING).status_code == 401  # a signed-in browser has no token


@pytest.mark.parametrize("path", ["/", "/server", "/household", "/activity.json", "/api/v1x", "/api",
                                  "/static/app.js"])
def test_a_token_opens_nothing_outside_the_api(app, browser, path):
    token = token_in(create(browser))
    assert app.test_client().get(path, headers=bearer(token)).status_code == 401


def test_a_token_cannot_post_a_form_or_make_another_token(app, browser):
    token = token_in(create(browser))
    response = app.test_client().post("/server/devices", data={"name": "Intruder"}, headers=bearer(token))
    assert response.status_code == 401 and len(stored(app)) == 1


def test_an_api_post_needs_no_csrf_and_forms_still_do(app):
    # The only route of the API today is a GET, so the test adds a POST route under the same prefix.
    app.add_url_rule("/api/v1/test-post", "test_post", lambda: {"status": "posted"}, methods=["POST"])
    browser = app.test_client()
    sign_in(browser)
    browser.get("/server")
    token = token_in(create(browser))
    device = app.test_client()
    assert device.post("/api/v1/test-post", json={}, headers=bearer(token)).json == {"status": "posted"}
    assert device.post("/api/v1/test-post", json={}).status_code == 401
    assert browser.post("/api/v1/test-post", json={}).status_code == 401
    assert browser.post("/server/devices", data={"name": "No CSRF"}).status_code == 400
    revoke = browser.post(f"/server/devices/{stored(app)[0]['id']}/revoke", headers=bearer(token))
    assert revoke.status_code == 400 and len(stored(app)) == 1


def test_repeated_wrong_tokens_wait(app, browser):
    token = token_in(create(browser))
    device = app.test_client()
    for _ in range(5):
        assert device.get(PING, headers=bearer("wrong")).status_code == 401
    response = device.get(PING, headers=bearer("wrong"))
    assert response.status_code == 429 and int(response.headers["Retry-After"]) > 0
    assert device.get(PING, headers=bearer(token)).status_code == 429
    # Another address is not held back, and the sign-in form keeps its own count.
    other = {"REMOTE_ADDR": "192.0.2.20"}
    assert device.get(PING, headers=bearer(token), environ_overrides=other).status_code == 200
    assert sign_in(app.test_client()).status_code == 302


def test_requests_without_a_token_do_not_count(app):
    device = app.test_client()
    for _ in range(8):
        assert device.get(PING).status_code == 401


def test_the_host_filter_still_applies(tmp_path, monkeypatch):
    monkeypatch.setenv("ART_FRAMES_HOSTS", "*")
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    token = app.extensions["auth"].devices.create("Frame")
    client = app.test_client()
    assert client.get(PING, headers=bearer(token)).status_code == 200
    assert client.get(PING, headers=bearer(token), base_url="http://evil.example").status_code == 400


def test_the_api_stays_closed_until_a_password_exists(tmp_path):
    app = create_app(tmp_path / "data", testing=True)
    token = app.extensions["auth"].devices.create("Frame")
    assert app.test_client().get(PING, headers=bearer(token)).status_code == 401


@pytest.mark.parametrize("name", ["", "   ", "x" * 41])
def test_a_token_needs_a_short_name(app, browser, name):
    response = create(browser, name)
    assert response.status_code == 400 and "afd_" not in response.text


def test_there_is_a_limit_on_the_number_of_devices(app, browser):
    for number in range(20):
        app.extensions["auth"].devices.create(f"Device {number}")
    assert create(browser).status_code == 400 and len(stored(app)) == 20


def test_a_damaged_token_file_opens_nothing_and_is_kept(app, browser):
    token = token_in(create(browser))
    path = app.extensions["configs"].root / "devices.json"
    path.write_text("not json")
    assert app.test_client().get(PING, headers=bearer(token)).status_code == 401
    assert browser.get("/server").status_code == 200
    assert create(browser).status_code == 400 and path.read_text() == "not json"


def test_the_devices_card_in_french(app, browser):
    create(browser)
    page = html.unescape(browser.get("/server", headers={"Accept-Language": "fr"}).text)
    for words in ("Jetons d’accès (API)", "Nom de l’appareil", "Créer un jeton", "Jamais utilisé", "Révoquer"):
        assert words in page
