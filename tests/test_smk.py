"""SMK, Statens Museum for Kunst (Denmark): public-domain works in 4K through IIIF. Recorded responses, no network."""

import copy
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from art_frames import providers
from art_frames.network import FetchError
from art_frames.providers import Criteria, covers_4k, smk
from art_frames.providers.base import STRICT
from art_frames.providers.content import screen
from art_frames.web import create_app

RECORDED = json.loads((Path(__file__).parent / "fixtures" / "providers" / "smk.json").read_text())
BIG = "KMS9113"  # a landscape painting, 7302 × 5259
SMALL = "KMS8575"  # a painting of 1600 px
PHOTO = "KKS2004-91"  # a photograph of 1776 px
IIIF = "https://iip.smk.dk/iiif/jp2/h415pg40w_kms9113.tif.jp2"


def record(number=BIG, **changes):
    row = copy.deepcopy(next(r for r in RECORDED["items"] if r["object_number"] == number))
    row.update(changes)
    return row


def replay(monkeypatch, rows=None, found=40):
    calls = []

    def get(url, *, hosts):
        assert hosts == smk.HOSTS and urlsplit(url).hostname in hosts
        calls.append(url)
        parts = urlsplit(url)
        if parts.path.rstrip("/").endswith("search"):
            return {"items": rows if rows is not None else RECORDED["items"], "found": found}
        number = parse_qs(parts.query)["object_number"][0]
        return {"items": [r for r in (rows if rows is not None else RECORDED["items"]) if r["object_number"] == number]}

    monkeypatch.setattr(smk, "get_json", get)
    return calls


def query(url):
    return {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}


def test_smk_is_a_provider_without_a_key(configs):
    assert providers.ADAPTERS["smk"] is smk and providers.PROVIDERS["smk"] == "Statens Museum for Kunst"
    assert providers.COLLECTIONS["smk"].startswith("https://open.smk.dk/")
    assert not providers.needs_key("smk") and providers.usable("smk")
    assert smk.HOSTS == {"api.smk.dk", "iip.smk.dk", "iip-thumb.smk.dk"}
    assert set(smk.OFFERS) == {"painting", "photograph"} and smk.OFFERS_4K and smk.UNAVAILABLE is None
    assert type(configs.load().art)(sources=["smk"]).sources == ["smk"]
    assert "smk" not in configs.load().art.sources  # off until the household turns it on


def test_the_image_hosts_are_in_the_csp(tmp_path):
    csp = create_app(tmp_path, password="correct horse battery", testing=True).test_client().get("/login").headers["Content-Security-Policy"]
    assert "https://iip-thumb.smk.dk" in csp and "https://iip.smk.dk" in csp


def test_candidate_follows_the_contract(monkeypatch):
    replay(monkeypatch)
    item = smk.artwork(BIG)
    assert item["source"] == "smk" and item["source_id"] == BIG
    assert item["work_type"] == "painting" and item["era"] is None
    assert item["license"] == "PD" and "Statens Museum for Kunst" in item["rights"]
    assert item["source_url"] == "https://open.smk.dk/artwork/image/KMS9113"
    assert item["title"] and item["artist"] == "Marie Henriques" and item["year"] == "1891"
    # Just enough pixels for 4K, never the 7302 px original.
    assert (item["width"], item["height"]) == (3840, 2765)
    assert item["image"] == f"{IIIF}/full/3840,2765/0/default.jpg"
    assert item["thumb"].startswith("https://iip-thumb.smk.dk/") and covers_4k(item["width"], item["height"])


def test_search_asks_for_public_domain_paintings_with_an_image_and_keeps_the_4k_ones(monkeypatch):
    calls = replay(monkeypatch)
    items, cursor = smk.search(Criteria("landscape"))
    asked = query(calls[0])
    assert asked["keys"] == "landscape" and asked["rows"] == "12" and asked["offset"] == "0"
    assert asked["filters"] == "[has_image:true],[public_domain:true],[object_names:Painting]"
    assert [i["source_id"] for i in items] == [BIG, "KMSsp430"]  # the 1600 px painting and the photograph are out
    assert cursor == 2


def test_photographs_are_asked_for_only_when_the_search_says_so(monkeypatch):
    calls = replay(monkeypatch, [record(PHOTO, image_width=5000, image_height=6500)], found=1)
    items, cursor = smk.search(Criteria("portrait", work_type="photograph"))
    assert query(calls[0])["filters"].endswith("[object_names:Photograph]") and cursor is None
    assert [(i["work_type"], i["width"] >= 3840 or i["height"] >= 3840) for i in items] == [("photograph", True)]


