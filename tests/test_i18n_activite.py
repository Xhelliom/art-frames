"""French for the Activity, Health and Server pages: translations/activite (docs/translating.md)."""

import base64
import html
import io
import json
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from art_frames import activity, backup, jobs, web
from art_frames.config import Config
from art_frames.rotation import AppHealth
from art_frames.updates import Updates
from art_frames.web import create_app

PASSWORD = "a-long-test-password-not-a-real-secret"
FRENCH = {"Accept-Language": "fr-CH,fr;q=0.9,en;q=0.8"}
ENGLISH = {"Accept-Language": "en-US,en;q=0.9"}
ZONE = ZoneInfo("Europe/Zurich")


def auth():
    return {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}


@pytest.fixture
def site(tmp_path):
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    app.extensions["jobs"].mode = "manual"
    return app, app.test_client()


def read(client, path, headers=FRENCH):
    response = client.get(path, headers={**auth(), **headers})
    assert response.status_code == 200, response.text
    return html.unescape(response.text)


def token(client):
    client.get("/", headers=auth())
    with client.session_transaction() as session:
        return session["csrf"]


def send(client, path, data=None, headers=FRENCH, accept=None, **options):
    extra = {"Accept": accept} if accept else {}
    return client.post(path, data={"csrf": token(client), **(data or {})},
                       headers={**auth(), **headers, **extra}, **options)


def main(text):
    return re.search(r"<main .*?</main>", text, re.S).group(0)


def has(text, *phrases):
    assert [phrase for phrase in phrases if phrase not in text] == []


# --- Activity ---

def test_the_activity_page_in_french_and_english(site, monkeypatch):
    app, client = site
    send(client, "/refresh")
    monkeypatch.setattr(app.extensions["controller"], "_tick", lambda now, **kwargs: "published")
    for _ in range(3):
        app.extensions["displays"].tick()
    french = main(read(client, "/activity"))
    has(french, "<h1>Activité</h1>", ">Recharger</a>", "Tous les téléviseurs", ">Appliquer</button>",
        'aria-label="Résultat"', ">Problèmes</a>", "(masquées : 3)", "Commandes récentes", ">En attente</span>",
        ">Annuler</button>", 'aria-label="Annuler « Mettre à jour', " depuis ")
    english = main(read(client, "/activity", ENGLISH))
    has(english, "<h1>Activity</h1>", ">Reload</a>", "All TVs", ">Apply</button>", 'aria-label="Outcome"',
        ">Problems</a>", "(3 hidden)", ">Waiting</span>", ">Cancel</button>", 'aria-label="Cancel Update the TV now on',
        " since ")
    french = main(read(client, "/activity?schedule=1"))
    has(french, ">Planning</h2>", "3× depuis ", 'aria-label="Heures"', "Issue du planning", "durée : ")
    english = main(read(client, "/activity?schedule=1", ENGLISH))
    has(english, ">Schedule</h2>", "3× since ", 'aria-label="Times"', "From the schedule", " · took ")


@pytest.mark.parametrize(("state", "french"), [
    ("done", "Terminé"), ("skipped", "Non effectué"), ("failed", "Échec"), ("running", "En cours"),
    ("queued", "En attente"), ("cancelled", "Annulé"),
])
def test_status_words_follow_the_page_language(site, state, french):
    app, _ = site
    english = activity.status(state)[0]
    with app.test_request_context("/", headers=FRENCH):
        assert activity.status(state)[0] == french
    with app.test_request_context("/", headers=ENGLISH):
        assert activity.status(state)[0] == english


def test_activity_times_and_empty_lists_in_french(site):
    app, _ = site
    now = datetime(2026, 11, 1, 0, 30, tzinfo=ZONE)
    record = {"running": [], "queued": [], "recent": []}
    with app.test_request_context("/", headers=FRENCH):
        assert activity.when(datetime(2026, 11, 1, 0, 5, tzinfo=ZONE), now) == "00:05"
        assert activity.when(datetime(2026, 10, 31, 21, 40, tzinfo=ZONE), now) == "hier à 21:40"
        assert activity.when(datetime(2026, 10, 29, 9, 3, tzinfo=ZONE), now) == "29 oct., 09:03"
        assert activity.view(record)["empty"] == "Aucune commande pour l’instant."
        assert activity.view(record, outcome="problems")["empty"] == "Aucun problème."
    assert activity.when(datetime(2026, 10, 29, 9, 3, tzinfo=ZONE), now) == "Oct 29, 9:03 AM"
    assert activity.view(record)["empty"] == "No commands yet."


