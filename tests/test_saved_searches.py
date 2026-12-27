"""Saved searches: save, rename, delete, and the next candidate with its cursor and the blacklist. No network."""

import base64
import html
import io
import re
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from PIL import Image

from art_frames.filters import SearchFilters
from art_frames.library import KEEP_DISCOVERY, Library
from art_frames.search import MAX_PAGES, Searcher
from art_frames.web import create_app

PASSWORD = "correct horse battery"
AUTH = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}
FRENCH = {"Accept-Language": "fr-CH,fr;q=0.9,en;q=0.8"}

ENABLED = ["met"]
BOTH = ["met", "nga"]


def work(source, ident, title, **changes):
    base = {"source": source, "source_id": ident, "title": title, "artist": "Jane Doe", "year": "1870",
            "work_type": "painting", "era": None, "subjects": ["Landscapes"], "image": "https://example.org/a.jpg",
            "thumb": "https://example.org/a.jpg", "source_url": "https://example.org", "license": "CC0",
            "rights": "Public domain", "width": 5000, "height": 3000}
    return {**base, **changes}


def jpeg():
    output = io.BytesIO()
    Image.new("RGB", (640, 360), "#456789").save(output, "JPEG")
    return output.getvalue()


def page(client, path, headers=None):
    response = client.get(path, headers={**AUTH, **(headers or {})})
    assert response.status_code == 200, response.text
    return html.unescape(response.text)


def post(client, path, data):
    client.get("/", headers=AUTH)
    with client.session_transaction() as session:
        token = session["csrf"]
    return client.post(path, headers=AUTH, data={"csrf": token, **data})


def museum(pages):
    """An adapter giving these pages in turn; the cursor is the page number. Remembers what was asked."""
    asked = []

    def search(criteria, cursor=None):
        number = cursor or 0
        asked.append(number)
        if isinstance(pages, Exception):
            raise pages
        following = number + 1 if number + 1 < len(pages) else None
        return [dict(item) for item in pages[number]], following

    return SimpleNamespace(search=search, FILTERS=frozenset(), asked=asked)


def met(*idents, **changes):
    return [work("met", ident, f"Work {ident}", **changes) for ident in idents]


def saved(library, **filters):
    filters = SearchFilters(query="a", **filters).to_dict()
    return library.add_search("Meadows", filters.pop("museums"), filters)


def take(library, searcher, search_id, enabled=ENABLED):
    """The next candidate, then imported as a discovery, as a daily artwork does."""
    item = searcher.next_candidate(library, search_id, enabled)
    if item:
        library.add(jpeg(), title=item["title"], source=item["source"], source_id=item["source_id"],
                    kind="discovery", search_id=search_id)
    return item and item["source_id"]


# The table


def test_a_search_keeps_its_name_providers_criteria_and_cursor(tmp_path):
    library = Library(tmp_path)
    filters = SearchFilters(query="water", museums=("met", "nga"), types=("painting",), date_begin=1850)
    criteria = filters.to_dict()
    search_id = library.add_search("  Water  ", criteria.pop("museums"), criteria)
    library.set_search_cursor(search_id, {"page": 2})
    stored = Library(tmp_path).get_search(search_id)
    assert (stored["name"], stored["providers"], stored["cursor"]) == ("Water", ["met", "nga"], {"page": 2})
    assert SearchFilters.from_dict({**stored["criteria"], "museums": stored["providers"]}) == filters
    library.rename_search(search_id, "Rivers")
    assert [item["name"] for item in library.searches()] == ["Rivers"]
    library.delete_search(search_id)
    assert library.searches() == []
    for gone in (lambda: library.get_search(search_id), lambda: library.rename_search(search_id, "x"),
                 lambda: library.delete_search(search_id)):
        with pytest.raises(ValueError):
            gone()


@pytest.mark.parametrize("name", ["", "   ", "x" * 81])
def test_a_search_needs_a_short_name(tmp_path, name):
    library = Library(tmp_path)
    with pytest.raises(ValueError):
        library.add_search(name, [], {})
    search_id = saved(library)
    with pytest.raises(ValueError):
        library.rename_search(search_id, name)


# The cursor


def test_the_next_candidate_walks_the_pages_and_keeps_its_place(tmp_path):
    library = Library(tmp_path)
    adapter = museum([met("1", "2"), met("3")])
    search_id = saved(library)

    def fresh():  # after a restart: no cache, only the stored cursor
        return Searcher({"met": adapter})

    assert [take(library, fresh(), search_id) for _ in range(3)] == ["1", "2", "3"]
    del adapter.asked[:]
    assert take(library, fresh(), search_id) is None
    assert adapter.asked == [1]  # it went on from the last page, not from the first
    assert library.get_search(search_id)["cursor"] is None  # the next call starts again, for new works


def test_asking_without_importing_gives_the_same_candidate(tmp_path):
    library = Library(tmp_path)
    searcher = Searcher({"met": museum([met("1", "2")])})
    search_id = saved(library)
    first = searcher.next_candidate(library, search_id, ENABLED)
    assert first["source_id"] == searcher.next_candidate(library, search_id, ENABLED)["source_id"] == "1"


