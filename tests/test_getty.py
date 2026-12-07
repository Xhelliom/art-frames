"""The J. Paul Getty Museum: 4K paintings whose image itself is CC0. Recorded API responses, no network."""

import base64
import copy
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from art_frames import providers
from art_frames.network import FetchError
from art_frames.providers import Criteria, covers_4k, getty
from art_frames.web import create_app

RECORDS = json.loads((Path(__file__).parent / "fixtures" / "providers" / "getty.json").read_text())
KALF = "84711e35-35e7-43e4-b9b0-80df1566b84f"
CANAL = "865d639b-4453-4fd2-8ead-b812f08591a9"
DEACCESSIONED = "69a4945e-2511-42bd-a06e-122b49a159fa"  # several makers, thumbnail only
FRIEZE = "03d0f7cd-2c27-445f-af77-588a7b8fed02"  # too long to import in 4K
THUMBNAIL_ONLY = "3ce91474-03b3-440d-905f-a5dbe4c20a22"
PHOTOGRAPH = "aa8d21a8-f993-4ee5-a14f-47931b256ee0"
OBJECTS = "https://data.getty.edu/museum/collection/object/"
KALF_MANIFEST, KALF_IMAGE = "978c8d56-00cb-48f3-8d4f-88e3dfcd2790", "8d0c16ac-62cc-4dfe-9a0e-7c5526e1ee52"
CC0 = "http://creativecommons.org/publicdomain/zero/1.0/"


def found(*ids):
    return {"results": {"bindings": [{"s": {"type": "uri", "value": OBJECTS + i}} for i in ids]}}


def kalf(change_object=None, change_manifest=None):
    """The recorded still life, with its object record or manifest altered."""
    data = copy.deepcopy(RECORDS)
    if change_object:
        change_object(data["objects"][KALF])
    if change_manifest:
        change_manifest(data["manifests"][KALF_MANIFEST])
    return data


def replay(monkeypatch, data=RECORDS, search=None):
    calls = []

    def get(url, *, hosts):
        assert hosts == getty.HOSTS and urlsplit(url).hostname in hosts and " " not in url
        calls.append(url)
        parts = urlsplit(url)
        if parts.path.endswith("/sparql"):
            return search if search is not None else data["search"]
        record = data["manifests" if "/manifest/" in parts.path else "objects"][parts.path.rsplit("/", 1)[1]]
        return copy.deepcopy(record)

    monkeypatch.setattr(getty, "get_json", get)
    return calls


def sparql(calls):
    return [parse_qs(urlsplit(url).query)["query"][0] for url in calls if "/sparql" in url]


def refused(monkeypatch, data, object_id=KALF):
    """Neither shown by a search nor accepted by an import."""
    replay(monkeypatch, data, found(object_id))
    assert getty.search(Criteria("still life")) == ([], None)
    with pytest.raises(ValueError):
        getty.artwork(object_id)


def test_getty_is_a_provider_without_a_key(configs):
    assert providers.ADAPTERS["getty"] is getty and providers.PROVIDERS["getty"] == "J. Paul Getty Museum"
    assert getty.FILTERS == {"artist", "period", "work_type", "uhd"}
    assert getty.OFFERS_4K and getty.UNAVAILABLE is None
    assert getty.HOSTS == {"data.getty.edu", "media.getty.edu"}
    cfg = configs.load()
    assert type(cfg.art)(sources=["getty"]).sources == ["getty"]
    assert "getty" not in cfg.art.sources  # off until the household turns it on


def test_candidate_follows_the_contract(monkeypatch):
    replay(monkeypatch)
    item = getty.artwork(KALF)
    base = f"https://media.getty.edu/iiif/image/{KALF_IMAGE}/full"
    assert item == {
        "source": "getty",
        "source_id": KALF,
        "title": "Still Life with Ewer, Vessels, and Pomegranate",
        "artist": "Willem Kalf",
        "year": "mid-1640s",
        "work_type": "painting",
        "era": None,
        "subjects": [],
        "license": "CC0",
        "rights": "Public domain · J. Paul Getty Museum (CC0, Open Content)",
        "source_url": "https://www.getty.edu/art/collection/object/103R9A",
        "image": f"{base}/3840,4882/0/default.jpg",  # just enough for 4K, not the 7413 pixel original
        "thumb": f"{base}/!640,640/0/default.jpg",
        "width": 3840,
        "height": 4882,
    }


def test_search_keeps_only_the_good_paintings_of_the_recording(monkeypatch):
    replay(monkeypatch)
    items, cursor = getty.search(Criteria("a"))
    assert sorted(item["source_id"] for item in items) == sorted([KALF, CANAL])
    assert all(covers_4k(item["width"], item["height"]) for item in items) and cursor is None


