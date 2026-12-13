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
from art_frames.providers.content import screen
from art_frames.search import OK, UNAVAILABLE, Searcher
from art_frames.web import create_app

RECORDED = Path(__file__).parent / "fixtures" / "providers" / "commons_search.json"
MAGPIE, MET_COPY, NGA_COPY, NGA_CC0 = "21856725", "2294013", "115529415", "81309099"
ROOM_PHOTO, CC_BY, CC_BY_SA = "72057067", "155769775", "137876300"
PANORAMA, TIFF, IMPRESSION = "155875", "117829821", "23750619"


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    """Each test starts with an empty cache, without waiting between calls, and with no listed painter: the rules
    for everybody else are tested here, those of the list in test_commons_artists."""
    commons.clear_cache()
    monkeypatch.setattr(commons, "SPACING", 0)
    monkeypatch.setattr(commons, "ARTISTS", ())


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
    # Quality marks first: Wikipedia featured, then valued, then the search order.
    assert [item["source_id"] for item in items] == [MAGPIE, IMPRESSION, PANORAMA, TIFF]
    assert {item["license"] for item in items} <= providers.LICENSES
    assert all(providers.covers_4k(item["width"], item["height"]) for item in items)
    assert cursor == 2


@pytest.mark.parametrize(
    "licence, expected",
    [("pd", "PD"), ("cc0", "CC0"), ("cc-by-4.0", None), ("cc-by-sa-4.0", None), ("gfdl", None), ("", None)],
)
def test_only_public_domain_and_cc0_licences_pass(monkeypatch, licence, expected):
    meta = {"License": licence}
    if licence == "cc0":
        meta |= {"LicenseShortName": "CC0", "Copyrighted": "True"}
    items = one(monkeypatch, changed(MAGPIE, meta))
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
        {"Categories": "Artworks digital representation of 2D work|Paintings by Claude Monet|Google Art Project works in National Gallery of Art, Washington DC"},
    ],
)
def test_room_photos_other_works_and_museum_copies_are_recognised(monkeypatch, meta):
    assert one(monkeypatch, changed(MAGPIE, meta)) == []


def test_other_national_galleries_are_not_taken_for_the_nga(monkeypatch):
    meta = {"Categories": "Artworks digital representation of 2D work|Paintings by Claude Monet in the National Gallery, London"}
    assert one(monkeypatch, changed(MAGPIE, meta))


@pytest.mark.parametrize(
    "meta",
    [
        {"Credit": '<a href="https://www.rijksmuseum.nl/en/collection/SK-C-5">Source</a>'},
        {"Credit": '<a href="http://hdl.handle.net/10934/RM0001.COLLECT.5216">Source</a>'},
        {"Credit": '<a href="https://id.rijksmuseum.nl/200107928">Source</a>'},
        {"Credit": "Rijksmuseum Amsterdam"},
        {"Categories": "Artworks digital representation of 2D work|Paintings in the Rijksmuseum"},
        {"Categories": "Artworks digital representation of 2D work|Paintings in the Rijksmuseum Amsterdam"},
        {"Categories": "Artworks digital representation of 2D work|Paintings by Claude Monet|Google Art Project works in the Rijksmuseum"},
    ],
)
def test_rijksmuseum_copies_are_left_out(monkeypatch, meta):
    assert one(monkeypatch, changed(MAGPIE, meta)) == []


@pytest.mark.parametrize("museum", ["Rijksmuseum Twenthe", "Rijksmuseum Kröller-Müller", "Rijksmuseum voor Volkenkunde"])
def test_other_rijksmuseums_are_not_taken_for_the_one_in_amsterdam(monkeypatch, museum):
    meta = {"Categories": f"Artworks digital representation of 2D work|Paintings in the {museum}"}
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
    assert [item["source_id"] for item in items] == [MAGPIE, IMPRESSION, PANORAMA]  # not Constable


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


@pytest.mark.parametrize(
    "criteria",
    [Criteria("  "), Criteria('""'), Criteria("lake", work_type="photograph", orientation="portrait")],
)
def test_nothing_is_asked_without_a_query_or_for_portrait_photographs(monkeypatch, criteria):
    monkeypatch.setattr(commons, "get_json", lambda *args, **kwargs: pytest.fail("Queried"))
    assert commons.search(criteria) == ([], None)


