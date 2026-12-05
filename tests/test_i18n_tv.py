"""French for Home and the pages of one TV: translations/tv (docs/translating.md)."""

import html
import json
import re
from datetime import datetime

import pytest
from test_app_schedule import (
    rest,
    three_apps,  # noqa: F401  (a fixture)
)
from test_health_page import identity, paired
from test_i18n import ENGLISH, FRENCH
from test_now_page import sent
from test_web import PASSWORD, auth, csrf

from art_frames import controller as controller_module
from art_frames import picture_looks, tv_discovery
from art_frames.television import DisplayError, Readback, WakeError
from art_frames.web import create_app

IP, MAC = "192.168.1.50", "AA:BB:CC:DD:EE:FF"


def make(tmp_path, **options):
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True, **options)
    return app, app.test_client()


@pytest.fixture
def site(three_apps, tmp_path):  # noqa: F811
    app, client = make(tmp_path)
    app.extensions["configs"].mutate(lambda raw: raw.update(app_schedule=rest("morning")))
    app.extensions["configs"].mutate(lambda raw: raw["tv"].update(ip=IP, mac=MAC))
    return app, app.extensions["library"], client


def read(client, path, headers=FRENCH, status=200):
    response = client.get(path, headers={**auth(), **headers})
    assert response.status_code == status, response.text
    return html.unescape(response.text)


def send(client, path, data=None, headers=FRENCH, **options):
    return client.post(path, data={"csrf": csrf(client), **(data or {})}, headers={**auth(), **headers}, **options)


def follow(client, path, data=None, headers=FRENCH):
    response = send(client, path, data, headers, follow_redirects=True)
    return html.unescape(response.text)


def has(text, *phrases):
    assert [phrase for phrase in phrases if phrase not in text] == []


def main(text):
    """The page's own part, without the sidebar and the activity drawer."""
    return re.search(r"<main .*?</main>", text, re.S).group(0)


def reading(app, **values):
    app.extensions["library"].set_state("art_display", {
        "device": identity(app), "checked_at": datetime.now().astimezone().isoformat(), "brightness": 4, "min": 1,
        "max": 10, "sensor": "off", "motion_timer": "15", "motion_sensitivity": 2, "color_temperature": 0,
        "night_mode": "off", "items": [{"item": "brightness", "value": "4", "min": "1", "max": "10"}],
        "about": {"firmware": "unknown"}, **values})


def test_home_in_french_and_english(site):
    app, library, client = site
    french = main(read(client, "/"))
    has(french, "<h1>Accueil</h1>", "Ce que chaque téléviseur affiche en ce moment.", "Ajouter un téléviseur",
        "Configurez votre premier téléviseur", "Trouver Frame 1 sur votre réseau", "Associer Frame 1",
        "Choisir votre fuseau horaire", ">Commencer</a>", "Facultatif :", "Allumer Frame 1 à heure fixe",
        ">Masquer cette liste</button>", "Rien d’affiché pour l’instant", "<dt>En ce moment</dt>",
        "Rien d’envoyé pour l’instant", "Pas encore vérifié", "Associer Frame 1</a>", ">Planning<")
    english = main(read(client, "/", ENGLISH))
    has(english, "<h1>Home</h1>", "What each TV shows now.", "Set up your first TV", "Find Frame 1 on your network",
        "Pair Frame 1", "Set your timezone", ">Start</a>", "Optional:", "Turn Frame 1 on at a set time",
        ">Hide this list</button>", "Nothing shown yet", "<dt>Now</dt>", "Nothing sent yet", "Not checked yet")
    has(follow(client, "/home/checklist/dismiss"), "La liste d’installation est masquée.")


def test_the_checklist_timezone_answers_in_french(site):
    app, library, client = site
    has(follow(client, "/home/checklist/timezone", {"timezone": "Europe/Zurich"}),
        "Fuseau horaire réglé sur Europe/Zurich.")
    has(follow(client, "/home/checklist/timezone", {"timezone": "Mars/Base"}),
        "Art Frames ne connaît pas ce fuseau horaire.")


