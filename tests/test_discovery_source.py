"""Discovery among the sources of the daily artwork: its turns, moments, one TV's setting, Show now, and what the
pages say when it has nothing to bring. No network."""

import base64
import html
import io
import re
from datetime import UTC, datetime, timedelta

import pytest
from PIL import Image

from art_frames import artwork, providers
from art_frames.config import Config, ConfigStore
from art_frames.displays import DisplayLibrary
from art_frames.explorer import Catalogue
from art_frames.explorer.listings import Step
from art_frames.network import FetchError
from art_frames.rotation import Hold, Rotation
from art_frames.web import create_app

PASSWORD = "correct horse battery"
AUTH = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}
FRENCH = {**AUTH, "Accept-Language": "fr"}
TV = {"ip": "192.168.1.50", "mac": "AA:BB:CC:DD:EE:FF"}
DAY = datetime(2026, 12, 7, tzinfo=UTC)
ORIGIN = "New works, close to those you keep"


def picture(color="#456789"):
    output = io.BytesIO()
    Image.new("RGB", (640, 360), color).save(output, "JPEG")
    return output.getvalue()


def record(number, title="Vase of flowers", artist=None, **changes):
    return {"source": "met", "source_id": str(number), "title": title, "artist": artist or f"Painter {number}",
            "year": "1880", "begin_year": 1880, "end_year": 1880, "work_type": "painting", "era": None, "license": "CC0",
            "rights": "Public domain", "source_url": "https://example.org/1", "image": f"https://example.org/{number}.jpg",
            "thumb": "https://example.org/t.jpg", "small": f"https://example.org/{number}s.jpg", "width": 6000,
            "height": 4000, "subjects": ["Flowers"], "department": "", "classification": "Painting", **changes}


class Museum:
    FILTERS, HOSTS = frozenset(), {"example.org"}

    def __init__(self):
        self.works, self.error, self.downloads = {}, None, []

    def artwork(self, object_id):
        return dict(self.works[object_id])

    def fetch(self, url, **_):
        if self.error:
            raise self.error
        self.downloads.append(url)
        return picture()


@pytest.fixture
def museum(monkeypatch):
    fake = Museum()
    monkeypatch.setitem(providers.ADAPTERS, "met", fake)
    monkeypatch.setattr(providers, "fetch", fake.fetch)
    return fake


def fill(museum, root, *works):
    catalogue = Catalogue(root / "explorer")
    catalogue.progress("met")
    catalogue.save("met", Step({}, list(works)), now=1)
    for item in works:
        museum.works[item["source_id"]] = item
        catalogue.put_thumb(catalogue.get("met", item["source_id"]), b"a thumbnail")
    return catalogue


@pytest.fixture
def catalogue(library, museum):
    return fill(museum, library.root, *(record(n) for n in range(1, 9)))


def keep(library, title="Bouquet of flowers", color="#112233"):
    return library.add(picture(color), title=title, artist="Someone Else", year="1885")


def settings(*daily, blocks=(), **changes):
    return Config(**{"tv": TV, "art": {"sources": ["met"], "daily_sources": list(daily)},
                     "app_schedule": {"week": {"default": {"blocks": list(blocks)}}}, **changes})


def moment(start="18:00", end="20:00"):
    return {"app": "artwork", "source": "discovery", "start": start, "end": end}


def discoveries(library):
    return [art for art in library.all() if art["search_id"] == "discovery"]


def run(cfg, library, catalogue, days, start=DAY):
    """What shows each day, each made ready on the evening before."""
    found = []
    for day in (start + timedelta(days=n) for n in range(days)):
        artwork.prepare(cfg, library, None, day - timedelta(hours=1), catalogue=catalogue)
        found.append(artwork.todays(cfg, library, day))
    return found


def test_it_is_off_by_default_and_written_only_when_chosen():
    assert Config().art.daily_sources == ["selection"]
    assert "discovery" not in Config().model_dump_json()
    assert Config(art={"daily_sources": ["selection", "discovery"]}).model_dump()["art"]["daily_sources"][1] == "discovery"


def test_off_it_brings_nothing(library, museum, catalogue):
    keep(library)
    run(settings("selection"), library, catalogue, 4)
    assert not museum.downloads


