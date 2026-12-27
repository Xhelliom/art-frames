"""Themed playlists: the yearly period, replacing the other sources, feeding from saved searches, the pages.
No network."""

import base64
import html
import io
import re
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from PIL import Image

from art_frames import apps, artwork, playlists, providers
from art_frames.config import Config
from art_frames.displays import Displays
from art_frames.filters import SearchFilters
from art_frames.search import Searcher
from art_frames.web import create_app

PASSWORD = "correct horse battery"
AUTH = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}
TV = {"ip": "192.168.1.50", "mac": "AA:BB:CC:DD:EE:FF"}
CHRISTMAS = ((12, 1), (1, 6))
DEC = datetime(2026, 12, 7, tzinfo=UTC)  # changes at 00:00, so it is prepared on the evening before


def picture(color="#456789"):
    output = io.BytesIO()
    Image.new("RGB", (640, 360), color).save(output, "JPEG")
    return output.getvalue()


class Museum:
    """A simulated provider: one page of works."""

    FILTERS = frozenset()
    HOSTS = {"example.org"}
    OFFERS, OFFERS_4K = ("painting", "photograph"), True

    def __init__(self, count=9):
        self.works = {str(n): self.work(str(n)) for n in range(1, count + 1)}
        self.asked = []
        self.by_query = {}  # query -> idents: when given, a search answers only the works of its query

    @staticmethod
    def work(ident, **changes):
        base = {"source": "met", "source_id": ident, "title": f"Found {ident}", "artist": "Jane Doe",
                "year": "1870", "work_type": "painting", "era": None, "subjects": ["Landscapes"],
                "image": f"https://example.org/{ident}.jpg", "thumb": "https://example.org/t.jpg",
                "source_url": "https://example.org", "license": "CC0", "rights": "Public domain",
                "width": 5000, "height": 3000}
        return {**base, **changes}

    def search(self, criteria, cursor=None):
        self.asked.append(criteria)
        idents = self.by_query.get(criteria.query, self.works)
        return [dict(self.works[ident]) for ident in idents], None

    def artwork(self, object_id):
        return dict(self.works[object_id])


@pytest.fixture
def museum(monkeypatch):
    fake = Museum()
    monkeypatch.setitem(providers.ADAPTERS, "met", fake)
    monkeypatch.setattr(providers, "fetch", lambda url, **_: picture())
    return fake


@pytest.fixture
def searcher(museum):
    ticks = iter(range(0, 10**9, 10**5))  # no answer is reused
    return Searcher({"met": museum}, clock=lambda: next(ticks))


def search(library, name="Meadows", **filters):
    criteria = SearchFilters(query="a", **filters).to_dict()
    return library.add_search(name, criteria.pop("museums"), criteria)


def settings(*daily, **art):
    return Config(tv=TV, art={"sources": ["met"], "daily_sources": list(daily) or ["selection"], **art})


def playlist(library, name="Noël", period=CHRISTMAS, works=0, searches=()):
    playlist_id = library.add_playlist(name, period)
    ids = [library.add(picture(), title=f"{name} {n}") for n in range(works)]
    library.add_to_playlist(playlist_id, ids)
    library.update_playlist(playlist_id, name, period, list(searches))
    return playlist_id, set(ids)


def day(value, hour=12):
    return datetime(value.year, value.month, value.day, hour, tzinfo=UTC)


def shown(cfg, library, when):
    return artwork.todays(cfg, library, day(when))["id"]


def evening(when, hours=1):
    return when - timedelta(hours=hours)


# The period


@pytest.mark.parametrize("period,inside,outside", [
    (CHRISTMAS, [(12, 1), (12, 31), (1, 1), (1, 6)], [(11, 30), (1, 7), (7, 14)]),
    (((6, 21), (9, 22)), [(6, 21), (8, 1), (9, 22)], [(6, 20), (9, 23), (1, 1)]),
    (((3, 8), (3, 8)), [(3, 8)], [(3, 7), (3, 9)]),
    (((2, 29), (3, 2)), [(2, 29), (3, 1)], [(2, 28), (3, 3)]),
])
def test_a_period_repeats_each_year_and_may_cross_new_year(library, period, inside, outside):
    item = library.get_playlist(playlist(library, period=period)[0])
    for year in (2028, 2032):
        assert all(playlists.in_season(item, date(year, *when)) for when in inside)
        assert not any(playlists.in_season(item, date(year, *when)) for when in outside)


def test_the_last_day_of_a_season(library):
    item = library.get_playlist(playlist(library)[0])
    assert playlists.season_end(item, date(2026, 12, 7)) == date(2027, 1, 6)
    assert playlists.season_end(item, date(2027, 1, 6)) == date(2027, 1, 6)


def test_a_period_is_optional_and_complete_dates_are_needed(library):
    item = library.get_playlist(library.add_playlist("Marines"))
    assert not playlists.in_season(item, date(2026, 12, 7))
    for bad in (((2, 30), (3, 1)), ((13, 1), (1, 6)), ((12, 1), None)):
        with pytest.raises(ValueError):
            library.add_playlist("Bad", bad)
    with pytest.raises(ValueError):
        library.add_playlist("   ")


# Replacing the sources


def test_during_its_period_the_tv_shows_only_the_seasonal_playlist(library):
    for n in range(3):
        library.add(picture(), title=f"Mine {n}")
    _, noel = playlist(library, works=2)
    cfg = settings()  # not checked
    when = date(2026, 12, 1)
    while when <= date(2027, 1, 6):
        assert shown(cfg, library, when) in noel, when
        when += timedelta(days=1)


def test_out_of_its_period_a_playlist_plays_only_when_checked(library):
    mine = {library.add(picture(), title=f"Mine {n}") for n in range(2)}
    playlist_id, noel = playlist(library, works=2)
    # Its works stay in My selection too: out of period only My selection plays, with no turn of the playlist.
    assert {shown(settings(), library, date(2027, 1, 7 + n)) for n in range(4)} == mine | noel
    assert library.art_turn("2027-01-07") is None
    cfg = settings(playlist_id)
    assert all(shown(cfg, library, date(2027, 3, n)) in noel for n in range(1, 8))
    both = settings("selection", playlist_id)
    sources = []
    for n in range(1, 7):
        shown(both, library, date(2027, 4, n))
        turn = library.art_turn(f"2027-04-{n:02}")
        sources.append(turn["source"])
    assert sources == ["selection", playlist_id] * 3


def test_overlapping_seasons_take_turns(library):
    library.add(picture(), title="Mine")
    _, noel = playlist(library, works=2)
    _, winter = playlist(library, "Hiver", ((12, 21), (3, 20)), works=2)
    cfg = settings()
    picks = ["noel" if shown(cfg, library, date(2026, 12, 22 + n)) in noel else "winter" for n in range(6)]
    assert picks == ["noel", "winter"] * 3
    assert shown(cfg, library, date(2026, 12, 7)) in noel
    assert shown(cfg, library, date(2027, 2, 1)) in winter


def test_a_season_that_starts_during_a_day_takes_over_at_once(library):
    mine = library.add(picture(), title="Mine")
    cfg = settings()
    assert shown(cfg, library, date(2026, 12, 7)) == mine
    library.update(mine, selected=True, fit="contain", x=.5, y=.5)
    _, noel = playlist(library, works=1)
    assert shown(cfg, library, date(2026, 12, 7)) in noel


def test_a_checked_playlist_waits_for_the_next_change(library):
    mine = library.add(picture(), title="Mine")
    assert shown(settings(), library, date(2027, 3, 1)) == mine
    playlist_id, _ = playlist(library, "Marines", None, works=3)
    assert shown(settings(playlist_id), library, date(2027, 3, 1)) == mine


def test_an_empty_playlist_leaves_my_selection(library):
    mine = library.add(picture(), title="Mine")
    playlist(library)
    assert shown(settings(), library, date(2026, 12, 7)) == mine


