"""The dictionary that turns a French search into English ones, and what the search does with it. No network."""

import base64
import html
import json
import re
from pathlib import Path

import pytest

from art_frames import query_terms
from art_frames.filters import SearchFilters
from art_frames.providers import ADAPTERS, Criteria
from art_frames.query_terms import terms
from art_frames.search import Searcher
from art_frames.web import create_app

AUTH = {"Authorization": "Basic " + base64.b64encode(b"dayframe:correct horse battery").decode()}


def work(source, number, **fields):
    item = {"source": source, "source_id": str(number), "title": f"{source} work {number}", "artist": "Jane Doe",
            "year": "1899", "work_type": "painting", "width": 4000, "height": 2500, "license": "CC0",
            "subjects": ["landscapes"], "thumb": "https://images.example.test/thumb.jpg"}
    return item | fields


class Fake:
    """An adapter that answers each query with its own work, and remembers what it was asked."""

    FILTERS = frozenset()

    def __init__(self, source):
        self.source, self.asked = source, []

    def search(self, criteria, cursor=None):
        self.asked.append(criteria.query)
        return [work(self.source, criteria.query.replace(" ", "-"), title=f"{self.source} {criteria.query}")], None


# The dictionary


def test_the_banc_requests_become_the_chosen_english_terms():
    assert terms("fleurs") == ("flowers", "flower")  # not bouquet or floral: they bring trees and sherds
    assert terms("Noël") == ("christmas", "nativity", "adoration of the shepherds")
    assert terms("mer") == ("sea", "seascape")
    assert terms("chat") == ("cat", "cats")
    assert terms("montagne") == ("mountain", "mountains")
    assert terms("neige") == ("snow", "winter landscape")
    assert terms("nuit") == ("night", "moonlight")
    assert terms("portrait de femme") == ("portrait of a woman", "portrait of a lady")
    assert terms("estampe japonaise") == ("japanese print", "ukiyo-e")
    assert terms("nature morte") == ("still life",)
    assert terms("paysage d'automne") == ("autumn landscape", "autumn")
    assert terms("Venise") == ("venice", "grand canal")
    assert terms("nymphéas") == ("water lilies",)


def test_case_accents_spaces_and_apostrophes_do_not_matter():
    assert terms("  NOEL ") == terms("Noël") == terms("noël")
    assert terms("Paysage  d’automne") == terms("paysage d'automne")
    assert terms("NYMPHÉAS") == ("water lilies",)


def test_a_word_the_dictionary_does_not_know_goes_as_it_is():
    assert terms("flowers") == ("flowers",)  # already English
    assert terms("Hokusai") == ("Hokusai",)
    assert terms("  Monet water lilies ") == ("Monet water lilies",)
    assert terms("") == ("",)


def test_the_main_word_comes_first_and_the_singular_and_the_plural_are_both_there():
    assert terms("fleur")[0] == "flower" and "flowers" in terms("fleur")
    assert terms("fleurs")[0] == "flowers" and "flower" in terms("fleurs")


def test_the_data_file_is_well_formed():
    data = json.loads(Path(query_terms.__file__).with_name("query_terms.json").read_text(encoding="utf-8"))
    entries = {key: value for key, value in data.items() if key != "_"}
    assert len(entries) >= 100
    for key, values in entries.items():
        assert key == query_terms.normalise(key), f"{key}: write it in lowercase, without accents"
        assert values and all(isinstance(value, str) and value.strip() == value and value for value in values), key
        assert len(set(values)) == len(values), f"{key}: a term twice"
        assert len(values) <= 3, f"{key}: more than three terms drift off the subject"


# The search


def test_each_museum_is_asked_every_term_and_the_main_one_comes_first():
    fakes = {"met": Fake("met"), "nga": Fake("nga")}
    results = Searcher(fakes).search(Criteria("fleurs"), ["met", "nga"], translate=True)
    assert sorted(fakes["met"].asked) == sorted(fakes["nga"].asked) == ["flower", "flowers"]
    assert [item["title"] for item in results.items][:2] == ["met flowers", "nga flowers"]
    assert len(results.items) == 4 and results.terms == ("flowers", "flower")


def test_commons_keeps_the_french_text_too():
    fakes = {"met": Fake("met"), "commons": Fake("commons")}
    Searcher(fakes).search(Criteria("fleurs"), ["met", "commons"], translate=True)
    assert sorted(fakes["met"].asked) == ["flower", "flowers"]
    assert sorted(fakes["commons"].asked) == ["fleurs", "flower", "flowers"]


def test_a_query_already_in_english_goes_as_it_is():
    fakes = {"met": Fake("met"), "commons": Fake("commons")}
    results = Searcher(fakes).search(Criteria("sea"), ["met", "commons"], translate=True)
    assert fakes["met"].asked == fakes["commons"].asked == ["sea"] and results.terms == ()


def test_an_artist_name_and_an_exact_search_are_not_translated():
    fakes = {"met": Fake("met")}
    Searcher(fakes).search(Criteria("Noël", artist=True), ["met"], translate=True)
    Searcher(fakes).search(Criteria("fleurs"), ["met"])  # translate is off unless asked
    assert fakes["met"].asked == ["Noël", "fleurs"]


def test_the_filters_translate_unless_the_search_is_exact():
    fakes = {"met": Fake("met")}
    searcher = Searcher(fakes)
    searcher.find(SearchFilters(query="fleurs"), ["met"])
    searcher.find(SearchFilters(query="fleurs", exact=True), ["met"])
    assert sorted(fakes["met"].asked) == ["fleurs", "flower", "flowers"]
    assert SearchFilters.from_dict(SearchFilters(query="fleurs", exact=True).to_dict()).exact
    assert SearchFilters(query="fleurs", exact=True).to_args()["exact"] == "1"
    assert "exact" not in SearchFilters(query="fleurs").to_args()


