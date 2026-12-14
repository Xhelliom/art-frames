"""The thumbnails of Find art come from this server: known hosts only, one bounded disk cache, no workaround."""

import http.client
import io
import os
from urllib.parse import quote

import pytest
from PIL import Image

from art_frames import network, providers, thumbnails
from art_frames.network import FetchError
from art_frames.web import create_app

PROXIED = {
    "cleveland": "https://openaccess-cdn.clevelandart.org/a.jpg",
    "met": "https://images.metmuseum.org/a.jpg",
    "artic": "https://www.artic.edu/iiif/2/a/full/843,/0/default.jpg",
    "nga": "https://api.nga.gov/iiif/a/full/!640,640/0/default.jpg",
    "rijks": "https://iiif.micr.io/abc/full/!640,640/0/default.jpg",
    "commons": "https://thumb.wikimedia.org/a.jpg?utm_source=x&b=1",
    "nasa": "https://images-assets.nasa.gov/image/a%20b/a~thumb.jpg",
    "getty": "https://media.getty.edu/iiif/image/a/full/!640,640/0/default.jpg",
    "pexels": "https://images.pexels.com/photos/1/a.jpeg?auto=compress&h=350",
    "smk": "https://iip-thumb.smk.dk/iiif/jp2/a.jp2/full/!1024,/0/default.jpg",
    "bhl": "https://www.biodiversitylibrary.org/pagethumb/1",
    "europeana": "https://api.europeana.eu/thumbnail/v2/url.json?uri=https%3A%2F%2Fexample.org%2Fa.jpg&type=IMAGE",
}


def picture(format="JPEG", size=(64, 48)):
    stream = io.BytesIO()
    Image.new("RGB", size, "navy").save(stream, format)
    return stream.getvalue()


@pytest.fixture
def app(tmp_path):
    app = create_app(tmp_path, demo=True, testing=True)
    app.extensions["configs"].mutate(
        lambda raw: raw.setdefault("art", {}).update(sources=list(providers.ADAPTERS)))
    return app


@pytest.fixture
def asked(monkeypatch):
    """What the server asked the network for; every answer is a picture."""
    calls = []
    monkeypatch.setattr(thumbnails, "fetch", lambda url, **kwargs: calls.append((url, kwargs)) or picture())
    return calls


def address(source, url):
    return f"/discover/thumbnail/{source}?url={quote(url, safe='')}"


def images_of(response):
    policy = response.headers["Content-Security-Policy"]
    return next(part for part in policy.split(";") if part.strip().startswith("img-src")).split()[1:]


def test_the_browser_may_load_pictures_only_from_this_app_and_unsplash(app):
    # Unsplash's API terms require the hotlink: the only exception.
    assert images_of(app.test_client().get("/discover")) == ["'self'", "https://images.unsplash.com"]


def test_every_provider_but_unsplash_is_proxied():
    assert {key for key, adapter in providers.ADAPTERS.items() if getattr(adapter, "THUMB_HOSTS", None)} == set(PROXIED)


@pytest.mark.parametrize("source", PROXIED)
def test_each_provider_s_thumbnail_is_fetched_by_the_server(app, asked, source):
    response = app.test_client().get(address(source, PROXIED[source]))
    assert response.status_code == 200 and response.mimetype == "image/jpeg" and response.data == picture()
    assert response.headers["Cache-Control"] == "private, max-age=86400"
    [(url, options)] = asked
    assert url == PROXIED[source] and options["hosts"] == providers.ADAPTERS[source].THUMB_HOSTS
    assert options["limit"] == thumbnails.LIMIT
    assert options["redirects"] == (1 if source == "bhl" else 0)  # only BHL is expected to redirect


def test_the_page_points_every_picture_at_this_server(app, monkeypatch):
    item = {"source": "met", "source_id": "1", "title": "View", "artist": "A", "year": "", "work_type": "painting",
            "era": None, "license": "CC0", "rights": "CC0", "source_url": "https://www.metmuseum.org/1",
            "image": "https://images.metmuseum.org/full.jpg", "thumb": "https://images.metmuseum.org/a b.jpg?x=1&y=2",
            "width": 5000, "height": 3000, "subjects": ["landscape"]}
    monkeypatch.setattr(providers.met, "search", lambda criteria, cursor: ([item], None))
    text = app.test_client().get("/discover?source=met&q=view&uhd=0&orientation=any&reveal=1").get_data(as_text=True)
    assert 'src="/discover/thumbnail/met?url=https' in text
    assert 'src="https://images.metmuseum.org' not in text


@pytest.mark.parametrize("url", [
    "https://example.com/a.jpg",
    "https://images.metmuseum.org.example.com/a.jpg",
    "https://images.metmuseum.org@example.com/a.jpg",
    "https://openaccess-cdn.clevelandart.org/a.jpg",  # another museum's host
    "http://images.metmuseum.org/a.jpg",
    "https://images.metmuseum.org:8443/a.jpg",
    "https://user@images.metmuseum.org/a.jpg",
    "https://[broken",
    "https://images.metmuseum.org:port/a.jpg",
    "file:///etc/passwd",
    "",
])
def test_the_proxy_refuses_any_other_address(app, asked, url):
    assert app.test_client().get(address("met", url)).status_code == 403
    assert not asked