def test_one_call_reads_a_bounded_number_of_pages_and_the_next_goes_on(tmp_path):
    library = Library(tmp_path)
    for number in range(MAX_PAGES):
        library.mark_seen("met", str(number))
    adapter = museum([met(str(number)) for number in range(MAX_PAGES + 1)])
    searcher = Searcher({"met": adapter})
    search_id = saved(library)
    assert searcher.next_candidate(library, search_id, ENABLED) is None
    assert len(adapter.asked) == MAX_PAGES
    assert searcher.next_candidate(library, search_id, ENABLED)["source_id"] == str(MAX_PAGES)


def test_a_broken_museum_keeps_its_place(tmp_path):
    library = Library(tmp_path)
    search_id = saved(library)
    working = museum([met("1"), met("2")])
    assert take(library, Searcher({"met": working}), search_id) == "1"
    assert take(library, Searcher({"met": working}), search_id) == "2"
    before = library.get_search(search_id)["cursor"]
    assert take(library, Searcher({"met": museum(OSError("down"))}), search_id) is None
    assert library.get_search(search_id)["cursor"] == before


def test_a_museum_that_stays_broken_does_not_stop_the_others_from_starting_again(tmp_path):
    library = Library(tmp_path)
    search_id = saved(library)
    down = museum(OSError("down"))
    first = Searcher({"met": museum([met("1")]), "nga": down})
    assert take(library, first, search_id, BOTH) == "1"
    assert take(library, first, search_id, BOTH) is None  # met has no further page, nga never answers
    later = Searcher({"met": museum([met("9", "1")]), "nga": down})
    assert take(library, later, search_id, BOTH) == "9"


def test_other_museums_start_the_search_from_the_first_page(tmp_path):
    library = Library(tmp_path)
    search_id = saved(library)
    adapters = {"met": museum([met("1"), met("2")]), "nga": museum([[work("nga", "7", "River")]])}
    searcher = Searcher(adapters)
    assert take(library, searcher, search_id, ["met"]) == "1"
    assert take(library, searcher, search_id, ["met"]) == "2"
    assert take(library, searcher, search_id, BOTH) == "7"  # nga was turned on since


# Never seen, never blacklisted, always within the criteria


def test_a_work_already_in_the_catalog_is_not_a_candidate(tmp_path):
    library = Library(tmp_path)
    library.add(jpeg(), title="Mine", source="met", source_id="1")
    library.add(jpeg(), title="Found", source="met", source_id="2", kind="discovery")
    searcher = Searcher({"met": museum([met("1", "2", "3")])})
    assert searcher.next_candidate(library, saved(library), ENABLED)["source_id"] == "3"


def test_a_hurtful_work_is_never_a_candidate(tmp_path):
    library = Library(tmp_path)
    searcher = Searcher({"met": museum([[work("met", "1", "Slave Pen, Alexandria")], met("2", subjects=["Slavery"]), met("3")])})
    assert searcher.next_candidate(library, saved(library), ENABLED)["source_id"] == "3"


def test_a_blacklisted_work_is_never_a_candidate(tmp_path):
    library = Library(tmp_path)
    searcher = Searcher({"met": museum([met("1"), met("2", "3")])})
    search_id = saved(library)
    art_id = library.add(jpeg(), title="No", source="met", source_id="1", kind="discovery")
    library.reject(art_id)  # "Never show again"
    assert library.is_blacklisted("met", "1")
    second = library.add(jpeg(), title="No either", source="met", source_id="2", kind="discovery")
    library.reject(second)
    assert [take(library, searcher, search_id) for _ in range(2)] == ["3", None]
    assert take(library, searcher, saved(library)) is None  # in every search


def test_the_blacklist_alone_is_enough(tmp_path):
    library = Library(tmp_path)
    with library.connection() as db:
        db.execute("INSERT INTO blacklist(source,source_id) VALUES ('met','1')")
    searcher = Searcher({"met": museum([met("1", "2")])})
    assert searcher.next_candidate(library, saved(library), ENABLED)["source_id"] == "2"


@pytest.mark.parametrize("remove", ["delete", "purge"])
def test_a_removed_or_purged_work_stays_seen(tmp_path, remove):
    library = Library(tmp_path)
    searcher = Searcher({"met": museum([met("1", "2")])})
    search_id = saved(library)
    art_id = library.add(jpeg(), title="Gone", source="met", source_id="1", kind="discovery")
    if remove == "purge":
        library.mark_shown(art_id, datetime.now(UTC) - KEEP_DISCOVERY * 2)
        assert library.purge() == [art_id]
    else:
        library.delete(art_id)
    assert not library.is_blacklisted("met", "1")
    assert searcher.next_candidate(library, search_id, ENABLED)["source_id"] == "2"


