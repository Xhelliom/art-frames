"""Europeana: with the household's key only, HTTPS public-domain images only. Recorded responses, no network."""

import base64
import copy
import io
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from PIL import Image

from art_frames import providers
from art_frames.network import FetchError
from art_frames.providers import Criteria, europeana, keys
from art_frames.providers.base import STRICT
from art_frames.providers.content import screen
from art_frames.search import Searcher
from art_frames.web import create_app

RECORDED = json.loads((Path(__file__).parent / "fixtures" / "providers" / "europeana.json").read_text())
KEY = "EuKey0123456789"
PASSWORD = "correct horse battery"
AUTH = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}
PAINTING = "2021672:resource_document_mauritshuis_672"  # 6000 × 4259, a painting with an English description
NO_SUBJECT = "2020903:KMS3227"  # 4465 × 3341, a painting without subject nor description
PHOTO = "776:_nh39fc8"  # a photograph of 4081 × 2868
SMALL = "90402:SK_A_95"  # 2500 px
NOT_HTTPS = "07101:K_6427"  # its image is on http://
MAP = "2059209:7423_11154483855_997f9735a4_o_jpg"  # "scanned image": not a type we know
CC0 = "401:item_4764YCLB5AXEPWMUSNDOE35LWGDZMELZ"
PDM = "http://creativecommons.org/publicdomain/mark/1.0/"
BY = "http://creativecommons.org/licenses/by/4.0/"
IMAGE = "https://www.mauritshuis.nl/media/x3pbwgdf/0672_repro.jpg"


def path(object_id):
    return "/" + object_id.replace(":", "/", 1)


def record(object_id=PAINTING):
    return copy.deepcopy(RECORDED["records"][path(object_id)])


def web_resource(data, **changes):
    image = data["aggregations"][0]["edmIsShownBy"]
    resource = next(w for w in data["aggregations"][0]["webResources"] if w["about"] == image)
    resource.update(changes)
    return data


@pytest.fixture
def keyed(tmp_path):
    keys.use(tmp_path / "keys")
    keys.set("europeana", KEY)


@pytest.fixture
def api(monkeypatch):
    calls = []
    answers = {"search": {"success": True, "items": copy.deepcopy(RECORDED["search"]), "totalResults": 7},
               "records": copy.deepcopy(RECORDED["records"])}

    def get_json(url, *, hosts, headers=None):
        calls.append((url, headers or {}))
        assert urlsplit(url).hostname in hosts
        parts = urlsplit(url)
        if parts.path.endswith("search.json"):
            return answers["search"]
        return {"success": True, "object": answers["records"][parts.path.removeprefix("/record/v2").removesuffix(".json")]}

    def fetch(url, *, hosts, **_):
        calls.append((url, {}))
        assert urlsplit(url).scheme == "https" and urlsplit(url).hostname in hosts
        output = io.BytesIO()
        Image.new("RGB", (64, 36), "#345").save(output, "JPEG")
        return output.getvalue()

    monkeypatch.setattr(europeana, "get_json", get_json)
    monkeypatch.setattr(providers, "fetch", fetch)
    return calls, answers


def test_europeana_is_a_provider_that_needs_a_key(configs):
    assert providers.ADAPTERS["europeana"] is europeana and providers.PROVIDERS["europeana"] == "Europeana"
    assert providers.needs_key("europeana") and europeana.KEY_URL.startswith("https://")
    assert type(configs.load().art)(sources=["europeana"]).sources == ["europeana"]
    assert "europeana" not in configs.load().art.sources


def test_without_a_key_nothing_is_asked(tmp_path, api):
    calls, _ = api
    keys.use(tmp_path / "keys")
    assert not providers.usable("europeana")
    assert europeana.search(Criteria("landscape")) == ([], None)
    with pytest.raises(ValueError):
        europeana.artwork(PAINTING)
    results = Searcher().search(Criteria("landscape"), ["europeana"])
    assert results.items == [] and "europeana" not in results.status
    assert calls == []


