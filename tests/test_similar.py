"""New works close to those the household keeps (similar.py), each with its reason. No network."""

import random
import sqlite3
from collections import Counter

import pytest
from flask import Flask

from art_frames import i18n, providers, similar
from art_frames.explorer import Catalogue
from art_frames.explorer.listings import Step
from art_frames.library import Library
from art_frames.providers import ContentFilter, keys
from art_frames.search import Searcher

MUSEUMS = ("nga", "rijks", "met", "commons")


def work(source, number, title, artist="Unknown artist", year=1880, **changes):
    return {"source": source, "source_id": str(number), "title": title, "artist": artist, "year": str(year),
            "begin_year": year, "end_year": year, "work_type": "painting", "era": None, "license": "CC0",
            "rights": "Public domain", "source_url": "https://example.org/1", "image": "https://example.org/i.jpg",
            "thumb": "https://example.org/t.jpg", "small": f"https://example.org/{number}.jpg", "width": 6000,
            "height": 4000, "subjects": ["oil"], "department": "", "classification": "Painting", **changes}


def photo(source, number, title, artist="Unknown artist", year=2015, **changes):
    return work(source, number, title, artist, year, **{"work_type": "photograph", "era": "modern", **changes})


def fill(catalogue, *works):
    for source in {item["source"] for item in works}:
        catalogue.progress(source)
        catalogue.save(source, Step({}, [item for item in works if item["source"] == source]), now=1)
    for item in works:
        catalogue.put_thumb(catalogue.get(item["source"], item["source_id"]), b"a thumbnail")


@pytest.fixture
def catalogue(library):
    return Catalogue(library.root / "explorer")


def add(library, image, title, artist="", year="", source="cleveland", source_id="1", **profile):
    return library.get(library.add(image, title=title, artist=artist, year=year, source=source, source_id=source_id,
                                   **profile))


def near(library, catalogue, enabled=MUSEUMS, **options):
    return similar.near(library, catalogue, enabled, **{"chance": random.Random(1), **options})


def ids(found):
    return {(item["source"], item["source_id"]) for item in found}


def test_a_hurtful_work_is_never_suggested(library, catalogue, image_bytes):
    """Its record is in the catalogue as any other: the rule is read when a work is chosen. Explorer still shows it."""
    fill(catalogue, photo("met", 761731, '"An Aesthetic Darkey" from the "Aiken and Vicinity" series', year=1882,
                          subjects=["Boys", "Portraits", "Flowers"]),
         photo("commons", 1, "Flowers of the field", subjects=["Slavery in art"]), photo("nga", 2, "Flowers in a vase"))
    start = add(library, image_bytes, "Flowers", source="unsplash", source_id="abcdefg")
    assert ids(near(library, catalogue, count=9)) == {("nga", "2")}
    assert ids(near(library, catalogue, count=9, start=start, wanted=similar.only(["subject:flowers"]))) == {("nga", "2")}
    assert catalogue.count() == len(catalogue.browse()) == 3


# Artists


@pytest.mark.parametrize("name", [
    "Winslow Homer", "Winslow Homer (American, 1836–1910)", "Homer, Winslow", "Winslow Homer, American, 1836-1910",
    "WINSLOW HOMER (1836–1910)", "Attributed to Winslow Homer", "Winslow Homer (American, 1836–1910); Louis Prang",
])
def test_one_artist_has_one_name(name):
    assert similar.artist_key(name) == similar.artist_key("Winslow Homer") is not None


@pytest.mark.parametrize("name", [
    "", None, "Unknown", "Unknown artist", "Anonymous", "anonymous", "anoniem", "Unidentified photographer",
    "Artiste inconnu", "American 19th Century", "Italian Painter", "Dutch School", "(French, 1700s)",
    "after Peter Paul Rubens", "Follower of Titian", "Workshop of Jacopo Tintoretto",
])
def test_an_unknown_artist_is_nobody(name):
    assert similar.artist_key(name) is None


def test_accents_do_not_matter_but_the_name_does():
    assert similar.artist_key("Édouard Manet") == similar.artist_key("Edouard Manet")
    assert similar.artist_key("Édouard Manet") != similar.artist_key("Claude Monet")


# Labels


