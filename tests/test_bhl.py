"""Biodiversity Heritage Library: the adapter follows the contract, and without a key nothing is asked. No network.

The records are made by hand (tests/fixtures/providers/bhl.json): the live API was never reached for want of a key.
"""

import copy
import io
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from PIL import Image
from test_web import PASSWORD, auth, csrf

from art_frames import providers
from art_frames.filters import SearchFilters
from art_frames.network import FetchError
from art_frames.providers import ContentFilter, Criteria, bhl, keys
from art_frames.providers.content import screen
from art_frames.search import Searcher
from art_frames.web import create_app

KEY = "0123abcd-4567-89ef-0123-456789abcdef"
DATA = json.loads((Path(__file__).parent / "fixtures/providers/bhl.json").read_text(encoding="utf-8"))


def page(page_id="5001", **changes):
    return {**copy.deepcopy(DATA["pages"][page_id]), **changes}


@pytest.fixture
def keyed(tmp_path):
    keys.use(tmp_path / "keys")
    keys.set("bhl", KEY)


@pytest.fixture
def api(monkeypatch):
    calls, answers = [], {"search": DATA["search"], "pages": {k: copy.deepcopy(v) for k, v in DATA["pages"].items()}}

    def get_json(url, *, hosts, headers=None):
        calls.append(url)
        assert urlsplit(url).hostname in hosts
        query = parse_qs(urlsplit(url).query)
        if query["op"] == ["PublicationSearch"]:
            return answers["search"]
        return {"Status": "ok", "Result": answers["pages"][query["pageid"][0]]}

    def fetch(url, *, hosts, headers=None, **_):
        assert urlsplit(url).hostname in hosts
        output = io.BytesIO()
        Image.new("RGB", (64, 36), "#345").save(output, "JPEG")
        return output.getvalue()

    monkeypatch.setattr(bhl, "get_json", get_json)
    monkeypatch.setattr(providers, "fetch", fetch)
    return calls, answers


def test_the_contract_says_bhl_needs_a_key_and_offers_illustrations():
    assert bhl.NEEDS_KEY and bhl.KEY_URL.startswith("https://www.biodiversitylibrary.org/")
    assert providers.needs_key("bhl") and "bhl" in providers.ADAPTERS and bhl.OFFERS == ("illustration",)
    assert "illustration" in providers.WORK_TYPES


def test_without_a_key_nothing_is_asked(tmp_path, api):
    calls, _ = api
    keys.use(tmp_path / "keys")
    assert not providers.usable("bhl")
    assert bhl.search(Criteria("heron")) == ([], None)
    with pytest.raises(ValueError):
        bhl.artwork(5001)
    results = Searcher().search(Criteria("heron"), ["bhl"])
    assert results.items == [] and "bhl" not in results.status
    assert calls == []


def test_a_plate_follows_the_contract(keyed, api):
    items, following = bhl.search(Criteria("heron"))
    assert [item["source_id"] for item in items] == ["5001"] and following is None  # text page and 3000 px left out
    (item,) = items
    assert item["source"] == "bhl" and item["work_type"] == "illustration" and item["license"] == "PD"
    assert item["artist"] == "Audubon, John James" and item["year"] == "1835"
    assert item["subjects"] == ["Ardea herodias", "The Birds of America"]
    assert urlsplit(item["image"]).path == "/pageimage/5001" and urlsplit(item["thumb"]).path == "/pagethumb/5001"
    assert (item["width"], item["height"]) == (5400, 3600)
    assert screen(item, providers.STRICT) == ()


def test_the_redirect_target_of_the_images_is_an_approved_host():
    assert bhl.HOSTS == {"www.biodiversitylibrary.org", "bhl-open-data.s3.us-east-2.amazonaws.com"}


def test_the_key_is_asked_only_of_bhl_itself(keyed, api):
    calls, _ = api
    bhl.search(Criteria("heron"))
    assert all(urlsplit(url).hostname == "www.biodiversitylibrary.org" for url in calls)
    assert parse_qs(urlsplit(calls[0]).query)["searchterm"] == ["heron"]


@pytest.mark.parametrize("changes", [
    {"PageTypes": [{"PageTypeName": "Text"}]},
    {"PageTypes": [{"PageTypeName": "Illustration"}, {"PageTypeName": "Text"}]},
    {"PageTypes": []},
    {"Width": 3839, "Height": 2559},
    {"Width": None, "Height": None},
    {"CopyrightStatus": "In copyright. Digitized with the permission of the rights holder"},
    {"CopyrightStatus": "", "LicenseUrl": "https://creativecommons.org/licenses/by-nc-sa/4.0/"},
    {"CopyrightStatus": ""},
    {"Names": [{"NameFound": "Colour bar"}]},
    {"OcrText": "Colour card and scale bar"},
    {"Title": "Ruler for calibration"},
    {"FullSizeImageUrl": "https://evil.example/pageimage/5001"},
    {"ThumbnailUrl": "https://www.biodiversitylibrary.org/elsewhere/5001"},
])
def test_what_is_doubtful_is_left_out(keyed, api, changes):
    _, answers = api
    answers["pages"]["5001"] = page(**changes)
    with pytest.raises(ValueError):
        bhl.artwork(5001)
    assert bhl.search(Criteria("heron"))[0] == []


