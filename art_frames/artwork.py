"""The built-in Artwork: the day's artwork for one TV, full frame, composed in this process.

prepare() gets the next one ready when it comes from a saved search, checked itself or feeding a playlist, or from
the museum or the theme of Explorer that a playlist follows. Discovery's are close to the works the household keeps
(similar.py).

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
import secrets
import threading
from datetime import datetime, timedelta
from http.client import HTTPException
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, UnidentifiedImageError

from . import playlists, providers, similar
from .explorer.catalogue import is_feed
from .i18n import household_text
from .ipc import JPEG_QUALITY
from .library import SIZE
from .network import FetchError
from .playlists import DISCOVERY, RESERVED, SELECTION, WORKS
from .search import saved_filters
from .site import art_period, next_art_start

log = logging.getLogger(__name__)
LEAD = timedelta(hours=3)  # how long before a change its new work is made ready
RETRY = timedelta(minutes=30)  # before a preparation that failed is tried again
TRIES = 3  # works Discovery tries in a row, when a museum's record or picture turns out not to fit
MASTERPIECES = "collection:masterpieces"  # the feed of Explorer Discovery takes from while nothing is kept
# Why this TV's last try of Discovery brought nothing: "catalogue" (Explorer has gathered nothing yet), "close"
# (nothing new is close to the works kept) or "failed" (a museum did not answer); "" after a success.
DISCOVERY_MISS = "discovery_miss"
discovering = threading.Lock()  # "Show now", a radio and the scheduler never take the same work
# Change it when the picture for the same settings changes, so each TV gets the new one.
VERSION = 1
FONT = Path(__file__).parent / "fonts" / "Inter-Regular.ttf"
PLACEHOLDER_BACKGROUND, PLACEHOLDER_TEXT = "#ece8e0", "#6f6a60"


def N_(text):
    """Mark a line that is translated when the frame is drawn, in the household's language."""
    return text


EMPTY = N_("Add artwork in Art Frames to show it here.")
OFF = N_("Turn on artwork in Art Frames to show it here.")


def todays(cfg, library, now, playlist_id=None, source=None):
    """The current period's artwork row for this TV (a DisplayLibrary picks per TV), or None: none included, or turned off.
    With `playlist_id` (a playlist held on this TV) it is one of that playlist's works, as in a season,
    also with daily artwork off.
    With `source` (the Artwork block on the schedule) it is a work of My selection, of Discovery or of that playlist,
    whatever its dates, its switch or the TV's own sources. A deleted playlist is left aside."""
    if source and source not in RESERVED and not library.has_playlist(source):
        source = None
    if DISCOVERY in (playlist_id, not playlist_id and source):
        return library.choose((_hold_day if playlist_id else _block_day)(cfg, now, DISCOVERY), cfg.art.order, discovery=True)
    if playlist_id:
        # Under a key of its own: the held choice never becomes the period's own, so resuming (or the end
        # of the hold) leaves the automatic choice as it was.
        return library.choose(_hold_day(cfg, now, playlist_id), cfg.art.order, playlist=playlist_id, season=True)
    if source:
        playlist = None if source == SELECTION else source
        return library.choose(_block_day(cfg, now, source), cfg.art.order, playlist=playlist, season=bool(playlist))
    if not cfg.art.enabled:
        return None
    day = art_period(cfg, now)
    playing, season = playlists.source_of_day(cfg, library, day)
    if playing == DISCOVERY:
        return library.choose(day, cfg.art.order, discovery=True)
    return library.choose(day, cfg.art.order, playlist=None if playing == SELECTION else playing, season=season)


class NothingToDiscover(ValueError):
    """Discovery found no work, and there is no other to show in its place."""


def household_content(cfg):
    """The content filter of the Household settings."""
    return providers.ContentFilter(**{kind: frozenset(getattr(cfg.art, f"exclude_{kind}"))
                                      for kind in providers.WORK_TYPES})


def _block_day(cfg, now, source):
    """The key of a block's choice and of its turn: its own, so it never becomes the period's."""
    return f"block:{source}:{art_period(cfg, now)}"