def test_a_work_of_the_catalogue_has_the_labels_of_its_record(library, catalogue, image_bytes):
    fill(catalogue, work("nga", 1, "Untitled", "Claude Monet", subjects=["Flowers", "Garden"]))
    art = add(library, image_bytes, "Another title", source="nga")
    found = similar.labels(art, catalogue)
    assert found.kind == "painting" and found.artist == "claude monet" and found.epoch == "1870-1914"
    assert found.subjects == {"flowers", "gardens"} and found.genre == "still-life"
    assert found.themes == {"impressionists", "bouquets"}


def test_a_work_elsewhere_is_read_from_its_title_artist_and_year(library, catalogue, image_bytes):
    art = add(library, image_bytes, "Boats on a Winter Sea", "Winslow Homer (American, 1836–1910)", "c. 1890")
    found = similar.labels(art, catalogue)
    assert found.artist == similar.artist_key("Winslow Homer") and found.epoch == "1870-1914"
    assert found.subjects == {"boats", "sea", "winter"} and found.genre == "sea"
    assert "winter" in found.themes and found.kind is None  # Cleveland has paintings and photographs


def test_a_french_title_is_read_too(library, image_bytes):
    art = add(library, image_bytes, "Nature morte aux pommes et aux fleurs", source="api")
    assert similar.labels(art).subjects == {"flowers", "fruit"}


def test_iconclass_codes_say_what_a_dutch_title_does_not(catalogue):
    fill(catalogue, work("rijks", 1, "Stilleven", subjects=["Iconclass 25G41"]))
    assert similar.labels(catalogue.get("rijks", "1"), catalogue).subjects == {"flowers"}


# Near a work


@pytest.fixture
def flowers(catalogue):
    fill(catalogue, *(work("nga", number, f"Flowers {number}", f"Painter A{number}") for number in range(1, 7)),
         *(work("rijks", number, f"Flowers {number}", f"Painter B{number}") for number in range(11, 17)),
         *(work("nga", number, f"Portrait {number}", f"Painter C{number}") for number in range(21, 41)),
         *(photo("commons", number, f"Flowers {number}", f"Person D{number}") for number in range(51, 91)))
    return catalogue


def test_near_a_work_of_the_catalogue(library, flowers, image_bytes):
    start = add(library, image_bytes, "Flowers 1", source="nga")
    found = near(library, flowers, start=start, count=4)
    assert len(ids(found)) == 4 and ("nga", "1") not in ids(found)
    assert all(item["title"].startswith("Flowers") for item in found)
    assert {item["reason"] for item in found} == {"subject:flowers"} and {item["start"] for item in found} == {start["id"]}
    assert {item["source"] for item in found} <= {"nga", "rijks"}  # a painting leads to paintings


def test_near_a_work_the_catalogue_does_not_have(library, flowers, image_bytes):
    for source in ("cleveland", "api", "upload"):
        start = add(library, image_bytes, "Vase of Flowers", "Unknown", "1885", source=source)
        assert {item["reason"] for item in near(library, flowers, start=start, count=3)} == {"subject:flowers"}


def test_a_photograph_leads_to_photographs(library, flowers, image_bytes):
    start = add(library, image_bytes, "white flowers in a vase", "Jane Doe", source="unsplash", source_id="abcdefg")
    found = near(library, flowers, start=start, count=4)
    assert len(found) == 4 and {item["source"] for item in found} == {"commons"}


def test_an_artist_known_for_photographs_makes_the_work_a_photograph(library, catalogue, image_bytes):
    fill(catalogue, photo("nga", 1, "A bridge", "Felice Beato", 1865, era="old"), work("nga", 2, "A bridge", "Someone", 1865))
    start = add(library, image_bytes, "Bridge at Canton", "Felice Beato (British, 1832–1909)", "1860")
    assert ids(near(library, catalogue, start=start, count=3)) == {("nga", "1")}


def test_the_same_artist_is_a_reason_but_nobody_is_not(library, catalogue, image_bytes):
    fill(catalogue, work("nga", 1, "A field", "Winslow Homer", 1700), work("nga", 2, "A room", "Anonymous", 1700))
    start = add(library, image_bytes, "Untitled", "Winslow Homer (American, 1836–1910)", "1890")
    assert [item["reason"] for item in near(library, catalogue, start=start, count=3)] == ["artist"]
    nobody = add(library, image_bytes, "Untitled", "Anonymous", "1890", source_id="2")
    assert near(library, catalogue, start=nobody, count=3) == []


