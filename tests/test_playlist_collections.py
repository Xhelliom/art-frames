"""A playlist follows collections (docs/collections.md, part 3): its works are read at each draw, never copied."""

import base64
import html
import io
import re
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from PIL import Image

from art_frames import apps, artwork
from art_frames.config import Config
from art_frames.displays import Displays
from art_frames.rotation import Hold, Rotation
from art_frames.web import create_app

PASSWORD = "playlist-collections-password"
AUTH = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}
MONDAY = date(2026, 12, 7)
DECEMBER = ((12, 1), (12, 31))


def picture():
    output = io.BytesIO()
    Image.new("RGB", (640, 360), "#456789").save(output, "JPEG")
    return output.getvalue()


def add(library, title, **more):
    return library.add(picture(), title=title, **more)


def settings(*daily):
    return Config(tv={"ip": "192.168.1.50", "mac": "AA:BB:CC:DD:EE:FF"},
                  art={"sources": ["met"], "daily_sources": list(daily) or ["selection"]})


def salon(library, *titles, period=None, name="Salon"):
    """A playlist that follows « Ma galerie », which holds these works: (playlist, collection, work IDs)."""
    gallery, works = library.add_collection("Ma galerie"), [add(library, title) for title in titles]
    library.add_to_collection(gallery, works)
    playlist_id = library.add_playlist(name, period)
    library.follow_collections(playlist_id, [gallery])
    return playlist_id, gallery, works


def shown(cfg, library, days=0, **held):
    """The work on the TV at noon, ``days`` after Monday."""
    when = datetime(MONDAY.year, MONDAY.month, MONDAY.day, 12, tzinfo=UTC) + timedelta(days=days)
    return artwork.todays(cfg, library, when, **held)["id"]


def works_of(library, playlist_id):
    return library.get_playlist(playlist_id)["works"]


# What a playlist is made of


def test_the_works_are_those_added_and_those_of_each_collection_once_each(library):
    playlist_id, gallery, (a, b) = salon(library, "A", "B")
    sea, c, by_hand = library.add_collection("Bord de mer"), add(library, "C"), add(library, "By hand")
    library.add_to_collection(sea, [b, c])  # B is in both collections
    library.add_to_playlist(playlist_id, [by_hand, a])  # A is there by hand too
    library.follow_collections(playlist_id, [gallery, sea])
    item = library.get_playlist(playlist_id)
    assert item["works"] == [by_hand, a, b, c]
    assert (item["added"], item["collections"]) == ([by_hand, a], [gallery, sea])
    # Each shows once in a round of four.
    assert {shown(settings(playlist_id), library, n) for n in range(4)} == {by_hand, a, b, c}


def test_following_replaces_the_list_and_leaves_out_what_is_gone(library):
    playlist_id, gallery, _ = salon(library, "A")
    sea = library.add_collection("Bord de mer")
    library.follow_collections(playlist_id, [sea, "gone", sea])
    assert library.get_playlist(playlist_id)["collections"] == [sea]
    with pytest.raises(ValueError):
        library.follow_collections("gone", [gallery])
    # Saving the rest of the playlist, or deleting it, does not touch the collections.
    library.update_playlist(playlist_id, "Séjour", None, [])
    assert library.get_playlist(playlist_id)["collections"] == [sea]
    library.delete_playlist(playlist_id)
    assert [item["count"] for item in library.collections()] == [1, 0]


def test_works_of_a_collection_take_turns_with_the_searches(library):
    """A playlist with keywords and only followed works still gives these works their turn."""
    playlist_id, _, _ = salon(library, "A")
    search = library.add_search("Marine", [], {"query": "sea"})
    library.update_playlist(playlist_id, "Salon", None, [search])
    cfg = settings(playlist_id)
    for days in range(4):
        evening = datetime(2026, 12, 6, 23, tzinfo=UTC) + timedelta(days=days)
        artwork.prepare(cfg, library, None, evening)  # its searches fail: there is no searcher
    turns = [library.art_turn((MONDAY + timedelta(days=n)).isoformat())["via"] for n in range(4)]
    assert turns == ["works", search] * 2


# The example followed in the study


