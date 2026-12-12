"""The shared search filters: the saved criteria, what each museum's results go through, and Find art. No network."""

import base64
import html
import json
import re

import pytest
from werkzeug.datastructures import MultiDict

from art_frames.filters import SearchFilters
from art_frames.providers import ADAPTERS, STRICT, ContentFilter
from art_frames.search import Searcher
from art_frames.web import create_app

PASSWORD = "correct horse battery"
FRENCH = {"Accept-Language": "fr-CH,fr;q=0.9,en;q=0.8"}
ENABLED = ["met", "nga", "rijks"]
OPEN = ContentFilter(painting=frozenset(), photograph=frozenset())


def args(**values):
    return MultiDict([(key, item) for key, value in values.items()
                      for item in (value if isinstance(value, list) else [value])])


def work(source="met", ident="1", **changes):
    base = {"source": source, "source_id": ident, "title": f"Meadow {ident}", "artist": "Jane Doe", "year": "1870",
            "work_type": "painting", "era": None, "subjects": ["Landscapes"], "image": "https://example.org/a.jpg",
            "thumb": "https://example.org/a.jpg", "source_url": "https://example.org", "license": "CC0",
            "rights": "Public domain", "width": 5000, "height": 3000}
    return {**base, **changes}


class Museum:
    """A provider that gives back the same records whatever it is asked, and remembers the questions."""

    def __init__(self, items, filters=frozenset(), pages=1):
        self.items, self.FILTERS, self.pages, self.asked = items, filters, pages, []

    def search(self, criteria, cursor=None):
        self.asked.append(criteria)
        page = cursor or 1
        items = [{**item, "source_id": f"{item['source_id']}-{page}", "title": f"{item['title']} p{page}"}
                 for item in self.items]
        return items, page + 1 if page < self.pages else None


# Defaults


def test_4k_and_the_content_filter_are_on_by_default_and_any_orientation():
    filters = SearchFilters()
    assert filters.uhd and filters.orientation is None and filters.content == STRICT
    assert SearchFilters.from_args(args(), STRICT).orientation is None  # "Any": no landscape filter
    assert SearchFilters.from_args(args(orientation="landscape"), STRICT).orientation == "landscape"
    assert "orientation" not in SearchFilters().to_args(STRICT)
    assert SearchFilters(orientation="landscape").to_args(STRICT)["orientation"] == "landscape"
    assert filters.museums == () and filters.sources(ENABLED) == ENABLED  # every museum the household enabled
    assert filters.types == () and filters.era is None and not filters.artist
    assert (filters.date_begin, filters.date_end) == (None, None)
    assert filters.masked == 5  # nudes in paintings, illustrations and prints; nudes and violence in photographs


def test_an_address_without_filters_takes_the_households_content_filter():
    household = ContentFilter(painting=frozenset(), photograph=frozenset({"violence"}))
    filters = SearchFilters.from_args(args(q="snow"), household)
    assert filters == SearchFilters(query="snow", content=household)
    assert filters.to_args(household) == {"q": "snow"}


# The criteria are saved as they are


FULL = SearchFilters(query="snow", artist=True, museums=("met", "nga"), types=("painting", "photograph"), era="old",
                     date_begin=1850, date_end=1900, orientation=None, uhd=False, content=OPEN)


@pytest.mark.parametrize("filters", [SearchFilters(), FULL])
def test_the_criteria_survive_saving_as_json(filters):
    assert SearchFilters.from_dict(json.loads(json.dumps(filters.to_dict()))) == filters


@pytest.mark.parametrize("filters", [SearchFilters(query="x"), FULL])
def test_the_criteria_survive_the_page_address(filters):
    assert SearchFilters.from_args(MultiDict(filters.to_args(STRICT)), STRICT) == filters


@pytest.mark.parametrize("data", [
    {"museum": ["met"]},  # a mistyped key must not quietly widen a saved search
    {"types": ["sculpture"]}, {"era": "ancient"}, {"orientation": "square"}, {"date_begin": "soon"},
    {"content": {"painting": ["gore"]}},
])
def test_saved_criteria_that_make_no_sense_are_refused(data):
    with pytest.raises(ValueError):
        SearchFilters.from_dict(data)


def test_a_saved_museum_the_household_turned_off_is_not_searched():
    assert SearchFilters(museums=("artic", "nga")).sources(ENABLED) == ["nga"]
    assert SearchFilters(museums=("artic",)).sources(ENABLED) == []  # never "all" instead


def test_the_address_is_read_with_care():
    filters = SearchFilters.from_args(args(q=" snow ", museum=["nga", "met"], type="painting", orientation="any",
                                           uhd="0", **{"from": "1900", "to": "1850"}), STRICT)
    assert filters.query == "snow" and filters.museums == ("met", "nga")
    assert (filters.date_begin, filters.date_end) == (1850, 1900)
    assert filters.orientation is None and not filters.uhd
    assert SearchFilters.from_args(args(source="met"), STRICT).museums == ("met",)  # older links
    assert SearchFilters.from_args(args(era="old"), STRICT).types == ("photograph",)
    assert SearchFilters.from_args(args(type="painting", era="old"), STRICT).era is None
    for bad in ({"era": "ancient"}, {"from": "soon"}, {"type": "sculpture"}, {"orientation": "square"}):
        with pytest.raises(ValueError):
            SearchFilters.from_args(args(**bad), STRICT)


