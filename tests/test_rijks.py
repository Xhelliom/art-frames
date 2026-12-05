"""The Rijksmuseum adapter, replayed from recorded Linked Art and IIIF responses. No network."""

import json
import threading
import time
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from art_frames import library as library_module
from art_frames import providers
from art_frames.network import FetchError
from art_frames.providers import Criteria, content, rijks
from art_frames.web import create_app

RECORDS = json.loads((Path(__file__).parent / "fixtures" / "providers" / "rijks_records.json").read_text())
NIGHT_WATCH, MISTY_SEA, PHOTOGRAPH, IN_COPYRIGHT = "200107928", "200100988", "200100950", "200496110"
PDM_PHOTOGRAPH, IN_COPYRIGHT_PHOTOGRAPH = "200354709", "200400322"


def uri(object_id):
    return f"https://id.rijksmuseum.nl/{object_id}"


def listing(ids, next_url=None):
    page = {"orderedItems": [{"id": uri(i), "type": "HumanMadeObject"} for i in ids]}
    if next_url:
        page["next"] = {"id": next_url, "type": "OrderedCollectionPage"}
    return page


def query(url):
    return {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}


@pytest.fixture(autouse=True)
def empty_cache():
    rijks.clear_cache()
    yield
    rijks.clear_cache()


def replay(monkeypatch, search=None):
    """Answer from the recorded responses; `search(url)` answers the collection search."""
    calls = []

    def get(url, *, hosts):
        assert hosts == rijks.HOSTS and urlsplit(url).hostname in hosts
        calls.append(url)
        if "/search/collection" in url:
            return search(url) if search else RECORDS["search"]
        return json.loads(json.dumps(RECORDS[url]))

    monkeypatch.setattr(rijks, "get_json", get)
    return calls


def searches(calls):
    return [query(url) for url in calls if "/search/collection" in url]


def test_rijksmuseum_is_a_provider_without_a_key(configs):
    assert providers.ADAPTERS["rijks"] is rijks and providers.PROVIDERS["rijks"] == "Rijksmuseum"
    assert rijks.FILTERS == {"artist", "period", "work_type"}
    assert rijks.OFFERS_4K and rijks.UNAVAILABLE is None
    cfg = configs.load()
    assert type(cfg.art)(sources=["rijks"]).sources == ["rijks"]


def test_candidates_follow_the_contract_with_sizes_from_info_json(monkeypatch):
    calls = replay(monkeypatch)
    items, cursor = rijks.search(Criteria("night"))
    assert cursor is None
    assert [item["source_id"] for item in items] == [NIGHT_WATCH, MISTY_SEA]  # the third is in copyright
    first = items[0]
    assert first == {
        "source": "rijks",
        "source_id": NIGHT_WATCH,
        "title": "The Night Watch Militia Company of District II under the Command of Captain Frans Banninck Cocq",
        "artist": "Rembrandt van Rijn",
        "year": "1642",
        "work_type": "painting",
        "era": None,
        "subjects": [
            "Iconclass 45D12: war",
            "Iconclass 31D11222",
            "Iconclass 48C7341",
            "Iconclass 45C1: war",
            "Iconclass 45(+26): war",
            "Iconclass 34B11",
        ],
        "license": "PD",
        "rights": "Public domain · Rijksmuseum",
        "source_url": uri(NIGHT_WATCH),
        "image": "https://iiif.micr.io/PJEZO/full/3840,3187/0/default.jpg",
        "thumb": "https://iiif.micr.io/PJEZO/full/!640,640/0/default.jpg",
        "width": 3840,  # the size imported, from a 14645×12158 original
        "height": 3187,
    }
    assert "https://iiif.micr.io/PJEZO/info.json" in calls
    assert providers.covers_4k(items[1]["width"], items[1]["height"])


def test_the_licence_of_the_work_decides_not_that_of_its_record(monkeypatch):
    # The in-copyright record also carries a CC0 notice, for its metadata only.
    calls = replay(monkeypatch)
    with pytest.raises(ValueError, match="public-domain"):
        rijks.artwork(IN_COPYRIGHT)
    assert not any("micr.io" in url for url in calls)


