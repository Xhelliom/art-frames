"""NASA Image and Video Library: 4K landscape photographs credited to NASA alone. Recorded API responses, no network."""

import base64
import copy
import io
import json
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

import pytest
from PIL import Image

from art_frames import providers
from art_frames.config import Art
from art_frames.network import FetchError
from art_frames.providers import Criteria, nasa
from art_frames.web import create_app

RECORDED = Path(__file__).parent / "fixtures" / "providers" / "nasa.json"
LAUNCH = "KSC - SLS_03302026_Artemis II Launch wide_4"
ESA, SPACEX, UNIVERSITY = "PIA14038", "KSC-20260830-PH-SPX01_0004", "PIA19870"
GREY_MOSAIC, UNMARKED, MOSAIC = "PIA26632", "iss040e006193", "PIA23139"


def recorded():
    return json.loads(RECORDED.read_text())


def row(nasa_id=LAUNCH):
    return next(r for r in recorded()["search"]["collection"]["items"] if r["data"][0]["nasa_id"] == nasa_id)


def changed(**data):
    """The recorded launch photograph with some of its search record replaced; None removes a field."""
    result = copy.deepcopy(row())
    for key, value in data.items():
        if value is None:
            result["data"][0].pop(key, None)
        else:
            result["data"][0][key] = value
    return result


def jpeg(width=3840, height=2160, mode="RGB", orientation=None):
    stream = io.BytesIO()
    exif = Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    Image.new(mode, (width, height)).save(stream, "JPEG", exif=exif)
    return stream.getvalue()


def answer(monkeypatch, rows=None, meta=None, original=None):
    """Answer the search, metadata files and the start of originals from the recording."""
    calls, reads = [], []
    data = recorded()
    if rows is not None:
        data["search"]["collection"]["items"] = rows
    head = jpeg() if original is None else original

    def get(url, *, hosts):
        assert hosts == nasa.HOSTS and urlsplit(url).hostname in hosts and " " not in url
        parts = urlsplit(url)
        calls.append(url)
        if parts.hostname == "images-api.nasa.gov":
            wanted = parse_qs(parts.query).get("nasa_id")
            if not wanted:
                return data["search"]
            found = [r for r in data["search"]["collection"]["items"] if r["data"][0]["nasa_id"] == wanted[0]]
            return {"collection": {"items": found}}
        nasa_id = unquote(parts.path.split("/")[2])
        assert parts.path == f"/image/{quote(nasa_id)}/metadata.json"
        record = {**data["metadata"][nasa_id], **(meta or {})}
        return {key: value for key, value in record.items() if value is not None}

    def read(url, *, hosts, first=None, **kwargs):
        assert hosts == nasa.HOSTS and urlsplit(url).hostname == "images-assets.nasa.gov" and " " not in url
        assert "~orig." in url and first  # only the start of the original, before any import
        reads.append(url)
        if isinstance(head, Exception):
            raise head
        return head

    monkeypatch.setattr(nasa, "get_json", get)
    monkeypatch.setattr(nasa, "fetch", read)
    return calls, reads


def shown(monkeypatch, record=None, **kwargs):
    """The search results when the API finds only this record (the recorded launch by default)."""
    answer(monkeypatch, [record or row()], **kwargs)
    return nasa.search(Criteria("launch"))[0]


def refused(monkeypatch, record=None, **kwargs):
    """Neither shown by a search nor accepted by an import."""
    record = record or row()
    assert shown(monkeypatch, record, **kwargs) == []
    with pytest.raises(ValueError):
        nasa.artwork(record["data"][0]["nasa_id"])


def test_search_keeps_only_the_nasa_photograph_of_the_recording(monkeypatch):
    answer(monkeypatch)
    items, cursor = nasa.search(Criteria("mars"))
    assert [item["source_id"] for item in items] == [LAUNCH]
    assert cursor == 2