def test_a_work_that_arrives_can_play_from_the_next_change(library):
    playlist_id, gallery, works = salon(library, "A", "B", "C")
    cfg = settings(playlist_id)
    round_one = [shown(cfg, library, n) for n in range(3)]
    assert set(round_one) == set(works)
    d = add(library, "D")  # Wednesday, 14:00
    library.add_to_collection(gallery, [d])
    assert len(works_of(library, playlist_id)) == 4  # at once
    assert shown(cfg, library, 2) == round_one[2]  # what shows is not cut
    assert shown(cfg, library, 3) == d  # the only one left in this round
    assert shown(cfg, library, 4) in works


def test_a_work_that_arrives_in_the_middle_of_a_round_joins_those_left(library):
    playlist_id, gallery, works = salon(library, "A", "B", "C", "E")
    cfg = settings(playlist_id)
    before = {shown(cfg, library, n) for n in range(2)}
    d = add(library, "D")
    library.add_to_collection(gallery, [d])
    assert {shown(cfg, library, n) for n in range(2, 5)} == {*works, d} - before


# The other cases


@pytest.mark.parametrize("held", [False, True])
def test_alone_or_started_by_hand_the_first_work_replaces_my_selection_at_once(library, held):
    mine = add(library, "Mine")
    playlist_id, gallery, _ = salon(library, period=None if held else DECEMBER)
    cfg, how = settings(), {"playlist_id": playlist_id} if held else {}
    assert shown(cfg, library, **how) == mine
    before = artwork.revision(cfg, library, datetime(2026, 12, 7, 12, tzinfo=UTC), **how)
    d = add(library, "D")
    library.add_to_collection(gallery, [d])
    assert shown(cfg, library, **how) == d
    # The picture's revision changes with it: that is what sends the new one to the TV.
    assert artwork.revision(cfg, library, datetime(2026, 12, 7, 12, tzinfo=UTC), **how) != before


@pytest.mark.parametrize("held", [False, True])
def test_alone_or_started_by_hand_a_work_that_arrives_does_not_cut_another_of_the_playlist(library, held):
    playlist_id, gallery, (a,) = salon(library, "A", period=None if held else DECEMBER)
    how = {"playlist_id": playlist_id} if held else {}
    assert shown(settings(), library, **how) == a
    library.add_to_collection(gallery, [add(library, "D")])
    assert shown(settings(), library, **how) == a


def test_in_an_ordinary_draw_the_first_work_waits_for_the_next_change(library):
    mine = add(library, "Mine")
    playlist_id, gallery, _ = salon(library)
    cfg = settings(playlist_id)
    assert shown(cfg, library) == mine
    d = add(library, "D")
    library.add_to_collection(gallery, [d])
    assert shown(cfg, library) == mine
    assert shown(cfg, library, 1) == d


def test_a_work_that_leaves_the_collection_leaves_the_playlist(library):
    playlist_id, gallery, (a, b) = salon(library, "A", "B")
    library.remove_from_collection(gallery, a)
    assert works_of(library, playlist_id) == [b]
    assert {shown(settings(playlist_id), library, n) for n in range(4)} == {b}


def test_a_work_that_leaves_stays_when_it_is_there_by_hand_or_by_another_collection(library):
    playlist_id, gallery, (a, b, c) = salon(library, "A", "B", "C")
    sea = library.add_collection("Bord de mer")
    library.add_to_collection(sea, [b])
    library.follow_collections(playlist_id, [gallery, sea])
    library.add_to_playlist(playlist_id, [a])
    for art_id in (a, b, c):
        library.remove_from_collection(gallery, art_id)
    assert works_of(library, playlist_id) == [a, b]
    assert {shown(settings(playlist_id), library, n) for n in range(4)} == {a, b}


def test_a_work_switched_off_stays_filed_and_never_plays(library):
    playlist_id, gallery, (a, b) = salon(library, "A", "B")
    library.update(a, selected=False, fit="contain", x=.5, y=.5)
    assert {art["id"] for art in library.collection_works(gallery)} == {a, b}
    assert {shown(settings(playlist_id), library, n) for n in range(4)} == {b}
    library.update(b, selected=False, fit="contain", x=.5, y=.5)
    assert not library.playlist_ready(playlist_id)


def test_an_empty_collection_leaves_the_rest_of_the_playlist_then_my_selection(library):
    mine = add(library, "Mine")
    playlist_id, _, _ = salon(library)
    cfg = settings(playlist_id)
    assert not library.playlist_ready(playlist_id)
    assert shown(cfg, library) == mine
    by_hand = add(library, "By hand")
    library.add_to_playlist(playlist_id, [by_hand])
    assert {shown(cfg, library, n) for n in range(1, 5)} == {by_hand}


