"""French for the Schedule and Plans pages: translations/planning (docs/translating.md)."""

import html
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from test_app_schedule import three_apps  # noqa: F401  (a fixture)
from test_i18n import ENGLISH, FRENCH, injected
from test_i18n_tv import follow, has, main, read, send
from test_schedule_page import band, block, marines, moments, plan, site, version  # noqa: F401  (site is a fixture)

from art_frames import apps, starters, web
from art_frames.rotation import Hold, Rotation

BLOCKS = [block("news", "07:00", "10:00"), block("photos", "09:00", "12:00")]


def change(client, path, data=None, headers=FRENCH):
    return follow(client, path, {"schedule_version": version(client), **(data or {})}, headers)


def test_the_schedule_page_in_french_and_english(site):  # noqa: F811
    _, configs, client = site
    plan(configs, BLOCKS, wake="06:30")
    french = main(read(client, "/tv/main/schedule"))
    has(french, "<h1>Planning</h1>", "Ce que Frame 1 affiche, et quand. Les heures sont celles du fuseau ",
        'aria-label="Jours"', 'aria-label="Frise : tous les jours"',
        "Œuvres en continu", "À heures fixes", "Une vue ou une playlist remplace les œuvres en continu.",
        "Allumer la télé", "Partir d’un modèle", ">Modifier</a>", "elles alternent à intervalle de 5 min.",
        "Modifier le bloc News", "07:00 à 10:00, tous les jours.", "<legend>Œuvres</legend>", "<legend>Vues</legend>",
        "<legend>Horaires</legend>", "<label>De<input",
        "<label>À<input", "Choisissez 00:00 pour minuit.", ">Annuler</a>", "Retirer ce bloc ?", ">Retirer</summary>",
        "Ajouter un moment", "Tous les jours", "En alternance", "Intervalle de changement",
        "Art Frames allume Frame 1 en mode Art à cette heure, tous les jours.", "Ce qu’il faut au téléviseur",
        "Retirer l’heure d’allumage ?")
    page = read(client, "/tv/main/schedule")
    assert band(page) == "En continu : Ma sélection"
    assert moments(page) == [("07:00–10:00", "News"), ("09:00–12:00", "Photos")]
    has(main(page), "En alternance avec Photos", "En alternance avec News")
    english = main(read(client, "/tv/main/schedule", ENGLISH))
    has(english, "<h1>Schedule</h1>", "What Frame 1 shows, and when. Times are in ", 'aria-label="Timeline of every day"',
        "Continuous artwork", "At set times", "Turn on the TV", "Start from a template", "Edit News block",
        "7:00 to 10:00 AM, every day.", "Pick 12:00 AM for midnight.", "Remove this block?",
        "Add a moment", "From", "Every day", "Art Frames turns Frame 1 on in Art Mode at this time, every day.",
        "Takes turns with Photos")


def test_a_days_tab_and_its_editors_in_french(site):  # noqa: F811
    _, configs, client = site
    plan(configs, BLOCKS)
    french = main(read(client, "/tv/main/schedule?day=sat"))
    has(french, "Samedi utilise le planning de tous les jours.", "Personnaliser le samedi…",
        "Chaque jour choisi reçoit son propre planning.", ">Personnaliser</button>", 'aria-label="Frise : samedi"')
    plan(configs, BLOCKS, days={"sat": {"blocks": [], "wake": None}})
    french = main(read(client, "/tv/main/schedule?day=sat"))
    has(french, "Samedi a son propre planning.", "Copier vers d’autres jours…",
        "Utiliser le planning de tous les jours", "Supprimer le planning propre au samedi ?",
        "Copier le planning du samedi", "Copier vers", ">Copier</button>", 'title="A son propre planning"',
        "Partir d’un modèle")
    french = main(read(client, "/tv/main/schedule?day=every"))
    has(french, "Utilisé : Lun, Mar, Mer, Jeu, Ven, Dim. Sam a son propre planning.")
    english = main(read(client, "/tv/main/schedule?day=sat", ENGLISH))
    has(english, "Saturday has its own plan.", "Remove Saturday's own plan? Saturday will use every day's plan.",
        "Copy Saturday's plan", "Start from a template")