def test_a_candidate_meets_the_criteria(tmp_path):
    library = Library(tmp_path)
    items = [*met("small", width=900, height=600), *met("upright", width=4000, height=5000),
             *met("nude", subjects=["Nudes"]), *met("photo", work_type="photograph"), *met("good")]
    searcher = Searcher({"met": museum([items])})
    search_id = saved(library, types=("painting",), orientation="landscape")
    assert [take(library, searcher, search_id) for _ in range(2)] == ["good", None]


def test_only_the_chosen_museums_that_are_enabled_are_asked(tmp_path):
    library = Library(tmp_path)
    adapters = {"met": museum([met("1")]), "nga": museum([[work("nga", "7", "River")]])}
    search_id = saved(library, museums=("nga",))
    assert Searcher(adapters).next_candidate(library, search_id, ["met"]) is None
    assert Searcher(adapters).next_candidate(library, search_id, BOTH)["source_id"] == "7"
    assert adapters["met"].asked == []


# The page


@pytest.fixture
def app(tmp_path):
    app = create_app(tmp_path, password=PASSWORD, testing=True)
    configs = app.extensions["configs"]
    config = configs.load()
    config.art.sources = ["met", "nga", "rijks"]
    configs.save(config)
    return app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def offline(app):
    app.extensions["searcher"] = Searcher({key: museum([[]]) for key in ("met", "nga", "rijks")})


def only_search(app):
    (found,) = app.extensions["library"].searches()
    return found


def test_save_this_search_from_find_art(app, client, offline):
    text = page(client, "/discover?q=water&type=painting&uhd=0")
    action = re.search(r'<form[^>]*method="post"[^>]*action="(/searches\?[^"]*)"', text).group(1)
    assert "Save this search" in text
    response = post(client, action, {"name": "Water", "back": "discover"})
    assert response.status_code == 302 and response.location.startswith("/discover?")
    assert "q=water" in response.location
    found = only_search(app)
    assert found["name"] == "Water" and found["criteria"]["query"] == "water"
    assert found["criteria"]["types"] == ["painting"] and found["criteria"]["uhd"] is False
    listed = page(client, response.location).split('id="saved-searches"')[1]
    link = re.search(r'<a class="saved-search-name" href="([^"]+)">Water</a>', listed).group(1)
    assert "q=water" in link and "type=painting" in link and "uhd=0" in link
    assert "Enregistrer cette recherche" in page(client, "/discover?q=water", FRENCH)


def test_nothing_to_save_before_a_search(client, offline):
    assert "Save this search" not in page(client, "/discover")


def test_rename_and_delete_from_the_list(app, client, offline):
    post(client, "/searches?q=water", {"name": "Water", "back": "discover"})
    search_id = only_search(app)["id"]
    text = page(client, "/discover")
    assert f'action="/searches/{search_id}/rename' in text and f'action="/searches/{search_id}/delete' in text
    response = post(client, f"/searches/{search_id}/rename?q=sea", {"name": "Sea <3", "back": "discover"})
    assert response.status_code == 302 and "q=sea" in response.location
    assert only_search(app)["name"] == "Sea <3"
    assert "Sea &lt;3</a>" in client.get("/discover", headers=AUTH).text
    response = post(client, f"/searches/{search_id}/delete", {"back": "discover"})
    assert response.status_code == 302 and app.extensions["library"].searches() == []
    assert 'id="saved-searches"' not in page(client, "/discover")


def test_a_bad_name_or_an_unknown_search_says_so(app, client, offline):
    response = post(client, "/searches?q=water", {"name": " ", "back": "discover"})
    assert "Give the search a name up to 80 characters" in html.unescape(page(client, response.location))
    assert app.extensions["library"].searches() == []
    response = post(client, "/searches/nothing/delete", {"back": "discover"})
    assert "Saved search was not found" in page(client, response.location)


def test_saving_needs_a_query_and_a_session_token(app, client, offline):
    assert post(client, "/searches", {"name": "Empty", "back": "discover"}).status_code == 400
    assert client.post("/searches?q=a", headers=AUTH, data={"name": "x"}).status_code == 400
    assert app.extensions["library"].searches() == []


def test_a_search_whose_museums_are_off_has_no_link(app, client, offline):
    post(client, "/searches?q=water&museum=nga", {"name": "River", "back": "discover"})
    configs = app.extensions["configs"]
    config = configs.load()
    config.art.sources = ["met"]
    configs.save(config)
    listed = page(client, "/discover").split('id="saved-searches"')[1]
    assert "River" in listed and "saved-search-name\" href" not in listed
    assert "Its museums are turned off." in listed


def test_searches_are_shared_by_every_tv(app):
    from art_frames.displays import DisplayLibrary

    library = app.extensions["library"]
    other = DisplayLibrary(library, "bedroom")
    search_id = other.add_search("Water", [], {"query": "water"})
    other.rename_search(search_id, "Sea")
    assert other.get_search(search_id) == library.get_search(search_id)
    assert other.searches() == library.searches()
    other.delete_search(search_id)
    assert library.searches() == []