def test_each_screen_follows_the_season(configs, library):
    library.add(picture(), title="Mine")
    _, noel = playlist(library, works=2)
    configs.save(settings())
    displays = Displays(configs, library, None)
    other = displays.add("Bedroom", "192.168.1.51", "AA:BB:CC:DD:EE:00")
    screen = displays.get(other)
    assert artwork.todays(screen.configs.load(), screen.library, DEC)["id"] in noel


# Feeding from searches


def test_a_playlist_search_brings_discoveries_into_the_playlist(library, museum, searcher):
    mine = library.add(picture(), title="Mine")
    found = search(library)
    playlist_id, _ = playlist(library, searches=[found])
    cfg = settings()
    artwork.prepare(cfg, library, searcher, evening(DEC, 12))
    assert library.get_playlist(playlist_id)["works"] == []  # too early
    for hours in (3, 2, 1):
        artwork.prepare(cfg, library, searcher, evening(DEC, hours))
    (new,) = library.get_playlist(playlist_id)["works"]
    art = library.get(new)
    assert art["kind"] == "discovery" and art["search_id"] == found and art["shown_at"] is None
    assert artwork.todays(cfg, library, DEC)["id"] == new != mine
    assert library.get(new)["shown_at"]


def test_its_own_works_and_its_searches_take_turns(library, museum, searcher):
    library.add(picture(), title="Mine")
    found = search(library)
    playlist_id, noel = playlist(library, works=2, searches=[found])
    cfg = settings()
    kinds = []
    for offset in range(6):
        when = DEC + timedelta(days=offset)
        artwork.prepare(cfg, library, searcher, evening(when))
        art = artwork.todays(cfg, library, when)
        assert art["id"] in library.get_playlist(playlist_id)["works"]
        kinds.append("mine" if art["id"] in noel else "new")
    assert kinds == ["mine", "new"] * 3


def test_a_failed_search_repeats_the_playlist_not_the_selection(library, museum, searcher):
    library.add(picture(), title="Mine")
    playlist_id, _ = playlist(library, searches=[search(library)])
    cfg = settings()
    artwork.prepare(cfg, library, searcher, evening(DEC))
    first = artwork.todays(cfg, library, DEC)["id"]
    museum.works = {}
    later = DEC + timedelta(days=1)
    artwork.prepare(cfg, library, searcher, evening(later))
    assert artwork.todays(cfg, library, later)["id"] == first


def test_the_new_work_is_picked_at_random_among_the_results(library, museum, searcher, monkeypatch):
    monkeypatch.setattr(artwork.secrets, "choice", lambda items: items[-1])
    playlist_id, _ = playlist(library, searches=[search(library)])
    artwork.prepare(settings(), library, searcher, evening(DEC))
    (new,) = library.get_playlist(playlist_id)["works"]
    assert library.get(new)["source_id"] == "9"


def test_a_playlist_takes_only_4k_and_content_it_is_sure_of(library, museum, searcher):
    museum.works = {
        "small": museum.work("small", width=900, height=600),
        "unsized": museum.work("unsized", width=None, height=None),
        "doubt": museum.work("doubt", subjects=[]),
        "nude": museum.work("nude", title="Nude"),
        "licence": museum.work("licence", license=None),
    }
    playlist_id, _ = playlist(library, searches=[search(library, uhd=False)])  # even without the 4K filter
    for n in range(6):
        artwork.prepare(settings(), library, searcher, evening(DEC) + n * artwork.RETRY)
    assert library.get_playlist(playlist_id)["works"] == []
    assert library.all() == []


def test_keep_and_never_show_again_and_purge_work_on_a_playlist_discovery(library, museum, searcher):
    playlist_id, _ = playlist(library, searches=[search(library)])
    cfg = settings()
    for offset in range(3):
        when = DEC + timedelta(days=offset)
        artwork.prepare(cfg, library, searcher, evening(when))
        artwork.todays(cfg, library, when)
    kept, rejected, forgotten = library.get_playlist(playlist_id)["works"]
    library.keep(kept)
    library.reject(rejected)
    later = datetime.now(UTC) + timedelta(days=31)
    assert library.purge(later) == []  # it belongs to a playlist: it stays
    assert library.get_playlist(playlist_id)["works"] == [kept, forgotten]
    library.delete_playlist(playlist_id)
    assert library.purge(later) == [forgotten]


def test_deleting_keeps_the_works_and_searches(library):
    found = search(library)
    playlist_id, noel = playlist(library, works=1, searches=[found])
    library.delete_search(found)
    assert library.get_playlist(playlist_id)["searches"] == []
    library.delete_playlist(playlist_id)
    assert library.playlists() == [] and {art["id"] for art in library.all()} == noel


@pytest.mark.parametrize("typed,sent", [("Noël", "christmas"), ("hiver", "winter"), ("Marines", "seascape"),
                                        ("Natures mortes", "still life"), ("Monet", "Monet")])
def test_theme_words_are_asked_in_english(typed, sent):
    assert playlists.english(typed) == sent


# The pages


@pytest.fixture
def app(tmp_path, museum):
    app = create_app(tmp_path, password=PASSWORD, testing=True)
    configs = app.extensions["configs"]
    config = configs.load()
    config.art.sources = ["met"]  # the only museum that is simulated
    configs.save(config)
    return app


def post(client, path, data):
    client.get("/", headers=AUTH)
    with client.session_transaction() as session:
        token = session["csrf"]
    return client.post(path, headers=AUTH, data={"csrf": token, **data})


def read(client, path, headers=None):
    response = client.get(path, headers={**AUTH, **(headers or {})})
    assert response.status_code == 200, response.text
    return html.unescape(response.text)


DATES = {"start_day": "1", "start_month": "12", "end_day": "6", "end_month": "1"}


def test_typing_a_word_makes_a_playlist_that_fills_itself(app, searcher):
    client, library = app.test_client(), app.extensions["library"]
    assert post(client, "/playlists", {"name": "Noël", "fill": "on"}).status_code == 302
    (item,) = library.playlists()
    (saved,) = library.searches()
    assert item["name"] == saved["name"] == "Noël" and item["searches"] == [saved["id"]]
    assert saved["providers"] == [] and saved["criteria"]["query"] == "christmas" and saved["criteria"]["uhd"]
    assert saved["criteria"]["orientation"] == "landscape"  # an import keeps its criterion, whatever the search default
    assert app.extensions["configs"].load().art.daily_sources == ["selection", item["id"]]
    cfg = settings("selection", item["id"])
    first = len(library.get_playlist(item["id"])["works"])  # those looked for when it was made
    for offset in range(2):  # My selection and the playlist take turns
        artwork.prepare(cfg, library, searcher, evening(DEC + timedelta(days=offset)))
    assert len(library.get_playlist(item["id"])["works"]) == first + 1
    assert "christmas" in read(client, "/playlists")


def test_a_playlist_with_a_period_is_edited(app):
    client, library = app.test_client(), app.extensions["library"]
    found = search(library)
    post(client, "/playlists", {"name": "Noël", **DATES})
    (item,) = library.playlists()
    assert (item["starts"], item["ends"], item["searches"]) == ((12, 1), (1, 6), [])
    assert app.extensions["configs"].load().art.daily_sources == ["selection"]
    assert post(client, f"/playlists/{item['id']}", {"name": "Fêtes", "search": [found]}).status_code == 302
    item = library.get_playlist(item["id"])
    assert (item["name"], item["starts"], item["searches"]) == ("Fêtes", None, [found])
    post(client, f"/playlists/{item['id']}", {"name": "Fêtes", "start_day": "31", "start_month": "2",
                                              "end_day": "1", "end_month": "3"})
    assert library.get_playlist(item["id"])["starts"] is None  # no such date: nothing changed
    assert post(client, f"/playlists/{item['id']}/delete", {}).status_code == 302
    assert library.playlists() == []