@pytest.mark.parametrize(
    "licence, expected",
    [("publicdomain/zero/1.0/", "CC0"), ("licenses/by/4.0/", None), (None, None)],
)
def test_only_cc0_and_public_domain_are_accepted(monkeypatch, licence, expected):
    replay(monkeypatch)
    replayed = rijks.get_json

    def get(url, *, hosts):
        data = replayed(url, hosts=hosts)
        if data.get("type") == "VisualItem":
            right = [{"id": f"https://creativecommons.org/{licence}"}] if licence else []
            data["subject_to"] = [{"type": "Right", "classified_as": right}]
        return data

    monkeypatch.setattr(rijks, "get_json", get)
    if expected:
        assert rijks.artwork(NIGHT_WATCH)["license"] == expected
    else:
        with pytest.raises(ValueError):
            rijks.artwork(NIGHT_WATCH)


def test_photograph_type_and_attributed_maker(monkeypatch):
    replay(monkeypatch)
    item = rijks.artwork(PHOTOGRAPH)
    assert item["work_type"] == "photograph" and item["year"] == "1913"
    assert item["license"] == "PD" and item["subjects"] == ["Iconclass 41D132"]
    assert "Séeberger" in item["artist"]


def depicting(monkeypatch, *subjects):
    """The work's image carries these subject entries."""
    replay(monkeypatch)
    replayed = rijks.get_json

    def get(url, *, hosts):
        data = replayed(url, hosts=hosts)
        if data.get("type") == "VisualItem":
            data["represents_instance_of_type"] = list(subjects)
        return data

    monkeypatch.setattr(rijks, "get_json", get)


def iconclass(code):
    return {"id": "x", "type": "Type", "equivalent": [{"id": f"https://iconclass.org/{code}", "type": "Type"}]}


@pytest.mark.parametrize(
    "code, flags",
    [
        ("31A", ("nudity",)),  # the (nude) human figure
        ("31AA14", ("nudity",)),  # academic nude, female
        ("31A%28%2B89%29", ("nudity",)),  # with the key "nude human being"
        ("31A22362", ("nudity",)),
        ("31AA22623", ("nudity",)),
        ("41D92", ("nudity",)),  # undressed
        ("48B1242", ("nudity",)),  # nude model
        ("45H3", ("violence",)),  # battle
        ("45%28%2B26%29", ("violence",)),
        ("31A235", ()),  # a sitting figure
        ("31A71", ()),  # a man
        ("25H133", ()),
        ("48C7341", ()),
    ],
)
def test_iconclass_codes_tell_the_content_filter_about_nudes_and_war(monkeypatch, code, flags):
    depicting(monkeypatch, iconclass(code))
    item = rijks.artwork(MISTY_SEA)
    assert item["subjects"][0].startswith(f"Iconclass {unquote(code)}")
    assert content.flags({**item, "title": ""}) == flags


def test_only_iconclass_codes_become_subjects(monkeypatch):
    other = {"id": "x", "equivalent": [{"id": "http://vocab.getty.edu/aat/300015636"}]}
    depicting(monkeypatch, other, {"id": "y"}, iconclass("25H133"), iconclass("25H133"))
    assert rijks.artwork(MISTY_SEA)["subjects"] == ["Iconclass 25H133"]
    depicting(monkeypatch)
    assert rijks.artwork(MISTY_SEA)["subjects"] == []  # none: the content filter keeps its doubt


def test_a_small_image_is_never_enlarged(monkeypatch):
    replay(monkeypatch)
    replayed = rijks.get_json

    def get(url, *, hosts):
        data = replayed(url, hosts=hosts)
        return {**data, "width": 2000, "height": 1500} if url.endswith("info.json") else data

    monkeypatch.setattr(rijks, "get_json", get)
    assert rijks.artwork(NIGHT_WATCH)["image"] == "https://iiif.micr.io/PJEZO/full/max/0/default.jpg"


