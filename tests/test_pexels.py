"""Pexels: the adapter follows the contract, and without a key nothing is asked. No network."""

import copy
import io
from urllib.parse import parse_qs, urlsplit

import pytest
from PIL import Image
from test_web import PASSWORD, auth, csrf

from art_frames import providers
from art_frames.providers import Criteria, keys, pexels
from art_frames.providers.content import screen
from art_frames.search import Searcher
from art_frames.web import create_app

KEY = "PxKey0123456789abcdefghijklmnopqrstuvwxyz"
PHOTO = {
    "id": 1234567, "width": 6000, "height": 4000,
    "url": "https://www.pexels.com/photo/a-mountain-lake-1234567/",
    "photographer": "Ada Lovelace", "photographer_url": "https://www.pexels.com/@ada",
    "alt": "A mountain lake at sunrise",
    "src": {"original": "https://images.pexels.com/photos/1234567/pexels-photo-1234567.jpeg",
            "medium": "https://images.pexels.com/photos/1234567/pexels-photo-1234567.jpeg?auto=compress&h=350"},
}


def photo(**changes):
    return {**copy.deepcopy(PHOTO), **changes}


@pytest.fixture
def keyed(tmp_path):
    keys.use(tmp_path / "keys")
    keys.set("pexels", KEY)


@pytest.fixture
def api(monkeypatch):
    calls, answers = [], {"search": {"photos": [photo()], "total_results": 40, "next_page": "x"}, "photo": photo()}

    def get_json(url, *, hosts, headers=None):
        calls.append((url, headers or {}, hosts))
        assert urlsplit(url).hostname in hosts
        return answers["search"] if "/search" in url else answers["photo"]

    def fetch(url, *, hosts, headers=None, **_):
        calls.append((url, headers or {}, hosts))
        assert urlsplit(url).hostname in hosts
        output = io.BytesIO()
        Image.new("RGB", (64, 36), "#345").save(output, "JPEG")
        return output.getvalue()

    monkeypatch.setattr(pexels, "get_json", get_json)
    monkeypatch.setattr(providers, "fetch", fetch)
    return calls, answers


def test_the_contract_says_pexels_needs_a_key():
    assert pexels.NEEDS_KEY and pexels.KEY_URL.startswith("https://www.pexels.com/")
    assert providers.needs_key("pexels") and providers.PROVIDERS["pexels"] == "Pexels"


def test_without_a_key_nothing_is_asked(tmp_path, api):
    calls, _ = api
    keys.use(tmp_path / "keys")
    assert not providers.usable("pexels")
    assert pexels.search(Criteria("lake")) == ([], None)
    with pytest.raises(ValueError):
        pexels.artwork(PHOTO["id"])
    results = Searcher().search(Criteria("lake"), ["pexels"])
    assert results.items == [] and "pexels" not in results.status
    assert calls == []


def test_the_key_is_the_authorization_header_never_in_the_address(keyed, api):
    calls, _ = api
    pexels.search(Criteria("lake"))
    url, headers, hosts = calls[0]
    assert headers == {"Authorization": KEY} and KEY not in url
    assert hosts == {"api.pexels.com"} and parse_qs(urlsplit(url).query)["query"] == ["lake"]


def test_a_candidate_follows_the_contract(keyed, api):
    items, following = pexels.search(Criteria("lake"))
    assert following == 2
    (item,) = items
    assert item["source"] == "pexels" and item["source_id"] == "1234567"
    assert item["work_type"] == "photograph" and item["license"] in providers.LICENSES
    assert item["artist"] == "Ada Lovelace" and item["title"] == "A mountain lake at sunrise"
    assert item["rights"] == "Pexels License" and "public domain" not in item["rights"].lower()
    assert urlsplit(item["source_url"]).hostname == "www.pexels.com"
    assert urlsplit(item["credit_url"]).path == "/@ada"
    assert urlsplit(item["image"]).hostname == "images.pexels.com"
    assert item["thumb"].startswith("https://images.pexels.com/")
    assert screen(item, providers.STRICT) == ()


def test_only_3840_px_or_more_on_the_long_side_is_kept(keyed, api):
    _, answers = api
    answers["search"] = {"photos": [photo(), photo(id=2, width=3839, height=2559), photo(id=3, width=2560, height=3840)],
                         "total_results": 3}
    items, following = pexels.search(Criteria("lake"))
    assert [item["source_id"] for item in items] == ["1234567", "3"] and following is None
    answers["photo"] = photo(width=3000, height=2000)
    with pytest.raises(ValueError):
        pexels.artwork(1234567)


def test_a_photo_without_description_is_a_doubt_and_is_left_out(keyed, api):
    _, answers = api
    answers["search"] = {"photos": [photo(alt="")], "total_results": 1}
    (item,) = pexels.search(Criteria("lake"))[0]
    assert "content" in screen(item, providers.STRICT)
    assert Searcher().search(Criteria("lake"), ["pexels"]).items == []


def test_the_description_feeds_the_content_filter(keyed, api):
    _, answers = api
    answers["search"] = {"photos": [photo(alt="nude woman on a beach")], "total_results": 1}
    (item,) = pexels.search(Criteria("beach"))[0]
    assert "nudity" in screen(item, providers.STRICT)


def test_an_address_that_is_not_pexels_is_refused(keyed, api):
    _, answers = api
    answers["photo"] = photo(src={**PHOTO["src"], "original": "https://evil.example/x.jpg"})
    with pytest.raises(ValueError):
        pexels.artwork(1234567)


def test_import_keeps_the_credit(keyed, api, library):
    art_id = providers.import_artwork(library, "pexels", 1234567)
    art = library.get(art_id)
    assert art["source"] == "pexels" and art["artist"] == "Ada Lovelace"
    assert urlsplit(art["credit_url"]).path == "/@ada" and "Pexels" in art["rights"]


def make(tmp_path):
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    return app, app.test_client()


def test_the_household_page_asks_for_the_key_and_keeps_it_secret(tmp_path):
    _, client = make(tmp_path)
    page = client.get("/household", headers=auth()).text
    assert 'name="sources" value="pexels" disabled' in page and 'name="key_pexels"' in page
    response = client.post("/household/museums", headers=auth(), follow_redirects=True, data={
        "csrf": csrf(client), "sources": ["met", "pexels"], "key_pexels": KEY})
    assert KEY not in response.text and keys.get("pexels") == KEY
    assert 'name="sources" value="pexels" disabled' not in response.text


def test_the_csp_allows_pexels_images_and_the_credit_is_translated(tmp_path, api):
    app, client = make(tmp_path)
    keys.set("pexels", KEY)
    policy = client.get("/discover", headers=auth()).headers["Content-Security-Policy"]
    images = next(part for part in policy.split(";") if part.strip().startswith("img-src"))
    assert "https://images.pexels.com" in images.split()
    providers.import_artwork(app.extensions["displays"].get("main").library, "pexels", 1234567)
    french = client.get("/gallery", headers={**auth(), "Accept-Language": "fr"}).text
    assert "Photo de <a href=\"https://www.pexels.com/@ada" in french and "Licence Pexels" in french
    english = client.get("/gallery", headers=auth()).text
    assert "Photo by <a" in english and "Pexels License" in english