def test_contract_and_registration(monkeypatch):
    assert commons.FILTERS == {"work_type", "uhd"} and commons.OFFERS_4K and commons.UNAVAILABLE is None
    assert providers.ADAPTERS["commons"] is commons
    assert providers.PROVIDERS["commons"] == "Wikimedia Commons"
    assert Art(sources=["commons"]).sources == ["commons"]
    assert "commons" in Art().sources  # on by default since 2026-12-06
    answer(monkeypatch)
    assert commons.search(Criteria("Monet"))[0]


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


# When in doubt, leave it out.


def marked(*categories, **meta):
    """The recorded Magpie with these categories added."""
    known = page(MAGPIE)["imageinfo"][0]["extmetadata"]["Categories"]["value"]
    return changed(MAGPIE, {"Categories": "|".join([known, *categories]), **meta})


def refused(monkeypatch, record):
    """Neither shown by a search nor accepted by an import."""
    answer(monkeypatch, {"query": {"pages": [record]}})
    assert commons.search(Criteria("water"))[0] == []
    with pytest.raises(ValueError):
        commons.artwork(record["pageid"])


def test_the_api_is_asked_for_every_field_that_is_judged(monkeypatch):
    calls = answer(monkeypatch)
    commons.search(Criteria("Monet"))
    asked = set(calls[0]["iiextmetadatafilter"].split("|"))
    judged = {"License", "LicenseShortName", "Copyrighted", "Restrictions", "NonFree", "Credit", "Categories"}
    assert judged | {"Assessments"} <= asked


@pytest.mark.parametrize(
    "categories",
    [
        "Artworks digital representation of 2D work|CC-PD-Mark",
        "Artworks digital representation of 2D work|Claude Monet|Artworks with Wikidata item missing genre",
        "Artworks digital representation of 2D work|Claude Monet Painting in his Studio",
    ],
)
def test_a_work_no_category_calls_a_painting_is_left_out(monkeypatch, categories):
    refused(monkeypatch, changed(MAGPIE, {"Categories": categories}))


def test_every_result_is_a_painting(monkeypatch):
    answer(monkeypatch)
    assert {item["work_type"] for item in commons.search(Criteria("Monet"))[0]} == {"painting"}


@pytest.mark.parametrize("key", ["License", "LicenseShortName", "Copyrighted", "Restrictions", "Credit", "Categories"])
def test_missing_metadata_leaves_the_file_out(monkeypatch, key):
    record = changed(MAGPIE)
    del record["imageinfo"][0]["extmetadata"][key]
    refused(monkeypatch, record)


@pytest.mark.parametrize(
    "meta",
    [
        {"LicenseShortName": "CC BY-SA 4.0"},  # contradicts the licence code
        {"LicenseShortName": ""},
        {"Copyrighted": "True"},  # contradicts "public domain"
        {"Copyrighted": ""},
        {"Restrictions": "trademarked"},
        {"NonFree": "true"},
        {"Credit": ""},
        {"Credit": '<div style="display: none;">hidden</div>'},
        {"Credit": "Own work, scanned by me"},
        {"Credit": "My own photograph"},
    ],
)
def test_ambiguous_licence_or_source_leaves_the_file_out(monkeypatch, meta):
    refused(monkeypatch, changed(MAGPIE, meta))


@pytest.mark.parametrize("info", ["width", "height", "mime", "thumburl", "thumbwidth", "thumbheight", "extmetadata"])
def test_missing_file_information_leaves_the_file_out(monkeypatch, info):
    record = changed(MAGPIE)
    del record["imageinfo"][0][info]
    refused(monkeypatch, record)