def test_the_now_page_in_french_and_english(site):
    app, library, client = site
    paired(library)
    sent(app)
    french = main(read(client, "/tv/main"))
    has(french, "vérifié il y a 4 minutes", "Plus d’actions", "Vérifier</button>", "Aperçu d’abord…",
        'alt="La dernière image qu’Art Frames a envoyée à Frame 1"', "Sur le téléviseur", ">Pourquoi</p>",
        ">Santé</p>", "Heure d’allumage", "Un aperçu n’est pas encore sur le téléviseur.", "Créer un aperçu",
        "Aucun aperçu pour l’instant", "Afficher sur Frame 1", 'data-preview-label-text="Aperçu de {app}"',
        "Planning : ", "Pas encore confirmé par le téléviseur.", "Envoyé il y a 10 minutes")
    english = main(read(client, "/tv/main", ENGLISH))
    has(english, "checked 4 minutes ago", "More actions", 'alt="The last picture Art Frames sent to Frame 1"',
        "On the TV", ">Why</p>", "Turn-on time", "Make a preview", "No preview yet", "Show on Frame 1",
        'data-preview-label-text="Preview of {app}"', "Schedule: ", "Not confirmed by the TV yet.",
        "Sent 10 minutes ago")


def test_the_picture_page_in_french_and_english(site):
    app, library, client = site
    french = main(read(client, "/tv/main/picture"))
    has(french, "<h1>Réglages d’affichage</h1>", "L’apparence de Frame 1 en mode Art.", "Aucun réglage lu pour l’instant",
        "Lire depuis le téléviseur", ">Ambiance</h2>", "Galerie chaleureuse", "Neutre", "Pièce lumineuse",
        "Laisser le téléviseur décider", "Couleur chaude, luminosité douce, avec passe-partout.",
        ">Passe-partout</h2>", "Aucun passe-partout sur ce téléviseur", ">Luminosité</h2>",
        "Autres réglages d’image", "Détails du téléviseur", "Alimentation de l’écran", "Écran noir doux",
        "Test de l’image en veille", "<strong>Attention :</strong>")
    english = main(read(client, "/tv/main/picture", ENGLISH))
    has(english, "<h1>Display settings</h1>", "How Frame 1 looks in Art Mode.", "No settings read yet", "Read from TV",
        "Warm gallery", "Warm color, soft brightness, with mats.", "No mats on this TV",
        "<strong>Warning:</strong> These buttons turn the TV's screen off and on.")
    reading(app)
    library.set_state("standby_test", {"device": identity(app), "answered": True, "uploaded": False,
                                       "selected": None, "stayed": None, "seconds": 3,
                                       "checked_at": datetime.now().astimezone().isoformat()})
    french = main(read(client, "/tv/main/picture"))
    has(french, "En ce moment : <strong>Personnalisé</strong>.", "plage de 1 à 10", "Niveau (de 1 à 10)",
        "Capteur de lumière du téléviseur", "Mise en veille", "15 minutes", "Sensibilité au mouvement",
        "Température de couleur", "Mode nuit", "Lecture seule", "Tous les réglages du mode Art",
        "<dt>Modèle</dt>", "Non communiqué", "ouvrez Réglages → Assistance", "<dd>Oui</dd>", "<dd>Échec</dd>",
        "<dd>Non essayé</dd>", "3 secondes")
    english = main(read(client, "/tv/main/picture", ENGLISH))
    has(english, "Now: <strong>Custom</strong>. The TV's settings match no look.", "range 1–10", "Level (1 to 10)",
        "Sleep After", "15 minutes", "Night Mode", "<dd>Yes</dd>", "<dd>Failed</dd>", "3 seconds")


