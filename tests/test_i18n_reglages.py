"""French for Household settings, the layout pages and Artwork: translations/reglages (docs/translating.md)."""

import base64
import html
import io
import json
import re
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from PIL import Image

from art_frames import apps, timezones
from art_frames.rotation import Rotation
from art_frames.web import create_app

# The helpers live here: this file imports no other test module.
ROOT = Path(__file__).resolve().parents[1]
FRENCH = {"Accept-Language": "fr-CH,fr;q=0.9,en;q=0.8"}
ENGLISH = {"Accept-Language": "en-US,en;q=0.9"}
PASSWORD = "a-long-test-password-not-a-real-secret"
CATALOG = ROOT / "art_frames" / "translations" / "reglages" / "fr" / "LC_MESSAGES" / "messages.po"


def auth():
    return {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}


def csrf(client):
    client.get("/", headers=auth())
    with client.session_transaction() as session:
        return session["csrf"]


def read(client, path, headers=FRENCH):
    response = client.get(path, headers={**auth(), **headers})
    assert response.status_code == 200, response.text
    return html.unescape(response.text)


def send(client, path, data=None, headers=FRENCH, **options):
    return client.post(path, data={"csrf": csrf(client), **(data or {})}, headers={**auth(), **headers}, **options)


def follow(client, path, data=None, headers=FRENCH):
    return html.unescape(send(client, path, data, headers, follow_redirects=True).text)


def has(text, *phrases):
    assert [phrase for phrase in phrases if phrase not in text] == []


def main(text):
    """The page's own part, without the sidebar and the activity drawer."""
    return re.search(r"<main .*?</main>", text, re.S).group(0)


def injected(text):
    """The JSON catalog the page gives app.js."""
    return json.loads(re.search(r'<script type="application/json" id="i18n">(.*?)</script>', text, re.S).group(1))


def identity(app):
    return app.extensions["configs"].load().tv.identity


def paired(library):
    library.set_state("tv_status", {"paired": True, "known": True, "awake": True, "playing": False})
    library.set_state("tv_status_at", (datetime.now().astimezone() - timedelta(minutes=4)).isoformat())


def blocks(*spans):
    return {"week": {"default": {"blocks": [{"app": app, "start": start, "end": end} for app, start, end in spans]}}}


def write(path, manifest):
    path.write_text(json.dumps(manifest))


@pytest.fixture
def site(tmp_path, monkeypatch):
    """The real layout.json files of art-frames-layouts, as Morning (first), News and Photos."""
    sites = tmp_path / "sites"
    real = ROOT / "art-frames-layouts" / "layouts"
    for app_id, folder in (("morning", sites / "installed"), ("news", sites / "apps" / "news"),
                           ("photos", sites / "apps" / "photos")):
        folder.mkdir(parents=True)
        shutil.copyfile(real / app_id / "layout.json", folder / "layout.json")
    monkeypatch.setenv("DAYFRAME_LAYOUT_MANIFEST", str(sites / "installed" / "layout.json"))
    monkeypatch.setenv("DAYFRAME_DEFAULT_SITE_SOCKET", "website.sock")
    monkeypatch.setenv("DAYFRAME_SITES_DIR", str(sites))
    monkeypatch.setenv("DAYFRAME_APPS", "news=news-scope photos=photos-scope")
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    app.extensions["configs"].mutate(lambda raw: raw.update(app_schedule=blocks(("morning", "00:00", "24:00"))))
    app.extensions["configs"].mutate(lambda raw: raw["tv"].update(ip="192.168.1.50", mac="AA:BB:CC:DD:EE:FF"))
    return app, app.test_client(), sites


def fingerprint(app, app_id):
    chosen = apps.find(app_id)
    held = chosen.store(app.extensions["configs"].root)
    return held.fingerprint(held.manifest())


