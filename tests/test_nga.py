"""National Gallery of Art: a local index built from its open dataset. No network."""

import csv
import http.client
import io
import os
import sqlite3
import threading
from contextlib import closing
from pathlib import Path

import pytest
from PIL import Image

from art_frames import network, providers
from art_frames.network import FetchError
from art_frames.providers import Criteria, covers_4k, nga
from art_frames.search import Searcher
from art_frames.web import create_app

OBJECT_COLUMNS = ["objectid", "title", "displaydate", "beginyear", "endyear", "attribution", "classification", "subclassification"]
IMAGE_COLUMNS = ["uuid", "iiifurl", "viewtype", "sequence", "width", "height", "openaccess", "depictstmsobjectid", "maxpixels"]


def uuid(number):
    return f"00000000-0000-0000-0000-{number:012d}"


def artwork_row(number, title="Water", artist="Claude Monet", begin=1900, end=1900, kind="Painting", sub=""):
    return [number, title, f"c. {begin}", begin, end, artist, kind, sub]


def image_row(number, width=6000, height=4000, *, view="primary", sequence=0, access=1, image=None, url=None, maxpixels=""):
    image = uuid(image or number)
    return [image, url or f"https://api.nga.gov/iiif/{image}", view, sequence, width, height, access, number, maxpixels]


OBJECTS = [
    artwork_row(1, "Water Lilies", "Claude Monet", 1906, 1906),
    artwork_row(2, "Portrait by the Water", "Édouard Manet", 1870, 1875),
    artwork_row(3, "Water Street", "Alfred Stieglitz", 1915, 1915, "Photograph"),
    artwork_row(4, "Water Jug", "Anonymous", "", "", "Drawing"),
    artwork_row(5, "Water, closed", "Claude Monet"),
    artwork_row(6, "Water, other view", "Claude Monet"),
]
IMAGES = [
    image_row(1, 6000, 4000),
    image_row(2, 4000, 4200),
    image_row(3, 4500, 3000),
    image_row(4, 9000, 9500),
    image_row(5, access=0),
    image_row(6, view="alternate"),
]


TERM_COLUMNS = ["termid", "objectid", "termtype", "term"]
TERMS = [
    [1, 1, "Keyword", "Water lily"],
    [2, 1, "Theme", "landscape"],
    [3, 1, "School", "French"],  # not about what the work shows
    [4, 1, "Keyword", "Keywords"],  # the root of its type
]


def table(columns, rows):
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(columns)
    writer.writerows(rows)
    return stream.getvalue()


def dataset(objects=OBJECTS, images=IMAGES, terms=TERMS):
    files = {
        "objects.csv": table(OBJECT_COLUMNS, objects),
        "published_images.csv": table(IMAGE_COLUMNS, images),
        "objects_terms.csv": table(TERM_COLUMNS, terms),
    }

    def download(url, path, *, hosts, limit, resumes):
        assert hosts == nga.HOSTS and url.startswith(nga.DATASET)
        Path(path).write_text(files[url.rsplit("/", 1)[1]], encoding="utf-8")

    return download


@pytest.fixture(autouse=True)
def location(tmp_path, monkeypatch):
    monkeypatch.setattr(nga, "_folder", None)
    nga.use(tmp_path)
    return tmp_path / "nga"


@pytest.fixture
def index():
    nga.refresh(download=dataset())


def ids(criteria, cursor=None):
    return [item["source_id"] for item in nga.search(criteria, cursor)[0]]


