"""The sensitive-content filter, on real museum records (tests/fixtures/providers/content.json). No network."""

import base64
import csv
import html
import io
import json
import re
from pathlib import Path

import pytest
from PIL import Image

from art_frames import providers
from art_frames.config import Art
from art_frames.providers import Criteria, artic, cleveland, commons, met, nga
from art_frames.providers.base import ContentFilter
from art_frames.providers.content import flags, hurtful, screen, triggers
from art_frames.search import Searcher
from art_frames.web import create_app

FIXTURES = Path(__file__).parent / "fixtures" / "providers"
RECORDS = json.loads((FIXTURES / "content.json").read_text())
PASSWORD = "a-long-test-password-not-a-real-secret"
FRENCH = {"Accept-Language": "fr-CH,fr;q=0.9,en;q=0.8"}
SIZE = {"width": 4000, "height": 3000}
STRICT = ContentFilter()
OPEN = ContentFilter(painting=frozenset(), photograph=frozenset())


@pytest.fixture(autouse=True)
def museums(tmp_path, monkeypatch):
    """Each adapter answers from the recorded records."""
    monkeypatch.setattr(met, "get_json", lambda url, *, hosts: RECORDS["met"][url.rsplit("/", 1)[1]])
    monkeypatch.setattr(artic, "get_json", lambda url, *, hosts: {
        "data": RECORDS["artic"][url.rsplit("/", 1)[1]], "config": {"iiif_url": "https://www.artic.edu/iiif/2"}})
    monkeypatch.setattr(nga, "_folder", None)
    nga.use(tmp_path / "index")
    nga.refresh(download=nga_files())


def nga_files():
    records = RECORDS["nga"].values()
    tables = {
        "objects.csv": [record["object"] for record in records],
        "published_images.csv": [row for record in records for row in record["images"]],
        "objects_terms.csv": [row for record in records for row in record["terms"]],
    }

    def download(url, path, *, hosts, limit, resumes):
        rows = tables[url.rsplit("/", 1)[1]]
        stream = io.StringIO()
        writer = csv.DictWriter(stream, rows[0])
        writer.writeheader()
        writer.writerows(rows)
        Path(path).write_text(stream.getvalue(), encoding="utf-8")

    return download


def record(source, object_id):
    if source == "commons":
        return commons._candidate(RECORDS["commons"][object_id])
    item = providers.ADAPTERS[source].artwork(object_id)
    return {**item, **SIZE} if item["width"] is None else item


@pytest.mark.parametrize("source, object_id, expected", [
    ("met", "438661", {"nudity"}),  # Study of a Female Nude
    ("met", "437794", {"violence"}),  # The Battle of Vercellae
    ("met", "437172", {"violence"}),  # The Crucifixion
    ("met", "436535", set()),  # Wheat Field with Cypresses
    ("met", "711647", {"violence"}),  # a Civil War photograph
    ("artic", "39560", {"nudity"}),  # The Bathers
    ("artic", "111618", {"violence"}),  # The Battle of Zama
    ("artic", "80084", {"violence"}),  # The Crucifixion
    ("artic", "16568", set()),  # Water Lilies
    ("nga", "35093", {"nudity"}),  # The Bather
    ("nga", "42489", {"violence"}),  # Attack on Bunker's Hill
    ("nga", "102195", set()),  # Fallen Tree
    ("commons", "29674261", {"nudity"}),  # Nude on a Couch
    ("commons", "12887939", {"violence"}),  # Battle of Hanau
    ("commons", "61865634", {"nudity"}),  # a history painting in the category "Nude people in art"
])
def test_real_records_are_flagged(source, object_id, expected):
    assert set(flags(record(source, object_id))) == expected