def test_deleting_the_collection_removes_the_link_and_keeps_the_works(library):
    playlist_id, gallery, (a, b) = salon(library, "A", "B")
    library.add_to_playlist(playlist_id, [a])
    library.delete_collection(gallery)
    item = library.get_playlist(playlist_id)
    assert (item["works"], item["collections"]) == ([a], [])
    assert {art["id"] for art in library.all()} == {a, b}


def test_renaming_the_collection_changes_nothing_for_the_playlist(library):
    playlist_id, gallery, _ = salon(library, "A", "B")
    before = library.get_playlist(playlist_id)
    library.rename_collection(gallery, "Mes trouvailles")
    assert library.get_playlist(playlist_id) == before
    # An application still sends to the first name, and the playlist has the work.
    assert library.collection_for("Mes trouvailles") == gallery


def test_one_work_cannot_be_kept_out_of_one_playlist_only(library):
    """Not possible at first: it is taken out of the collection instead."""
    playlist_id, gallery, (a, b) = salon(library, "A", "B")
    library.remove_from_playlist(playlist_id, a)
    assert works_of(library, playlist_id) == [a, b]
    library.remove_from_collection(gallery, a)
    assert works_of(library, playlist_id) == [b]


def test_every_tv_plays_the_followed_works(configs, library):
    add(library, "Mine")
    _, _, works = salon(library, "A", "B", period=DECEMBER)
    configs.save(settings())
    displays = Displays(configs, library, None)
    screen = displays.get(displays.add("Bedroom", "192.168.1.51", "AA:BB:CC:DD:EE:00"))
    assert shown(screen.configs.load(), screen.library) in works


# The pages: the count, "Show now" and the banner


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setattr("art_frames.web.apps.installed", lambda *_args, **_kwargs: [])
    app = create_app(tmp_path, password=PASSWORD, testing=True)
    library = app.extensions["library"]
    library.set_state("tv_status", {"paired": True})
    app.extensions["configs"].mutate(lambda raw: raw["site"].update(providers=["art"]))
    return app, app.test_client(), library


def read(client, path, language="en"):
    response = client.get(path, headers={**AUTH, "Accept-Language": language})
    assert response.status_code == 200, response.text
    return html.unescape(response.text)


def post(client, path, data):
    client.get("/", headers=AUTH)
    with client.session_transaction() as session:
        token = session["csrf"]
    return client.post(path, headers=AUTH, data={"csrf": token, **data})


def play(app, *daily):
    app.extensions["configs"].mutate(lambda raw: raw["art"].update(daily_sources=list(daily)))


def banner(client):
    block = re.search(r'<div[^>]*id="now-playing".*?</div>', read(client, "/tv/main"), re.S).group()
    return " ".join(re.sub(r"<[^>]+>", " ", block).split())


def test_the_pages_count_the_followed_works(site):
    _, client, library = site
    playlist_id, gallery, (a, _b) = salon(library, "A", "B")
    card = re.search(r'id="playlist-.*?</section>', read(client, "/playlists"), re.S).group()
    assert "2 works" in card and "Play on TV" in card
    assert "/remove" not in card  # these works are taken out in the collection
    library.add_to_playlist(playlist_id, [a])
    library.add_to_collection(gallery, [add(library, "D")])
    card = re.search(r'id="playlist-.*?</section>', read(client, "/playlists"), re.S).group()
    assert "3 works" in card and "/remove" not in card  # A was chosen too, but the collection brings it anyway
    row = re.search(r"Salon.*", read(client, "/playing"), re.S).group()
    assert re.search(r"\d+ works?", row).group() == "3 works"


def test_show_now_offers_a_playlist_that_only_follows_a_collection(site):
    _, client, library = site
    playlist_id, gallery, _ = salon(library)

    def button():
        page = read(client, "/tv/main?pick=playlist")
        return re.search(rf'<button[^>]*class="pick-row"[^>]*value="{playlist_id}".*?</button>', page, re.S).group()

    assert " disabled" in button() and "0 works" in button()
    library.add_to_collection(gallery, [add(library, "D")])
    assert " disabled" not in button() and "1 work " in button()
    assert library.playlist_ready(playlist_id)  # what starting it checks, here and in the API


