"""French for the Sensor page and the Health charts: translations/capteur (docs/translating.md)."""

import base64
import html
import re
import time
from datetime import UTC, datetime

import pytest

from art_frames import analytics, room_presets, sensor_control, sensor_web, sensors
from art_frames.config import Sensor
from art_frames.television import DemoTelevision
from art_frames.web import create_app, duration

PASSWORD = "a-long-test-password-not-a-real-secret"
FRENCH = {"Accept-Language": "fr-CH,fr;q=0.9,en;q=0.8"}
ENGLISH = {"Accept-Language": "en-US,en;q=0.9"}
ENTITIES = (sensors.Entity("binary_sensor", "presence", "Presence", "occupancy"),
            sensors.Entity("sensor", "ambient_light", "Ambient Light", "illuminance", "lx"))
NOW = 1_800_000_000.0


def auth():
    return {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}


@pytest.fixture
def site(tmp_path):
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    app.extensions["jobs"].mode = "manual"
    app.extensions["sensors"].link_factory = lambda tv_id, settings: sensors.Link(settings, clients=[])
    return app, app.test_client()


def read(client, path, headers=FRENCH):
    response = client.get(path, headers={**auth(), **headers})
    assert response.status_code == 200, response.text
    return html.unescape(response.text)


def send(client, path, data=None, headers=FRENCH):
    client.get("/", headers=auth())
    with client.session_transaction() as session:
        token = session["csrf"]
    response = client.post(path, data={"csrf": token, **(data or {})}, headers={**auth(), **headers},
                           follow_redirects=True)
    return html.unescape(response.text)


def main(text):
    return re.search(r"<main .*?</main>", text, re.S).group(0)


def has(text, *phrases):
    assert [phrase for phrase in phrases if phrase not in text] == []


def connected(app, lux=3.1, presence=True, **settings):
    """A saved sensor with one presence and one light reading, and a demo TV in Art Mode at brightness 6."""
    app.extensions["configs"].mutate(lambda raw: raw["sensor"].update(host="192.168.1.148", **settings))
    screen = app.extensions["displays"].get("main")
    screen.controller.tv_factory = lambda cfg: DemoTelevision({"brightness": 6})
    hub = app.extensions["sensors"]
    hub.reconcile()
    link = hub.link("main")
    link.readings.start("api", {"project_name": "Akamatis.SmartHomeDevice"}, ENTITIES)
    link.readings.update("sensor", "ambient_light", lux)
    link.readings.update("binary_sensor", "presence", presence)
    screen.library.set_state("art_display", {"device": app.extensions["configs"].load().tv.identity,
                                             "brightness": 6, "min": 0, "max": 10,
                                             "checked_at": datetime.now(UTC).isoformat()})
    return screen, link


def test_the_page_without_a_sensor_in_french_and_english(site):
    _, client = site
    french = main(read(client, "/tv/main/sensor"))
    has(french, "<h1>Capteur</h1>", "Un capteur de présence et de lumière près de Frame 1.", "Chercher des capteurs",
        "Les capteurs ESPHome de votre réseau", "Saisir plutôt l’adresse", ">Adresse<input", "Clé de chiffrement",
        ">Connecter</button>")
    english = main(read(client, "/tv/main/sensor", ENGLISH))
    has(english, "<h1>Sensor</h1>", "A presence and light sensor next to Frame 1.", "Find sensors",
        "ESPHome sensors on your network", "Enter the address instead", ">Address<input", "Encryption key",
        ">Connect</button>")