@pytest.mark.parametrize("title, expected", [
    ("Femme nue couchée", {"nudity"}),
    ("Les Baigneuses", {"nudity"}),
    ("La Bataille de San Romano", {"violence"}),
    ("Le Martyre de saint Étienne", {"violence"}),
    ("Descente de Croix", {"violence"}),
    ("Crâne et chandelier", {"violence"}),
    ("The Massacre of the Innocents", {"violence"}),
    ("Nature morte aux pommes", set()),
    ("Natures mortes", set()),
    ("Cranes in a warm garden near Warsaw", set()),
    ("Sunset on the Seine", set()),
])
def test_french_and_english_terms(title, expected):
    assert set(flags({"title": title, "subjects": [], "work_type": "painting"})) == expected


def test_venus_is_a_nude_in_paint_but_a_planet_in_a_photograph():
    item = {"title": "Venus", "subjects": []}
    assert flags({**item, "work_type": "painting"}) == ("nudity",)
    assert flags({**item, "work_type": "photograph"}) == ()


@pytest.mark.parametrize("title, subjects", [
    ("Still Life with Dead Game, Fruit and Vegetables", []),
    ("Still-Life with Dead Birds and a Basket of Oysters", []),
    ("Still Life with a Dead Hare", []),
    ("Hunting still life", ["Dead animals"]),
    ("Still Life with a Skull and a Vase of Roses", ["Death"]),
    ("Vanitas Still Life", ["Skulls", "Flowers"]),
    ("A Table", ["Still Life", "Skulls"]),  # the museum's subjects say it
    ("Vanitasstilleven met doodshoofd", ["skull"]),
    ("Jachtstilleven", ["dead game"]),
    ("Stillleben mit totem Hasen", ["death"]),
    ("Stilleben", ["skull"]),
    ("Nature morte au gibier mort", []),
    ("Nature morte au crâne", []),
    ("Natures mortes : vanité à la tête de mort", []),
])
def test_a_still_life_with_game_or_a_skull_is_not_violent(title, subjects):
    assert flags({"title": title, "subjects": subjects, "work_type": "painting"}) == ()


@pytest.mark.parametrize("title", [
    "Still Life with a Blood-Stained Knife", "Still life after the massacre", "Nature morte sanglante",
    "The Battle of Zama", "The Dead Christ", "Vanitas", "Pyramid of Skulls",
])
def test_violent_words_and_other_works_stay_flagged(title):
    assert flags({"title": title, "subjects": [], "work_type": "painting"}) == ("violence",)


@pytest.mark.parametrize("title", [
    "Still Life with a Skull", "Nature morte au crâne", "Vanitas stilleven", "Civil War, the Dead at Antietam",
])
def test_the_rule_stays_strict_for_photographs(title):
    assert flags({"title": title, "subjects": [], "work_type": "photograph"}) == ("violence",)


def test_a_still_life_of_another_type_is_not_violent_but_stays_a_doubt():
    item = {**record("met", "436535"), "title": "Still Life with a Skull", "work_type": None}
    assert screen(item, STRICT) == ("type",)


@pytest.mark.parametrize("title", [
    "The Dead Sea Looking Towards Moab", "Day of the Dead", "Book of the Dead of Hori", "Death Valley",
    "Low Waterfall in a Wooded Landscape with a Dead Beech Tree", "A Dead Oak Tree", "Landscape with Dead Trees",
    "Floral Still Life (Bleeding Hearts)", "The Western Ramparts at Aigues-Mortes", "Hell's Half Acre",
    "Skull Rock", "A Dutch Man-of-War", "Shipping Scene with Men of War", "Le joueur de viole",
    "Henri de Bourbon, first Prince of the Blood", "A Dragon's Blood Tree",
])
def test_names_that_only_sound_violent(title):
    assert flags({"title": title, "subjects": [], "work_type": "painting"}) == ()


@pytest.mark.parametrize("title", [
    "Dead Man under a Tree", "The Dead Sea after the Battle", "Dead Soldiers by a Dead Tree",
])
def test_a_name_hides_no_other_violent_word(title):
    assert flags({"title": title, "subjects": [], "work_type": "painting"}) == ("violence",)


