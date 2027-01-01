"""The page of one artwork: opened from the grid of Your artwork, and back to it (docs/using.md)."""

import base64
import html
import re

import pytest

from art_frames.web import create_app

PASSWORD = "artwork-page-test-password"
AUTH = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}


@pytest.fixture
def site(tmp_path, image_bytes):
    app = create_app(tmp_path, password=PASSWORD, testing=True)
    library = app.extensions["library"]
    mine = library.add(image_bytes, title="Mine")
    found = library.add(image_bytes, title="Found", source="met", source_id="1", kind="discovery")
    shelf = library.add_collection("Ma galerie")
    library.add_to_collection(shelf, [mine])
    return app.test_client(), library, mine, found, shelf


def read(client, path):
    response = client.get(path, headers=AUTH)
    assert response.status_code == 200, response.text
    return html.unescape(response.text)


def post(client, path, data):
    client.get("/", headers=AUTH)
    with client.session_transaction() as session:
        token = session["csrf"]
    response = client.post(path, headers=AUTH, data={"csrf": token, **data})
    assert response.status_code == 302, response.text
    return response.headers["Location"]


def back(page):
    return re.search(r'href="([^"]+)" data-back', page).group(1)


def test_a_picture_of_the_grid_opens_its_page_and_back_returns_to_the_same_collection(site):
    client, _, mine, _, shelf = site
    grid = read(client, f"/gallery?collection={shelf}")
    link = re.search(r'<a class="tile-link" href="([^"]+)"', grid).group(1)
    assert link.startswith(f"/artwork/{mine}?") and f"collection={shelf}" in link
    assert f"/artwork/{mine}/tile.jpg" in grid
    assert client.get(f"/artwork/{mine}/tile.jpg", headers=AUTH).status_code == 200
    address = back(read(client, link))
    assert f"collection={shelf}" in address and address.endswith(f"#art-{mine}")


def test_the_page_has_every_action_of_a_kept_work_and_of_a_discovery(site):
    client, _, mine, found, _ = site
    page = read(client, f"/artwork/{mine}")
    for action in ("/screen/show-artwork", f"/radio?artwork={mine}", f"/artwork/{mine}?", "/playlists/works",
                   "/collections/works", "/remove", "/gallery/delete", 'name="selected"', 'name="zoom"',
                   'name="mat_width"', 'class="art-fold rights"'):
        assert action in page, action
    assert "/keep" not in page
    page = read(client, f"/artwork/{found}")
    for action in ("/screen/show-artwork", f"/radio?artwork={found}", f"/artwork/{found}/keep",
                   f"/artwork/{found}/reject", 'name="selected"', 'name="zoom"'):
        assert action in page, action
    assert "/gallery/delete" not in page and "view=discoveries" in back(page)


def test_actions_of_the_page_stay_on_it(site):
    client, library, mine, found, shelf = site
    here = {"back": f"artwork:{mine}", "artwork": mine}
    for path, data in ((f"/collections/{shelf}/remove", here), ("/collections/works", {**here, "collection": shelf}),
                       ("/playlists/works", {**here, "do": "create", "playlist_name": "Noël"}),
                       (f"/artwork/{mine}", {**here, "fit": "crop", "selected": "on"})):
        location = post(client, f"{path}?collection={shelf}", data)
        assert location.startswith(f"/artwork/{mine}?") and f"collection={shelf}" in location, path
    assert library.get(mine)["fit"] == "crop" and library.playlists()[0]["works"] == [mine]
    page = read(client, location)
    assert "Noël" in page and "Ma galerie" in page
    location = post(client, f"/artwork/{found}/keep?view=discoveries", {"back": f"artwork:{found}"})
    assert location.startswith(f"/artwork/{found}?") and library.get(found)["kind"] == "selection"
    assert "view=discoveries" in back(read(client, location))


def test_deleting_from_the_page_returns_to_its_grid(site):
    client, _, mine, _, shelf = site
    location = post(client, f"/gallery/delete?collection={shelf}",
                    {"back": f"artwork:{mine}", "artwork": mine, "confirmed": "1"})
    assert location.startswith("/gallery?") and f"collection={shelf}" in location
    assert "1 work deleted." in read(client, location)


def test_a_work_removed_meanwhile_returns_to_the_grid_with_a_message(site):
    client, library, mine, _, shelf = site
    library.delete(mine)
    response = client.get(f"/artwork/{mine}?collection={shelf}", headers=AUTH)
    assert response.status_code == 302 and f"collection={shelf}" in response.headers["Location"]
    assert "Artwork was not found" in read(client, response.headers["Location"])
