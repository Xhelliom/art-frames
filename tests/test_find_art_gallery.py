"""Find art as a gallery: several providers, display modes, chosen works and the bulk import. No network."""

import base64
import html
import io
import os
import re
import threading

import pytest
from PIL import Image

from art_frames import providers, thumbnails
from art_frames.jobs import QueueFull
from art_frames.providers import ADAPTERS
from art_frames.web import create_app

PASSWORD = "correct horse battery"
FRENCH = {"Accept-Language": "fr-CH,fr;q=0.9,en;q=0.8"}
ENABLED = ["met", "nga", "rijks"]
AUTH = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}


def work(source, ident, title, **changes):
    base = {"source": source, "source_id": ident, "title": title, "artist": "Jane Doe", "year": "1870",
            "work_type": "painting", "era": None, "subjects": ["Landscapes"], "image": "https://example.org/a.jpg",
            "thumb": "https://example.org/a.jpg", "source_url": "https://example.org", "license": "CC0",
            "rights": "Public domain", "width": 5000, "height": 3000}
    return {**base, **changes}


def jpeg(color="#456789", size=(640, 360)):
    output = io.BytesIO()
    Image.new("RGB", size, color).save(output, "JPEG")
    return output.getvalue()


@pytest.fixture
def museums(monkeypatch):
    records = {
        "met": [work("met", "1", "Meadow"), work("met", "2", "Small", width=900, height=600),
                work("met", "3", "Upright", width=4000, height=5000)],
        "nga": [work("nga", "4", "River")],
        "rijks": [work("rijks", "5", "Harbour")],
    }
    for source, items in records.items():
        def search(criteria, cursor=None, items=items):
            return [dict(item) for item in items], None

        monkeypatch.setattr(ADAPTERS[source], "search", search)
        monkeypatch.setattr(ADAPTERS[source], "FILTERS", frozenset())
    return records


@pytest.fixture
def imports(monkeypatch, museums):  # museums: the page after an import searches again
    """Importing adds a picture to the library; the work "bad" fails. Remembers what was asked."""
    asked = []

    def import_artwork(library, source, source_id):
        asked.append((source, source_id))
        if source_id == "bad":
            raise OSError("museum down")
        return library.add(jpeg(), title=f"Work {source_id}", source=source, source_id=source_id)

    monkeypatch.setattr(providers, "import_artwork", import_artwork)
    return asked


def build(tmp_path):
    app = create_app(tmp_path, password=PASSWORD, testing=True)
    configs = app.extensions["configs"]
    config = configs.load()
    config.art.sources = ENABLED
    configs.save(config)
    return app


@pytest.fixture
def app(tmp_path):
    return build(tmp_path)


@pytest.fixture
def client(app):
    return app.test_client()


def page(client, path, headers=None):
    response = client.get(path, headers={**AUTH, **(headers or {})})
    assert response.status_code == 200, response.text
    return html.unescape(response.text)


def post(client, path, data):
    client.get("/", headers=AUTH)
    with client.session_transaction() as session:
        token = session["csrf"]
    return client.post(path, headers=AUTH, data={"csrf": token, **data})


def titles(text):
    return sorted(re.findall(r"<h2>([^<]+)</h2>", text.split("data-discovery-results")[1].split('class="choose-actions"')[0]))


def card(text, title):
    return next(part for part in text.split("<article")[1:] if f"<h2>{title}</h2>" in part).split("</article>")[0]


def added(app):
    return sorted((art["source"], art["source_id"], art["kind"]) for art in app.extensions["library"].all())


# The search


def test_one_search_shows_every_enabled_provider_and_says_how_each_answered(client, museums, monkeypatch):
    def down(criteria, cursor=None):
        raise OSError("down")

    text = page(client, "/discover?q=a&orientation=landscape")
    assert titles(text) == ["Harbour", "Meadow", "River"]
    for source in ENABLED:
        assert re.search(rf'class="badge outline state-ok" id="provider-{source}"', text), source
    monkeypatch.setattr(ADAPTERS["rijks"], "search", down)
    text = page(client, "/discover?q=b&orientation=landscape")
    assert titles(text) == ["Meadow", "River"]
    assert re.search(r'class="badge outline state-unavailable" id="provider-rijks"', text)


def test_4k_and_landscape_filter_the_results(client, museums):
    assert "Upright" in titles(page(client, "/discover?q=a"))  # no orientation filter by default
    assert titles(page(client, "/discover?q=a&orientation=landscape")) == ["Harbour", "Meadow", "River"]
    assert "Small" in titles(page(client, "/discover?q=a&uhd=0"))
    assert "Upright" in titles(page(client, "/discover?q=a&orientation=any"))


