"""The single search over several providers, with fake adapters. No network."""

import json
import threading
import time

import pytest

from art_frames.network import FetchError
from art_frames.providers import ADAPTERS, Criteria
from art_frames.search import OK, PARTIAL, TIMEOUT, TTL, UNAVAILABLE, Searcher


def work(source, number, **fields):
    item = {
        "source": source,
        "source_id": str(number),
        "title": f"{source} work {number}",
        "artist": "Claude Monet",
        "year": "1899",
        "work_type": "painting",
        "width": 4000,
        "height": 2500,
        "license": "CC0",
        "subjects": ["landscapes"],
        "thumb": "https://images.example.test/thumb.jpg",
    }
    return item | fields


class Fake:
    """An adapter that serves fixed pages. Its cursor is the page number, like the museums'."""

    def __init__(self, *pages, filters=(), error=None, gate=None):
        self.pages, self.FILTERS, self.error, self.gate = pages, frozenset(filters), error, gate
        self.calls = []

    def search(self, criteria, cursor=None):
        self.calls.append((criteria, cursor))
        if self.gate:
            assert self.gate.wait(5)
        if self.error:
            raise self.error
        page = cursor or 1
        items = self.pages[page - 1] if self.pages else []
        return list(items), page + 1 if page < len(self.pages) else None


def ids(results):
    return [f"{item['source']}:{item['source_id']}" for item in results.items]


def test_defaults():
    assert TIMEOUT == 6 and TTL == 3600
    assert Searcher().adapters is ADAPTERS


def test_results_take_turns_between_providers():
    searcher = Searcher({"a": Fake([work("a", n) for n in (1, 2, 3)]), "b": Fake([work("b", 1)])})
    results = searcher.search(Criteria("water"), ["a", "b"])
    assert ids(results) == ["a:1", "b:1", "a:2", "a:3"]
    assert results.status == {"a": OK, "b": OK} and results.cursor is None


def test_only_the_checked_providers_are_asked():
    other = Fake([work("b", 1)])
    results = Searcher({"a": Fake([work("a", 1)]), "b": other}).search(Criteria("water"), ["a"])
    assert ids(results) == ["a:1"] and not other.calls
    with pytest.raises(ValueError):
        Searcher({}).search(Criteria("water"), ["nowhere"])


def test_providers_are_asked_in_parallel():
    barrier = threading.Barrier(2)

    class Meeting(Fake):
        def search(self, criteria, cursor=None):
            barrier.wait(2)  # breaks unless both searches run at once
            return super().search(criteria, cursor)

    searcher = Searcher({"a": Meeting([work("a", 1)]), "b": Meeting([work("b", 1)])})
    assert ids(searcher.search(Criteria("water"), ["a", "b"])) == ["a:1", "b:1"]


@pytest.mark.parametrize("error", [FetchError("HTTP 503", status=503), OSError("down"), KeyError("bug")])
def test_a_broken_provider_keeps_the_others_and_is_retried(error):
    broken = Fake([work("b", 1)], error=error)
    searcher = Searcher({"a": Fake([work("a", 1)]), "b": broken})
    results = searcher.search(Criteria("water"), ["a", "b"])
    assert ids(results) == ["a:1"] and results.status == {"a": OK, "b": UNAVAILABLE}
    broken.error = None  # failures are not cached
    again = searcher.search(Criteria("water"), ["a", "b"], results.cursor)
    assert ids(again) == ["b:1"] and again.status == {"b": OK} and again.cursor is None


def test_a_slow_provider_does_not_hold_the_others_back():
    gate = threading.Event()
    slow = Fake([work("b", 1)], gate=gate)
    searcher = Searcher({"a": Fake([work("a", 1)], [work("a", 2)]), "b": slow}, timeout=0.05)
    started = time.monotonic()
    results = searcher.search(Criteria("water"), ["a", "b"])
    assert time.monotonic() - started < 2
    assert ids(results) == ["a:1"] and results.status == {"a": OK, "b": PARTIAL}
    second = searcher.search(Criteria("water"), ["a", "b"], results.cursor)
    assert ids(second) == ["a:2"] and second.status == {"a": OK, "b": PARTIAL}
    assert len(slow.calls) == 1  # the request still running is awaited again, not doubled
    gate.set()
    searcher.timeout = 2
    third = searcher.search(Criteria("water"), ["a", "b"], second.cursor)
    assert ids(third) == ["b:1"] and third.status == {"b": OK} and third.cursor is None


def test_load_more_advances_each_active_provider_without_duplicates():
    a = Fake([work("a", 1), work("a", 2)], [work("a", 2), work("a", 3)], [work("a", 1), work("a", 4)])
    b = Fake([work("b", 1)], [work("b", 1), work("b", 2)])
    searcher = Searcher({"a": a, "b": b})
    shown, cursor = [], None
    for _ in range(3):
        results = searcher.search(Criteria("water"), ["a", "b"], cursor)
        shown += ids(results)
        cursor = json.loads(json.dumps(results.cursor))  # it must survive a round trip through a page
    assert shown == ["a:1", "b:1", "a:2", "a:3", "b:2", "a:4"]
    assert cursor is None
    assert [position for _, position in a.calls] == [None, 2, 3]
    assert [position for _, position in b.calls] == [None, 2]