def test_every_playlist_made_on_the_page_is_switched_on(app):
    client, library = app.test_client(), app.extensions["library"]
    configs = app.extensions["configs"]
    post(client, "/playlists", {"name": "Plain"})
    post(client, "/playlists", {"name": "Fills", "fill": "on"})
    post(client, "/playlists", {"name": "Noël", "fill": "on", **DATES})
    plain, fills, dated = library.playlists()
    assert configs.load().art.daily_sources == ["selection", plain["id"], fills["id"]]
    assert not dated["stopped"] and dated["id"] not in configs.load().art.daily_sources  # plays in its dates
    state = playlists.playing(configs.load(), library, "2026-12-07")
    assert state[dated["id"]] == playlists.ALONE and state[plain["id"]] == playlists.PLAYING


def test_the_creation_form_asks_for_a_name_and_keywords_only(app):
    text = read(app.test_client(), "/playlists")
    start = text.index('class="card playlist-new"')  # the ready-made playlists' buttons come before it
    form = text[start:text.index("</form>", start)]
    assert 'name="name"' in form and 'name="keywords"' in form and "Create and play" in form
    assert "<summary>Options</summary>" in form and form.index("<details>") < form.index('name="fill"')
    assert form.index("<details>") < form.index('name="start_day"')
    assert "all_year" not in text and "Also play it outside its period" not in text
    assert "Without a period" not in text


def test_each_playlist_has_a_switch_and_says_what_it_does(app):
    client, library = app.test_client(), app.extensions["library"]
    post(client, "/playlists", {"name": "Plain"})
    (item,) = library.playlists()
    text = read(client, "/tv/main/schedule")
    assert f'/playlists/{item["id"]}/plays' in text and "Plays" in playlist_card(read(client, "/playlists"), item["id"])
    assert 'aria-checked="true"' in rest_row(text, item["id"])
    post(client, f"/playlists/{item['id']}/plays", {"back": "schedule"})  # off: no "on" field
    assert 'aria-checked="false"' in rest_row(read(client, "/tv/main/schedule"), item["id"])
    assert "Stopped" in playlist_card(read(client, "/playlists"), item["id"])


@pytest.mark.parametrize("works", [0, 1, 2])
@pytest.mark.parametrize("language,one,many", [("en", "work", "works"), ("fr", "œuvre", "œuvres")])
def test_each_part_of_a_playlist_shows_a_number(app, works, language, one, many):
    client, library = app.test_client(), app.extensions["library"]
    key, _works = playlist(library, period=None, works=works)
    card = playlist_card(read(client, "/playlists", {"Accept-Language": language}), key)
    parts = card[card.index('class="playlist-parts"'):]
    counts = re.findall(r'</h4><span class="small">([^<]*)</span>', parts)

    def words(number):  # French says "0 œuvre", English "0 works"
        return f"{number} {one if number == 1 or (number == 0 and language == 'fr') else many}"

    assert counts == [words(0), words(0), words(works), words(0)]  # collections, museums, chosen, keywords


def test_a_playlist_made_from_checked_works_plays_at_once(app):
    client, library = app.test_client(), app.extensions["library"]
    art = library.add(picture(), title="One")
    post(client, "/playlists/works", {"do": "create", "playlist_name": "Mine", "artwork": [art]})
    (item,) = library.playlists()
    assert app.extensions["configs"].load().art.daily_sources == ["selection", item["id"]]
    post(client, "/playlists/works", {"do": "create", "playlist_name": "Other", "artwork": [art]})
    other = library.playlists()[1]
    post(client, "/playlists/works", {"do": "add", "playlist": item["id"], "artwork": [art]})
    assert app.extensions["configs"].load().art.daily_sources == ["selection", item["id"], other["id"]]


def test_the_three_dates_choices_write_the_dates_and_the_switch_only(app):
    client, library = app.test_client(), app.extensions["library"]
    configs = app.extensions["configs"]
    post(client, "/playlists", {"name": "Noël"})
    (item,) = library.playlists()
    key = item["id"]

    def save(mode, **more):
        post(client, f"/playlists/{key}", {"name": "Noël", "dates": mode, **more})
        return library.get_playlist(key), key in configs.load().art.daily_sources

    found, checked = save("only", **DATES)
    assert (found["starts"], found["ends"], checked, found["stopped"]) == ((12, 1), (1, 6), False, False)
    found, checked = save("alone", **DATES)
    assert (found["starts"], checked) == ((12, 1), True)
    found, checked = save("only", **DATES)
    assert (found["starts"], checked) == ((12, 1), False)
    save("only")  # no dates given: refused, nothing changes
    assert library.get_playlist(key)["starts"] == (12, 1)
    found, checked = save("with_rest", **DATES)
    assert (found["starts"], checked) == (None, True)
    assert library.get_playlist(key)["name"] == "Noël" and library.get_playlist(key)["searches"] == []
    text = read(client, "/playlists")
    assert "Dates (option)" in text and "All year, with the rest" in text and "Only during its dates" in text
    assert "All year, and alone during its dates" in text


def test_saving_without_a_dates_choice_or_with_the_same_one_leaves_the_switch(app):
    client, library = app.test_client(), app.extensions["library"]
    configs = app.extensions["configs"]
    old, _works = playlist(library)  # existed before the update: dated, not checked
    stopped = library.add_playlist("Stopped")
    library.set_playlist_stopped(stopped, True)
    post(client, f"/playlists/{old}", {"name": "Noël", **DATES})
    post(client, f"/playlists/{stopped}", {"name": "Stopped", "dates": "with_rest"})  # same choice as shown
    assert configs.load().art.daily_sources == ["selection"]
    assert not library.get_playlist(old)["stopped"] and library.get_playlist(stopped)["stopped"]
    state = playlists.playing(configs.load(), library, "2026-06-01")
    assert state[old] == playlists.DATES_ONLY and state[stopped] == playlists.STOPPED


def test_checked_results_make_a_playlist(app, monkeypatch):
    client, library = app.test_client(), app.extensions["library"]

    def import_artwork(target, source, source_id):
        return target.add(picture(), title=f"Work {source_id}", source=source, source_id=source_id)

    monkeypatch.setattr(providers, "import_artwork", import_artwork)
    text = read(client, "/discover?q=a")
    assert "Create playlist" in text and 'name="playlist_name"' in text
    checked = {"back": "discover", "do": "create", "playlist_name": "Noël", "work": ["met:1", "met:2"]}
    response = post(client, "/playlists/works?q=a", checked)
    assert response.status_code == 302
    (item,) = library.playlists()
    assert item["name"] == "Noël" and {library.get(i)["source_id"] for i in item["works"]} == {"1", "2"}
    assert {library.get(i)["kind"] for i in item["works"]} == {"selection"}
    post(client, "/playlists/works?q=a", {"back": "discover", "do": "add", "playlist": item["id"],
                                          "work": ["met:2", "met:3"]})
    assert len(library.get_playlist(item["id"])["works"]) == 3
    post(client, "/playlists/works?q=a", {"back": "discover", "do": "create", "playlist_name": "Empty"})
    assert len(library.playlists()) == 1  # nothing was checked