@pytest.mark.parametrize(
    "address",
    ["https://attacker.example/x/full/max/0/default.jpg", "https://iiif.micr.io/a/../b/full/max/0/default.jpg"],
)
def test_an_unexpected_image_address_is_refused(monkeypatch, address):
    replay(monkeypatch)
    replayed = rijks.get_json

    def get(url, *, hosts):
        data = replayed(url, hosts=hosts)
        if data.get("type") == "DigitalObject":
            data["access_point"] = [{"id": address}]
        return data

    monkeypatch.setattr(rijks, "get_json", get)
    with pytest.raises(ValueError):
        rijks.artwork(NIGHT_WATCH)


def sized(monkeypatch, width, height):
    """The size the import asks for, from an original of this size (None: the whole original)."""
    replay(monkeypatch)
    replayed = rijks.get_json

    def get(url, *, hosts):
        data = replayed(url, hosts=hosts)
        return {**data, "width": width, "height": height} if url.endswith("info.json") else data

    monkeypatch.setattr(rijks, "get_json", get)
    item = rijks.artwork(NIGHT_WATCH)
    wanted = item["image"].split("/full/")[1].split("/")[0]
    size = None if wanted == "max" else tuple(int(side) for side in wanted.split(","))
    assert (item["width"], item["height"]) == (size or (width, height))  # what an import really gets
    return size


@pytest.mark.parametrize(
    "original, wanted",
    [
        ((5000, 7000), (3803, 5324)),  # portrait: 3840 wide would pass maxArea, so a little under
        ((5000, 6000), (3840, 4608)),  # portrait
        ((12000, 3400), (7623, 2160)),  # very wide: 2160 high
        ((7680, 4320), (3840, 2160)),
        ((3805, 5000), None),  # already within every limit: never enlarged
    ],
)
def test_an_original_that_covers_4k_still_covers_it_once_imported(monkeypatch, original, wanted):
    assert providers.covers_4k(*original)
    size = sized(monkeypatch, *original)
    assert size == wanted
    width, height = size or original
    assert providers.covers_4k(width, height)
    assert width <= original[0] and height <= original[1]
    assert width * height <= 20_250_000 and max(width, height) <= library_module.MAX_SIDE


@pytest.mark.parametrize("original", [(11287, 17668), (20000, 3000)])
def test_a_shape_too_long_for_the_limits_is_imported_as_large_as_they_allow(monkeypatch, original):
    width, height = sized(monkeypatch, *original)
    assert width * height <= 20_250_000 and max(width, height) <= library_module.MAX_SIDE
    assert width * height > 20_200_000 or max(width, height) == library_module.MAX_SIDE
    assert not providers.covers_4k(width, height)  # no whole-picture size can: see the module's notes


def test_a_long_original_that_covers_4k_does_not_claim_it_once_reduced(monkeypatch):
    assert providers.covers_4k(20000, 4000)
    assert sized(monkeypatch, 20000, 4000) == (7680, 1536)  # announced as such, checked by sized()
    assert not providers.covers_4k(7680, 1536)


# Search criteria


def test_empty_query_asks_nothing(monkeypatch):
    monkeypatch.setattr(rijks, "get_json", lambda *args, **kwargs: pytest.fail("Queried"))
    assert rijks.search(Criteria("  ")) == ([], None)


@pytest.mark.parametrize(
    "criteria, expected",
    [
        (Criteria("windmill"), {"title": "windmill", "type": "painting", "imageAvailable": "true"}),
        (
            Criteria("Rembrandt van Rijn", artist=True),
            {"creator": "Rembrandt van Rijn", "type": "painting", "imageAvailable": "true"},
        ),
        (Criteria("sea", work_type="painting"), {"title": "sea", "type": "painting", "imageAvailable": "true"}),
        (Criteria("sea", work_type="photograph"), {"title": "sea", "type": "photograph", "imageAvailable": "true"}),
    ],
)
def test_artist_title_and_type_are_sent_to_the_api(monkeypatch, criteria, expected):
    calls = replay(monkeypatch, search=lambda url: listing([]))
    assert rijks.search(criteria) == ([], None)
    assert searches(calls) == [expected]