def test_candidates_follow_the_contract_and_carry_their_size(index):
    items, cursor = nga.search(Criteria("water"))
    assert cursor is None
    assert [item["source_id"] for item in items] == ["1", "2", "3", "4"]  # not the closed one nor the alternate view
    first = items[0]
    assert first == {
        "source": "nga",
        "source_id": "1",
        "title": "Water Lilies",
        "artist": "Claude Monet",
        "year": "c. 1906",
        "work_type": "painting",
        "era": None,
        "subjects": ["Water lily", "landscape"],
        "license": "CC0",
        "rights": "Public domain · National Gallery of Art (CC0)",
        "source_url": "https://www.nga.gov/collection/art-object-page.1.html",
        "image": f"https://api.nga.gov/iiif/{uuid(1)}/full/3840,/0/default.jpg",
        "thumb": f"https://api.nga.gov/iiif/{uuid(1)}/full/!640,640/0/default.jpg",
        "width": 6000,
        "height": 4000,
    }
    assert [item["work_type"] for item in items] == ["painting", "painting", "photograph", None]
    assert providers.ADAPTERS["nga"] is nga
    assert nga.FILTERS == {"artist", "period", "work_type", "orientation", "uhd"}
    assert nga.OFFERS_4K and nga.UNAVAILABLE is None


@pytest.mark.parametrize(
    "criteria, expected",
    [
        (Criteria("monet", artist=True), ["1"]),
        (Criteria("edouard MANET", artist=True), ["2"]),  # accents and case do not matter
        (Criteria("lilies", artist=True), []),
        (Criteria("lilies monet"), ["1"]),  # every word, in the title or the artist
        (Criteria("water", date_begin=1910), ["3"]),
        (Criteria("water", date_end=1872), ["2"]),  # a work that spans the bound counts
        (Criteria("water", date_begin=1874, date_end=1906), ["1", "2"]),
        (Criteria("water", work_type="photograph"), ["3"]),
        (Criteria("water", work_type="painting"), ["1", "2"]),
        (Criteria("water", orientation="portrait"), ["2", "4"]),
        (Criteria("water", orientation="landscape"), ["1", "3"]),
        (Criteria("%"), []),
        (Criteria("_"), []),
        (Criteria("  "), []),
    ],
)
def test_search_by_artist_period_classification_and_orientation(index, criteria, expected):
    assert ids(criteria) == expected


def test_the_query_matches_whole_words():
    nga.refresh(download=dataset(
        [artwork_row(1, "Haystacks", "Claude Monet"), artwork_row(2, "The Toilette", "Simonet after Baudouin"),
         artwork_row(3, "Portrait", "Jean-Baptiste-Camille Corot"),
         artwork_row(4, "A Medal", "Antonello della Moneta")],
        [image_row(n) for n in (1, 2, 3, 4)],
    ))
    assert ids(Criteria("monet", artist=True)) == ["1"]
    assert ids(Criteria("haystacks monet")) == ["1"]
    assert ids(Criteria("camille corot", artist=True)) == ["3"]


def refused(number):
    with pytest.raises(ValueError):
        nga.artwork(number)
    return True


def test_only_good_4k_images_are_kept():
    sizes = {
        1: (3840, 2160), 2: (3743, 2247), 3: (6000, 6200),
        4: (3600, 2400),  # more than 5 % too small
        5: (9000, 12000),  # the image server sends at most 4096 px of height: less than 3840 px wide
        6: (10000, 2100),  # 3840 px wide leaves it far less than 2160 px high
        7: (1000, 1000),  # asking for 3840 px would only enlarge it
    }
    nga.refresh(download=dataset(
        [artwork_row(number) for number in sizes], [image_row(number, *size) for number, size in sizes.items()]
    ))
    items = nga.search(Criteria("water"))[0]
    assert [item["source_id"] for item in items] == ["1", "2", "3"] == ids(Criteria("water", uhd=True))
    assert all(covers_4k(item["width"], item["height"]) and "/full/3840,/" in item["image"] for item in items)
    assert all(refused(number) for number in (4, 5, 6, 7))