def test_the_banner_names_the_playlist_for_a_followed_work(site):
    app, client, library = site
    waits = "Nothing is ready in it yet, so My selection shows."
    add(library, "Mine")
    playlist_id, gallery, _ = salon(library)
    tv = app.extensions["displays"].get("main")
    now = datetime.now(ZoneInfo(tv.configs.load().timezone))
    Rotation(library, tv.configs.load().tv.identity).set_hold(
        Hold(apps.ARTWORK_ID, now + timedelta(hours=1), playlist_id=playlist_id))
    assert "playlist Salon" in banner(client) and waits in banner(client)
    library.add_to_collection(gallery, [add(library, "D")])
    assert "playlist Salon" in banner(client) and waits not in banner(client)
    Rotation(library, tv.configs.load().tv.identity).resume()
    play(app, playlist_id)
    library.forget_art("2000-01-01")
    assert "playlist Salon" in banner(client) and waits not in banner(client)
    play(app, "selection")  # switched off: its work stays until the next change, and is still named
    assert "playlist Salon" in banner(client)


def test_deleting_a_collection_names_the_playlists_that_follow_it(site):
    _, client, library = site
    playlist_id, gallery, _ = salon(library, "A")
    sea = library.add_collection("Bord de mer")
    assert "The playlist Salon will stop following it." in read(client, f"/gallery?collection={gallery}")
    assert "stop following" not in read(client, f"/gallery?collection={sea}")
    library.follow_collections(library.add_playlist("Noël & hiver"), [gallery])
    page = f"/gallery?collection={gallery}"
    assert "The playlists Salon and Noël & hiver will stop following it." in read(client, page)
    assert "Les playlists Salon et Noël & hiver ne la suivront plus." in read(client, page, "fr")
    assert post(client, f"/collections/{gallery}/delete", {}).status_code == 302
    assert works_of(library, playlist_id) == [] and len(library.all()) == 1


def test_an_image_sent_by_an_application_reaches_the_playlist(site):
    app, client, library = site
    playlist_id, gallery, _ = salon(library, "A")
    library.add_to_collection(library.collection_for("Ma galerie"), [add(library, "Sent", source="api", source_id="1")])
    assert len(works_of(library, playlist_id)) == 2


def test_the_pages_work_the_same_on_another_tv(site):
    app, client, library = site
    other = app.extensions["displays"].add("Bedroom", "192.168.1.51", "AA:BB:CC:DD:EE:00")
    playlist_id, gallery, _ = salon(library, "A", "B")
    assert "The playlist Salon will stop following it." in read(client, f"/gallery?collection={gallery}&tv={other}")
    assert "2 works" in read(client, f"/playlists?tv={other}")
    for on in ("1", ""):
        assert post(client, f"/playlists/{playlist_id}/plays?tv={other}", {"on": on}).status_code == 302
    assert post(client, f"/collections/{gallery}/rename?tv={other}", {"name": "Mes trouvailles"}).status_code == 302
    assert library.collections()[0]["name"] == "Mes trouvailles"
    files = {"images": (io.BytesIO(picture()), "sea.jpg"), "force": "1"}
    assert post(client, f"/gallery/import?tv={other}", files).status_code == 302
    assert "sea" in {art["title"] for art in library.all()}
    assert app.extensions["displays"].get(other).library.get_playlist(playlist_id)["works"]


# The Playlists page: choosing the collections, and where each work comes from


def card_of(client, playlist_id, language="en"):
    page = read(client, "/playlists", language)
    return re.search(rf'id="playlist-{playlist_id}".*?</section>', page, re.S).group()


def origin(card, title):
    """What the playlist's card says of one work, in words."""
    item = next(item for item in re.findall(r"<li>.*?</li>", card, re.S) if f"<p>{title}</p>" in item)
    return " ".join(re.sub(r"<[^>]+>", " ", item).split())


def parts(card):
    """The number of works that each part brings: collections, museums and themes, chosen by hand, keywords."""
    return [int(num) for num in re.findall(r'</h4><span class="small">(\d+) ', card)]