@pytest.mark.parametrize(
    "begin, end, dates",
    [
        (1642, 1642, ["1642"]),
        (1885, 1895, [str(year) for year in range(1885, 1896)]),
        (1598, 1801, ["1598", "1599", "16??", "17??", "1800", "1801"]),  # long periods: whole centuries
        (None, 250, ["00??", "01??", *[str(year) for year in range(200, 251)]]),
    ],
)
def test_period_is_sent_as_the_dates_the_api_understands(monkeypatch, begin, end, dates):
    calls = replay(monkeypatch, search=lambda url: listing([]))
    rijks.search(Criteria("Rembrandt", artist=True, date_begin=begin, date_end=end))
    sent = searches(calls)
    assert sorted(item["creationDate"] for item in sent) == sorted(dates)
    assert all(item["creator"] == "Rembrandt" for item in sent)


def test_an_open_ended_period_reaches_the_present(monkeypatch):
    calls = replay(monkeypatch, search=lambda url: listing([]))
    rijks.search(Criteria("sea", date_begin=1998))
    sent = sorted(item["creationDate"] for item in searches(calls))
    assert sent == [str(year) for year in range(1998, date.today().year + 1)]


def test_an_impossible_period_asks_nothing(monkeypatch):
    monkeypatch.setattr(rijks, "get_json", lambda *args, **kwargs: pytest.fail("Queried"))
    assert rijks.search(Criteria("sea", date_begin=1900, date_end=1800)) == ([], None)


def test_period_results_are_chronological_without_duplicates(monkeypatch):
    by_year = {"1642": [NIGHT_WATCH], "1643": [NIGHT_WATCH, MISTY_SEA]}
    replay(monkeypatch, search=lambda url: listing(by_year[query(url)["creationDate"]]))
    items, cursor = rijks.search(Criteria("x", date_begin=1642, date_end=1643))
    assert [item["source_id"] for item in items] == [NIGHT_WATCH, MISTY_SEA] and cursor is None


# Pages


def many(monkeypatch, search):
    """Pages of many works: every object resolves at once to its own ID."""
    calls = replay(monkeypatch, search=search)
    monkeypatch.setattr(rijks, "_record", lambda object_id: {"source_id": object_id, "work_type": "painting"})
    return calls


def test_pages_follow_the_next_link(monkeypatch):
    second = "https://data.rijksmuseum.nl/search/collection?type=painting&pageToken=abc"
    first_ids = [str(i) for i in range(1, 101)]
    second_ids = [str(i) for i in range(101, 111)]

    def search(url):
        return listing(second_ids) if url == second else listing(first_ids, second)

    calls = many(monkeypatch, search)
    items, cursor = rijks.search(Criteria("sea"))
    assert [item["source_id"] for item in items] == first_ids[:12] and cursor == 2
    assert second not in calls
    items, cursor = rijks.search(Criteria("sea"), 9)  # works 97 to 108 straddle the two listings
    assert [item["source_id"] for item in items] == [str(i) for i in range(97, 109)] and cursor == 10
    items, cursor = rijks.search(Criteria("sea"), 10)
    assert [item["source_id"] for item in items] == ["109", "110"] and cursor is None
    assert len(searches(calls)) == 2  # each listing is read once


# Parallel resolution and cache


def test_a_page_is_resolved_in_parallel_within_a_bound(monkeypatch):
    ids = [str(i) for i in range(1, 13)]
    replay(monkeypatch, search=lambda url: listing(ids))
    lock, running, peak = threading.Lock(), [0], [0]

    def record(object_id):
        with lock:
            running[0] += 1
            peak[0] = max(peak[0], running[0])
        time.sleep(0.05)
        with lock:
            running[0] -= 1
        return {"source_id": object_id, "work_type": "painting"}

    monkeypatch.setattr(rijks, "_record", record)
    items, _ = rijks.search(Criteria("sea"))
    assert [item["source_id"] for item in items] == ids
    assert 1 < peak[0] <= rijks.WORKERS <= 8