@pytest.mark.parametrize(
    "title",
    [
        "Hooked Rug (Detail)", "Silver Tankard: Details", "Quilt, détail", "Study of Moses [verso]",
        "Fame Crowning Painting [reverse]", "Study for a Lunette [recto and verso]", "Partial Sketch of a Boy",
        "Fragment of Bed Curtain", "Album Cover [back]", "Figure (back view)",
    ],
)
def test_partial_views_details_and_backs_are_left_out(library, title):
    nga.refresh(download=dataset([artwork_row(1, title), artwork_row(2, "Water")], [image_row(1), image_row(2)]))
    assert nga.search(Criteria("claude"))[0][0]["source_id"] == "2" and len(ids(Criteria("claude"))) == 1
    with pytest.raises(ValueError):
        providers.import_artwork(library, "nga", "1")


@pytest.mark.parametrize(
    "title", ["Head of a Gentleman [recto]", "A Medal [obverse]", "Woman Seen from the Back", "The Reversal", "Detailed Map"]
)
def test_fronts_and_ordinary_words_are_kept(title):
    nga.refresh(download=dataset([artwork_row(1, title)], [image_row(1)]))
    assert ids(Criteria("claude")) == ["1"]


@pytest.mark.parametrize(
    "work, images",
    [
        (artwork_row(1, sub="fragment"), [image_row(1)]),  # content
        (artwork_row(1), [image_row(1, width="")]),  # size unknown
        (artwork_row(1), [image_row(1, maxpixels=900)]),  # size restricted
        (artwork_row(1), [image_row(1, access="")]),  # licence unknown
        (artwork_row(1), [image_row(1, access=2)]),
        (artwork_row(1), [image_row(1, 6000, 4000, image=11), image_row(1, 5000, 5000, image=12)]),  # which view?
        (artwork_row(1), [image_row(1, url="https://evil.example/iiif/" + uuid(1))]),
    ],
)
def test_when_in_doubt_the_work_is_left_out(work, images):
    nga.refresh(download=dataset([work, artwork_row(2)], [*images, image_row(2)]))
    assert ids(Criteria("water")) == ["2"]
    assert refused(1)


def test_photographs_are_included_with_their_type():
    nga.refresh(download=dataset([artwork_row(1, kind="Photograph")], [image_row(1)]))
    assert [item["work_type"] for item in nga.search(Criteria("water", work_type="photograph"))[0]] == ["photograph"]


def test_pages():
    numbers = range(1, 27)
    nga.refresh(download=dataset([artwork_row(n) for n in numbers], [image_row(n) for n in numbers]))
    first, cursor = nga.search(Criteria("water"))
    assert len(first) == 12 and cursor == 2
    last, cursor = nga.search(Criteria("water"), 3)
    assert [item["source_id"] for item in last] == ["25", "26"] and cursor is None


def test_index_keeps_one_image_per_work():
    nga.refresh(download=dataset(
        [artwork_row(1)],
        [
            image_row(1, 4500, 3000, image=11), image_row(1, 9000, 6000, image=12),  # two scans of the same view
            image_row(99),  # no such work
        ],
    ))
    items = nga.search(Criteria("water"))[0]
    assert [item["source_id"] for item in items] == ["1"]
    assert uuid(12) in items[0]["image"]


def test_without_an_index_the_search_says_so():
    with pytest.raises(nga.IndexNotReady):
        nga.search(Criteria("water"))
    with pytest.raises(nga.IndexNotReady):
        nga.artwork(1)


def interrupted(url, path, *, hosts, limit, resumes):
    Path(path).write_text("half a fi", encoding="utf-8")
    raise OSError("connection reset")


@pytest.mark.parametrize(
    "download",
    [
        interrupted,
        dataset(images=[]),  # nothing usable
        dataset(objects=[]),
        lambda url, path, **_: Path(path).write_text("<html>rate limited</html>", encoding="utf-8"),
        lambda url, path, **_: Path(path).write_bytes(b"\xff\xfe\x00"),
    ],
)
def test_a_failed_refresh_keeps_the_previous_index(index, location, download):
    with pytest.raises(Exception):  # noqa: B017
        nga.refresh(download=download)
    assert ids(Criteria("lilies")) == ["1"]
    assert [path.name for path in location.iterdir()] == ["index.sqlite3"]


