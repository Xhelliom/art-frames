"""The shared adapter contract and the facade that /discover and /import use. No network."""

import io
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from PIL import Image

from art_frames import network, providers
from art_frames.network import FetchError
from art_frames.providers import Criteria, artic, cleveland, met

FIXTURES = Path(__file__).parent / "fixtures" / "providers"
CONFIG = {"iiif_url": "https://www.artic.edu/iiif/2"}  # sent by the Art Institute with each record
KEYS = {"source", "source_id", "title", "artist", "year", "work_type", "license", "thumb", "width", "height", "subjects", "era"}


def recorded(name):
    return json.loads((FIXTURES / f"{name}.json").read_text())


def replay(monkeypatch, module):
    """Answer the adapter's JSON calls from recorded museum responses."""
    calls = []

    def get(url, *, hosts):
        assert hosts == module.HOSTS
        calls.append(url)
        path = urlsplit(url).path.rstrip("/")
        name = module.__name__.rsplit(".", 1)[1]
        if path.endswith("search") or name == "cleveland" and path.endswith("artworks"):
            return recorded(f"{name}_search")
        object_id = path.rsplit("/", 1)[1]
        if name == "cleveland":
            return {"data": next(r for r in recorded("cleveland_search")["data"] if str(r["id"]) == object_id)}
        data = recorded(f"{name}_objects")[object_id]
        return data if name == "met" else {"data": data, "config": CONFIG}

    monkeypatch.setattr(module, "get_json", get)
    return calls


def query(url):
    return {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}


def jpeg(width, height):
    stream = io.BytesIO()
    Image.new("RGB", (width, height)).save(stream, "JPEG")
    return stream.getvalue()


@pytest.mark.parametrize("module", [met, cleveland, artic])
def test_every_museum_follows_the_contract(monkeypatch, module):
    replay(monkeypatch, module)
    monkeypatch.setattr(met, "fetch", lambda *args, **kwargs: jpeg(4000, 3000))
    items, cursor = module.search(Criteria("water", sizes=True))
    assert items and cursor == (None if module is cleveland else 2)
    for item in items:
        assert KEYS <= item.keys()
        assert item["source"] in providers.PROVIDERS and item["license"] in providers.LICENSES
        assert item["width"] > 0 and item["height"] > 0
        assert isinstance(item["subjects"], list) and all(isinstance(word, str) for word in item["subjects"])
    expected = ["painting", None, "painting"] if module is met else ["painting", "painting"]  # one Met drawing
    assert [item["work_type"] for item in items] == expected
    assert module.FILTERS <= {"artist", "period", "work_type", "orientation", "uhd"}
    assert providers.ADAPTERS[items[0]["source"]] is module


@pytest.mark.parametrize("module", [met, cleveland, artic])
def test_empty_query_asks_nothing(monkeypatch, module):
    monkeypatch.setattr(module, "get_json", lambda *args, **kwargs: pytest.fail("Queried"))
    assert module.search(Criteria("  ")) == ([], None)


def test_declared_filters_and_availability():
    for module in (met, cleveland, artic):
        assert module.FILTERS == {"artist", "period", "work_type"}  # no museum filters orientation
    assert met.UNAVAILABLE is None and cleveland.UNAVAILABLE is None
    assert artic.UNAVAILABLE is None


# Work type: painting and photograph


@pytest.mark.parametrize(
    "work_type, sent", [("painting", ("Paintings", "Painting", 1)), ("photograph", ("Photographs", "Photograph", 2))]
)
def test_work_type_is_filtered_by_every_museum_api(monkeypatch, work_type, sent):
    criteria = Criteria("water", work_type=work_type)
    calls = replay(monkeypatch, met)
    met.search(criteria)
    assert query(calls[0])["medium"] == sent[0]
    calls = replay(monkeypatch, cleveland)
    cleveland.search(criteria)
    assert query(calls[0])["type"] == sent[1]
    calls = replay(monkeypatch, artic)
    artic.search(criteria)
    body = json.loads(query(calls[0])["params"])
    assert body["q"] == "water"
    assert body["query"]["bool"]["filter"][1] == {"term": {"artwork_type_id": sent[2]}}