def test_checked_results_reach_the_playlist_when_the_import_runs_in_the_background(tmp_path, museum, monkeypatch):
    """A real server imports on a worker thread, outside any request: the playlist still gets the works."""
    from art_frames import web
    from art_frames.jobs import Jobs
    monkeypatch.setattr(web, "Jobs", lambda mode: Jobs(mode="thread"))
    app = create_app(tmp_path, password=PASSWORD, testing=True)
    configs = app.extensions["configs"]
    config = configs.load()
    config.art.sources = ["met"]
    configs.save(config)
    client, library, jobs = app.test_client(), app.extensions["library"], app.extensions["jobs"]
    monkeypatch.setattr(providers, "import_artwork",
                        lambda target, source, ident: target.add(picture(), title=ident, source=source, source_id=ident))
    made = post(client, "/playlists/works?q=a", {"back": "discover", "do": "create", "playlist_name": "Noël",
                                                 "work": ["met:1", "met:2"]})
    assert jobs.wait(made.headers["Location"].split("job=")[1].split("&")[0], 20)
    (item,) = library.playlists()
    assert {library.get(i)["source_id"] for i in item["works"]} == {"1", "2"}
    added = post(client, "/playlists/works?q=a", {"back": "discover", "do": "add", "playlist": item["id"],
                                                  "work": ["met:3"]})
    assert jobs.wait(added.headers["Location"].split("job=")[1].split("&")[0], 20)
    assert len(library.get_playlist(item["id"])["works"]) == 3


def test_works_of_my_selection_are_added_in_bulk_and_removed(app):
    client, library = app.test_client(), app.extensions["library"]
    first, second = (library.add(picture(), title=f"Mine {n}") for n in range(2))
    assert f'name="artwork" value="{first}" form="playlist-pick"' in read(client, "/gallery")
    post(client, "/playlists/works", {"back": "gallery", "do": "create", "playlist_name": "Marines",
                                      "artwork": [first, second]})
    (item,) = library.playlists()
    assert set(item["works"]) == {first, second}
    assert "Mine 0" in read(client, "/playlists")
    post(client, f"/playlists/{item['id']}/remove", {"artwork": first})
    assert library.get_playlist(item["id"])["works"] == [second] and library.get(first)


def test_daily_artwork_checks_playlists(app):
    client, library = app.test_client(), app.extensions["library"]
    playlist_id, _ = playlist(library, "Marines", None)
    post(client, "/household/artwork", {"enabled": "on", "order": "shuffle", "change_at": "00:00",
                                        "daily_shown": "1", "daily": [playlist_id]})
    assert app.extensions["configs"].load().art.daily_sources == [playlist_id]


@pytest.fixture
def on_artwork(monkeypatch):
    """The TV's schedule shows the daily artwork, as with installed layouts outside their blocks."""
    monkeypatch.setattr(apps, "sources", lambda cfg, available=None: [apps.ARTWORK])


def around_today(app):
    today = datetime.now(ZoneInfo(app.extensions["configs"].load().timezone)).date()
    start, end = today - timedelta(days=2), today + timedelta(days=3)
    return ((start.month, start.day), (end.month, end.day)), end


def banner(page):
    return re.search(r'id="now-playing".*?</section>', page, re.S).group()


def test_now_names_the_playlist_and_until_when(app, on_artwork):
    client, library = app.test_client(), app.extensions["library"]
    library.add(picture(), title="Mine")
    assert "playlist" not in banner(read(client, "/tv/main"))
    period, end = around_today(app)
    playlist(library, period=period, works=1)
    block = banner(read(client, "/tv/main"))
    assert ">Noël</a></strong>" in block and f"Alone until {end.strftime('%B')} {end.day}" in block
    french = banner(read(client, "/tv/main", {"Accept-Language": "fr"}))
    assert "jusqu’au" in french


def test_now_names_a_checked_playlist_until_the_next_change(app, on_artwork):
    client, library = app.test_client(), app.extensions["library"]
    playlist_id, _ = playlist(library, "Marines", None, works=1)
    app.extensions["configs"].mutate(lambda raw: raw["art"].update(daily_sources=[playlist_id]))
    block = banner(read(client, "/tv/main"))
    assert ">Marines</a></strong>" in block and re.search(r"<strong>\w+ 12:00 AM</strong><small>Next artwork</small>", block)


def keywords_of(library, playlist_id):
    return [library.get_search(key)["name"] for key in library.get_playlist(playlist_id)["searches"]]


def test_keywords_make_one_saved_search_each(app):
    client, library = app.test_client(), app.extensions["library"]
    post(client, "/playlists", {"name": "Noël", "fill": "on", "keywords": "sapin, neige , Sapin,"})
    (item,) = library.playlists()
    assert keywords_of(library, item["id"]) == ["sapin", "neige"]
    assert [library.get_search(key)["criteria"]["query"] for key in item["searches"]] == ["christmas tree", "snow"]
    post(client, "/playlists", {"name": "Marines", "fill": "on"})  # no keyword: the name
    assert keywords_of(library, library.playlists()[1]["id"]) == ["Marines"]
    post(client, "/playlists", {"name": "Trop", "fill": "on", "keywords": ",".join(map(str, range(9)))})
    assert len(library.playlists()) == 2


def test_keywords_are_seen_added_and_removed_when_editing(app):
    client, library = app.test_client(), app.extensions["library"]
    by_hand = search(library, "À la main")
    post(client, "/playlists", {"name": "Noël", "fill": "on", "keywords": "sapin, neige"})
    (item,) = library.playlists()
    assert 'value="sapin, neige"' in read(client, "/playlists")
    first = item["searches"][0]
    post(client, f"/playlists/{item['id']}", {"name": "Noël", "keywords": "sapin, crèche", "search": [by_hand]})
    assert keywords_of(library, item["id"]) == ["À la main", "sapin", "crèche"]
    assert library.get_playlist(item["id"])["searches"][1] == first  # kept, not made again
    assert {found["name"] for found in library.searches()} == {"À la main", "sapin", "crèche"}  # neige is gone
    post(client, f"/playlists/{item['id']}", {"name": "Noël", "keywords": "", "search": [by_hand]})
    assert keywords_of(library, item["id"]) == ["À la main"]  # a search attached by hand stays


def test_a_search_attached_by_hand_with_a_filter_is_not_a_keyword(app):
    client, library = app.test_client(), app.extensions["library"]
    criteria = SearchFilters(query="sunflowers", artist=True).to_dict()
    by_hand = library.add_search("sunflowers", criteria.pop("museums"), criteria)
    post(client, "/playlists", {"name": "Fleurs"})
    (item,) = library.playlists()
    post(client, f"/playlists/{item['id']}", {"name": "Fleurs", "keywords": "", "search": [by_hand]})
    assert 'value="sunflowers"' not in read(client, "/playlists")
    post(client, f"/playlists/{item['id']}", {"name": "Fleurs", "keywords": "", "search": [by_hand]})
    assert library.get_playlist(item["id"])["searches"] == [by_hand]
    assert [found["id"] for found in library.searches()] == [by_hand]


def test_a_too_long_keyword_creates_nothing(app):
    client, library = app.test_client(), app.extensions["library"]
    post(client, "/playlists", {"name": "Noël", "fill": "on", "keywords": "sapin, " + "x" * 90})
    assert library.playlists() == [] and library.searches() == []


def fill_from_keywords(app, museum, searcher, keep=None):
    """A playlist fed by "sapin, neige": the tree gives works 1-3, the snow works 7-9. Returns the idents
    its turns bring it. With `keep`, only the saved search at that index is left. It starts empty, as one
    that does not look for its first works."""
    app.extensions["jobs"].mode = "manual"
    client, library = app.test_client(), app.extensions["library"]
    museum.by_query = {"christmas tree": ["1", "2", "3"], "snow": ["7", "8", "9"]}
    post(client, "/playlists", {"name": "Noël", "fill": "on", "keywords": "sapin, neige", **DATES})
    (item,) = library.playlists()
    if keep is not None:
        wanted = item["searches"][keep]
        post(client, f"/playlists/{item['id']}", {"name": "Noël", **DATES, "search": [wanted]})
    cfg = settings(item["id"])
    for offset in range(6):
        artwork.prepare(cfg, library, searcher, evening(DEC + timedelta(days=offset)))
    return {library.get(art_id)["source_id"] for art_id in library.get_playlist(item["id"])["works"]}


