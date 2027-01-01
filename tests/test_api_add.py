"""POST /api/v1/artworks (api_web.py): add an image to Your artwork."""

import io
import sqlite3

import pytest
from PIL import Image

from art_frames.web import create_app

ARTWORKS = "/api/v1/artworks"


@pytest.fixture
def app(tmp_path):
    return create_app(tmp_path / "data", password="a-long-test-password-not-a-real-secret", testing=True)


@pytest.fixture
def api(app):
    client = app.test_client()
    client.environ_base["HTTP_AUTHORIZATION"] = "Bearer " + app.extensions["auth"].devices.create("Catalog")
    return client


def picture(kind="PNG", size=(600, 400)):
    stream = io.BytesIO()
    Image.new("RGB", size, "#668877").save(stream, kind)
    return stream.getvalue()


def send(client, data=None, **fields):
    form = {"title": "The harbour", "artist": "Claude Monet", "external_id": "catalog:1", **fields}
    form = {key: value for key, value in form.items() if value is not None}
    return client.post(ARTWORKS, data={**form, "image": (io.BytesIO(picture() if data is None else data), "a.png")})


def works(app):
    return app.extensions["library"].all()


@pytest.mark.parametrize("kind", ["PNG", "JPEG", "WEBP"])
def test_an_image_appears_in_your_artwork_with_its_title_and_artist(app, api, kind):
    response = send(api, picture(kind))
    assert response.status_code == 201 and response.json["status"] == "added"
    piece = response.json["artwork"]
    assert (piece["title"], piece["artist"]) == ("The harbour", "Claude Monet")
    assert api.get(ARTWORKS).json["artworks"] == [piece]
    assert api.get(piece["tile_url"]).mimetype == "image/jpeg"
    browser = app.test_client()
    page = browser.get("/gallery", auth=("art-frames", "a-long-test-password-not-a-real-secret"))
    assert page.status_code == 200 and "The harbour" in page.text
    sheet = browser.get(f"/artwork/{piece['id']}", auth=("art-frames", "a-long-test-password-not-a-real-secret"))
    assert "Claude Monet" in sheet.text


def test_the_same_external_id_makes_no_duplicate(app, api):
    first = send(api).json["artwork"]
    again = send(api, title="Another title")
    assert again.status_code == 200
    assert again.json == {"status": "exists", "artwork": first}
    assert len(works(app)) == 1
    assert send(api, external_id="catalog:2").status_code == 201


def test_the_same_external_id_sent_twice_at_once_makes_no_duplicate(app, api, monkeypatch):
    library = app.extensions["library"]
    add = library.add

    def beaten(*args, **words):
        add(*args, **words)  # the other request
        raise sqlite3.IntegrityError("UNIQUE constraint failed")

    monkeypatch.setattr(library, "add", beaten)
    response = send(api)
    assert response.status_code == 200 and response.json["status"] == "exists"
    assert len(works(app)) == 1


def filed(app):
    """{collection name: [artwork IDs]}"""
    library = app.extensions["library"]
    return {row["name"]: [art["id"] for art in library.collection_works(row["id"])] for row in library.collections()}


def test_the_collection_is_created_then_reused(app, api):
    first = send(api, collection="  Ma   galerie ")
    second = send(api, collection="MA GALERIE", external_id="catalog:2")
    assert first.status_code == second.status_code == 201
    assert list(filed(app)) == ["Ma galerie"]
    assert set(filed(app)["Ma galerie"]) == {first.json["artwork"]["id"], second.json["artwork"]["id"]}


def test_a_renamed_collection_is_found_by_its_key(app, api):
    library = app.extensions["library"]
    send(api, collection="Ma galerie")
    library.rename_collection(library.collections()[0]["id"], "Mes trouvailles")
    send(api, collection="Ma galerie", external_id="catalog:2")
    assert {name: len(ids) for name, ids in filed(app).items()} == {"Mes trouvailles": 2}