def test_records_and_rejections_are_cached_for_an_hour(monkeypatch):
    calls = replay(monkeypatch)
    clock = [1000.0]
    monkeypatch.setattr(rijks, "monotonic", lambda: clock[0])
    first = rijks.search(Criteria("night"))
    made = len(calls)
    first[0][0]["title"] = "changed by the caller"
    clock[0] += 3599
    again = rijks.search(Criteria("night"))
    assert len(calls) == made and again[0][0]["title"].startswith("The Night Watch")
    clock[0] += 2
    rijks.search(Criteria("night"))
    assert len(calls) == 2 * made


def test_network_failures_are_not_cached(monkeypatch):
    calls = replay(monkeypatch)
    replayed = rijks.get_json
    broken = [True]

    def get(url, *, hosts):
        if broken[0] and "/search/" not in url:
            raise FetchError("Source returned HTTP 503", status=503)
        return replayed(url, hosts=hosts)

    monkeypatch.setattr(rijks, "get_json", get)
    with pytest.raises(FetchError, match="503"):
        rijks.search(Criteria("night"))
    broken[0] = False
    assert len(rijks.search(Criteria("night"))[0]) == 2
    assert calls


# Import


def test_import_revalidates_and_downloads_covering_3840(monkeypatch, library, image_bytes):
    calls = replay(monkeypatch)
    rijks.search(Criteria("night"))
    calls.clear()
    downloads = []

    def download(url, *, hosts):
        downloads.append((url, hosts))
        return image_bytes

    monkeypatch.setattr(providers, "fetch", download)
    item = library.get(providers.import_artwork(library, "rijks", NIGHT_WATCH))
    assert uri(NIGHT_WATCH) in calls  # a fresh record, not the cached one
    assert downloads == [("https://iiif.micr.io/PJEZO/full/3840,3187/0/default.jpg", rijks.HOSTS)]
    assert item["source"] == "rijks" and item["source_id"] == NIGHT_WATCH
    assert item["rights"] == "Public domain · Rijksmuseum" and item["source_url"] == uri(NIGHT_WATCH)


def test_find_art_may_show_rijksmuseum_thumbnails(tmp_path):
    app = create_app(tmp_path, demo=True, testing=True)
    policy = app.test_client().get("/discover").headers["Content-Security-Policy"]
    assert "https://iiif.micr.io" in policy.split("img-src", 1)[1].split(";", 1)[0]


def classified(monkeypatch, *labels, search=None):
    """Every record is classified with these English type labels."""
    calls = replay(monkeypatch, search=search)
    replayed = rijks.get_json

    def get(url, *, hosts):
        data = replayed(url, hosts=hosts)
        if data.get("type") == "HumanMadeObject":
            data["classified_as"] = [{"id": "x", "notation": [{"@language": "en", "@value": label}]} for label in labels]
        return data

    monkeypatch.setattr(rijks, "get_json", get)
    return calls


@pytest.mark.parametrize(
    "labels, expected",
    [
        (["painting"], "painting"),
        (["photograph"], "photograph"),
        ([], None),
        (["print"], None),
        (["vase"], None),
        (["miniature (painting)"], None),
        (["painting", "print"], None),
        (["cabinet photograph"], None),  # mounted on card: scanned with its borders
        (["carte-de-visite", "photograph"], None),
        (["page", "photograph"], None),
        (["photomechanical print", "cabinet photograph"], None),
    ],
)
def test_only_an_unambiguous_type_is_recognised(monkeypatch, labels, expected):
    classified(monkeypatch, *labels)
    assert rijks.artwork(NIGHT_WATCH)["work_type"] == expected


@pytest.mark.parametrize(
    "labels",
    [
        [],  # no type
        ["print"],  # not a type we recognise
        ["painting", "print"],
        ["cabinet photograph"],
        ["carte-de-visite", "photograph"],
        ["photograph"],  # only a search for photographs shows them
    ],
)
def test_a_search_without_a_type_shows_paintings_only(monkeypatch, labels):
    classified(monkeypatch, *labels)
    assert rijks.search(Criteria("night")) == ([], None)