@pytest.mark.parametrize(
    "category",
    [
        # licence doubts
        "CC-BY-SA-4.0",
        "GFDL",
        "Deletion requests December 2026",
        "Items with disputed copyright information",
        "Media needing license review",
        # colour charts and targets
        "ColorChecker",
        "Paintings photographed with color charts",
        "Images with a gray scale",
        "Images with scale bars",
        # borders and frames
        "Paintings with borders",
        "Portraits with false frame",
        "Paintings in their frames",
        "Picture framing",
        "Images requiring cropping",
        "Uncropped images",
        # damage
        "Damaged paintings",
        "Destroyed paintings",
        "Lost paintings",
        "Paintings before restoration",
        "Flaking paintings",
        "Vandalised paintings",
        # poor images
        "Blurry images",
        "Out of focus images",
        "Low quality images",
        "Images with watermarks",
        "Faded paintings",
        "Overexposed images",
        "Black and white reproductions of 18th-century portrait paintings in color",
        "Images needing perspective correction",
        # room shots and works that are not paintings
        "Exhibitions of paintings",
        "Visitors looking at paintings",
        "Tapestries after paintings",
    ],
)
def test_flagged_files_are_left_out(monkeypatch, category):
    refused(monkeypatch, marked(category))


@pytest.mark.parametrize(
    "name", ["The Magpie with color checker", "The Magpie (blurry)", "The Magpie, low resolution", "The Magpie in frame"]
)
def test_flagged_file_names_are_left_out(monkeypatch, name):
    refused(monkeypatch, {**changed(MAGPIE), "title": f"File:{name}.jpg"})


@pytest.mark.parametrize(
    "category",
    ["Water reflections in art", "Files with Assessments template missing SDC Commons no value quality assessment"],
)
def test_subjects_and_maintenance_categories_are_not_defects(monkeypatch, category):
    assert one(monkeypatch, marked(category))


def test_a_torn_subject_in_a_title_is_not_damage(monkeypatch):
    assert one(monkeypatch, {**changed(MAGPIE), "title": "File:The Torn Hat.jpg"})


# Quality marks


def ranked(number, assessments="", category=None):
    record = changed(MAGPIE, {"Assessments": assessments, "Categories": "|".join(
        ["Artworks digital representation of 2D work", "Paintings by Claude Monet", *([category] if category else [])]
    )})
    return {**record, "pageid": number, "index": number}


@pytest.mark.parametrize(
    "better, worse",
    [
        ({"assessments": "featured|potd"}, {"assessments": "quality"}),
        ({"category": "Featured pictures on Wikipedia, English"}, {"assessments": "valued"}),
        ({"assessments": "quality"}, {"category": "Google Art Project paintings"}),
        ({"assessments": "valued"}, {}),
        ({"category": "Quality images of paintings"}, {}),
        ({"category": "Google Art Project works by Claude Monet"}, {}),
        ({"category": "Google Art Project paintings"}, {"category": "Files with Assessments template missing SDC"}),
    ],
)
def test_marked_works_come_first(monkeypatch, better, worse):
    answer(monkeypatch, {"query": {"pages": [ranked(1, **worse), ranked(2, **better)]}})
    assert [item["source_id"] for item in commons.search(Criteria("water"))[0]] == ["2", "1"]


def test_search_order_is_kept_between_equally_marked_works(monkeypatch):
    answer(monkeypatch, {"query": {"pages": [ranked(2), ranked(1), ranked(3, "featured")]}})
    assert [item["source_id"] for item in commons.search(Criteria("water"))[0]] == ["3", "1", "2"]


# Photographs: the Featured pictures, Quality images and Carol M. Highsmith pools


PHOTOS = RECORDED.parent / "commons_photos.json"
DEPICTS = RECORDED.parent / "commons_depicts.json"
CHANIA, EVENING, AERIAL_TIFF, MURAL_TIFF = "40803119", "41089137", "130177791", "51111056"
NARROW_TIFF, UNSCALED, UPRIGHT, BOUGUEREAU, POSTER = "50964337", "58810538", "189848618", "1661839", "23266996"
WORKER, QUAKER_GUNS = "2851215", "174404"
SHOWN = {CHANIA, EVENING, AERIAL_TIFF, MURAL_TIFF, UNSCALED, WORKER, QUAKER_GUNS}
POOL_NAMES = ("Featured pictures on Wikimedia Commons", "Quality images", "Photographs by Carol M. Highsmith")
LAKE = Criteria("lake", work_type="photograph")


def photo(object_id):
    return copy.deepcopy(next(p for p in json.loads(PHOTOS.read_text())["query"]["pages"] if str(p["pageid"]) == object_id))