def test_triggers_are_the_words_that_flagged_a_work():
    item = {"title": "The Battle: the Dead", "subjects": ["Nudes", "battle"], "work_type": "painting"}
    assert triggers(item) == {"nudity": ("nudes",), "violence": ("battle", "dead")}
    assert triggers({"title": "Venus au crâne", "subjects": [], "work_type": "painting"}) == {
        "nudity": ("venus",), "violence": ("crâne",)}
    assert triggers({"title": "Wheat Field", "subjects": [], "work_type": "painting"}) == {}


def test_defaults_differ_for_paintings_and_photographs():
    assert STRICT.painting == {"nudity"} and STRICT.photograph == {"nudity", "violence"}
    assert screen(record("met", "437794"), STRICT) == ()  # a painted battle may be seen
    assert screen(record("met", "711647"), STRICT) == ("violence",)  # the same in a photograph may not
    assert screen(record("met", "438661"), STRICT) == ("nudity",)
    assert screen(record("met", "438661"), OPEN) == ()
    assert screen(record("met", "437794"), ContentFilter(painting=frozenset({"violence"}))) == ("violence",)
    assert Art().exclude_painting == ["nudity"]
    assert Art().exclude_photograph == ["nudity", "violence"]


@pytest.mark.parametrize("change, reason", [
    ({"subjects": []}, "content"),
    ({"subjects": None}, "content"),
    ({"work_type": None}, "type"),
    ({"width": None, "height": None}, "size"),
    ({"license": "CC BY"}, "license"),
    ({"license": None}, "license"),
])
def test_in_doubt_a_work_is_left_out_even_with_every_category_allowed(change, reason):
    safe = record("met", "436535")
    assert screen(safe, OPEN) == ()
    assert screen({**safe, **change}, OPEN) == (reason,)


def test_cleveland_and_nga_works_without_terms_are_uncertain():
    rows = json.loads((FIXTURES / "cleveland_search.json").read_text())["data"]
    assert "content" in screen(cleveland._candidate(rows[0]), OPEN)
    assert screen(record("nga", "130880"), OPEN) == ("content",)


class Museum:
    FILTERS = frozenset()

    def __init__(self, items):
        self.items = items

    def search(self, criteria, cursor):
        assert criteria.sizes  # a size we do not know is a doubt
        return [dict(item) for item in self.items], None


def found():
    ids = [("met", "438661"), ("met", "437794"), ("met", "436535"), ("met", "711647")]
    return [record(*pair) for pair in ids]


def test_unified_search_hides_flagged_works_by_default_and_can_show_them():
    searcher = Searcher({"met": Museum(found())})
    results = searcher.search(Criteria("x"), ["met"])
    assert [item["source_id"] for item in results.items] == ["437794", "436535"] and results.hidden == 2
    shown = searcher.search(Criteria("x"), ["met"], reveal=True)
    assert [item["flagged"] for item in shown.items] == [("nudity",), (), (), ("violence",)]
    assert shown.hidden == 0
    assert len(searcher.search(Criteria("x", content=OPEN), ["met"]).items) == 4


def jpeg(width=4000, height=3000):
    stream = io.BytesIO()
    Image.new("RGB", (width, height)).save(stream, "JPEG")
    return stream.getvalue()


@pytest.mark.parametrize("source, object_id", [
    ("met", "438661"), ("met", "711647"), ("artic", "39560"), ("nga", "35093"), ("nga", "130880"),
])
def test_a_saved_search_imports_no_flagged_work(monkeypatch, library, source, object_id):
    monkeypatch.setattr(providers, "fetch", lambda *args, **kwargs: jpeg())
    with pytest.raises(providers.Filtered):
        providers.import_discovery(library, source, object_id)
    assert library.all() == []


def test_a_saved_search_imports_a_safe_work_and_reads_its_size_from_the_image(monkeypatch, library):
    monkeypatch.setattr(providers, "fetch", lambda *args, **kwargs: jpeg())
    providers.import_discovery(library, "met", "436535")  # the Met record itself has no size
    assert [art["source_id"] for art in library.all()] == ["436535"]