def photographs(url):
    assert query(url)["type"] == "photograph"
    return RECORDS["photograph_search"]


def test_a_photograph_search_shows_public_domain_photographs_only(monkeypatch):
    calls = replay(monkeypatch, search=photographs)
    items, cursor = rijks.search(Criteria("Compositie", work_type="photograph"))
    assert cursor is None
    assert [item["source_id"] for item in items] == [PDM_PHOTOGRAPH]  # the other one is in copyright
    item = items[0]
    assert (item["work_type"], item["license"], item["rights"]) == ("photograph", "PD", "Public domain · Rijksmuseum")
    assert item["title"] == "Abstract Composition (Luminogram)" and item["subjects"] == []
    assert uri(IN_COPYRIGHT_PHOTOGRAPH) in calls  # looked at, then refused before its image
    assert len([url for url in calls if url.endswith("info.json")]) == 1
    with pytest.raises(ValueError, match="public-domain"):
        rijks.artwork(IN_COPYRIGHT_PHOTOGRAPH)


def test_a_cc0_photograph_is_accepted(monkeypatch):
    replay(monkeypatch, search=lambda url: listing([PHOTOGRAPH]))
    replayed = rijks.get_json

    def get(url, *, hosts):
        data = replayed(url, hosts=hosts)
        if data.get("type") == "VisualItem":
            data["subject_to"] = [{"classified_as": [{"id": "https://creativecommons.org/publicdomain/zero/1.0/"}]}]
        return data

    monkeypatch.setattr(rijks, "get_json", get)
    items = rijks.search(Criteria("Longchamp", work_type="photograph"))[0]
    assert [(item["source_id"], item["license"], item["subjects"]) for item in items] == [
        (PHOTOGRAPH, "CC0", ["Iconclass 41D132"])
    ]


@pytest.mark.parametrize(
    "labels",
    [[], ["painting"], ["print"], ["cabinet photograph"], ["carte-de-visite", "photograph"], ["page", "photograph"]],
)
def test_a_photograph_search_hides_works_of_a_doubtful_type(monkeypatch, labels):
    classified(monkeypatch, *labels, search=lambda url: listing([PHOTOGRAPH]))
    assert rijks.search(Criteria("Longchamp", work_type="photograph")) == ([], None)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Rembrandt van Rijn (mentioned on object)", "Rembrandt van Rijn"),
        ("Rembrandt van Rijn (signed by artist)", "Rembrandt van Rijn"),
        ("attributed to Rembrandt van Rijn", "attributed to Rembrandt van Rijn"),
    ],
)
def test_an_attributed_maker_loses_the_note_on_the_evidence(monkeypatch, text, expected):
    replay(monkeypatch)
    replayed = rijks.get_json

    def get(url, *, hosts):
        data = replayed(url, hosts=hosts)
        if data.get("type") == "HumanMadeObject":
            data["produced_by"] = {"referred_to_by": [{"content": text}]}
        return data

    monkeypatch.setattr(rijks, "get_json", get)
    assert rijks.artwork(NIGHT_WATCH)["artist"] == expected


# Old and modern photographs


@pytest.mark.parametrize("timespan, expected", [
    ({}, "old"),  # as recorded: 1913
    ({"begin_of_the_begin": "1970-01-01T00:00:00Z", "end_of_the_end": "1970-12-31T23:59:59Z"}, "modern"),
    ({"begin_of_the_begin": "1940-01-01T00:00:00Z", "end_of_the_end": "1960-12-31T23:59:59Z"}, None),
    ({"begin_of_the_begin": None}, None),
    ({"end_of_the_end": "unknown"}, None),
])
def test_rijksmuseum_records_give_the_era(monkeypatch, timespan, expected):
    replay(monkeypatch)
    replayed = rijks.get_json

    def get(url, *, hosts):
        data = replayed(url, hosts=hosts)
        if "produced_by" in data:
            data["produced_by"]["timespan"].update(timespan)
        return data

    monkeypatch.setattr(rijks, "get_json", get)
    assert rijks.artwork(PHOTOGRAPH)["era"] == expected
