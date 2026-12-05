"""The translation base: the language setting, French words and 24-hour times, and the catalogs."""

import html
import importlib.util
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from test_app_schedule import three_apps, write  # noqa: F401  (a fixture)
from test_web import PASSWORD, auth, csrf

from art_frames.config import Config, day_names, rule_label, span_label, window_label
from art_frames.timewords import ago, how_long
from art_frames.web import clock, create_app, tight_span, wake_words

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
FRENCH = {"Accept-Language": "fr-CH,fr;q=0.9,en;q=0.8"}
ENGLISH = {"Accept-Language": "en-US,en;q=0.9"}


def make(tmp_path, language=None):
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    if language:
        app.extensions["configs"].mutate(lambda raw: raw.update(language=language))
    return app, app.test_client()


def page(client, path, headers=None):
    response = client.get(path, headers={**auth(), **(headers or {})})
    assert response.status_code == 200
    return html.unescape(response.text)


def card(text, name):
    return re.search(rf'<section class="card settings-panel" id="{name}".*?</section>', text, re.S).group(0)


def injected(text):
    """The JSON catalog the page gives app.js, or None."""
    found = re.search(r'<script type="application/json" id="i18n">(.*?)</script>', text, re.S)
    return json.loads(found.group(1)) if found else None


@pytest.mark.parametrize(("setting", "browser", "language"), [
    (None, None, "en"), (None, ENGLISH, "en"), (None, FRENCH, "fr"), (None, {"Accept-Language": "de-DE"}, "en"),
    (None, {"Accept-Language": "de,fr;q=0.5"}, "fr"), ("en", FRENCH, "en"), ("fr", ENGLISH, "fr"),
])
def test_the_page_language_follows_the_setting_then_the_browser(tmp_path, setting, browser, language):
    _, client = make(tmp_path, setting)
    text = page(client, "/household", browser)
    assert f'<html lang="{language}">' in text
    section = card(text, "language")
    if language == "fr":
        assert ">Langue</h2>" in section and "La langue de ces pages." in section
        assert "Automatique (langue du navigateur)" in section and ">Enregistrer</button>" in section
        assert injected(text)["hour24"] is True
    else:
        assert ">Language</h2>" in section and "The language of these pages." in section
        assert "Automatic (browser language)" in section and ">Save</button>" in section
        assert injected(text) is None  # English pages carry no catalog
    assert ">English</option>" in section and ">Français</option>" in section


def test_saving_the_language_card_answers_in_the_new_language(tmp_path):
    app, client = make(tmp_path)
    token = csrf(client)

    def save(value):
        return client.post("/household/language", headers={**auth(), **ENGLISH},
                           data={"csrf": token, "language": value}, follow_redirects=True)
    response = save("fr")
    assert response.status_code == 200 and "Enregistré." in response.text
    assert app.extensions["configs"].load().language == "fr"
    assert "Saved." in save("auto").text
    assert app.extensions["configs"].load().language == "auto"
    response = save("xx")
    assert response.status_code == 400 and "Pick a language from the list." in response.text
    assert app.extensions["configs"].load().language == "auto"


def test_the_default_language_is_not_stored_so_an_older_build_still_reads_the_settings():
    assert Config().language == "auto"
    assert "language" not in Config().model_dump()
    assert "language" not in Config().model_dump_json()
    assert Config(language="fr").model_dump()["language"] == "fr"