def test_a_second_page_follows_every_term():
    class Paged(Fake):
        def search(self, criteria, cursor=None):
            self.asked.append((criteria.query, cursor))
            page = cursor or 1
            return [work("met", f"{criteria.query}{page}")], page + 1 if page < 2 else None

    fake = Paged("met")
    searcher = Searcher({"met": fake})
    first = searcher.search(Criteria("fleurs"), ["met"], translate=True)
    second = searcher.search(Criteria("fleurs"), ["met"], first.cursor, translate=True)
    assert sorted(fake.asked, key=str) == [("flower", 2), ("flower", None), ("flowers", 2), ("flowers", None)]
    assert len(second.items) == 2 and second.cursor is None


# The page


@pytest.fixture
def client(tmp_path, monkeypatch):
    app = create_app(tmp_path, password="correct horse battery", testing=True)
    configs = app.extensions["configs"]
    config = configs.load()
    config.art.sources = ["met", "nga"]
    configs.save(config)
    asked = []

    def search(criteria, cursor=None):
        asked.append(criteria.query)
        return [work("met", criteria.query.replace(" ", "-"), title=f"Found {criteria.query}")], None

    for source in ("met", "nga"):
        monkeypatch.setattr(ADAPTERS[source], "search", search)
        monkeypatch.setattr(ADAPTERS[source], "FILTERS", frozenset())
    client = app.test_client()
    client.asked = asked
    return client


def read(client, path):
    response = client.get(path, headers=AUTH)
    assert response.status_code == 200, response.text
    return html.unescape(response.text)


def test_the_page_says_what_was_searched_and_offers_the_exact_words(client):
    text = read(client, "/discover?q=fleurs&orientation=landscape")
    assert "Searched: flowers, flower · <a" in text and "2 museums · page 1" in text
    link = re.search(r'href="([^"]*)"[^>]*>search exactly “fleurs”', text)
    assert link and "exact=1" in link.group(1) and "q=fleurs" in link.group(1)


def test_the_page_in_french(client):
    text = read(client, "/discover?q=fleurs&orientation=landscape&" + "x=1")
    assert "Recherché" not in text  # the default language is English
    response = client.get("/discover?q=fleurs&orientation=landscape", headers={**AUTH, "Accept-Language": "fr"})
    text = html.unescape(response.text)
    assert "Recherché : flowers, flower · <a" in text and "2 musées · page 1" in text
    assert "chercher exactement « fleurs »" in text


def test_the_exact_search_asks_the_words_typed_and_says_so_without_a_note(client):
    text = read(client, "/discover?q=fleurs&exact=1&orientation=landscape")
    assert sorted(set(client.asked)) == ["fleurs"] and "Searched:" not in text


def test_an_english_query_shows_no_note(client):
    assert "Searched:" not in read(client, "/discover?q=flowers&orientation=landscape")


# Dutch, for the Rijksmuseum


def test_the_dutch_dictionary_gives_the_annex_b_terms():
    assert query_terms.dutch("fleurs") == ("bloemen",)
    assert query_terms.dutch("Noël") == ("kerstmis", "aanbidding der herders")
    assert query_terms.dutch("nature morte") == ("stilleven",)
    assert query_terms.dutch("Venise") == ("Venetië",)
    assert query_terms.dutch("sea") == () and query_terms.dutch("Monet") == ()


def test_the_dutch_data_file_is_well_formed():
    path = Path(query_terms.__file__).with_name("query_terms_nl.json")
    entries = {key: value for key, value in json.loads(path.read_text(encoding="utf-8")).items() if key != "_"}
    french = {key for key in json.loads(Path(query_terms.DICTIONARY).read_text(encoding="utf-8")) if key != "_"}
    assert len(entries) >= 100
    for key, values in entries.items():
        assert key in french, f"{key}: not a word of the French dictionary"
        assert values and len(values) <= 2 and len(set(values)) == len(values), key
        assert all(isinstance(value, str) and value and value.strip() == value for value in values), key


def test_the_rijksmuseum_is_asked_the_dutch_terms_too_and_the_others_are_not():
    fakes = {"met": Fake("met"), "rijks": Fake("rijks")}
    Searcher(fakes).search(Criteria("fleurs"), ["met", "rijks"], translate=True)
    assert sorted(fakes["met"].asked) == ["flower", "flowers"]
    assert sorted(fakes["rijks"].asked) == ["bloemen", "flower", "flowers"]


def test_no_dutch_for_an_exact_search_an_english_query_or_an_artist():
    fakes = {"rijks": Fake("rijks")}
    searcher = Searcher(fakes)
    searcher.search(Criteria("fleurs"), ["rijks"])
    searcher.search(Criteria("sea"), ["rijks"], translate=True)
    searcher.search(Criteria("Noël", artist=True), ["rijks"], translate=True)
    assert fakes["rijks"].asked == ["fleurs", "sea", "Noël"]


def test_the_dutch_terms_come_after_the_english_ones_in_the_results():
    fakes = {"rijks": Fake("rijks")}
    results = Searcher(fakes).search(Criteria("fleurs"), ["rijks"], translate=True)
    assert [item["title"] for item in results.items] == ["rijks flowers", "rijks flower", "rijks bloemen"]
    assert results.terms == ("flowers", "flower")  # the note keeps saying the English words
