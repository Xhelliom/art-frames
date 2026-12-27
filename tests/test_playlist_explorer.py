"""A playlist follows a museum or a theme of Explorer (docs/collections.md, card 8): a new work at each of its
turns, without any keyword. No network."""

import base64
import html
import io
import re
from datetime import UTC, datetime, timedelta

import pytest
from PIL import Image

from art_frames import artwork, providers
from art_frames.config import Config
from art_frames.displays import DisplayLibrary
from art_frames.explorer import Catalogue
from art_frames.explorer import catalogue as catalogue_module
from art_frames.explorer.listings import Step
from art_frames.network import FetchError
from art_frames.web import create_app

PASSWORD = "playlist-explorer-password"
AUTH = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}
NOON = datetime(2026, 12, 7, 12, tzinfo=UTC)
RIJKS, VENICE = "museum:rijks", "collection:venice"


def picture(format="JPEG"):
    output = io.BytesIO()
    Image.new("RGB", (640, 360), "#456789").save(output, format)
    return output.getvalue()


def work(source, number, title="River", **changes):
    return {"source": source, "source_id": str(number), "title": f"{title} {number}", "artist": "Someone",
            "year": "1850", "begin_year": 1850, "end_year": 1850, "work_type": "painting", "era": None,
            "license": "CC0", "rights": "Public domain", "source_url": "https://example.org/1",
            "image": "https://example.org/i.jpg", "thumb": "https://example.org/t.jpg",
            "small": f"https://example.org/{number}.jpg", "width": 6000, "height": 4000, "subjects": ["painting"],
            "department": "", "classification": "Painting", **changes}


class Museum:
    """A museum that gives a record by its number, and refuses to be searched."""

    HOSTS = {"example.org"}

    def __init__(self, source):
        self.source, self.works, self.broken = source, {}, set()

    def artwork(self, object_id):
        if object_id in self.broken:
            raise FetchError("gone", status=404)
        return dict(self.works[object_id])

    def search(self, *_):
        raise AssertionError("no museum is searched")


@pytest.fixture
def museums(monkeypatch):
    fakes = {source: Museum(source) for source in ("rijks", "nga")}
    for source, fake in fakes.items():
        monkeypatch.setitem(providers.ADAPTERS, source, fake)
    monkeypatch.setattr(providers, "fetch", lambda url, **_: picture())
    monkeypatch.setattr(catalogue_module.rules, "COLLECTION_MINIMUM", 2)
    return fakes


def fill(catalogue, museums, *works):
    for source in {item["source"] for item in works}:
        catalogue.progress(source)
        catalogue.save(source, Step({}, [item for item in works if item["source"] == source]), now=1)
    for item in works:
        museums[item["source"]].works[item["source_id"]] = item
        catalogue.put_thumb(catalogue.get(item["source"], item["source_id"]), picture("WEBP"))


@pytest.fixture
def catalogue(tmp_path, museums):
    catalogue = Catalogue(tmp_path / "explorer")
    fill(catalogue, museums, *(work("rijks", number) for number in range(1, 5)),
         work("nga", 11, "Venice"), work("nga", 12, "Venice"), work("nga", 13))
    return catalogue


def settings(*daily, sources=("rijks", "nga"), **art):
    return Config(tv={"ip": "192.168.1.50", "mac": "AA:BB:CC:DD:EE:FF"},
                  art={"sources": list(sources), "daily_sources": list(daily) or ["selection"], **art})


def follow(library, *feeds, name="Salon"):
    playlist_id = library.add_playlist(name)
    library.follow_explorer(playlist_id, feeds)
    return playlist_id


def turn(cfg, library, catalogue, days):
    """Prepare the change of a day on its eve, as the scheduler does, then return what the TV shows at noon."""
    noon = NOON + timedelta(days=days)
    artwork.prepare(cfg, library, None, noon - timedelta(hours=13), catalogue=catalogue)
    return artwork.todays(cfg, library, noon)


# The turns


def test_a_museum_brings_a_new_work_at_each_turn(library, catalogue):
    playlist_id = follow(library, RIJKS)
    cfg = settings(playlist_id)
    shown = [turn(cfg, library, catalogue, days) for days in range(4)]
    assert {(art["source"], art["source_id"]) for art in shown} == {("rijks", str(number)) for number in range(1, 5)}
    assert {art["kind"] for art in shown} == {"discovery"}
    assert library.get_playlist(playlist_id)["works"] == [art["id"] for art in shown]
    # Everything was taken: the playlist plays what it has, and takes the next new work as soon as there is one.
    assert turn(cfg, library, catalogue, 4)["id"] in {art["id"] for art in shown}


def test_a_theme_brings_its_works_from_the_museums_turned_on(library, catalogue, museums):
    fill(catalogue, museums, work("rijks", 5, "Venice"))
    playlist_id = follow(library, VENICE)
    cfg = settings(playlist_id, sources=["nga"])
    assert {turn(cfg, library, catalogue, days)["source_id"] for days in range(2)} == {"11", "12"}
    assert len({turn(cfg, library, catalogue, days)["id"] for days in (2, 3)}
               | set(library.get_playlist(playlist_id)["works"])) == 2