def test_french_times_use_the_24_hour_clock_and_french_days(tmp_path):
    app, _ = make(tmp_path)
    with app.test_request_context("/", headers=FRENCH):
        assert clock("07:00") == "07:00" and clock("19:05") == "19:05"
        assert span_label("07:00", "09:00") == "07:00 à 09:00"
        assert span_label("22:00", "24:00") == "22:00 à 24:00"
        assert span_label("00:00", "24:00") == "toute la journée"
        assert tight_span("06:00", "09:00") == "6–9 h" and tight_span("11:30", "13:00") == "11:30–13:00"
        assert tight_span("00:00", "24:00") == "Toute la journée"
        assert day_names(range(7)) == "Tous les jours"
        assert day_names([0, 1, 2, 3, 4]) == "Lun à Ven" and day_names([5, 6]) == "Sam et Dim"
        assert rule_label("07:00", "10:00", range(7)) == "07:00 à 10:00, tous les jours"
        # The plan key is stored: it never changes with the language.
        assert window_label("07:00", "10:00", [0, 1]) == "07:00–10:00 Mon, Tue"
    with app.test_request_context("/", headers=ENGLISH):
        assert clock("19:05") == "7:05 PM"
        assert span_label("07:00", "09:00") == "7:00 to 9:00 AM"
        assert tight_span("11:30", "13:00") == "11:30 AM–1 PM"
        assert rule_label("07:00", "10:00", range(7)) == "7:00 to 10:00 AM, every day"


def test_times_stay_english_outside_a_request(tmp_path):
    app, _ = make(tmp_path, "fr")
    with app.app_context():  # background work may store its words
        assert span_label("07:00", "09:00") == "7:00 to 9:00 AM"
        assert ago(0, 120) == "2 minutes ago"
    assert day_names([5, 6]) == "Sat and Sun"


def test_time_since_in_french(tmp_path):
    app, _ = make(tmp_path)
    with app.test_request_context("/", headers=FRENCH):
        assert [ago(0, seconds) for seconds in (3, 60, 120, 3600, 172800)] == [
            "à l’instant", "il y a 1 minute", "il y a 2 minutes", "il y a 1 heure", "il y a 2 jours"]
        assert [how_long(seconds) for seconds in (720, 3600, 7200, 27000)] == [
            "12 min", "1 heure", "2 heures", "7 h 30 min"]
    with app.test_request_context("/", headers=ENGLISH):
        assert ago(0, 3) == "just now" and ago(0, 120) == "2 minutes ago" and how_long(7200) == "2 hours"