def test_search_sends_the_filters_and_the_key_in_a_header_only(keyed, api):
    calls, _ = api
    europeana.search(Criteria("lake: (winter) OR", work_type="painting"))
    url, headers = calls[0]
    query = parse_qs(urlsplit(url).query)
    assert query["reusability"] == ["open"] and query["media"] == ["true"]
    assert {"TYPE:IMAGE", "IMAGE_ASPECTRATIO:landscape", "what:painting"} <= set(query["qf"])
    assert any(value.startswith("RIGHTS:") and PDM in value and BY not in value for value in query["qf"])
    assert query["query"] == ["lake winter or"]
    assert all(KEY not in url and headers == {"X-Api-Key": KEY} for url, headers in calls)


def test_a_portrait_search_asks_nothing(keyed, api):
    calls, _ = api
    assert europeana.search(Criteria("lake", orientation="portrait")) == ([], None) and calls == []


def test_candidate_follows_the_contract(keyed, api):
    item = europeana.artwork(PAINTING)
    assert item["source"] == "europeana" and item["source_id"] == PAINTING
    assert item["work_type"] == "painting" and item["era"] is None
    assert item["title"] == "Summer Landscape" and item["artist"] == "Christoffel van den Berghe"
    assert item["license"] == "PD" and "Mauritshuis" in item["rights"] and "Europeana" in item["rights"]
    assert item["image"] == IMAGE and (item["width"], item["height"]) == (6000, 4259)
    assert item["source_url"] == f"https://www.europeana.eu/item{path(PAINTING)}"
    thumb = urlsplit(item["thumb"])
    assert thumb.hostname == "api.europeana.eu" and parse_qs(thumb.query)["uri"] == [IMAGE]
    assert any("summertime" in text for text in item["subjects"])
    assert not any("zomer" in text.lower() for text in item["subjects"])  # Dutch: the filter cannot read it
    assert screen(item, STRICT) == ()


def test_a_photograph_and_a_cc0_work(keyed, api):
    _, answers = api
    with pytest.raises(ValueError):  # 3550 px as recorded: under 4K
        europeana.artwork(CC0)
    web_resource(answers["records"][path(CC0)], ebucoreWidth=4000, ebucoreHeight=2840)
    assert europeana.artwork(PHOTO)["work_type"] == "photograph" and europeana.artwork(PHOTO)["license"] == "PD"
    item = europeana.artwork(CC0)
    assert item["license"] == "CC0" and item["work_type"] is None  # its type is only said in Estonian
    assert "type" in screen(item, STRICT)


def test_search_brings_only_https_public_domain_images_of_known_size(keyed, api):
    calls, _ = api
    items, following = europeana.search(Criteria("landscape"))
    assert following is None
    assert [item["source_id"] for item in items] == [PAINTING, NO_SUBJECT, PHOTO, MAP]
    assert all(item["image"].startswith("https://") and item["license"] in {"PD", "CC0"} for item in items)
    assert not any(path(NOT_HTTPS) in url for url, _ in calls)  # not even its record is asked


@pytest.mark.parametrize("image", [
    "http://www.mauritshuis.nl/media/x.jpg", "https://evil.example/x.jpg", "https://user@www.mauritshuis.nl/x.jpg",
    "https://www.mauritshuis.nl:8443/x.jpg", ""])
def test_another_address_is_refused(keyed, api, image):
    _, answers = api
    aggregation = answers["records"][path(PAINTING)]["aggregations"][0]
    aggregation["edmIsShownBy"] = image
    aggregation["webResources"].append({"about": image, "ebucoreHasMimeType": "image/jpeg",
                                        "ebucoreWidth": 6000, "ebucoreHeight": 4000})
    with pytest.raises(ValueError):
        europeana.artwork(PAINTING)