def test_a_saved_search_refuses_an_image_whose_size_cannot_be_read(monkeypatch, library):
    monkeypatch.setattr(providers, "fetch", lambda *args, **kwargs: b"not an image")
    with pytest.raises(providers.Filtered):
        providers.import_discovery(library, "met", "436535")
    assert library.all() == []


# Find art and Household settings


@pytest.fixture
def site(tmp_path, monkeypatch):
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    nga.refresh(download=nga_files())  # the application keeps the index in its own folder
    raw = {"total": 4, "objectIDs": [438661, 437794, 436535, 711647]}
    objects = met.get_json
    monkeypatch.setattr(met, "get_json", lambda url, *, hosts: raw if "search" in url else objects(url, hosts=hosts))
    monkeypatch.setattr(met, "fetch", lambda *args, **kwargs: jpeg())
    return app, app.test_client()


def auth():
    return {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}


def csrf(client):
    client.get("/", headers=auth())
    with client.session_transaction() as session:
        return session["csrf"]


def page(client, path, **headers):
    response = client.get(path, headers={**auth(), **headers})
    assert response.status_code == 200, response.text
    return html.unescape(response.text)


NUDE, BATTLE, FIELD, WAR_PHOTO = "Study of a Female Nude", "The Battle of Vercellae", "Wheat Field", "Civil War View"


def shown(text):
    return [title for title in (NUDE, BATTLE, FIELD, WAR_PHOTO) if title in text]


def test_find_art_masks_flagged_works_until_asked(site):
    _, client = site
    text = page(client, "/discover?source=met&q=x")
    assert shown(text) == [BATTLE, FIELD]
    assert "2 works hidden" in text and "reveal=1" in text
    text = page(client, "/discover?source=met&q=x&reveal=1")
    assert shown(text) == [NUDE, BATTLE, FIELD, WAR_PHOTO]
    assert 'class="badge' in text
    assert re.search(r'<span class="badge secondary" title="Trigger word: [^"]*war[^"]*">Violence and macabre<', text)
    french = page(client, "/discover?source=met&q=x&reveal=1", **FRENCH)
    assert 'title="Mot déclencheur : ' in french


def test_find_art_filters_are_chosen_by_category_and_stay_in_the_address(site):
    _, client = site
    text = page(client, "/discover?source=met&q=x&filtered=1&hide_painting=violence&hide_photograph=violence")
    assert shown(text) == [NUDE, FIELD]
    text = page(client, "/discover?source=met&q=x&filtered=1")  # every category allowed
    assert shown(text) == [NUDE, BATTLE, FIELD, WAR_PHOTO]


def test_household_settings_choose_the_filters(site):
    app, client = site
    assert 'name="exclude_painting"' in page(client, "/household")
    form = {"csrf": csrf(client), "change_at": "00:00", "sources": "met", "content_shown": "1",
            "exclude_painting": "violence"}
    assert client.post("/household/artwork", headers=auth(), data=form).status_code == 302
    art = app.extensions["configs"].load().art
    assert art.exclude_painting == ["violence"] and art.exclude_photograph == []
    assert shown(page(client, "/discover?source=met&q=x")) == [NUDE, FIELD, WAR_PHOTO]
    del form["content_shown"], form["exclude_painting"]  # a form without the filters keeps them
    client.post("/household/artwork", headers=auth(), data=form)
    assert app.extensions["configs"].load().art.exclude_painting == ["violence"]


def test_the_filters_are_in_french(site):
    _, client = site
    text = page(client, "/discover?source=met&q=x&reveal=1", **FRENCH)
    for words in ("Nus", "Violence et macabre", "Filtres de contenu", "Les œuvres filtrées sont affichées"):
        assert words in text
    assert "Violence et macabre" in page(client, "/household", **FRENCH)


def test_a_work_without_any_subject_stays_hidden_in_manual_search():
    """Decided 2026-12-06 (docs/recherche.md §4.0): no subject is a doubt, left out even with every category allowed."""
    item = {**record("met", "436535"), "subjects": []}
    assert screen(item, OPEN) == ("content",)
    assert screen(item, STRICT) == ("content",)