def test_the_same_period_alone_is_no_reason(library, flowers, image_bytes):
    assert near(library, flowers, start=add(library, image_bytes, "Untitled", "Unknown", "1885"), count=3) == []
    fog = add(library, image_bytes, "bokeh photography", "Jane Doe", source="unsplash", source_id="abcdefg")
    assert near(library, flowers, start=fog, count=3) == []


def test_the_period_decides_between_works_already_close(library, catalogue, image_bytes):
    fill(catalogue, *(work("nga", number, f"Flowers {number}", year=1880 if number == 1 else 1500) for number in range(1, 9)))
    start = add(library, image_bytes, "Flowers", year="1885")
    found = Counter(near(library, catalogue, start=start, chance=random.Random(seed))[0]["source_id"] for seed in range(40))
    assert found["1"] >= 12  # one in eight by chance alone: 5


def test_a_work_that_says_nothing_leads_nowhere(library, flowers, image_bytes):
    assert near(library, flowers, start=add(library, image_bytes, "IMG 2034", source="upload"), count=3) == []


def test_a_copy_of_the_same_work_is_not_new(library, catalogue, image_bytes):
    fill(catalogue, work("commons", 1, "Roses", "Vincent van Gogh", subjects=["Paintings of flowers"]))
    start = add(library, image_bytes, "Roses", "Vincent van Gogh (Dutch, 1853–1890)", "1890")
    assert near(library, catalogue, start=start) == []


# What never comes out


def test_nothing_seen_rejected_or_refused_by_the_filters(library, catalogue, image_bytes):
    fill(catalogue, work("nga", 1, "Flowers here"), work("nga", 2, "Flowers removed"), work("nga", 3, "Flowers rejected"),
         work("nga", 4, "Flowers and a nude"), work("nga", 5, "Tall flowers", width=4000, height=6000),
         work("nga", 6, "Small flowers", width=2000, height=1500), work("nga", 7, "Flowers, no licence", license=None),
         work("nga", 8, "Flowers, no subject", subjects=[]), work("nga", 9, "Flowers of a battle"),
         work("rijks", 10, "Flowers of a museum turned off"), work("nga", 11, "Flowers"))
    add(library, image_bytes, "Flowers here", source="nga", source_id="1")
    library.mark_seen("nga", "2")
    library.reject(add(library, image_bytes, "x", source="nga", source_id="3", kind="discovery")["id"])
    start = add(library, image_bytes, "Flowers for me", year="1880")
    strict = ContentFilter(painting=frozenset({"nudity", "violence"}))
    assert ids(near(library, catalogue, ["nga"], start=start, count=20, content=strict)) == {("nga", "11")}
    # The household lets violence through in paintings: only that one is added, though the index was already made.
    assert ids(near(library, catalogue, ["nga"], start=start, count=20)) == {("nga", "9"), ("nga", "11")}


def test_a_work_added_to_the_catalogue_is_found_at_once(library, catalogue, image_bytes):
    start = add(library, image_bytes, "Flowers", year="1880")
    assert near(library, catalogue, start=start) == []
    fill(catalogue, work("nga", 1, "Roses"))
    assert ids(near(library, catalogue, start=start)) == {("nga", "1")}


def test_a_rejected_work_pushes_its_labels_away(library, catalogue, image_bytes):
    fill(catalogue, *(work("nga", number, f"Flowers and birds {number}") for number in range(1, 11)),
         *(work("nga", number, f"Flowers and fruit {number}") for number in range(11, 21)))
    start = add(library, image_bytes, "Flowers, birds and fruit", year="1880")

    def birds():
        return sum("birds" in near(library, catalogue, start=start, chance=random.Random(seed))[0]["title"]
                   for seed in range(40))

    before = birds()
    for number in range(1, 5):
        art = add(library, image_bytes, "x", source="nga", source_id=str(number), kind="discovery")
        library.reject(art["id"])
    assert "subject:birds" in library.rejected_labels()[0]
    assert before > 10 and birds() < before / 2