def categories(record, *visible, hidden=("Quality images",)):
    """The page with these categories, both in the list and in the metadata."""
    record["categories"] = [{"ns": 14, "title": f"Category:{name}"} for name in visible]
    record["categories"] += [{"ns": 14, "title": f"Category:{name}", "hidden": True} for name in hidden]
    record["imageinfo"][0]["extmetadata"]["Categories"] = {"value": "|".join([*visible, *hidden])}
    return record


def depicting(object_id, *items):
    claims = [{"mainsnak": {"snaktype": "value", "datavalue": {"value": {"id": item}}}} for item in items]
    return {"entities": {f"M{object_id}": {"statements": {"P180": claims}}}}


def serve(monkeypatch, *records, depicts=None):
    """Answer photograph calls from the recordings, or with these pages."""
    calls = []
    stored = json.loads(DEPICTS.read_text())

    def get(url, *, hosts):
        assert hosts == commons.HOSTS and urlsplit(url).hostname == "commons.wikimedia.org"
        sent = {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}
        calls.append(sent)
        if sent["action"] == "wbgetentities":
            return depicts if depicts is not None else stored
        pages = list(records) or json.loads(PHOTOS.read_text())["query"]["pages"]
        if "pageids" in sent:
            pages = [p for p in pages if str(p["pageid"]) == sent["pageids"]]
        return {"query": {"pages": copy.deepcopy(pages)}}

    monkeypatch.setattr(commons, "get_json", get)
    return calls


def found(monkeypatch, record, **options):
    serve(monkeypatch, record, **options)
    commons.clear_cache()
    return commons.search(LAKE)[0]


def not_a_candidate(monkeypatch, record):
    assert found(monkeypatch, record) == []
    with pytest.raises(ValueError):
        commons.artwork(record["pageid"])


def test_photograph_search_asks_only_the_three_pools_in_4k_and_public_domain_or_cc0(monkeypatch):
    calls = serve(monkeypatch)
    commons.search(Criteria("lake", work_type="photograph"), 2)
    sent = calls[0]
    terms = sent["gsrsearch"].split()
    for term in ("filetype:bitmap", "filew:>3657", "fileh:>2057", "haswbstatement:P275=Q6938433|P6216=Q19652"):
        assert term in terms
    assert f'incategory:"{"|".join(POOL_NAMES)}"' in sent["gsrsearch"]
    assert "P31=Q125191" not in sent["gsrsearch"]  # the other CC0 photographs stay closed
    assert sent["gsrsearch"].endswith(" lake") and sent["gsroffset"] == "12"
    assert set(sent["prop"].split("|")) == {"imageinfo", "categories"}
    assert sent["cllimit"] == "max" and sent["iiurlwidth"] == "3840"


def test_photograph_search_returns_pool_photographs_in_4k_landscape(monkeypatch):
    serve(monkeypatch)
    items = commons.search(LAKE)[0]
    assert {item["source_id"] for item in items} == SHOWN  # not upright, painted, a poster or a 1920 px rendering
    assert {item["work_type"] for item in items} == {"photograph"}
    assert {item["license"] for item in items} == {"PD", "CC0"}
    for item in items:
        assert providers.covers_4k(item["width"], item["height"]) and item["width"] > item["height"]
        assert urlsplit(item["image"]).hostname in commons.HOSTS
    assert [item["source_id"] for item in items][:5] == [UNSCALED, WORKER, QUAKER_GUNS, CHANIA, EVENING]  # marks first


@pytest.mark.parametrize("pool", POOL_NAMES)
def test_each_pool_is_enough_and_no_pool_is_refused(monkeypatch, pool):
    assert found(monkeypatch, categories(photo(CHANIA), "Chania lighthouse", hidden=[pool]))
    not_a_candidate(monkeypatch, categories(photo(CHANIA), "Chania lighthouse", hidden=["Valued images"]))


@pytest.mark.parametrize(
    "key, value",
    [
        ("License", "cc-by-sa-4.0"),
        ("License", ""),
        ("LicenseShortName", "CC BY 4.0"),
        ("Restrictions", "personality"),
        ("Credit", ""),
    ],
)
def test_a_photograph_with_a_doubtful_licence_or_origin_is_refused(monkeypatch, key, value):
    record = photo(CHANIA)
    record["imageinfo"][0]["extmetadata"][key] = {"value": value}
    not_a_candidate(monkeypatch, record)