# What Art Frames never chooses by itself. The titles and the subjects are those of the real catalogue.


@pytest.mark.parametrize("title, subjects", [
    ('"An Aesthetic Darkey" from the "Aiken and Vicinity" series', ["Boys", "Portraits", "Flowers"]),
    ("Negro Boys on the Quayside", ["Genre scene", "Docks"]),
    ("Slaves' Dance - Saukie", ["North American Indian"]),
    ("White Slave Trade", ["1895 paintings in Spain"]),
    ("A Ride for Liberty -- The Fugitive Slaves", []),
    ('Negro drinking at "Colored" water cooler in streetcar terminal', ["Jim Crow laws"]),
    # The title says nothing: the museum's subjects do.
    ("Lunch counter", ["Racial segregation in Oklahoma"]),
    ("A Young Girl with a Dog and a Page", ["18th-century portrait paintings with black slaves"]),
    ("Colored Army Teamsters, Cobb Hill, Virginia", []),
    ("Marché aux esclaves", []), ("Jeune nègre", []), ("Portrait of a Mulatto Woman", []),
    ("Hollandse koopman met twee tot slaaf gemaakte mannen", []), ("The Kislar Aghassi, Chief of the Black Eunuchs", []),
    ("View of the Coffee Plantation Marienbosch in Surinam", []), ("[Ku Klux Klansman]", []),
    ("Negro fishermen on the Rio Negro", []),  # the river hides nothing else
])
def test_insults_slavery_and_segregation_are_never_chosen(title, subjects):
    assert hurtful({"title": title, "subjects": subjects})


@pytest.mark.parametrize("title, subjects", [
    ("Caño Negro Wildlife Refuge 01", ["Refugio Nacional de Vida Silvestre Caño Negro"]),
    ("Coon Hunt", ["sports", "Hunting", "Racoon"]),
    ("Lady Lloyd and Her Son, Richard Savage Lloyd, of Hintlesham Hall, Suffolk", ["Savage family"]),
    ("Landscape with the baptism of the Eunuch", ["The baptism of the eunuch"]),
    ("Gypsies in a Landscape", ["Gypsies"]), ("Head of a Gypsy Boy", []),  # kept on purpose (operator, 2026-12-27)
    ("Still life with colored eggs", []), ("Actress wearing hand-colored pink dress", []),
    ("Bessie Lynch, from the Actresses series", []), ("Revolver, Montenegro", []), ("Pont de la Mulatière", []),
    ("Chevaux sauvages en Camargue", []), ("Torre di Schiavi", []), ("The Artist's Shelter on the Moors", []),
    ("Plantation d'un arbre de la Liberté", []), ("Cultivating the Tea Plant", ["Tea plantations in art"]),
    ("Study", None), (None, []),
])
def test_the_same_words_with_another_meaning_stay(title, subjects):
    assert hurtful({"title": title, "subjects": subjects}) == ()


def test_a_search_by_hand_still_shows_what_is_never_chosen():
    item = {**record("met", "436535"), "title": "Negro Boys on the Quayside", **SIZE}
    results = Searcher({"met": Museum([item])}).search(Criteria("x"), ["met"])
    assert [(found["title"], found["flagged"]) for found in results.items] == [(item["title"], ())]
    assert results.hidden == 0


def test_an_automatic_import_reads_the_rule_in_the_fresh_record(monkeypatch, library):
    """What chose the work may not have had these subjects. Added by hand, the same work comes in."""
    item = {**record("met", "436535"), "subjects": ["Slavery"], **SIZE}
    monkeypatch.setattr(met, "artwork", lambda object_id: dict(item))
    monkeypatch.setattr(providers, "fetch", lambda *args, **kwargs: jpeg())
    with pytest.raises(providers.Filtered):
        providers.import_discovery(library, "met", "436535")
    assert library.all() == []
    providers.import_artwork(library, "met", "436535")
    assert [art["source_id"] for art in library.all()] == ["436535"]