def test_candidate_carries_credit_size_subjects_and_the_original(monkeypatch):
    item = shown(monkeypatch)[0]
    assert item["source"] == "nasa" and item["work_type"] == "photograph" and item["license"] == "PD"
    assert (item["title"], item["artist"], item["year"]) == ("Artemis II launch", "NASA/ Sam Lott", "2026")
    assert (item["width"], item["height"]) == (3840, 2160)
    assert item["subjects"] == ["Kennedy Space Center", "Launch", "Space Launch System", "Artemis II", "Orion"]
    assert item["image"].endswith("wide_4~orig.jpg") and "%20" in item["image"] and " " not in item["image"]
    assert item["thumb"].endswith("~thumb.jpg")
    assert item["source_url"] == f"https://images.nasa.gov/details/{quote(LAUNCH)}"
    assert "NASA" in item["rights"] and "Sam Lott" in item["rights"]


def test_search_asks_for_recent_images_only(monkeypatch):
    calls, _ = answer(monkeypatch)
    nasa.search(Criteria("mars", date_begin=1900, date_end=2030), 3)
    sent = {key: values[0] for key, values in parse_qs(urlsplit(calls[0]).query).items()}
    assert sent["q"] == "mars" and sent["media_type"] == "image" and sent["page"] == "3"
    assert sent["year_start"] == "2000" and sent["year_end"] == "2030"


@pytest.mark.parametrize(
    "criteria",
    [
        Criteria("  "),
        Criteria("mars", work_type="painting"),
        Criteria("mars", orientation="portrait"),
        Criteria("apollo", date_end=1972),
    ],
)
def test_nothing_is_asked_when_nothing_could_match(monkeypatch, criteria):
    monkeypatch.setattr(nasa, "get_json", lambda *args, **kwargs: pytest.fail("Queried"))
    assert nasa.search(criteria) == ([], None)


def test_the_last_page_has_no_cursor(monkeypatch):
    monkeypatch.setattr(nasa, "get_json", lambda *args, **kwargs: {"collection": {"items": []}})
    assert nasa.search(Criteria("zzz")) == ([], None)


def test_artist_search_keeps_only_that_photographer(monkeypatch):
    answer(monkeypatch)
    assert nasa.search(Criteria("sam lott", artist=True))[0]
    assert nasa.search(Criteria("ansel adams", artist=True))[0] == []


# Third-party credits


@pytest.mark.parametrize(
    "description",
    [
        "A rocket. Photo credit - Jane Doe",
        "A rocket. Image Credit Jane Doe",
        "A rocket. Credit: NASA. Additional processing by Jane Doe",
        "A rocket. Photo credit – NASA/Jane Doe",
        "A rocket. Credit, Jane Doe",
        "A rocket. Credit Jane Doe, location: NASA",
        "A rocket. Credit for the picture: NASA",
        "A rocket. This picture is credited to Jane Doe.",
        "A rocket. Credit NASA thanks Jane Doe",
        "A rocket. Credit: NASA  / Jane Doe",
        "A rocket. Credit: NASA\n& Jane Doe",
        "A rocket. Image processing: Jane Doe",
        "A rocket. Image processing - Jane Doe",
        "A rocket. Image processing Jane Doe",
        "A rocket. Processed by NASA and Jane Doe",
        "A rocket. Color enhanced by Jane Doe",
        "A rocket. Edited by Jane Doe",
        "A rocket photographed by Jane Doe",
    ],
)
def test_unclear_credits_and_processing_attributions_are_left_out(monkeypatch, description):
    refused(monkeypatch, changed(photographer="NASA", description=description), meta={"AVAIL:Photographer": None})


@pytest.mark.parametrize(
    "description",
    [
        "A rocket. Credit: NASA",
        "A rocket. Photo credit - NASA",
        "A rocket. Image Credit NASA/JPL-Caltech",
        "A rocket. Image Credit: NASA/JPL-Caltech. The pad is in Florida.",
        "A rocket. Image processing by NASA/JPL-Caltech",
        "A rocket. Processed by NASA's Goddard Space Flight Center.",
        "A rocket photographed by NASA's chase plane",
        "A rocket processed for flight, seen at dawn.",
    ],
)
def test_clear_nasa_credits_in_the_description_pass(monkeypatch, description):
    record = changed(photographer="NASA", description=description)
    assert shown(monkeypatch, record, meta={"AVAIL:Photographer": None})



