"""Find art as a gallery: several providers, display modes, checked works and the bulk import. No network."""

import base64
import html
import io
import os
import re
import threading

import pytest
from PIL import Image

from art_frames import providers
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
    return sorted(re.findall(r"<h2>([^<]+)</h2>", text.split("data-discovery-results")[1].split("</form>")[0]))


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


# Checking works


def test_a_tap_on_the_picture_checks_the_work(client, museums):
    meadow = card(page(client, "/discover?q=a"), "Meadow")
    assert re.search(r'<label class="discovery-image"[^>]*>\s*<input type="checkbox" name="work" value="met:1"', meadow)
    assert 'data-work-preview' in meadow  # the larger picture and its facts, apart from the tap


def test_the_action_bar_adds_the_checked_works_and_shows_one_on_the_tv(client, museums):
    text = page(client, "/discover?q=a")
    bar = text.split("data-selection-bar")[1].split("</form>")[0]
    assert "Add the checked works to your artwork" in bar
    assert re.search(r'formaction="/screen/show-artwork\?[^"]+"[^>]*>.*?Show on TV', bar, re.S)


def test_each_card_has_a_real_add_button(client, museums):
    meadow = card(page(client, "/discover?q=a"), "Meadow")
    button = re.search(r'<button class="button sm[^"]*" type="submit" name="only" value="met:1"[^>]*>(.*?)</button>',
                       meadow, re.S)
    assert button and "<svg" in button.group(1) and button.group(1).endswith("Add")
    assert "Ajouter</button>" in card(page(client, "/discover?q=a", FRENCH), "Meadow")


def test_a_work_already_in_your_artwork_says_so(app, client, museums):
    library = app.extensions["library"]
    library.add(jpeg(), title="Meadow", source="met", source_id="1")
    library.add(jpeg(), title="River", source="nga", source_id="4", kind="discovery")
    text = page(client, "/discover?q=a")
    assert "Already in your artwork" in card(text, "Meadow") and 'name="only"' not in card(text, "Meadow")
    assert 'name="only" value="nga:4"' in card(text, "River")  # adding a discovery keeps it
    assert "Déjà dans vos œuvres" in card(page(client, "/discover?q=a", FRENCH), "Meadow")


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
def test_tapping_pictures_fills_the_action_bar_on_a_phone(tmp_path, museums, imports):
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
    # Pictures on a host the page's security policy allows, answered here, each with its own colour and shape.
    pictures = {"1": ("#7d9294", (640, 360)), "4": ("#bf8d6f", (640, 300)), "5": ("#596953", (640, 400))}
    for items in museums.values():
        for item in items:
            item["thumb"] = f"https://images.metmuseum.org/{item['source_id']}.jpg"
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(chromium_sandbox=True, executable_path=os.environ.get("ART_FRAMES_CHROMIUM"))
            context = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, locale="fr-FR")
            tab = context.new_page()
            errors = []
            tab.on("pageerror", lambda error: errors.append(str(error)))
            tab.route("https://images.metmuseum.org/*", lambda route: route.fulfill(
                body=jpeg(*pictures.get(route.request.url.rsplit("/", 1)[1][:-4], ())), content_type="image/jpeg"))
            tab.goto(f"http://127.0.0.1:{server.server_port}/discover?q=a")
            bar = tab.locator("[data-selection-bar]")
            boxes = tab.locator("input[name=work]")
            assert not bar.is_visible()
            tab.locator(".discovery-image img").nth(0).tap()
            assert boxes.nth(0).is_checked() and bar.is_visible()
            assert "Ajouter 1 œuvre à vos œuvres" in bar.inner_text()
            assert tab.locator("[data-selection-show]").is_visible()
            if shots:
                tab.wait_for_timeout(300)
                tab.screenshot(path=f"{shots}/une-cochee-telephone.png")
            tab.locator(".discovery-image img").nth(1).tap()
            assert "Ajouter 2 œuvres à vos œuvres" in bar.inner_text()
            assert not tab.locator("[data-selection-show]").is_visible()
            assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if shots:
                tab.screenshot(path=f"{shots}/selection-telephone.png")
            # The icon opens the larger picture and its facts, without checking the work.
            tab.locator("[data-work-preview]").nth(2).tap()
            dialog = tab.locator("[data-preview-work]")
            assert dialog.is_visible() and "5000 × 3000" in dialog.inner_text() and not boxes.nth(2).is_checked()
            if shots:
                tab.screenshot(path=f"{shots}/apercu-telephone.png")
            tab.keyboard.press("Escape")
            # A long press on the picture opens it too, and does not check the work.
            image = tab.locator(".discovery-image").nth(2)
            image.scroll_into_view_if_needed()
            image.hover()
            tab.mouse.down()
            tab.wait_for_timeout(700)
            tab.mouse.up()
            assert dialog.is_visible() and not boxes.nth(2).is_checked()
            tab.locator("[data-preview-close]").tap()  # the very next tap works
            assert not dialog.is_visible()
            if shots:
                for view in ("grid", "mosaic", "list"):
                    tab.set_viewport_size({"width": 1280, "height": 900})
                    tab.goto(f"http://127.0.0.1:{server.server_port}/discover?q=a&view={view}")
                    tab.locator(".discovery-image img").nth(0).tap()
                    tab.screenshot(path=f"{shots}/vue-{view}.png")
                tab.set_viewport_size({"width": 390, "height": 844})
                tab.goto(f"http://127.0.0.1:{server.server_port}/discover?q=a")
                tab.locator(".discovery-image img").nth(0).tap()
                tab.locator(".discovery-image img").nth(1).tap()
            else:
                tab.locator(".discovery-image img").nth(0).tap()
                tab.locator(".discovery-image img").nth(0).tap()  # twice: unchecked, then checked
                tab.locator(".discovery-image img").nth(0).tap()
                tab.locator(".discovery-image img").nth(0).tap()
            tab.locator("[data-selection-add]").tap()
            tab.get_by_text("2 œuvres ajoutées à vos œuvres.").first.wait_for()
            assert tab.get_by_text("Déjà dans vos œuvres").count() >= 2
            if shots:
                tab.screenshot(path=f"{shots}/apres-ajout.png")
            assert not errors
            browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=2)


# The checked works stay checked after a bulk action


def test_checked_works_stay_checked_after_adding_them_to_my_selection(app, client, museums, imports):
    response = post(client, "/import?q=a", {"work": ["met:1", "nga:4"], "back": "discover"})
    body = page(client, response.location)
    for key in ("met:1", "nga:4"):
        assert re.search(rf'<input type="checkbox" name="work" value="{key}"[^>]* checked', body)
    assert "2 works added to your artwork." in body
    assert 'data-selection-clear' in body


def test_checked_works_stay_checked_after_adding_them_to_a_playlist(app, client, museums, imports):
    response = post(client, "/playlists/works?q=a",
                    {"work": ["met:1", "nga:4"], "back": "discover", "do": "create", "playlist_name": "Mine"})
    body = page(client, response.location)
    assert len(re.findall(r'name="work" value="[a-z]+:\d+"[^>]* checked', body)) == 2


def test_the_page_checks_nothing_without_a_kept_selection(client, museums):
    assert " checked" not in re.sub(r"<script.*?</script>", "", page(client, "/discover?q=a"), flags=re.S).split('name="work"', 1)[-1].split(">", 1)[0]