# Display modes


@pytest.mark.parametrize("view", ["grid", "mosaic", "list"])
def test_the_results_show_in_several_views(client, museums, view):
    text = page(client, f"/discover?q=a&orientation=landscape&view={view}")
    assert re.search(rf'data-discovery-results data-view="{view}"', text)
    assert re.search(rf'<a [^>]*id="view-{view}"[^>]*aria-current="true"', text)
    assert titles(text) == ["Harbour", "Meadow", "River"]


def test_the_view_stays_in_the_address(client, museums):
    assert 'data-view="grid"' in page(client, "/discover?q=a&view=nonsense")
    text = page(client, "/discover?q=a&view=list")
    assert '<input type="hidden" name="view" value="list">' in text
    assert re.search(r'action="/import\?[^"]*view=list', text)
    response = client.get("/discover?q=a&view=list&toggle=uhd", headers=AUTH)
    assert response.status_code == 302 and "view=list" in response.location


# The tiles, their sheet and the bar of the chosen works: those of Explorer


def test_a_tile_is_a_picture_with_its_box_and_opens_a_sheet(client, museums):
    text = page(client, "/discover?q=a")
    meadow = card(text, "Meadow")
    assert re.search(r'<a class="tile-link"[^>]*data-work-preview[^>]*><img src="[^"]+"[^>]*referrerpolicy="no-referrer"', meadow)
    assert re.search(r'<label class="tile-check"><input type="checkbox" name="work" value="met:1"', meadow)
    sheet = re.search(r"<dialog[^>]+data-preview-work.*?</dialog>", text, re.S).group(0)
    assert 'referrerpolicy="no-referrer"' in sheet and "Add to My selection" in sheet and "Show on TV" in sheet
    assert "data-preview-similar" not in sheet  # a radio starts from a work Art Frames knows


def test_the_bar_offers_the_actions_of_explorer(client, museums):
    text = page(client, "/discover?q=a")
    assert "data-choose-start" in text and "selection-bar" not in text
    bar = text.split('class="choose-actions"')[1].split("</form>")[0]
    assert "data-choose-add" in bar and 'data-sheet="playlist"' in bar and 'data-sheet="file"' in bar
    assert re.search(r'formaction="/screen/show-artwork\?[^"]+"[^>]*data-choose-show', bar)


def test_without_a_script_choose_and_add_to_a_playlist_are_links(client, museums):
    text = page(client, "/discover?q=a")
    assert re.search(r'href="/discover\?[^"]*choose=1[^"]*" data-choose-start', text)
    assert "find-page choosing" not in text
    assert re.search(r'href="/discover\?[^"]*work=met:1[^"]*">Add to a playlist', card(text, "Meadow").replace("%3A", ":"))
    for path in ("/discover?q=a&choose=1", "/discover?q=a&work=met:1"):
        assert "find-page choosing" in page(client, path), path


def test_a_work_already_in_your_artwork_says_so(app, client, museums):
    library = app.extensions["library"]
    library.add(jpeg(), title="Meadow", source="met", source_id="1")
    library.add(jpeg(), title="River", source="nga", source_id="4", kind="discovery")
    text = page(client, "/discover?q=a")
    assert "data-work-owned>" in card(text, "Meadow") and "data-work-add hidden" in card(text, "Meadow")
    assert "data-work-owned hidden>" in card(text, "River")  # adding a discovery keeps it
    assert "À vous" in card(page(client, "/discover?q=a", FRENCH), "Meadow")


def test_a_flagged_work_says_why_on_its_tile(client, museums):
    museums["met"][0]["subjects"] = ["Female Nudes"]
    text = page(client, "/discover?q=a&reveal=1")
    assert re.search(r'<div class="work-flags"><p><span class="badge secondary"[^>]*>Nudes<', card(text, "Meadow"))


def test_the_filters_button_says_how_many_are_active(client, museums):
    text = page(client, "/discover?q=a&uhd=0")
    assert 'class="filters-count"' not in text
    text = page(client, "/discover?q=a&orientation=landscape&from=1800&museum=met")
    assert '<span class="filters-count" aria-hidden="true">4</span>' in text
    assert "4 actifs" in page(client, "/discover?q=a&orientation=landscape&from=1800&museum=met", FRENCH)
    era = page(client, "/discover?q=a&type=photograph&era=old")  # each filter can be taken off, the period too
    assert "Remove filter: Photograph period" in era