@pytest.mark.parametrize(
    "category",
    [
        "CC-BY-4.0",
        "Deletion requests December 2026",
        "Artworks digital representation of 2D work",
        "Artworks main subject 2D work",
        "Featured pictures of paintings from France",
        "1794 drawings",
        "Tinted lithographs",
        "World War I posters of the United States",
        "English-language maps",
        "World War I cartoons",
        "Featured pictures of prints",
    ],
)
def test_pool_files_that_are_not_free_photographs_are_refused(monkeypatch, category):
    not_a_candidate(monkeypatch, categories(photo(CHANIA), "Chania lighthouse", category))


@pytest.mark.parametrize("info", [{"mime": "image/png"}, {"width": 3657}, {"height": 2057}, {"height": 4592}])
def test_small_upright_or_drawn_files_are_refused(monkeypatch, info):
    record = photo(CHANIA)
    record["imageinfo"][0].update(info)
    not_a_candidate(monkeypatch, record)


def test_copies_from_museums_are_refused_but_not_photographs_of_museums(monkeypatch):
    record = photo(CHANIA)
    record["imageinfo"][0]["extmetadata"]["Credit"] = {"value": "https://www.metmuseum.org/art/collection/search/1"}
    not_a_candidate(monkeypatch, record)
    assert found(monkeypatch, categories(photo(CHANIA), "National Gallery of Art, Washington, D.C. (building)"))


@pytest.mark.parametrize("object_id", [AERIAL_TIFF, MURAL_TIFF])
def test_a_tiff_is_imported_through_its_3840_px_jpeg(monkeypatch, library, image_bytes, object_id):
    serve(monkeypatch)
    asked = []

    def download(url, *, hosts):
        assert hosts == commons.HOSTS and urlsplit(url).hostname in hosts
        asked.append(url)
        return image_bytes

    monkeypatch.setattr(providers, "fetch", download)
    providers.import_artwork(library, "commons", object_id)
    url = urlsplit(asked[0])
    assert url.hostname == "thumb.wikimedia.org" and "thumb.wikimedia.org" in commons.HOSTS
    assert "/lossy-page1-3840px-" in url.path and url.path.endswith(".jpg") and not url.query
    item = commons.artwork(object_id)
    assert item["width"] == 3840 and "/lossy-page1-960px-" in item["thumb"]


def test_the_original_of_a_tiff_is_never_downloaded(monkeypatch):
    not_a_candidate(monkeypatch, photo(NARROW_TIFF))  # Wikimedia only renders it 1920 px wide
    panorama = photo(AERIAL_TIFF)
    panorama["imageinfo"][0].update(thumbheight=1700, size=9_000_000, width=8000, height=3600)
    not_a_candidate(monkeypatch, panorama)


def test_a_jpeg_no_wider_than_the_rendering_is_its_own_image(monkeypatch):
    item = found(monkeypatch, photo(UNSCALED))[0]
    assert item["image"] == "https://upload.wikimedia.org/wikipedia/commons/2/21/Matterhorn_sunset_2016_%28Unsplash%29.jpg"
    assert item["thumb"] == (
        "https://upload.wikimedia.org/wikipedia/commons/thumb/2/21/Matterhorn_sunset_2016_%28Unsplash%29.jpg"
        "/960px-Matterhorn_sunset_2016_%28Unsplash%29.jpg"
    )
    assert (item["width"], item["height"]) == (3840, 2560)
    heavy = photo(UNSCALED)
    heavy["imageinfo"][0]["size"] = 25_000_001
    not_a_candidate(monkeypatch, heavy)


def test_a_painting_no_wider_than_the_rendering_has_a_small_thumbnail(monkeypatch):
    """The API gives its original in place of a rendering: up to 5 MB for a picture of a list."""
    record = copy.deepcopy(page(MAGPIE))
    url = "https://upload.wikimedia.org/wikipedia/commons/7/7d/Coast.jpg"
    record["imageinfo"][0].update(url=url, thumburl=url)
    assert commons._candidate(record)["thumb"] == (
        "https://upload.wikimedia.org/wikipedia/commons/thumb/7/7d/Coast.jpg/960px-Coast.jpg")