@pytest.mark.parametrize("change", [
    lambda data: data["aggregations"][0].update(edmRights={"def": [BY]}),
    lambda data: data["aggregations"][0].pop("edmRights"),
    lambda data: data["europeanaAggregation"].update(edmRights={"def": [BY]}),
    lambda data: web_resource(data, webResourceEdmRights={"def": [BY]}),
    lambda data: data["aggregations"][0].update(edmRights={"def": [PDM, BY]}),
    lambda data: web_resource(data, ebucoreWidth=None),
    lambda data: web_resource(data, ebucoreWidth=3839, ebucoreHeight=2000),
    lambda data: web_resource(data, ebucoreWidth=4000, ebucoreHeight=5000),
    lambda data: web_resource(data, ebucoreWidth=9000, ebucoreHeight=6000),
    lambda data: web_resource(data, ebucoreFileByteSize=26_000_000),
    lambda data: web_resource(data, ebucoreHasMimeType="image/tiff"),
    lambda data: data["aggregations"][0].update(webResources=[]),
    lambda data: data.update(type="TEXT"),
    lambda data: data.pop("proxies"),
])
def test_a_doubtful_or_unusable_record_is_refused(keyed, api, change):
    _, answers = api
    change(answers["records"][path(PAINTING)])
    with pytest.raises(ValueError):
        europeana.artwork(PAINTING)


def test_two_types_are_a_doubt(keyed, api):
    _, answers = api
    answers["records"][path(PAINTING)]["proxies"][0]["dcType"] = {"en": ["photograph"]}
    assert europeana.artwork(PAINTING)["work_type"] is None


def test_uncertain_works_are_hidden_from_search_and_automatic_import(keyed, api, library):
    calls, _ = api
    results = Searcher().search(Criteria("landscape"), ["europeana"])
    assert [item["source_id"] for item in results.items] == [PAINTING, PHOTO]
    web_resource(api[1]["records"][path(CC0)], ebucoreWidth=4000, ebucoreHeight=2840)
    for doubtful in (NO_SUBJECT, MAP, CC0):
        with pytest.raises(providers.Filtered):
            providers.import_discovery(library, "europeana", doubtful)
    assert not any(urlsplit(url).hostname != "api.europeana.eu" for url, _ in calls)  # no image was downloaded
    assert library.get(providers.import_discovery(library, "europeana", PAINTING))["source"] == "europeana"


def test_the_cursor_goes_on_after_the_last_work_looked_at(keyed, api):
    calls, answers = api
    hit = RECORDED["search"][0]
    answers["search"] = {"success": True, "items": [hit] * 20, "totalResults": 30}
    items, following = europeana.search(Criteria("landscape"))
    assert len(items) == 12 and following == 13
    europeana.search(Criteria("landscape"), following)
    searches = [parse_qs(urlsplit(url).query) for url, _ in calls if "search.json" in url]
    assert [query["start"] for query in searches] == [["1"], ["13"]]
    answers["search"] = {"success": True, "items": [hit] * 5, "totalResults": 5000}
    assert europeana.search(Criteria("landscape"), 996)[1] is None  # the API stops at 1000


@pytest.mark.parametrize("object_id", ["", "1", "a:b", "1:../x", "1:a/b", "1:a?wskey=x"])
def test_an_invalid_id_asks_nothing(keyed, api, object_id):
    calls, _ = api
    with pytest.raises(ValueError):
        europeana.artwork(object_id)
    assert calls == []


def test_check_key(monkeypatch):
    def get_json(url, *, hosts, headers=None):
        assert headers == {"X-Api-Key": KEY} and KEY not in url
        raise FetchError("Source returned HTTP 401", status=401)

    monkeypatch.setattr(europeana, "get_json", get_json)
    assert providers.check_key("europeana", KEY) == "refused"


def test_the_household_page_keeps_the_key_secret_and_the_csp_names_no_europeana_host(tmp_path):
    client = create_app(tmp_path / "data", password=PASSWORD, testing=True).test_client()
    page = client.get("/household", headers=AUTH).text
    assert 'name="sources" value="europeana" disabled' in page and 'type="password" name="key_europeana"' in page
    with client.session_transaction() as session:
        token = session["csrf"]
    response = client.post("/household/museums", headers=AUTH, follow_redirects=True, data={
        "csrf": token, "sources": ["met"], "key_europeana": KEY})
    assert KEY not in response.text and keys.get("europeana") == KEY
    assert 'name="sources" value="europeana" disabled' not in response.text
    policy = response.headers["Content-Security-Policy"]
    images = next(part for part in policy.split(";") if part.strip().startswith("img-src"))
    assert "https://api.europeana.eu" not in images.split()