def test_searches_use_the_previous_index_while_a_refresh_runs(index, location):
    seen = []
    write = dataset([artwork_row(7, "New water")], [image_row(7)])

    def download(url, path, **options):
        seen.append(ids(Criteria("water")))
        write(url, path, **options)

    nga.refresh(download=download)
    assert seen == [["1", "2", "3", "4"]] * 3  # one for each file
    assert ids(Criteria("water")) == ["7"]
    assert [path.name for path in location.iterdir()] == ["index.sqlite3"]


def test_an_index_without_subjects_is_searched_but_rebuilt_at_once(index, location):
    with closing(sqlite3.connect(location / "index.sqlite3")) as db:
        db.execute("ALTER TABLE work DROP COLUMN subjects")
    assert nga.search(Criteria("lilies"))[0][0]["subjects"] == []
    assert nga.updated_at() == 0


def test_the_index_is_due_each_week_and_a_failure_waits_a_day(index):
    now = [nga.updated_at()]
    calls = []
    enabled = [True]

    def refresh():
        calls.append(now[0])
        raise OSError("offline")

    refresher = nga.Refresher(lambda: enabled[0], refresh=refresh, clock=lambda: now[0])
    assert not refresher.run_if_due()  # fresh
    now[0] += nga.WEEK
    enabled[0] = False
    assert not refresher.run_if_due()
    enabled[0] = True
    assert refresher.run_if_due() and len(calls) == 1
    now[0] += nga.DAY - 1
    assert not refresher.run_if_due()
    now[0] += 1
    assert refresher.run_if_due() and len(calls) == 2
    assert ids(Criteria("lilies")) == ["1"]


def test_a_missing_index_is_due_at_once():
    calls = []
    nga.Refresher(lambda: True, refresh=lambda: calls.append(1)).run_if_due()
    assert calls == [1]


def test_the_refresh_runs_on_its_own_thread():
    started, release = threading.Event(), threading.Event()

    def refresh():
        started.set()
        release.wait(5)

    refresher = nga.Refresher(lambda: True, refresh=refresh, delay=0)
    refresher.start()
    try:
        assert started.wait(5)  # start() returned while the refresh is still running
        assert refresher.thread.daemon and refresher.thread.is_alive()
    finally:
        release.set()
        refresher.stop()
        refresher.thread.join(5)
    assert not refresher.thread.is_alive()


def test_import_downloads_the_3840_px_image(index, monkeypatch, library):
    stream = io.BytesIO()
    Image.new("RGB", (3840, 2560)).save(stream, "JPEG")
    calls = []

    def fetch(url, *, hosts):
        calls.append((url, hosts))
        return stream.getvalue()

    monkeypatch.setattr(providers, "fetch", fetch)
    art_id = providers.import_artwork(library, "nga", "1")
    assert calls == [(f"https://api.nga.gov/iiif/{uuid(1)}/full/3840,/0/default.jpg", nga.HOSTS)]
    art = library.get(art_id)
    assert (art["source"], art["source_id"], art["artist"]) == ("nga", "1", "Claude Monet")
    assert art["rights"].endswith("(CC0)")
    with Image.open(library.path_for(art_id, "original")) as image:
        assert image.size == (3840, 2560)


@pytest.mark.parametrize("object_id", ["5", "999", "0", "abc"])
def test_import_refuses_a_work_that_is_not_in_the_index(index, library, object_id):
    with pytest.raises(ValueError):
        providers.import_artwork(library, "nga", object_id)


def test_find_art_offers_the_gallery_once_enabled(tmp_path):
    app = create_app(tmp_path, demo=True, testing=True)
    configs = app.extensions["configs"]
    config = configs.load()
    assert "nga" in config.art.sources  # on by default since 2026-12-06 (it downloads about 175 MB a week)
    config.art.sources = ["nga"]
    configs.save(config)
    client = app.test_client()
    page = client.get("/discover?source=nga&q=water")
    assert "still downloading" in page.get_data(as_text=True)
    assert "nga.gov" not in page.headers["Content-Security-Policy"]
    nga.refresh(download=dataset())
    assert "Water Lilies" in client.get("/discover?source=nga&q=water").get_data(as_text=True)


