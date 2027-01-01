"""The household's default framing: whole artwork, fill the screen, or fill when little is cut (15 %)."""

import html
import io
import re

import pytest
from PIL import Image
from test_controller import at
from test_web import PASSWORD, auth, csrf

from art_frames import artwork
from art_frames.config import Config
from art_frames.library import SIZE
from art_frames.web import create_app

RED = (200, 30, 30)
BARS = (0xE9, 0xE2, 0xD7)


def png(size, color=RED):
    stream = io.BytesIO()
    Image.new("RGB", size, color).save(stream, "PNG")
    return stream.getvalue()


def shown(library, art_id):
    with Image.open(io.BytesIO(library.presentation(art_id)[1])) as image:
        return image.convert("RGB")


def bars(image):
    """True when the left edge of the screen is the mat colour, as for a whole artwork with bands."""
    return all(abs(a - b) < 12 for a, b in zip(image.getpixel((4, SIZE[1] // 2)), BARS, strict=True))


def test_the_default_is_the_whole_artwork(library):
    assert library.default_fit() == "whole"
    art = library.add(png((600, 600)), title="Square")
    assert bars(shown(library, art))


def test_an_unknown_default_is_refused(library):
    with pytest.raises(ValueError):
        library.set_default_fit("stretch")
    assert library.default_fit() == "whole"


def test_fill_crops_to_the_screen_without_bands(library):
    library.set_default_fit("fill")
    art = library.add(png((600, 600)), title="Square")
    image = shown(library, art)
    assert image.size == SIZE and not bars(image)
    assert library.get(art)["fit_manual"] == 0


def test_fill_never_stretches(library):
    """A 2:1 picture with a blue stripe near its right side is cut (full height kept, uniform scale), never squeezed."""
    library.set_default_fit("fill")
    picture = Image.new("RGB", (800, 400), RED)
    picture.paste(Image.new("RGB", (20, 400), (0, 0, 255)), (700, 0))  # stripe over source x 700..720
    stream = io.BytesIO()
    picture.save(stream, "PNG")
    image = shown(library, library.add(stream.getvalue(), title="Stripe"))
    assert image.size == SIZE
    # Uniform scale to the full height: the screen shows source x from (800 - 400*W/H)/2 over 400*W/H pixels.
    visible = 400 * SIZE[0] / SIZE[1]
    left = (800 - visible) / 2

    def column(source_x):
        return round((source_x - left) / visible * SIZE[0])

    y = SIZE[1] // 2
    assert image.getpixel((column(710), y))[2] > 150 > image.getpixel((column(710), y))[0]  # stripe where cropping puts it
    # Stretching 800 px over the whole width would put it at 710/800 of the width instead.
    stretched = round(710 / 800 * SIZE[0])
    assert abs(stretched - column(710)) > 30
    assert image.getpixel((stretched, y))[0] > 150  # red there, not blue
    assert image.getpixel((column(690), y))[0] > 150 and image.getpixel((column(730), y))[0] > 150


@pytest.mark.parametrize(("size", "filled"), [
    ((1600, 900), True),    # exactly the screen: nothing cut
    ((1600, 1000), True),   # 16:10 cuts 10 %
    ((1600, 960), True),    # cuts 6.25 % ... still under the limit
    ((1600, 1100), False),  # cuts 18.2 %
    ((400, 600), False),    # a portrait would be cut in two
])
def test_fill_if_little_fills_up_to_15_percent_of_cut(library, size, filled):
    library.set_default_fit("fill_little")
    art = library.add(png(size), title="Piece")
    assert bars(shown(library, art)) is (not filled)


def test_the_limit_is_15_percent_of_the_picture(library):
    library.set_default_fit("fill_little")
    just_under = library.add(png((1600, 1060)), title="Under", source_id="a")  # cuts 15.1 %? see below
    # 16:9 against 1600x1060: image aspect 1.509, cut = 1 - 1.509/1.778 = 15.1 % -> whole
    assert bars(shown(library, just_under))
    within = library.add(png((1600, 1050)), title="Within", source_id="b")  # 1.524 -> 14.3 % -> fill
    assert not bars(shown(library, within))


def test_the_default_reaches_artworks_already_there_and_is_lazy(library):
    art = library.add(png((600, 600)), title="Square")
    other = library.add(png((600, 600)), title="Other", source_id="o")
    assert bars(shown(library, art))
    library.set_default_fit("fill")
    assert not bars(shown(library, art))  # recomputed when shown
    # Not all at once: the other picture was not touched until someone looks at it.
    with Image.open(library.path_for(other, "display")) as stored:
        assert bars(stored.convert("RGB"))
    assert not bars(shown(library, other))
    library.set_default_fit("whole")
    assert bars(shown(library, art))


def test_the_tv_picture_changes_with_the_default(library):
    art = library.add(png((600, 600)), title="Square")
    cfg = Config()
    before = artwork.revision(cfg, library, at("08:00"))
    library.set_default_fit("fill")
    assert artwork.revision(cfg, library, at("08:00")) != before
    library.set_default_fit("whole")
    assert artwork.revision(cfg, library, at("08:00")) == before
    assert art


def test_a_framing_set_by_hand_is_never_overwritten(library):
    art = library.add(png((600, 600)), title="Square")
    library.update(art, selected=True, fit="contain", x=0.3, y=0.5, zoom=1.2)
    assert library.get(art)["fit_manual"] == 1
    for default in ("fill", "fill_little", "whole"):
        library.set_default_fit(default)
        assert bars(shown(library, art)) or default != "whole"
        art_row = library.get(art)
        assert (art_row["fit"], art_row["focal_x"], art_row["zoom"]) == ("contain", 0.3, 1.2)
    library.set_default_fit("fill")
    # "contain" chosen by hand stays whole although the default fills: the bands are there.
    library.update(art, selected=True, fit="contain", x=0.5, y=0.5, zoom=1.0)
    assert bars(shown(library, art))


def test_saving_without_changing_the_framing_does_not_make_it_manual(library):
    library.set_default_fit("fill")
    art = library.add(png((600, 600)), title="Square")
    # The form posts what it shows: the effective framing.
    library.update(art, selected=False, fit="crop", x=0.5, y=0.5, zoom=1.0)
    assert library.get(art)["fit_manual"] == 0
    library.set_default_fit("whole")
    assert bars(shown(library, art))


def test_artworks_framed_before_the_setting_existed_keep_their_framing(tmp_path):
    from art_frames.library import Library

    library = Library(tmp_path)
    art = library.add(png((600, 600)), title="Old")
    with library.connection() as db:
        db.execute("UPDATE artwork SET fit='crop', focal_x=0.2 WHERE id=?", (art,))
        db.execute("ALTER TABLE artwork DROP COLUMN fit_manual")
    reopened = Library(tmp_path)
    assert reopened.get(art)["fit_manual"] == 1  # set by hand: kept
    fresh = reopened.add(png((600, 600)), title="Plain", source_id="p")
    assert reopened.get(fresh)["fit_manual"] == 0


def test_a_mat_stays_around_a_whole_artwork(library):
    art = library.add(png((600, 600)), title="Square")
    library.update(art, selected=True, fit="contain", x=0.5, y=0.5, mat_width=0.05, mat_color="#202020")
    library.set_default_fit("fill")
    image = shown(library, art)
    assert all(abs(a - b) < 12 for a, b in zip(image.getpixel((5, 5)), (0x20, 0x20, 0x20), strict=True))


# The household card

def card(client, headers=None):
    text = client.get("/household", headers={**auth(), **(headers or {})}).text
    return html.unescape(re.search(r'<section class="card settings-panel" id="framing".*?</section>', text, re.S).group(0))


def test_the_household_card_saves_the_choice_and_shows_two_thumbnails(tmp_path):
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    client = app.test_client()
    page = card(client)
    for value in ("whole", "fill", "fill_little"):
        assert f'value="{value}"' in page
    assert re.search(r'value="whole"[^>]*checked', page)
    assert page.count('class="fit-thumb') == 2
    response = client.post("/household/framing", headers=auth(),
                           data={"csrf": csrf(client), "default_fit": "fill_little"}, follow_redirects=True)
    assert response.status_code == 200
    assert re.search(r'value="fill_little"[^>]*checked', card(client))


def test_the_household_card_refuses_an_unknown_choice(tmp_path):
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    client = app.test_client()
    client.post("/household/framing", headers=auth(), data={"csrf": csrf(client), "default_fit": "stretch"})
    assert re.search(r'value="whole"[^>]*checked', card(client))


def test_the_card_is_translated(tmp_path):
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    page = card(app.test_client(), {"Accept-Language": "fr-CH,fr;q=0.9"})
    for text in ("Cadrage par défaut", "Œuvre entière", "Remplir l’écran"):
        assert text in page


def test_the_gallery_offers_the_framing_an_artwork_is_shown_with(tmp_path):
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    client = app.test_client()
    art_id = app.extensions["library"].add(png((600, 600)), title="Square")
    app.extensions["library"].set_default_fit("fill")
    text = client.get(f"/artwork/{art_id}", headers=auth()).text
    assert re.search(r'<option value="crop"\s+selected', text)
