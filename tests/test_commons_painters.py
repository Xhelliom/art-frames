"""Painters whose permission Wikimedia verified (VRT), their paintings chosen one by one. Recorded API
responses, no network."""

import copy
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from art_frames import providers
from art_frames.providers import Criteria, commons
from art_frames.providers.content import screen
from art_frames.search import Searcher

RECORDED = Path(__file__).parent / "fixtures" / "providers" / "commons_painters.json"
VRT = "Items with VRTS permission confirmed"
AKINDINOV, WASER, OTDELNOV, MIRONOV = "135061538", "117473552", "49567890", "30518155"
REY, PARAMESWARAN, GUIDA = "79161336", "99231565", "64844640"
# The painter, their recorded painting, the words that find it and the licence of its credit.
PAINTINGS = [
    ("Alexey Akindinov", AKINDINOV, "Akindinov", "CC BY-SA 4.0"),
    ("Heini Waser", WASER, "Waser", "CC BY-SA 3.0"),
    ("Pavel Otdelnov", OTDELNOV, "Otdelnov", "CC BY-SA 4.0"),
    ("Andrey Mironov", MIRONOV, "Mironov", "CC BY-SA 4.0"),
    ("Pablo Rey", REY, "Pablo Rey", "CC BY-SA 4.0"),
    ("Rajasekharan Parameswaran", PARAMESWARAN, "Parameswaran", "CC BY-SA 4.0"),
    ("Giovanni Guida", GUIDA, "Guida", "CC BY 3.0"),
]


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    commons.clear_cache()
    monkeypatch.setattr(commons, "SPACING", 0)


def pages():
    return json.loads(RECORDED.read_text(encoding="utf-8"))["query"]["pages"]


def page(object_id):
    return copy.deepcopy(next(p for p in pages() if str(p["pageid"]) == object_id))


def changed(object_id, meta=None, **info):
    record = page(object_id)
    record["imageinfo"][0].update(info)
    for key, value in (meta or {}).items():
        record["imageinfo"][0]["extmetadata"][key] = {"value": value}
    return record


def categories(object_id):
    return page(object_id)["imageinfo"][0]["extmetadata"]["Categories"]["value"].split("|")


def with_category(object_id, name):
    return changed(object_id, {"Categories": "|".join([*categories(object_id), name])})


def without_vrt(object_id):
    return changed(object_id, {"Categories": "|".join(c for c in categories(object_id) if c != VRT)})


def serve(monkeypatch, records=None):
    """The searches find nothing; the pages asked by number are these."""
    calls = []
    records = records or pages()

    def get(url, *, hosts):
        assert hosts == commons.HOSTS and urlsplit(url).hostname == "commons.wikimedia.org"
        sent = {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}
        calls.append(sent)
        if "pageids" in sent:
            asked = sent["pageids"].split("|")
            assert len(asked) <= 50  # the API's limit
            return {"query": {"pages": [r for r in copy.deepcopy(records) if str(r["pageid"]) in asked]}}
        return {"batchcomplete": True}

    monkeypatch.setattr(commons, "get_json", get)
    return calls


def every_result(criteria):
    items, cursor = commons.search(criteria)
    while cursor:
        more, cursor = commons.search(criteria, cursor)
        items += more
    return items


def refused(monkeypatch, record):
    """Neither shown by a search nor accepted by an import."""
    commons.clear_cache()
    serve(monkeypatch, [record])
    name = next(name for name, object_id, *_ in PAINTINGS if object_id == str(record["pageid"]))
    assert every_result(Criteria(name)) == []
    with pytest.raises(ValueError):
        commons.artwork(record["pageid"])


@pytest.mark.parametrize(("name", "object_id", "query", "licence"), PAINTINGS)
def test_each_painters_painting_is_found_and_credited(monkeypatch, name, object_id, query, licence):
    serve(monkeypatch)
    for criteria in (Criteria(query), Criteria(query, work_type="painting", uhd=True), Criteria(query, artist=True)):
        item = next(item for item in every_result(criteria) if item["source_id"] == object_id)
        assert item["artist"] == name and item["work_type"] == "painting"
        assert item["rights"] == f"{name} · {licence} · Wikimedia Commons"
        assert item["license"] == licence.replace("CC ", "CC-").replace(" ", "-")
        assert item["width"] >= 3840 and item["width"] > item["height"]
        assert screen(item, providers.STRICT) == ()


def test_the_whole_search_keeps_them(monkeypatch):
    serve(monkeypatch)
    results = Searcher({"commons": commons}).search(Criteria("Akindinov", uhd=True), ["commons"])
    assert [item["source_id"] for item in results.items] == [AKINDINOV]