def test_the_page_of_a_connected_sensor_in_french_and_english(site):
    app, client = site
    connected(app, enabled=True)
    french = main(read(client, "/tv/main/sensor"))
    has(french, "Contrôle par capteur", "Lumière de la pièce 3,1 lux", "Quelqu’un est là", ">Présence</dt>",
        "Capteur connecté", "Salon", "Chambre", "Salle de cinéma sombre", "Ce que cela fait",
        "Quand la pièce est vide ou sombre", "Baisser la luminosité quand la pièce est vide", ">Jamais</option>",
        "2 crans plus lumineux", "Tel quel", "Points de luminosité", "Maintenant : 3,1 lux → ",
        "L’anneau montre la situation actuelle : 3,1 lux → ", ">Retirer le capteur<", "Adresse et clé",
        "API native", "Automatique", ">Réglages avancés</h2>")
    assert "Room light" not in french.replace("Ambient Light", "")
    english = main(read(client, "/tv/main/sensor", ENGLISH))
    has(english, "Sensor control", "Room light 3.1 lux now", "Someone here", "Sensor connected", "Living room",
        "What it does", "When the room is empty or dark", ">Never</option>", "2 steps brighter", "As set",
        "Brightness points", "Now: 3.1 lux → ", "The ring shows now: 3.1 lux → ", ">Remove sensor<",
        "Native API", "Automatic")


def test_the_sensor_card_on_tv_settings_and_the_now_page(site):
    app, client = site
    has(main(read(client, "/tv/main/settings")), "Configurer un capteur",
        "Un capteur de présence et de lumière peut régler la luminosité")
    has(main(read(client, "/tv/main/settings", ENGLISH)), "Set up a sensor")
    connected(app, enabled=True)
    has(main(read(client, "/tv/main/settings")), "Contrôle par capteur", "Capteur connecté")
    response = client.get("/tv/main/sensor/live.json", headers={**auth(), **FRENCH})
    assert response.json["check"]["title"] == "Capteur connecté"
    assert response.json["presence"].startswith("Quelqu’un est là")
    assert response.json["light"] == "3,1 lux" and response.json["transport"] == "API native"
    english = client.get("/tv/main/sensor/live.json", headers={**auth(), **ENGLISH}).json
    assert (english["check"]["title"], english["light"]) == ("Sensor connected", "3.1 lux")


@pytest.mark.parametrize(("state", "status", "french", "english"), [
    ({}, {}, "Attente d’une réponse du téléviseur", "Waiting for the TV to answer"),
    ({"tv_off": True, "off_at": NOW - 120, "dark": True}, {"paired": True, "known": True},
     "Téléviseur éteint : pièce sombre", "TV off: room dark"),
    ({"blanked": True}, {"paired": True, "known": True, "awake": True},
     "Écran noir : pièce vide", "Screen blank: room empty"),
    ({"paused_until": NOW + 600}, {"paired": True, "known": True, "awake": True},
     "Capteur en pause jusqu’à ", "Sensor paused until "),
])
def test_the_control_words_follow_the_page_language(site, state, status, french, english):
    app, _ = site
    cfg = app.extensions["configs"].load()
    cfg = cfg.model_copy(update={"sensor": Sensor(host="192.168.1.148", enabled=True)})
    for headers, words in ((FRENCH, french), (ENGLISH, english)):
        with app.test_request_context("/", headers=headers):
            assert sensor_web.control_word(state, cfg, status, NOW).startswith(words)