def test_a_long_file_name_has_a_short_thumbnail(monkeypatch):
    record, name = photo(UNSCALED), "a" * 170 + ".jpg"
    url = f"https://upload.wikimedia.org/wikipedia/commons/2/21/{name}"
    record["imageinfo"][0].update(url=url, thumburl=url)
    assert found(monkeypatch, record)[0]["thumb"].endswith(f"/{name}/960px-thumbnail.jpg")


def test_a_wide_panorama_uses_its_jpeg_original(monkeypatch):
    record = photo(CHANIA)
    record["imageinfo"][0].update(width=7000, height=2800, thumbheight=1536)
    item = found(monkeypatch, record)[0]
    assert item["image"].startswith("https://upload.wikimedia.org/") and "/thumb/" not in item["image"]
    assert (item["width"], item["height"]) == (7000, 2800)


def test_subjects_are_the_files_categories(monkeypatch):
    item = found(monkeypatch, photo(CHANIA))[0]
    assert {"Chania lighthouse", "Quality images", "Quality images of Chania (town)"} <= set(item["subjects"])
    assert "CC-Zero" not in item["subjects"]
    assert screen(item, providers.STRICT) == ()


def test_a_photograph_without_a_subject_category_has_no_subjects(monkeypatch):
    item = found(monkeypatch, categories(photo(CHANIA)), depicts={"entities": {}})[0]
    assert item["subjects"] == [] and "content" in screen(item, providers.STRICT)


@pytest.mark.parametrize(
    "category, flag",
    [
        ("Nude photography", "nudity"),
        ("War photography", "violence"),
        ("Violence", "violence"),
        ("Corpses", "violence"),
    ],
)
def test_risky_categories_reach_the_content_filter(monkeypatch, category, flag):
    for record in (categories(photo(CHANIA), category), categories(photo(CHANIA), "Sea", hidden=["Quality images", category])):
        assert flag in screen(found(monkeypatch, record)[0], providers.STRICT)


@pytest.mark.parametrize("item_id, flag", [("Q10791", "nudity"), ("Q198", "violence"), ("Q48422", "violence")])
def test_what_a_file_depicts_reaches_the_content_filter(monkeypatch, item_id, flag):
    item = found(monkeypatch, photo(CHANIA), depicts=depicting(CHANIA, item_id, "Q39715"))[0]
    assert flag in screen(item, providers.STRICT)


def test_depicted_items_are_asked_once_for_the_whole_page(monkeypatch):
    calls = serve(monkeypatch)
    commons.search(LAKE)
    assert [call["action"] for call in calls] == ["query", "wbgetentities"]
    assert set(calls[1]["ids"].split("|")) == {f"M{object_id}" for object_id in SHOWN}


def test_missing_structured_data_is_not_an_error(monkeypatch):
    missing = {"entities": {f"M{CHANIA}": {"id": f"M{CHANIA}", "missing": ""}}}
    assert found(monkeypatch, photo(CHANIA), depicts=missing)[0]["subjects"]


def test_categories_given_in_several_answers_are_all_read(monkeypatch):
    first = categories(photo(CHANIA), "Chania lighthouse", hidden=[])
    rest = {"pageid": first["pageid"], "categories": [{"title": "Category:Quality images", "hidden": True},
                                                      {"title": "Category:Corpses"}]}
    calls = []

    def get(url, *, hosts):
        sent = {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}
        calls.append(sent)
        if sent["action"] == "wbgetentities":
            return {"entities": {}}
        if "clcontinue" in sent:
            return {"continue": {"gsroffset": 12, "continue": "gsroffset||"}, "query": {"pages": [rest]}}
        return {"continue": {"clcontinue": "40803119|Q", "continue": "||"}, "query": {"pages": [copy.deepcopy(first)]}}

    monkeypatch.setattr(commons, "get_json", get)
    items, cursor = commons.search(LAKE)
    assert "Corpses" in items[0]["subjects"] and cursor == 2
    assert calls[1]["clcontinue"] == "40803119|Q" and calls[1]["gsrsearch"] == calls[0]["gsrsearch"]


def test_endless_categories_are_an_error(monkeypatch):
    monkeypatch.setattr(commons, "get_json", lambda url, *, hosts: {"continue": {"clcontinue": "1|Q", "continue": "||"}})
    with pytest.raises(FetchError):
        commons.search(LAKE)


# Gentle with Wikimedia