def test_tv_settings_in_french_and_english(site):
    app, library, client = site
    library.set_state("ip_recovery", {"device": app.extensions["configs"].load().tv.identity, "result": "proposed",
                                      "proposal": "192.168.1.60", "at": datetime.now().timestamp()})
    french = main(read(client, "/tv/main/settings"))
    has(french, "<h1>Réglages du téléviseur</h1>", "Le nom de Frame 1, son association",
        ">Association</h2>", "<dt>État</dt>", "Configuration guidée", "Le planning et l’heure d’allumage",
        "Adresse : 192.168.1.50 · MAC renseignée", "Trouver les téléviseurs sur votre réseau",
        "Adresse de diffusion du réveil", "Récupération de l’adresse", "Dernière recherche d’adresse",
        "à l’adresse 192.168.1.60", "Utiliser cette adresse", "Garder l’adresse enregistrée",
        "Chercher les téléviseurs", "Chercher sur un autre réseau")
    english = main(read(client, "/tv/main/settings", ENGLISH))
    has(english, "<h1>TV settings</h1>", "The name of Frame 1, its pairing and how Art Frames reaches it.",
        "Address: 192.168.1.50 · MAC set", "Art Frames found a TV that reports this TV's MAC address at 192.168.1.60.",
        "Find TVs", "Search a different network")
    has(follow(client, "/settings/tv-address", {"action": "keep"}), "L’adresse enregistrée est conservée.",
        "Vous avez gardé l’adresse enregistrée.")
    has(follow(client, "/settings/tv-address", {"ip": "192.168.1.99"}), "Cette adresse n’est plus proposée.")


def test_add_tv_and_its_refusals_in_french(tmp_path):
    _, client = make(tmp_path)
    french = main(read(client, "/tvs/new"))
    has(french, "<h1>Ajouter un téléviseur</h1>", "<label>Nom du téléviseur<input", 'placeholder="Salon"',
        "Saisir l’adresse vous-même", "Adresse IP locale du téléviseur", "Laissez vos téléviseurs allumés.",
        ">Ajouter un téléviseur</button>")
    has(main(read(client, "/tvs/new", ENGLISH)), "<label>TV name<input", 'placeholder="Living room"',
        ">Add TV</button>")
    refusals = [({"name": ""}, "Donnez un nom à ce téléviseur."),
                ({"name": "x" * 61}, "Donnez au téléviseur un nom de 1 à 60 caractères."),
                ({"name": "frame 1"}, "Un autre téléviseur s’appelle déjà frame 1."),
                ({"name": "Bureau"}, "Ajoutez l’adresse du téléviseur.")]
    for data, phrase in refusals:
        has(html.unescape(send(client, "/tvs/new", data).text), phrase)
    has(follow(client, "/tvs/new", {"name": "Bureau", "tv_ip": "192.168.1.61"}), "Bureau ajouté.")


def test_tv_search_refusals_in_french_and_english(tmp_path):
    _, client = make(tmp_path)
    assert send(client, "/tvs/discover", {"network": "x"}).json["error"].startswith(
        "Saisissez un réseau IPv4 privé")
    assert send(client, "/tvs/discover", {"network": "8.8.8.0/24"}, ENGLISH).json["error"] == (
        "Search a private IPv4 network with at most 256 addresses (/24 or smaller).")
    with pytest.raises(ValueError, match="Enter a private IPv4 network"):
        tv_discovery.search_network("x")
    _, demo = make(tmp_path / "demo", demo=True)
    assert "démo" in send(demo, "/tvs/discover", {"network": "x"}).json["error"]


def test_find_art_in_french_and_english(tmp_path):
    _, client = make(tmp_path)
    french = main(read(client, "/discover"))
    has(french, "Cherchez dans les collections de musées du domaine public.", "Vos œuvres", "Trouver des œuvres",
        'placeholder="Monet, des nymphéas, un lieu aimé…"', ">Rechercher</button>", "Chercher seulement les noms",
        "Chercher par artiste ou par titre", ">paysage</a>", "q=landscape")
    has(main(read(client, "/discover", ENGLISH)), "Search public-domain museum collections.",
        ">landscape</a>", "Search by artist or title")