def test_sentences_about_the_room_in_french(site):
    app, _ = site
    screen, _ = connected(app, enabled=True)
    cfg = app.extensions["configs"].load()
    screen.library.set_state(sensor_control.CONTROL, {"blanked": True, "sent": 2, "sent_at": NOW - 120})
    screen.library.set_state(sensor_control.SAMSUNG, {"want": "off", "result": "busy"})
    status = {"paired": True, "known": True, "awake": True}
    with app.test_request_context("/", headers=FRENCH):
        assert sensor_web.presence_text(False, NOW - 720, NOW) == "Pièce vide depuis 12 min"
        assert sensor_web.presence_text(None, None, NOW) == "Aucune mesure"
        assert sensor_web.control_text(screen.library.state(sensor_control.CONTROL), NOW) == (
            "Écran noir car la pièce est vide, il y a 2 minutes.")
        said = sensor_web.now_status(screen, cfg, status, False, NOW)
        assert said["sentence"] == "Écran noir : pièce vide"
        assert said["overlay"]["text"] == "Pièce vide. L’image revient quand quelqu’un entre."
        samsung = sensor_web.samsung_text(screen.library, "Salon")
        assert samsung.startswith("Art Frames désactive") and samsung.endswith("Art Frames réessaie dans un instant.")
        assert sensor_web.what_it_does(Sensor(away_after=0, blank_after=15, off_after=None, dark_below=0.5))[1] == (
            "Quand la pièce est vide, la luminosité baisse aussitôt et l’écran devient noir après 15 min.")
    with app.test_request_context("/", headers=ENGLISH):
        assert sensor_web.presence_text(False, NOW - 720, NOW) == "Room empty for 12 min"
        assert sensor_web.now_status(screen, cfg, status, False, NOW)["sentence"] == "Screen blank: room empty"


def test_the_health_rows_of_the_sensor_in_french(site):
    app, _ = site
    screen, link = connected(app, enabled=True)
    cfg = app.extensions["configs"].load()
    screen.library.set_state(sensor_control.CONTROL, {"wake_failures": 1, "wake_result": "network"})
    link.readings.lost("key-wrong")
    with app.test_request_context("/", headers=FRENCH):
        row = sensor_control.health_check(link, cfg.sensor, time.time())
        assert row["title"] == "La clé de chiffrement ne correspond pas"
        assert row["detail"].endswith("Art Frames maintient la luminosité tant que la clé ne fonctionne pas.")
        wake = sensor_control.wake_check(screen.library, cfg, NOW)
        assert wake["title"] == "Frame 1 ne s’est pas allumé pour quelqu’un"
        assert wake["detail"].startswith("Art Frames n’a pas pu envoyer le signal d’allumage")
        hub = type("Stopped", (), {"alive": False})()
        assert sensor_control.hub_check(hub, True)["title"] == "Le contrôle par capteur s’est arrêté"
    assert sensor_control.health_check(link, cfg.sensor, time.time())["title"] == "Encryption key does not match"


def test_the_sensor_page_answers_in_french(site):
    app, client = site
    has(send(client, "/tv/main/sensor/connect", {"host": ""}), "Saisissez l’adresse du capteur.")
    has(send(client, "/tv/main/sensor/connect", {"host": "8.8.8.8"}),
        "Utilisez l’adresse IP privée du capteur ou son nom en .local.")
    has(send(client, "/tv/main/sensor/connect", {"host": "192.168.1.148"}), "Connexion en cours.")
    version = sensor_web.version(app.extensions["configs"].load().sensor)
    has(send(client, "/tv/main/sensor/room", {"room": "living", "offset": "0", "enable": "on",
                                              "sensor_version": version}),
        "Le contrôle par capteur est activé. Le téléviseur suit le réglage « Salon » d’ici une minute.")
    has(send(client, "/tv/main/sensor/switch", {"enabled": "off", "sensor_version": "old"}),
        "Les réglages du capteur ont changé après l’ouverture de la page.")
    has(send(client, "/tv/main/sensor/resume"), "Le contrôle par capteur reprend.")
    has(send(client, "/tv/main/sensor/remove"), "Capteur retiré.")


def test_a_preset_change_line_in_french(site):
    app, _ = site
    sensor = Sensor(**{key: value for key, value in room_presets.settings(room_presets.BY_KEY["living"], 0, 10).items()
                       if key != "points"})
    with app.test_request_context("/", headers=FRENCH):
        line = room_presets.changes(sensor, room_presets.BY_KEY["theater"], 0, 10, lambda value: duration(value * 60))
        assert line.startswith("Cela modifie : 4 points de luminosité, ") and " et heures 08:00–23:00." in line
        assert str(room_presets.BY_KEY["theater"].line) == (
            "Jamais très lumineux. Écran noir après 5 min, extinction après 30 min.")
    assert room_presets.changes(sensor, room_presets.BY_KEY["theater"], 0, 10, str).startswith(
        "This changes 4 brightness points, ")