def test_it_takes_turns_with_my_selection_and_brings_a_new_work_each_time(library, museum, catalogue):
    kept = keep(library)
    shown = run(settings("selection", "discovery"), library, catalogue, 8)
    # The evening before the first day shows My selection.
    assert [art["id"] == kept for art in shown] == [False, True] * 4
    found = [art for art in shown if art["id"] != kept]
    assert len({art["id"] for art in found}) == len(museum.downloads) == 4
    for art in found:
        assert (art["kind"], art["search_id"], art["close_to"]) == ("discovery", "discovery", kept)
        assert art["reason"]


def test_a_discovery_goes_after_30_days_unless_it_is_kept(library, museum, catalogue):
    keep(library)
    first, second = run(settings("discovery"), library, catalogue, 2)
    library.keep(first["id"])
    now = datetime.now(UTC)
    assert library.purge(now + timedelta(days=29)) == []
    assert library.purge(now + timedelta(days=31)) == [second["id"]]


def test_one_made_ready_and_never_shown_goes_too(library, museum, catalogue):
    keep(library)
    artwork.prepare(settings("discovery"), library, None, DAY - timedelta(hours=1), catalogue=catalogue)
    ready = discoveries(library)
    assert ready and all(art["shown_at"] is None for art in ready)
    library.purge(datetime.now(UTC) + timedelta(days=31))
    assert not discoveries(library)


def test_a_work_no_tv_showed_serves_before_another_is_imported(library, museum, catalogue):
    keep(library)
    cfg = settings("selection", "discovery")
    for day in range(8):  # the TV stays off: nothing asks for the day's work
        artwork.prepare(cfg, library, None, DAY + timedelta(days=day, hours=-1), catalogue=catalogue)
    assert len(museum.downloads) <= 2


def test_with_nothing_close_my_selection_shows_and_the_reason_is_kept(library, museum):
    kept = keep(library)
    empty = Catalogue(library.root / "explorer")
    assert [art["id"] for art in run(settings("discovery"), library, empty, 2)] == [kept] * 2
    assert library.state(artwork.DISCOVERY_MISS) == "catalogue"
    far = fill(museum, library.root, record(1, "Steam locomotive", subjects=["Railroads"], year="1450", begin_year=1450,
                                            end_year=1450))
    assert run(settings("discovery"), library, far, 1, DAY + timedelta(days=5))[0]["id"] == kept
    assert library.state(artwork.DISCOVERY_MISS) == "close"


def test_few_works_kept_never_block_it(library, museum):
    """Only one of the two has close works, all by one artist: they still come, one after the other."""
    keep(library), keep(library, "Steam locomotive", "#665544")
    catalogue = fill(museum, library.root, *(record(n, f"Vase of flowers {n}", "Odilon Redon") for n in range(1, 6)))
    shown = run(settings("discovery"), library, catalogue, 3)
    assert len({art["id"] for art in shown}) == 3 and {art["kind"] for art in shown} == {"discovery"}


def test_a_museum_that_fails_is_tried_again_and_the_work_then_takes_its_place(library, museum, catalogue):
    kept, cfg = keep(library), settings("discovery")
    museum.error = FetchError("down", status=503)
    assert run(cfg, library, catalogue, 1)[0]["id"] == kept
    assert library.state(artwork.DISCOVERY_MISS) == "failed"
    museum.error = None
    artwork.prepare(cfg, library, None, DAY + timedelta(minutes=5), catalogue=catalogue)
    assert artwork.todays(cfg, library, DAY)["kind"] == "discovery"
    assert library.state(artwork.DISCOVERY_MISS) == ""


def test_works_without_subjects_are_not_counted_as_works_to_discover(library, museum):
    catalogue = fill(museum, library.root, record(1), record(2, subjects=[]))
    cfg = Config(tv={"ip": "192.168.1.50", "mac": "AA:BB:CC:DD:EE:FF"}, art={"sources": ["met"]})
    assert artwork.works_to_discover(cfg, catalogue) == 1


