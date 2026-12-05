"""French for Household settings, the layout pages and Artwork: translations/reglages (docs/translating.md)."""

import io
import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from PIL import Image
from test_app_schedule import rest, three_apps, write  # noqa: F401  (a fixture)
from test_health_page import identity, paired
from test_i18n import ENGLISH, FRENCH, ROOT, injected
from test_i18n_tv import follow, has, main, make, read, send

from art_frames import apps, timezones
from art_frames.rotation import Rotation

CATALOG = ROOT / "art_frames" / "translations" / "reglages" / "fr" / "LC_MESSAGES" / "messages.po"


@pytest.fixture
def site(three_apps, tmp_path):  # noqa: F811
    """The real layout.json files of art-frames-layouts, as Morning (first), News and Photos."""
    real = ROOT / "art-frames-layouts" / "layouts"
    for app_id, target in (("morning", three_apps / "installed"), ("news", three_apps / "apps" / "news"),
                           ("photos", three_apps / "apps" / "photos")):
        shutil.copyfile(real / app_id / "layout.json", target / "layout.json")
    app, client = make(tmp_path)
    app.extensions["configs"].mutate(lambda raw: raw.update(app_schedule=rest("morning")))
    return app, client, three_apps


def fingerprint(app, app_id):
    chosen = apps.find(app_id)
    held = chosen.store(app.extensions["configs"].root)
    return held.fingerprint(held.manifest())


def test_household_settings_in_french_and_english(site):
    app, client, _ = site
    french = main(read(client, "/household"))
    has(french, "<h1>Réglages du foyer</h1>", "Les réglages communs à tous les téléviseurs.",
        ">Fuseau horaire</h2>", ">Actualisation</h2>", "Souvent", "Calme", "Toutes les 15 min.",
        ">Œuvre du jour</h2>",
        "Quand aucune vue n’est prévue au planning, chaque TV montre une de vos œuvres, qui change chaque jour "
        "à l’heure choisie. Désactivé : un cadre uni.",
        "Musées proposés dans Trouver des œuvres</summary>",
        "Seuls les musées cochés apparaissent dans la liste de recherche.",
        "Réglages avancés", "Données de la page, en JSON", "Sélecteur « prêt »",
        'label="Heure de l’Est (EST/EDT), New York, UTC', 'label="Heure du Japon (JST), Tokyo, UTC+9"')
    english = main(read(client, "/household", ENGLISH))
    has(english, "<h1>Household settings</h1>", "Settings that every TV shares.", ">Daily artwork</h2>",
        "Artwork shows on every TV when no layout is scheduled. When it is off, the TVs show a plain frame instead.",
        "Museums for Find art</summary>", "Only the checked museums appear in the Find art search list.",
        "Often", "Every 15 min. Good for most layouts.", 'label="Eastern Time (EST/EDT), New York, UTC')


def test_household_answers_in_french(site):
    app, client, _ = site
    has(follow(client, "/household/timezone", {"timezone": "pst"}),
        "Enregistré. Les plannings suivent désormais le fuseau America/Los_Angeles.")
    has(follow(client, "/household/refresh", {"refresh": "60"}), "Enregistré. Les vues s’actualisent")
    response = send(client, "/household/website", {"data": "[]", "path": "", "entry": "", "ready_selector": ""})
    assert response.status_code == 400
    assert "Les données de la page doivent être un objet JSON" in response.text
    has(follow(client, "/household/follow-shared", {"display": "nope"}), "Ce téléviseur n’existe plus.")
    english = follow(client, "/household/timezone", {"timezone": "pst"}, ENGLISH)
    has(english, "Saved. Schedules use America/Los_Angeles now.")


def test_timezone_names_follow_the_language_and_aliases_still_work(site):
    app, _, _ = site
    moment = datetime(2026, 1, 15, 12, 5, tzinfo=UTC)
    with app.test_request_context("/", headers=FRENCH):
        french = timezones.choices(moment)
        assert french[0]["label"] == "Heure de l’Est (EST/EDT), New York, UTC−5"
        assert "Eastern Time" in french[0]["keywords"]  # the English name still finds it
        assert timezones.normalize("Eastern Time") == "America/New_York"
    with app.test_request_context("/", headers=ENGLISH):
        assert timezones.choices(moment)[0]["label"] == "Eastern Time (EST/EDT), New York, UTC−5"


def test_the_layout_list_in_french_and_english(site):
    app, client, _ = site
    library = app.extensions["library"]
    paired(library)
    now = datetime.now(ZoneInfo(app.extensions["configs"].load().timezone))
    Rotation(library, identity(app)).record_success("morning", now - timedelta(hours=1))
    french = main(read(client, "/layouts"))
    has(french, "<h1>Vues</h1>", "Ces réglages valent pour tous les téléviseurs.", ">Tableau du matin</a>",
        ">Actualités et météo</a>", "Utilisée sur Frame 1 (", "tous les jours", "Sur aucun téléviseur",
        "Fonctionne", "À configurer", "Il manque à Photos ce réglage : lien de l’album partagé.", ">Configurer")
    english = main(read(client, "/layouts", ENGLISH))
    has(english, "<h1>Layouts</h1>", ">Morning dashboard</a>", "Used on Frame 1 (", "every day", "Not on any TV yet",
        "Working", "Needs setup", "Photos needs a shared album link before it can show anything.")


