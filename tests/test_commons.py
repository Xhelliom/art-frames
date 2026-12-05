"""Wikimedia Commons: public-domain and CC0 paintings in 4K. Recorded API responses, no network."""

import base64
import copy
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from art_frames import network, providers
from art_frames.config import Art
from art_frames.network import FetchError
from art_frames.providers import Criteria, commons
from art_frames.web import create_app

RECORDED = Path(__file__).parent / "fixtures" / "providers" / "commons_search.json"
MAGPIE, MET_COPY, NGA_COPY, NGA_CC0 = "21856725", "2294013", "115529415", "81309099"
ROOM_PHOTO, CC_BY, CC_BY_SA = "72057067", "155769775", "137876300"
PANORAMA, TIFF, IMPRESSION = "155875", "117829821", "23750619"


def recorded():
    return json.loads(RECORDED.read_text())


def page(object_id):
    return next(p for p in recorded()["query"]["pages"] if str(p["pageid"]) == object_id)


def changed(object_id, meta=None, **info):
    """A recorded page with some of its imageinfo or extmetadata values replaced."""
    result = copy.deepcopy(page(object_id))
    result["imageinfo"][0].update(info)
    for key, value in (meta or {}).items():
        result["imageinfo"][0]["extmetadata"][key] = {"value": value}
    return result


def answer(monkeypatch, response=None):
    """Answer every API call from the recording, or with `response`."""
    calls = []

    def get(url, *, hosts):
        assert hosts == commons.HOSTS and urlsplit(url).hostname == "commons.wikimedia.org"
        calls.append({key: values[0] for key, values in parse_qs(urlsplit(url).query).items()})
        if response is not None:
            return response
        wanted = calls[-1].get("pageids")
        return {"query": {"pages": [page(wanted)]}} if wanted else recorded()

    monkeypatch.setattr(commons, "get_json", get)
    return calls


def one(monkeypatch, record):
    """The search results when the API finds only this page."""
    answer(monkeypatch, {"query": {"pages": [record]}})
    return commons.search(Criteria("water"))[0]


def test_search_filters_size_licence_and_2d_artworks_in_the_api(monkeypatch):
    calls = answer(monkeypatch)
    commons.search(Criteria("Monet"))
    assert len(calls) == 1  # licences and sizes come with the search itself
    sent = calls[0]
    for term in ("filetype:bitmap", "filew:>3839", "fileh:>2159"):
        assert term in sent["gsrsearch"].split()
    assert 'incategory:"Artworks digital representation of 2D work"' in sent["gsrsearch"]
    assert 'incategory:"CC-PD-Mark|CC-Zero"' in sent["gsrsearch"]
    assert sent["gsrsearch"].endswith(" Monet")
    assert sent["generator"] == "search" and sent["gsrnamespace"] == "6"
    assert sent["gsrlimit"] == "12" and sent["gsroffset"] == "0"
    assert sent["prop"] == "imageinfo" and "extmetadata" in sent["iiprop"] and sent["iiurlwidth"] == "3840"


def test_search_returns_only_public_domain_paintings_in_search_order(monkeypatch):
    answer(monkeypatch)
    items, cursor = commons.search(Criteria("Monet"))
    assert [item["source_id"] for item in items] == [MAGPIE, PANORAMA, TIFF, IMPRESSION]
    assert {item["license"] for item in items} <= providers.LICENSES
    assert all(providers.covers_4k(item["width"], item["height"]) for item in items)
    assert cursor == 2


@pytest.mark.parametrize(
    "licence, expected",
    [("pd", "PD"), ("cc0", "CC0"), ("cc-by-4.0", None), ("cc-by-sa-4.0", None), ("gfdl", None), ("", None)],
)
def test_only_public_domain_and_cc0_licences_pass(monkeypatch, licence, expected):
    items = one(monkeypatch, changed(MAGPIE, {"License": licence}))
    assert [item["license"] for item in items] == ([expected] if expected else [])


def test_a_file_without_licence_metadata_is_refused(monkeypatch):
    record = changed(MAGPIE)
    del record["imageinfo"][0]["extmetadata"]["License"]
    assert one(monkeypatch, record) == []


@pytest.mark.parametrize("object_id", [ROOM_PHOTO, CC_BY, CC_BY_SA, MET_COPY, NGA_COPY, NGA_CC0])
def test_recorded_room_photos_open_licences_and_museum_copies_are_left_out(monkeypatch, object_id):
    assert one(monkeypatch, page(object_id)) == []