def test_a_doubtful_record_is_left_out_and_the_next_one_comes(library, museum, catalogue):
    keep(library)
    for ident in list(museum.works)[:-2]:  # the museum's record changed since the catalogue read it
        museum.works[ident] = {**museum.works[ident], "license": None}
    for day in range(6):
        run(settings("discovery"), library, catalogue, 1, DAY + timedelta(days=day))
    assert {art["source_id"] for art in discoveries(library)} <= set(list(museum.works)[-2:])


@pytest.mark.parametrize("change", [{"license": None}, {"width": 1200, "height": 800}, {"width": 4000, "height": 6000},
                                    {"title": "Nude with flowers", "subjects": ["Flowers", "Female nudes"]}])
def test_the_filters_always_apply(library, museum, change):
    kept = keep(library)
    catalogue = fill(museum, library.root, record(1, **change))
    assert run(settings("discovery"), library, catalogue, 1)[0]["id"] == kept


def test_a_museum_switched_off_and_a_rejected_work_stay_out(library, museum):
    kept, catalogue = keep(library), fill(museum, library.root, record(1))
    off = settings("discovery", art={"sources": ["nga"], "daily_sources": ["discovery"]})
    assert run(off, library, catalogue, 1)[0]["id"] == kept
    on = settings("discovery")
    run(on, library, catalogue, 1, DAY + timedelta(days=3))
    library.reject(discoveries(library)[0]["id"])
    assert run(on, library, catalogue, 1, DAY + timedelta(days=5))[0]["id"] == kept


def test_with_an_empty_selection_no_hurtful_masterpiece_comes(library, museum):
    works = [record(1, "The Slave Market", highlight=True), record(2, "A River", highlight=True)]
    run(settings("discovery"), library, fill(museum, library.root, *works), 3)
    assert [art["source_id"] for art in discoveries(library)] == ["2"]


def test_a_hurtful_work_made_ready_before_the_rule_is_not_reused(library):
    for title in ("Slave Pen, Alexandria", "Roses"):
        art_id = library.add(picture(f"#{len(title):02}4455"), title=title, source="met", source_id=title, kind="discovery",
                             search_id="discovery")
        library.set_art_turn(f"2026-12-0{len(title) % 4 + 1}", "discovery", artwork_id=art_id, done=True)
    roses = art_id
    assert library.spare_discovery("2026-12-20") == library.unshown_discovery("discovery", "2026-12-20") == roses


def test_with_an_empty_selection_it_brings_masterpieces_at_once(library, museum):
    catalogue = fill(museum, library.root, record(1), *(record(n, highlight=True) for n in (2, 3, 4)))
    cfg = settings("selection", "discovery")
    assert artwork.todays(cfg, library, DAY) is None
    artwork.prepare(cfg, library, None, DAY + timedelta(minutes=1), catalogue=catalogue)
    shown = [artwork.todays(cfg, library, DAY), *run(cfg, library, catalogue, 2, DAY + timedelta(days=1))]
    assert {art["source_id"] for art in shown} == {"2", "3", "4"}  # My selection takes no empty turn
    assert {art["reason"] for art in shown} == {"masterpiece"}
    # None left: one of them again, never a plain frame.
    assert run(cfg, library, catalogue, 1, DAY + timedelta(days=3))[0]["source_id"] in {"2", "3", "4"}


def test_a_moment_has_a_work_of_its_own(library, museum, catalogue):
    keep(library)
    for daily in (["selection"], ["discovery"]):
        cfg = settings(*daily, blocks=[moment()])
        day = DAY + timedelta(days=10 * len(daily[0]))
        artwork.prepare(cfg, library, None, day + timedelta(hours=9), catalogue=catalogue)  # placed that morning
        rest = artwork.todays(cfg, library, day + timedelta(hours=9))
        shown = artwork.todays(cfg, library, day + timedelta(hours=18), source="discovery")
        assert shown["kind"] == "discovery" and shown["id"] != rest["id"]
        run(cfg, library, catalogue, 1, day + timedelta(days=1))
        assert artwork.todays(cfg, library, day + timedelta(days=1, hours=18), source="discovery")["id"] != shown["id"]


