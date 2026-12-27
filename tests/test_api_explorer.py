"""GET /api/v1/explorer, /explorer/works, /explorer/filters and the thumbnails (api_web.py). No museum is asked."""

import io
import sqlite3

import pytest
from PIL import Image

from art_frames.explorer import catalogue as catalogue_module
from art_frames.explorer.listings import Step
from art_frames.providers import PROVIDERS
from art_frames.web import create_app

API = "/api/v1/explorer"
FRENCH = {"Accept-Language": "fr-CH,fr;q=0.9,en;q=0.8"}


def picture(format):
    output = io.BytesIO()
    Image.new("RGB", (400, 225), "teal").save(output, format)
    return output.getvalue()


def work(source, number, title="River", year=1850, **changes):
    return {
        "source": source, "source_id": str(number), "title": f"{title} {number}", "artist": "Someone",
        "year": str(year), "begin_year": year, "end_year": year, "work_type": "painting", "era": None,
        "license": "CC0", "rights": "Public domain", "source_url": "https://example.org/1",
        "image": "https://example.org/i.jpg", "thumb": "https://example.org/t.jpg",
        "small": f"https://example.org/{number}.jpg", "width": 6000, "height": 4000, "subjects": ["painting"],
        "department": "French", "classification": "Painting", **changes,
    }


def add(app, *works):
    catalogue = app.extensions["explorer"].catalogue
    for source in {item["source"] for item in works}:
        catalogue.progress(source)
        catalogue.save(source, Step({}, [item for item in works if item["source"] == source]), now=1)
    for item in works:
        catalogue.put_thumb(catalogue.get(item["source"], item["source_id"]), picture("WEBP"))


@pytest.fixture
def app(tmp_path, monkeypatch):
    def asked(*args, **kwargs):
        raise AssertionError("the API asked a museum")

    monkeypatch.setattr("art_frames.network.fetch", asked)
    monkeypatch.setattr(catalogue_module.rules, "COLLECTION_MINIMUM", 2)
    app = create_app(tmp_path, password="a-long-test-password-not-a-real-secret", testing=True)
    configs = app.extensions["configs"]
    config = configs.load()
    config.art.sources = ["met", "nga"]
    configs.save(config)
    return app


@pytest.fixture
def filled(app):
    add(app, work("nga", 1, "Venice"), work("nga", 2, "Venice", 1650), work("nga", 3, "Portrait"),
        work("met", 4, "Venice"), work("met", 5, year=1650), work("rijks", 6, "Venice"))
    return app


@pytest.fixture
def api(app):
    client = app.test_client()
    client.environ_base["HTTP_AUTHORIZATION"] = "Bearer " + app.extensions["auth"].devices.create("Cimaise")
    return client


def get(api, path="", status=200):
    response = api.get(API + path, headers=FRENCH)
    assert response.status_code == status, response.text
    return response.json


def works(api, query=""):
    return sorted(item["work"] for item in get(api, "/works" + query)["works"])


def values(api, by, query=""):
    return {item["key"]: item["count"] for item in get(api, "/filters" + query)[by]["values"]}


def test_every_route_needs_a_token(filled):
    for path in ("", "/works", "/filters", "/thumbs/nga/1.webp"):
        assert filled.test_client().get(API + path).status_code == 401


def test_the_four_rows_have_french_names_counts_and_thumbnails(filled, api):
    rows = get(api)
    named = {row: [(item["key"], item["name"], item["count"]) for item in items] for row, items in rows.items()}
    assert named["themes"] == [("venice", "Venise", 3)]
    assert ("landscapes", "Paysages", 1) in named["genres"] and ("portraits", "Portraits", 1) in named["genres"]
    # The Rijksmuseum has a work but is turned off.
    assert named["museums"] == [("nga", PROVIDERS["nga"], 3), ("met", PROVIDERS["met"], 2)]
    assert named["epochs"] == [("1600-1699", "1600 – 1699", 2), ("1800-1869", "1800 – 1869", 3)]
    assert [item["style"] for item in rows["epochs"]] == ["Siècle d’or et baroque", "Romantisme et réalisme"]
    for items in rows.values():
        shown = [item["tile_url"] for item in items]
        assert len(set(shown)) == len(shown)
        assert all(api.get(address).status_code == 200 for address in shown)


def test_each_value_announces_the_works_its_list_has(filled, api):
    for row, items in get(api).items():
        for item in items:
            found = get(api, f"/works?{row[:-1]}={item['key']}")
            assert found["total"] == len(found["works"]) == item["count"]


def test_the_four_filters_add_up(filled, api):
    assert works(api, "?theme=venice") == ["met:4", "nga:1", "nga:2"]
    assert works(api, "?theme=venice&museum=nga") == ["nga:1", "nga:2"]
    assert works(api, "?theme=venice&museum=nga&epoch=1600-1699") == ["nga:2"]
    assert works(api, "?theme=venice&museum=nga&epoch=1600-1699&genre=cities") == ["nga:2"]
    assert works(api, "?theme=venice&museum=nga&epoch=1600-1699&genre=portraits") == []


