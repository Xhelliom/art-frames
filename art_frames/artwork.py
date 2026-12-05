"""The built-in Artwork: the day's artwork for one TV, full frame, composed in this process.

prepare() gets the next one ready when it comes from a saved search.

It needs no website app and no renderer. The picture is the one the Artwork page previews and an
artwork layout gets as `art.image`: the library's 3840×2160 framing of the piece (fit, zoom, focal point,
mat width and color), or the same framing without the mat on a TV set to never show mats. The library
rebuilds a missing framing from the original. Without
included artwork, or with daily artwork turned off, it shows a calm placeholder with one short line.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
from datetime import datetime, timedelta
from http.client import HTTPException
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, UnidentifiedImageError

from . import providers
from .i18n import household_text
from .ipc import JPEG_QUALITY
from .library import SIZE
from .network import FetchError
from .search import saved_filters
from .site import art_period, next_art_start

log = logging.getLogger(__name__)
SELECTION = "selection"  # My selection among cfg.art.daily_sources; the others are saved searches
LEAD = timedelta(hours=3)  # how long before a change its new work is made ready
RETRY = timedelta(minutes=30)  # before a preparation that failed is tried again
# Change it when the picture for the same settings changes, so each TV gets the new one.
VERSION = 1
FONT = Path(__file__).parent / "fonts" / "Inter-Regular.ttf"
PLACEHOLDER_BACKGROUND, PLACEHOLDER_TEXT = "#ece8e0", "#6f6a60"


def N_(text):
    """Mark a line that is translated when the frame is drawn, in the household's language."""
    return text


EMPTY = N_("Add artwork in Art Frames to show it here.")
OFF = N_("Turn on daily artwork in Art Frames to show it here.")


def todays(cfg, library, now):
    """The current period's artwork row for this TV (a DisplayLibrary picks per TV), or None: none included, or turned off."""
    if not cfg.art.enabled:
        return None
    return library.choose(art_period(cfg, now), cfg.art.order)


def prepare(cfg, library, searcher, now):
    """From LEAD before the next change, give that change its source, the checked ones taking turns, and for a
    saved search make one new work ready: imported and framed as a discovery. A change gets at most one.
    Until it is ready, and when it cannot be, the change takes a work of My selection (Library.choose).
    """
    if not (cfg.art.enabled and cfg.tv.ip):
        return
    start = next_art_start(cfg, now)
    if start - now.replace(tzinfo=None) > LEAD:
        return
    day = art_period(cfg, start)
    saved = {item["id"] for item in library.searches()}
    checked = [source for source in cfg.art.daily_sources if source == SELECTION or source in saved]
    turn = library.art_turn(day)
    if turn and (turn["done"] or turn["source"] in checked
                 and now - datetime.fromisoformat(turn["tried_at"]) < RETRY):
        return
    if not saved.intersection(checked) or library.is_chosen(day):
        return
    if turn and turn["source"] in checked:
        source = turn["source"]
    else:
        previous = library.previous_art_source(day)
        source = checked[(checked.index(previous) + 1) % len(checked) if previous in checked else 0]
    if source == SELECTION:
        library.set_art_turn(day, source, done=True)
        return
    # A work made ready for a day that never showed it serves first: no other is imported meanwhile.
    art_id = library.unshown_discovery(source, art_period(cfg, now)) or _discover(cfg, library, searcher, source)
    library.set_art_turn(day, source, artwork_id=art_id, done=art_id is not None, tried_at=now.isoformat())


def _discover(cfg, library, searcher, search_id):
    """Import the saved search's next work as a discovery. Returns its ID, or None for now."""
    item = None
    try:
        item = searcher.next_candidate(library, search_id, cfg.art.sources)
        if item is None:
            return None
        content = saved_filters(library.get_search(search_id)).content
        return providers.import_discovery(library, item["source"], item["source_id"], content, search_id=search_id)
    except Exception as error:  # whatever a museum or a picture does, My selection still shows
        log.warning("A new work could not be prepared: %s", type(error).__name__)
        if item and not _passing(error):
            library.mark_seen(item["source"], item["source_id"])  # it would fail again: go on to the next
        return None


def _passing(error):
    """Whether the same work may well be imported later: the network, the disk or the museum's server."""
    if isinstance(error, FetchError):
        return error.status is not None and (error.status in (403, 429) or error.status >= 500)
    return isinstance(error, (OSError, HTTPException)) and not isinstance(error, UnidentifiedImageError)


def piece(cfg, library, now, art_id=None):
    """The artwork row to show: the chosen piece `art_id`, even with daily artwork off, else the day's."""
    return library.get(art_id) if art_id else todays(cfg, library, now)


def revision(cfg, library, now, art_id=None):
    """The picture's revision: it changes only with the piece, its framing, the TV's mats or the art switch."""
    art = piece(cfg, library, now, art_id)
    data = {"kind": "artwork", "version": VERSION, "enabled": cfg.art.enabled, "mats": cfg.mats,
            "art": art["id"] if art else None,
            "framing": library.state("art_revision:" + art["id"], 0) if art else None}
    if art is None and household_text(EMPTY, cfg.language) != EMPTY:
        data["language"] = cfg.language  # the plain frame's line; English revisions stay as they were
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def compose(cfg, library, now, art_id=None):
    """The JPEG bytes the TV shows: 3840×2160. A chosen piece (`art_id`) that cannot be read raises."""
    art = piece(cfg, library, now, art_id)
    if art is None:
        return placeholder(household_text(OFF if not cfg.art.enabled else EMPTY, cfg.language))
    try:
        _, image, _ = library.presentation(art["id"], mat=cfg.mats != "never")
    except OSError:
        if art_id:
            raise  # a plain frame is not the piece that was asked for
        # The stored original is gone too: show the calm frame, not an error on every pass.
        return placeholder(household_text(EMPTY, cfg.language))
    return image


def placeholder(line):
    """A calm, plain frame with one short line in the middle."""
    canvas = Image.new("RGB", SIZE, PLACEHOLDER_BACKGROUND)
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.truetype(str(FONT), 64)
    except OSError:
        font = ImageFont.load_default()
    draw.text((SIZE[0] // 2, SIZE[1] // 2), line, fill=PLACEHOLDER_TEXT, font=font, anchor="mm")
    return _jpeg(canvas)


def _jpeg(image):
    output = io.BytesIO()
    image.save(output, "JPEG", quality=JPEG_QUALITY, optimize=True)
    return output.getvalue()