def test_the_labels_of_a_rejected_work_are_kept_without_the_catalogue(library, image_bytes):
    art = add(library, image_bytes, "Dogs in the Snow", "Winslow Homer (American, 1836–1910)", kind="discovery")
    library.reject(art["id"])
    assert {"artist:homer winslow", "subject:dogs", "subject:winter"} <= set(library.rejected_labels()[0])
    assert not (library.root / "explorer").exists()


def test_a_blacklist_of_before_keeps_its_works(tmp_path):
    with sqlite3.connect(tmp_path / "catalog.sqlite3") as db:
        db.execute("CREATE TABLE blacklist(source TEXT NOT NULL, source_id TEXT NOT NULL, PRIMARY KEY(source, source_id))")
        db.execute("INSERT INTO blacklist VALUES ('nga', '1')")
    library = Library(tmp_path)
    assert library.is_blacklisted("nga", "1") and library.taken() == {("nga", "1")} and library.rejected_labels() == []


# Variety


def test_from_all_the_works_kept_the_start_and_the_artist_change_each_time(library, catalogue, image_bytes):
    fill(catalogue, *(work("nga", number, f"Flowers {number}", f"Painter {'ABC'[number % 3]}") for number in range(1, 31)),
         *(work("nga", number, f"Horses {number}", f"Painter {'ABC'[number % 3]}") for number in range(31, 61)))
    kept = {add(library, image_bytes, title, "Painter A", "1880", source_id=title)["id"] for title in ("Roses", "A horse")}
    add(library, image_bytes, "Dogs", source_id="9", kind="discovery")  # not kept
    found = near(library, catalogue, count=12)
    assert len(found) == 12 and {item["start"] for item in found} == kept
    for before, after in zip(found, found[1:], strict=False):
        assert before["start"] != after["start"] and before["artist"] != after["artist"]


def test_the_variety_goes_on_from_one_call_to_the_next(library, catalogue, image_bytes):
    fill(catalogue, *(work("nga", number, f"Flowers {number}", f"Painter {number % 4}", 1880 if number % 2 else 1850)
                      for number in range(1, 61)))
    start = add(library, image_bytes, "Roses", year="1880")
    found = []
    for turn in range(15):
        found += near(library, catalogue, start=start, after=found, chance=random.Random(turn))
    assert len(ids(found)) == 15 and [turn for turn, item in enumerate(found, 1) if item["aside"]] == [5, 10, 15]
    assert {item["reason"] for item in found if item["aside"]} == {"aside:epoch:1800-1869"}
    assert all(before["artist"] != after["artist"] for before, after in zip(found, found[1:], strict=False))


def test_a_step_aside_can_be_a_nearby_genre_with_the_same_subject(library, catalogue, image_bytes):
    fill(catalogue, *(work("nga", number, f"The sea {number}") for number in range(1, 9)),
         *(work("nga", number, f"Mountains {number}") for number in range(11, 14)),
         *(work("nga", number, f"Trees {number}") for number in range(31, 61)),
         *(work("nga", number, f"Portrait {number}") for number in range(21, 24)))
    found = near(library, catalogue, start=add(library, image_bytes, "Sea and mountains", year="1880"), count=5)
    assert [(item["reason"], item["title"][:9]) for item in found if item["aside"]] == [("aside:genre:landscapes", "Mountains")]


def test_no_step_aside_leaves_what_a_photograph_shows(library, catalogue, image_bytes):
    fill(catalogue, *(photo("commons", number, f"Flowers {number}") for number in range(1, 8)),
         *(photo("commons", number, f"Fruit {number}", year=1900) for number in range(11, 41)),
         *(photo("commons", number, f"Mountains {number}") for number in range(41, 71)))
    start = add(library, image_bytes, "white flowers", source="unsplash", source_id="abcdefg")
    found = near(library, catalogue, start=start, count=7)
    assert len(found) == 7 and {item["reason"] for item in found} == {"subject:flowers"}


# Christmas