def test_only_wide_works_that_the_filters_let_through_are_taken(library, catalogue, museums):
    fill(catalogue, museums, work("nga", 21, "Nude", subjects=["nude"]), work("nga", 22, width=4000, height=6000),
         work("nga", 23, width=2000, height=1500))
    cfg = settings()
    taken = set()
    while found := catalogue.pick("museum:nga", cfg.art.sources, lambda source, source_id: source_id not in taken,
                                  content=artwork.household_content(cfg)):
        taken.add(found["source_id"])
    assert taken == {"11", "12", "13"}
    assert catalogue.pick("museum:nga", ["rijks"], library.is_new) is None  # turned off


def test_a_hurtful_work_is_never_taken_but_explorer_shows_it(library, catalogue, museums):
    fill(catalogue, museums, work("nga", 177155, "Negro Boys on the Quayside, Venice"),
         work("nga", 31, "Venice", subjects=["Slavery"]))
    for feed, expected in (("museum:nga", {"11", "12", "13"}), (VENICE, {"11", "12"})):
        taken = set()
        while found := catalogue.pick(feed, ["nga"], lambda source, source_id, taken=taken: source_id not in taken):
            assert set(found) == {"source", "source_id"}
            taken.add(found["source_id"])
        assert taken == expected
    assert {"177155", "31"} <= {item["source_id"] for item in catalogue.browse(sources=["nga"])}
    assert catalogue.facets()["sources"]["nga"] == 5


def test_a_work_already_here_or_rejected_is_not_taken_again(library, catalogue):
    library.add(picture(), title="Mine", source="rijks", source_id="1")
    library.reject(library.add(picture(), title="No", source="rijks", source_id="2", kind="discovery"))
    cfg = settings(follow(library, RIJKS))
    assert {turn(cfg, library, catalogue, days)["source_id"] for days in range(2)} == {"3", "4"}


def test_its_own_works_a_museum_and_a_theme_take_turns(library, catalogue):
    playlist_id = follow(library, RIJKS, VENICE)
    mine = library.add(picture(), title="Mine")
    library.add_to_playlist(playlist_id, [mine])
    cfg = settings(playlist_id)
    shown = [turn(cfg, library, catalogue, days) for days in range(6)]
    assert [art["source"] for art in shown] == ["upload", "rijks", "nga"] * 2
    assert len({art["id"] for art in shown}) == 5


def test_a_work_that_cannot_be_imported_gives_way_to_another(library, catalogue, museums):
    museums["rijks"].broken = {"1", "2", "3"}
    playlist_id = follow(library, RIJKS)
    cfg = settings(playlist_id)
    for tries in range(4):  # the evening before, every half hour
        artwork.prepare(cfg, library, None, NOON - timedelta(hours=14) + tries * artwork.RETRY, catalogue=catalogue)
    assert artwork.todays(cfg, library, NOON)["source_id"] == "4"


@pytest.mark.parametrize("given", [False, True])
def test_without_a_catalogue_my_selection_shows(library, tmp_path, museums, given):
    mine = library.add(picture(), title="Mine")
    cfg = settings(follow(library, RIJKS))
    assert turn(cfg, library, Catalogue(tmp_path / "empty") if given else None, 0)["id"] == mine


def test_another_tv_gets_its_own_new_work(library, catalogue):
    playlist_id = follow(library, RIJKS)
    cfg, other = settings(playlist_id), DisplayLibrary(library, "bedroom")
    assert turn(cfg, library, catalogue, 0)["id"] != turn(cfg, other, catalogue, 0)["id"]


def test_following_is_set_replaced_and_deleted_with_the_playlist(library):
    playlist_id = follow(library, RIJKS, VENICE)
    assert library.get_playlist(playlist_id)["explorer"] == [RIJKS, VENICE]
    library.update_playlist(playlist_id, "Salon 2", None, [])  # the other form leaves them alone
    library.follow_explorer(playlist_id, [VENICE, VENICE])
    assert library.get_playlist(playlist_id)["explorer"] == [VENICE]
    library.delete_playlist(playlist_id)
    with pytest.raises(ValueError):
        library.follow_explorer(playlist_id, [RIJKS])


# The pages


@pytest.fixture
def site(tmp_path, museums):
    app = create_app(tmp_path / "app", password=PASSWORD, testing=True)
    app.extensions["configs"].mutate(lambda raw: raw["art"].update(sources=["rijks", "nga"]))
    return app, app.test_client(), app.extensions["library"]


@pytest.fixture
def filled(site, museums):
    fill(site[0].extensions["explorer"].catalogue, museums, *(work("rijks", number) for number in range(1, 8)),
         work("nga", 11, "Venice"), work("nga", 12, "Venice"))
    return site


def read(client, path, language="en"):
    response = client.get(path, headers={**AUTH, "Accept-Language": language})
    assert response.status_code == 200, response.text
    return html.unescape(response.text)


def post(client, path, data):
    client.get("/", headers=AUTH)
    with client.session_transaction() as session:
        token = session["csrf"]
    return client.post(path, headers=AUTH, data={"csrf": token, **data})


