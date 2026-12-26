"""The ready-made playlists: their definition files, and adding one from the Playlists page. No network."""

import base64
import html
import io
import re
from datetime import date

import pytest
from PIL import Image

from art_frames import providers, ready, web
from art_frames.explorer import labels as explorer_labels
from art_frames.explorer import rules
from art_frames.explorer.listings import Step
from art_frames.web import create_app

PASSWORD = "ready-playlists-password"
AUTH = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}
SEASONAL = {
    "christmas": ((12, 1), (1, 6)), "winter": ((12, 21), (3, 20)), "spring": ((3, 21), (6, 20)),
    "summer": ((6, 21), (9, 22)), "autumn": ((9, 23), (12, 20)),
}
THEMES = {"seascapes", "flowers", "snow", "night", "japan"}


def picture():
    output = io.BytesIO()
    Image.new("RGB", (640, 360), "#456789").save(output, "JPEG")
    return output.getvalue()


class Museum:
    """Gives any record asked for, and refuses to be searched."""

    HOSTS = {"example.org"}

    def __init__(self, source):
        self.source, self.asked, self.records = source, [], {}

    def artwork(self, object_id):
        self.asked.append(str(object_id))
        if str(object_id) in self.records:
            return dict(self.records[str(object_id)])
        return {"source": self.source, "source_id": str(object_id), "title": f"Landscape {object_id}",
                "artist": "Someone", "year": "1850", "work_type": "painting", "era": None, "license": "CC0",
                "rights": "Public domain", "source_url": "https://example.org/1", "image": "https://example.org/i.jpg",
                "thumb": "https://example.org/t.jpg", "width": 6000, "height": 4000, "subjects": ["landscape"]}

    def search(self, *_):
        return [], None


@pytest.fixture
def museums(monkeypatch):
    fakes = {source: Museum(source) for source in providers.ADAPTERS}
    for source, fake in fakes.items():
        monkeypatch.setitem(providers.ADAPTERS, source, fake)
    monkeypatch.setattr(providers, "fetch", lambda url, **_: picture())
    return fakes


@pytest.fixture
def site(tmp_path, museums):
    app = create_app(tmp_path / "app", password=PASSWORD, testing=True)
    app.extensions["configs"].mutate(lambda raw: raw.update(language="fr"))
    return app, app.test_client(), app.extensions["library"]


def add(client, key):
    page = client.get("/playlists", headers=AUTH).get_data(as_text=True)
    csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    return client.post(f"/playlists/ready/{key}", data={"csrf": csrf}, headers=AUTH, follow_redirects=True)


def text(client):
    return html.unescape(client.get("/playlists", headers=AUTH).get_data(as_text=True))


def on(monkeypatch, day):
    monkeypatch.setattr(web, "today_in", lambda _zone: day)


# The definition files


def test_at_least_ten_with_christmas_the_seasons_and_the_themes():
    found = {item.key: item for item in ready.catalogue()}
    assert len(found) >= 10 and set(found) >= set(SEASONAL) | THEMES
    for key, period in SEASONAL.items():
        assert found[key].period == period, key
    assert all(found[key].period is None for key in THEMES)


@pytest.mark.parametrize("item", ready.catalogue(), ids=lambda item: item.key)
def test_each_has_searches_and_20_to_40_works_chosen_by_hand(item):
    assert 20 <= len(item.works) <= 40
    assert len(set(item.works)) == len(item.works)
    for source, object_id in item.works:
        assert providers.ADAPTERS[source].OFFERS_4K and object_id
    assert item.searches
    for search in item.searches:
        assert search["en"] and search["fr"]
        assert set(search.get("providers", [])) <= set(providers.ADAPTERS)


# Checking them again (scripts/check_ready_playlists.py)


@pytest.mark.parametrize(("changes", "size", "found"), [
    ({}, (6000, 4000), []),
    ({"license": "UNSPLASH"}, (6000, 4000), ["not public domain"]),
    ({}, (3000, 2000), ["not 4K"]),
    ({}, (4000, 6000), ["not landscape"]),
    ({"title": "The Massacre of the Innocents"}, (6000, 4000), ["violence"]),
    ({}, (None, None), ["size"]),
])
def test_what_a_work_chosen_by_hand_must_be(changes, size, found):
    record = {"title": "River", "work_type": "painting", "license": "CC0", "subjects": ["river"], **changes}
    assert ready.problems(record, *size) == found


# Adding one


def test_adding_christmas_makes_the_playlist_with_its_period_and_works(site):
    _app, client, library = site
    assert "Ajouter « Noël »" in text(client)
    assert add(client, "christmas").status_code == 200
    (playlist,) = library.playlists()
    christmas = next(item for item in ready.catalogue() if item.key == "christmas")
    assert playlist["name"] == "Noël"
    assert (playlist["starts"], playlist["ends"]) == SEASONAL["christmas"]
    works = [library.get(art_id) for art_id in playlist["works"]]
    assert [(art["source"], art["source_id"]) for art in works] == list(christmas.works)
    assert {art["kind"] for art in works} == {"discovery"}  # not in My selection
    assert library.playlist_ready(playlist["id"])
    assert len(playlist["searches"]) == len(christmas.searches)
    assert "Découverte" in text(client) and "Choisie à la main" in text(client)


def test_a_theme_takes_its_turns_with_the_rest_and_is_added_once(site):
    app, client, library = site
    add(client, "flowers")
    (playlist,) = library.playlists()
    assert playlist["starts"] is None
    assert playlist["id"] in app.extensions["configs"].load().art.daily_sources
    assert "Ajouter « Fleurs »" not in text(client)
    add(client, "flowers")
    assert len(library.playlists()) == 1
    searches = len(library.searches())
    library.delete_playlist(playlist["id"])
    add(client, "flowers")  # offered again, with the same searches
    assert len(library.playlists()) == 1 and len(library.searches()) == searches