@pytest.mark.parametrize(
    "criteria",
    [
        Criteria("Akindinov", work_type="photograph"),
        Criteria("Akindinov", work_type="print"),
        Criteria("Akindinov", work_type="illustration"),
        Criteria("Akindinov", orientation="portrait"),
    ],
)
def test_they_are_not_shown_as_what_they_are_not(monkeypatch, criteria):
    serve(monkeypatch)
    assert commons.search(criteria)[0] == []


def test_an_artist_search_keeps_only_the_artist_asked(monkeypatch):
    serve(monkeypatch)
    assert commons.search(Criteria("waterfall"))[0]
    assert commons.search(Criteria("waterfall", artist=True))[0] == []


@pytest.mark.parametrize(("name", "object_id", "query", "licence"), PAINTINGS)
def test_a_photo_published_by_someone_else_without_permission_is_left_out(
    monkeypatch, name, object_id, query, licence
):
    record = without_vrt(object_id)
    record["imageinfo"][0]["user"] = "A visitor"
    refused(monkeypatch, record)


def test_a_file_outside_the_list_stays_refused_even_with_a_permission(monkeypatch):
    record = page(AKINDINOV)
    record["pageid"] = 1
    serve(monkeypatch, [record])
    assert commons.search(Criteria("Akindinov"))[0] == []
    with pytest.raises(ValueError):
        commons.artwork(1)


@pytest.mark.parametrize(
    "record",
    [
        lambda: changed(MIRONOV, {"Artist": "Thomas Taylor Hammond"}),
        lambda: changed(MIRONOV, width=3839),
        lambda: changed(MIRONOV, height=2159),
        lambda: changed(MIRONOV, width=3840, height=4000),
        lambda: changed(MIRONOV, {"Restrictions": "personality"}),
        lambda: changed(MIRONOV, {"License": "cc-by-nc-sa-4.0", "LicenseShortName": "CC BY-NC-SA 4.0"}),
        lambda: changed(MIRONOV, {"LicenseShortName": "CC BY 4.0"}),
        lambda: changed(GUIDA, {"License": "cc-by-sa-3.0", "LicenseShortName": "CC BY-SA 3.0"}),
        lambda: with_category(MIRONOV, "License review needed"),
        lambda: with_category(MIRONOV, "Deletion requests"),
        lambda: with_category(MIRONOV, "CC-BY-SA-3.0"),
        lambda: with_category(GUIDA, "GFDL"),  # a second licence is expected of share-alike files only
    ],
)
def test_when_in_doubt_a_file_is_left_out(monkeypatch, record):
    refused(monkeypatch, record())


def test_the_list():
    listed = {artist["name"]: artist for artist in commons.ARTISTS}
    assert set(listed) == {"Fons Heijnsbroek", "David Revoy", *(name for name, *_ in PAINTINGS)}
    for name, object_id, *_ in PAINTINGS:
        assert listed[name]["vrt"] and int(object_id) in listed[name]["pages"]
    assert listed["Giovanni Guida"]["licences"] == ["cc-by-3.0"]
    assert not any("by-sa" in code for name in ("Fons Heijnsbroek", "David Revoy") for code in listed[name]["licences"])
    assert {name: len(listed[name]["pages"]) for name, *_ in PAINTINGS} == {
        "Alexey Akindinov": 14, "Heini Waser": 21, "Pavel Otdelnov": 18, "Andrey Mironov": 22, "Pablo Rey": 5,
        "Rajasekharan Parameswaran": 41, "Giovanni Guida": 8,
    }
    chosen = [number for artist in commons.ARTISTS for number in artist.get("pages", ())]
    assert len(chosen) == len(set(chosen))


def test_every_chosen_file_is_asked_for_by_calls_of_fifty(monkeypatch):
    calls = serve(monkeypatch)
    commons.search(Criteria("Waser"))
    asked = [number for call in calls if "pageids" in call for number in call["pageids"].split("|")]
    assert asked == [str(number) for artist in commons.ARTISTS for number in artist.get("pages", ())]


def test_import(monkeypatch, library, image_bytes):
    serve(monkeypatch)
    monkeypatch.setattr(providers, "fetch", lambda url, *, hosts: image_bytes)
    item = library.get(providers.import_artwork(library, "commons", AKINDINOV))
    assert item["artist"] == "Alexey Akindinov"
    assert item["rights"] == "Alexey Akindinov · CC BY-SA 4.0 · Wikimedia Commons"