@pytest.mark.parametrize(
    "meta",
    [
        {"Credit": '<span class="int-own-work" lang="en">Own work</span>'},
        {"Categories": "Artworks digital representation of 2D work|Framed paintings by Monet"},
        {"Categories": "Artworks digital representation of 2D work|Occitanie photographs taken on 2018-06-16"},
        {"Categories": "Artworks digital representation of 2D work|Taken with Canon EOS 6D"},
        {"Categories": "Artworks digital representation of 2D work|Details of paintings by Claude Monet"},
        {"Categories": "Artworks digital representation of 2D work|Drawings by Claude Monet"},
        {"Categories": "Artworks digital representation of 2D work|Lithographs by Honoré Daumier"},
        {"Categories": "CC-PD-Mark"},  # not declared a reproduction of a flat work
        {"Credit": '<a href="https://www.metmuseum.org/art/collection/search/1">Source</a>'},
        {"Credit": '<a href="https://www.nga.gov/collection/art-object-page.61374.html">Source</a>'},
        {"Categories": "Artworks digital representation of 2D work|Google Art Project works in National Gallery of Art, Washington DC"},
    ],
)
def test_room_photos_other_works_and_museum_copies_are_recognised(monkeypatch, meta):
    assert one(monkeypatch, changed(MAGPIE, meta)) == []


def test_other_national_galleries_are_not_taken_for_the_nga(monkeypatch):
    meta = {"Categories": "Artworks digital representation of 2D work|Paintings by Claude Monet in the National Gallery, London"}
    assert one(monkeypatch, changed(MAGPIE, meta))


def test_a_detail_shot_is_left_out(monkeypatch):
    record = {**changed(MAGPIE), "title": "File:Detail of The Magpie by Claude Monet 02.jpg"}
    assert one(monkeypatch, record) == []


@pytest.mark.parametrize(
    "info",
    [
        {"width": 3839},
        {"height": 2159},
        {"mime": "image/gif"},
        {"thumburl": "https://attacker.example/3840px-a.jpg"},
        {"thumburl": "http://upload.wikimedia.org/a.jpg"},
        {"descriptionurl": "https://attacker.example/wiki/File:A.jpg"},
    ],
)
def test_small_unreadable_or_foreign_files_are_refused(monkeypatch, info):
    assert one(monkeypatch, changed(MAGPIE, **info)) == []


def test_candidate_carries_clean_metadata_and_a_4k_rendering(monkeypatch):
    item = one(monkeypatch, page(MAGPIE))[0]
    assert item["source"] == "commons" and item["work_type"] == "painting"
    assert (item["title"], item["artist"], item["year"]) == ("La Pie", "Claude Monet", "(1868 - 1869)")
    assert (item["width"], item["height"]) == (4289, 2909)
    assert item["image"].startswith("https://thumb.wikimedia.org/") and "/3840px-" in item["image"]
    assert item["thumb"] == item["image"].replace("/3840px-", "/960px-")
    assert "?" not in item["image"]  # no tracking parameters
    assert item["source_url"] == "https://commons.wikimedia.org/wiki/File:Claude_Monet_-_The_Magpie_-_Google_Art_Project.jpg"
    assert item["rights"] == "Public domain · Wikimedia Commons"


def test_hidden_markup_is_dropped_and_the_english_title_preferred(monkeypatch):
    title = page(MET_COPY)["imageinfo"][0]["extmetadata"]["ObjectName"]["value"]
    item = one(monkeypatch, changed(MAGPIE, {"ObjectName": title, "DateTimeOriginal": '1872<div style="display: none;">date QS:P571</div>'}))[0]
    assert (item["title"], item["year"]) == ("Garden at Sainte-Adresse", "1872")


def test_missing_title_artist_and_date_fall_back_and_stay_short(monkeypatch):
    record = changed(MAGPIE, {"ObjectName": "", "Artist": "x" * 500, "DateTimeOriginal": ""})
    item = one(monkeypatch, record)[0]
    assert item["title"] == "Claude Monet - The Magpie - Google Art Project"
    assert len(item["artist"]) == 300 and item["year"] == ""


def test_a_tiff_original_is_imported_as_its_jpeg_rendering(monkeypatch):
    item = one(monkeypatch, page(TIFF))[0]
    assert urlsplit(item["image"]).path.endswith(".tiff.jpg")


def test_a_panorama_uses_its_original_when_the_rendering_is_too_low(monkeypatch):
    item = one(monkeypatch, page(PANORAMA))[0]
    assert item["image"] == "https://upload.wikimedia.org/wikipedia/commons/5/50/Claude_Monet_044.jpg"
    assert "/960px-" in item["thumb"]


@pytest.mark.parametrize("info", [{"size": 25_000_001}, {"width": 20000, "height": 9000}, {"mime": "image/tiff"}])
def test_a_panorama_whose_original_cannot_be_imported_is_left_out(monkeypatch, info):
    assert one(monkeypatch, changed(PANORAMA, **info)) == []