def test_household_settings_in_french_and_english(site):
    app, client, _ = site
    french = main(read(client, "/household"))
    has(french, "<h1>Réglages du foyer</h1>", "Les réglages communs à tous les téléviseurs.",
        ">Fuseau horaire</h2>", ">Mise à jour des vues</h2>", "Souvent", "Calme", "Toutes les 15 min.",
        ">Rythme et filtres des œuvres</h2>",
        "À quelle fréquence l’œuvre change sur vos téléviseurs", "Désactivé : un cadre uni.",
        "Musées et banques d’images affichés dans Trouver des œuvres</h2>",
        "Seules les sources cochées apparaissent dans la recherche.",
        "Réglages avancés", "Données de la page, en JSON", "Sélecteur « prêt »",
        'label="Heure de l’Est (EST/EDT), New York, UTC', 'label="Heure du Japon (JST), Tokyo, UTC+9"')
    english = main(read(client, "/household", ENGLISH))
    has(english, "<h1>Household settings</h1>", "Settings that every TV shares.", ">Artwork rhythm and filters</h2>",
        "How often the artwork on your TVs changes",
        "Museums and image banks shown in Find art</h2>",
        "Only the checked ones appear in the Find art search list.",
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
        app_schedule=blocks(("news", "00:00", "24:00")), app_settings={"news-scope": {"show_art": False}}))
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
    has(main(read(client, "/gallery")), "<h1>Œuvres</h1>", "0 œuvre", "Vos œuvres", "Ajouter une image",
        "Aucune œuvre pour l’instant")
    picture = io.BytesIO()
    Image.new("RGB", (160, 90), "navy").save(picture, "PNG")
    art_id = app.extensions["library"].add(picture.getvalue(), title="Blue")
    has(main(read(client, "/gallery")), "1 œuvre", "Vos œuvres", "Ajouter des images", "<h2>Blue</h2>")
    french = read(client, f"/artwork/{art_id}")
    has(main(french), "Les changements s’enregistrent automatiquement.", "Tourne sur la télé", "Cadrage",
        "Montrer l’œuvre entière", "Largeur du passe-partout", ">Aucun</output>",
        "Enregistrer la sélection et le cadrage →", "Fournie par vous", 'alt="Blue"')
    assert injected(french)["messages"]["Off"] == "Aucun"
    assert app.extensions["library"].get(art_id)["rights"] == "User supplied"  # stored text stays English
    has(main(read(client, "/gallery", ENGLISH)), "1 artwork", "Your artwork", "Add images")
    english = main(read(client, f"/artwork/{art_id}", ENGLISH))
    has(english, "Changes save automatically.", "Plays on the TV", "Show the entire artwork", ">Off</output>",
        "Save selection & framing →", "User supplied")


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


def picture(size=(160, 90), kind="PNG", mode="RGB"):
    data = io.BytesIO()
    Image.new(mode, size).save(data, kind)
    return data.getvalue()


@pytest.mark.filterwarnings("ignore::PIL.Image.DecompressionBombWarning")
def test_the_artwork_errors_follow_the_language(site):
    app, _, _ = site
    library = app.extensions["library"]
    art_id = library.add(picture(), title="Blue")
    framing = {"selected": True, "fit": "contain", "x": 0.5, "y": 0.5}
    cases = [
        (lambda: library.add(picture(), title=" "),
         "Give the artwork a title up to 300 characters", "Donnez à l’œuvre un titre de 300 caractères au plus"),
        (lambda: library.add(picture(kind="GIF"), title="Gif"),
         "Upload a JPEG, PNG, or WebP image", "Envoyez une image JPEG, PNG ou WebP"),
        (lambda: library.add(picture((7000, 6000), mode="1"), title="Huge"),
         "Image exceeds the 40 megapixel limit", "L’image dépasse la limite de 40 mégapixels"),
        (lambda: library.get("missing"), "Artwork was not found", "Œuvre introuvable"),
        (lambda: library.update(art_id, **{**framing, "fit": "stretch"}),
         "Invalid fitting options", "Options de cadrage non valables"),
        (lambda: library.update(art_id, **framing, mat_width=0.5),
         "Choose a mat from 0–10% and a six-digit hex color",
         "Choisissez un passe-partout de 0 à 10 % et une couleur hexadécimale à six chiffres"),
    ]
    for act, english, french in cases:
        for headers, expected in ((FRENCH, french), (ENGLISH, english)):
            with app.test_request_context("/", headers=headers), pytest.raises(ValueError) as caught:
                act()
            assert str(caught.value) == expected
        with pytest.raises(ValueError) as caught:  # background work stays English
            act()
        assert str(caught.value) == english


def test_the_artwork_routes_answer_in_french_and_english(site):
    app, client, _ = site
    art_id = app.extensions["library"].add(picture(), title="Blue")
    for headers, refused, unsaved in (
        (FRENCH, None, "Vos changements n’ont pas pu être enregistrés. Réessayez."),
        (ENGLISH, "That action could not be completed. Check the image, source, or TV settings and try again.",
         "Your changes could not be saved. Try again."),
    ):
        text = follow(client, "/upload", {"title": "No file"}, headers)
        if refused:
            assert refused in text
        else:
            assert "That action could not be completed" not in text
        response = send(client, f"/artwork/{art_id}", {"fit": "stretch"},
                        {**headers, "Accept": "application/json"})
        assert response.status_code == 400 and response.get_json() == {"status": "failed", "message": unsaved}


def test_choose_an_image_is_in_the_catalog(site):
    from flask_babel import gettext

    app, _, _ = site
    with app.test_request_context("/", headers=FRENCH):
        assert gettext("Choose an image") == "Choisissez une image"