def test_a_page_repeating_one_work_shows_it_once():
    searcher = Searcher({"a": Fake([work("a", 1), work("a", 1)])})
    assert ids(searcher.search(Criteria("water"), ["a"])) == ["a:1"]


def test_the_same_work_prefers_the_museum_to_commons():
    same = {"title": "Water Lilies", "artist": "Claude Monet", "year": "1899"}
    copy = {"title": "water lilies.", "artist": "CLAUDE  MONET (French, 1840–1926)", "year": "c. 1899"}
    searcher = Searcher({"commons": Fake([work("commons", 1, **copy)]), "met": Fake([work("met", 9, **same)])})
    assert ids(searcher.search(Criteria("water"), ["commons", "met"])) == ["met:9"]


def test_the_same_work_is_not_repeated_by_a_later_page():
    same = {"title": "Étude", "year": "1899"}
    searcher = Searcher(
        {
            "a": Fake([work("a", 1, **same)], [work("a", 2)]),
            "b": Fake([work("b", 1)], [work("b", 2, title="Etude", year="1899")]),
        }
    )
    first = searcher.search(Criteria("water"), ["a", "b"])
    assert ids(searcher.search(Criteria("water"), ["a", "b"], first.cursor)) == ["a:2"]


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ({"title": "Water Lilies", "year": "1899"}, {"title": "Water Lilies", "year": "1906"}),
        ({"title": "Water Lilies"}, {"title": "Water Lilies", "artist": "Alfred Sisley"}),
        ({"title": "Study", "artist": "Unknown artist"}, {"title": "Study", "artist": "Unknown artist"}),
        ({"title": ""}, {"title": ""}),
    ],
)
def test_different_or_unidentified_works_are_kept(first, second):
    searcher = Searcher({"a": Fake([work("a", 1, **first)]), "b": Fake([work("b", 1, **second)])})
    assert ids(searcher.search(Criteria("water"), ["a", "b"])) == ["a:1", "b:1"]


def test_one_museum_may_hold_two_works_with_the_same_label():
    searcher = Searcher({"a": Fake([work("a", 1, title="Study"), work("a", 2, title="Study")])})
    assert ids(searcher.search(Criteria("water"), ["a"])) == ["a:1", "a:2"]


@pytest.mark.parametrize(
    ("criteria", "name", "rejected"),
    [
        (Criteria("water", uhd=True), "uhd", {"width": 3400, "height": 2000}),
        (Criteria("water", uhd=True), "uhd", {"width": None, "height": None}),
        (Criteria("water", orientation="landscape"), "orientation", {"width": 2000, "height": 3000}),
        (Criteria("water", orientation="portrait"), "orientation", {}),
        (Criteria("water", work_type="painting"), "work_type", {"work_type": None}),
        (Criteria("monet", artist=True), "artist", {"artist": "Alfred Sisley"}),
        (Criteria("water", date_begin=1890), "period", {"year": "1880"}),
        (Criteria("water", date_end=1900), "period", {"year": "1906–8"}),
        (Criteria("water", date_begin=1), "period", {"year": "500 B.C."}),
        (Criteria("water", date_begin=1890), "period", {"year": ""}),
    ],
)
def test_criteria_the_api_does_not_filter_are_checked_afterwards(criteria, name, rejected):
    good = {"width": 2500, "height": 4000} if criteria.orientation == "portrait" else {}
    if criteria.uhd:
        good = {"width": 3810, "height": 2160}  # at most 5 % enlargement
    page = [work("a", 1, title="Kept", **good), work("a", 2, **rejected)]
    results = Searcher({"a": Fake(page)}).search(criteria, ["a"])
    assert ids(results) == ["a:1"]
    # An adapter that declares the criterion is trusted. Shown despite doubts: an unknown size or type is one.
    trusted = Searcher({"a": Fake(page, filters=[name])}).search(criteria, ["a"], reveal=True)
    assert sorted(ids(trusted)) == ["a:1", "a:2"]  # in any order: the ranking may put a 4K one first


def test_sizes_are_requested_when_orientation_is_checked_afterwards():
    adapter = Fake([])
    Searcher({"a": adapter}).search(Criteria("water", orientation="landscape"), ["a"])
    assert adapter.calls[0][0].sizes


def test_answers_are_cached_one_hour_per_provider_criteria_and_cursor():
    now = [1000.0]
    a, b = Fake([work("a", 1)], [work("a", 2)]), Fake([work("b", 1)])
    searcher = Searcher({"a": a, "b": b}, clock=lambda: now[0])
    first = searcher.search(Criteria("water"), ["a", "b"])
    first.items[0]["title"] = "changed by the caller"
    now[0] += TTL - 1
    assert searcher.search(Criteria("water"), ["a", "b"]).items[0]["title"] == "a work 1"
    assert len(a.calls) == len(b.calls) == 1
    searcher.search(Criteria("water"), ["a"], first.cursor)  # another position
    searcher.search(Criteria("lilies"), ["a"])  # other criteria
    assert len(a.calls) == 3
    now[0] += 2
    searcher.search(Criteria("water"), ["a"])
    assert len(a.calls) == 4