def test_a_museum_that_fails_shows_in_the_folded_line(client, museums, monkeypatch):
    def down(criteria, cursor=None):
        raise OSError("down")

    monkeypatch.setattr(ADAPTERS["rijks"], "search", down)
    summary = re.search(r'<details class="find-answers"><summary>(.*?)</summary>', page(client, "/discover?q=b"), re.S).group(1)
    assert 'id="provider-rijks"' in summary and "unavailable" in summary and "provider-met" not in summary


# The bulk import


def test_checked_works_are_imported_in_one_go_into_my_selection(app, client, museums, imports):
    response = post(client, "/import?q=a&view=list", {"work": ["met:1", "nga:4"], "back": "discover"})
    assert response.status_code == 302 and response.location.startswith("/discover?")
    assert "q=a" in response.location and "view=list" in response.location and "job=" in response.location
    assert imports == [("met", "1"), ("nga", "4")]
    assert added(app) == [("met", "1", "selection"), ("nga", "4", "selection")]
    assert "2 works added to your artwork." in page(client, response.location)


def test_one_failure_does_not_stop_the_others(app, client, imports):
    response = post(client, "/import?q=a",
                    {"work": ["met:1", "met:bad", "artic:9", "nga:4"], "back": "discover"})
    assert imports == [("met", "1"), ("met", "bad"), ("nga", "4")]  # "artic" is not enabled: refused here
    assert [entry[:2] for entry in added(app)] == [("met", "1"), ("nga", "4")]
    assert "2 works added to your artwork. 2 works could not be added." in page(client, response.location)


def test_an_import_where_everything_fails_is_reported_as_failed(app, client, imports):
    post(client, "/import?q=a", {"work": ["met:bad"], "back": "discover"})
    job = app.extensions["jobs"].history[0]
    assert job.state == "failed" and str(job.message) == "1 work could not be added."


def test_the_import_runs_in_the_background_with_progress(app, client, museums, imports):
    jobs = app.extensions["jobs"]
    jobs.mode = "manual"
    response = post(client, "/import?q=a", {"work": ["met:1", "nga:4"], "back": "discover"})
    assert imports == [] and added(app) == []
    queued = client.get("/activity.json", headers=AUTH).json["queued"]
    assert queued[0]["progress"] == {"done": 0, "total": 2, "failed": 0}
    assert re.search(r'<progress [^>]*max="2" value="0"', page(client, response.location))
    seen = []
    plain = providers.import_artwork

    def watched(*args):
        job = next(iter(jobs.running.values()))
        seen.append((job.public()["progress"]["done"], job.public()["step"]))
        return plain(*args)

    providers.import_artwork = watched  # the imports fixture restores it
    jobs.drain()
    assert seen == [(0, "0 of 2 works processed"), (1, "1 of 2 works processed")]
    assert jobs.history[0].public()["progress"] == {"done": 2, "total": 2, "failed": 0}
    assert "<progress" not in page(client, response.location)


def test_a_running_import_does_not_hold_the_tv_commands(app, client, imports):
    jobs = app.extensions["jobs"]
    jobs.mode = "manual"
    post(client, "/import", {"work": ["met:1"], "back": "discover"})
    job = next(job for queue in jobs.queues.values() for job in queue)
    assert job.tv == "main" and job.lane and "main" not in jobs.queues


def test_the_card_button_adds_that_work_alone(app, client, imports):
    post(client, "/import?q=a", {"work": ["met:1", "nga:4"], "only": "rijks:5", "back": "discover"})
    assert imports == [("rijks", "5")]


def test_checking_nothing_imports_nothing(app, client, imports):
    response = post(client, "/import?q=a", {"back": "discover"})
    assert response.location.startswith("/discover?") and "job=" not in response.location
    assert "Check at least one work." in page(client, response.location)
    assert post(client, "/import", {"work": ["nonsense"], "back": "discover"}).status_code == 400
    assert imports == []


def test_one_checked_work_shows_on_the_tv_and_several_do_not(app, client, imports, monkeypatch):
    shown = []

    class Done:
        finished, id = True, "x"

    monkeypatch.setattr("art_frames.api_web.queue_artwork", lambda screen, art_id, *a, **k: shown.append(art_id) or Done())
    response = post(client, "/screen/show-artwork?q=a", {"work": ["met:1", "nga:4"], "back": "discover"})
    assert imports == [] and shown == []
    assert "Check one work to show it on a TV." in page(client, response.location)
    post(client, "/screen/show-artwork?q=a", {"work": ["met:1"], "back": "discover"})
    assert imports == [("met", "1")] and len(shown) == 1