def test_a_playlist_takes_the_works_of_each_keyword(app, museum, searcher):
    found = fill_from_keywords(app, museum, searcher)
    assert found & {"1", "2", "3"} and found & {"7", "8", "9"}


def test_a_playlist_with_one_search_less_loses_its_works(app, museum, searcher):
    assert not fill_from_keywords(app, museum, searcher, keep=0) & {"7", "8", "9"}


def test_an_invalid_edit_leaves_no_orphan_search(app):
    client, library = app.test_client(), app.extensions["library"]
    post(client, "/playlists", {"name": "Noël", "fill": "on", "keywords": "sapin"})
    (item,) = library.playlists()
    before = library.searches()
    post(client, f"/playlists/{item['id']}", {"name": "Noël", "keywords": "sapin, neige", "start_month": "12"})
    assert library.searches() == before
    post(client, f"/playlists/{item['id']}", {"name": "", "keywords": "sapin, neige"})
    assert library.searches() == before


# The first works, imported when the playlist is made


def make(app, searcher, **data):
    """Create a playlist on the page and return its client, the playlist and the text of the page it leads to."""
    app.extensions["searcher"] = searcher
    client = app.test_client()
    made = post(client, "/playlists", {"name": "Noël", "fill": "on", **data})
    assert made.status_code == 302
    (item,) = app.extensions["library"].playlists()
    return client, item, read(client, made.headers["Location"].split("#")[0])


def idents(library, item):
    return {library.get(art_id)["source_id"] for art_id in item["works"]}


def test_a_new_playlist_gets_five_works_shared_between_its_keywords(app, museum, searcher):
    museum.by_query = {"christmas tree": ["1", "2", "3", "4"], "snow": ["6", "7", "8", "9"]}
    _, item, text = make(app, searcher, keywords="sapin, neige")
    library = app.extensions["library"]
    found = idents(library, library.get_playlist(item["id"]))
    assert len(found) == 5
    assert sorted((len(found & {"1", "2", "3", "4"}), len(found & {"6", "7", "8", "9"}))) == [2, 3]
    assert {art["kind"] for art in library.all()} == {"discovery"}
    assert "5 works added to your artwork." in text


def test_a_keyword_with_nothing_leaves_its_share_to_the_others(app, museum, searcher):
    museum.by_query = {"christmas tree": [], "snow": ["1", "2", "3", "4", "6", "7"]}
    make(app, searcher, keywords="sapin, neige")
    assert len(app.extensions["library"].all()) == 5


def test_it_shows_one_of_its_new_works_from_its_first_turn(app, museum, searcher):
    library = app.extensions["library"]
    mine = library.add(picture(), title="Mine")
    _, item, _ = make(app, searcher)
    works = library.get_playlist(item["id"])["works"]
    assert library.playlist_ready(item["id"])
    cfg = settings(item["id"])
    shown_id = artwork.todays(cfg, library, DEC)["id"]  # nothing prepared: the museums are not needed
    assert shown_id in works and shown_id != mine


def test_a_discovery_prepared_turn_by_turn_still_plays_only_once_shown(library, museum, searcher):
    playlist_id, _ = playlist(library, searches=[search(library)])
    artwork.prepare(settings(), library, searcher, evening(DEC))
    assert library.get_playlist(playlist_id)["works"] and not library.playlist_ready(playlist_id)


def test_a_playlist_deleted_during_the_import_leaves_no_orphan_discovery(app, museum, searcher, monkeypatch):
    library = app.extensions["library"]

    def fetch(url, **_):  # the owner deletes the playlist while its first work downloads
        for item in library.playlists():
            library.delete_playlist(item["id"])
        return picture()

    monkeypatch.setattr(providers, "fetch", fetch)
    app.extensions["searcher"] = searcher
    assert post(app.test_client(), "/playlists", {"name": "Noël", "fill": "on"}).status_code == 302
    assert library.playlists() == [] and library.all() == []


def test_the_discoveries_page_says_a_playlist_work_stays(app):
    text = read(app.test_client(), "/gallery?view=discoveries")
    assert "unless you keep it or it is in a playlist." in text
    text = read(app.test_client(), "/gallery?view=discoveries", {"Accept-Language": "fr"})
    assert "sauf si vous la gardez ou si elle est dans une playlist." in text


def test_with_no_museum_answering_the_playlist_is_made_and_the_page_says_so(app, museum, searcher, monkeypatch):
    def down(criteria, cursor=None):
        raise OSError("unreachable")

    monkeypatch.setattr(museum, "search", down)
    _, item, text = make(app, searcher)
    assert item["works"] == [] and app.extensions["configs"].load().art.daily_sources == ["selection", item["id"]]
    assert "Playlist created." in text and "No work was found for it" in text


def test_a_failed_download_does_not_stop_the_other_works(app, museum, searcher, monkeypatch):
    def fetch(url, **_):
        if url.endswith("/1.jpg"):
            raise OSError("cut")
        return picture()

    monkeypatch.setattr(providers, "fetch", fetch)
    make(app, searcher)
    library = app.extensions["library"]
    assert len(library.all()) == 5 and "1" not in {art["source_id"] for art in library.all()}


def test_a_refused_or_too_small_work_never_enters_a_new_playlist(app, museum, searcher):
    museum.works = {
        "small": museum.work("small", width=900, height=600),
        "doubt": museum.work("doubt", subjects=[]),
        "nude": museum.work("nude", title="Nude"),
        "licence": museum.work("licence", license=None),
        "good": museum.work("good"),
    }
    make(app, searcher)
    assert {art["source_id"] for art in app.extensions["library"].all()} == {"good"}


def test_a_disabled_museum_is_not_asked(app, museum, searcher):
    configs = app.extensions["configs"]
    config = configs.load()
    config.art.sources = []
    configs.save(config)
    _, item, _ = make(app, searcher)
    assert museum.asked == [] and item["works"] == []


def test_the_new_playlists_works_are_not_purged_while_it_exists(app, museum, searcher):
    _, item, _ = make(app, searcher)
    library = app.extensions["library"]
    for art_id in library.get_playlist(item["id"])["works"]:
        library.mark_shown(art_id)
    assert library.purge(datetime.now(UTC) + timedelta(days=400)) == []


def test_the_page_says_it_is_searching_while_the_import_runs(app, museum, searcher):
    app.extensions["jobs"].mode = "manual"
    client, item, text = make(app, searcher)
    assert "Looking for the first works…" in text and item["works"] == []
    app.extensions["jobs"].drain()
    assert "Looking for the first works…" not in read(client, "/playlists")
    assert len(app.extensions["library"].get_playlist(item["id"])["works"]) == 5


def test_a_playlist_that_does_not_fill_itself_searches_nothing(app, museum, searcher):
    app.extensions["searcher"] = searcher
    post(app.test_client(), "/playlists", {"name": "Noël"})
    assert museum.asked == [] and app.extensions["library"].all() == []


# A playlist held on one TV (Controller.show_playlist)


def test_a_held_playlist_gives_each_change_one_of_its_works_and_leaves_the_sources_alone(library):
    art_enabled = "selection"
    cfg = settings(art_enabled, enabled=False)
    others = [library.add(picture(), title=f"Other {n}") for n in range(3)]
    held, mine = playlist(library, "Marines", period=None, works=2)
    assert library.playlist_ready(held)
    for n in range(8):  # also with daily artwork off, over many changes
        when = DEC + timedelta(days=n)
        assert artwork.todays(cfg, library, when, held)["id"] in mine
    assert artwork.todays(cfg, library, DEC) is None  # the daily artwork stays off
    assert cfg.art.daily_sources == [art_enabled] and set(others) - mine == set(others)


def test_a_playlist_without_a_work_ready_is_not_ready(library):
    empty, _ = playlist(library, "Vide", period=None)
    assert not library.playlist_ready(empty) and not library.playlist_ready("nope")