def seed(root):
    """Ten days of samples, state changes and events."""
    now = time.time()
    start = now - 10 * 86400

    def write(db):
        db.execute("INSERT OR REPLACE INTO meta VALUES ('started', ?)", (repr(now - 3 * 86400),))
        db.executemany("INSERT INTO transitions VALUES (?, ?)",
                       [(start + hour * 3600, "awake" if hour % 24 < 12 else "standby") for hour in range(0, 240, 12)])
        db.executemany(f"INSERT INTO samples ({', '.join(analytics.SAMPLE_FIELDS)}) VALUES (?, 1, 120, 'on', 1, 0, ?, ?, 0, NULL)",
                       [(start + index * 900, 5 + index % 7, (index // 50) % 2) for index in range(950)])
        db.executemany("INSERT INTO events VALUES (?, ?, ?, ?)", [
            (now - 3 * 86400, "wake", "confirmed", None), (now - 2 * 86400, "wake", "late", None),
            (now - 86400, "delivery", "published", 8500), (now - 600, "failure", "render", None)])
    analytics.store(root).write(write)


def test_the_charts_in_french_and_english(site):
    app, client = site
    seed(app.extensions["configs"].root)
    french = main(read(client, "/tv/main/health"))
    has(french, "Temps passé dans chaque état, jour par jour", ">Mode Art</p>", "Éteint (veille profonde)",
        "Afficher sous forme de tableau", "<th>Jour</th>", "Quand le téléviseur est en mode Art", "<th>Lun</th>",
        "<td>23 h</td>", "Aucune donnée", ">Luminosité</h2>", "Changements du capteur de lumière", "Activé entre ",
        ">Fiabilité</h2>", "1 sur 2 (50 %)", "1 a atteint le mode Art plus tard", "8,5 s",
        "Impossible de transformer le site web en image.", "Art Frames a commencé la collecte le ")
    assert not re.search(r"\b(AM|PM)\b|\b(Mon|Tue|Wed|Thu|Sat|Sun)\b", french)
    english = main(read(client, "/tv/main/health", ENGLISH))
    has(english, "Time by state each day", "Off (deep standby)", "Show as a table", "<th>Mon</th>", "<td>11 PM</td>",
        "Turned on between ", "1 of 2 (50%)", "1 reached Art Mode later", "8.5 s",
        "The website could not be turned into an image.")


def test_suggested_fixes_in_french(site):
    app, _ = site
    day = 86400
    midnight = NOW - NOW % day
    transitions, readings = [], []
    for ago in range(7, 0, -1):
        start = midnight - ago * day
        transitions += [(start + 7 * 3600, "awake"), (start + 22 * 3600, "standby"), (start + 22 * 3600 + 1200, "deep")]
        readings += [(start + 8 * 3600 + index * 900, 6, None) for index in range(4)]
    with app.test_request_context("/", headers=FRENCH):
        found = {item.id: item for item in analytics.diagnose(transitions, readings, [], NOW, UTC)}
    deep, light = found["deep-standby"], found["brightness-sensor"]
    assert deep.title == "Le téléviseur quitte le réseau en veille"
    assert "nuits" in deep.evidence and "environ 20 minutes" in deep.evidence
    assert deep.steps[0].startswith("Allumage par appareil mobile : activé.")
    assert light.title == "Le capteur de luminosité semble désactivé"
    assert "échantillons en mode Art sur " in light.evidence
    english = {item.id: item for item in analytics.diagnose(transitions, readings, [], NOW, UTC)}
    assert english["brightness-sensor"].title == "The brightness sensor looks off"
    assert english["deep-standby"].title == "The TV leaves the network in standby"