def _hold_day(cfg, now, playlist_id):
    """The key of the choice of a playlist, or of Discovery, held on the TV."""
    return f"hold:{playlist_id}:{art_period(cfg, now)}"


def prepare(cfg, library, searcher, now, *, catalogue=None, hold=None):
    """From LEAD before the next change, give that change its source, the sources taking turns
    (playlists.sources), and for a saved search make one new work ready: imported and framed as a discovery.
    A playlist's own works (those of its collections too), its saved searches and the museums and themes
    it follows in Explorer's ``catalogue`` take turns too. A change gets at most one new work.
    A playlist that only a schedule block names gets the same, for its block.
    Until it is ready, and when it cannot be, Library.choose takes a work already there.

    Discovery also gets the work it lacks for the running change: it was switched on, placed or held since.
    ``hold`` is the TV's rotation.Hold, if any.
    """
    if not cfg.tv.ip:
        return
    _prepare_running(cfg, library, searcher, now, hold, catalogue)
    start = next_art_start(cfg, now)
    if start - now.replace(tzinfo=None) > LEAD:
        return
    checked = []
    if cfg.art.enabled:
        checked, season = playlists.sources(cfg, library, art_period(cfg, start))
        _prepare_rest(cfg, library, searcher, now, start, checked, season, catalogue)
    week = cfg.app_schedule.week
    named = dict.fromkeys(block.source for weekday in range(7) for block in week.day(weekday).blocks if block.source)
    for source in named:
        if source == DISCOVERY:  # a moment has a work of its own, also when Discovery plays the rest of the time
            _discover_for(cfg, library, searcher, _block_day(cfg, start, source), now, catalogue)
        if source in RESERVED or source in checked or not library.has_playlist(source):
            continue
        day = _block_day(cfg, start, source)
        turn = library.art_turn(day)
        if not (turn and _settled(turn, now)):
            _feed(cfg, library, searcher, source, day, turn, now, _block_day(cfg, now, source), catalogue)


def _prepare_running(cfg, library, searcher, now, hold, catalogue):
    """Discovery's work for the change that runs, and for the next one of a hold that lasts until then."""
    days = []
    if cfg.art.enabled:
        day = art_period(cfg, now)
        if playlists.source_of_day(cfg, library, day)[0] == DISCOVERY:
            days.append(day)
    minute = now.strftime("%H:%M")
    if any(block.source == DISCOVERY and block.end > minute for block in cfg.app_schedule.week.day(now.weekday()).blocks):
        days.append(_block_day(cfg, now, DISCOVERY))
    if hold and hold.playlist_id == DISCOVERY:
        days.append(_hold_day(cfg, now, DISCOVERY))
        start = next_art_start(cfg, now)
        if start - now.replace(tzinfo=None) <= LEAD and (
                hold.until is None or hold.until.astimezone(now.tzinfo).replace(tzinfo=None) > start):
            days.append(_hold_day(cfg, start, DISCOVERY))
    for day in days:
        _discover_for(cfg, library, searcher, day, now, catalogue)


def _discover_for(cfg, library, searcher, day, now, catalogue, *, again=False):
    """Give the turn ``day`` of Discovery its new work, unless it has it or the last try is too recent for another
    (``again`` tries anyway)."""
    with discovering:
        turn = library.art_turn(day)
        if turn and turn["source"] == DISCOVERY and (turn["done"] or not again and _settled(turn, now)):
            return
        art_id = library.spare_discovery(art_period(cfg, now)) or suggest(cfg, library, searcher, catalogue)
        library.set_art_turn(day, DISCOVERY, artwork_id=art_id, done=art_id is not None, tried_at=now.isoformat())


def discover_now(cfg, library, searcher, now, catalogue):
    """Make a work of Discovery ready to be held on this TV now. Without one, what Library.choose finds shows."""
    _discover_for(cfg, library, searcher, _hold_day(cfg, now, DISCOVERY), now, catalogue, again=True)


