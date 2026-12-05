"""French for the pages before sign-in and the common frame: translations/commun (docs/translating.md)."""

import base64
import html
import io
import json
import re

import pytest
from flask import get_flashed_messages

from art_frames.config import StaleForm
from art_frames.web import create_app, save_card

PASSWORD = "a-long-test-password-not-a-real-secret"
NEW_PASSWORD = "correct horse battery staple"
FRENCH = {"Accept-Language": "fr-CH,fr;q=0.9,en;q=0.8"}
ENGLISH = {"Accept-Language": "en-US,en;q=0.9"}
BASIC = {"Authorization": "Basic " + base64.b64encode(f"art-frames:{PASSWORD}".encode()).decode()}


def make(tmp_path, password=PASSWORD):
    app = create_app(tmp_path / "data", password=password, testing=True)
    return app, app.test_client()


def read(response):
    return html.unescape(response.text)


def post(client, path, data, headers=FRENCH):
    """A sign-in or setup form, with the form token a browser gets from the page."""
    with client.session_transaction() as saved:
        token = saved.setdefault("form_token", "test-form-token")
    return client.post(path, data={"form_token": token, **data}, headers=headers)


def signed_in(client, path, headers=FRENCH):
    return client.get(path, headers={**BASIC, **headers})


def has(text, *phrases):
    assert [phrase for phrase in phrases if phrase not in text] == []


def test_the_sign_in_page_in_french_and_english(tmp_path):
    _, client = make(tmp_path)
    french = read(client.get("/sign-in", headers=FRENCH))
    has(french, '<html lang="fr">', "<title>Connexion · Art Frames</title>", "<h1>Connexion à Art Frames</h1>",
        "<label>Mot de passe<input", ">Se connecter</button>", "Mot de passe oublié ?",
        "Cet appareil reste connecté 30 jours après chaque visite.", "<code>.secrets/web_password</code>")
    english = read(client.get("/sign-in", headers=ENGLISH))
    has(english, '<html lang="en">', "<title>Sign in · Art Frames</title>", "<h1>Sign in to Art Frames</h1>",
        "<label>Password<input", ">Sign in</button>", "Forgot the password?",
        "It is in your Art Frames password file on the server, for example <code>.secrets/web_password</code>.")
    has(read(client.get("/sign-in?done=out", headers=FRENCH)), "Vous êtes déconnecté sur cet appareil.")
    has(read(client.get("/sign-in?done=everywhere", headers=FRENCH)), "Vous êtes déconnecté sur tous les appareils.")


def test_sign_in_refusals_in_french(tmp_path):
    _, client = make(tmp_path)
    response = client.post("/sign-in", data={"password": "x"}, headers=FRENCH)  # no cookie at all
    has(read(response), "Autorisez les cookies pour cette adresse, puis connectez-vous.")
    client.get("/sign-in")
    response = client.post("/sign-in", data={"password": "x"}, headers=FRENCH)  # no form token
    has(read(response), "Rouvrez Art Frames, puis connectez-vous.")
    for _ in range(5):
        response = post(client, "/sign-in", {"password": "wrong"})
    has(read(response), "Ce mot de passe n’est pas le bon. Réessayez.")
    response = post(client, "/sign-in", {"password": "wrong"})
    assert response.status_code == 429
    assert re.search(r"Trop de tentatives\. Attendez \d+ secondes, puis réessayez\.", read(response))
    basic = {"Authorization": "Basic " + base64.b64encode(b"art-frames:wrong").decode()}
    response = client.get("/household", headers={**basic, **FRENCH})
    assert response.status_code == 429 and "Trop de tentatives de connexion." in response.text


