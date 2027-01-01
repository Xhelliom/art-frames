"""Import many images at once into Your artwork: several files, a duplicate, an image too small. No network."""

import base64
import io

import pytest
from PIL import Image

from art_frames.web import create_app

PASSWORD = "correct horse battery"
AUTH = {"Authorization": "Basic " + base64.b64encode(f"dayframe:{PASSWORD}".encode()).decode()}
FRENCH = {"Accept-Language": "fr-CH,fr;q=0.9"}


def picture(color, size=(3840, 2160), fmt="JPEG"):
    output = io.BytesIO()
    Image.new("RGB", size, color).save(output, fmt)
    return output.getvalue()


@pytest.fixture
def app(tmp_path):
    return create_app(tmp_path, password=PASSWORD, testing=True)


@pytest.fixture
def client(app):
    return app.test_client()


def send(client, files, headers=None, **fields):
    client.get("/", headers=AUTH)
    with client.session_transaction() as session:
        token = session["csrf"]
    data = {"csrf": token, "images": [(io.BytesIO(body), name) for name, body in files], **fields}
    return client.post("/gallery/import", headers={**AUTH, **(headers or {})}, data=data)


def stored(app):
    return app.extensions["library"].all()


def test_several_files_are_imported_with_a_title_from_the_file_name(app, client):
    files = [("Blue_hour-over-the-bay.jpg", picture("#123456")), ("green.png", picture("#225522", fmt="PNG")),
             ("sand.webp", picture("#ccaa66", fmt="WEBP"))]
    response = send(client, files, headers={"Accept": "application/json"})
    assert response.get_json()["results"] == [
        {"name": name, "status": "imported"} for name, _body in files]
    art = {item["title"]: item for item in stored(app)}
    assert set(art) == {"Blue hour over the bay", "green", "sand"}
    assert {item["source"] for item in art.values()} == {"import"}
    assert {item["kind"] for item in art.values()} == {"selection"}


def test_the_same_picture_twice_is_a_duplicate_even_under_another_name(app, client):
    body = picture("#123456")
    assert send(client, [("one.jpg", body)], headers={"Accept": "application/json"}).get_json()["results"][0][
        "status"] == "imported"
    again = send(client, [("copy of one.jpg", body)], headers={"Accept": "application/json"})
    assert again.get_json()["results"] == [{"name": "copy of one.jpg", "status": "duplicate"}]
    assert len(stored(app)) == 1


def test_an_image_under_3840_pixels_is_skipped_unless_the_box_is_ticked(app, client):
    small = picture("#aa0000", size=(3000, 1688))
    skipped = send(client, [("small.jpg", small)], headers={"Accept": "application/json"})
    assert skipped.get_json()["results"] == [{"name": "small.jpg", "status": "small"}]
    assert stored(app) == []
    forced = send(client, [("small.jpg", small)], headers={"Accept": "application/json"}, force="1")
    assert forced.get_json()["results"] == [{"name": "small.jpg", "status": "imported"}]
    assert len(stored(app)) == 1


def test_a_portrait_image_counts_by_its_long_side(app, client):
    tall = picture("#0000aa", size=(2160, 3840))
    assert send(client, [("tall.jpg", tall)], headers={"Accept": "application/json"}).get_json()["results"][0][
        "status"] == "imported"


def test_something_that_is_not_an_image_fails_alone(app, client):
    files = [("notes.jpg", b"not an image"), ("ok.jpg", picture("#123456"))]
    results = send(client, files, headers={"Accept": "application/json"}).get_json()["results"]
    assert [item["status"] for item in results] == ["failed", "imported"]


def test_without_javascript_the_page_comes_back_with_the_summary(app, client):
    small = picture("#aa0000", size=(3000, 1688))
    first = picture("#123456")
    send(client, [("seen.jpg", first)])
    response = send(client, [("a.jpg", picture("#111111")), ("b.jpg", picture("#222222")), ("seen.jpg", first),
                             ("tiny.jpg", small)])
    assert response.status_code == 302
    text = client.get(response.headers["Location"], headers=AUTH).text
    assert "2 imported, 1 skipped (too small), 1 already in your artwork" in text


def test_the_summary_in_french(client):
    text = client.get("/gallery/import/summary?imported=24&small=2&duplicate=1", headers={**AUTH, **FRENCH}).get_json()["text"]
    assert text == "24 importées, 2 écartées (trop petites), 1 déjà présente"


def test_the_summary_leaves_out_what_is_zero(client):
    assert client.get("/gallery/import/summary?imported=1&failed=1", headers=AUTH).get_json()["text"] == (
        "1 imported, 1 could not be read")


def test_the_gallery_offers_the_bulk_import(client):
    text = client.get("/gallery", headers=AUTH).text
    assert 'name="images"' in text and "webkitdirectory" in text and 'name="force"' in text