@pytest.mark.parametrize(
    "module, record, expected",
    [
        (met, {"classification": "Photographs", "objectName": "Daguerreotype"}, "photograph"),
        (met, {"classification": "", "objectName": "Photograph"}, "photograph"),
        (met, {"classification": "Paintings", "objectName": "Hanging scrolls"}, "painting"),
        (met, {"classification": "Prints", "objectName": "Print"}, None),
        (cleveland, {"type": "Photograph"}, "photograph"),
        (cleveland, {"type": "Sculpture"}, None),
        (artic, {"artwork_type_id": 2}, "photograph"),
        (artic, {"artwork_type_id": 30}, None),
    ],
)
def test_candidates_carry_their_work_type(monkeypatch, module, record, expected):
    name = module.__name__.rsplit(".", 1)[1]
    if name == "cleveland":
        data = {"data": {**recorded("cleveland_search")["data"][0], **record}}
    else:
        base = next(iter(recorded(f"{name}_objects").values()))
        data = {**base, **record} if name == "met" else {"data": {**base, **record}, "config": CONFIG}
    monkeypatch.setattr(module, "get_json", lambda *args, **kwargs: data)
    assert module.artwork(1)["work_type"] == expected


def test_unknown_work_type_is_refused():
    with pytest.raises(ValueError):
        Criteria("water", work_type="sculpture")


# Subjects: what the content filter reads


def test_met_subjects_are_its_tags(monkeypatch):
    replay(monkeypatch, met)
    assert met.artwork(436535)["subjects"] == ["Landscapes", "Cypresses", "Summer"]
    assert met.artwork(12162)["subjects"] == ["Men", "Landscapes"]


def test_artic_subjects_join_its_subjects_and_terms_once_each(monkeypatch):
    replay(monkeypatch, artic)
    subjects = artic.artwork(16568)["subjects"]
    assert subjects[:3] == ["landscapes", "Nymphaea", "blue"]  # subject_titles first
    assert {"water lilies", "oil on canvas", "Impressionism"} <= set(subjects)  # then term_titles
    assert len(subjects) == len(set(subjects))


def test_cleveland_gives_no_subjects(monkeypatch):
    replay(monkeypatch, cleveland)
    assert cleveland.artwork(135382)["subjects"] == []


@pytest.mark.parametrize(
    "module, empty",
    [
        (met, {"tags": None}),
        (met, {"tags": []}),
        (artic, {"subject_titles": [], "term_titles": None}),
    ],
)
def test_a_record_without_subjects_gives_an_empty_list(monkeypatch, module, empty):
    name = module.__name__.rsplit(".", 1)[1]
    record = next(iter(recorded(f"{name}_objects").values()))
    bare = {key: value for key, value in record.items() if key not in empty}
    for data in (bare, {**bare, **empty}):
        monkeypatch.setattr(module, "get_json", lambda *args, data=data, **kwargs: data if module is met else {"data": data, "config": CONFIG})
        assert module.artwork(1)["subjects"] == []


# 4K: covers 3840×2160 with at most 5 % enlargement


@pytest.mark.parametrize(
    "size, covered",
    [
        ((3840, 2160), True),
        ((3805, 2160), True),
        ((3658, 2058), True),
        ((3657, 2160), False),
        ((3840, 2057), False),
        ((3400, 4000), False),
        ((None, None), False),
    ],
)
def test_4k_allows_five_percent_enlargement(size, covered):
    assert providers.covers_4k(*size) is covered


def test_only_open_licences_and_cleveland_stays_out_of_4k(monkeypatch):
    assert providers.LICENSES == {"CC0", "PD"}
    assert met.OFFERS_4K and not artic.OFFERS_4K and not cleveland.OFFERS_4K
    monkeypatch.setattr(cleveland, "get_json", lambda *args, **kwargs: pytest.fail("Queried for 4K"))
    assert cleveland.search(Criteria("Monet", uhd=True)) == ([], None)