def test_a_damaged_password_file_and_a_refused_host_in_french(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    (root / "auth.json").write_text("not json")
    app, client = make(tmp_path, password=None)
    response = client.get("/", headers=FRENCH)
    assert response.status_code == 503
    has(read(response), "Art Frames ne peut pas lire son mot de passe enregistré",
        "ART_FRAMES_RESET_PASSWORD=1")
    data = client.get("/activity.json", headers=FRENCH)
    assert data.json["message"].startswith("Art Frames ne peut pas lire")
    response = client.get("/", headers={**FRENCH, "Host": "evil.example"})
    assert response.status_code == 400 and "ne répond pas à cette adresse" in read(response)
    response = client.get("/", headers={**ENGLISH, "Host": "evil.example"})
    assert "Art Frames does not answer to this address." in read(response)


def test_first_run_setup_in_french(tmp_path):
    app, client = make(tmp_path, password=None)
    page = read(client.get("/setup", headers=FRENCH))
    has(page, '<html lang="fr">', "<h1>Bienvenue dans Art Frames</h1>", "<label>Code d’installation<input",
        "<label>Nouveau mot de passe<input", "<label>Saisissez-le à nouveau<input", "Au moins 12 caractères.",
        ">Créer le mot de passe</button>", "Où est le journal ?",
        "<code>docker compose logs art-frames</code>", "<code>art-frames-art-frames-1</code>",
        "<code>setup-code</code>")
    english = read(client.get("/setup", headers=ENGLISH))
    has(english, "Docker Compose: run <code>docker compose logs art-frames</code> in the Art Frames folder.",
        "The container is named <code>art-frames-art-frames-1</code>.", "At least 12 characters.")
    code = app.extensions["auth"].code
    has(read(post(client, "/setup", {"code": "AAAAA-AAAAA"})), "Ce code d’installation n’est pas le bon.")
    has(read(client.get(f"/setup?code={code}", headers=FRENCH)), "Code d’installation accepté.")
    response = post(client, "/setup", {"code": code, "password": "short", "repeat": "short"})
    has(read(response), "Utilisez au moins 12 caractères.")
    response = post(client, "/setup", {"code": code, "password": NEW_PASSWORD, "repeat": NEW_PASSWORD + "x"})
    has(read(response), "Les deux mots de passe sont différents.")
    response = post(client, "/setup", {"code": code, "password": NEW_PASSWORD, "repeat": NEW_PASSWORD})
    assert response.status_code == 302
    has(read(client.get(response.headers["Location"], headers=FRENCH)),
        "Votre mot de passe est enregistré. Cet appareil reste connecté 30 jours après chaque visite.")


def test_an_expired_setup_code_in_french_while_the_log_stays_english(tmp_path, capsys):
    app, client = make(tmp_path, password=None)
    app.extensions["auth"].code_made -= 7200
    has(read(post(client, "/setup", {"code": "x"})), "Ce code d’installation a expiré.")
    assert "New Art Frames setup code:" in capsys.readouterr().out


def test_error_pages_in_french_and_english(tmp_path):
    _, client = make(tmp_path)
    missing = signed_in(client, "/nowhere")
    assert missing.status_code == 404
    has(read(missing), "<h1>Page introuvable</h1>", "Elle a peut-être été déplacée ou supprimée.",
        ">Aller à l’accueil</a>")
    has(read(signed_in(client, "/tv/ghost")), "<h1>Téléviseur introuvable</h1>", "Il a peut-être été supprimé.")
    stale = client.post("/wake", headers={**BASIC, **FRENCH})
    has(read(stale), "<h1>Cette page est restée ouverte trop longtemps</h1>", "Rechargez-la et réessayez.",
        ">Recharger</a>")
    with client.session_transaction() as saved:
        token = saved["csrf"]
    big = client.post("/upload", headers={**BASIC, **FRENCH},
                      data={"csrf": token, "image": (io.BytesIO(b"x" * 25_000_001), "big.jpg")})
    assert big.status_code == 413
    has(read(big), "<h1>Cela n’a pas fonctionné</h1>", "Envoyez une image de moins de 25 Mo.", ">Retour</a>")
    bad = signed_in(client, "/discover?page=x")
    assert bad.status_code == 400
    has(read(bad), "Vérifiez l’adresse et réessayez.")
    has(read(signed_in(client, "/nowhere", ENGLISH)), "<h1>We can't find that page</h1>",
        "It may have moved, or it was removed.", ">Go to Home</a>")


def test_the_common_frame_in_french_and_english(tmp_path):
    _, client = make(tmp_path)
    french = read(signed_in(client, "/household"))
    sidebar = re.search(r"<aside class=\"sidebar\".*?</aside>", french, re.S).group(0)
    words = [word.strip() for word in re.findall(r">([^<>]+)<", sidebar)]
    for word in ("Fermer le menu", "Accueil", "Changer de téléviseur", "Téléviseurs", "Ajouter un téléviseur",
                 "En ce moment", "Planning", "Réglages d’affichage", "Capteur", "Santé", "Réglages du téléviseur", "Foyer",
                 "Vues", "Réglages du foyer", "Serveur", "Non associé"):
        assert word in words
    has(french, 'aria-label="Navigation principale"', "Aller au contenu", "Ouvrir le menu",
        'aria-label="Fil d’Ariane"', ">Activité</h2>", "Tous les téléviseurs", ">Problèmes</button>",
        "Inclure les envois du planning", "Commandes récentes", "Aucune commande pour l’instant.",
        "Ouvrir la page Activité")
    english = read(signed_in(client, "/household", ENGLISH))
    has(english, "Skip to content", "Open menu", ">Home</span>", ">Household settings</span>",
        "Include scheduled sends", "Not paired", "Close menu")


def test_tv_setup_in_french(tmp_path):
    _, client = make(tmp_path)
    page = read(signed_in(client, "/tv/main/setup"))
    has(page, "Configurer ", "Trois étapes. Laissez le téléviseur allumé pendant la configuration.",
        ">Trouver le téléviseur</h2>", "Associer", "Choisir ce qu’il affiche", "<label>Nom<input",
        "Saisir l’adresse vous-même", "<label>Adresse IP<input", ">Suivant</button>")
    with client.session_transaction() as saved:
        token = saved["csrf"]

    def save(**data):
        return read(client.post("/tv/main/setup", headers={**BASIC, **FRENCH}, data={"csrf": token, **data}))
    has(save(tv_name=""), "Donnez un nom à ce téléviseur.")
    has(save(tv_name="Salon"), "Choisissez votre téléviseur ou saisissez son adresse vous-même.")
    save(tv_name="Salon", tv_ip="192.0.2.10", tv_mac="AA:BB:CC:DD:EE:FF")
    has(read(signed_in(client, "/tv/main/setup")), "Associer Salon",
        "Choisissez Associer. Puis choisissez Autoriser sur le téléviseur dans les 30 secondes.",
        "<dt>Adresse</dt>", "Changer l’adresse")


UI = """{% from '_ui.html' import settings_card, advanced_section, advanced_row, timezone_field, day_toggle,
        show_now, hold_banner, health_line, fold_card, preset_group with context %}
{% call(part) settings_card('x', 'T', '', '/x') %}{% endcall %}
{% call advanced_section() %}{% endcall %}
{% call advanced_row('r', changed=2) %}{% endcall %}
{{ timezone_field('timezone', 'UTC') }}
{{ day_toggle('days', []) }}
{{ show_now({'tv': 'main', 'next': 'n', 'setup': {'a': 'k'}, 'apps': [{'id': 'a', 'name': 'A'}]}, preview='/p') }}
{{ hold_banner({'app': 'News', 'until': 'X'}, 'main') }}
{{ health_line({'id': 'a', 'title': 'T'}, 3, tv='main') }}{{ health_line(none, 0, tv='main') }}
{% call fold_card('f', 'F') %}{% endcall %}
{% call preset_group('p', 'P', [], 'custom') %}{% endcall %}"""


@pytest.mark.parametrize(("headers", "phrases"), [
    (FRENCH, (">Non enregistré</span>", ">Enregistrer</button>", ">Réglages avancés</h2>",
              "Des outils pour les installations particulières.", "2 modifiés", ">Fuseau horaire",
              'placeholder="Rechercher : EST, Tokyo, UTC+1"', "<legend>Jours</legend>", "Afficher maintenant",
              "Pendant combien de temps ?",
              "Affiche une vue tout de suite, puis le planning reprend la main.", ">1 heure<",
              "Jusqu’à ce que je reprenne", "Choisissez une vue",
              "À configurer d’abord", "Aperçu d’abord…", "News reste affiché X.", "Le planning attend.",
              "Reprendre le planning", "+2 autres", "Tout va bien", ">Modifier</span>", "Personnalisé…",
              "Choisissez chaque valeur vous-même.")),
    (ENGLISH, (">Unsaved</span>", ">Save</button>", ">Advanced</h2>", "2 changed", ">Timezone", "<legend>On</legend>",
               "Show now", "For how long?",
               "Show a layout right away, then the schedule takes over again.", "For 1 hour", "Until I resume", "Holding News X.", "The schedule waits.", "+2 more", "All good",
               ">Edit</span>", "Custom…", "Choose each value yourself.")),
])
def test_the_shared_pieces_speak_the_page_language(tmp_path, headers, phrases):
    app, _ = make(tmp_path)
    with app.test_request_context("/", headers=headers):
        page = app.jinja_env.from_string(UI).render(panel_notes=lambda place: [], csrf="c")  # no page context
        has(html.unescape(page), *phrases)


def test_a_saved_card_answers_in_french(tmp_path):
    app, _ = make(tmp_path)

    def fail(error):
        def store(change):
            raise error
        return store

    def save(error):
        return save_card(fail(error), lambda edit, code: (edit["error"], code), "x", {}, None, endpoint="household")
    with app.test_request_context("/", headers=FRENCH):
        assert save(OSError("no")) == ("Les réglages n’ont pas pu être enregistrés. Réessayez.", 400)
        save(StaleForm("x"))
        save_card(lambda change: None, None, "y", {}, None, endpoint="household")
        stale, done = get_flashed_messages()
        assert stale.startswith("Ce planning a changé depuis l’ouverture de la page.") and type(stale) is str
        assert done == "Enregistré."


def test_the_script_gets_the_french_of_the_autosave_and_the_unsaved_prompt(tmp_path):
    _, client = make(tmp_path)
    page = signed_in(client, "/household").text
    found = json.loads(re.search(r'<script type="application/json" id="i18n">(.*?)</script>', page, re.S).group(1))
    for english in ("Saving…", "Saved.", "Couldn’t save your changes. Please retry.", "Retry saving →",
                    "Keep editing", "Discard changes",
                    'You have unsaved changes in "{name}". Leave them unsaved?'):
        assert found["messages"].get(english), english