def test_a_held_playlist_ignores_a_discovery_made_ready_for_another_source(library):
    cfg = settings("selection")
    held, mine = playlist(library, "Marines", period=None, works=1)
    found = library.add(picture(), title="Find", source="met", source_id="9", kind="discovery", search_id="s1")
    day = artwork.art_period(cfg, DEC)
    library.set_art_turn(day, "s1", artwork_id=found, done=True)
    # The held choice lives under its own key: the day's own turn and choice stay as they were.
    assert artwork.todays(cfg, library, DEC, held)["id"] in mine
    assert not library.is_chosen(day) and library.art_turn(day)["artwork_id"] == found
    assert artwork.todays(cfg, library, DEC)["id"] == found  # the automatic choice still gets it


FRENCH = {"Accept-Language": "fr"}


def playlist_card(page, playlist_id):
    return re.search(rf'id="playlist-{playlist_id}".*?</section>', page, re.S).group()


def test_each_playlist_with_works_has_a_play_on_tv_button(app):
    client, library = app.test_client(), app.extensions["library"]
    full, _ = playlist(library, "Marines", None, works=1)
    empty, _ = playlist(library, "Vide", None)
    page = read(client, "/playlists")
    card = playlist_card(page, full)
    assert "/screen/show-playlist" in card and f'name="playlist" value="{full}"' in card
    assert 'name="back" value="playlists"' in card and "Play on TV" in card
    assert 'name="tv"' not in card  # one TV: nothing to choose
    assert "/screen/show-playlist" not in playlist_card(page, empty)
    assert "Jouer sur la télé" in playlist_card(read(client, "/playlists", FRENCH), full)


def test_with_two_tvs_the_button_asks_which_one(app):
    client, library = app.test_client(), app.extensions["library"]
    full, _ = playlist(library, "Marines", None, works=1)
    other = app.extensions["displays"].add("Kitchen")
    card = playlist_card(read(client, "/playlists"), full)
    assert '<select name="tv">' in card and f'value="{other}"' in card
    card = playlist_card(read(client, f"/playlists?tv={other}"), full)
    assert f'value="{other}" selected' in card


def test_the_header_says_the_rule_and_points_to_what_plays(app):
    client = app.test_client()
    post(client, "/playlists", {"name": "Plain"})
    page = read(client, "/playlists")
    assert "you switch on joins the continuous artwork" in page and "Daily artwork" not in page
    french = read(client, "/playlists", FRENCH)
    assert "que vous allumez rejoint les œuvres en continu" in french and "Régler dans le Planning" in french
    assert "Créer et faire tourner" in french and "Dates (option)" in french and "Œuvres en continu" in french


# The switch: one place that says whether a playlist plays (playlists.playing, playlists.switch).

IN_DECEMBER, IN_JULY = "2026-12-20", "2026-07-20"


def test_playing_gives_each_source_one_state(configs, library):
    plain, _ = playlist(library, "Marines", None)
    dated, _ = playlist(library, "Noël")
    yearly, _ = playlist(library, "Vœux")
    library.set_playlist_stopped(yearly, True)
    cfg = configs.mutate(lambda raw: raw["art"].update(daily_sources=["selection", plain])).art
    assert playlists.playing(configs.load(), library, IN_JULY) == {
        "selection": playlists.PLAYING, "discovery": playlists.STOPPED, plain: playlists.PLAYING,
        dated: playlists.DATES_ONLY,
        yearly: playlists.STOPPED}
    assert cfg.daily_sources == ["selection", plain]
    assert playlists.playing(configs.load(), library, IN_DECEMBER)[dated] == playlists.ALONE


def test_a_dated_playlist_checked_all_year_is_alone_during_its_dates(configs, library):
    dated, _ = playlist(library, "Noël")
    configs.mutate(lambda raw: raw["art"].update(daily_sources=["selection", dated]))
    assert playlists.playing(configs.load(), library, IN_JULY)[dated] == playlists.ALL_YEAR
    assert playlists.playing(configs.load(), library, IN_DECEMBER)[dated] == playlists.ALONE


def test_a_playlist_that_is_not_checked_and_has_no_dates_is_stopped(configs, library):
    plain, _ = playlist(library, "Marines", None)
    assert playlists.playing(configs.load(), library, IN_JULY)[plain] == playlists.STOPPED


def test_a_stopped_playlist_does_not_play_even_in_its_dates(configs, library):
    dated, _ = playlist(library, "Noël", works=1)
    cfg = settings("selection")
    assert playlists.sources(cfg, library, IN_DECEMBER) == ([dated], True)
    library.set_playlist_stopped(dated, True)
    assert library.get_playlist(dated)["stopped"] is True
    assert playlists.sources(cfg, library, IN_DECEMBER) == (["selection"], False)
    assert playlists.sources(settings("selection", dated), library, IN_JULY) == (["selection"], False)
    assert playlists.playing(cfg, library, IN_DECEMBER)[dated] == playlists.STOPPED
    library.set_playlist_stopped(dated, False)
    assert playlists.sources(cfg, library, IN_DECEMBER) == ([dated], True)


def test_a_playlist_is_not_stopped_by_default(library):
    plain, _ = playlist(library, "Marines", None)
    assert library.playlists()[0]["stopped"] is False
    with pytest.raises(ValueError):
        library.set_playlist_stopped("nothing", True)
    assert plain


def test_the_stopped_column_is_added_to_an_older_catalog(tmp_path):
    from art_frames.library import Library
    first = Library(tmp_path)
    playlist_id = first.add_playlist("Noël", CHRISTMAS)
    with first.connection() as db:
        db.execute("ALTER TABLE playlists DROP COLUMN stopped")
    assert Library(tmp_path).get_playlist(playlist_id)["stopped"] is False


def daily(configs):
    return configs.load().art.daily_sources


def test_switching_a_playlist_without_dates_on_and_off_checks_and_unchecks_it(configs, library):
    plain, _ = playlist(library, "Marines", None)
    playlists.switch(configs, library, plain, True)
    assert daily(configs) == ["selection", plain]
    playlists.switch(configs, library, plain, True)
    assert daily(configs) == ["selection", plain]
    playlists.switch(configs, library, plain, False)
    assert daily(configs) == ["selection"] and library.get_playlist(plain)["stopped"] is False


def test_switching_a_dated_playlist_off_stops_it_and_on_lets_it_play_again(configs, library):
    dated, _ = playlist(library, "Noël")
    configs.mutate(lambda raw: raw["art"].update(daily_sources=["selection", dated]))
    playlists.switch(configs, library, dated, False)
    assert daily(configs) == ["selection"] and library.get_playlist(dated)["stopped"] is True
    assert playlists.playing(configs.load(), library, IN_DECEMBER)[dated] == playlists.STOPPED
    playlists.switch(configs, library, dated, True)
    assert library.get_playlist(dated)["stopped"] is False and daily(configs) == ["selection"]
    assert playlists.playing(configs.load(), library, IN_DECEMBER)[dated] == playlists.ALONE


def test_my_selection_is_switched_and_the_list_is_never_empty(configs, library):
    plain, _ = playlist(library, "Marines", None)
    playlists.switch(configs, library, plain, True)
    playlists.switch(configs, library, playlists.SELECTION, False)
    assert daily(configs) == [plain]
    playlists.switch(configs, library, plain, False)
    assert daily(configs) == ["selection"]
    playlists.switch(configs, library, playlists.SELECTION, False)
    assert daily(configs) == ["selection"]
    playlists.switch(configs, library, playlists.SELECTION, True)
    assert daily(configs) == ["selection"]


def test_switching_an_unknown_playlist_is_refused(configs, library):
    with pytest.raises(ValueError):
        playlists.switch(configs, library, "00000000-0000-0000-0000-000000000000", True)


