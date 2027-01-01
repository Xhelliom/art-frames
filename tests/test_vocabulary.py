"""One word for each thing on the pages, in English and in French (docs/translating.md, Glossary)."""

import html
import importlib.util
import json
import re
from pathlib import Path

import pytest
from test_app_schedule import rest, three_apps  # noqa: F401  (a fixture)
from test_artwork import at
from test_health_page import paired
from test_i18n import ENGLISH, FRENCH
from test_i18n_tv import IP, MAC, make, read

from art_frames import artwork
from art_frames.config import Config

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("translations", ROOT / "scripts/translations.py")
translations = importlib.util.module_from_spec(spec)
spec.loader.exec_module(translations)


def first(value):
    return value if isinstance(value, str) else value[0]


def marked():
    return [(first(m.id), m.context or "") for m in translations.sources(ROOT) if m.id]


def french():
    return [(first(m.id), m.context or "", first(m.string))
            for path in translations.catalogs(ROOT, "fr") for m in translations.load(path) if m.id]


@pytest.fixture
def site(three_apps, tmp_path):  # noqa: F811
    app, client = make(tmp_path)
    app.extensions["configs"].mutate(lambda raw: raw.update(app_schedule=rest("morning")))
    app.extensions["configs"].mutate(lambda raw: raw["tv"].update(ip=IP, mac=MAC))
    paired(app.extensions["library"])
    return app, app.extensions["library"], client


def test_the_library_has_one_name():
    old = re.compile(r"\blibrary\b|your (own )?collection|add to collection", re.I)
    assert [text for text, _ in marked() if old.search(text)] == []
    assert [done for _, _, done in french() if re.search(r"bibliothèque|(votre|la) collection\b", done, re.I)] == []
    assert ("Add to your artwork", "", "Ajouter à vos œuvres") in french()


def test_a_museum_has_works_and_explore_has_themes():
    museum = re.compile(r"museum.{0,20} collections?\b|collections? (temporarily|of the museum)|enabled collection"
                        r"|all the collections", re.I)
    assert [text for text, _ in marked() if museum.search(text)] == []
    musee = re.compile(r"collections? (de|des|du) musées?|collection (momentanément|activée)|toutes les collections", re.I)
    assert [done for _, _, done in french() if musee.search(done)] == []
    assert {("Themes", "", "Thèmes"), ("← All the themes", "", "← Tous les thèmes")} <= set(french())
    glossary = (ROOT / "docs/translating.md").read_text(encoding="utf-8").split("## Glossary")[1]
    assert all(f"| {line} |" in glossary for line in (
        "museum | musée", "collection | collection", "theme | thème", "playlist | playlist"))


def test_now_and_next_have_one_translation():
    assert {done for text, _, done in french() if text in ("Now", "Now:")} == {"En ce moment", "En ce moment :"}
    assert {done for text, _, done in french() if text.startswith(("Now: %", "Now: <"))
            and not done.startswith("En ce moment")} == set()
    assert ("Next", "upcoming", "Ensuite") in french()


def test_website_stays_in_the_advanced_settings():
    advanced = {"Ready selector and page data. For custom websites.",
                "Website folder, ready selector and page data. For custom websites.", "Website build folder",
                "Inside the sites folder. Leave it blank for the default website.",
                "Your website reads it from /dayframe.json.", "TVs with their own website settings",
                "Use a page inside the website folder, such as index.html."}
    assert {text for text, _ in marked() if re.search(r"websites?\b", text, re.I)} - advanced == set()
    assert {text for text, _, done in french() if re.search(r"\bsites? (web|personnalisé)", done, re.I)} - advanced == set()


def test_a_french_layout_is_a_vue_and_ecran_is_the_panel():
    layout_as_screen = re.compile(
        r"\b(un|d’un|des|les|aucun|chaque|autre|deux|plusieurs|de l’|vos) (autre )?écrans?\b(?! noir)", re.I)
    assert [done for text, _, done in french() if "layout" in text.lower() and layout_as_screen.search(done)] == []
    words = {(text, context): done for text, context, done in french()}
    assert words["Layouts", ""] == words["Layouts", "layouts page"] == "Vues"
    assert words["Layout", "tab"] == "Vue"
    assert words["No layout is scheduled now", ""] == "Aucune vue n’est prévue en ce moment"
    assert words["Turn screen on", ""] == "Allumer l’écran"
    assert "vue" in (ROOT / "docs/translating.md").read_text(encoding="utf-8").split("## Glossary")[1]


@pytest.mark.parametrize(("headers", "name", "other", "tab"), [
    (ENGLISH, "News & weather", "Actualités et météo", "Layout"),
    (FRENCH, "Actualités et météo", "News & weather", "Vue"),
])
def test_a_layout_has_one_name_on_every_page(site, three_apps, headers, name, other, tab):  # noqa: F811
    app, _, client = site
    manifest = {"id": "news", "name": "News & weather"}
    (three_apps / "apps/news/layout.json").write_text(json.dumps(manifest), encoding="utf-8")
    app.extensions["configs"].mutate(lambda raw: raw.update(app_schedule=rest("news", "photos", swap=600)))
    for path in ("/", "/tv/main", "/tv/main/schedule", "/tv/main/health", "/layouts", "/layouts/news"):
        page = html.unescape(read(client, path, headers))
        assert name in page and other not in page, path
    now = html.unescape(read(client, "/tv/main", headers))
    assert f'data-pick-tab="screen">{tab}</a>' in now
    assert ">Screen</" not in now and ">Écran</" not in now


