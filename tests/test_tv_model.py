"""What the TV shows, and when it changes: Schedule, Now, Home, Household settings and the first run."""

import json
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from test_app_schedule import three_apps  # noqa: F401  (a fixture)
from test_health_page import identity, paired
from test_i18n import ENGLISH
from test_i18n_tv import follow, has, main, read
from test_now_page import sent, site  # noqa: F401  (site is a fixture)
from test_schedule_page import block, plan, strip
from test_web import PASSWORD, auth

from art_frames import apps, artwork
from art_frames.config import ConfigStore
from art_frames.web import create_app


def english(client, path):
    return main(read(client, path, ENGLISH))


def french(client, path):
    return main(read(client, path))


def delivered(app, app_id, *, confirmed=True, current=True):
    """The last upload to this TV is `app_id`'s picture. For Artwork, `current`: it is the artwork of now."""
    library = app.extensions["library"]
    digest, at = sent(app)
    library.set_state("last_upload", {**library.state("last_upload"), "app": app_id})
    if confirmed:
        library.set_state("last_display", {"device": identity(app), "at": (at + timedelta(seconds=5)).isoformat(),
                                           "image_sha256": digest})
    if app_id == apps.ARTWORK.id:
        cfg = app.extensions["configs"].load()
        key = artwork.revision(cfg, library, datetime.now().astimezone()) if current else "an older piece"
        library.set_state("display_key:" + identity(app), key)


# Schedule

def test_the_schedule_shows_the_daily_artwork_in_the_free_hours_and_what_changes_when(site, image_bytes):  # noqa: F811
    app, library, client = site
    library.add(image_bytes, title="Piece")
    plan(app.extensions["configs"], [block("news", "07:00", "10:00"), block("photos", "09:00", "12:00")])
    page = english(client, "/tv/main/schedule")
    assert [what for _, what in strip(page)][0] == "The rest of the time"
    assert re.search(r'<a class="segment-text" href="#rest-of-time">The rest of the time</a>', page)
    box = re.search(r'<section class="card what-changes".*?</section>', page, re.S).group(0)
    has(box, "What changes, and when", "Outside scheduled layouts, the TV shows what is checked under",
        "Each layout is redrawn every 15 min. This does not change the artwork.",
        "they take turns every 5 min.", "The artwork changes at 12:00 AM.")
    assert re.search(r'href="/household[^"]*#refresh"', box) and 'href="#turns"' in box
    assert re.search(r'href="/household[^"]*#artwork"', box)
    page = french(client, "/tv/main/schedule")
    assert [what for _, what in strip(page)][0] == "Le reste du temps"
    has(page, "Ce qui change, et quand", "Hors des vues prévues, la TV montre ce qui est coché dans",
        "Chaque vue est redessinée toutes les 15 min. Cela ne change pas l’œuvre affichée.",
        "L’œuvre change à 00:00.")
    has(page, "D’abord le choix à la main, puis le planning, puis ce qui tourne.")
    has(english(client, "/tv/main/schedule"), "First what you choose by hand, then the schedule, then what plays.")
    app.extensions["configs"].mutate(lambda raw: raw["art"].update(change_every="3h"))
    has(english(client, "/tv/main/schedule"), "The artwork changes every 3 hours, counted from 12:00 AM.")


def test_the_schedule_points_an_empty_library_to_find_art(site):  # noqa: F811
    _, _, client = site
    assert re.search(r'Add artwork from <a href="/discover[^"]*">Find art</a>', english(client, "/tv/main/schedule"))


# Now and Home