def test_a_playlist_switched_on_enters_the_draw_at_the_next_change(configs, library):
    plain, _ = playlist(library, "Marines", None, works=1)
    cfg = configs.load()
    assert playlists.sources(cfg, library, IN_JULY) == (["selection"], False)
    playlists.switch(configs, library, plain, True)
    assert playlists.sources(configs.load(), library, IN_JULY) == (["selection", plain], False)


def test_the_plays_buttons_switch_a_playlist_and_my_selection(app):
    client, library, configs = app.test_client(), app.extensions["library"], app.extensions["configs"]
    plain, _ = playlist(library, "Marines", None)
    dated, _ = playlist(library, "Noël")
    assert post(client, f"/playlists/{plain}/plays", {"on": "1", "back": "playlists"}).status_code == 302
    assert daily(configs) == ["selection", plain]
    post(client, f"/playlists/{dated}/plays", {"back": "playlists"})
    assert library.get_playlist(dated)["stopped"] is True
    post(client, f"/playlists/{dated}/plays", {"on": "1"})
    assert library.get_playlist(dated)["stopped"] is False
    post(client, "/playlists/selection/plays", {})
    assert daily(configs) == [plain]
    post(client, "/playlists/selection/plays", {"on": "1"})
    assert daily(configs) == [plain, "selection"]


def test_the_household_card_no_longer_offers_saved_searches(app):
    client, library = app.test_client(), app.extensions["library"]
    found = search(library, "Prairies")
    assert f'value="{found}"' not in read(client, "/household")


def test_a_checked_saved_search_becomes_a_playlist_of_the_same_name(configs, library):
    found, other, fed = search(library, "Prairies"), search(library, "Rivières"), search(library, "Neige")
    playlist(library, "Noël", None, searches=[fed])
    configs.mutate(lambda raw: raw["art"].update(daily_sources=["selection", found, fed]))
    playlists.convert_searches(configs, library)
    converted = library.playlists()[1]
    assert converted["name"] == "Prairies" and converted["searches"] == [found]
    assert converted["starts"] is None and converted["stopped"] is False
    assert daily(configs) == ["selection", converted["id"], fed]  # the feed of a playlist stays as it was
    assert library.get_search(other) and len(library.playlists()) == 2


def test_the_conversion_replayed_changes_nothing(configs, library):
    found = search(library, "Prairies")
    configs.mutate(lambda raw: raw["art"].update(daily_sources=[found]))
    playlists.convert_searches(configs, library)
    once = (library.playlists(), daily(configs))
    playlists.convert_searches(configs, library)
    assert (library.playlists(), daily(configs)) == once and len(once[0]) == 1


def test_the_tv_shows_the_same_works_after_the_conversion(configs, library, museum, searcher):
    found = search(library, "Prairies")
    configs.mutate(lambda raw: raw["art"].update(sources=["met"], daily_sources=[found]))
    playlists.convert_searches(configs, library)
    cfg = configs.load()
    (item,) = library.playlists()
    assert playlists.sources(cfg, library, IN_JULY) == ([item["id"]], False)
    assert playlists.playing(cfg, library, IN_JULY)[item["id"]] == playlists.PLAYING
    assert playlists.of_day(cfg, library, IN_JULY) == (item["id"], False)


def test_the_app_converts_at_start(tmp_path, museum):
    first = create_app(tmp_path, password=PASSWORD, testing=True)
    found = search(first.extensions["library"], "Prairies")
    first.extensions["configs"].mutate(lambda raw: raw["art"].update(daily_sources=[found]))
    again = create_app(tmp_path, password=PASSWORD, testing=True)
    (item,) = again.extensions["library"].playlists()
    assert item["name"] == "Prairies" and again.extensions["configs"].load().art.daily_sources == [item["id"]]


def rest_panel(page):
    return re.search(r'<section[^>]*id="rest-of-time".*?</section>', page, re.S).group()


def rest_row(page, source):
    return re.search(rf'id="rest-{source}".*?</li>', page, re.S).group()


def period_of_today(days=3):
    today = datetime.now(UTC).date()
    start, end = today - timedelta(days), today + timedelta(days)
    return (start.month, start.day), (end.month, end.day)


def test_the_schedule_lists_my_selection_and_each_playlist_to_check(app):
    client, library = app.test_client(), app.extensions["library"]
    plain, _ = playlist(library, "Marines", None, works=1)
    panel = rest_panel(read(client, "/tv/main/schedule", FRENCH))  # no layout is installed
    assert "Œuvres en continu" in panel and "Ma sélection" in panel and "Marines" in panel
    assert f'action="/playlists/{plain}/plays?tv=main"' in panel and 'action="/playlists/selection/plays?tv=main"' in panel
    assert 'aria-checked="false"' in rest_row(panel, plain)
    assert 'aria-checked="true"' in rest_row(panel, "selection")
    assert "/household?tv=main#artwork" in panel and "/playlists?tv=main" in panel
    assert "pour toutes les télés" not in panel and "tv-exceptions" not in panel


def test_checking_in_the_schedule_switches_and_comes_back_without_javascript(app):
    client, library, configs = app.test_client(), app.extensions["library"], app.extensions["configs"]
    plain, _ = playlist(library, "Marines", None)
    response = post(client, f"/playlists/{plain}/plays", {"on": "1", "back": "schedule"})
    assert response.headers["Location"] == "/tv/main/schedule#rest-of-time"
    assert plain in configs.load().art.daily_sources


def test_the_playlist_in_its_dates_is_named_and_the_others_wait(app):
    client, library, configs = app.test_client(), app.extensions["library"], app.extensions["configs"]
    plain, _ = playlist(library, "Marines", None)
    season, _ = playlist(library, "Noël", period_of_today())
    stopped, _ = playlist(library, "Vœux", None)
    playlists.switch(configs, library, plain, True)
    panel = rest_panel(read(client, "/tv/main/schedule", FRENCH))
    assert re.search(r"Noël joue seule jusqu’au \d", panel)
    assert "Joue seule jusqu’au" in rest_row(panel, season)
    assert "En attente" in rest_row(panel, plain) and "En attente" in rest_row(panel, "selection")
    assert 'aria-checked="false"' in rest_row(panel, stopped)


def test_the_old_tab_leads_to_the_schedule_and_nothing_links_to_it(app):
    client, library = app.test_client(), app.extensions["library"]
    app.extensions["configs"].mutate(lambda raw: raw["site"].update(providers=["art"]))
    playlist(library, "Marines", None)
    response = client.get("/playing", headers=AUTH)
    assert response.status_code == 302 and response.headers["Location"].endswith("/tv/main/schedule#rest-of-time")
    for path in ("/tv/main", "/tv/main/schedule", "/gallery", "/discover", "/playlists", "/household"):
        page = read(client, path, FRENCH)
        assert 'href="/playing' not in page and "Ce qui tourne" not in page, path
    assert re.search(r'href="/gallery[^"]*" aria-current="page"><svg', read(client, "/playlists", FRENCH))


def test_the_playlists_page_says_the_state_and_sends_to_the_schedule(app):
    client, library = app.test_client(), app.extensions["library"]
    plain, _ = playlist(library, "Marines", None)
    card = playlist_card(read(client, "/playlists", FRENCH), plain)
    assert "Arrêtée" in card and "/plays" not in card and 'role="switch"' not in card
    assert re.search(r'href="/tv/main/schedule[^"]*#rest-of-time">Régler dans le Planning</a>', card)


def test_household_settings_point_to_the_schedule(app):
    client, configs = app.test_client(), app.extensions["configs"]
    page = read(client, "/household", FRENCH)
    assert 'id="daily-sources"' not in page and "L’œuvre vient de" not in page
    assert "Choisir ce qui tourne" not in page and "#rest-of-time" in page
    plain, _ = playlist(app.extensions["library"], "Marines", None)
    playlists.switch(configs, app.extensions["library"], plain, True)
    post(client, "/household/artwork", {"order": "shuffle", "change_at": "06:00", "enabled": "on"})
    assert plain in configs.load().art.daily_sources