@pytest.mark.parametrize(("headers", "effect"), [
    (ENGLISH, "Off, it also leaves every playlist."),
    (FRENCH, "Éteint, elle sort aussi de toutes les playlists."),
])
def test_the_artwork_switch_says_it_takes_the_work_out_of_playlists(site, image_bytes, headers, effect):
    _, library, client = site
    art_id = library.add(image_bytes, title="Piece")
    card = re.search(r'<input type="checkbox" class="switch" name="selected".*?<details',
                     html.unescape(read(client, f"/artwork/{art_id}", headers)), re.S).group()
    assert effect in card


def test_a_plan_is_for_a_day_and_a_template_is_a_starter():
    texts = [text for text, _ in marked()]
    assert {"Templates", "Choose a template", "Apply template", "Change template", "Start from a template"} <= set(texts)
    assert [text for text in texts if re.search(r"ready-made plan|from a plan|apply (the )?plan|\bplans\b(?!\.)", text, re.I)
            and "own plans" not in text] == []


@pytest.mark.parametrize(("headers", "menu", "sends", "tokens"), [
    (ENGLISH, "Display settings", "Include scheduled sends", "API access tokens"),
    (FRENCH, "Réglages d’affichage", "Inclure les envois du planning", "Jetons d’accès (API)"),
])
def test_picture_activity_and_devices_are_renamed(site, headers, menu, sends, tokens):
    _, _, client = site
    page = read(client, "/tv/main/picture", headers)
    assert f"<h1>{menu}</h1>" in page and f"<span>{menu}</span>" in page and sends in page
    assert f">{tokens}</h2>" in read(client, "/server", headers)


@pytest.mark.parametrize(("headers", "button", "label"), [
    (ENGLISH, "Add", "Add to your artwork: Lilies"),
    (FRENCH, "Ajouter", "Ajouter à vos œuvres : Lilies"),
])
def test_find_art_adds_from_a_button_and_checks_from_the_picture(site, monkeypatch, headers, button, label):
    _, _, client = site
    from art_frames.providers import met
    art = {"source": "met", "source_id": "1", "title": "Lilies", "artist": "Monet", "year": "1906",
           "work_type": "painting", "subjects": ["Flowers"], "width": 5000, "height": 3000, "license": "CC0",
           "thumb": "https://example.org/a.jpg", "rights": "CC0", "source_url": "https://example.org/a"}
    monkeypatch.setattr(met, "search", lambda criteria, cursor: ([art], None))
    page = read(client, "/discover?q=monet&source=met", headers)
    card = re.search(r'<article class="card art-card">.*?</article>', page, re.S).group(0)
    assert re.search(r'<label class="discovery-image"><input type="checkbox" name="work" value="met:1"', card)
    assert re.search(rf'<button class="button sm" type="submit" name="only" value="met:1" aria-label="{label}">'
                     rf'<svg.*?</svg>{button}</button>', card, re.S)
    assert "<form" not in card  # one form holds every card


def test_the_now_page_has_a_visible_check_button(site):
    _, _, client = site
    page = read(client, "/tv/main", FRENCH)
    actions = page.split('class="page-header-actions"')[1].split('class="dropdown more-menu"')[0]
    assert re.search(r'action="/[^"]*check-tv[^"]*"', actions)
    assert ">Vérifier</button>" in re.sub(r"<svg.*?</svg>", "", actions, flags=re.S)
    assert "Vérifier ne réveille jamais le téléviseur ; seule l’heure d’allumage ou le capteur l’allume." in page


def test_the_artwork_page_says_works_are_included_and_shows_one_way_to_save(site, image_bytes):
    _, library, client = site
    art_id = library.add(image_bytes, title="Piece")
    assert "Chaque œuvre ajoutée a « Tourne sur la télé » coché par défaut." in read(client, "/gallery", FRENCH)
    page = read(client, f"/artwork/{art_id}", FRENCH)
    # Without JavaScript only the button shows; app.js hides it and shows the note instead.
    assert re.search(r"<span data-autosave-note hidden>[^<]+</span>", page)
    assert "[data-autosave-note]" in (ROOT / "art_frames/static/app.js").read_text(encoding="utf-8")
    assert "Ce passe-partout vaut pour cette œuvre." in page
    assert "vaut pour ce téléviseur" in read(client, "/tv/main/picture", FRENCH)


def test_show_now_asks_for_how_long_and_add_tv_says_what_is_shared(site):
    _, _, client = site
    page = read(client, "/tv/main", FRENCH)
    menu = re.search(r'<fieldset class="show-now-hold">.*?</fieldset>', page, re.S).group(0)
    for words in ("Pendant combien de temps ?", ">1 heure<", ">Jusqu’à ce que je reprenne<"):
        assert words in menu
    # The first choice depends on the time of day: the next change, or the longest hold.
    assert re.search(r"Jusqu’au prochain créneau \(|4 heures, puis retour à l’automatique \(", menu)
    assert ("Chaque téléviseur a son planning ; vues, œuvres et réglages du foyer sont communs."
            in read(client, "/tvs/new", FRENCH))


@pytest.mark.parametrize(("enabled", "line"), [(True, "Ajoutez des œuvres dans Art Frames pour les voir ici."),
                                               (False, "Activez les œuvres dans Art Frames pour en voir une ici.")])
def test_the_plain_frame_on_the_tv_speaks_the_household_language(library, enabled, line):
    french_home, english_home = (Config(language=language, art={"enabled": enabled}) for language in ("fr", "en"))
    assert artwork.compose(french_home, library, at("08:00")) == artwork.placeholder(line)
    original = artwork.EMPTY if enabled else artwork.OFF
    assert artwork.compose(english_home, library, at("08:00")) == artwork.placeholder(original)
    assert artwork.revision(french_home, library, at("08:00")) != artwork.revision(english_home, library, at("08:00"))
    automatic = Config(art={"enabled": enabled})
    assert artwork.revision(automatic, library, at("08:00")) == artwork.revision(english_home, library, at("08:00"))