def test_the_proxy_serves_only_enabled_and_proxied_museums(app, asked):
    client = app.test_client()
    assert client.get(address("unsplash", "https://images.unsplash.com/a")).status_code == 404
    assert client.get(address("nowhere", PROXIED["met"])).status_code == 404
    app.extensions["configs"].mutate(lambda raw: raw["art"].update(sources=["nga"]))
    assert client.get(address("met", PROXIED["met"])).status_code == 404
    assert not asked


def test_the_proxy_needs_a_sign_in(tmp_path, asked):
    client = create_app(tmp_path, password="correct horse battery", testing=True).test_client()
    assert client.get(address("met", PROXIED["met"])).status_code == 401
    assert not asked


@pytest.mark.parametrize("format, mimetype", [("PNG", "image/png"), ("WEBP", "image/webp"), ("GIF", "image/gif")])
def test_a_picture_keeps_its_type(app, monkeypatch, format, mimetype):
    monkeypatch.setattr(thumbnails, "fetch", lambda url, **kwargs: picture(format))
    client = app.test_client()
    for _ in range(2):  # from the museum, then from the disk
        assert client.get(address("met", PROXIED["met"])).mimetype == mimetype


def test_a_thumbnail_is_fetched_once_and_kept_on_disk(app, asked, tmp_path):
    client = app.test_client()
    for _ in range(2):
        assert client.get(address("met", PROXIED["met"])).data == picture()
    assert len(asked) == 1
    assert [path.read_bytes() for path in (tmp_path / "thumbnails").iterdir()] == [picture()]


@pytest.mark.parametrize("outcome", [
    FetchError("Source returned HTTP 403", status=403),  # a challenge, answered as a refusal
    b"<!DOCTYPE html><title>Just a moment...</title>",  # or as a page
    b"<svg xmlns='http://www.w3.org/2000/svg'/>",
    picture("TIFF"),
    picture(size=(5000, 5000)),
    picture()[:200],
    http.client.IncompleteRead(b""),
    TimeoutError(),
])
def test_a_refusal_shows_a_neutral_picture_and_is_not_worked_around(app, tmp_path, monkeypatch, outcome):
    calls = []

    def fetch(url, **kwargs):
        calls.append(url)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(thumbnails, "fetch", fetch)
    client = app.test_client()
    response = client.get(address("met", PROXIED["met"]))
    assert response.status_code == 200 and response.mimetype == "image/svg+xml"
    assert "Preview unavailable" in response.get_data(as_text=True)
    assert response.headers["Cache-Control"] == "no-store"  # asked again next time
    assert len(calls) == 1 and not list(tmp_path.glob("thumbnails/*"))
    french = client.get(address("met", PROXIED["met"]), headers={"Accept-Language": "fr"})
    assert "Aperçu indisponible" in french.get_data(as_text=True)


def test_the_cache_is_capped_and_the_oldest_leave(tmp_path, monkeypatch):
    monkeypatch.setattr(thumbnails, "fetch", lambda url, **kwargs: picture())
    monkeypatch.setattr(thumbnails, "CACHE_BYTES", 2 * len(picture()))
    cache = thumbnails.Thumbnails(tmp_path)
    for number in range(3):
        cache.get(f"https://images.metmuseum.org/{number}.jpg", hosts={"images.metmuseum.org"})
        for path in tmp_path.iterdir():
            if path.stat().st_mtime > 1000:  # the one just written: date it in order
                os.utime(path, (number, number))
    assert sorted(path.stat().st_mtime for path in tmp_path.iterdir()) == [1, 2]


def test_a_full_disk_still_shows_the_picture(tmp_path, monkeypatch):
    monkeypatch.setattr(thumbnails, "fetch", lambda url, **kwargs: picture())

    def full(path, data):
        raise OSError("No space left on device")

    monkeypatch.setattr(thumbnails, "private_write", full)
    assert thumbnails.Thumbnails(tmp_path).get(PROXIED["met"], hosts={"images.metmuseum.org"})[0] == picture()


def test_a_redirect_is_followed_only_as_often_as_expected(monkeypatch):
    class Moved:
        status = 302

        def getheader(self, name):
            return "https://images.metmuseum.org/next.jpg" if name == "Location" else None

    class Connection:
        def __init__(self, *args):
            pass

        def request(self, *args, **kwargs):
            sent.append(args)

        def getresponse(self):
            return Moved()

        def close(self):
            pass

    sent = []
    monkeypatch.setattr(network, "public_address", lambda *args: "203.0.113.1")
    monkeypatch.setattr(network, "PinnedHTTPS", Connection)
    for redirects in (0, 1):
        sent.clear()
        with pytest.raises(FetchError, match="too many redirects"):
            network.fetch("https://images.metmuseum.org/a.jpg", hosts={"images.metmuseum.org"}, redirects=redirects)
        assert len(sent) == redirects + 1