def test_a_failed_scheduled_pass_is_marked_in_french(site):
    app, _ = site
    entry = {"id": "a", "tv": "main", "tv_name": "Salon", "label": "Scheduled update", "source": "schedule",
             "state": "failed", "message": "x", "time": "09:00"}
    with app.test_request_context("/", headers=FRENCH):
        line = activity.view({"running": [], "queued": [], "recent": [entry]})["yours"][0]
    assert (line["badge"], line["status"], line["label"]) == ("Planifiée", "Échec", "Scheduled update")


def test_cancelling_answers_in_french(site):
    app, client = site
    record = app.extensions["jobs"]
    send(client, "/refresh")
    first = record.snapshot()["queued"][0]["id"]
    response = send(client, f"/activity/{first}/cancel", follow_redirects=True)
    has(html.unescape(response.text), "Annulée.", "Annulée avant son démarrage.")
    again = send(client, f"/activity/{first}/cancel", accept="application/json")
    assert again.status_code == 409
    assert again.json["message"] == "Cette commande a déjà démarré : elle ne peut plus être annulée."
    english = send(client, f"/activity/{first}/cancel", headers=ENGLISH, accept="application/json")
    assert english.json["message"] == "That command already started, so it cannot be cancelled."


def test_job_steps_and_job_errors_translate_when_read(site):
    app, _ = site
    queue = app.extensions["jobs"]

    def broken():
        raise RuntimeError("secret")

    running = jobs.Job("main", "Salon", "x", ("a",), run=broken, state="running")
    with app.test_request_context("/", headers=FRENCH):
        assert running.public()["step"] == "En attente de la fin d’une autre mise à jour du téléviseur"
        running.locked = True
        assert running.public()["step"] == "Communication avec le téléviseur"
        running.staged, running.controller = True, type("Stage", (), {"_stage": "wake"})()
        assert running.public()["step"] == "Allumage du téléviseur"
    assert running.public()["step"] == "Waking the TV"
    queue.submit(jobs.Job("main", "Salon", "x", ("b",), run=broken))
    queue.drain()
    with app.test_request_context("/", headers=FRENCH):
        assert queue.snapshot()["recent"][0]["message"] == "Cette commande n’a pas pu aboutir. Réessayez."
        for number in range(jobs.QUEUE_LIMIT):
            queue.submit(jobs.Job("main", "Salon", "x", (number,)))
        with pytest.raises(jobs.QueueFull) as full:
            queue.submit(jobs.Job("main", "Salon", "x", ("more",)))
        assert str(full.value) == ("Ce téléviseur a déjà 10 commandes en attente. "
                                   "Attendez la fin de l’une d’elles, puis réessayez.")
    assert queue.snapshot()["recent"][0]["message"] == "That command could not be completed. Try again."


def test_the_drawer_gets_its_french_texts(site):
    _, client = site
    page = client.get("/activity", headers={**auth(), **FRENCH}).text
    messages = json.loads(re.search(r'<script type="application/json" id="i18n">(.*?)</script>', page, re.S).group(1))
    for text in ("Cancelled: {label}.", "The command could not be cancelled. Try again.", "since {time}",
                 "took {duration}", "From the schedule", "Times", "Cancel", "Cancel {label} on {tv}", "All TVs",
                 "({count} hidden)", ": {count} running or queued",
                 "Activity could not be updated. Art Frames tries again.",
                 "Activity could not be loaded. Art Frames tries again."):
        assert messages["messages"].get(text), text
    script = client.get("/static/app.js", headers=auth()).text
    drawer = script[script.index("// Activity drawer"):script.index("const open = () =>")]
    for bare in ("'Cancel', 'button", "['', 'All TVs']", "'aria-label', 'Times'", "' · From the schedule'", " hidden)`", "running or queued`"):
        assert bare not in drawer, bare


# --- Health ---

def paired(library, **status):
    library.set_state("tv_status", {"paired": True, "known": True, "awake": True, "playing": False, **status})
    library.set_state("tv_status_at", (datetime.now().astimezone() - timedelta(minutes=4)).isoformat())


def test_the_health_page_in_french_and_english(site):
    app, client = site
    french = main(read(client, "/tv/main/health"))
    has(french, "<h1>Santé</h1>", "Frame 1 va-t-il bien, et que corriger.", ">1 problème</h2>",
        "Frame 1 n’est pas associé", "Associez Frame 1 pour y afficher des images.", "Art Frames fonctionne",
        "1 vérification réussie", ">Afficher</span>", "Comment Frame 1 passe ses journées",
        "Toutes les heures sont celles du fuseau ", 'aria-label="Période"', ">7 jours</a>")
    english = main(read(client, "/tv/main/health", ENGLISH))
    has(english, "<h1>Health</h1>", "Is Frame 1 OK, and what to fix.", ">1 problem</h2>", "Frame 1 is not paired",
        "Pair Frame 1 to show pictures on it.", "Art Frames is running", "1 check OK", ">Show</span>",
        "How Frame 1 spends its day", "All times are in ", 'aria-label="Time range"', ">7 days</a>")