def test_each_list_of_filters_follows_the_others_but_not_itself(filled, api):
    query = "?theme=venice&museum=nga&epoch=1600-1699"
    assert values(api, "museum", query) == {"nga": 1}
    assert values(api, "epoch", query) == {"1600-1699": 1, "1800-1869": 1}
    assert values(api, "epoch", "?theme=venice") == {"1600-1699": 1, "1800-1869": 2}
    assert get(api, "/filters?theme=venice&epoch=1600-1699")["epoch"]["total"] == 3
    # What a list announces is what choosing it gives, whatever the other filters.
    chosen = {"theme": "venice", "museum": "nga", "epoch": "1800-1869"}
    for by, found in get(api, "/filters?" + "&".join(f"{key}={value}" for key, value in chosen.items())).items():
        others = {key: value for key, value in chosen.items() if key != by}
        assert get(api, "/works?" + "&".join(f"{k}={v}" for k, v in others.items()))["total"] == found["total"]
        for item in found["values"]:
            asked = "&".join(f"{key}={value}" for key, value in {**others, by: item["key"]}.items())
            assert get(api, "/works?" + asked)["total"] == item["count"]


def test_a_theme_too_small_for_its_row_is_not_a_filter(filled, api, monkeypatch):
    assert values(api, "theme", "?epoch=1600-1699") == {"venice": 1}  # large enough without the epoch
    monkeypatch.setattr(catalogue_module.rules, "COLLECTION_MINIMUM", 4)
    assert get(api)["themes"] == [] and values(api, "theme") == {}


def test_a_style_is_not_said_of_photographs(app, api):
    add(app, work("nga", 1, work_type="photograph", era="1839-1914"))
    assert get(api, "/filters")["epoch"]["values"][0]["style"] == "Romantisme et réalisme"
    assert get(api, "/filters?genre=photographs")["epoch"]["values"][0]["style"] is None


def test_the_content_filter_of_the_household_applies(app, api):
    add(app, work("nga", 1), work("nga", 2, "Nude"))
    assert works(api) == ["nga:1"] and values(api, "museum") == {"nga": 1}
    assert get(api)["museums"][0]["count"] == 1
    configs = app.extensions["configs"]
    config = configs.load()
    config.art.exclude_painting = []
    configs.save(config)
    assert works(api) == ["nga:1", "nga:2"] and values(api, "museum") == {"nga": 2}
    assert get(api)["museums"][0]["count"] == 2


def test_a_work_has_what_a_page_about_it_needs(filled, api):
    found = get(api, "/works?museum=nga&genre=portraits")["works"]
    thumb = API + "/thumbs/nga/3.webp"
    assert found == [{"work": "nga:3", "id": None, "kind": None, "title": "Portrait 3", "artist": "Someone",
                      "year": "1850", "museum": PROVIDERS["nga"], "tile_url": thumb, "picture_url": thumb}]


def test_a_work_already_in_your_artwork_says_so(filled, api):
    library = filled.extensions["library"]
    kept = library.add(picture("JPEG"), title="Venice", source="nga", source_id="1")
    seen = library.add(picture("PNG"), title="Venice", source="nga", source_id="2", kind="discovery")
    found = {item["work"]: item for item in get(api, "/works?museum=nga")["works"]}
    assert [(found[key]["id"], found[key]["kind"]) for key in ("nga:1", "nga:2", "nga:3")] == [
        (kept, "selection"), (seen, "discovery"), (None, None)]
    assert found["nga:1"]["tile_url"] == API + "/thumbs/nga/1.webp"
    assert api.get(found["nga:1"]["picture_url"]).mimetype == "image/jpeg"


def test_the_pages_have_24_works_and_no_double(app, api):
    add(app, *(work("nga", number) for number in range(30)), *(work("met", number) for number in range(20)))
    seen, cursor, sizes = [], "", []
    while cursor is not None:
        found = get(api, "/works" + (f"?cursor={cursor}" if cursor else ""))
        assert found["total"] == 50
        sizes.append(len(found["works"]))
        seen += [item["work"] for item in found["works"]]
        cursor = found["next_cursor"]
    assert sizes == [24, 24, 2] and len(set(seen)) == 50
    assert get(api, "/works?cursor=99999") == {"total": 50, "works": [], "next_cursor": None}


@pytest.mark.parametrize("query", ["theme=none", "genre=hats", "genre=other", "museum=louvre", "museum=rijks", "epoch=1066"])
def test_an_unknown_filter_or_a_museum_turned_off_is_refused(filled, api, query):
    for route in ("/works?", "/filters?"):
        assert get(api, route + query, 400) == {"status": "bad-filter"}


@pytest.mark.parametrize("cursor", ["x", "-1", "1.5", "²", "9" * 30])
def test_a_wrong_cursor_is_refused(filled, api, cursor):
    assert get(api, "/works?cursor=" + cursor, 400) == {"status": "bad-cursor"}


def test_without_works_or_museums_the_lists_are_empty(app, api):
    empty = {"themes": [], "genres": [], "museums": [], "epochs": []}
    assert get(api) == empty
    configs = app.extensions["configs"]
    config = configs.load()
    config.art.sources = ["artic"]  # not one of Explorer's
    configs.save(config)
    assert get(api) == empty and get(api, "/works") == {"total": 0, "works": [], "next_cursor": None}
    assert get(api, "/filters")["museum"] == {"total": 0, "values": []}


def test_a_thumbnail_comes_from_the_disk_or_not_at_all(filled, api):
    found = api.get(API + "/thumbs/nga/1.webp")
    assert (found.status_code, found.mimetype) == (200, "image/webp") and "max-age" in found.headers["Cache-Control"]
    for path in ("nga/99", "nga/abc", "NGA/1"):
        missing = api.get(f"{API}/thumbs/{path}.webp")
        assert missing.status_code == 404 and missing.json == {"status": "unknown-work"}


def test_an_unreadable_catalogue_is_said(filled, api, monkeypatch):
    def broken(self):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(catalogue_module.Catalogue, "connection", broken)
    for path in ("", "/works", "/filters"):
        assert get(api, path, 503) == {"status": "unreadable-catalogue"}