def test_one_button_changes_one_filter():
    filters = SearchFilters()
    assert filters.toggled("type:painting").types == ("painting",)
    assert filters.toggled("type:painting").toggled("type:painting").types == ()
    assert not filters.toggled("uhd").uhd
    assert filters.toggled("artist").artist
    assert filters.toggled("orientation:portrait").orientation == "portrait"
    assert filters.toggled("orientation:any").orientation is None
    old = filters.toggled("type:photograph").toggled("era:old")
    assert old.era == "old" and old.toggled("era:old").era is None
    assert old.toggled("type:photograph") == filters
    shown = filters.toggled("hide:painting:nudity")
    assert shown.content.painting == frozenset() and shown.masked == 4
    assert shown.toggled("hide:painting:nudity") == filters
    with pytest.raises(ValueError):
        filters.toggled("hide:painting:gore")


def test_a_filter_is_removed_alone():
    assert FULL.without("museums", STRICT).museums == ()
    assert FULL.without("types", STRICT).types == () and FULL.without("types", STRICT).era is None
    period = FULL.without("period", STRICT)
    assert (period.date_begin, period.date_end) == (None, None) and period.types == FULL.types
    assert FULL.without("orientation", STRICT).orientation is None
    assert not SearchFilters().without("uhd", STRICT).uhd
    assert not FULL.without("artist", STRICT).artist
    assert FULL.without("content", STRICT).content == STRICT


def test_both_types_ask_each_for_its_own_and_the_era_is_only_the_photographs():
    painting, photograph = SearchFilters(query="x", types=("painting", "photograph"), era="old").criteria()
    assert (painting.work_type, painting.era) == ("painting", None)
    assert (photograph.work_type, photograph.era) == ("photograph", "old")
    (only,) = SearchFilters(query="x").criteria()
    assert only.work_type is None and only.uhd and only.orientation is None


# Each museum's results go through the filters it does not apply itself


# What a museum might answer although it was not asked for it, and unknown values: all are left out.
WRONG = {
    "uhd": [{"width": 1000, "height": 700}, {"width": None, "height": None}],
    "orientation": [{"width": 3000, "height": 5000}, {"width": None, "height": None}],
    "work_type": [{"work_type": "photograph"}, {"work_type": None}],
    "period": [{"year": "1950"}, {"year": ""}],
    "artist": [{"artist": "John Smith"}, {"artist": ""}],
}


@pytest.mark.parametrize("source", sorted(ADAPTERS))
def test_art_frames_applies_what_a_museum_cannot(source):
    own = ADAPTERS[source].FILTERS
    bad = [work(source, f"{name}{n}", title=f"Bad {name} {n}", **change)
           for name, changes in WRONG.items() if name not in own for n, change in enumerate(changes)]
    museum = Museum([work(source, "good"), *bad], own)
    filters = SearchFilters(query="Doe", artist=True, types=("painting",), date_begin=1850, date_end=1900,
                            orientation="landscape")
    results = Searcher({source: museum}).find(filters, [source])
    assert [item["source_id"] for item in results.items] == ["good-1"]
    asked = museum.asked[0]
    assert (asked.work_type, asked.date_begin, asked.date_end, asked.artist) == ("painting", 1850, 1900, True)
    assert asked.uhd and asked.orientation == "landscape"


def test_several_museums_types_and_an_era_are_all_respected():
    records = [work(ident="p"), work(ident="old", work_type="photograph", era="old"),
               work(ident="new", work_type="photograph", era="modern", year="1880"),
               work(ident="other", work_type=None)]
    met, nga, rijks = Museum(records), Museum([work("nga", "n")]), Museum([work("rijks", "r")])
    searcher = Searcher({"met": met, "nga": nga, "rijks": rijks})
    filters = SearchFilters(query="x", museums=("met", "nga"), types=("painting", "photograph"), era="old",
                            date_begin=1850, date_end=1900)
    results = searcher.find(filters, ENABLED)
    assert sorted(item["source_id"] for item in results.items) == ["n-1", "old-1", "p-1"]
    assert rijks.asked == [] and results.status == {"met": "ok", "nga": "ok"}


def test_a_later_page_follows_on_without_repeats():
    searcher = Searcher({"met": Museum([work()], pages=3)})
    filters = SearchFilters(query="x")
    second = searcher.page(filters, ["met"], 2)
    assert [item["source_id"] for item in second.items] == ["1-2"] and second.cursor
    assert searcher.page(filters, ["met"], 3).cursor is None
    assert searcher.page(filters, ["met"], 4).items == []


def test_a_museum_that_fails_is_named_and_the_others_answer():
    class Broken(Museum):
        def search(self, criteria, cursor=None):
            raise OSError("down")

    results = Searcher({"met": Broken([]), "nga": Museum([work("nga")])}).find(SearchFilters(query="x"), ["met", "nga"])
    assert results.status == {"met": "unavailable", "nga": "ok"} and isinstance(results.errors["met"], OSError)
    assert len(results.items) == 1