class Response:
    def __init__(self, body, length):
        self.status, self.stream, self.length_header = 200, io.BytesIO(body), length

    def getheader(self, name):
        return self.length_header if name == "Content-Length" else None

    def read(self, amount=-1):
        return self.stream.read(amount)


@pytest.mark.parametrize(
    "body, length, limit, error",
    [
        (b"x" * 3_000_000, "3000000", 4_000_000, None),
        (b"x" * 100, "200", 4_000_000, "incomplete"),  # the connection closed early
        (b"x" * 100, "100", 50, "size limit"),
        (b"x" * 100, None, 50, "size limit"),
    ],
)
def test_download_streams_to_a_file_and_checks_its_size(monkeypatch, tmp_path, body, length, limit, error):
    class Connection:
        def __init__(self, *args):
            pass

        def request(self, *args, **kwargs):
            pass

        def getresponse(self):
            return Response(body, length)

        def close(self):
            pass

    monkeypatch.setattr(network, "PinnedHTTPS", Connection)
    monkeypatch.setattr(network, "public_address", lambda *args: "192.0.2.10")
    target = tmp_path / "file"
    if error:
        with pytest.raises(FetchError, match=error):
            network.download("https://example.org/a", target, hosts={"example.org"}, limit=limit)
    else:
        network.download("https://example.org/a", target, hosts={"example.org"}, limit=limit)
        assert target.read_bytes() == body


# Old and modern photographs


@pytest.mark.parametrize("begin, end, expected", [
    (1915, 1915, "old"), (1960, 1960, "modern"), (1948, 1952, None), ("", "", None),
])
def test_the_nga_index_gives_the_era(begin, end, expected):
    nga.refresh(download=dataset([artwork_row(1, "Water", begin=begin, end=end, kind="Photograph")], [image_row(1)]))
    assert nga.artwork(1)["era"] == expected
    for era in providers.ERAS:
        found = Searcher({"nga": nga}).search(Criteria("water", era=era), ["nga"], reveal=True).items
        assert [item["era"] for item in found] == ([era] if era == expected else [])


def subject_dataset():
    objects = [artwork_row(1, "Morning at the Pond", "Claude Monet"), artwork_row(2, "Pond", "Claude Monet"),
               artwork_row(3, "Calm Harbor", "Claude Monet")]
    terms = [[1, 1, "Keyword", "water lily"], [2, 1, "Theme", "still life"], [3, 2, "Keyword", "flowers"],
             [4, 3, "Keyword", "Boats"], [5, 3, "School", "flowers"]]  # a school is not a subject
    return dataset(objects, [image_row(n) for n in (1, 2, 3)], terms)


def test_the_query_also_searches_the_subjects():
    nga.refresh(download=subject_dataset())
    assert ids(Criteria("flowers")) == ["2"]  # not by its title: by its subject
    assert ids(Criteria("still life")) == ["1"]
    assert ids(Criteria("water lily")) == ["1"]
    assert ids(Criteria("pond still")) == ["1"]  # a word of the title and a word of the subjects
    assert ids(Criteria("boats")) == ["3"]


def test_subjects_are_matched_as_whole_words_without_accents_or_case():
    nga.refresh(download=subject_dataset())
    assert ids(Criteria("flower")) == []
    assert ids(Criteria("STILL  Life")) == ["1"]
    assert ids(Criteria("lil")) == []


def test_an_artist_search_does_not_look_in_the_subjects():
    nga.refresh(download=subject_dataset())
    assert ids(Criteria("flowers", artist=True)) == []


def test_an_index_built_before_subjects_could_be_searched_is_rebuilt_at_once(index, location):
    with closing(sqlite3.connect(location / "index.sqlite3")) as db:
        db.execute("ALTER TABLE work DROP COLUMN subject_text")
    assert nga.updated_at() == 0
    assert ids(Criteria("water")) == ["1", "2", "3", "4"]  # still searched by title and artist until rebuilt


