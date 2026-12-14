"""The Art Institute's images: the address its API gives, the sizes it allows, and no card without a picture."""

from pathlib import Path

import pytest
from test_sources import Response, recorded
from test_web import PASSWORD, auth

from art_frames import network
from art_frames.config import Config
from art_frames.providers import Criteria, artic
from art_frames.search import Searcher
from art_frames.web import create_app

IIIF = "https://www.artic.edu/iiif/2"


def answer(monkeypatch, config=..., **fields):
    config = {"iiif_url": IIIF} if config is ... else config
    data = {**recorded("artic_objects")["16568"], **fields}
    monkeypatch.setattr(artic, "get_json", lambda *args, **kwargs: {"data": data, "config": config})


def test_image_addresses_start_with_the_iiif_url_of_the_api(monkeypatch):
    answer(monkeypatch, config={"iiif_url": "https://www.artic.edu/iiif/3/"})
    item = artic.artwork(16568)
    base = "https://www.artic.edu/iiif/3/3c27b499-af56-f0d5-93b5-a7f2f1ad5813/full/"
    assert item["thumb"] == base + "843,/0/default.jpg"
    assert item["image"] == base + "1686,/0/default.jpg"
    assert (item["width"], item["height"]) == (1686, 1619)  # of the size asked, not of the original


@pytest.mark.parametrize(
    "original, thumb, image", [(797, 600, 600), (519, 400, 400), (843, 843, 843), (1500, 843, 1200), (None, 843, 843)]
)
def test_only_allowed_widths_never_enlarged(monkeypatch, original, thumb, image):
    answer(monkeypatch, thumbnail=original and {"width": original, "height": original})
    item = artic.artwork(1)
    assert item["thumb"].endswith(f"/full/{thumb},/0/default.jpg")
    assert item["image"].endswith(f"/full/{image},/0/default.jpg")


@pytest.mark.parametrize(
    "config", [None, {}, {"iiif_url": ""}, {"iiif_url": "http://www.artic.edu/iiif/2"}, {"iiif_url": "https://example.test/iiif"}]
)
def test_a_missing_or_unapproved_iiif_url_gives_no_work(monkeypatch, config):
    answer(monkeypatch, config=config)
    with pytest.raises(ValueError):
        artic.artwork(1)


def test_no_4k_search_since_no_allowed_width_reaches_it(monkeypatch):
    monkeypatch.setattr(artic, "get_json", lambda *args, **kwargs: pytest.fail("Queried for 4K"))
    assert not artic.OFFERS_4K and artic.UNAVAILABLE is None
    assert artic.search(Criteria("Monet", uhd=True)) == ([], None)


@pytest.mark.parametrize("url", [f"{IIIF}/x", "https://api.artic.edu/api/v1/artworks/1"])
def test_requests_to_the_art_institute_name_the_client(monkeypatch, url):
    sent = []

    class Connection:
        def __init__(self, *args):
            pass

        def request(self, method, target, headers):
            sent.append(headers)

        def getresponse(self):
            return Response(200, b"ok")

        def close(self):
            pass

    monkeypatch.setattr(network, "public_address", lambda *args: "93.184.216.34")
    monkeypatch.setattr(network, "PinnedHTTPS", Connection)
    network.fetch(url)
    network.fetch("https://images.metmuseum.org/x")
    assert sent[0]["AIC-User-Agent"].startswith("ArtFrames/")
    assert "AIC-User-Agent" not in sent[1]


def test_a_result_without_a_thumbnail_is_left_out(monkeypatch):
    answer(monkeypatch)
    good = artic.artwork(16568)
    bare = {**good, "source_id": "2", "title": "Bare", "thumb": ""}
    monkeypatch.setattr(artic, "search", lambda criteria, cursor: ([bare, good], None))
    results = Searcher({"artic": artic}).search(Criteria("water"), ["artic"])
    assert [item["source_id"] for item in results.items] == ["16568"]


@pytest.fixture
def app(tmp_path):
    app = create_app(tmp_path, password=PASSWORD, testing=True)
    app.extensions["configs"].save(Config(art={"sources": ["artic"]}))
    return app


def test_the_page_takes_art_institute_thumbnails_from_this_server(app, monkeypatch):
    answer(monkeypatch)
    item = artic.artwork(16568)
    monkeypatch.setattr(artic, "search", lambda criteria, cursor: ([item], None))
    page = app.test_client().get("/discover?source=artic&q=water&uhd=0&orientation=any&reveal=1", headers=auth())
    assert b'src="/discover/thumbnail/artic?url=' in page.data
    assert b'src="https://www.artic.edu' not in page.data
    assert "https://www.artic.edu" not in page.headers["Content-Security-Policy"]
    assert b"data-no-image" in page.data  # the note shown when no thumbnail loads


def test_a_card_whose_picture_fails_is_removed():
    script = (Path(artic.__file__).parents[1] / "static" / "app.js").read_text()
    assert "[data-discovery-results]" in script and "naturalWidth" in script