# A TV's own sources ("cette télé joue plutôt…"): they replace the household's on that TV only.


def two_tvs(configs, library):
    """The main TV and a bedroom TV, My selection playing for the household."""
    configs.save(settings())
    displays = Displays(configs, library, None)
    return displays, displays.add("Bedroom", "192.168.1.51", "AA:BB:CC:DD:EE:00")


def own_sources(configs, tv, *sources):
    """Store the sources of one TV, as the playing page does."""
    def change(raw):
        where = raw if tv == "main" else next(item for item in raw["displays"] if item["id"] == tv)
        where["daily_sources"] = list(sources)

    configs.mutate(change)


def played(displays, library, tv, day_key):
    screen = displays.get(tv)
    return playlists.sources(screen.configs.load(), screen.library, day_key)


@pytest.mark.parametrize("which", ["main", "bedroom"])
def test_a_tv_with_its_own_sources_plays_them_and_the_other_follows_the_household(configs, library, which):
    marines, works = playlist(library, "Marines", None, works=2)
    library.add(picture(), title="Mine")
    displays, other = two_tvs(configs, library)
    mine, rest = ("main", other) if which == "main" else (other, "main")
    own_sources(configs, mine, marines)
    assert played(displays, library, mine, IN_JULY) == ([marines], False)
    assert played(displays, library, rest, IN_JULY) == (["selection"], False)
    screen = displays.get(mine)
    assert artwork.todays(screen.configs.load(), screen.library, DEC)["id"] in works
    assert configs.load().art.daily_sources == ["selection"]  # the household's list is never touched


def test_a_tv_with_its_own_sources_wins_over_a_season(configs, library):
    noel, _ = playlist(library, works=1)
    displays, other = two_tvs(configs, library)
    own_sources(configs, other, "selection")
    assert played(displays, library, "main", IN_DECEMBER) == ([noel], True)
    assert played(displays, library, other, IN_DECEMBER) == (["selection"], False)


def test_a_tv_plays_the_playlist_it_was_given_even_switched_off_for_the_household(configs, library):
    noel, _ = playlist(library, works=1)
    library.set_playlist_stopped(noel, True)
    displays, other = two_tvs(configs, library)
    own_sources(configs, other, noel)
    assert played(displays, library, other, IN_JULY) == ([noel], False)


def test_deleted_sources_leave_the_tv_following_the_household(configs, library):
    marines, _ = playlist(library, "Marines", None)
    displays, other = two_tvs(configs, library)
    own_sources(configs, other, marines)
    library.delete_playlist(marines)
    assert played(displays, library, other, IN_JULY) == (["selection"], False)


def test_with_one_tv_a_leftover_setting_changes_nothing(configs, library):
    marines, _ = playlist(library, "Marines", None)
    configs.save(settings())
    own_sources(configs, "main", marines)
    assert playlists.sources(configs.load(), library, IN_JULY) == (["selection"], False)
    assert playlists.playing(configs.load(), library, IN_JULY)[marines] == playlists.STOPPED


def test_playing_says_what_is_this_tvs_setting(configs, library):
    marines, _ = playlist(library, "Marines", None)
    noel, _ = playlist(library)
    displays, other = two_tvs(configs, library)
    own_sources(configs, other, marines)
    screen = displays.get(other)
    assert playlists.playing(screen.configs.load(), screen.library, IN_DECEMBER) == {
        "selection": playlists.STOPPED, "discovery": playlists.STOPPED, marines: playlists.THIS_TV, noel: playlists.STOPPED}


BLOCK = "Cette télé joue autre chose"


def bedroom(app):
    return app.extensions["displays"].add("Bedroom")


def on_tv_now(app, tv):
    screen = app.extensions["displays"].get(tv)
    cfg = screen.configs.load()
    return artwork.todays(cfg, screen.library, datetime.now(ZoneInfo(cfg.timezone)))["id"]


def test_one_tv_shows_nothing_new(app):
    client, library = app.test_client(), app.extensions["library"]
    playlist(library, "Marines", None, works=1)
    page = read(client, "/tv/main/schedule", FRENCH)
    assert BLOCK not in page and "tv-exceptions" not in page


def test_each_of_two_tvs_can_play_something_else_from_its_schedule(app):
    client, library, configs = app.test_client(), app.extensions["library"], app.extensions["configs"]
    marines, _ = playlist(library, "Marines", None, works=1)
    other = bedroom(app)
    for tv in ("main", other):
        panel = rest_panel(read(client, f"/tv/{tv}/schedule", FRENCH))
        block = re.search(r'<details[^>]*id="tv-exceptions".*?</details>', panel, re.S).group()
        assert "Cette liste vaut pour toutes les télés." in panel and BLOCK in block and " open" not in block.split(">")[0]
        assert re.findall(r'action="/tv/([^/"]+)/playing', block) == [tv]
    response = post(client, f"/tv/{other}/playing", {"mode": "own", "source": [marines]})
    assert response.status_code == 302
    assert response.headers["Location"].startswith(f"/tv/{other}/schedule")
    assert response.headers["Location"].endswith("#tv-exceptions")
    assert app.extensions["displays"].get(other).configs.load().daily_sources == [marines]
    assert configs.load().daily_sources is None and configs.load().art.daily_sources == ["selection"]
    # The list of all TVs reads the same from the bedroom: the setting is the TV's, not the home's.
    panel = rest_panel(read(client, f"/tv/{other}/schedule", FRENCH))
    assert 'aria-checked="false"' in rest_row(panel, marines) and f'value="{marines}" checked' in panel
    assert f'value="{marines}" checked' not in rest_panel(read(client, "/tv/main/schedule", FRENCH))


@pytest.mark.parametrize("form", [{"mode": "household", "source": ["selection"]}, {"mode": "own"}])
def test_like_the_whole_home_or_nothing_checked_drops_the_tvs_setting(app, form):
    client, library, configs = app.test_client(), app.extensions["library"], app.extensions["configs"]
    marines, _ = playlist(library, "Marines", None, works=1)
    other = bedroom(app)
    post(client, f"/tv/{other}/playing", {"mode": "own", "source": [marines]})
    post(client, f"/tv/{other}/playing", form)
    assert configs.load().displays[0].daily_sources is None


def test_the_setting_shows_at_once_and_going_back_returns_the_households(app):
    client, library = app.test_client(), app.extensions["library"]
    mine = library.add(picture(), title="Mine")
    marines, works = playlist(library, "Marines", None, works=1)
    other = bedroom(app)
    main_before = on_tv_now(app, "main")
    on_tv_now(app, other)  # the bedroom's work of the period is already chosen
    post(client, f"/tv/{other}/playing", {"mode": "own", "source": [marines]})
    assert on_tv_now(app, other) in works
    assert on_tv_now(app, "main") == main_before
    post(client, f"/tv/{other}/playing", {"mode": "household"})
    screen = app.extensions["displays"].get(other)
    assert screen.library.art_turn(artwork.art_period(screen.configs.load(), datetime.now(UTC))) is None
    assert on_tv_now(app, other) in {mine, *works}


def test_a_deleted_playlist_leaves_the_tvs_setting(app):
    client, library, configs = app.test_client(), app.extensions["library"], app.extensions["configs"]
    marines, _ = playlist(library, "Marines", None)
    other = bedroom(app)
    post(client, f"/tv/{other}/playing", {"mode": "own", "source": ["selection", marines]})
    post(client, "/tv/main/playing", {"mode": "own", "source": [marines]})
    post(client, f"/playlists/{marines}/delete", {})
    assert configs.load().displays[0].daily_sources == ["selection"]
    assert configs.load().daily_sources is None  # emptied: like the whole household again