def test_pages_follow_the_offset(monkeypatch):
    calls = replay(monkeypatch, found=30)
    _, cursor = smk.search(Criteria("sea"), 2)
    assert query(calls[0])["offset"] == "12" and cursor == 3
    _, cursor = smk.search(Criteria("sea"), 3)
    assert cursor is None


def test_blank_queries_ask_nothing(monkeypatch):
    monkeypatch.setattr(smk, "get_json", lambda *a, **k: pytest.fail("Queried"))
    assert smk.search(Criteria("  ")) == ([], None)


@pytest.mark.parametrize(
    "changes",
    [
        {"public_domain": False},
        {"rights": "https://rightsstatements.org/vocab/InC/1.0/"},
        {"rights": ""},
        {"has_image": False},
        {"image_iiif_id": None},
        {"image_iiif_id": "https://example.org/iiif/x.jp2"},
        {"image_iiif_id": "https://iip.smk.dk.evil.example/iiif/x.jp2"},
        {"image_width": 3000, "image_height": 2000},
        {"image_width": None},
        {"image_thumbnail": "https://example.org/t.jpg"},
        {"object_names": [{"name": "Sculpture"}]},
    ],
)
def test_a_doubtful_record_is_left_out(monkeypatch, changes):
    replay(monkeypatch, [record(**changes)])
    with pytest.raises(ValueError):
        smk.artwork(BIG)
    assert smk.search(Criteria("x"))[0] == []


def test_a_long_side_of_3840_is_enough_and_only_that(monkeypatch):
    replay(monkeypatch, [record(image_width=3840, image_height=1200)])
    item = smk.artwork(BIG)
    assert (item["width"], item["height"]) == (3840, 1200)
    replay(monkeypatch, [record(image_width=3839, image_height=3839)])
    with pytest.raises(ValueError):
        smk.artwork(BIG)


def test_the_artist_and_the_period_are_left_to_the_caller(monkeypatch):
    calls = replay(monkeypatch)
    smk.search(Criteria("Marie Henriques", artist=True, date_begin=1800, date_end=1900))
    assert query(calls[0])["keys"] == "Marie Henriques"
    assert smk.FILTERS == {"work_type"}


def test_subjects_come_from_the_description_and_a_work_without_any_is_a_doubt(monkeypatch):
    described = record(content_description=["A woman reads a letter by the window."])
    replay(monkeypatch, [described])
    item = smk.artwork(BIG)
    assert item["subjects"] == ["A woman reads a letter by the window."] and screen(item, STRICT) == ()
    replay(monkeypatch)
    assert smk.artwork(BIG)["subjects"] == [] and "content" in screen(smk.artwork(BIG), STRICT)


def test_the_content_filter_reads_the_description(monkeypatch):
    replay(monkeypatch, [record(content_description=["A naked woman bathing."])])
    assert "nudity" in screen(smk.artwork(BIG), STRICT)


@pytest.mark.parametrize("object_id", ["", "../KMS1", "KMS1?x=1", "KMS 1", "KMS1/"])
def test_only_smk_object_numbers_are_asked(monkeypatch, object_id):
    monkeypatch.setattr(smk, "get_json", lambda *a, **k: pytest.fail("Queried"))
    with pytest.raises(ValueError):
        smk.artwork(object_id)


def test_the_record_must_be_the_one_asked_for(monkeypatch):
    replay(monkeypatch, [record(BIG)])
    monkeypatch.setattr(smk, "get_json", lambda *a, **k: {"items": [record(BIG)]})
    with pytest.raises(ValueError):
        smk.artwork("KMS1")


def test_a_museum_that_cannot_be_reached_is_an_error(monkeypatch):
    def get(url, *, hosts):
        raise FetchError("down")

    monkeypatch.setattr(smk, "get_json", get)
    with pytest.raises(FetchError):
        smk.search(Criteria("sea"))


def test_import_revalidates_and_downloads_the_4k_image(monkeypatch, library, image_bytes):
    replay(monkeypatch, [record(content_description=["A quiet room."])])
    asked = []

    def download(url, *, hosts):
        asked.append((url, hosts))
        return image_bytes

    monkeypatch.setattr(providers, "fetch", download)
    entry = providers.import_artwork(library, "smk", BIG)
    assert asked == [(f"{IIIF}/full/3840,2765/0/default.jpg", smk.HOSTS)]
    assert entry