def test_the_schedule_answers_in_french(site):  # noqa: F811
    _, configs, client = site
    plan(configs, [block("news", "07:00", "10:00")])
    has(change(client, "/tv/main/schedule/every/blocks", {"app": "photos", "start": "18:00", "end": "21:00"}),
        "Photos ajouté, 18:00 à 21:00.")
    has(change(client, "/tv/main/schedule/every/blocks/1", {"start": "17:15", "end": "22:45"}),
        "Enregistré : 17:15 à 22:45.")
    has(change(client, "/tv/main/schedule/every/blocks/1/delete"), "Bloc retiré.")
    has(change(client, "/tv/main/schedule/every/wake", {"at": "06:30"}), "Frame 1 s’allume à 06:30.")
    has(change(client, "/tv/main/schedule/every/wake/delete"), "Heure d’allumage retirée.")
    has(change(client, "/tv/main/schedule/sat/blocks", {"app": "photos", "start": "18:00", "end": "21:00"}),
        "Samedi utilise le planning de tous les jours. Personnalisez-le d’abord.")
    has(change(client, "/tv/main/schedule/sat/customize"), "Samedi a son propre planning désormais.")
    has(change(client, "/tv/main/schedule/sat/copy", {"days": ["1", "4"]}),
        "Planning du samedi copié vers mardi et vendredi. Modifiez chaque jour séparément.")
    has(change(client, "/tv/main/schedule/sat/reset"), "Samedi utilise de nouveau le planning de tous les jours.")
    has(change(client, "/tv/main/schedule/mon/customize", {"days_shown": "1", "days": ["5", "6"]}),
        "Sam et Dim ont leur propre planning désormais.")


def test_the_schedule_refusals_in_french(site):  # noqa: F811
    _, configs, client = site
    plan(configs, [block("news", "07:00", "10:00")])
    drawn = version(client)
    cases = [("every/blocks", {"app": "photos", "start": "", "end": "09:00"}, "Choisissez une heure de début."),
             ("every/blocks", {"app": "photos", "start": "08:00", "end": ""}, "Choisissez une heure de fin."),
             ("every/blocks", {"app": "photos", "start": "10:00", "end": "09:00"},
              "Choisissez une heure de fin après l’heure de début."),
             ("every/wake", {"at": "x"}, "Choisissez une heure d’allumage."),
             ("sat/customize", {"days_shown": "1"}, "Choisissez au moins un jour."),
             ("turns", {"swap": "5"}, "Alternance : choisissez un intervalle de 30 secondes à 1 heure.")]
    for path, data, phrase in cases:
        response = send(client, f"/tv/main/schedule/{path}", {"schedule_version": drawn, **data})
        has(html.unescape(response.text), phrase)
    plan(configs, days={"sat": {"blocks": [], "wake": None}})
    response = send(client, "/tv/main/schedule/sat/copy", {"schedule_version": version(client)})
    has(html.unescape(response.text), "Choisissez au moins un autre jour.")
    plan(configs, [block("news", f"{hour:02d}:00", f"{hour:02d}:30") for hour in range(24)])
    response = send(client, "/tv/main/schedule/every/blocks",
                    {"app": "photos", "start": "01:00", "end": "02:00", "schedule_version": version(client)})
    has(html.unescape(response.text), "Ce jour compte 24 blocs. Utilisez-en 24 au maximum. Retirez d’abord un bloc.")