def refill(cfg, library, searcher, now, turns, catalogue):
    """Find another work of the same source for each of the running ``turns`` (Library.turns_of) whose work the
    household has just deleted. Without one, Library.choose takes a work already there."""
    for turn in turns:
        day, source, via = turn["day"], turn["source"], turn["via"]
        if day not in (art_period(cfg, now), _block_day(cfg, now, source), _hold_day(cfg, now, source)):
            continue
        library.set_art_turn(day, source, via=via)  # deleting its work left the turn done
        if source == DISCOVERY:
            _discover_for(cfg, library, searcher, day, now, catalogue, again=True)
            continue
        _feed(cfg, library, searcher, source, day, {"via": via}, now, day, catalogue)
        if library.art_turn(day)["artwork_id"]:
            library.drop_choice(day)  # a page may have chosen a stand-in meanwhile


def discovery_waits(cfg, library, now, *, held=False, block=False):
    """Whether another work stands in for Discovery's now, on the hold, in the block or in the rotation it plays in."""
    day = (_hold_day if held else _block_day)(cfg, now, DISCOVERY) if held or block else art_period(cfg, now)
    art = todays(cfg, library, now, DISCOVERY if held else None, DISCOVERY if block else None)
    turn = library.art_turn(day)
    return art is None or art["kind"] == "selection" and not (turn and turn["artwork_id"] == art["id"])


def suggest(cfg, library, searcher, catalogue):
    """Import a new work close to those the household keeps, with its reason, or a masterpiece while it keeps none.
    Returns its ID, or None for now: DISCOVERY_MISS then says why."""
    content, art_id, miss = household_content(cfg), None, "close"
    for _try in range(TRIES):
        item = None
        try:
            if catalogue is None:
                miss = "catalogue"
                break
            if any(art["kind"] == "selection" for art in library.all()):
                # Variety first. When it leaves nothing (few works kept, one artist), a close work still comes.
                for after in (library.suggested(), ()):
                    if found := similar.near(library, catalogue, cfg.art.sources, content=content, after=after,
                                             searcher=searcher):
                        item = found[0]
                        break
            else:
                item = catalogue.pick(MASTERPIECES, cfg.art.sources, library.is_new, content=content)
            if not item:
                miss = "close" if works_to_discover(cfg, catalogue) else "catalogue"
                break
            art_id = providers.import_discovery(library, item["source"], item["source_id"], content, search_id=DISCOVERY,
                                                reason=item.get("reason", "masterpiece"), close_to=item.get("start", ""))
            miss = ""
            break
        except Exception as error:  # whatever a museum or a picture does, My selection still shows
            log.warning("A new work could not be prepared for Discovery: %s", type(error).__name__)
            miss = "failed"
            if item is None or passing(error):
                break
            library.mark_seen(item["source"], item["source_id"])  # it would fail again: go on to the next
    library.set_state(DISCOVERY_MISS, miss)
    return art_id


def works_to_discover(cfg, catalogue):
    """How many works of Explorer's catalogue Discovery may take, with the museums and the filters of the household."""
    return catalogue.count(content=household_content(cfg), sources=cfg.art.sources, orientation="landscape",
                           described=True)


def _settled(turn, now):
    """Whether a turn needs nothing more now: it is done, or its preparation failed a moment ago."""
    return bool(turn["done"] or turn["tried_at"] and now - datetime.fromisoformat(turn["tried_at"]) < RETRY)


def _prepare_rest(cfg, library, searcher, now, start, checked, season, catalogue):
    """prepare() for the time outside the blocks that name a source."""
    day = art_period(cfg, start)
    turn = library.art_turn(day)
    current = turn if turn and turn["source"] in checked else None
    if current and _settled(current, now):
        return
    # A season takes over a day already chosen; any other source waits for a day without a work.
    if not set(checked) - {SELECTION} or not season and library.is_chosen(day):
        return
    source = current["source"] if current else playlists.following(checked, library.previous_art_source(day))
    if source == SELECTION:
        library.set_art_turn(day, source, done=True)
        return
    if source == DISCOVERY:
        _discover_for(cfg, library, searcher, day, now, catalogue)
        return
    _feed(cfg, library, searcher, source, day, current, now, art_period(cfg, now), catalogue)


