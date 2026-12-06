"""Old and modern photographs: the `era` of a candidate and the criterion on it. Recorded responses, no network."""

import base64
import html
from datetime import date

import pytest

from art_frames.providers import Criteria, artic, cleveland, met
from art_frames.providers.base import photo_era
from art_frames.web import create_app

PASSWORD = "a-long-test-password-not-a-real-secret"
FRENCH = {"Accept-Language": "fr-CH,fr;q=0.9,en;q=0.8"}


@pytest.mark.parametrize("first, last, expected", [
    (1913, 1913, "old"),
    (1949, 1949, "old"),
    (1950, 1950, "modern"),
    (1950, 1962, "modern"),
    ("1862", "1865", "old"),
    (1945, 1955, None),  # spans the bound
    (1949, 1950, None),
    (None, None, None),
    (None, 1900, None),
    (1900, None, None),
    (0, 0, None),  # how some records write "unknown"
    ("", "", None),
    ("c. 1900", "1900", None),
    (1700, 1700, None),  # before photography
    (1960, 1955, None),
    (date.today().year + 1, date.today().year + 1, None),
])
def test_a_photograph_is_old_or_modern_only_when_its_dates_are_sure(first, last, expected):
    assert photo_era("photograph", first, last) == expected


@pytest.mark.parametrize("work_type", ["painting", None])
def test_only_photographs_have_an_era(work_type):
    assert photo_era(work_type, 1900, 1900) is None


def test_the_criterion_asks_for_photographs():
    assert Criteria("lake", era="old").work_type == "photograph"
    assert Criteria("lake").era is None and Criteria("lake").work_type is None
    for options in ({"era": "ancient"}, {"era": "old", "work_type": "painting"}):
        with pytest.raises(ValueError):
            Criteria("lake", **options)


@pytest.mark.parametrize("options, expected", [
    ({}, (None, None)),
    ({"era": "old"}, (1826, 1949)),
    ({"era": "modern"}, (1950, None)),
    ({"era": "old", "date_begin": 1900, "date_end": 2000}, (1900, 1949)),
    ({"era": "modern", "date_begin": 1900, "date_end": 2000}, (1950, 2000)),
])
def test_the_period_sent_to_an_api_is_narrowed_to_the_era(options, expected):
    assert Criteria("lake", **options).period() == expected


# Each adapter fills `era`


def met_item(monkeypatch, fields):
    record = {"isPublicDomain": True, "primaryImage": "https://images.metmuseum.org/a.jpg", "title": "View",
              "classification": "Photographs", **fields}
    monkeypatch.setattr(met, "get_json", lambda *args, **kwargs: record)
    return met.artwork(1)


def artic_item(monkeypatch, fields):
    record = {"is_public_domain": True, "image_id": "abc", "title": "View", "artwork_type_id": 2, **fields}
    monkeypatch.setattr(artic, "get_json", lambda *args, **kwargs: {
        "data": record, "config": {"iiif_url": "https://www.artic.edu/iiif/2"}})
    return artic.artwork(1)


def cleveland_item(monkeypatch, fields):
    url = "https://openaccess-cdn.clevelandart.org/a.jpg"
    record = {"id": 1, "title": "View", "type": "Photograph", "share_license_status": "CC0",
              "accession_number": "1.1", "images": {"print": {"url": url, "width": 3000, "height": 2000}}, **fields}
    monkeypatch.setattr(cleveland, "get_json", lambda *args, **kwargs: {"data": record})
    return cleveland.artwork(1)


@pytest.mark.parametrize("read, first, last", [
    (met_item, "objectBeginDate", "objectEndDate"),
    (artic_item, "date_start", "date_end"),
    (cleveland_item, "creation_date_earliest", "creation_date_latest"),
])
@pytest.mark.parametrize("years, expected", [
    ((1862, 1865), "old"), ((1971, 1971), "modern"), ((1940, 1960), None), (None, None),
])
def test_museum_records_give_the_era(monkeypatch, read, first, last, years, expected):
    fields = {first: years[0], last: years[1]} if years else {}
    assert read(monkeypatch, fields)["era"] == expected


def test_cleveland_searches_ask_for_the_dates(monkeypatch):
    calls = []
    monkeypatch.setattr(cleveland, "get_json", lambda url, **kwargs: calls.append(url) or {"data": []})
    cleveland.search(Criteria("lake", era="old"))
    for term in ("creation_date_earliest", "creation_date_latest", "created_after=1826", "created_before=1949"):
        assert term in calls[0]


def test_met_and_artic_apis_get_the_period_of_the_era(monkeypatch):
    calls = []
    monkeypatch.setattr(met, "get_json", lambda url, **kwargs: calls.append(url) or {})
    met.search(Criteria("lake", era="old"))
    assert "dateBegin=1826" in calls[0] and "dateEnd=1949" in calls[0]
    monkeypatch.setattr(artic, "get_json", lambda url, **kwargs: calls.append(url) or {})
    artic.search(Criteria("lake", era="modern"))
    assert "date_start" in calls[1] and "1950" in calls[1]


# Find art


@pytest.fixture
def client(tmp_path, monkeypatch):
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)

    def record(object_id):
        years = {"1": 1890, "2": 1975, "3": 0}[object_id]
        return {"isPublicDomain": True, "primaryImage": "https://images.metmuseum.org/a.jpg",
                "title": {"1": "Old harbour", "2": "New harbour", "3": "Undated harbour"}[object_id],
                "classification": "Photographs", "tags": [{"term": "Harbors"}],
                "objectBeginDate": years, "objectEndDate": years}

    monkeypatch.setattr(met, "get_json", lambda url, **kwargs: (
        {"total": 30, "objectIDs": [1, 2, 3]} if "search" in url else record(url.rsplit("/", 1)[1])
    ))
    monkeypatch.setattr(met, "_size", lambda url: {"width": 4000, "height": 3000})
    return app.test_client()


def page(client, path, **headers):
    auth = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}
    response = client.get(path, headers={**auth, **headers})
    assert response.status_code == 200, response.text
    return html.unescape(response.text)


def shown(text):
    return [title for title in ("Old harbour", "New harbour", "Undated harbour") if title in text]


def test_find_art_offers_the_period_and_keeps_it_between_pages(client):
    text = page(client, "/discover?source=met&q=harbour")
    assert 'value="era:old"' not in text and shown(text) == ["Old harbour", "New harbour", "Undated harbour"]
    assert 'value="era:old"' in page(client, "/discover?source=met&q=harbour&type=photograph")
    text = page(client, "/discover?source=met&q=harbour&era=old")
    assert shown(text) == ["Old harbour"]
    assert 'value="era:old" aria-pressed="true"' in text and "era=old" in text.split('class="pagination"')[1]
    assert 'data-filter="content" open' not in text  # the period does not open the content filters
    assert shown(page(client, "/discover?source=met&q=harbour&era=modern")) == ["New harbour"]
    assert "era=old" in page(client, "/discover?source=met&era=old")  # the suggestions keep it


def test_find_art_refuses_an_unknown_period(client):
    auth = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}
    assert client.get("/discover?source=met&q=x&era=ancient", headers=auth).status_code == 400


def test_the_period_is_in_french(client):
    text = page(client, "/discover?source=met&q=harbour&type=photograph", **FRENCH)
    for words in ("Époque des photos", "Anciennes (avant 1950)", "Modernes (depuis 1950)",
                  "Les photos dont la date est incertaine sont écartées."):
        assert words in text, words