def test_now_and_home_name_the_daily_artwork_and_when_it_changes(site, image_bytes):  # noqa: F811
    app, library, client = site
    paired(library)
    library.add(image_bytes, title="Water Lilies", artist="Monet")
    plan(app.extensions["configs"])
    delivered(app, apps.ARTWORK.id)
    line = "Artwork: Water Lilies, Monet · changes at 12:00 AM"
    page = english(client, "/tv/main")
    has(page, "On screen: « Water Lilies », Monet · My selection", "next artwork", "On screen since ")
    assert "Sent 10 minutes ago" not in page
    has(english(client, "/"), f"<dd>{line}")
    has(french(client, "/"), "Œuvre : Water Lilies, Monet · change à 00:00")
    has(french(client, "/tv/main"), "Affiché depuis ", "À l’écran : « Water Lilies », Monet · Ma sélection")
    # A picture of an earlier period: no title that may not be on the TV.
    delivered(app, apps.ARTWORK.id, current=False)
    page = english(client, "/tv/main")
    has(page, "Artwork · My selection", "next artwork")
    assert "Water Lilies" not in page.split('id="now-playing"')[1].split("</div>")[0]


def test_now_and_home_say_how_often_a_layout_is_redrawn(site):  # noqa: F811
    app, library, client = site
    paired(library)
    delivered(app, "morning")
    has(english(client, "/tv/main"), "On screen: Morning · on the schedule", "redrawn every 15 min", "On screen since ")
    has(english(client, "/"), "<dd>Morning (redrawn every 15 min) · on screen since ")
    has(french(client, "/"), "<dd>Morning (redessinée toutes les 15 min) · affiché depuis ")
    # A picture the TV did not confirm is only sent.
    library.delete_state("last_display")
    delivered(app, "morning", confirmed=False)
    has(english(client, "/tv/main"), "Sent 10 minutes ago")
    has(english(client, "/"), "<dd>Morning (redrawn every 15 min) · sent 10 minutes ago")


# Household settings

def test_household_explains_layout_updates_and_the_daily_artwork(site, image_bytes):  # noqa: F811
    app, library, client = site
    page = english(client, "/household")
    has(page, ">Layout updates</h2>",
        "How often weather, news and other layouts are redrawn. It does not change the artwork.",
        "Every hour. For dashboards that change slowly.",
        "How often the artwork on your TVs changes, in which order, and what searches leave out.",
        "<label>Artwork changes at<")
    assert "New day starts at" not in page
    assert re.search(r'Add artwork from <a href="/discover[^"]*">Find art</a>', page)
    # The museums have their own card: they feed Find art, not the daily artwork.
    daily = re.search(r'<section class="card settings-panel" id="artwork".*?</section>', page, re.S).group(0)
    assert 'name="sources"' not in daily
    museums = re.search(r'<section class="card settings-panel" id="museum-sources".*?</section>', page, re.S).group(0)
    has(museums, ">Museums and image banks shown in Find art</h2>", 'name="sources"', 'action="/household/museums')
    library.add(image_bytes, title="Piece")
    page = french(client, "/household")
    has(page, ">Mise à jour des vues</h2>",
        "À quelle fréquence la météo, les infos… sont redessinées. Ne change pas l’œuvre affichée.",
        "À quelle fréquence l’œuvre change sur vos téléviseurs",
        "<label>L’œuvre change à<", ">Musées et banques d’images affichés dans Trouver des œuvres</h2>")
    assert "Ajoutez des œuvres depuis" not in page


def test_the_museums_and_the_daily_artwork_save_apart(site):  # noqa: F811
    app, _, client = site
    configs = app.extensions["configs"]
    follow(client, "/household/museums", {"sources": ["met"]}, ENGLISH)
    assert configs.load().art.sources == ["met"]
    follow(client, "/household/artwork", {"order": "sequential", "change_at": "05:00", "enabled": "on"}, ENGLISH)
    cfg = configs.load()
    assert cfg.art.sources == ["met"] and cfg.art.order == "sequential"


# Empty library, first run

