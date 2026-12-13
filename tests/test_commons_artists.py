"""Painters who free their own work on Wikimedia Commons, listed by name. Recorded API responses, no network."""

import copy
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from art_frames import providers
from art_frames.providers import Criteria, commons
from art_frames.providers.content import screen
from art_frames.search import Searcher

RECORDED = Path(__file__).parent / "fixtures" / "providers" / "commons_artist.json"
CC0, CC_BY, CC_BY_SA, PORTRAIT = "171272650", "124440778", "138260195", "157924284"
OTHER_UPLOADER, BENFO, LETTER, FRIEND = "97491279", "197879767", "195047200", "174824864"
ARTIST = "Fons Heijnsbroek"


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    commons.clear_cache()
    monkeypatch.setattr(commons, "SPACING", 0)


def pages():
    return json.loads(RECORDED.read_text())["query"]["pages"]


def page(object_id):
    return copy.deepcopy(next(p for p in pages() if str(p["pageid"]) == object_id))


def changed(object_id, meta=None, **info):
    record = page(object_id)
    record["imageinfo"][0].update(info)
    for key, value in (meta or {}).items():
        record["imageinfo"][0]["extmetadata"][key] = {"value": value}
    return record


def with_category(object_id, name):
    known = page(object_id)["imageinfo"][0]["extmetadata"]["Categories"]["value"]
    return changed(object_id, {"Categories": f"{known}|{name}"})


def serve(monkeypatch, *records):
    """The general search finds nothing; the listed painter's category holds these pages."""
    calls = []
    records = list(records) or pages()

    def get(url, *, hosts):
        assert hosts == commons.HOSTS and urlsplit(url).hostname == "commons.wikimedia.org"
        sent = {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}
        calls.append(sent)
        if "pageids" in sent:
            return {"query": {"pages": [r for r in copy.deepcopy(records) if str(r["pageid"]) == sent["pageids"]]}}
        if "deepcategory:" in sent["gsrsearch"]:
            return {"query": {"pages": copy.deepcopy(records)}}
        return {"batchcomplete": True}

    monkeypatch.setattr(commons, "get_json", get)
    return calls


def shown(monkeypatch, record):
    commons.clear_cache()
    serve(monkeypatch, record)
    return commons.search(Criteria("abstract"))[0]


def refused(monkeypatch, record):
    """Neither shown by a search nor accepted by an import."""
    assert shown(monkeypatch, record) == []
    with pytest.raises(ValueError):
        commons.artwork(record["pageid"])


@pytest.mark.parametrize("query", ["abstract", "Heijnsbroek"])
def test_a_search_finds_the_listed_painters_4k_landscapes(monkeypatch, query):
    calls = serve(monkeypatch)
    items = commons.search(Criteria(query))[0]
    assert {item["source_id"] for item in items} == {CC0, CC_BY}
    assert all(item["width"] >= 3840 and item["width"] > item["height"] for item in items)
    asked = [call["gsrsearch"] for call in calls if "gsrsearch" in call]
    listed = next(text for text in asked if "deepcategory:" in text)
    assert 'deepcategory:"Paintings by Fons Heijnsbroek"' in listed and listed.endswith(f" {query}")
    assert {"filew:>3839", "fileh:>2159"} <= set(listed.split())
    assert "user" in calls[0]["iiprop"].split("|")


def test_an_artist_search_finds_the_painter(monkeypatch):
    serve(monkeypatch)
    assert commons.search(Criteria("heijnsbroek", artist=True))[0]


@pytest.mark.parametrize(
    "criteria",
    [Criteria("abstract", work_type="print"), Criteria("abstract", orientation="portrait")],
)
def test_the_painters_are_not_asked_for_what_they_do_not_have(monkeypatch, criteria):
    calls = serve(monkeypatch)
    commons.search(criteria)
    assert not any("deepcategory:" in call["gsrsearch"] for call in calls)


def test_cc0_and_cc_by_credits(monkeypatch):
    serve(monkeypatch)
    items = {item["source_id"]: item for item in commons.search(Criteria("abstract"))[0]}
    assert items[CC0]["license"] == "CC0" and items[CC0]["rights"] == "CC0 · Wikimedia Commons"
    assert items[CC_BY]["license"] == "CC-BY-2.0"
    assert items[CC_BY]["rights"] == f"{ARTIST} · CC BY 2.0 · Wikimedia Commons"
    assert {item["artist"] for item in items.values()} == {ARTIST}
    assert {item["license"] for item in items.values()} <= providers.LICENSES


def test_cc_by_4_is_admitted(monkeypatch):
    meta = {"License": "cc-by-4.0", "LicenseShortName": "CC BY 4.0"}
    assert shown(monkeypatch, changed(CC_BY, meta))[0]["rights"] == f"{ARTIST} · CC BY 4.0 · Wikimedia Commons"