# Old and modern photographs


def photos(source="a"):
    eras = ("old", "modern", None)
    items = [work(source, n, work_type="photograph", era=era) for n, era in enumerate(eras, 1)]
    return Fake(items, filters={"work_type", "period"})


@pytest.mark.parametrize("era, expected", [("old", ["a:1"]), ("modern", ["a:2"]), (None, ["a:1", "a:2", "a:3"])])
def test_the_search_filters_photographs_by_their_date(era, expected):
    # A period the adapter claims to filter does not excuse the era.
    assert ids(Searcher({"a": photos()}).search(Criteria("x", era=era), ["a"], reveal=True)) == expected
    adapter = photos()
    Searcher({"a": adapter}).search(Criteria("x", era=era), ["a"])
    assert adapter.calls[0][0].era == era


def test_a_wrong_era_is_not_counted_as_hidden_by_the_content_filters():
    assert Searcher({"a": photos()}).search(Criteria("x", era="old"), ["a"]).hidden == 0


def test_merged_results_are_ranked_main_word_in_title_then_subjects_then_kind_then_4k():
    mine = [
        work("a", 1, artist="Berthe Morisot", title="A quiet field", subjects=["landscapes"], work_type="print"),
        work("a", 2, artist="Alfred Sisley", title="A quiet field", subjects=["flowers"], width=1000, height=600),
        work("a", 3, artist="Camille Pissarro", title="A quiet field", subjects=["flowers"]),
        work("a", 4, artist="Mary Cassatt", title="Flowers in a vase", subjects=[], work_type="drawing"),
        work("a", 5, artist="Paul Cezanne", title="Bouquet", subjects=[]),
    ]
    searcher = Searcher({"a": Fake(mine), "b": Fake([work("b", 1, artist="Edgar Degas", title="Field", subjects=["flowers"])])})
    results = searcher.search(Criteria("flowers"), ["a", "b"], reveal=True)  # reveal: doubtful works stay in the list
    # title first, even for a drawing; then subjects (4K before small, ties in the current order);
    # then the rest, paintings before prints
    assert ids(results) == ["a:4", "b:1", "a:3", "a:2", "a:5", "a:1"]


def test_ranking_keeps_the_page_order_when_nothing_tells_works_apart():
    searcher = Searcher({"a": Fake([work("a", n) for n in (1, 2, 3)]), "b": Fake([work("b", 1)])})
    assert ids(searcher.search(Criteria("water"), ["a", "b"])) == ["a:1", "b:1", "a:2", "a:3"]


def test_the_main_term_comes_before_its_variants():
    items = [work("a", 1, artist="Berthe Morisot", title="A flower"), work("a", 2, artist="Alfred Sisley", title="Flowers")]
    results = Searcher({"a": Fake(items)}).search(Criteria("fleurs"), ["a"], translate=True)
    assert ids(results) == ["a:2", "a:1"]  # "flowers", the main term, before the variant "flower"


def test_nasa_comes_after_the_museums_even_when_asked_first():
    both = {"nasa": Fake([work("nasa", 1, artist="NASA", title="Flowers")]),
            "a": Fake([work("a", 1, artist="Alfred Sisley", title="Flowers")])}
    assert ids(Searcher(both).search(Criteria("flowers"), ["nasa", "a"])) == ["a:1", "nasa:1"]


def test_an_artist_search_is_not_ranked():
    items = [work("a", 1, title="Haystacks"), work("a", 2, title="Monet")]
    results = Searcher({"a": Fake(items)}).search(Criteria("monet", artist=True), ["a"])
    assert ids(results) == ["a:1", "a:2"]


def test_a_dutch_title_from_the_rijksmuseum_comes_before_an_english_work_with_the_word_only_in_its_subjects():
    english = work("a", 1, artist="Alfred Sisley", title="A quiet field", subjects=["flowers"])
    dutch_title = work("rijks", 1, artist="Jan van Huysum", title="Bloemen in een vaas", subjects=[])
    results = Searcher({"a": Fake([english]), "rijks": Fake([dutch_title])}).search(
        Criteria("fleurs"), ["a", "rijks"], translate=True, reveal=True)
    assert ids(results) == ["rijks:1", "a:1"]


def test_a_french_title_from_commons_comes_before_an_english_work_with_the_word_only_in_its_subjects():
    english = work("a", 1, artist="Alfred Sisley", title="A quiet field", subjects=["flowers"])
    french = work("commons", 1, artist="Claude Monet", title="Fleurs au jardin", subjects=[])
    results = Searcher({"a": Fake([english]), "commons": Fake([french])}).search(
        Criteria("fleurs"), ["a", "commons"], translate=True, reveal=True)
    assert ids(results) == ["commons:1", "a:1"]