def test_met_reads_sizes_for_the_4k_criterion(monkeypatch):
    replay(monkeypatch, met)
    monkeypatch.setattr(met, "fetch", lambda *args, **kwargs: jpeg(3811, 3000))
    items, _ = met.search(Criteria("wheat", uhd=True))
    assert all(providers.covers_4k(item["width"], item["height"]) for item in items)


# The Met


def test_met_filters_period_in_the_api_and_public_domain_afterwards(monkeypatch):
    calls = replay(monkeypatch, met)
    replayed = met.get_json

    def get(url, *, hosts):
        data = replayed(url, hosts=hosts)
        return {**data, "isPublicDomain": False} if url.endswith("/335537") else data

    monkeypatch.setattr(met, "get_json", get)
    items, cursor = met.search(Criteria("wheat", artist=True, date_begin=1885, date_end=1895), 2)
    params = query(calls[0])
    assert params["dateBegin"] == "1885" and params["dateEnd"] == "1895"
    assert params["artistOrCulture"] == "true" and params["offset"] == "12"
    assert "isPublicDomain" not in params
    assert [item["source_id"] for item in items] == ["436535", "12162"]
    assert cursor is None  # 22 results fit in two pages


def test_met_sends_both_period_bounds_when_only_one_is_given(monkeypatch):
    calls = replay(monkeypatch, met)
    met.search(Criteria("wheat", date_begin=1885))
    met.search(Criteria("wheat", date_end=1895))
    searches = [query(url) for url in calls if "search" in url]
    assert searches[0]["dateBegin"] == "1885" and "dateEnd" in searches[0]
    assert searches[1]["dateEnd"] == "1895" and "dateBegin" in searches[1]


def test_met_reads_image_sizes_only_when_asked(monkeypatch):
    replay(monkeypatch, met)
    monkeypatch.setattr(met, "fetch", lambda *args, **kwargs: pytest.fail("Image read without being asked"))
    items, _ = met.search(Criteria("wheat"))
    assert all(item["width"] is None and item["height"] is None for item in items)

    reads = []

    def head(url, *, hosts, first):
        reads.append((url, hosts, first))
        return jpeg(3900, 3000)[:1000]  # the header is enough; the pixels are cut off

    monkeypatch.setattr(met, "fetch", head)
    items, _ = met.search(Criteria("wheat", sizes=True))
    assert [(item["width"], item["height"]) for item in items] == [(3900, 3000)] * 3
    assert {read[0] for read in reads} == {item["image"] for item in items}
    assert all(read[1] == met.HOSTS and read[2] == 256 * 1024 for read in reads)


@pytest.mark.parametrize("failure", [FetchError("Source returned HTTP 403", status=403), OSError(), b"junk"])
def test_met_keeps_a_candidate_whose_size_cannot_be_read(monkeypatch, failure):
    replay(monkeypatch, met)

    def head(*args, **kwargs):
        if isinstance(failure, bytes):
            return failure
        raise failure

    monkeypatch.setattr(met, "fetch", head)
    items, _ = met.search(Criteria("wheat", sizes=True))
    assert len(items) == 3 and all(item["width"] is None for item in items)


def test_filtered_records_are_distinct_from_unavailable_metadata(monkeypatch):
    def get(url, *, hosts):
        if "search" in url:
            return {"objectIDs": [1], "total": 14}
        raise FetchError("Source returned HTTP 403", status=403)

    monkeypatch.setattr(met, "get_json", get)
    with pytest.raises(FetchError, match="403"):
        providers.search("met", "Monet")
    monkeypatch.setattr(
        met,
        "get_json",
        lambda url, **kwargs: {"objectIDs": [1], "total": 14} if "search" in url else {"isPublicDomain": False},
    )
    page = providers.search("met", "Monet")
    assert page.items == [] and page.has_more


