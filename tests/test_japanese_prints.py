"""Japanese prints (estampes, ukiyo-e): the "print" type and the subject "Japan / ukiyo-e" reported by the Met, the Art
Institute of Chicago, Cleveland and Commons; the suggested search. Recorded responses, no network."""

import base64
import copy
import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from art_frames import providers
from art_frames.config import Art
from art_frames.providers import WORK_TYPES, ContentFilter, Criteria, artic, cleveland, commons, met
from art_frames.providers.base import JAPANESE_PRINT, STRICT
from art_frames.providers.content import screen
from art_frames.web import create_app

RECORDED = json.loads((Path(__file__).parent / "fixtures" / "providers" / "japanese_prints.json").read_text())
PASSWORD = "correct horse battery"
AUTH = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}
FRENCH = {**AUTH, "Accept-Language": "fr"}


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    commons.clear_cache()
    monkeypatch.setattr(commons, "SPACING", 0)


def recorded(key):
    return copy.deepcopy(RECORDED[key])


def set_met(monkeypatch, **changes):
    record = {**recorded("met"), **changes}
    monkeypatch.setattr(met, "get_json", lambda url, *, hosts: record)


def set_artic(monkeypatch, **changes):
    raw = recorded("artic")
    raw["data"].update(changes)
    monkeypatch.setattr(artic, "get_json", lambda url, *, hosts: raw)


def cleveland_row(**changes):
    return {**recorded("cleveland"), **changes}


# The type

def test_print_is_a_type_with_its_own_content_filter_and_setting():
    assert "print" in WORK_TYPES
    assert STRICT.excluded("print") == frozenset({"nudity"})
    assert ContentFilter(print=frozenset({"violence"})).excluded("print") == frozenset({"violence"})
    assert Criteria("ukiyo-e", work_type="print").work_type == "print"
    assert Art().exclude_print == ["nudity"]
    with pytest.raises(ValueError):
        Criteria("x", work_type="print", era="old")  # an era is for photographs only


@pytest.mark.parametrize("adapter", [met, artic, cleveland, commons])
def test_the_four_providers_offer_prints(adapter):
    assert "print" in adapter.OFFERS


# The Met

def test_the_met_reports_a_woodblock_print_as_a_japanese_print(monkeypatch):
    set_met(monkeypatch)
    item = met.artwork(36491)
    assert item["work_type"] == "print" and item["era"] is None
    assert item["subjects"][0] == JAPANESE_PRINT and "Waves" in item["subjects"]


def test_a_print_that_is_not_japanese_gets_no_japanese_subject(monkeypatch):
    set_met(monkeypatch, culture="France", objectName="Etching", medium="Etching")
    item = met.artwork(36491)
    assert item["work_type"] == "print" and JAPANESE_PRINT not in item["subjects"]
    set_met(monkeypatch, objectName="Ink painting", classification="Paintings", medium="Ink on silk")
    assert met.artwork(36491)["work_type"] == "painting"


def test_the_met_asks_for_prints_and_keeps_the_v1_1_search(monkeypatch):
    calls = []

    def get(url, *, hosts):
        calls.append(url)
        return {"objectIDs": [], "total": 0}

    monkeypatch.setattr(met, "get_json", get)
    met.search(Criteria("ukiyo-e", work_type="print"))
    assert "/v1.1/search?" in calls[0] and parse_qs(urlsplit(calls[0]).query)["medium"] == ["Prints"]


# Chicago

def test_chicago_reports_a_japanese_woodblock_print(monkeypatch):
    set_artic(monkeypatch)
    item = artic.artwork(24645)
    assert item["work_type"] == "print" and item["subjects"][0] == JAPANESE_PRINT and "waves" in item["subjects"]


@pytest.mark.parametrize("changes", [{"place_of_origin": "France"}, {"classification_titles": ["etching", "print"]}])
def test_chicago_does_not_call_other_prints_japanese(monkeypatch, changes):
    set_artic(monkeypatch, **changes)
    assert JAPANESE_PRINT not in artic.artwork(24645)["subjects"]


def test_chicago_filters_on_the_print_type(monkeypatch):
    calls = []
    monkeypatch.setattr(artic, "get_json", lambda url, *, hosts: calls.append(url) or {"data": [], "pagination": {}})
    artic.search(Criteria("hokusai", work_type="print"))
    assert '"artwork_type_id": 18' in parse_qs(urlsplit(calls[0]).query)["params"][0]


# Cleveland

def test_cleveland_deduces_the_japanese_subject_from_department_and_technique():
    item = cleveland._candidate(cleveland_row())
    assert item["work_type"] == "print" and item["subjects"] == [JAPANESE_PRINT]
    assert item["width"] == 3400  # the print JPEG: never 4K, as before


@pytest.mark.parametrize("changes", [
    {"department": "European Painting and Sculpture", "culture": ["France"]},
    {"technique": "etching"},
])
def test_cleveland_leaves_other_prints_without_subject(changes):
    assert cleveland._candidate(cleveland_row(**changes))["subjects"] == []