def run_queued(app):
    app.extensions["jobs"].drain()
    return app.extensions["jobs"].snapshot()["recent"]


def outcome(app, client, path, data, headers=FRENCH):
    """Queue a command, run it outside any request, and read its result on the page it returns to."""
    app.extensions["jobs"].mode = "manual"
    response = send(client, path, data, headers)
    assert response.status_code == 302
    queued = html.unescape(client.get(response.headers["Location"], headers={**auth(), **headers}).text)
    app.extensions["jobs"].drain()
    return queued, read(client, response.headers["Location"].split("#")[0], headers)


def test_a_command_result_is_stored_in_english_and_shown_in_the_page_language(site, monkeypatch):
    app, library, client = site
    paired(library)
    controller = app.extensions["controller"]
    monkeypatch.setattr(controller, "set_brightness", lambda value: Readback(value, value, 3, True, {}))
    queued, done = outcome(app, client, "/screen/display/brightness", {"brightness": "5"})
    has(queued, "En attente : Régler la luminosité sur 5")
    has(done, "C’est fait. Luminosité : 5.")
    job = app.extensions["jobs"].history[0]
    assert str(job.message) == "Done. Brightness is now 5." and str(job.label) == "Set brightness to 5"
    entry = client.get("/activity.json", headers={**auth(), **ENGLISH}).json
    assert "Done. Brightness is now 5." in json.dumps(entry)
    entry = client.get("/activity.json", headers={**auth(), **FRENCH}).get_data(as_text=True)
    assert "Luminosité" in json.dumps(json.loads(entry), ensure_ascii=False)


@pytest.mark.parametrize(("error", "french", "english"), [
    (DisplayError("not-art-mode"), "Non effectué : le téléviseur n’est pas allumé en mode Art.",
     "Not done: the TV is not on in Art Mode. Art Frames did not wake it or change anything."),
    (OSError("private"), "Le téléviseur n’a pas répondu.", "The TV did not answer."),
])
def test_an_art_mode_refusal_in_french(site, monkeypatch, error, french, english):
    app, library, client = site

    def fail():
        raise error
    monkeypatch.setattr(app.extensions["controller"], "display_settings", fail)
    _, done = outcome(app, client, "/screen/display/refresh", {})
    has(done, french)
    assert str(app.extensions["jobs"].history[0].message).startswith(english)


def test_a_look_and_a_screen_test_answer_in_french(site, monkeypatch):
    app, library, client = site
    controller = app.extensions["controller"]
    monkeypatch.setattr(controller, "set_light_sensor", lambda on: Readback("off", "off", "on", True, {}))
    monkeypatch.setattr(controller, "set_brightness", lambda value: Readback(value, value, 3, True, {}))
    monkeypatch.setattr(controller, "set_option", lambda name, value: Readback(value, value, 0, True, {}))
    _, done = outcome(app, client, "/tv/main/picture/look", {"look": "warm"})
    has(done, "Ambiance Galerie chaleureuse appliquée.", "capteur de lumière désactivé", "température de couleur -2")
    assert str(app.extensions["jobs"].history[0].message).startswith(
        "Applied Warm gallery. Read back from the TV: light sensor off, brightness ")
    monkeypatch.setattr(controller, "check_screen", lambda: {"answers": True, "power": "standby", "art_mode": "off"})
    _, done = outcome(app, client, "/screen/display/check-screen", {})
    has(done, "Le téléviseur répond sur le réseau. Alimentation : En veille. Mode Art : Désactivé.")
    monkeypatch.setattr(controller, "standby_load", lambda: {"seconds": 4, "answered": False, "uploaded": False,
                                                            "selected": None, "stayed": True, "power_after": None})
    _, done = outcome(app, client, "/screen/display/standby-load", {})
    has(done, "Test terminé en 4 secondes. Le canal Art n’a pas répondu")