@pytest.mark.parametrize("nasa_id", [ESA, SPACEX, UNIVERSITY, GREY_MOSAIC, UNMARKED, MOSAIC])
def test_recorded_third_party_and_doubtful_images_are_left_out(monkeypatch, nasa_id):
    refused(monkeypatch, row(nasa_id))


@pytest.mark.parametrize(
    "data",
    [
        {"photographer": "NASA/Joel Kowsky"},
        {"photographer": None, "secondary_creator": "NASA/JPL-Caltech"},
        {"photographer": None, "secondary_creator": "NASA Goddard", "center": "GSFC"},
        {"photographer": "Josh Valcarcel - NASA - JSC"},
        {"photographer": None, "secondary_creator": None, "description": "A rocket lifts off. Photo credit: NASA"},
        {"description": "A rocket lifts off.  Photo Credit: (NASA/ Sam Lott)"},
    ],
)
def test_nasa_credits_pass(monkeypatch, data):
    assert shown(monkeypatch, changed(**data), meta={"AVAIL:Photographer": None, "AVAIL:SecondaryCreator": None})


@pytest.mark.parametrize(
    "data",
    [
        {"photographer": "SpaceX"},
        {"photographer": "Alex Gerst"},  # a name with nothing saying they work for NASA
        {"photographer": "NASA/SpaceX"},
        {"photographer": "ESA/NASA"},
        {"secondary_creator": "NASA, ESA, and the Hubble Heritage Team (STScI/AURA)"},
        {"secondary_creator": "NASA/JPL-Caltech/MSSS"},
        {"secondary_creator": "NASA/Freddy Willems, Amateur Astronomer"},
        {"secondary_creator": "© 2026 Jane Doe"},
        {"description": "A rocket lifts off. Credit: Sebastian Saarloos"},
        {"description": "A rocket lifts off.  Credits: NASA, ESA, J. DePasquale (STScI)"},
        {"description": "A rocket lifts off. Image courtesy of Joseph Bradley"},
        {"description": "A rocket lifts off. © Jane Doe"},
        {"description": "Copyright Jane Doe. A rocket lifts off."},
        {"description": "A rocket seen by ESA astronaut Thomas Pesquet."},
        {"description": "A rocket lifts off. Photo by Jane Doe"},
        {"photographer": None, "secondary_creator": None},  # nobody is credited
        {"center": "STScI"},
        {"center": None},
    ],
)
def test_third_party_or_missing_credits_are_left_out(monkeypatch, data):
    meta = {"AVAIL:Photographer": None, "AVAIL:SecondaryCreator": None}
    refused(monkeypatch, changed(**data), meta=meta)


@pytest.mark.parametrize(
    "meta",
    [
        {"EXIF:Artist": "Jane Doe"},
        {"IPTC:By-line": "United Launch Alliance"},
        {"XMP:Creator": ["Jane Doe"]},
        {"XMP:Credit": "ESA/Hubble"},
        {"IPTC:Credit": "SpaceX"},
        {"XMP:Source": "Roscosmos"},
        {"EXIF:Copyright": "Copyright 2017 United Launch Alliance, LLC."},
        {"IPTC:CopyrightNotice": "© Jane Doe"},
        {"XMP:Rights": "All rights reserved"},
        {"XMP:UsageTerms": "ULA has provided NASA a limited, perpetual license to use this image"},
        {"AVAIL:SecondaryCreator": "ESA"},
    ],
)
def test_the_metadata_file_can_reveal_a_third_party(monkeypatch, meta):
    refused(monkeypatch, meta=meta)


@pytest.mark.parametrize(
    "meta",
    [
        {"EXIF:Artist": "NASA/ Sam Lott", "IPTC:By-line": "Sam Lott", "XMP:Creator": ["Sam Lott"]},
        {"EXIF:Copyright": "For copyright and restrictions, refer to http://www.nasa.gov/multimedia/guidelines/index.html"},
        {"IPTC:CopyrightNotice": "(NASA/ Sam Lott)", "XMP:UsageTerms": "PAO Approved For Release"},
        {"IPTC:Source": "Digital Still Image", "AVAIL:Copyright": "None"},
    ],
)
def test_usual_nasa_metadata_passes(monkeypatch, meta):
    assert shown(monkeypatch, meta=meta)