def test_a_layout_page_translates_its_layout_json_and_keeps_stored_values(site):
    app, client, _ = site
    french = main(read(client, "/layouts/news"))
    has(french, "<h1>Actualités et météo</h1>", "Édition des actualités", "Le pays et la langue de Google Actualités",
        '<option value="France (French)" selected>France (français)</option>',
        '<option value="celsius" selected>Celsius</option>', "Thème", "Ajouter : thème",
        "Afficher l’œuvre derrière les actualités", "Sur chaque téléviseur", ">Créer un aperçu</button>")
    photos = main(read(client, "/layouts/photos"))
    has(photos, "Lien de l’album partagé", '<option value="contain" selected>Entière</option>',
        '<option value="15 minutes" selected>15 minutes</option>', "En savoir plus")
    english = main(read(client, "/layouts/news", ENGLISH))
    has(english, "<h1>News &amp; weather</h1>".replace("&amp;", "&"), "News edition",
        '<option value="France (French)" selected>France (French)</option>',
        '<option value="celsius" selected>Celsius</option>', "Add topic", "Make a preview")
    # Saving in French stores the manifest's values.
    follow(client, "/layouts/photos", {"manifest": fingerprint(app, "photos"), "fit": "cover",
                                       "photo_interval": "Once a day", "sync_interval": "Every hour",
                                       "order": "Newest first"})
    chosen = apps.find("photos")
    assert chosen.store(app.extensions["configs"].root).get_values(["fit", "order"]) == {
        "fit": "cover", "order": "Newest first"}


def test_layout_answers_in_french(site):
    app, client, _ = site
    has(follow(client, "/layouts/photos", {"manifest": "old"}), "Cette vue a changé après l’ouverture de la page.")
    has(follow(client, "/layouts/photos/refresh", {"minutes": "5"}), "Enregistré. Les vues s’actualisent")
    has(follow(client, "/layouts/photos", {"manifest": fingerprint(app, "photos"), "fit": "cover",
                                           "photo_interval": "Once a day", "sync_interval": "Every hour",
                                           "order": "Shuffle"}), "Enregistré.")


def test_a_badge_of_a_layout_shows_in_french_on_home(site):
    app, client, _ = site
    app.extensions["configs"].mutate(lambda raw: raw.update(
        app_schedule=rest("news"), app_settings={"news-scope": {"show_art": False}}))
    app.extensions["configs"].mutate(lambda raw: raw.update(app_schedule={"week": {"default": {"blocks": [
        {"app": "news", "start": "00:00", "end": "24:00"}]}}}))
    has(read(client, "/"), '<span class="badge secondary">Sans œuvre</span>')
    has(read(client, "/", ENGLISH), '<span class="badge secondary">Art off</span>')


def test_a_plan_preview_names_layout_settings_in_french(site):
    app, client, _ = site
    app.extensions["configs"].mutate(lambda raw: raw.update(app_settings={"photos-scope": {"show_caption": False}}))
    apps.find("photos").store(app.extensions["configs"].root).set_values({"order": "Newest first"})
    french = main(read(client, "/tv/main/plans?plan=photo-frame"))
    has(french, "Photos sur ce téléviseur : Afficher la date de prise de vue",
        "Photos sur tous les téléviseurs : Ordre des photos", "Plus récentes d’abord", "Aléatoire",
        "Lien de l’album partagé")


def test_the_artwork_page_in_french_and_english(site):
    app, client, _ = site
    has(main(read(client, "/gallery")), "<h1>Œuvres</h1>", "0 œuvre", "Les changements s’enregistrent automatiquement.",
        "Vos œuvres", "Ajouter une image", "Aucune œuvre pour l’instant")
    picture = io.BytesIO()
    Image.new("RGB", (160, 90), "navy").save(picture, "PNG")
    art_id = app.extensions["library"].add(picture.getvalue(), title="Blue")
    french = read(client, "/gallery")
    has(main(french), "1 œuvre", "Votre bibliothèque", "Inclure dans l’œuvre du jour", "Cadrage",
        "Montrer l’œuvre entière", "Largeur du passe-partout", ">Aucun</output>",
        "Enregistrer la sélection et le cadrage →", "Fournie par vous", 'alt="Blue"')
    assert injected(french)["messages"]["Off"] == "Aucun"
    assert app.extensions["library"].get(art_id)["rights"] == "User supplied"  # stored text stays English
    english = main(read(client, "/gallery", ENGLISH))
    has(english, "1 artwork · Changes save automatically.", "Your library", "Include in daily artwork",
        "Show the entire artwork", ">Off</output>", "Save selection & framing →".replace("&", "&"), "User supplied")


def test_every_text_of_every_layout_json_is_in_the_catalog():
    from babel.messages.pofile import read_po

    with CATALOG.open("rb") as stream:
        catalog = read_po(stream, locale="fr")
    translated = {(message.context, message.id) for message in catalog if message.id and message.string}

    def texts(node, found):
        if isinstance(node, dict):
            found += [node[key] for key in ("name", "description", "label", "badge", "item_label") if node.get(key)]
            found += [str(value).replace("_", " ")[:1].upper() + str(value).replace("_", " ")[1:]
                      for value in node.get("choices", [])]
            for key, value in node.items():
                if key not in ("legacy_items", "choices"):
                    texts(value, found)
        elif isinstance(node, list):
            for item in node:
                texts(item, found)
        return found

    manifests = sorted((ROOT / "art-frames-layouts" / "layouts").glob("*/layout.json"))
    assert len(manifests) >= 4
    for path in manifests:
        manifest = json.loads(Path(path).read_text())
        missing = [text for text in texts(manifest, []) if (f"layout:{manifest['id']}", text) not in translated]
        assert missing == [], path


def test_an_unknown_layout_stays_in_english(site):
    _, client, sites = site
    write(sites / "apps" / "photos" / "layout.json", {"id": "photos", "name": "My own frame"})
    has(read(client, "/layouts/photos"), "<h1>My own frame</h1>")