def test_one_tv_can_have_it_alone(library, museum, catalogue):
    kept = keep(library)
    other = {"id": "a" * 32, "name": "Bedroom", "tv": {}}
    home = settings("selection", displays=[other])
    alone = settings("selection", displays=[other], daily_sources=["discovery"])
    bedroom = DisplayLibrary(library, "a" * 32)
    assert run(home, library, catalogue, 1)[0]["id"] == kept
    assert run(alone, bedroom, catalogue, 1)[0]["kind"] == "discovery"


def test_two_tvs_never_get_the_same_work(library, museum, catalogue):
    keep(library)
    cfg, bedroom = settings("discovery"), DisplayLibrary(library, "a" * 32)
    evening = DAY - timedelta(hours=1)
    artwork.prepare(cfg, library, None, evening, catalogue=catalogue)
    artwork.prepare(cfg, bedroom, None, evening, catalogue=catalogue)
    assert artwork.todays(cfg, library, DAY)["id"] != artwork.todays(cfg, bedroom, DAY)["id"]


def test_held_it_brings_a_new_work_at_each_change(library, museum, catalogue):
    keep(library)
    cfg = settings("selection")
    artwork.discover_now(cfg, library, None, DAY, catalogue)
    first = artwork.todays(cfg, library, DAY, "discovery")
    evening, hold = DAY + timedelta(hours=23), Hold("artwork", None, playlist_id="discovery")
    artwork.prepare(cfg, library, None, evening, catalogue=catalogue, hold=hold)
    second = artwork.todays(cfg, library, DAY + timedelta(days=1), "discovery")
    assert {first["kind"], second["kind"]} == {"discovery"} and first["id"] != second["id"]


def test_an_older_library_gets_the_new_columns(library):
    art_id = keep(library)
    with library.connection() as db:
        db.execute("ALTER TABLE artwork DROP COLUMN reason")
        db.execute("ALTER TABLE artwork DROP COLUMN close_to")
    again = type(library)(library.root)
    assert (again.get(art_id)["reason"], again.get(art_id)["close_to"]) == ("", "")


# The pages


@pytest.fixture
def site(tmp_path, museum):
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    app.extensions["configs"].mutate(lambda raw: (raw.update(tv=TV), raw["art"].update(sources=["met"])))
    app.extensions["library"].set_state("tv_status", {"awake": True, "playing": False, "paired": True, "known": True})
    return app


def page(client, path="/tv/main/schedule", headers=AUTH):
    response = client.get(path, headers=headers)
    assert response.status_code == 200
    return html.unescape(response.text)


def post(client, path, **data):
    csrf = re.search(r'name="csrf" value="([^"]+)"', client.get("/tv/main/schedule", headers=AUTH).text).group(1)
    return client.post(path, headers=AUTH, data={"csrf": csrf, **data})


def saved(site):
    path = site.extensions["library"].root / "settings.json"
    return path.read_bytes()


def row(text):
    return re.search(r'<li class="playing-row[^"]*" id="rest-discovery">.*?</li>', text, re.DOTALL).group(0)


def test_its_line_is_off_and_its_switch_turns_it_on(site):
    client = site.test_client()
    keep(site.extensions["library"])
    before = saved(site)
    assert 'aria-checked="false"' in row(page(client)) and ORIGIN in row(page(client))
    assert "De nouvelles œuvres, proches de celles que vous gardez" in row(page(client, headers=FRENCH))
    assert saved(site) == before
    assert post(client, "/playlists/discovery/plays", on="1", back="schedule").status_code == 302
    assert site.extensions["configs"].load().art.daily_sources == ["selection", "discovery"]
    assert 'aria-checked="true"' in row(page(client))
    assert "Continuous: My selection and Discovery, taking turns" in page(client)
    post(client, "/playlists/discovery/plays", on="", back="schedule")
    assert saved(site).count(b"discovery") == 0