def test_a_healthy_tv_and_its_updates_in_french(site, image_bytes):
    app, client = site
    library = app.extensions["library"]
    paired(library)
    library.add(image_bytes, title="Piece")
    french = main(read(client, "/tv/main/health"))
    has(french, ">Tout va bien</h2>", "Frame 1 a répondu · ", "Associé", "Rien d’envoyé pour l’instant",
        "Art Frames envoie une image quand Frame 1 est allumé en mode Art.")
    library.set_state("scheduler_error", "boom")
    has(main(read(client, "/tv/main/health")), "La dernière mise à jour planifiée a échoué", ">Réessayer</button>")
    library.set_state("scheduler_error", None)
    identity = app.extensions["configs"].load().tv.identity
    library.set_state("last_display", {"device": identity, "at": datetime.now().astimezone().isoformat()})
    has(main(read(client, "/tv/main/health")), "La dernière mise à jour est arrivée sur le téléviseur")
    paired(library, known=False)
    has(main(read(client, "/tv/main/health")), "Le téléviseur n’a pas répondu à la dernière vérification",
        "Art Frames ne l’allume jamais pour vérifier.")
    library.set_state("tv_status_at", None)
    has(main(read(client, "/tv/main/health")), "Art Frames n’a pas encore interrogé Frame 1")


@pytest.mark.parametrize(("stored", "french"), [
    ("Wake confirmed at 07:00", "Le dernier allumage a atteint le mode Art à 07:00"),
    ("Wake not confirmed at 06:45; the TV reached Art Mode at 07:20", "Le dernier allumage a été tardif"),
    ("Wake was attempted; the TV did not confirm Art Mode", "Le dernier allumage n’a pas atteint le mode Art"),
    ("Wake ended in TV mode at 07:00", "Le dernier allumage à 07:00 a fini en mode TV, pas en mode Art"),
    ("Wake skipped because a TV programme was in progress",
     "Dernier allumage annulé : quelqu’un regardait la télévision"),
    ("Wake skipped because the room is dark", "Dernier allumage annulé : la pièce était sombre"),
    ("Wake skipped because the TV has not been paired", "Dernier allumage annulé : le téléviseur n’était pas associé"),
    (None, "Allumage à 06:45, tous les jours. Il n’a pas encore eu lieu."),
])
def test_wake_rows_translate_the_stored_english_result(site, stored, french):
    app, _ = site
    cfg = Config.model_validate({"tv": {"ip": "192.168.1.50", "mac": "AA:BB:CC:DD:EE:FF"},
                                     "wake": {"enabled": True, "at": "06:45"}})
    with app.test_request_context("/", headers=FRENCH):
        assert web.wake_check(stored, cfg)["title"] == french


def test_the_sensor_wake_row_and_a_layout_test_in_french(site):
    app, _ = site
    cfg = Config.model_validate({"tv_name": "Salon"})
    row = {"id": "sensor-wake", "tone": web.PROBLEM, "title": "x"}
    at = datetime(2026, 11, 1, 19, 5, tzinfo=ZONE)
    failed = AppHealth(last_error_at=at, test_at=at, test_error="boom.")
    passed = AppHealth(last_error_at=at, test_at=at)
    with app.test_request_context("/", headers=FRENCH):
        french = web.sensor_wake_row(row, cfg, {"wake_result": "unpaired"})
        assert french["title"] == "Salon ne s’est pas allumé pour quelqu’un"
        assert french["steps"] == ["Associez le téléviseur dans ses réglages."]
        assert web.test_text(failed, at) == "Test échoué à 19:05 : boom."
        assert web.test_text(passed, at) == "Test réussi à 19:05. La prochaine actualisation sur le téléviseur efface ce problème."
    assert web.test_text(failed, at) == "Test failed at 7:05 PM: boom."