def test_a_send_and_a_wake_failure_answer_in_french(site, monkeypatch):
    app, library, client = site
    paired(library)
    controller = app.extensions["controller"]
    monkeypatch.setattr(controller, "tick", lambda **options: "published")
    _, done = outcome(app, client, "/refresh", {})
    has(done, "Le téléviseur a confirmé que cette image est sélectionnée.")

    def fail():
        raise WakeError("missing-mac")
    monkeypatch.setattr(controller, "wake_screen", fail)
    _, done = outcome(app, client, "/wake", {})
    has(done, "Ajoutez l’adresse MAC de ce téléviseur")
    has(follow(client, "/screen/show-app", {"app": "nope"}), "Choisissez une vue installée.")
    has(follow(client, "/screen/resume"), "Le planning décide de nouveau ce que Frame 1 affiche.")


def test_scheduled_results_stay_english_until_a_page_draws_them(tmp_path):
    app, _ = make(tmp_path)
    controller, describe = app.extensions["controller"], app.extensions["jobs"].describe
    controller.library.set_state("wake_result", "Wake confirmed at 07:00")
    woke = describe("wake", "woke", controller, False)[0]
    controller._reported = ("render", "x")
    failed = describe("update", "failed", controller, True)[0]
    assert str(woke) == "Wake confirmed at 07:00."
    assert str(failed) == "The picture could not be made; Art Frames will retry."
    with app.test_request_context("/", headers=FRENCH):
        assert str(woke) == "Réveil confirmé à 07:00."
        assert str(failed).startswith("L’image n’a pas pu être préparée")


@pytest.mark.parametrize(("stored", "french"), [
    ("Wake skipped because the room is dark", "Réveil ignoré car la pièce est sombre"),
    ("Wake skipped because a TV programme was in progress", "Réveil ignoré car une émission était en cours"),
    ("Wake skipped because the TV has not been paired", "Réveil ignoré car le téléviseur n’est pas associé"),
    ("Wake confirmed at 07:00 after a switch from TV mode",
     "Réveil confirmé à 07:00 après un passage depuis le mode TV"),
    ("Wake ended in TV mode at 07:00: the TV came on in TV mode and did not switch to Art Mode",
     "Réveil terminé en mode TV à 07:00"),
    ("Wake not confirmed at 07:00; the TV reached Art Mode at 07:04",
     "Réveil non confirmé à 07:00 ; le téléviseur est passé en mode Art à 07:04"),
    ("Wake was attempted; the TV did not confirm Art Mode", "Réveil tenté ; le téléviseur n’a pas confirmé"),
    ("Something else", "Something else"),
])
def test_wake_results_translate_when_drawn(tmp_path, stored, french):
    app, _ = make(tmp_path)
    shown = controller_module.shown_wake(stored)
    assert str(shown) == stored
    with app.test_request_context("/", headers=FRENCH):
        assert str(shown).startswith(french)


def test_the_looks_speak_the_page_language(tmp_path):
    app, _ = make(tmp_path)
    warm = picture_looks.BY_KEY["warm"]
    assert str(picture_looks.shown("light_sensor", False)) == "light sensor off"
    with app.test_request_context("/", headers=FRENCH):
        assert str(warm.name) == "Galerie chaleureuse"
        assert str(picture_looks.shown("brightness", 4)) == "luminosité 4"


def test_the_script_gets_the_french_of_the_tv_search_and_the_preview(tmp_path):
    _, client = make(tmp_path)
    page = client.get("/tvs/new", headers={**auth(), **FRENCH}).text
    found = json.loads(re.search(r'<script type="application/json" id="i18n">(.*?)</script>', page, re.S).group(1))
    for english in ("Preparing your preview…", "Preview updated.", "Latest preview",
                    "Looking for TVs… This can take about 25 seconds.", "Choose your TV below. Its reported name "
                    "may be outdated.", "Selected {name}.", "Save, then select Pair TV."):
        assert found["messages"].get(english), english
