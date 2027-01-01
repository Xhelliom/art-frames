"""Unsplash and the API keys of the household: no key, no request; a key never shown; the adapter. No network."""

import copy
import io
import logging
from urllib.parse import parse_qs, urlsplit

import pytest
from PIL import Image
from test_web import PASSWORD, auth, csrf

from art_frames import providers
from art_frames.providers import Criteria, keys, unsplash
from art_frames.providers.content import screen
from art_frames.search import Searcher
from art_frames.web import create_app

KEY = "AbCdEf0123456789-secret_KEY"
PHOTO = {
    "id": "Zq3xK9aBcDe",
    "width": 6000, "height": 4000,
    "description": None, "alt_description": "a mountain lake at sunrise",
    "created_at": "2024-03-01T10:00:00Z",
    "urls": {"raw": "https://images.unsplash.com/photo-1?ixid=abc&ixlib=rb-4.0.3",
             "small": "https://images.unsplash.com/photo-1?ixid=abc&w=400"},
    "links": {"html": "https://unsplash.com/photos/Zq3xK9aBcDe",
              "download_location": "https://api.unsplash.com/photos/Zq3xK9aBcDe/download?ixid=abc"},
    "user": {"name": "Ada Lovelace", "username": "ada", "links": {"html": "https://unsplash.com/@ada"}},
    "tags": [{"title": "lake"}, {"title": "mountain"}],
}


def photo(**changes):
    return {**copy.deepcopy(PHOTO), **changes}


@pytest.fixture
def keyed(tmp_path):
    keys.use(tmp_path / "keys")
    keys.set("unsplash", KEY)


@pytest.fixture
def api(monkeypatch):
    """Records each request of the adapter: (url, headers)."""
    calls, answers = [], {"search": {"results": [photo()], "total_pages": 3}, "photo": photo()}

    def get_json(url, *, hosts, headers=None):
        calls.append((url, headers or {}, hosts))
        assert urlsplit(url).hostname in hosts
        return answers["search"] if "/search/photos" in url else answers["photo"]

    def fetch(url, *, hosts, headers=None, **_):
        calls.append((url, headers or {}, hosts))
        assert urlsplit(url).hostname in hosts
        output = io.BytesIO()
        Image.new("RGB", (64, 36), "#345").save(output, "JPEG")
        return output.getvalue() if "images.unsplash.com" in url else b"{}"

    monkeypatch.setattr(unsplash, "get_json", get_json)
    monkeypatch.setattr(providers, "fetch", fetch)
    return calls, answers


def test_the_contract_says_which_provider_needs_a_key():
    assert unsplash.NEEDS_KEY and unsplash.KEY_URL.startswith("https://unsplash.com/")
    assert providers.needs_key("unsplash") and not providers.needs_key("met")
    assert providers.PROVIDERS["unsplash"] == "Unsplash"


def test_without_a_key_nothing_is_asked(tmp_path, api):
    calls, _ = api
    keys.use(tmp_path / "keys")
    assert not providers.usable("unsplash") and providers.usable("met")
    assert unsplash.search(Criteria("lake")) == ([], None)
    with pytest.raises(ValueError):
        unsplash.artwork(PHOTO["id"])
    results = Searcher().search(Criteria("lake"), ["unsplash"])
    assert results.items == [] and "unsplash" not in results.status
    assert calls == []


def test_the_key_goes_in_a_header_never_in_the_address(keyed, api):
    calls, _ = api
    unsplash.search(Criteria("lake"))
    url, headers, hosts = calls[0]
    assert headers == {"Authorization": f"Client-ID {KEY}"} and KEY not in url
    assert hosts == {"api.unsplash.com"}
    query = parse_qs(urlsplit(url).query)
    assert query["content_filter"] == ["high"] and query["query"] == ["lake"]


def test_a_candidate_follows_the_contract(keyed, api):
    items, following = unsplash.search(Criteria("lake"))
    assert following == 2
    (item,) = items
    assert item["source"] == "unsplash" and item["source_id"] == PHOTO["id"]
    assert item["work_type"] == "photograph" and item["license"] in providers.LICENSES
    assert item["artist"] == "Ada Lovelace" and item["title"] == "a mountain lake at sunrise"
    assert item["subjects"] == ["lake", "mountain"]
    assert (item["width"], item["height"]) == (6000, 4000)
    assert item["thumb"].startswith("https://images.unsplash.com/")
    assert urlsplit(item["source_url"]).path == "/photos/Zq3xK9aBcDe"
    assert urlsplit(item["credit_url"]).path == "/@ada"
    assert "public domain" not in item["rights"].lower() and "Unsplash" in item["rights"]
    assert screen(item, providers.STRICT) == ()


def test_only_images_of_3840_px_or_more_on_the_long_side_are_kept(keyed, api):
    _, answers = api
    answers["search"] = {"results": [photo(), photo(id="small", width=3839, height=2559),
                                     photo(id="edge-photo", width=3840, height=2560)], "total_pages": 1}
    items, following = unsplash.search(Criteria("lake"))
    assert [item["source_id"] for item in items] == [PHOTO["id"], "edge-photo"] and following is None
    answers["photo"] = photo(width=3000, height=2000)
    with pytest.raises(ValueError):
        unsplash.artwork(PHOTO["id"])


def test_a_photo_without_tags_is_a_doubt_and_is_left_out_of_a_search(keyed, api):
    _, answers = api
    answers["search"] = {"results": [photo(tags=[])], "total_pages": 1}
    (item,) = unsplash.search(Criteria("lake"))[0]
    assert "content" in screen(item, providers.STRICT)
    items = Searcher().search(Criteria("lake"), ["unsplash"]).items
    assert items == []