def test_a_cc0_licence_is_accepted(keyed, api):
    _, answers = api
    answers["pages"]["5001"] = page(CopyrightStatus="", LicenseUrl="https://creativecommons.org/publicdomain/zero/1.0/")
    assert bhl.artwork(5001)["license"] == "CC0"


def test_a_plate_without_subjects_is_a_doubt(keyed, api):
    _, answers = api
    answers["pages"]["5001"] = page(Names=[], Title="")
    item = bhl.artwork(5001)
    assert item["subjects"] == [] and "content" in screen(item, providers.STRICT)


def test_other_types_and_eras_are_never_asked(keyed, api):
    calls, _ = api
    for criteria in (Criteria("heron", work_type="painting"), Criteria("heron", work_type="photograph", era="old")):
        assert bhl.search(criteria) == ([], None)
    assert calls == []


def test_an_illustration_search_asks_only_the_sources_that_offer_it(keyed, api, monkeypatch):
    calls, _ = api
    asked = []
    monkeypatch.setattr(providers.met, "search", lambda *args: asked.append(args) or ([], None))
    results = Searcher().search(Criteria("heron", work_type="illustration"), ["met", "bhl"])
    assert asked == [] and [item["source_id"] for item in results.items] == ["5001"] and calls


def test_illustration_is_a_type_of_the_filters_and_of_the_content_filter():
    filters = SearchFilters(types=("illustration",))
    assert filters.criteria()[0].work_type == "illustration"
    assert SearchFilters.from_dict(filters.to_dict()) == filters
    assert ContentFilter().illustration == frozenset({"nudity"}) == ContentFilter().painting
    assert filters.toggled("hide:illustration:violence").content.illustration == frozenset({"nudity", "violence"})
    assert filters.toggled("type:illustration").types == ()
    assert SearchFilters.from_args({"type": ["illustration"]} and _Args({"type": ["illustration"]}), ContentFilter()).types \
        == ("illustration",)
    with pytest.raises(ValueError):
        Criteria("heron", work_type="illustration", era="old")


class _Args(dict):
    def getlist(self, name):
        return self.get(name, [])


def test_import_keeps_the_source_and_the_rights(keyed, api, library):
    art = library.get(providers.import_artwork(library, "bhl", 5001))
    assert art["source"] == "bhl" and art["artist"] == "Audubon, John James"
    assert art["source_url"] == "https://www.biodiversitylibrary.org/page/5001" and "Public domain" in art["rights"]


def make(tmp_path):
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    return app, app.test_client()


def test_the_household_page_asks_for_the_key_and_has_illustration_filters(tmp_path):
    _, client = make(tmp_path)
    page_ = client.get("/household", headers={**auth(), "Accept-Language": "fr"}).text
    assert 'name="sources" value="bhl" disabled' in page_ and 'name="key_bhl"' in page_
    assert 'name="exclude_illustration"' in page_ and "Illustrations" in page_
    response = client.post("/household/museums", headers=auth(), follow_redirects=True, data={
        "csrf": csrf(client), "sources": ["met", "bhl"], "key_bhl": KEY})
    assert KEY not in response.text and keys.get("bhl") == KEY


def test_the_csp_allows_bhl_images_and_the_filters_speak_french(tmp_path):
    _, client = make(tmp_path)
    response = client.get("/discover", headers={**auth(), "Accept-Language": "fr"})
    images = next(part for part in response.headers["Content-Security-Policy"].split(";")
                  if part.strip().startswith("img-src"))
    assert {"https://www.biodiversitylibrary.org", "https://bhl-open-data.s3.us-east-2.amazonaws.com"} <= set(images.split())
    assert "Illustration" in response.text


def test_the_household_saves_the_illustration_filter(tmp_path):
    app, client = make(tmp_path)
    assert app.extensions["configs"].load().art.exclude_illustration == ["nudity"]
    response = client.post("/household/artwork", headers=auth(), follow_redirects=True, data={
        "csrf": csrf(client), "content_shown": "1", "exclude_illustration": ["violence"], "order": "shuffle",
        "change_at": "00:00"})
    assert response.status_code == 200
    assert app.extensions["configs"].load().art.exclude_illustration == ["violence"]


def test_the_household_settings_know_how_to_ask_for_its_key(monkeypatch):
    assert providers.needs_key("bhl") and all(getattr(providers.ADAPTERS["bhl"], name)
                                              for name in ("KEY_URL", "KEY_HELP", "KEY_KIND"))
    monkeypatch.setattr(bhl, "get_json", lambda url, **_: {"Status": "ok", "Result": []})
    assert providers.check_key("bhl", "a-key") == "valid"
    monkeypatch.setattr(bhl, "get_json", lambda url, **_: {"Status": "error"})
    assert providers.check_key("bhl", "a-key") == "unverified"

    def refuse(url, **_):
        raise FetchError("no", status=401)

    monkeypatch.setattr(bhl, "get_json", refuse)
    assert providers.check_key("bhl", "a-key") == "refused"


def test_the_household_page_shows_the_saved_illustration_and_print_filters_checked(tmp_path):
    """An unchecked box would be saved as "nothing left out" at the next save of the card."""
    _, client = make(tmp_path)
    page_ = client.get("/household", headers=auth()).text
    for kind in ("illustration", "print"):
        assert f'name="exclude_{kind}" value="nudity" checked' in page_