def test_cleveland_asks_for_the_print_type_and_the_fields_it_deduces_from(monkeypatch):
    calls = []
    monkeypatch.setattr(cleveland, "get_json", lambda url, *, hosts: calls.append(url) or {"data": [cleveland_row()], "info": {"total": 1}})
    items, _ = cleveland.search(Criteria("hiroshige", work_type="print"))
    sent = parse_qs(urlsplit(calls[0]).query)
    assert sent["type"] == ["Print"] and {"culture", "department", "technique"} <= set(sent["fields"][0].split(","))
    assert items[0]["subjects"] == [JAPANESE_PRINT]


# Commons

def commons_page(**meta):
    page = copy.deepcopy(recorded("commons")["query"]["pages"][0])
    for key, value in meta.items():
        page["imageinfo"][0]["extmetadata"][key] = {"value": value}
    return page


def test_commons_reports_a_ukiyo_e_file_as_a_print():
    item = commons._print(commons_page())
    assert item["work_type"] == "print" and item["subjects"][0] == JAPANESE_PRINT and "Ukiyo-e" in item["subjects"]
    assert item["license"] in providers.LICENSES and providers.covers_4k(item["width"], item["height"])
    assert item["image"].startswith("https://upload.wikimedia.org/") or item["image"].startswith("https://thumb.wikimedia.org/")


@pytest.mark.parametrize("meta", [
    {"Categories": "Paintings|PD-old"},  # not a ukiyo-e
    {"Categories": "Ukiyo-e|Metropolitan Museum of Art|PD-old"},  # copied from a museum searched at the source
    {"Categories": "Ukiyo-e|Damaged works|PD-old"},
    {"Credit": ""},
    {"License": "cc-by-4.0", "LicenseShortName": "CC BY 4.0", "Copyrighted": "True"},
])
def test_commons_refuses_a_doubtful_print(meta):
    with pytest.raises(ValueError):
        commons._print(commons_page(**meta))


def test_commons_searches_the_ukiyo_e_categories_in_4k_for_prints(monkeypatch):
    calls = []

    def get(url, *, hosts):
        calls.append({k: v[0] for k, v in parse_qs(urlsplit(url).query).items()})
        return recorded("commons")

    monkeypatch.setattr(commons, "get_json", get)
    items, _ = commons.search(Criteria("hiroshige", work_type="print"))
    search = calls[0]["gsrsearch"]
    assert 'incategory:"Ukiyo-e|Ukiyo-e prints"' in search and "filew:>3839" in search and "fileh:>2159" in search
    assert 'incategory:"CC-PD-Mark|CC-Zero"' in search and search.endswith(" hiroshige")
    assert [item["work_type"] for item in items] == ["print"]


def test_a_commons_print_classified_as_shunga_is_left_out_in_strict_mode():
    item = commons._print(commons_page(Categories="Ukiyo-e|Shunga|PD-old"))
    assert "nudity" in screen(item, STRICT)
    assert "nudity" in screen({**item, "subjects": [], "title": "Shunga"}, STRICT)


# Passing the content filter and the suggested search

def test_a_japanese_print_passes_the_content_filter_and_one_without_subject_does_not(monkeypatch):
    set_met(monkeypatch)
    item = met.artwork(36491)
    item.update(width=6000, height=4000)
    assert screen(item, STRICT) == ()
    assert screen({**item, "subjects": []}, STRICT)  # no subject: doubtful


def test_the_discover_page_suggests_japanese_prints_in_french(tmp_path):
    client = create_app(tmp_path, password=PASSWORD, testing=True).test_client()
    text = client.get("/discover", headers=FRENCH).text
    link = re.search(r'<a [^>]*href="([^"]+)"[^>]*>Estampes japonaises</a>', text)
    assert link, text[:300]
    query = parse_qs(urlsplit(link[1].replace("&amp;", "&")).query)
    assert query["q"] == ["ukiyo-e"] and query["type"] == ["print"] and "artist" not in query
    assert 'name="exclude_print"' in client.get("/household", headers=FRENCH).text
    english = client.get("/discover", headers=AUTH).text
    assert "Japanese prints</a>" in english


def test_the_type_filter_offers_prints_in_french(tmp_path):
    client = create_app(tmp_path, password=PASSWORD, testing=True).test_client()
    text = client.get("/discover?q=ukiyo-e&type=print", headers=FRENCH).text
    assert "type:print" in text and "Estampe" in text


def test_the_household_saves_the_print_filter(tmp_path):
    app = create_app(tmp_path, password=PASSWORD, testing=True)
    client = app.test_client()
    client.get("/", headers=AUTH)
    with client.session_transaction() as session:
        token = session["csrf"]
    response = client.post("/household/artwork", headers=AUTH, follow_redirects=True, data={
        "csrf": token, "content_shown": "1", "exclude_print": ["violence"], "order": "shuffle", "change_at": "00:00"})
    assert response.status_code == 200
    assert app.extensions["configs"].load().art.exclude_print == ["violence"]
