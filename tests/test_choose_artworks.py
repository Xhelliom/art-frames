"""Your artwork, choosing several works: "Choose", its bar and panels, with and without JavaScript (docs/using.md)."""

import base64
import html
import os
import re
import threading

import pytest
from werkzeug.serving import WSGIRequestHandler, make_server

from art_frames.web import create_app

PASSWORD = "choose-artworks-test-password"
AUTH = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}


@pytest.fixture
def site(tmp_path, image_bytes):
    app = create_app(tmp_path, password=PASSWORD, testing=True)
    library = app.extensions["library"]
    works = [library.add(image_bytes, title=f"Piece {n}") for n in range(8)]
    return app, library, works


def read(client, path):
    response = client.get(path, headers=AUTH)
    assert response.status_code == 200, response.text
    return html.unescape(response.text)


def post(client, path, data):
    client.get("/", headers=AUTH)
    with client.session_transaction() as session:
        token = session["csrf"]
    return client.post(path, headers=AUTH, data={"csrf": token, "back": "gallery", **data})


def mode(page):
    return 'class="gallery-page choosing"' in page


def test_choose_is_a_link_to_the_same_page_with_the_boxes_and_the_bar(site):
    app, library, works = site
    client = app.test_client()
    page = read(client, "/gallery")
    assert not mode(page) and 'href="/gallery?choose=1' in page
    page = read(client, "/gallery?choose=1")
    assert mode(page) and page.count('name="artwork"') == 8 and 'href="/gallery?choose=1' in page
    every = re.search(r'href="([^"]+)" data-choose-all', page).group(1)
    assert read(client, every).count('form="playlist-pick" checked') == 8
    assert "data-choose" not in read(client, "/gallery?view=discoveries&choose=1")


def test_a_playlist_of_the_panel_takes_the_chosen_works_which_stay_chosen(site):
    app, library, works = site
    client = app.test_client()
    playlist, shelf = library.add_playlist("Noël"), library.add_collection("Ma galerie")
    library.add_to_collection(shelf, works[:2])
    page = read(client, "/gallery?choose=1")
    assert f'name="playlist" value="{playlist}"' in page and f'name="collection" value="{shelf}"' in page
    assert "0 artworks" in page and "2 artworks" in page  # the count beside each name
    # A panel's row sends the playlist alone, with no "do".
    response = post(client, f"/playlists/works?collection={shelf}", {"playlist": playlist, "artwork": works[:2]})
    assert response.headers["Location"].startswith("/gallery?") and f"collection={shelf}" in response.headers["Location"]
    page = read(client, response.headers["Location"])
    assert mode(page) and page.count('form="playlist-pick" checked') == 2
    assert set(library.get_playlist(playlist)["works"]) == set(works[:2])
    response = post(client, "/playlists/works", {"do": "create", "playlist_name": "Fleurs", "artwork": works[:3]})
    assert read(client, response.headers["Location"]).count('form="playlist-pick" checked') == 3
    assert [len(item["works"]) for item in library.playlists()] == [2, 3]


@pytest.mark.parametrize("path", ["/playlists/works", "/collections/works", "/gallery/delete"])
def test_with_nothing_chosen_the_mode_stays(site, path):
    app, library, works = site
    client = app.test_client()
    page = read(client, post(client, path, {}).headers["Location"])
    assert mode(page) and "Check at least one work." in page


def test_in_a_browser_back_closes_the_panel_then_the_mode(site):
    if os.environ.get("DAYFRAME_TEST_RENDER") != "1":
        pytest.skip("set DAYFRAME_TEST_RENDER=1 with the renderer dependency and Chromium")
    from playwright.sync_api import sync_playwright

    app, library, works = site
    library.add_playlist("Noël")

    class Quiet(WSGIRequestHandler):
        def log_request(self, *args, **kwargs):
            pass

    server = make_server("127.0.0.1", 0, app, threaded=True, request_handler=Quiet)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    checked = "() => [...document.querySelectorAll('.tile-check input')].flatMap((box, n) => box.checked ? [n] : [])"
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(chromium_sandbox=True, executable_path=os.environ.get("ART_FRAMES_CHROMIUM"))
            context = browser.new_context(viewport={"width": 360, "height": 640}, has_touch=True, is_mobile=True, locale="en-US",
                                          extra_http_headers=AUTH)
            tab = context.new_page()
            errors = []
            tab.on("pageerror", lambda error: errors.append(str(error)))
            tab.goto(base + "/")
            tab.goto(base + "/gallery")
            bar, boxes = tab.locator(".choose-actions"), tab.locator(".tile-check")
            assert not bar.is_visible() and not boxes.first.is_visible()

            # A long press starts the mode with that work alone, and neither opens it nor shows a menu.
            box = tab.locator(".art-tile").nth(2).bounding_box()
            cdp = context.new_cdp_session(tab)
            cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": box["x"] + 40, "y": box["y"] + 20}]})
            bar.wait_for()
            cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            tab.wait_for_timeout(100)
            assert tab.evaluate(checked) == [2] and "/artwork/" not in tab.url
            tab.locator(".art-tile").nth(0).tap()
            assert tab.evaluate(checked) == [0, 2] and tab.locator(".choose-head h2").inner_text() == "2 chosen"

            # The last row stays above the bar, which is one line.
            tab.evaluate("scrollTo(0, document.body.scrollHeight)")
            last = tab.locator(".art-tile").last.bounding_box()
            assert last["y"] + last["height"] <= bar.bounding_box()["y"] and bar.bounding_box()["height"] < 80
            assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")

            panel = tab.locator('[data-sheet="playlist"] [data-sheet-panel]')
            tab.locator('[data-sheet="playlist"] > summary').tap()
            panel.wait_for()
            tab.go_back()
            panel.wait_for(state="hidden")
            assert bar.is_visible() and tab.evaluate(checked) == [0, 2]
            tab.go_back()
            bar.wait_for(state="hidden")
            assert tab.url.endswith("/gallery")

            # After a change, the works stay chosen and one Back still leaves the mode.
            tab.locator("[data-choose-start]").tap()
            tab.locator(".art-tile").nth(1).tap()
            tab.locator('[data-sheet="playlist"] > summary').tap()
            with tab.expect_navigation(url="**checked=*"):  # first a Back to the grid, then the answer
                tab.locator('button[name="playlist"]').tap()
            assert bar.is_visible() and tab.evaluate(checked) == [1]
            assert len(library.playlists()[0]["works"]) == 1
            tab.go_back()
            bar.wait_for(state="hidden")
            assert "/gallery" in tab.url and tab.evaluate(checked) == [] and not errors
            browser.close()
    finally:
        server.shutdown()