def test_layout_rows_in_french(tmp_path, monkeypatch):
    sites = tmp_path / "sites"
    location = {"key": "location", "label": "Location", "type": "secret"}
    for path, manifest in (("installed", {"id": "morning", "name": "Morning"}),
                           ("apps/news", {"id": "news", "name": "News", "settings": [location]}),
                           ("apps/photos", {"id": "photos", "name": "Photos"})):
        (sites / path).mkdir(parents=True)
        (sites / path / "layout.json").write_text(json.dumps(manifest))
    monkeypatch.setenv("DAYFRAME_LAYOUT_MANIFEST", str(sites / "installed" / "layout.json"))
    monkeypatch.setenv("DAYFRAME_DEFAULT_SITE_SOCKET", "website.sock")
    monkeypatch.setenv("DAYFRAME_SITES_DIR", str(sites))
    monkeypatch.setenv("DAYFRAME_APPS", "news=news-scope photos=photos-scope")
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    blocks = [{"app": name, "start": start, "end": end} for name, start, end in
              (("morning", "07:00", "09:00"), ("news", "09:00", "11:00"), ("photos", "11:00", "13:00"))]
    app.extensions["configs"].mutate(lambda raw: raw.update(app_schedule={"week": {"default": {"blocks": blocks, "wake": None}}}))
    library, client = app.extensions["library"], app.test_client()
    paired(library)
    french = main(read(client, "/tv/main/health"))
    has(french, "News doit être configuré", "pour que News puisse afficher des images.",
        "Morning et Photos n’ont pas encore été actualisés sur ce téléviseur")
    identity = app.extensions["configs"].load().tv.identity
    record = web.rotation.Rotation(library, identity)
    now = datetime.now(ZONE)
    record.record_success("morning", now)
    record.record_failure("photos", "boom", now, 15)
    french = main(read(client, "/tv/main/health"))
    has(french, "Photos n’a pas pu s’actualiser", "Actualisation réussie : Morning")
    english = main(read(client, "/tv/main/health", ENGLISH))
    has(english, "News needs setup", "so News can show pictures.", "Photos could not refresh", "Morning refresh OK")


# --- Server ---

def test_the_server_page_in_french_and_english(site):
    _, client = site
    french = main(read(client, "/server"))
    has(french, "<h1>Serveur</h1>", "Comment joindre Art Frames, votre mot de passe, les mises à jour et les sauvegardes.",
        "Ouvrir sur un autre appareil", ">Mot de passe</h2>", ">Se déconnecter</button>",
        ">Se déconnecter partout</button>", ">Mises à jour</h2>", "Chercher les mises à jour une fois par jour",
        ">Exporter les réglages</h2>", ">Télécharger la sauvegarde</button>", ">Importer les réglages</h2>",
        "Fichier de sauvegarde", ">Importer la sauvegarde</button>")
    english = main(read(client, "/server", ENGLISH))
    has(english, "<h1>Server</h1>", "How you reach Art Frames, your password, updates and backups.",
        "Open on another device", ">Password</h2>", ">Sign out</button>", ">Sign out everywhere</button>",
        ">Updates</h2>", "Check for updates once a day", ">Export settings</h2>", ">Download backup</button>",
        ">Import settings</h2>", "Backup file", ">Import backup</button>")


@pytest.mark.parametrize(("latest", "french", "english"), [
    (None, "Il n’existe pas encore de version publiée d’Art Frames. Vous avez la plus récente.",
     "There is no Art Frames release yet. You have the newest version."),
    ("v999.0.0", "Art Frames 999.0.0 est disponible.", "Art Frames 999.0.0 is out."),
    ("v0.0.1", "Vous avez la version la plus récente.", "You have the newest version."),
])
def test_checking_for_updates_answers_in_french(site, latest, french, english):
    app, client = site
    updates = app.extensions["updates"]
    updates.forced = None
    updates.fetch = lambda: {"tag": latest, "url": "https://example.invalid"} if latest else None
    updates.set_enabled(True)
    for headers, phrase in ((FRENCH, french), (ENGLISH, english)):
        response = send(client, "/server/updates/check", headers=headers, follow_redirects=True)
        assert phrase in html.unescape(response.text)


def test_the_update_switch_errors_translate(site, tmp_path):
    app, client = site
    forced = Updates(tmp_path, default_on=True, forced=True)
    with app.test_request_context("/", headers=FRENCH), pytest.raises(ValueError) as error:
        forced.set_enabled(False)
    assert str(error.value) == "ART_FRAMES_UPDATE_CHECK règle cet interrupteur. Modifiez-la."
    app.extensions["updates"].forced = False
    response = send(client, "/server/updates/check")
    assert "Activez d’abord la recherche de mises à jour." in html.unescape(response.text)


def test_import_answers_in_french(site):
    app, client = site

    def upload(data):
        response = send(client, "/server/import", {"backup": (io.BytesIO(data), "b.zip")}, follow_redirects=True)
        return html.unescape(response.text)

    assert "Choisissez d’abord un fichier de sauvegarde." in html.unescape(send(client, "/server/import").text)
    assert "Ce fichier n’est pas une sauvegarde d’Art Frames." in upload(b"nope")
    configs = app.extensions["displays"].configs
    good = backup.export(configs.root, configs)
    has(upload(good), "Réglages restaurés.", "Vos anciens réglages sont conservés dans le dossier de données.")
    tokens = configs.root / "tokens"
    tokens.mkdir(exist_ok=True)
    (tokens / "tv.txt").write_text("t")
    assert "1 association de téléviseur restaurée." in upload(backup.export(configs.root, configs, private=True))
    with pytest.raises(backup.BackupError, match="This file is not an Art Frames backup"):
        backup.read(b"nope")