# Thumbnails: the browser never asks the museum


def jpeg():
    stream = io.BytesIO()
    Image.new("RGB", (640, 427), "navy").save(stream, "JPEG")
    return stream.getvalue()


@pytest.fixture
def gallery_app(tmp_path):
    app = create_app(tmp_path, demo=True, testing=True)
    app.extensions["configs"].mutate(lambda raw: raw.setdefault("art", {}).update(sources=["nga"]))
    nga.refresh(download=dataset())
    return app


def test_find_art_takes_gallery_thumbnails_from_this_server(gallery_app, monkeypatch):
    monkeypatch.setattr(nga, "fetch", lambda *args, **kwargs: pytest.fail("Fetched while drawing the page"))
    text = gallery_app.test_client().get("/discover?source=nga&q=water").get_data(as_text=True)
    assert 'src="/discover/thumbnail/nga/1' in text
    assert "api.nga.gov" not in text
    assert 'name="only" value="nga:1"' in text


def test_a_gallery_thumbnail_is_fetched_once_and_kept_on_disk(gallery_app, location, monkeypatch):
    asked, picture = [], jpeg()
    monkeypatch.setattr(nga, "fetch", lambda url, **kwargs: asked.append((url, kwargs["hosts"])) or picture)
    client = gallery_app.test_client()
    for _ in range(2):
        response = client.get("/discover/thumbnail/nga/1")
        assert response.status_code == 200 and response.mimetype == "image/jpeg" and response.data == picture
        assert response.headers["Cache-Control"] == "private, max-age=86400"
    assert asked == [(f"https://api.nga.gov/iiif/{uuid(1)}/full/!640,640/0/default.jpg", {"api.nga.gov"})]
    assert [path.read_bytes() for path in (location / "thumbs").iterdir()] == [picture]


def test_the_oldest_gallery_thumbnails_leave_the_disk(index, location, monkeypatch):
    monkeypatch.setattr(nga, "fetch", lambda url, **kwargs: jpeg())
    monkeypatch.setattr(nga, "THUMBS_KEPT", 2)
    for number, object_id in enumerate((1, 2, 3)):
        nga.thumbnail(object_id)
        os.utime(location / "thumbs" / f"{uuid(object_id)}.jpg", (number, number))
    assert sorted(path.stem for path in (location / "thumbs").iterdir()) == [uuid(2), uuid(3)]


@pytest.mark.parametrize("outcome", [
    FetchError("Source returned HTTP 403", status=403),  # a challenge, answered as a refusal
    b"<!DOCTYPE html><title>Just a moment...</title>",  # or as a page
    jpeg()[:200],
    http.client.IncompleteRead(b""),
    TimeoutError(),
])
def test_an_unavailable_gallery_thumbnail_shows_a_neutral_picture(gallery_app, location, monkeypatch, outcome):
    asked = []

    def fetch(url, **kwargs):
        asked.append(url)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(nga, "fetch", fetch)
    client = gallery_app.test_client()
    response = client.get("/discover/thumbnail/nga/1")
    assert response.status_code == 200 and response.mimetype == "image/svg+xml"
    assert "Preview unavailable" in response.get_data(as_text=True)
    assert response.headers["Cache-Control"] == "no-store"  # asked again next time
    assert len(asked) == 1 and not list(location.glob("thumbs/*"))
    french = client.get("/discover/thumbnail/nga/1", headers={"Accept-Language": "fr"})
    assert "Aperçu indisponible" in french.get_data(as_text=True)


def test_a_work_outside_the_index_has_no_preview_and_is_not_asked(gallery_app, monkeypatch):
    monkeypatch.setattr(nga, "fetch", lambda *args, **kwargs: pytest.fail("Fetched"))
    response = gallery_app.test_client().get("/discover/thumbnail/nga/999")
    assert response.status_code == 200 and "Preview unavailable" in response.get_data(as_text=True)
