"""David Revoy's illustrations, chosen one by one among his Commons copies. Recorded API responses, no network."""

import copy
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from art_frames import providers
from art_frames.providers import Criteria, commons
from art_frames.providers.content import screen
from art_frames.search import Searcher

RECORDED = Path(__file__).parent / "fixtures" / "providers" / "commons_revoy.json"
ARTIST = "David Revoy"
MARKET, RABBIT, SPRING = "152655316", "152655303", "152655344"
FRAMASOFT, SKETCH, SHARE_ALIKE, MAP_SHARE_ALIKE = "152653618", "152659727", "152664964", "132390463"
LEFT_OUT = [FRAMASOFT, SKETCH, SHARE_ALIKE, MAP_SHARE_ALIKE]
CHOSEN = {
    "152655424", "69541904", "152655355", "152655352", "152655351", "152655347", "152655344", "152655333",
    "152655329", "152655323", "152655318", "152655316", "152655304", "152655303", "152655305",
}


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
    assert commons.search(Criteria("revoy"))[0] == []
    with pytest.raises(ValueError):
        commons.artwork(record["pageid"])


@pytest.mark.parametrize("query", ["Revoy", "David Revoy", "pepper carrot", "illustration"])
@pytest.mark.parametrize("work_type", [None, "illustration"])
def test_the_chosen_4k_landscapes_are_found(monkeypatch, query, work_type):
    serve(monkeypatch)
    items = every_result(Criteria(query, work_type=work_type, uhd=True, orientation="landscape"))
    assert sorted(item["source_id"] for item in items) == sorted(CHOSEN)
    assert all(item["width"] >= 3840 and item["height"] >= 2160 and item["width"] > item["height"] for item in items)
    assert {item["work_type"] for item in items} == {"illustration"}


def test_a_page_of_results_is_no_longer_than_the_others(monkeypatch):
    serve(monkeypatch)
    first, cursor = commons.search(Criteria("revoy"))
    second, end = commons.search(Criteria("revoy"), cursor)
    assert (len(first), len(second), cursor, end) == (commons.LIMIT, len(CHOSEN) - commons.LIMIT, 2, None)


def test_the_words_searched_choose_among_them(monkeypatch):
    serve(monkeypatch)
    assert [item["source_id"] for item in commons.search(Criteria("rabbit"))[0]] == [RABBIT]
    assert commons.search(Criteria("monet"))[0] == []
    assert commons.search(Criteria("revoy", artist=True))[0]


def test_the_list_is_read_once_for_every_search(monkeypatch):
    calls = serve(monkeypatch)
    commons.search(Criteria("rabbit"))
    commons.search(Criteria("market"))
    asked = [number for call in calls if "pageids" in call for number in call["pageids"].split("|")]
    assert len(asked) == len(set(asked)) and CHOSEN <= set(asked)


@pytest.mark.parametrize(
    "criteria",
    [
        Criteria("revoy", work_type="painting"),
        Criteria("revoy", work_type="photograph"),
        Criteria("revoy", work_type="print"),
        Criteria("revoy", orientation="portrait"),
    ],
)
def test_they_are_only_illustrations_in_landscape(monkeypatch, criteria):
    calls = serve(monkeypatch)
    assert commons.search(criteria)[0] == []
    asked = {number for call in calls if "pageids" in call for number in call["pageids"].split("|")}
    assert not asked & CHOSEN  # their files are not even read


def test_the_credit_names_david_revoy_and_cc_by_4(monkeypatch):
    serve(monkeypatch)
    for item in every_result(Criteria("revoy")):
        assert item["artist"] == ARTIST and item["license"] == "CC-BY-4.0"
        assert item["rights"] == f"{ARTIST} · CC BY 4.0 · Wikimedia Commons"


def test_they_pass_the_content_filter(monkeypatch):
    serve(monkeypatch)
    assert all(screen(item, providers.STRICT) == () for item in every_result(Criteria("revoy")))


def test_commons_says_it_has_illustrations(monkeypatch):
    serve(monkeypatch)
    assert "illustration" in commons.OFFERS
    results = Searcher({"commons": commons}).search(Criteria("rabbit", work_type="illustration"), ["commons"])
    assert [item["source_id"] for item in results.items] == [RABBIT]


@pytest.mark.parametrize("object_id", LEFT_OUT)
def test_commissions_sketches_and_share_alike_stay_out(monkeypatch, object_id):
    refused(monkeypatch, page(object_id))


def test_the_list_holds_only_the_chosen_files():
    revoy = next(artist for artist in commons.ARTISTS if artist["name"] == ARTIST)
    assert {str(number) for number in revoy["pages"]} == CHOSEN
    assert revoy["licences"] == ["cc-by-4.0"]


@pytest.mark.parametrize(
    "record",
    [
        lambda: changed(MARKET, {"License": "cc-by-sa-4.0", "LicenseShortName": "CC BY-SA 4.0"}),
        lambda: changed(MARKET, {"Categories": "Pepper&Carrot|CC-BY-SA-4.0"}),
        lambda: changed(MARKET, {"Categories": "Pepper&Carrot|License review needed"}),
        lambda: changed(MARKET, {"Artist": "A fan"}),
        lambda: changed(MARKET, {"Credit": "Own work"}),
        lambda: changed(MARKET, {"Credit": "https://example.org/?from=https://www.peppercarrot.com/"}),
        lambda: changed(MARKET, width=3839),
        lambda: changed(MARKET, width=3840, height=4000),
    ],
)
def test_a_chosen_file_that_changed_is_left_out(monkeypatch, record):
    refused(monkeypatch, record())


@pytest.mark.parametrize("object_id", [MARKET, SPRING])
def test_import(monkeypatch, library, image_bytes, object_id):
    """SPRING is a panorama: its original is downloaded."""
    serve(monkeypatch)
    monkeypatch.setattr(providers, "fetch", lambda url, *, hosts: image_bytes)
    item = library.get(providers.import_artwork(library, "commons", object_id))
    assert item["artist"] == ARTIST and item["rights"] == f"{ARTIST} · CC BY 4.0 · Wikimedia Commons"