def test_home_points_an_empty_library_to_find_art(site, image_bytes):  # noqa: F811
    app, library, client = site
    note = r'Add artwork from <a href="/discover[^"]*">Find art</a>'
    assert re.search(note, english(client, "/"))
    assert re.search(r'Ajoutez des œuvres depuis <a href="/discover[^"]*">Trouver des œuvres</a>', french(client, "/"))
    library.add(image_bytes, title="Piece")
    assert not re.search(note, english(client, "/"))


def test_the_first_run_asks_for_artwork_and_never_names_a_starter_website(tmp_path, monkeypatch, image_bytes):
    monkeypatch.setattr(apps, "usable", lambda cfg: [])
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    client = app.test_client()
    page = english(client, "/")
    assert re.search(r'<a href="/discover[^"]*">Add your first artwork</a>', page)
    has(french(client, "/"), "Ajoutez vos premières œuvres")
    app.extensions["configs"].mutate(lambda raw: raw["tv"].update(ip="192.168.1.50"))
    paired(app.extensions["library"])
    done = client.get("/tv/main/setup?step=done", headers=auth()).text
    assert "starter website" not in done and "Add artwork" in done
    app.extensions["library"].add(image_bytes, title="Piece")
    assert "Add your first artwork</a>" not in english(client, "/")


# A TV's own sources

def bedroom_on_marines(app, library, image_bytes):
    """A second TV that plays the playlist Marines instead of what the household plays."""
    work = library.add(image_bytes, title="Harbour")
    marines = library.add_playlist("Marines", None)
    library.add_to_playlist(marines, [work])
    other = app.extensions["displays"].add("Bedroom")

    def change(raw):
        next(item for item in raw["displays"] if item["id"] == other)["daily_sources"] = [marines]

    app.extensions["configs"].mutate(change)
    return other


def test_the_tv_page_says_the_work_comes_from_this_tvs_setting(site, image_bytes):  # noqa: F811
    app, library, client = site
    paired(library)
    plan(app.extensions["configs"])
    other = bedroom_on_marines(app, library, image_bytes)
    page = english(client, f"/tv/{other}")
    assert "This TV’s setting · playlist Marines" in page
    assert re.search(rf'href="/tv/{other}/schedule[^"]*#tv-exceptions">This TV’s setting</a>', page)
    assert "This TV’s setting" not in english(client, "/tv/main")
    assert "réglage de cette télé · playlist Marines" in french(client, f"/tv/{other}")


def test_a_tvs_own_sources_leave_its_scheduled_layouts_in_their_hours(site, image_bytes):  # noqa: F811
    app, library, client = site
    configs = app.extensions["configs"]
    plan(configs, [block("news", "07:00", "10:00")])
    before = english(client, "/tv/main/schedule")
    bedroom_on_marines(app, library, image_bytes)

    def change(raw):
        raw["daily_sources"] = [library.playlists()[0]["id"]]

    configs.mutate(change)
    assert strip(english(client, "/tv/main/schedule")) == strip(before)
    cfg = configs.load()
    at_eight = datetime.now(ZoneInfo(cfg.timezone)).replace(hour=8, minute=0)
    assert app.extensions["displays"].get("main").controller.plan(cfg, at_eight).app.id == "news"


def test_settings_from_before_read_back_and_the_new_field_is_written_only_when_set(tmp_path):
    store = ConfigStore(tmp_path)
    old = {"displays": [{"id": "a" * 32, "name": "Bedroom"}]}
    (tmp_path / "settings.json").write_text(json.dumps(old))
    cfg = store.load()
    assert cfg.daily_sources is None and cfg.displays[0].daily_sources is None
    store.save(cfg)
    assert '"daily_sources"' not in (tmp_path / "settings.json").read_text()
    cfg.displays[0].daily_sources = ["selection"]
    store.save(cfg)
    saved = json.loads((tmp_path / "settings.json").read_text())
    assert saved["displays"][0]["daily_sources"] == ["selection"] and "daily_sources" not in saved
    assert store.load().displays[0].daily_sources == ["selection"]