# Find art


@pytest.fixture
def museums(monkeypatch):
    asked = {}
    records = {
        "met": [work("met", "1", title="Snow at Met"), work("met", "2", title="Late snow", year="1950"),
                work("met", "3", title="Snow photo", work_type="photograph"),
                work("met", "4", title="Nude in snow")],
        "nga": [work("nga", "5", title="Snow at NGA"), work("nga", "6", title="Small snow", width=900, height=600)],
        "rijks": [work("rijks", "7", title="Snow at Rijks")],
    }
    for source, items in records.items():
        def search(criteria, cursor=None, source=source, items=items):
            asked.setdefault(source, []).append(criteria)
            return [dict(item) for item in items], None

        monkeypatch.setattr(ADAPTERS[source], "search", search)
        monkeypatch.setattr(ADAPTERS[source], "FILTERS", frozenset())
    return asked


@pytest.fixture
def client(tmp_path):
    app = create_app(tmp_path, password=PASSWORD, testing=True)
    configs = app.extensions["configs"]
    config = configs.load()
    config.art.sources = ENABLED
    configs.save(config)
    return app.test_client()


def get(client, path, **headers):
    token = base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()
    return client.get(path, headers={"Authorization": "Basic " + token, **headers})


def page(client, path, **headers):
    response = get(client, path, **headers)
    assert response.status_code == 200, response.text
    return html.unescape(response.text)


def found(text):
    return sorted(title for title in re.findall(r"<h2>([^<]+)</h2>", text) if "snow" in title.lower())


QUERY = "/discover?q=snow&museum=met&museum=nga&type=painting&from=1850&to=1900"


def test_find_art_respects_several_museums_a_type_and_a_period(client, museums):
    assert found(page(client, QUERY)) == ["Snow at Met", "Snow at NGA"]
    assert "rijks" not in museums


def test_find_art_searches_every_enabled_museum_by_default(client, museums):
    text = page(client, "/discover?q=snow")
    assert set(museums) == set(ENABLED)
    assert "Nude in snow" not in found(text) and "Small snow" not in found(text)
    assert re.search(r"1 work hidden\W+<a [^>]*reveal=1[^>]*>show</a>", text)
    assert "Nude in snow" in found(page(client, "/discover?q=snow&reveal=1"))


def test_find_art_refuses_a_museum_that_is_not_enabled(client, museums):
    assert get(client, "/discover?q=snow&museum=artic").status_code == 400


def test_the_filters_are_buttons_and_need_no_script(client, museums):
    text = page(client, "/discover?q=snow")
    assert re.search(r'<button[^>]+name="toggle" value="uhd" aria-pressed="true"', text)
    assert re.search(r'<button[^>]+name="toggle" value="type:painting" aria-pressed="false"', text)
    assert re.search(r'<button[^>]+value="hide:photograph:violence" aria-pressed="true"', text)
    panel = text.split('data-filter="content"')[1].split("</details>")[0]
    assert 'type="checkbox"' not in panel and "Content filters" in panel
    assert 'type="checkbox" name="museum" value="met" checked' in text


def test_a_pressed_button_goes_to_an_address_that_holds_the_filters(client, museums):
    response = get(client, "/discover?q=snow&uhd=1&orientation=landscape&toggle=type:painting")
    assert response.status_code == 302
    location = response.headers["Location"]
    assert "type=painting" in location and "toggle" not in location and "q=snow" in location
    text = page(client, location)
    assert re.search(r'value="type:painting" aria-pressed="true"', text)
    assert get(client, "/discover?toggle=hide:painting:gore").status_code == 400


def test_all_museums_checked_means_all(client, museums):
    response = get(client, "/discover?q=snow&museum=met&museum=nga&museum=rijks&toggle=artist")
    assert "museum=" not in response.headers["Location"]


def test_the_filters_stay_in_the_links_of_the_page(client, museums):
    text = page(client, QUERY + "&reveal=1")
    remove = re.search(r'<a class="chip-remove" href="([^"]+)" aria-label="Remove filter: Period"', text).group(1)
    assert "museum=met" in remove and "type=painting" in remove and "from=" not in remove
    assert re.search(r'<a [^>]*class="[^"]*clear-filters[^"]*" href="/discover\?[^"]*q=snow', text)
    show = re.search(r'formaction="(/screen/show-artwork\?[^"]+)"', text).group(1)
    assert "museum=met" in show and "museum=nga" in show and "from=1850" in show


def test_the_summary_reads_in_french(client, museums):
    text = page(client, QUERY + "&orientation=any", **FRENCH)
    summary = re.search(r'<span class="filter-summary-text">(.*?)</span>', text, re.S).group(1)
    assert " ".join(summary.split()) == "2 musées · peinture · 1850–1900 · 4K"
    for words in ("Tout effacer", "Masqués", "Violence et macabre", "Tout sélectionner",
                  "Les œuvres au contenu incertain sont toujours masquées."):
        assert words in text, words
    assert "1 œuvre masquée" in page(client, "/discover?q=snow", **FRENCH)