def test_a_work_the_household_rejected_stays_out(site):
    _app, client, library = site
    source, object_id = next(item for item in ready.catalogue() if item.key == "snow").works[0]
    library.reject(library.add(picture(), title="No", source=source, source_id=object_id, kind="discovery"))
    add(client, "snow")
    assert library.find(source, object_id) is None
    assert library.playlists()[0]["works"]


def test_an_unknown_one_is_refused(site):
    _app, client, library = site
    assert add(client, "nothing").status_code == 404
    assert library.playlists() == []


@pytest.mark.parametrize(("day", "featured"), [
    (date(2026, 11, 14), False), (date(2026, 11, 15), True), (date(2027, 1, 6), True), (date(2027, 1, 7), False),
])
def test_christmas_is_put_forward_around_christmas(site, monkeypatch, day, featured):
    _app, client, _library = site
    on(monkeypatch, day)
    assert ("ready-featured" in text(client)) is featured


def test_christmas_is_not_put_forward_to_who_has_it(site, monkeypatch):
    _app, client, library = site
    on(monkeypatch, date(2026, 12, 13))
    library.add_playlist("noël")  # made by hand
    assert "ready-featured" not in text(client)


# Fed by Explorer's local catalogue


def catalogued(app, museums, *works):
    """Works of the National Gallery in the catalogue, their thumbnails stored: {source_id: title, or a record}."""
    catalogue = app.extensions["explorer"].catalogue
    records = [{**museums["nga"].artwork(number), "thumb": "https://example.org/t.jpg",
                "small": "https://example.org/t.jpg", "department": "", "classification": "Painting", "subjects": ["painting"],
                **(change if isinstance(change, dict) else {"title": change})} for number, change in works]
    catalogue.progress("nga")
    catalogue.save("nga", Step({}, records), now=1)
    for record in records:
        museums["nga"].records[record["source_id"]] = record
        catalogue.put_thumb(catalogue.get("nga", record["source_id"]), picture())
    return catalogue


def themes(catalogue, number):
    with catalogue.connection() as db:
        return {row[0] for row in db.execute("SELECT collection FROM work_collection JOIN work w ON w.id=work_id "
                                             "WHERE w.source_id=?", (str(number),))}


@pytest.mark.parametrize("item", ready.catalogue(), ids=lambda item: item.key)
def test_each_follows_themes_of_explorer(item):
    assert item.follows
    for feed in item.follows:
        by, _colon, key = feed.partition(":")
        assert by == "collection" and key in rules.COLLECTIONS and key in explorer_labels.COLLECTIONS


@pytest.mark.parametrize(("theme", "changes"), [
    ("christmas", {"title": "The Nativity"}),
    ("christmas", {"title": "The Adoration of the Shepherds"}),
    ("christmas", {"title": "The Rest on the Flight into Egypt"}),
    ("spring", {"title": "Orchard in Blossom"}),
    ("summer", {"title": "Haymaking"}),
    ("autumn", {"title": "Autumn on the Hudson"}),
    ("night", {"title": "Harbor by Moonlight"}),
    ("japan", {"title": "Mount Fuji", "source": "met", "department": "Asian Art"}),
])
def test_the_themes_of_the_ready_playlists(theme, changes):
    record = {"source": "nga", "title": "", "artist": "", "work_type": "painting", "subjects": [], "width": 6000,
              "height": 4000, "department": "", "highlight": False, "begin_year": None, "end_year": None, **changes}
    assert theme in rules.collections(record, rules.categories(record))


@pytest.mark.parametrize("changes", [
    {"title": "The Massacre of the Innocents"},
    {"title": "Nativity", "subjects": ["battle"]},
    {"title": "Nativity", "subjects": ["female nude"]},
    {"title": "Nativity", "work_type": "photograph"},
    {"title": "The Japanese Footbridge"},
    {"title": "The Hot Springs"},
])
def test_what_no_seasonal_theme_takes(changes):
    record = {"source": "nga", "title": "", "artist": "", "work_type": "painting", "subjects": [], "width": 6000,
              "height": 4000, "department": "", "highlight": False, "begin_year": None, "end_year": None, **changes}
    found = set(rules.collections(record, rules.categories(record)))
    assert not found & {"christmas", "spring", "summer", "autumn", "night", "japan"}


def test_adding_christmas_brings_works_of_the_local_catalogue_at_once(site, museums):
    app, client, library = site
    catalogued(app, museums, (9001, "The Nativity"), (9002, "The Adoration of the Magi"), (9003, "River"),
               (9004, "The Massacre of the Innocents"))
    add(client, "christmas")
    (playlist,) = library.playlists()
    assert playlist["explorer"] == ["collection:christmas"]
    taken = {art["source_id"] for art in map(library.get, playlist["works"])
             if art["search_id"] == "collection:christmas"}
    assert taken == {"9001", "9002"}


def test_a_catalogue_filed_before_these_themes_is_filed_again_when_one_is_added(site, museums):
    app, client, library = site
    catalogue = catalogued(app, museums, (9001, "The Nativity"))
    with catalogue.connection() as db:  # as the version before left it
        db.execute("DELETE FROM work_collection")
        db.execute("INSERT OR REPLACE INTO meta VALUES ('rules','1')")
    add(client, "christmas")
    assert themes(catalogue, 9001) == {"christmas"}
    assert library.find("nga", "9001")


def test_a_followed_theme_too_small_for_explorer_is_not_said_empty(site, museums):
    app, client, _library = site
    catalogued(app, museums, (9001, "The Nativity"))
    add(client, "christmas")
    assert "Rien à prendre pour l’instant" not in text(client)