def _feed(cfg, library, searcher, source, day, current, now, before, catalogue):
    """Give the turn ``day`` of a saved search or a playlist its work, a new one when its turn brings one.
    ``before`` is the running change's key: a discovery made ready before it and never shown serves first."""
    playlist = next((item for item in library.playlists() if item["id"] == source), None)
    via, search_id = None, source
    if playlist:
        own = any(art["kind"] == "selection" and art["selected"]
                  for art in map(library.get, playlist["works"]))
        turns = [WORKS] * own + playlist["searches"] + playlist["explorer"]
        if not turns:
            library.set_art_turn(day, source, done=True)
            return
        via = current["via"] if current and current["via"] in turns else None
        via = via or playlists.following(turns, library.previous_via(source, day))
        if via == WORKS:
            library.set_art_turn(day, source, via=via, done=True)
            return
        search_id = via
    # A work made ready for a day that never showed it serves first: no other is imported meanwhile.
    art_id = (library.unshown_discovery(search_id, before)
              or discover(cfg, library, searcher, search_id, playlist=bool(playlist), catalogue=catalogue))
    if playlist and art_id:
        library.add_to_playlist(source, [art_id])
    library.set_art_turn(day, source, via=via, artwork_id=art_id, done=art_id is not None,
                         tried_at=now.isoformat())


def discover(cfg, library, searcher, search_id, *, playlist=False, catalogue=None):
    """Import the saved search's next work as a discovery. Returns its ID, or None for now.
    For a playlist, it is a 4K work picked at random among the new results. ``search_id`` can also be a feed
    of Explorer (is_feed): the work is then picked at random in its ``catalogue``, without asking a museum
    for a list."""
    item = None
    try:
        if is_feed(search_id):
            content = household_content(cfg)
            item = catalogue and catalogue.pick(search_id, cfg.art.sources, library.is_new, content=content)
            if not item:
                return None
            return providers.import_discovery(library, item["source"], item["source_id"], content,
                                              search_id=search_id)
        options = {"uhd": True, "pick": secrets.choice} if playlist else {}
        item = searcher.next_candidate(library, search_id, cfg.art.sources, **options)
        if item is None:
            return None
        content = saved_filters(library.get_search(search_id)).content
        return providers.import_discovery(library, item["source"], item["source_id"], content, search_id=search_id)
    except Exception as error:  # whatever a museum or a picture does, My selection still shows
        log.warning("A new work could not be prepared: %s", type(error).__name__)
        if item and not passing(error):
            library.mark_seen(item["source"], item["source_id"])  # it would fail again: go on to the next
        return None


def passing(error):
    """Whether the same work may well be imported later: the network, the disk or the museum's server."""
    if isinstance(error, FetchError):
        return error.status is not None and (error.status in (403, 429) or error.status >= 500)
    return isinstance(error, (OSError, HTTPException)) and not isinstance(error, UnidentifiedImageError)


def piece(cfg, library, now, art_id=None, playlist_id=None, source=None):
    """The artwork row to show: the chosen piece `art_id`, even with daily artwork off, else a work of the
    held playlist, else one of the block's `source`, else the day's."""
    return library.get(art_id) if art_id else todays(cfg, library, now, playlist_id, source)


def revision(cfg, library, now, art_id=None, playlist_id=None, source=None):
    """The picture's revision: it changes only with the piece, its framing, the TV's mats or the art switch."""
    art = piece(cfg, library, now, art_id, playlist_id, source)
    data = {"kind": "artwork", "version": VERSION, "enabled": cfg.art.enabled, "mats": cfg.mats,
            "art": art["id"] if art else None,
            "framing": library.state("art_revision:" + art["id"], 0) if art else None}
    if art and not art["fit_manual"] and library.default_fit() != "whole":
        data["default_fit"] = library.default_fit()  # a framing set by hand ignores it; "whole" keeps old revisions
    if art is None and household_text(EMPTY, cfg.language) != EMPTY:
        data["language"] = cfg.language  # the plain frame's line; English revisions stay as they were
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def compose(cfg, library, now, art_id=None, playlist_id=None, source=None):
    """The JPEG bytes the TV shows: 3840×2160. A chosen piece (`art_id`) that cannot be read raises."""
    art = piece(cfg, library, now, art_id, playlist_id, source)
    if art is None:
        return placeholder(household_text(OFF if not (cfg.art.enabled or source) else EMPTY, cfg.language))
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