# Cleveland


def test_cleveland_reads_print_sizes_without_detail_fanout(monkeypatch):
    calls = replay(monkeypatch, cleveland)
    items, cursor = cleveland.search(Criteria("Claude Monet", artist=True, date_begin=1860, date_end=1930))
    params = query(calls[0])
    assert len(calls) == 1 and cursor is None
    assert params["artists"] == "Claude Monet" and "q" not in params
    assert params["cc0"] == "1" and params["has_image"] == "1"
    assert params["created_after"] == "1860" and params["created_before"] == "1930"
    assert [(item["width"], item["height"]) for item in items] == [(2732, 3400), (3400, 1581)]
    assert items[0]["image"].endswith("_print.jpg")
    assert items[0]["source_url"] == "https://www.clevelandart.org/art/1958.39"


def test_cleveland_general_query_pagination_and_missing_sizes_or_images(monkeypatch):
    row = recorded("cleveland_search")["data"][0]
    unsized = {**row, "images": {"web": {"url": row["images"]["web"]["url"]}}}
    calls = []

    def get(url, *, hosts):
        calls.append(url)
        return {"info": {"total": 25}, "data": [unsized, {**row, "images": {}}]}

    monkeypatch.setattr(cleveland, "get_json", get)
    items, cursor = cleveland.search(Criteria("flowers"), 2)
    params = query(calls[0])
    assert params["q"] == "flowers" and params["skip"] == "12"
    assert "created_after" not in params and "created_before" not in params
    assert cursor == 3
    assert len(items) == 1 and items[0]["width"] is None and items[0]["height"] is None


@pytest.mark.parametrize(
    "changes",
    [
        {"share_license_status": "Copyrighted"},
        {"images": {"web": {"url": "https://127.0.0.1/private"}}},
        {"images": {"web": {"url": "https://attacker.example/file.jpg"}}},
        {"images": {"web": {"url": "https://user:pass@openaccess-cdn.clevelandart.org/file.jpg"}}},
    ],
)
def test_import_revalidates_museum_rights_and_image_host(monkeypatch, library, changes):
    row = {**recorded("cleveland_search")["data"][0], **changes}
    monkeypatch.setattr(cleveland, "get_json", lambda *args, **kwargs: {"data": row})
    monkeypatch.setattr(providers, "fetch", lambda *args, **kwargs: pytest.fail("Unapproved image downloaded"))
    with pytest.raises(ValueError):
        providers.import_artwork(library, "cleveland", 135382)
    assert not library.all()


@pytest.mark.parametrize(
    "module, object_id", [(met, "436535"), (cleveland, "136510"), (artic, "16568")]
)
def test_import_fetches_fresh_record_and_preserves_metadata(monkeypatch, library, image_bytes, module, object_id):
    calls = replay(monkeypatch, module)
    monkeypatch.setattr(met, "fetch", lambda *args, **kwargs: pytest.fail("Size read during import"))

    def download(url, *, hosts):
        assert hosts == module.HOSTS and urlsplit(url).hostname in hosts
        return image_bytes

    monkeypatch.setattr(providers, "fetch", download)
    source = module.__name__.rsplit(".", 1)[1]
    item = library.get(providers.import_artwork(library, source, object_id))
    assert len(calls) == 1 and urlsplit(calls[0]).path.endswith("/" + object_id)
    assert item["source"] == source and item["source_id"] == object_id and item["selected"]
    assert "CC0" in item["rights"] and item["title"] and item["source_url"]


# Art Institute of Chicago


def test_artic_reads_original_sizes_from_the_thumbnail_record(monkeypatch):
    replay(monkeypatch, artic)
    items, cursor = artic.search(Criteria("water lilies"))
    assert [(item["width"], item["height"]) for item in items] == [(1686, 1619), (1686, 1499)]
    assert cursor == 2