def test_sending_again_files_once_and_keeps_the_other_collections(app, api):
    art_id = send(api).json["artwork"]["id"]  # known before it has a collection
    assert filed(app) == {}
    for name in ("Ma galerie", "Ma galerie", "Bord de mer", None, " "):
        again = send(api, collection=name)
        assert again.status_code == 200 and again.json["artwork"]["id"] == art_id
    assert filed(app) == {"Ma galerie": [art_id], "Bord de mer": [art_id]}
    assert len(works(app)) == 1


def test_a_refused_image_creates_no_collection(app, api):
    assert send(api, b"nope", collection="Ma galerie").status_code == 415
    response = send(api, collection="x" * 81)
    assert response.status_code == 400 and response.json["status"] == "bad-collection"
    assert response.json["message"] == "Give the collection a name up to 80 characters"
    assert filed(app) == {} and not works(app)


def test_a_missing_or_wrong_token_is_refused_with_a_message(app):
    client = app.test_client()
    for headers in ({}, {"Authorization": "Bearer wrong"}):
        client.environ_base.pop("HTTP_AUTHORIZATION", None)
        response = client.post(ARTWORKS, data={"title": "x"}, headers=headers)
        assert response.status_code == 401
        assert response.json["status"] == "signed-out" and "token" in response.json["message"]
    assert not works(app)


@pytest.mark.parametrize("data", [b"", b"not an image", picture("GIF"), picture()[:-60], picture("JPEG")[:700]])
def test_a_file_that_is_not_a_whole_image_is_refused(app, api, data):
    response = send(api, data)
    assert response.status_code == 415
    assert response.json == {"status": "bad-image", "message": "Upload a JPEG, PNG, or WebP image"}
    assert not works(app)


def test_a_file_over_25_mb_is_refused(app, api):
    response = send(api, b"\0" * 25_000_001)
    assert response.status_code == 413
    assert response.json == {"status": "too-large", "message": "Upload an image smaller than 25 MB."}
    assert not works(app)


@pytest.mark.parametrize("limit", [200_000, 100_000])  # just over the limit, and over Pillow's own (twice it)
def test_an_image_with_too_many_pixels_is_refused(app, api, monkeypatch, limit):
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", limit)
    response = send(api)
    assert response.status_code == 413
    assert response.json == {"status": "too-many-pixels", "message": "Image exceeds the 40 megapixel limit"}
    assert not works(app)


def test_a_full_disk_is_not_called_a_bad_image(app, api, monkeypatch):
    def full(*args, **words):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(app.extensions["library"], "add", full)
    with pytest.raises(OSError, match="No space"):
        send(api)


@pytest.mark.parametrize("fields, status", [
    ({"title": None}, "bad-title"), ({"title": "  "}, "bad-title"), ({"title": "x" * 301}, "bad-title"),
    ({"artist": "x" * 301}, "bad-artist"),
    ({"external_id": None}, "bad-external-id"), ({"external_id": "x" * 301}, "bad-external-id"),
])
def test_a_wrong_field_is_named(app, api, fields, status):
    response = send(api, **fields)
    assert response.status_code == 400
    assert response.json["status"] == status and response.json["message"]
    assert not works(app)


def test_the_artist_is_optional_and_the_image_is_not(app, api):
    assert send(api, artist=None).json["artwork"]["artist"] == ""
    response = api.post(ARTWORKS, data={"title": "x", "external_id": "y"})
    assert response.status_code == 400 and response.json["status"] == "no-image"


def test_the_messages_follow_the_household_language(api):
    api.environ_base["HTTP_ACCEPT_LANGUAGE"] = "fr"
    assert send(api, b"nope").json["message"] == "Envoyez une image JPEG, PNG ou WebP"
    assert send(api, external_id="").json["message"] == "Donnez à l’image un external_id de 300 caractères au plus"