def test_collections_are_checked_and_unchecked_in_a_playlist(site):
    _, client, library = site
    playlist_id = library.add_playlist("Salon")
    assert "No collection yet." in card_of(client, playlist_id)
    gallery, sea = library.add_collection("Ma galerie"), library.add_collection("Bord de mer")
    library.add_to_collection(gallery, [add(library, "A")])

    def boxes():
        found = re.findall(r'name="collection" value="([^"]+)"( checked)?', card_of(client, playlist_id))
        return {key: bool(checked) for key, checked in found}

    assert boxes() == {gallery: False, sea: False}
    response = post(client, f"/playlists/{playlist_id}/collections", {"collection": [gallery, sea]})
    assert response.headers["Location"].endswith(f"#playlist-{playlist_id}")
    assert boxes() == {gallery: True, sea: True} and len(works_of(library, playlist_id)) == 1
    post(client, f"/playlists/{playlist_id}", {"name": "Salon 2"})  # the other form leaves them alone
    assert boxes() == {gallery: True, sea: True}
    post(client, f"/playlists/{playlist_id}/collections", {"collection": [sea]})
    assert boxes() == {gallery: False, sea: True} and works_of(library, playlist_id) == []
    post(client, f"/playlists/{playlist_id}/collections", {})
    assert boxes() == {gallery: False, sea: False}
    post(client, "/playlists/gone/collections", {"collection": [sea]})
    assert "Playlist was not found" in read(client, "/playlists")


def test_each_work_says_where_it_comes_from(site):
    _, client, library = site
    playlist_id, gallery, (a, _b) = salon(library, "A", "B")
    sea = library.add_collection("Bord de mer")
    library.add_to_collection(sea, [a])
    library.follow_collections(playlist_id, [gallery, sea])
    marine, other = (library.add_search(name, [], {"query": name}) for name in ("marine", "neige"))
    library.update_playlist(playlist_id, "Salon", None, [marine, other])
    by_hand = add(library, "Mine")
    found, lost = (add(library, title, kind="discovery", search_id=key, source="met", source_id=title)
                   for title, key in (("Found", marine), ("Lost", other)))
    library.add_to_playlist(playlist_id, [a, by_hand, found, lost])
    library.delete_search(other)
    card = card_of(client, playlist_id)
    assert "Comes from Ma galerie , Bord de mer Chosen by hand" in origin(card, "A") and "Remove" not in origin(card, "A")
    assert "Comes from Ma galerie" in origin(card, "B") and "Chosen" not in origin(card, "B")
    assert "Remove" not in origin(card, "B")
    assert "Chosen by hand Remove" in origin(card, "Mine") and "Comes from" not in origin(card, "Mine")
    assert "Found for “marine” Remove" in origin(card, "Found")
    assert "Found by a search you removed Remove" in origin(card, "Lost")
    assert parts(card) == [2, 0, 2, 2]
    assert "Vient de Ma galerie" in origin(card_of(client, playlist_id, "fr"), "B")


def test_a_collection_becomes_a_playlist_that_plays(site):
    app, client, library = site
    gallery = library.add_collection("Ma galerie")
    library.add_to_collection(gallery, [add(library, "A")])
    assert "Make it a playlist" in read(client, f"/gallery?collection={gallery}")
    response = post(client, f"/collections/{gallery}/playlist", {})
    (item,) = library.playlists()
    assert response.headers["Location"].endswith(f"#playlist-{item['id']}")
    assert (item["name"], item["collections"], len(item["works"])) == ("Ma galerie", [gallery], 1)
    assert item["id"] in app.extensions["configs"].load().art.daily_sources
    assert 'aria-checked="true"' in card_of(client, item["id"])
    assert "Followed by the playlist Ma galerie." in read(client, f"/gallery?collection={gallery}")


def test_making_the_same_playlist_twice_switches_the_first_one_on(site):
    app, client, library = site
    gallery = library.add_collection("Ma galerie")
    post(client, f"/collections/{gallery}/playlist", {})
    (item,) = library.playlists()
    post(client, f"/playlists/{item['id']}/plays", {})
    assert item["id"] not in app.extensions["configs"].load().art.daily_sources
    post(client, f"/collections/{gallery}/playlist", {})
    assert len(library.playlists()) == 1 and item["id"] in app.extensions["configs"].load().art.daily_sources
    assert post(client, "/collections/gone/playlist", {}).status_code == 302
    assert "Collection was not found" in read(client, "/gallery") and len(library.playlists()) == 1


def test_a_collection_becomes_a_playlist_from_another_tv(site):
    app, client, library = site
    other = app.extensions["displays"].add("Bedroom", "192.168.1.51", "AA:BB:CC:DD:EE:00")
    gallery = library.add_collection("Ma galerie")
    assert post(client, f"/collections/{gallery}/playlist?tv={other}", {}).status_code == 302
    (item,) = library.playlists()
    assert post(client, f"/playlists/{item['id']}/collections?tv={other}", {}).status_code == 302
    assert library.get_playlist(item["id"])["collections"] == []