@pytest.mark.parametrize("status", [403, 404])
def test_a_missing_metadata_file_leaves_the_image_out(monkeypatch, status):
    answer(monkeypatch, [row()])
    get = nasa.get_json

    def missing(url, *, hosts):
        if url.endswith("metadata.json"):
            raise FetchError("Source returned HTTP", status=status)
        return get(url, hosts=hosts)

    monkeypatch.setattr(nasa, "get_json", missing)
    assert nasa.search(Criteria("launch"))[0] == []


def test_an_outage_is_not_an_empty_result(monkeypatch):
    answer(monkeypatch, [row()], original=FetchError("Source returned HTTP 503", status=503))
    with pytest.raises(FetchError):
        nasa.search(Criteria("launch"))


# 4K landscape, read from the ~orig file


@pytest.mark.parametrize("size", [(3840, 2160), (3658, 2058), (7360, 4912)])
def test_the_size_is_that_of_the_original_file(monkeypatch, size):
    item = shown(monkeypatch, original=jpeg(*size))[0]
    assert (item["width"], item["height"]) == size


@pytest.mark.parametrize(
    "original",
    [
        jpeg(3657, 2160),
        jpeg(3840, 2057),
        jpeg(2160, 3840),  # portrait
        jpeg(4000, 4000),  # square
        jpeg(3840, 2160, orientation=6),  # shown upright, so portrait
        jpeg(8256, 5504),  # more pixels than the library accepts
        jpeg(mode="L"),  # black and white
        jpeg()[:20],  # unreadable
        b"",
    ],
)
def test_only_4k_landscape_colour_originals_pass(monkeypatch, original):
    refused(monkeypatch, original=original)


def test_an_original_stored_sideways_but_shown_wide_passes(monkeypatch):
    item = shown(monkeypatch, original=jpeg(2400, 4000, orientation=8))[0]
    assert (item["width"], item["height"]) == (4000, 2400)


@pytest.mark.parametrize("size", [None, "", "huge", "26 MB", "24.5 MiB", "1 GB"])
def test_an_unknown_or_too_heavy_original_is_left_out(monkeypatch, size):
    refused(monkeypatch, meta={"File:FileSize": size})


@pytest.mark.parametrize(
    "href",
    [
        None,
        "https://attacker.example/image/a/a~orig.jpg",
        "https://images-assets.nasa.gov/image/a/a~orig.tif",
        "https://images-assets.nasa.gov/image/a/a~large.jpg",
    ],
)
def test_an_image_without_an_importable_original_is_left_out(monkeypatch, href):
    record = row()
    links = [link for link in record["links"] if link["rel"] != "canonical"]
    record["links"] = links + ([{"rel": "canonical", "href": href}] if href else [])
    refused(monkeypatch, record)


def test_a_portrait_preview_spares_every_request_about_the_file(monkeypatch):
    record = row()
    for link in record["links"]:
        if link["rel"] == "preview":
            link.update(width=426, height=640)
    calls, reads = answer(monkeypatch, [record])
    assert nasa.search(Criteria("launch"))[0] == []
    assert len(calls) == 1 and not reads


# Quality and content: when in doubt, leave it out.


@pytest.mark.parametrize(
    "data",
    [
        {"title": "Artemis II launch (Artist's Concept)"},
        {"description": "This artist's concept shows a rocket."},
        {"description": "An illustration of a rocket."},
        {"description": "This mosaic of a launch pad."},
        {"description": "A false-color view of the pad."},
        {"title": "Launch pad map"},
        # seen in the real trial: a plate of several views, and an image combining two telescopes
        {"title": "Four Famous Nebulae"},
        {"description": "This new composite image of a galaxy."},
        {"title": "Annotated launch"},
        {"title": "Launch panorama"},
        {"title": "Artemis II Press Conference"},
        {"title": "Astronaut Hall of Fame 2023"},
        {"title": "Launch Software Team in Control Center"},
        {"title": "Orion inside the clean room"},
        {"title": "Official crew portrait"},
        {"title": "Blurry launch"},
        {"keywords": ["Launch", "briefing"]},
        {"keywords": ["Launch", "Apollo 11"]},
        {"keywords": ["Launch", "poster"]},
        {"description": "AS11-40 (20 July 1969) --- A launch."},
        {"date_created": "1999-12-31T00:00:00Z"},
        {"date_created": ""},
        {"keywords": []},  # no subject: the content cannot be filtered
        {"keywords": None},
        {"title": ""},
        {"media_type": "video"},
    ],
)
def test_renderings_room_shots_old_and_undescribed_images_are_left_out(monkeypatch, data):
    refused(monkeypatch, changed(**data))