def test_the_plans_pages_in_french_and_english(site):  # noqa: F811
    _, configs, client = site
    plan(configs, [block("news", "07:00", "10:00")])
    french = main(read(client, "/tv/main/plans"))
    has(french, "<h1>Choisir un modèle</h1>", "partez d’un modèle tout prêt pour tous les jours.",
        "L’art toute la journée", "Les œuvres en continu, sans aucune vue.", "<span>0 h</span><span>12 h</span>",
        "<strong>Personnalisé</strong>", "Composez la journée vous-même sur la frise.", "S’allume")
    english = main(read(client, "/tv/main/plans", ENGLISH))
    has(english, "<h1>Choose a template</h1>", "Start Frame 1 from a ready-made template for every day. You can change it after.",
        "Art all day", "<span>12 AM</span><span>12 PM</span><span>12 AM</span>", "Turns on")
    configs.mutate(lambda raw: raw["tv"].update(mac=""))
    french = main(read(client, "/tv/main/plans?plan=weekdays"))
    has(french, "<h1>Les matins de semaine seulement</h1>", "Ce qui change", '<th scope="col">Réglage</th>',
        '<th scope="col">En ce moment</th>', '<th scope="col">Après</th>', "Tous les jours", "News 07:00 à 10:00",
        "Morning 06:00 à 09:00", "Pour allumer à 06:30",
        ">Appliquer le modèle</button>", "Retour aux modèles")
    english = main(read(client, "/tv/main/plans?plan=weekdays", ENGLISH))
    has(english, "What changes", "News 7:00 to 10:00 AM", "To turn on at 6:30 AM")
    has(main(read(client, "/tv/main/plans?plan=art")), "Les œuvres toute la journée")
    has(main(read(client, "/tv/main/plans?plan=art", ENGLISH)), "Artwork all day")


def test_applying_and_undoing_a_plan_keeps_english_stored(site):  # noqa: F811
    app, configs, client = site
    plan(configs, [block("news", "07:00", "10:00")])
    french = change(client, "/tv/main/plans", {"plan": "art", "day": "every"})
    has(french, "Modèle « L’art toute la journée » appliqué.", "Frame 1 utilise « L’art toute la journée ».",
        "Changer de modèle", ">Annuler</button>")
    assert app.extensions["library"].state("starter_undo")["plan"] == starters.find("art").name == "Art all day"
    has(read(client, "/tv/main/schedule", ENGLISH), "Frame 1 uses “Art all day”.")
    has(follow(client, "/tv/main/plans/undo"), "Modèle « L’art toute la journée » annulé.")


def test_the_script_gets_the_french_of_the_timeline(site):  # noqa: F811
    _, _, client = site
    messages = injected(read(client, "/tv/main/schedule"))["messages"]
    assert messages["All day"] == "Toute la journée"
    unsaved = re.search(r"data-unsaved hidden>([^<]+)<", read(client, "/household"))
    assert unsaved.group(1) == "Non enregistré"


def now_paragraph(page):
    """The Schedule page's now header, as plain words: its label, what shows, then until when."""
    found = re.search(r'<div class="schedule-now">(.*?)</div>', page, re.S).group(1)
    return " | ".join(html.unescape(part) for part in re.findall(r"<p[^>]*>(?:<strong>)?([^<]*)", found))


def banner_words(page):
    """The Schedule page's hold banner, as plain words. It replaces the now line."""
    assert 'class="schedule-now"' not in page
    return html.unescape(re.search(r'<span class="banner-text">(.*?)</span>', page, re.S).group(1))


def freeze(monkeypatch, configs):
    """The web pages read Monday 12:00 in Zurich."""
    noon = datetime(2026, 12, 7, 12, 0, tzinfo=ZoneInfo("Europe/Zurich"))

    class Noon(datetime):
        @classmethod
        def now(cls, tz=None):
            return noon.astimezone(tz) if tz else noon.replace(tzinfo=None)

    monkeypatch.setattr(web, "datetime", Noon)
    configs.mutate(lambda raw: raw.update(timezone="Europe/Zurich"))
    return noon