def test_the_schedule_timeline_in_french_and_english(three_apps, tmp_path):  # noqa: F811
    app, client = make(tmp_path)
    app.extensions["configs"].mutate(lambda raw: (raw["tv"].update(ip="192.0.2.10", mac="AA:BB:CC:DD:EE:FF"), raw.update(
        app_schedule={"week": {"default": {"blocks": [{"app": "news", "start": "07:00", "end": "09:00"}],
                                           "wake": "06:45"}}})))
    french = page(client, "/tv/main/schedule?day=every", FRENCH)
    tabs = re.search(r'<nav class="tabs day-tabs".*?</nav>', french, re.S).group(0)
    assert re.findall(r">([^<>]+)</a>", tabs) == ["Tous les jours", "Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"]
    scale = re.search(r'<div class="lane scale".*?</div></div>', french, re.S).group(0)
    assert re.findall(r'<span class="tick[^>]*>([^<]*)</span>', scale) == [f"{hour} h" for hour in range(0, 25, 3)]
    assert 'title="News, 07:00 à 09:00"' in french and ">7–9 h</span>" in french
    assert '<span class="pin-label">06:45</span>' in french
    assert "<span>Lun</span>" in page(client, "/tv/main/schedule?day=sat", FRENCH)  # the day buttons of a form
    english = page(client, "/tv/main/schedule?day=every", ENGLISH)
    tabs = re.search(r'<nav class="tabs day-tabs".*?</nav>', english, re.S).group(0)
    assert re.findall(r">([^<>]+)</a>", tabs) == ["Every day", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    assert ">12 AM</span>" in english and ">3 PM</span>" in english and 'title="News, 7:00 to 9:00 AM"' in english
    assert ">7–9 AM</span>" in english
    assert "<span>Mon</span>" in page(client, "/tv/main/schedule?day=sat", ENGLISH)


def test_wake_words_in_french(tmp_path):
    app, _ = make(tmp_path)
    week = Config.model_validate({"tv": {"ip": "192.0.2.10", "mac": "AA:BB:CC:DD:EE:FF"}, "app_schedule": {
        "week": {"default": {"blocks": [], "wake": "06:45"}}}}).app_schedule.week
    with app.test_request_context("/", headers=FRENCH):
        assert wake_words(week) == "06:45, tous les jours"


@pytest.mark.skipif(NODE is None, reason="Node is not installed")
@pytest.mark.parametrize("browser", [ENGLISH, FRENCH])
def test_the_script_formats_timeline_hours_like_the_server(tmp_path, browser):
    app, client = make(tmp_path)
    catalog = injected(page(client, "/household", browser))
    source = (ROOT / "art_frames" / "static" / "app.js").read_text()
    blocks = [source[source.index(f"// BEGIN {name}"):source.index(f"// END {name}")]
              for name in ("i18n", "timeline-math")]
    spans = [(360, 540), (690, 780), (1320, 1440), (0, 1440)]
    node = {"textContent": json.dumps(catalog)} if catalog else None
    program = (f"const document = {{getElementById: () => ({json.dumps(node)})}};" + "".join(blocks)
               + f"console.log(JSON.stringify({json.dumps(spans)}.map(([a, b]) => [timelineMath.tightSpan(a, b),"
               " timelineMath.spanText(a, b), timelineMath.labelSteps(timelineMath.tightSpan(a, b))])));")
    found = json.loads(subprocess.run([NODE, "-e", program], capture_output=True, text=True, check=True,
                                      timeout=30).stdout)

    def text(minute):
        return f"{minute // 60:02d}:{minute % 60:02d}"
    with app.test_request_context("/", headers=browser):
        expected = [[tight_span(text(a), text(b)), span_label(text(a), text(b))] for a, b in spans]
    assert [item[:2] for item in found] == expected
    assert found[0][2] == (["6–9 h", "6–9", "6"] if browser is FRENCH else ["6–9 AM", "6–9", "6"])


def translations_script():
    spec = importlib.util.spec_from_file_location("translations_script", ROOT / "scripts" / "translations.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_compiled_catalogs_match_their_sources():
    assert translations_script().stale(ROOT) == []


def test_every_phrase_marked_so_far_has_french():
    assert translations_script().missing(ROOT, "fr") == []


def test_a_new_group_catalog_gets_only_the_phrases_no_other_group_has(tmp_path):
    script = translations_script()
    package = tmp_path / "art_frames"
    (package / "static").mkdir(parents=True)
    shutil.copy(ROOT / "babel.cfg", tmp_path / "babel.cfg")
    (package / "one.py").write_text('_("Old phrase")\n')
    script.update(tmp_path, "first", "fr")
    first = package / "translations" / "first" / "fr" / "LC_MESSAGES" / "messages.po"
    first.write_text(first.read_text().replace('msgid "Old phrase"\nmsgstr ""', 'msgid "Old phrase"\nmsgstr "Vieux"'))
    (package / "one.py").write_text('_("Old phrase")\npgettext("weekday", "New phrase")\n')
    (package / "static" / "app.js").write_text("t('Script phrase');\n")
    script.update(tmp_path, "second", "fr")
    second = (package / "translations" / "second" / "fr" / "LC_MESSAGES" / "messages.po").read_text()
    assert 'msgid "New phrase"' in second and 'msgctxt "js"\nmsgid "Script phrase"' in second
    assert "Old phrase" not in second
    assert script.missing(tmp_path, "fr") == ["New phrase [weekday]", "Script phrase [js]"]
    script.compile_all(tmp_path)
    assert script.stale(tmp_path) == []
    first.write_text(first.read_text().replace('"Vieux"', '"Ancien"'))
    assert len(script.stale(tmp_path)) == 1