def test_place_names_are_not_taken_for_room_shots(monkeypatch):
    record = changed(keywords=["Mars Science Laboratory (MSL)", "Jet Propulsion Laboratory", "Kennedy Space Center"])
    assert shown(monkeypatch, record)


def test_keywords_in_one_string_are_split(monkeypatch):
    item = shown(monkeypatch, changed(keywords=["Launch, Orion; Moon", "Launch"]))[0]
    assert item["subjects"] == ["Launch", "Orion", "Moon"]


@pytest.mark.parametrize("nasa_id", ["", "../secret", "a/b", "a?b=1", "x" * 201])
def test_a_forged_identifier_is_never_requested(monkeypatch, nasa_id):
    monkeypatch.setattr(nasa, "get_json", lambda *args, **kwargs: pytest.fail("Queried"))
    with pytest.raises(ValueError):
        nasa.artwork(nasa_id)


def test_import_of_an_unknown_image_is_refused(monkeypatch):
    answer(monkeypatch)
    with pytest.raises(ValueError):
        nasa.artwork("PIA00000")


# Registration and import


def test_contract_and_registration(monkeypatch):
    assert nasa.FILTERS == {"work_type", "orientation", "uhd"} and nasa.OFFERS_4K and nasa.UNAVAILABLE is None
    assert nasa.HOSTS == {"images-api.nasa.gov", "images-assets.nasa.gov"}
    assert providers.ADAPTERS["nasa"] is nasa and providers.PROVIDERS["nasa"] == "NASA"
    assert Art(sources=["nasa"]).sources == ["nasa"]
    assert "nasa" not in Art().sources  # opt-in
    answer(monkeypatch)
    assert providers.search("nasa", "launch").items


def test_import_revalidates_and_downloads_the_original(monkeypatch, library, image_bytes):
    calls, reads = answer(monkeypatch)
    fetched = []

    def download(url, *, hosts):
        assert hosts == nasa.HOSTS
        fetched.append(url)
        return image_bytes

    monkeypatch.setattr(providers, "fetch", download)
    item = library.get(providers.import_artwork(library, "nasa", LAUNCH))
    assert reads == fetched and "nasa_id=" in calls[0]
    assert item["source"] == "nasa" and item["title"] == "Artemis II launch" and "NASA" in item["rights"]


@pytest.mark.parametrize("nasa_id", [ESA, SPACEX, UNIVERSITY])
def test_import_refuses_what_a_search_would_not_show(monkeypatch, library, nasa_id):
    answer(monkeypatch)
    monkeypatch.setattr(providers, "fetch", lambda *args, **kwargs: pytest.fail("Unapproved image downloaded"))
    with pytest.raises(ValueError):
        providers.import_artwork(library, "nasa", nasa_id)
    assert not library.all()


def test_management_pages_may_show_nasa_thumbnails(tmp_path):
    app = create_app(tmp_path, password="correct horse battery", testing=True)
    token = base64.b64encode(b"dayframe:correct horse battery").decode()
    response = app.test_client().get("/discover", headers={"Authorization": "Basic " + token})
    policy = response.headers["Content-Security-Policy"]
    images = next(part for part in policy.split(";") if part.strip().startswith("img-src"))
    assert "https://images-assets.nasa.gov" in images.split()


# Old and modern photographs


def test_nasa_photographs_are_modern_and_no_old_one_is_asked_for(monkeypatch):
    calls, _ = answer(monkeypatch)
    assert nasa.search(Criteria("mars", era="old")) == ([], None) and calls == []
    assert [item["era"] for item in nasa.search(Criteria("mars", era="modern"))[0]] == ["modern"]