def test_the_now_line_names_the_artwork_blocks_playlist(site, monkeypatch):  # noqa: F811
    app, configs, client = site
    noon = freeze(monkeypatch, configs)
    playlist_id = marines(app)

    def line(headers=FRENCH):
        return now_paragraph(read(client, "/tv/main/schedule", headers))

    def artwork(source, start, end):
        return {**block(apps.ARTWORK.id, start, end), "source": source}

    plan(configs, [artwork(playlist_id, "11:00", "13:00"), artwork("selection", "13:00", "15:00")])
    assert line() == "En ce moment, automatique | Marines | jusqu’à 13:00, puis Ma sélection"
    assert line(ENGLISH) == "Now, automatic | Marines | until 1:00 PM, then My selection"
    has(main(read(client, "/")), "Ma sélection à 13:00")
    plan(configs, [artwork("selection", "11:00", "13:00"), artwork(playlist_id, "14:00", "15:00")])
    assert line() == "En ce moment, automatique | Ma sélection | jusqu’à 13:00, puis Ma sélection"
    # After a timed hold, the schedule's block at that time is named too.
    rotation = Rotation(app.extensions["library"], configs.load().tv.identity)
    rotation.set_hold(Hold("news", noon + timedelta(hours=2, minutes=30)))
    assert banner_words(read(client, "/tv/main/schedule")).endswith(", puis Marines.")
    has(main(read(client, "/")), "Marines à 14:30 (retour à l’automatique)")


def test_the_now_line_names_artwork_in_french_and_english(site, monkeypatch):  # noqa: F811
    app, configs, client = site
    noon = freeze(monkeypatch, configs)

    def line(headers=FRENCH):
        return now_paragraph(read(client, "/tv/main/schedule", headers))

    # Artwork shows now, a layout next.
    plan(configs, [block("news", "18:00", "21:00")])
    assert line() == "En ce moment, automatique | Ma sélection | jusqu’à 18:00, puis News"
    assert line(ENGLISH) == "Now, automatic | My selection | until 6:00 PM, then News"
    # A layout shows now, Artwork next.
    plan(configs, [block("news", "11:00", "13:00")])
    assert line() == "En ce moment, automatique | News | jusqu’à 13:00, puis Ma sélection"
    assert line(ENGLISH) == "Now, automatic | News | until 1:00 PM, then My selection"
    # A timed hold ends when Artwork shows: the after-hold text, and Home and the live page's "Next".
    rotation = Rotation(app.extensions["library"], configs.load().tv.identity)
    rotation.set_hold(Hold("news", noon + timedelta(hours=2)))
    assert banner_words(read(client, "/tv/main/schedule")) == "À l’écran : News, jusqu’à 14:00, puis Ma sélection."
    assert banner_words(read(client, "/tv/main/schedule", ENGLISH)) == "On screen: News, until 2:00 PM, then My selection."
    has(main(read(client, "/")), "Œuvres en continu à 14:00 (retour à l’automatique)")
    has(main(read(client, "/", ENGLISH)), "Continuous artwork at 2:00 PM (back to automatic)")
    has(main(read(client, "/tv/main")), "<strong>14:00</strong><small>Jusqu’à</small>", "<strong>Ma sélection</strong><small>Ensuite</small>")
    has(main(read(client, "/tv/main", ENGLISH)), "<strong>2:00 PM</strong><small>Until</small>", "<strong>My selection</strong><small>Then</small>")
    # Artwork itself is held: the banner, on the three pages that draw it.
    rotation.set_hold(Hold(apps.ARTWORK.id))
    has(main(read(client, "/")), "Œuvres reste affiché jusqu’à la reprise.")
    has(main(read(client, "/", ENGLISH)), "Holding Artwork until you resume.")
    assert banner_words(read(client, "/tv/main/schedule")) == (
        "À l’écran : Œuvres, jusqu’au retour à l’automatique, puis News.")
    has(main(read(client, "/tv/main")), "<strong>Choisi à la main</strong>", "<strong>Œuvres</strong>")
    has(main(read(client, "/tv/main", ENGLISH)), "<strong>Chosen by hand</strong>", "<strong>Artwork</strong>")
    assert apps.ARTWORK.name == "Artwork"