@pytest.mark.parametrize(("title", "subjects"), [
    ("a christmas tree with ornaments and lights", {"christmas"}),
    ("closeup photo of baubles on christmas tree", {"christmas"}),
    ("several miniature green-and-white pine tree table decors", {"christmas"}),
    ("a christmas tree in a snowy forest", {"christmas", "winter", "forests"}),
    ("a tree on a hill", {"forests"}),
    ("a beach on christmas island", {"sea"}),
    ("Santa Maria della Salute, Venice", {"venice"}),
])
def test_a_christmas_tree_is_no_forest(library, image_bytes, title, subjects):
    art = add(library, image_bytes, title, source="unsplash", source_id="abcdefg")
    assert similar.labels(art).subjects == subjects


def test_christmas_leads_to_christmas_or_nowhere(library, catalogue, image_bytes):
    fill(catalogue, photo("commons", 1, "Cedars of Lebanon, trees"), photo("commons", 2, "A coast"),
         photo("commons", 3, "Still life with fruit"))
    start = add(library, image_bytes, "a red ornament hanging from a christmas tree", source="unsplash", source_id="abcdefg")
    assert near(library, catalogue, start=start, count=3) == []
    fill(catalogue, photo("commons", 4, "Sapin de Noël, Paris"))
    assert [(item["source_id"], item["reason"]) for item in near(library, catalogue, start=start, count=3)] == [
        ("4", "subject:christmas")]


def test_commons_does_not_drown_the_other_museums(library, catalogue, image_bytes):
    fill(catalogue, *(photo("commons", number, f"Mountains {number}") for number in range(1, 201)),
         *(photo("nga", number, f"Mountains {number}") for number in range(301, 311)))
    start = add(library, image_bytes, "mountains", source="unsplash", source_id="abcdefg")
    sources = Counter(near(library, catalogue, start=start, chance=random.Random(seed))[0]["source"] for seed in range(60))
    assert sources["nga"] >= 20 and sources["commons"] >= 20


# Unsplash


class Unsplash:
    """Unsplash's adapter, whose every page has one photograph per title given."""

    FILTERS, OFFERS, NEEDS_KEY = frozenset({"orientation"}), ("photograph",), True

    def __init__(self, *titles, **changes):
        self.items = [photo("unsplash", f"photo-{number}", title, f"Person {number}", "", subjects=["nature"],
                            license="UNSPLASH", **changes) for number, title in enumerate(titles)]
        self.asked = []

    def search(self, criteria, cursor):
        self.asked.append((criteria.query, criteria.orientation))
        return self.items, None


@pytest.fixture
def lake(library, catalogue, image_bytes, tmp_path):
    fill(catalogue, photo("commons", 1, "A lake"))
    keys.use(tmp_path)
    return add(library, image_bytes, "a lake surrounded by mountains", "Jane Doe", source="unsplash", source_id="abcdefg")


def test_a_photograph_of_unsplash_goes_on_there_with_a_key(library, catalogue, lake):
    keys.set("unsplash", "a-key-for-tests")
    adapter = Unsplash("a nude by a lake", "green mountains", "fog")
    options = {"start": lake, "searcher": Searcher({"unsplash": adapter})}
    found = near(library, catalogue, (*MUSEUMS, "unsplash"), count=2, **options)
    assert [(item["source_id"], item["reason"]) for item in found] == [
        ("photo-1", "subject:mountains"), ("photo-2", "search")]
    assert set(adapter.asked) == {("lake mountains", "landscape")}
    # Turned off by the household, it is not asked.
    assert ids(near(library, catalogue, **options)) == {("commons", "1")}


def test_a_hurtful_photograph_of_unsplash_gives_way_to_the_next(library, catalogue, lake):
    keys.set("unsplash", "a-key-for-tests")
    searcher = Searcher({"unsplash": Unsplash("slave quarters by a lake", "green mountains")})
    found = near(library, catalogue, ["unsplash"], start=lake, searcher=searcher)
    assert ids(found) == {("unsplash", "photo-1")}