@pytest.mark.parametrize("object_id", [DEACCESSIONED, FRIEZE, THUMBNAIL_ONLY, PHOTOGRAPH])
def test_recorded_works_that_are_left_out(monkeypatch, object_id):
    refused(monkeypatch, RECORDS, object_id)


# The licence of the image itself


def metadata_only(manifest):
    manifest.pop("rights")
    manifest["items"][0].pop("rights")


@pytest.mark.parametrize(
    "change",
    [
        metadata_only,  # the object record's CC0 covers its metadata only
        lambda m: m.pop("rights"),
        lambda m: m["items"][0].pop("rights"),
        lambda m: m["items"][0].update(rights="http://rightsstatements.org/vocab/InC/1.0/"),
        lambda m: m.update(rights="https://creativecommons.org/licenses/by/4.0/"),
    ],
)
def test_an_image_without_its_own_cc0_is_left_out(monkeypatch, change):
    data = kalf(change_manifest=change)
    assert "CC0" in str(data["objects"][KALF]["subject_to"])  # the metadata licence is there all along
    refused(monkeypatch, data)


# Quality: Getty's mark, and the whole painting without its frame


def view(**values):
    return lambda manifest: manifest["items"][0].update(values)


@pytest.mark.parametrize(
    "change",
    [
        view(metadata=[]),
        view(metadata=[{"label": {"en": ["Open Content Quality"]}, "value": {"en": ["No"]}}]),
        view(label={"en": ["Framed"]}),
        view(label={"en": ["Back"]}),
        view(label={"en": ["Main View / Detail crop"]}),
        view(label=None),
        view(width=3000, height=3815),  # smaller than 4K
        view(width=0),
        view(width=7413, height=8863),  # the proportions of the frame
        view(width=7413, height=6000),  # proportions that match nothing known
        lambda m: m.update(items=m["items"][1:]),  # the main view is not in the manifest
    ],
)
def test_a_doubtful_view_is_left_out(monkeypatch, change):
    refused(monkeypatch, kalf(change_manifest=change))


def classified(*extra, without=None):
    def change(record):
        kept = [c for c in record["classified_as"] if not without or not c["id"].endswith(without)]
        record["classified_as"] = kept + [{"id": uri} for uri in extra]

    return change


def sizes(keep):
    def change(record):
        record["dimension"] = [d for d in record["dimension"] if keep(d["member_of"][0]["_label"])]

    return change


def two_unframed(record):
    extra = copy.deepcopy([d for d in record["dimension"] if d["member_of"][0]["_label"].endswith("Unframed")])
    for dimension in extra:
        dimension["member_of"] = [{"_label": "Dimensions Set: Unframed (Display)"}]
    record["dimension"] += extra


@pytest.mark.parametrize(
    "change",
    [
        classified(without="300033618"),  # not a painting
        classified("http://vocab.getty.edu/aat/300046300"),  # a painting and a photograph
        classified(without="object-record-structure-whole"),
        sizes(lambda label: "Unframed" not in label),
        sizes(lambda label: False),
        two_unframed,
        lambda record: record.update(identified_by=[]),
        lambda record: record.pop("representation"),
        lambda record: record["representation"][0].update(id="https://example.com/a.jpg"),
        lambda record: record.update(subject_of=[]),
        lambda record: record.pop("dimension"),
        lambda record: record.pop("produced_by"),
        lambda record: record.update(id=OBJECTS + CANAL),
    ],
)
def test_a_doubtful_record_is_left_out(monkeypatch, change):
    refused(monkeypatch, kalf(change_object=change))


def test_makers_keep_their_qualifiers_without_nationality_and_dates(monkeypatch):
    def makers(record):
        def part(description):
            kind = [{"_label": "Producer Description"}]
            return {"referred_to_by": [{"classified_as": kind, "content": description}]}

        record["produced_by"] = {
            "part": [
                part("Guercino (Giovanni Francesco Barbieri) (Italian, 1591 - 1666)"),
                part("and Follower of Benedetto Gennari (Italian, (Bolognese), 1633 - 1715)"),
            ]
        }

    replay(monkeypatch, kalf(change_object=makers))
    item = getty.artwork(KALF)
    assert item["artist"] == "Guercino (Giovanni Francesco Barbieri); Follower of Benedetto Gennari"
    assert item["year"] == ""


def test_a_recent_acquisition_names_its_manifest_by_a_short_code(monkeypatch):
    def short(record):
        for link in record["subject_of"]:
            link["id"] = link["id"].replace(KALF_MANIFEST, "2JMS76")

    data = kalf(change_object=short)
    data["manifests"]["2JMS76"] = data["manifests"][KALF_MANIFEST]
    replay(monkeypatch, data)
    assert getty.artwork(KALF)["width"] == 3840