def test_artic_size_is_unknown_without_thumbnail(monkeypatch):
    data = {**recorded("artic_objects")["16568"], "thumbnail": None}
    monkeypatch.setattr(artic, "get_json", lambda *args, **kwargs: {"data": data, "config": CONFIG})
    item = artic.artwork("16568")
    assert item["width"] is None and item["height"] is None


def test_artic_plain_text_search_is_unchanged(monkeypatch):
    calls = replay(monkeypatch, artic)
    artic.search(Criteria("lilies"))
    params = query(calls[0])
    assert params["q"] == "lilies" and params["query[term][is_public_domain]"] == "true"
    assert "params" not in params


def test_artic_artist_and_period_use_the_form_the_api_obeys(monkeypatch):
    # A bare `query` parameter holding JSON is ignored by the API: it returns the whole collection.
    calls = replay(monkeypatch, artic)
    artic.search(Criteria("Claude Monet", artist=True, date_begin=1900, date_end=1910), 2)
    body = json.loads(query(calls[0])["params"])
    assert body["page"] == 2 and body["limit"] == 12 and "q" not in body
    assert body["query"]["bool"]["must"] == [{"match": {"artist_title": "Claude Monet"}}]
    assert body["query"]["bool"]["filter"] == [
        {"term": {"is_public_domain": True}},
        {"range": {"date_start": {"gte": 1900, "lte": 1910}}},
    ]
    calls.clear()
    artic.search(Criteria("lilies", date_end=1910))
    body = json.loads(query(calls[0])["params"])
    assert body["q"] == "lilies"
    assert body["query"]["bool"]["filter"][1] == {"range": {"date_start": {"lte": 1910}}}
    assert "must" not in body["query"]["bool"]


# Facade used by web.py


def test_facade_keeps_page_numbers_and_limits(monkeypatch):
    seen = []
    monkeypatch.setattr(cleveland, "search", lambda criteria, cursor: seen.append((criteria, cursor)) or ([], 3))
    page = providers.search("cleveland", "  " + "x" * 200, 500, artist=True)
    assert page.has_more and seen[0][1] == 100
    assert seen[0][0] == Criteria("x" * 120, artist=True, sizes=True)  # an unknown size is a doubt
    with pytest.raises(ValueError):
        providers.search("nowhere", "Monet")
    with pytest.raises(ValueError):
        providers.import_artwork(None, "nowhere", 1)
    assert list(providers.PROVIDERS) == ["cleveland", "met", "artic", "nga", "rijks", "commons", "nasa", "getty"]
    assert providers.COLLECTIONS["artic"] == "https://www.artic.edu/collection"


# Partial reads keep every network guard


class Response:
    def __init__(self, status, body, headers=None):
        self.status, self.body, self.headers = status, body, headers or {}

    def getheader(self, name):
        return self.headers.get(name)

    def read(self, amount):
        return self.body[:amount]


@pytest.mark.parametrize("status", [206, 200])
def test_partial_fetch_asks_for_a_range_and_never_reads_more(monkeypatch, status):
    sent = []

    class Connection:
        def __init__(self, host, address, port):
            pass

        def request(self, method, target, headers):
            sent.append(headers)

        def getresponse(self):
            return Response(status, b"x" * 100, {"Content-Length": "99000000" if status == 200 else "10"})

        def close(self):
            pass

    monkeypatch.setattr(network, "public_address", lambda *args: "1.1.1.1")
    monkeypatch.setattr(network, "PinnedHTTPS", Connection)
    url = "https://images.metmuseum.org/a.jpg"
    assert network.fetch(url, hosts=met.HOSTS, first=10) == b"x" * 10
    assert sent[0]["Range"] == "bytes=0-9"
    with pytest.raises(FetchError):
        network.fetch("https://example.com/a.jpg", hosts=met.HOSTS, first=10)
    if status == 206:  # a partial answer to a whole-file request is still an error
        with pytest.raises(FetchError):
            network.fetch(url, hosts=met.HOSTS)