@pytest.mark.parametrize(("title", "query"), [
    ("a christmas tree with ornaments and lights", "christmas tree ornaments lights"),
    ("closeup photo of baubles on christmas tree", "baubles christmas tree"),
    ("several miniature green-and-white pine tree table decors", "christmas miniature green white pine tree"),
    ("selective focus photography of pink petaled flower", "pink petaled flower"),
    ("low angle photo of cherry blossoms tree", "cherry blossoms tree"),
    ("red, pink, and yellow flowering plants", "red pink yellow flowering plants"),
    ("Bird's-eye view of an autumn forest", "autumn forest"),
    ("black and white photo of a black and white cat", "black white cat"),
    ("bokeh photography", None),
    ("Photo by Jane Doe", None),
])
def test_the_search_describes_the_picture_not_the_way_it_was_taken(library, catalogue, image_bytes, tmp_path, title, query):
    keys.use(tmp_path)
    keys.set("unsplash", "a-key-for-tests")
    adapter = Unsplash("fog")
    start = add(library, image_bytes, title, source="unsplash", source_id="abcdefg")
    near(library, catalogue, ["unsplash"], start=start, searcher=Searcher({"unsplash": adapter}))
    assert [asked for asked, _orientation in adapter.asked] == ([query] if query else [])


def test_a_radio_searches_only_for_the_subjects_still_wanted(library, catalogue, image_bytes, tmp_path):
    keys.use(tmp_path)
    keys.set("unsplash", "a-key-for-tests")
    adapter = Unsplash("fog")
    start = add(library, image_bytes, "pink flowers near a christmas tree", source="unsplash", source_id="abcdefg")
    for tag in ("subject:flowers", "subject:christmas", "genre:landscapes"):
        near(library, catalogue, ["unsplash"], start=start, wanted=similar.only([tag]), searcher=Searcher({"unsplash": adapter}))
    assert [asked for asked, _orientation in adapter.asked] == ["pink flowers", "pink christmas tree"]


@pytest.mark.parametrize("problem", ["no key", "nothing new", "too small", "down"])
def test_the_catalogue_goes_on_when_unsplash_cannot(library, catalogue, lake, problem):
    if problem != "no key":
        keys.set("unsplash", "a-key-for-tests")
    adapter = Unsplash("a lake", **({"width": 3000, "height": 2000} if problem == "too small" else {}))
    if problem == "nothing new":
        library.mark_seen("unsplash", "photo-0")
    if problem == "down":
        adapter.search = lambda *_: (_ for _ in ()).throw(OSError("down"))
    found = near(library, catalogue, (*MUSEUMS, "unsplash"), start=lake, searcher=Searcher({"unsplash": adapter}))
    assert ids(found) == {("commons", "1")}
    assert problem != "no key" or adapter.asked == []


# Words


def test_every_reason_has_words_in_both_languages():
    app = Flask(__name__)
    i18n.init_app(app, lambda: "auto")
    reasons = ["artist", "epoch", "search", *(f"subject:{key}" for key in similar.SUBJECTS),
               *(f"theme:{key}" for key in similar.rules.COLLECTIONS), *(f"genre:{key}" for key in similar.rules.CATEGORIES),
               *(f"aside:epoch:{key}" for key in similar.EPOCHS), *(f"aside:genre:{key}" for key in similar.NEIGHBOURS)]
    said = {}
    for language in ("en", "fr"):
        with app.test_request_context(headers={"Accept-Language": language}):
            said[language] = {reason: similar.reason_text(reason) for reason in reasons}
    assert said["en"]["artist"] == "Same artist" and said["fr"]["artist"] == "Même artiste"
    assert said["fr"]["subject:flowers"] == "Fleurs" and said["fr"]["subject:christmas"] == "Noël"
    assert said["fr"]["epoch"] == "Même époque"
    assert said["fr"]["aside:epoch:1600-1699"] == "Un pas de côté : même sujet, 1600 – 1699"
    assert said["fr"]["aside:genre:landscapes"] == "Un pas de côté : même époque, Paysages"


def test_the_genres_and_the_sources_named_here_exist():
    assert {genre for genre, _words, _codes in similar.SUBJECTS.values()} - {None} <= set(similar.rules.SHOWN)
    assert [key for key, (genre, _words, _codes) in similar.SUBJECTS.items() if genre is None] == ["christmas"]
    assert set(similar.NEIGHBOURS) == set(similar.rules.SHOWN) and set(similar.SUBJECT_NAMES) == set(similar.SUBJECTS)
    assert set(MUSEUMS) <= set(providers.ADAPTERS)