def card_of(client, playlist_id, language="en"):
    return re.search(rf'id="playlist-{playlist_id}".*?</section>', read(client, "/playlists", language), re.S).group()


def boxes(card):
    return {key: bool(checked) for key, checked in re.findall(r'name="feed" value="([^"]+)"( checked)?', card)}


def test_a_playlist_is_made_from_a_museum_without_a_keyword(filled):
    app, client, library = filled
    assert '<option value="museum:rijks">Rijksmuseum</option>' in read(client, "/playlists")
    made = post(client, "/playlists", {"name": "Salon", "fill": "on", "feed": RIJKS})
    (item,) = library.playlists()
    assert item["explorer"] == [RIJKS] and library.searches() == []  # the name is not searched
    assert item["id"] in app.extensions["configs"].load().art.daily_sources
    assert len(item["works"]) == 5 and library.playlist_ready(item["id"])  # its first works, at once
    assert "5 works added to your artwork." in read(client, made.headers["Location"].split("#")[0])
    card = card_of(client, item["id"], "fr")
    assert card.count("Tirée de «\u00a0Rijksmuseum\u00a0»") == 5 and "/explorer?by=museum&museum=rijks" in card


def test_the_works_without_subjects_are_not_announced_nor_taken(site, museums):
    app, client, library = site
    fill(app.extensions["explorer"].catalogue, museums, work("rijks", 1), work("nga", 2, subjects=[]))
    text = read(client, "/playlists")
    assert '<option value="museum:rijks">' in text and '<option value="museum:nga">' not in text
    post(client, "/playlists", {"name": "Salon", "fill": "on", "feed": RIJKS})
    playlist_id = library.playlists()[0]["id"]
    library.follow_explorer(playlist_id, ["museum:nga"])
    assert artwork.discover(app.extensions["configs"].load(), library, None, "museum:nga", playlist=True,
                            catalogue=app.extensions["explorer"].catalogue) is None


def test_a_keyword_is_still_searched_beside_a_theme(filled):
    _, client, library = filled
    post(client, "/playlists", {"name": "Salon", "fill": "on", "keywords": "neige", "feed": VENICE})
    (item,) = library.playlists()
    assert [found["name"] for found in library.searches()] == ["neige"] and item["explorer"] == [VENICE]


def test_museums_and_themes_are_checked_and_unchecked(filled):
    _, client, library = filled
    playlist_id = library.add_playlist("Salon")
    everything = {RIJKS: False, "museum:nga": False, VENICE: False}
    assert boxes(card_of(client, playlist_id)) == everything
    path = f"/playlists/{playlist_id}/explorer"
    response = post(client, path, {"feed": [VENICE, "museum:louvre", "category:sea"]})
    assert response.headers["Location"].endswith(f"#playlist-{playlist_id}")
    card = card_of(client, playlist_id)
    assert boxes(card) == {**everything, VENICE: True} and card.count("Taken from “Venice”") == 2
    post(client, path, {"feed": [VENICE]})  # nothing new: nothing is looked for
    assert len(library.all()) == 2
    post(client, path, {})
    card = card_of(client, playlist_id)
    assert boxes(card) == everything and card.count("Brought by a museum or a theme you removed") == 2
    post(client, "/playlists/gone/explorer", {"feed": [VENICE]})
    assert "Playlist was not found" in read(client, "/playlists")


def test_a_museum_turned_off_is_said_and_can_be_unchecked(filled):
    app, client, library = filled
    playlist_id = follow(library, RIJKS, "collection:gone")
    app.extensions["configs"].mutate(lambda raw: raw["art"].update(sources=["nga"]))
    card = card_of(client, playlist_id)
    assert "Nothing to take for now: Rijksmuseum." in card and boxes(card)[RIJKS]
    assert "museum=rijks" not in card  # Explore would refuse it


def test_before_the_first_night_the_page_says_why_there_is_nothing(site):
    _, client, library = site
    playlist_id = library.add_playlist("Salon")
    assert "Explorer n’a pas encore d’œuvres" in card_of(client, playlist_id, "fr")
    assert 'name="feed"' not in read(client, "/playlists")


def test_an_unreadable_catalogue_leaves_the_page_open(filled, monkeypatch):
    app, client, library = filled
    playlist_id = follow(library, VENICE)

    def broken(**_):
        raise catalogue_module.sqlite3.OperationalError("locked")

    monkeypatch.setattr(app.extensions["explorer"].catalogue, "facets", broken)
    assert "Nothing to take for now: Venice." in card_of(client, playlist_id)


def test_another_tv_can_set_them_and_the_scheduler_has_the_catalogue(filled):
    app, client, library = filled
    displays = app.extensions["displays"]
    assert displays.catalogue is app.extensions["explorer"].catalogue
    other = displays.add("Bedroom", "192.168.1.51", "AA:BB:CC:DD:EE:00")
    playlist_id = library.add_playlist("Salon")
    assert post(client, f"/playlists/{playlist_id}/explorer?tv={other}", {"feed": RIJKS}).status_code == 302
    assert library.get_playlist(playlist_id)["explorer"] == [RIJKS] and len(library.all()) == 5