def test_tags_feed_the_content_filter(keyed, api):
    _, answers = api
    answers["search"] = {"results": [photo(tags=[{"title": "nude"}, {"title": "beach"}])], "total_pages": 1}
    (item,) = unsplash.search(Criteria("beach"))[0]
    assert "nudity" in screen(item, providers.STRICT)


def test_the_image_is_asked_at_the_size_to_import(keyed, api):
    item = unsplash.search(Criteria("lake"))[0][0]
    query = parse_qs(urlsplit(item["image"]).query)
    assert urlsplit(item["image"]).hostname == "images.unsplash.com" and query["ixid"] == ["abc"]
    assert query["w"] == ["3840"] and query["fm"] == ["jpg"]  # 6000×4000 asked at what covers 3840×2160


def test_import_tells_unsplash_and_keeps_the_credit(keyed, api, library):
    calls, _ = api
    art_id = providers.import_artwork(library, "unsplash", PHOTO["id"])
    downloads = [call for call in calls if "/download" in call[0]]
    assert len(downloads) == 1
    assert downloads[0][1] == {"Authorization": f"Client-ID {KEY}"}
    art = library.get(art_id)
    assert art["source"] == "unsplash" and art["artist"] == "Ada Lovelace"
    assert urlsplit(art["credit_url"]).path == "/@ada" and "/photos/" in art["source_url"]
    assert "public domain" not in art["rights"].lower()


def test_a_download_location_that_is_not_unsplash_is_never_called(keyed, api):
    calls, answers = api
    answers["photo"] = photo(links={"html": PHOTO["links"]["html"], "download_location": "https://evil.example/x"})
    with pytest.raises(ValueError):
        unsplash.artwork(PHOTO["id"])
    assert all("evil" not in call[0] for call in calls)


# The household page


def make(tmp_path):
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    return app, app.test_client()


def museums_card(client):
    return client.get("/household", headers=auth()).text


def test_without_a_key_the_provider_is_greyed_and_asks_for_one(tmp_path):
    _, client = make(tmp_path)
    page = museums_card(client)
    assert "Unsplash" in page and "Key needed" in page
    assert 'name="sources" value="unsplash" disabled' in page
    assert 'type="password" name="key_unsplash"' in page and "autocomplete" in page
    assert "Create a key" in page and keys_link(page)


def keys_link(page):
    return unsplash.KEY_URL in page


def test_a_saved_key_is_never_shown_again(tmp_path, caplog):
    app, client = make(tmp_path)
    caplog.set_level(logging.DEBUG)
    response = client.post("/household/museums", headers=auth(), follow_redirects=True, data={
        "csrf": csrf(client), "sources": ["met", "unsplash"], "key_unsplash": f"  {KEY} "})
    assert KEY not in response.text and "Key saved" in response.text and "Replace" in response.text
    assert 'name="sources" value="unsplash" disabled' not in response.text
    assert KEY not in museums_card(client) and keys.get("unsplash") == KEY
    assert "unsplash" in app.extensions["configs"].load().art.sources
    assert KEY not in caplog.text
    stored = (tmp_path / "data").rglob("*")
    assert all(KEY not in path.read_text(errors="ignore") or oct(path.stat().st_mode)[-3:] == "600"
               for path in stored if path.is_file())


def test_an_empty_field_keeps_the_saved_key_and_a_new_one_replaces_it(tmp_path):
    _, client = make(tmp_path)
    save = lambda value: client.post("/household/museums", headers=auth(), follow_redirects=True, data={  # noqa: E731
        "csrf": csrf(client), "sources": ["met"], "key_unsplash": value})
    save(KEY)
    save("")
    assert keys.get("unsplash") == KEY
    save("NewKey0123456789")
    assert keys.get("unsplash") == "NewKey0123456789"


def test_a_key_that_cannot_be_one_is_refused(tmp_path):
    _, client = make(tmp_path)
    response = client.post("/household/museums", headers=auth(), follow_redirects=True, data={
        "csrf": csrf(client), "sources": ["met"], "key_unsplash": "not a key!<script>"})
    assert not keys.has("unsplash") and "<script>" not in response.text
    assert "That API key is not valid" in response.text


def test_the_management_pages_may_show_unsplash_images(tmp_path):
    _, client = make(tmp_path)
    policy = client.get("/discover", headers=auth()).headers["Content-Security-Policy"]
    images = next(part for part in policy.split(";") if part.strip().startswith("img-src"))
    assert "https://images.unsplash.com" in images.split()


def test_the_credit_is_kept_with_the_work_and_says_unsplash_licence_in_french(tmp_path, api):
    app, client = make(tmp_path)
    keys.set("unsplash", KEY)
    art_id = providers.import_artwork(app.extensions["displays"].get("main").library, "unsplash", PHOTO["id"])
    french = {**auth(), "Accept-Language": "fr"}
    page = client.get(f"/artwork/{art_id}", headers=french).text
    assert art_id in page and "Photo de <a href=\"https://unsplash.com/@ada?" in page and "Licence Unsplash" in page
    assert "domaine public" not in page.lower()
    english = client.get(f"/artwork/{art_id}", headers=auth()).text
    assert "Photo by <a" in english and "Unsplash License" in english


def test_the_french_household_card_asks_for_the_key(tmp_path):
    _, client = make(tmp_path)
    page = client.get("/household", headers={**auth(), "Accept-Language": "fr"}).text
    assert "Clé nécessaire" in page and "Créer une clé" in page