def test_the_schedule_says_why_it_brings_something_else(site, museum):
    client, library = site.test_client(), site.extensions["library"]
    post(client, "/playlists/discovery/plays", on="1", back="schedule")
    assert "My selection is empty, and Explore has no masterpiece to offer yet." in row(page(client))
    keep(library)
    assert "Explore has no work to offer yet, so My selection shows instead." in row(page(client))
    assert "Explorer n’a pas encore d’œuvre à proposer : Ma sélection passe" in row(page(client, headers=FRENCH))
    fill(museum, library.root, record(1, highlight=True))
    assert "instead" not in row(page(client))
    library.set_state(artwork.DISCOVERY_MISS, "close")
    assert "Nothing new is close to your works for now" in row(page(client))
    library.set_state(artwork.DISCOVERY_MISS, "")
    library.delete(library.all()[0]["id"])
    assert "My selection is empty, so Discovery brings museum masterpieces." in row(page(client))


def test_it_is_placed_as_a_moment(site):
    client = site.test_client()
    keep(site.extensions["library"])
    version = re.search(r'name="schedule_version" value="([0-9a-f]+)"', page(client)).group(1)
    assert 'value="artwork:discovery"' in page(client)
    post(client, "/tv/main/schedule/every/blocks", schedule_version=version, show="artwork:discovery", start="18:00", end="20:00")
    blocks = site.extensions["configs"].load().app_schedule.week.default.blocks
    assert [(block.source, block.start, block.end) for block in blocks] == [("discovery", "18:00", "20:00")]
    assert '<strong class="moment-name">Discovery</strong>' in page(client)


def test_one_tv_checks_it(site):
    client = site.test_client()
    site.extensions["displays"].add("Bedroom")
    assert re.search(r'name="source" value="discovery"', page(client))
    post(client, "/tv/main/playing", mode="own", source="discovery")
    assert site.extensions["configs"].load().daily_sources == ["discovery"]


def test_show_now_finds_a_work_and_the_page_and_the_api_name_it(site, museum, monkeypatch):
    client, library = site.test_client(), site.extensions["library"]
    keep(library)
    fill(museum, library.root, record(1), record(2))
    assert 'name="playlist" value="discovery"' in page(client, "/tv/main") and 'value="discovery"' in page(client, "/")
    controller = site.extensions["displays"].get("main").controller
    held = []
    monkeypatch.setattr(controller, "_show_now", lambda hold, now, art_mode: held.append(hold) or "published")
    post(client, "/screen/show-playlist", playlist="discovery", hold="resumed", tv="main")
    assert [hold.playlist_id for hold in held] == ["discovery"] and len(museum.downloads) == 1
    Rotation(library, site.extensions["configs"].load().tv.identity).set_hold(held[0])
    library.set_state(artwork.DISCOVERY_MISS, "close")  # of the next one: this one is on screen
    assert "<strong>Discovery</strong>" in page(client, "/tv/main") and "instead" not in page(client, "/tv/main")
    assert "Discovery plays on" in page(client, "/playlists")
    token = site.extensions["auth"].devices.create("Remote")
    state = client.get("/api/v1/state", headers={"Authorization": "Bearer " + token}).get_json()
    assert state["playlist"] == {"id": "discovery", "name": "Discovery"}
    assert state["artwork"]["title"] == "Vase of flowers"
    library.reject(next(art["id"] for art in library.all() if art["kind"] == "discovery"))
    assert "Nothing new is close to your works for now, so My selection shows instead." in page(client, "/tv/main")


def test_a_discovery_says_why_it_was_chosen(site, museum):
    client, library = site.test_client(), site.extensions["library"]
    keep(library, "Roses")
    catalogue = fill(museum, library.root, record(1))
    run(settings("discovery"), library, catalogue, 1)
    (found,) = [art["id"] for art in library.all() if art["kind"] == "discovery"]
    text = page(client, f"/artwork/{found}", FRENCH)
    assert re.search(r'discovery-reason">Proche de « Roses » · Fleurs</p>', text)
    with library.connection() as db:
        db.execute("UPDATE artwork SET reason='subject:gone'")
    assert "Close to “Roses”</p>" in page(client, f"/artwork/{found}")


def test_the_settings_survive_a_reload(tmp_path):
    store = ConfigStore(tmp_path)
    store.mutate(lambda raw: raw["art"].update(daily_sources=["discovery"]))
    assert ConfigStore(tmp_path).load().art.daily_sources == ["discovery"]