@pytest.mark.parametrize("object_id", ["12", "", "../" + KALF, KALF + "?x=1", KALF.upper() + "z"])
def test_only_getty_identifiers_are_asked(monkeypatch, object_id):
    monkeypatch.setattr(getty, "get_json", lambda *args, **kwargs: pytest.fail("Queried"))
    with pytest.raises(ValueError):
        getty.artwork(object_id)


# Search


@pytest.mark.parametrize("criteria", [Criteria("  "), Criteria('"}'), Criteria("ruins", work_type="photograph")])
def test_nothing_is_asked_when_nothing_could_match(monkeypatch, criteria):
    monkeypatch.setattr(getty, "get_json", lambda *args, **kwargs: pytest.fail("Queried"))
    assert getty.search(criteria) == ([], None)


def test_search_asks_for_whole_paintings_with_every_word(monkeypatch):
    calls = replay(monkeypatch, search=found())
    assert getty.search(Criteria('Still "life") } #')) == ([], None)
    query = sparql(calls)[0]
    assert "aat:300033618" in query and "object-record-structure-whole" in query
    assert "FILTER NOT EXISTS { ?s crm:P2_has_type aat:300046300 }" in query
    assert 'CONTAINS(?text, "still")' in query and 'CONTAINS(?text, "life")' in query
    assert '"life")' in query and "#" not in query.split("SELECT", 1)[1]  # the words alone are quoted
    assert "?title" in query and "begin_of_the_begin" not in query


def test_artist_and_period_are_asked_of_the_museum(monkeypatch):
    calls = replay(monkeypatch, search=found())
    getty.search(Criteria("kalf", artist=True, date_begin=1600, date_end=1650))
    query = sparql(calls)[0]
    assert "LCASE(?name) AS ?text" in query
    assert "P82b_end_of_the_end" in query and '"1600-01-01T00:00:00"' in query
    assert "P82a_begin_of_the_begin" in query and '"1650-12-31T23:59:59"' in query


def test_pages_follow_a_numbered_cursor(monkeypatch):
    ids = [f"{n:08d}-0000-0000-0000-000000000000" for n in range(13)]
    calls = replay(monkeypatch, search=found(*ids))
    monkeypatch.setattr(getty, "artwork", lambda object_id: {"source_id": object_id})
    items, cursor = getty.search(Criteria("night"), 2)
    assert [item["source_id"] for item in items] == ids[:12] and cursor == 3
    assert sparql(calls)[0].rstrip().endswith("ORDER BY ?s LIMIT 13 OFFSET 12")


def test_a_museum_that_cannot_be_reached_is_an_error(monkeypatch):
    def get(url, *, hosts):
        if "/sparql" in url:
            return found(KALF)
        raise FetchError("Source returned HTTP 503", status=503)

    monkeypatch.setattr(getty, "get_json", get)
    with pytest.raises(FetchError):
        getty.search(Criteria("still"))


# Import and management pages


def test_import_revalidates_and_downloads_the_4k_image(monkeypatch, library, image_bytes):
    calls = replay(monkeypatch)
    fetched = []

    def download(url, *, hosts):
        assert hosts == getty.HOSTS
        fetched.append(url)
        return image_bytes

    monkeypatch.setattr(providers, "fetch", download)
    item = library.get(providers.import_artwork(library, "getty", KALF))
    assert calls[0] == OBJECTS + KALF and fetched[0].endswith("/full/3840,4882/0/default.jpg")
    assert item["source"] == "getty" and item["artist"] == "Willem Kalf" and "CC0" in item["rights"]


@pytest.mark.parametrize("object_id", [THUMBNAIL_ONLY, PHOTOGRAPH])
def test_import_refuses_what_a_search_would_not_show(monkeypatch, library, object_id):
    replay(monkeypatch)
    monkeypatch.setattr(providers, "fetch", lambda *args, **kwargs: pytest.fail("Unapproved image downloaded"))
    with pytest.raises(ValueError):
        providers.import_artwork(library, "getty", object_id)
    assert not library.all()


def test_management_pages_may_show_getty_thumbnails(tmp_path):
    app = create_app(tmp_path, password="correct horse battery", testing=True)
    token = base64.b64encode(b"dayframe:correct horse battery").decode()
    response = app.test_client().get("/discover", headers={"Authorization": "Basic " + token})
    policy = response.headers["Content-Security-Policy"]
    images = next(part for part in policy.split(";") if part.strip().startswith("img-src"))
    assert "https://media.getty.edu" in images.split()