def test_calls_are_spaced(monkeypatch):
    now, waits = [100.0], []

    def wait(seconds):
        waits.append(seconds)
        now[0] += seconds

    monkeypatch.setattr(commons, "SPACING", 1.5)
    monkeypatch.setattr(commons, "monotonic", lambda: now[0])
    monkeypatch.setattr(commons, "sleep", wait)
    serve(monkeypatch)
    commons.search(LAKE)  # the search, then what its files depict
    commons.artwork(CHANIA)
    assert waits == [1.5, 1.5, 1.5]


def test_a_search_is_cached_for_a_while_but_an_import_reads_afresh(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(commons, "monotonic", lambda: now[0])
    calls = serve(monkeypatch)
    assert commons.search(LAKE) == commons.search(LAKE) and len(calls) == 2
    commons.artwork(CHANIA)
    commons.artwork(CHANIA)
    assert len(calls) == 6
    now[0] += commons.CACHE_SECONDS + 1
    commons.search(LAKE)
    assert len(calls) == 8


@pytest.mark.parametrize("refused_action", ["query", "wbgetentities"])
def test_too_many_requests_makes_only_commons_unavailable(monkeypatch, refused_action):
    serve(monkeypatch)
    answered = commons.get_json

    def get(url, *, hosts):
        if parse_qs(urlsplit(url).query)["action"] == [refused_action]:
            raise FetchError("Source returned HTTP 429", status=429)
        return answered(url, hosts=hosts)

    monkeypatch.setattr(commons, "get_json", get)

    class Other:
        FILTERS = frozenset({"work_type", "uhd"})

        def search(self, criteria, cursor):
            return [{
                "source": "nasa", "source_id": "1", "title": "Lake", "artist": "NASA", "year": "2020",
                "work_type": "photograph", "subjects": ["Lake"], "license": "PD", "width": 4000, "height": 2500,
                "thumb": "https://images-assets.nasa.gov/image/lake.jpg",
            }], None

    searcher = Searcher({"commons": commons, "nasa": Other()})
    results = searcher.search(LAKE, ["commons", "nasa"])
    assert results.status == {"commons": UNAVAILABLE, "nasa": OK}
    assert [item["source"] for item in results.items] == ["nasa"] and results.cursor["next"] == {"commons": None}
    monkeypatch.setattr(commons, "get_json", answered)  # a refusal is not cached
    assert searcher.search(LAKE, ["commons"], results.cursor).items


# Old and modern photographs


def dated(monkeypatch, taken, *topics):
    record = categories(photo(CHANIA), "Harbours in Chania", *topics)
    meta = record["imageinfo"][0]["extmetadata"]
    if taken is None:
        meta.pop("DateTimeOriginal", None)
    else:
        meta["DateTimeOriginal"] = {"value": taken}
    return found(monkeypatch, record)[0]


EXIF = ' (according to <span lang="en"><a href="https://en.wikipedia.org/wiki/Exif">Exif</a></span> data)'


@pytest.mark.parametrize("taken, expected", [
    ("2015-02-26 15:10:47", "modern"),
    ("2016-08-01", "modern"),
    ("Taken on\xa028 April 2019, 10:02" + EXIF, "modern"),
    ('1896<div style="display: none;">date QS:P571,+1896-00-00T00:00:00Z/9</div>', "old"),
    ("Taken in\xa0June 1942", "old"),
    ("March 1862", "old"),
    ("between 1935 and 1942", "old"),
    ("between 1980 and 2006", "modern"),
    ("between 1940 and 1960", None),
    (None, None),
    ("", None),
    ("circa 1950", None),
    ("before 1940", None),
    ("1920s or later", None),
    ("Uploaded 2015, original from 1905", None),
    ("Taken on\xa01 January 1904, 00:00" + EXIF, None),  # a camera clock never set
])
def test_commons_dates_give_the_era_only_when_clear(monkeypatch, taken, expected):
    assert dated(monkeypatch, taken)["era"] == expected


@pytest.mark.parametrize("category", [
    "1905 photographs", "Photographs taken in the 1930s", "Historical images of Crete", "Glass negatives",
    "Scanned photographs",
])
def test_commons_modern_date_on_what_looks_old_is_a_doubt(monkeypatch, category):
    assert dated(monkeypatch, "2015-02-26", category)["era"] is None