@pytest.mark.parametrize(
    "record",
    [
        lambda: page(CC_BY_SA),
        lambda: with_category(CC0, "CC-BY-SA-4.0"),
        lambda: with_category(CC_BY, "GFDL"),
        lambda: changed(CC_BY, {"License": "cc-by-sa-2.0", "LicenseShortName": "CC BY-SA 2.0"}),
        lambda: changed(CC_BY, {"License": "cc-by-3.0", "LicenseShortName": "CC BY 3.0"}),
        lambda: changed(CC_BY, {"LicenseShortName": "CC BY-SA 2.0"}),
        lambda: changed(CC_BY, {"Restrictions": "personality"}),
    ],
)
def test_share_alike_and_doubtful_licences_stay_refused(monkeypatch, record):
    refused(monkeypatch, record())


@pytest.mark.parametrize("object_id", [PORTRAIT, OTHER_UPLOADER, BENFO, LETTER, FRIEND])
def test_portraits_other_uploaders_and_shared_works_are_left_out(monkeypatch, object_id):
    refused(monkeypatch, page(object_id))


@pytest.mark.parametrize(
    "record",
    [
        lambda: changed(CC0, user="Somebody"),
        lambda: changed(CC0, {"Artist": "Somebody else"}),
        lambda: changed(CC0, {"Artist": f"{ARTIST} &amp; Ben Vollers"}),
        lambda: changed(CC0, {"Categories": "Abstract paintings"}),
        lambda: changed(CC0, width=3839),
        lambda: changed(CC0, height=2159),
        lambda: changed(CC0, {"Credit": ""}),
        lambda: with_category(CC0, "Duo-Art"),
        lambda: with_category(CC0, "BenFo - Ben Vollers & Fons Heijnsbroek"),
        lambda: with_category(CC0, "Digital drawings"),
        lambda: with_category(CC0, "Damaged paintings"),
    ],
)
def test_when_in_doubt_a_listed_painters_file_is_left_out(monkeypatch, record):
    refused(monkeypatch, record())


def test_the_listed_painters_own_camera_is_not_a_doubt(monkeypatch):
    assert shown(monkeypatch, with_category(CC0, "Taken with Panasonic Lumix DMC-GF3"))


def test_the_fourteen_shared_works_are_listed():
    assert len(commons.ARTISTS[0]["excluded_pages"]) == 14
    assert "cc-by-sa" not in json.dumps(commons.ARTISTS[0])


def test_abstract_paintings_pass_the_content_filter(monkeypatch):
    serve(monkeypatch)
    for item in commons.search(Criteria("abstract"))[0]:
        assert "abstrait" in item["subjects"] and screen(item, providers.STRICT) == ()
    record = changed(CC0, {"Categories": "2003 paintings by Fons Heijnsbroek"})
    assert screen(shown(monkeypatch, record)[0], providers.STRICT) == ()


def test_sensitive_categories_still_reach_the_filter(monkeypatch):
    item = shown(monkeypatch, with_category(CC0, "Nude paintings"))[0]
    assert "nudity" in screen(item, providers.STRICT)


def test_the_whole_search_keeps_them(monkeypatch):
    serve(monkeypatch)
    results = Searcher({"commons": commons}).search(Criteria("abstract", uhd=True), ["commons"])
    assert {item["source_id"] for item in results.items} == {CC0, CC_BY}


def test_a_further_page_of_the_painter_gives_a_cursor(monkeypatch):
    def get(url, *, hosts):
        more = "deepcategory" in url
        return {"continue": {"gsroffset": 12, "continue": "gsroffset||"}} if more else {"batchcomplete": True}

    monkeypatch.setattr(commons, "get_json", get)
    assert commons.search(Criteria("abstract")) == ([], 2)


def test_import_downloads_the_painting_after_a_pause(monkeypatch, library, image_bytes):
    serve(monkeypatch)
    now, events = [100.0], []
    monkeypatch.setattr(commons, "SPACING", 2.0)
    monkeypatch.setattr(commons, "monotonic", lambda: now[0])

    def wait(seconds):
        events.append(seconds)
        now[0] += seconds

    def download(url, *, hosts):
        events.append("download")
        return image_bytes

    monkeypatch.setattr(commons, "sleep", wait)
    monkeypatch.setattr(providers, "fetch", download)
    item = library.get(providers.import_artwork(library, "commons", CC_BY))
    assert events == [2.0, "download"]
    assert item["rights"] == f"{ARTIST} · CC BY 2.0 · Wikimedia Commons" and item["artist"] == ARTIST