# In a browser


@pytest.mark.skipif(os.environ.get("DAYFRAME_TEST_RENDER") != "1", reason="Opt-in browser UI check")
def test_choosing_and_adding_on_a_phone(tmp_path, museums, imports, monkeypatch):
    from playwright.sync_api import sync_playwright
    from werkzeug.serving import WSGIRequestHandler, make_server

    app = create_app(tmp_path, demo=True, testing=True)
    configs = app.extensions["configs"]
    config = configs.load()
    config.art.sources = ENABLED
    configs.save(config)

    class Quiet(WSGIRequestHandler):
        def log_request(self, *args, **kwargs):
            pass

    server = make_server("127.0.0.1", 0, app, threaded=True, request_handler=Quiet)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    shots = os.environ.get("ART_FRAMES_SHOTS")
    # The server fetches these pictures, answered here, each with its own colour and shape.
    pictures = {"1": ("#7d9294", (640, 360)), "4": ("#bf8d6f", (640, 300)), "5": ("#596953", (640, 400))}
    for items in museums.values():
        for item in items:
            item["thumb"] = f"https://{min(ADAPTERS[item['source']].THUMB_HOSTS)}/{item['source_id']}.jpg"
    monkeypatch.setattr(thumbnails, "fetch", lambda url, **kwargs: jpeg(*pictures.get(url.rsplit("/", 1)[1][:-4], ())))
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(chromium_sandbox=True, executable_path=os.environ.get("ART_FRAMES_CHROMIUM"))
            context = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, locale="fr-FR")
            tab = context.new_page()
            errors = []
            tab.on("pageerror", lambda error: errors.append(str(error)))
            tab.goto(f"http://127.0.0.1:{server.server_port}/discover?q=a")
            tiles = tab.locator(".explorer-grid .art-tile")
            bar = tab.locator(".choose-actions")
            assert tiles.count() == 4 and not bar.is_visible()  # "Small" is not 4K
            first, second = tiles.nth(0).bounding_box(), tiles.nth(1).bounding_box()
            assert first["y"] == second["y"] and first["y"] < 400  # two across, under a short head
            # The filters are behind their button, and all there once open.
            assert not tab.locator(".filters").is_visible()
            tab.locator(".filters-open label").tap()
            assert tab.locator(".filter-bar").is_visible()
            assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if shots:
                tab.screenshot(path=f"{shots}/filtres.png")
            tab.locator(".filters-open label").tap()
            # Touching a picture opens its sheet; "Back" returns to the grid.
            tiles.nth(0).tap()
            dialog = tab.locator("[data-preview-work]")
            assert dialog.is_visible() and "5000 × 3000" in dialog.inner_text()
            if shots:
                tab.screenshot(path=f"{shots}/fiche.png")
            tab.go_back()
            dialog.wait_for(state="hidden")
            tab.locator("[data-choose-start]").tap()
            tiles.nth(0).tap()
            tiles.nth(1).tap()
            assert bar.is_visible() and "2 choisies" in tab.locator(".choose-head").inner_text()
            if shots:
                tab.screenshot(path=f"{shots}/choisir.png")
            tab.locator("[data-choose-add]").tap()
            tab.get_by_text("2 œuvres ajoutées à vos œuvres.").first.wait_for()
            tab.wait_for_function("document.querySelectorAll('[data-work-owned]:not([hidden])').length === 2")
            assert not bar.is_visible()
            assert not errors
            browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=2)


# An action that went through ends the choice; one that failed keeps it


def test_adding_ends_the_choice(app, client, museums, imports):
    response = post(client, "/import?q=a", {"work": ["met:1", "nga:4"], "back": "discover"})
    assert "work=" not in response.location
    body = page(client, response.location)
    assert "2 works added to your artwork." in body and "find-page choosing" not in body


def test_a_full_queue_keeps_the_works_chosen(app, client, museums, imports, monkeypatch):
    def full(job):
        raise QueueFull("Full")

    monkeypatch.setattr(app.extensions["jobs"], "submit", full)
    for path, data in (("/import?q=a", {}), ("/playlists/works?q=a", {"do": "create", "playlist_name": "Mine"})):
        response = post(client, path, {"work": ["met:1", "nga:4"], "back": "discover", **data})
        body = page(client, response.location)
        assert len(re.findall(r'name="work" value="[a-z]+:\d+"[^>]* checked', body)) == 2


def test_the_page_checks_nothing_by_itself(client, museums):
    assert not re.search(r'name="work" value="[^"]+"[^>]* checked', page(client, "/discover?q=a"))