def test_a_very_tall_work_beyond_the_pixel_limit_is_left_out(monkeypatch):
    assert one(monkeypatch, changed(MAGPIE, thumbheight=11000)) == []


def test_artist_search_keeps_only_works_by_that_author(monkeypatch):
    calls = answer(monkeypatch)
    items, _ = commons.search(Criteria("claude monet", artist=True))
    assert calls[0]["gsrsearch"].endswith(" claude monet")
    assert [item["source_id"] for item in items] == [MAGPIE, PANORAMA, IMPRESSION]  # not Constable


def test_quotes_in_the_query_cannot_swallow_the_filters(monkeypatch):
    calls = answer(monkeypatch)
    commons.search(Criteria('Monet" OR "'))
    assert calls[0]["gsrsearch"].count('"') == 4  # those of the two incategory filters


def test_pages_and_the_last_page(monkeypatch):
    calls = answer(monkeypatch, {"batchcomplete": True})  # what the API answers without results
    assert commons.search(Criteria("zzz"), 3) == ([], None)
    assert calls[0]["gsroffset"] == "24"


def test_an_api_error_is_not_an_empty_result(monkeypatch):
    answer(monkeypatch, {"error": {"code": "ratelimited"}})
    with pytest.raises(FetchError):
        commons.search(Criteria("Monet"))


@pytest.mark.parametrize("criteria", [Criteria("  "), Criteria('""'), Criteria("Monet", work_type="photograph")])
def test_nothing_is_asked_without_a_query_or_for_photographs(monkeypatch, criteria):
    monkeypatch.setattr(commons, "get_json", lambda *args, **kwargs: pytest.fail("Queried"))
    assert commons.search(criteria) == ([], None)


def test_contract_and_registration(monkeypatch):
    assert commons.FILTERS == {"uhd"} and commons.OFFERS_4K and commons.UNAVAILABLE is None
    assert providers.ADAPTERS["commons"] is commons
    assert providers.PROVIDERS["commons"] == "Wikimedia Commons"
    assert Art(sources=["commons"]).sources == ["commons"]
    assert "commons" not in Art().sources  # opt-in
    answer(monkeypatch)
    assert providers.search("commons", "Monet").items


def test_import_revalidates_and_downloads_from_wikimedia(monkeypatch, library, image_bytes):
    calls = answer(monkeypatch)

    def download(url, *, hosts):
        assert hosts == commons.HOSTS and urlsplit(url).hostname in hosts
        return image_bytes

    monkeypatch.setattr(providers, "fetch", download)
    item = library.get(providers.import_artwork(library, "commons", MAGPIE))
    assert calls[0]["pageids"] == MAGPIE and "gsrsearch" not in calls[0]
    assert item["source"] == "commons" and item["title"] == "La Pie" and "Public domain" in item["rights"]


@pytest.mark.parametrize("object_id", [CC_BY, ROOM_PHOTO, NGA_CC0])
def test_import_refuses_what_a_search_would_not_show(monkeypatch, library, object_id):
    answer(monkeypatch)
    monkeypatch.setattr(providers, "fetch", lambda *args, **kwargs: pytest.fail("Unapproved image downloaded"))
    with pytest.raises(ValueError):
        providers.import_artwork(library, "commons", object_id)
    assert not library.all()


def test_import_of_a_missing_page_is_refused(monkeypatch):
    answer(monkeypatch, {"query": {"pages": [{"pageid": 1, "missing": True}]}})
    with pytest.raises(ValueError):
        commons.artwork("1")


def test_wikimedia_gets_an_identifiable_user_agent_without_personal_data(monkeypatch):
    sent = []

    class Connection:
        def __init__(self, host, address, port):
            pass

        def request(self, method, target, headers):
            sent.append(headers["User-Agent"])

        def getresponse(self):
            raise OSError("stop here")

        def close(self):
            pass

    monkeypatch.setattr(network, "public_address", lambda *args: "1.1.1.1")
    monkeypatch.setattr(network, "PinnedHTTPS", Connection)
    with pytest.raises(OSError):
        commons.search(Criteria("Monet"))
    assert sent[0].startswith("ArtFrames/") and "@" not in sent[0]


def test_management_pages_may_show_wikimedia_thumbnails(tmp_path):
    app = create_app(tmp_path, password="correct horse battery", testing=True)
    token = base64.b64encode(b"dayframe:correct horse battery").decode()
    response = app.test_client().get("/discover", headers={"Authorization": "Basic " + token})
    policy = response.headers["Content-Security-Policy"]
    images = next(part for part in policy.split(";") if part.strip().startswith("img-src"))
    assert {"https://upload.wikimedia.org", "https://thumb.wikimedia.org"} <= set(images.split())
