"""The JSON API for devices and scripts, under /api/v1.

A request signs in with a device token (Server → API access tokens) in the header "Authorization: Bearer <token>".
The token opens this API only: never a page, a setting or a form. The API reads no password and no
sign-in cookie, so its requests need no CSRF token. It sends no CORS headers.
"""

from __future__ import annotations

import logging
import re
import sqlite3
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from flask import Blueprint, Response, current_app, g, request, send_file, url_for
from flask_babel import gettext as _
from flask_babel import lazy_gettext
from PIL import Image
from werkzeug.exceptions import RequestEntityTooLarge

from . import apps, artwork, playlists, providers, radio, rotation, site
from .explorer import labels
from .explorer.listings import LISTINGS
from .jobs import Job, QueueFull
from .library import COLLECTION_NAME_MAX, TooManyPixels
from .providers import PROVIDERS

PREFIX = "/api/v1"
PAGE_SIZE = 24
KINDS = ("selection", "discovery")  # the two views of the Artwork page
SOURCE = "api"  # the source of the artworks that POST /artworks adds
TEXT_MAX = 300  # characters of a title, an artist or an external ID, as Library.add
HOLDS = ("next-change", "hour", "resumed")
# The delivery results after which the TV shows what was asked.
SHOWN = {"published", "same-image", "selected"}
KEPT = "kept"  # the result of POST /explorer/keep
# The results of an artMode command that are neither a success nor a failure: the TV did not reply.
UNCONFIRMED = {"unconfirmed", "no-reply"}
# A picture address names the framing's revision, so what it serves never changes.
TILE_CACHE = "private, max-age=31536000, immutable"
# The filters of Explorer, in the order of its rows: what a request calls each, and what the catalogue calls it.
FILTERS = {"theme": "collection", "genre": "category", "museum": "museum", "epoch": "epoch"}
log = logging.getLogger(__name__)
pages = Blueprint("api", __name__, url_prefix=PREFIX)


def covers(path):
    return path == PREFIX or path.startswith(PREFIX + "/")


def _refusal(status, code, headers=None, message=None):
    return {"status": status, **({"message": message} if message else {})}, code, headers or {}


def access(signin, client, *, demo=False):
    """None when this request may use the API, or the refusal to send. web.py calls it before each request."""
    if not demo:
        # As for the pages, nothing opens before the password exists or while auth.json is damaged.
        if signin.mode == "broken":
            return _refusal("broken", 503)
        if signin.mode == "setup":
            return _refusal("setup", 401, {"WWW-Authenticate": "Bearer"})
    credentials = request.authorization
    if not credentials or credentials.type != "bearer":
        return _refusal("signed-out", 401, {"WWW-Authenticate": "Bearer"},
                        _("Send an API access token. Create one on the Server page."))
    throttle = signin.devices.throttle
    wait = throttle.wait(client)
    if wait:
        return _refusal("too-many-tries", 429, {"Retry-After": str(wait)})
    if not signin.devices.check(credentials.token):
        throttle.failed(client)
        current_app.logger.warning("A request with a wrong device token came from %s", client)
        return _refusal("signed-out", 401, {"WWW-Authenticate": 'Bearer error="invalid_token"'},
                        _("This API access token is wrong or was revoked."))
    throttle.passed(client)
    return None


@pages.get("/ping")
def ping():
    """Lets a device check its address and its token."""
    return {"status": "ok"}


def _piece(art):
    """One artwork as the API lists it, or None."""
    if art is None:
        return None
    revision = current_app.extensions["library"].revision(art["id"])
    return {"id": art["id"], "title": art["title"], "artist": art["artist"], "year": art["year"],
            "museum": PROVIDERS.get(art["source"]),  # None for an image the household or an application added
            "tile_url": url_for("api.tile", art_id=art["id"], v=revision),
            "picture_url": url_for("api.picture", art_id=art["id"], v=revision)}


def _piece_shown(art):
    """One artwork as /state gives it: also whether it is a discovery or kept ("selection"), and why it was chosen."""
    from .web import discovery_line  # web.py imports this module

    if art is None:
        return None
    found = art["kind"] == "discovery"
    reason = discovery_line(art, current_app.extensions["library"]) if found else ""
    return {**_piece(art), "kind": art["kind"], "reason": reason or None}


def find_screen(tv):
    """The TV with this ID, or None."""
    try:
        return current_app.extensions["displays"].get(tv) if isinstance(tv, str) else None
    except ValueError:
        return None


def _viewing(status):
    """(power, art mode) from the TV's last status reading. None for what that reading does not tell."""
    if not (status.get("paired") and status.get("known")):
        return None, None
    awake, playing = bool(status.get("awake")), bool(status.get("playing"))
    return "on" if awake or playing else "standby", awake


@pages.get("/state")
def state():
    """What one TV shows, from stored state only: this never contacts the TV."""
    screen = find_screen(request.args.get("tv", "main"))
    if screen is None:
        return {"status": "unknown-tv"}, 404
    cfg = screen.configs.load()
    now = datetime.now(ZoneInfo(cfg.timezone))
    status = screen.controller.rotation_status(now)
    power, art_mode = _viewing(screen.library.state("tv_status") or {})
    held = status.hold
    chosen = held.art_id if held else None
    held_list = held.playlist_id if held else None
    if held and held.builtin:
        shown = apps.ARTWORK  # also on a TV without installed layouts
    else:
        shown = apps.find(status.current_app, apps.sources(cfg)) if status.current_app else None
    today = _piece_shown(artwork.todays(cfg, screen.library, now))
    # The source that the schedule's Artwork block names, while Artwork is on screen without a hold.
    source = None
    if not held and status.current_app == apps.ARTWORK_ID:
        source = next((app.source for app in screen.controller.plan(cfg, now).apps if app.builtin), None)
    if source:
        shown = apps.ARTWORK
    in_slot = source and (source == playlists.DISCOVERY
                          or source != playlists.SELECTION and screen.library.has_playlist(source))
    playing = source if in_slot else held_list
    pause = None
    if status.paused:
        until = status.hold.until if status.hold else None
        pause = {"reason": status.paused, "until": until.isoformat() if until else None}
    return {
        "tv": {"id": screen.id, "name": cfg.tv_name},
        "power": power,
        "art_mode": art_mode,
        "checked_at": screen.library.state("tv_status_at"),
        "screen": {"id": shown.id, "name": shown.name} if shown else None,
        "artwork": (_piece_shown(screen.library.get(chosen)) if chosen
                    else _piece_shown(artwork.todays(cfg, screen.library, now, held_list)) if held_list
                    else _piece_shown(artwork.todays(cfg, screen.library, now, source=source)) if source
                    else today if shown and shown.artwork else None),
        "playlist": ({"id": playing, "name": _("Discovery") if playing == playlists.DISCOVERY
                      else screen.library.get_playlist(playing)["name"]}
                     if playing else None),
        "radio": ({"name": radio.name(held.radio), "until": held.until.isoformat() if held.until else None}
                  if held and held.radio else None),
        "pause": pause,
        "artwork_of_day": today,
    }


@pages.get("/artworks")
def artworks():
    """My selection, or with kind=discovery the discoveries, PAGE_SIZE at a time. `next_cursor` is None on the
    last page."""
    kind = request.args.get("kind", "selection")
    if kind not in KINDS:
        return {"status": "bad-kind"}, 400
    try:
        found = current_app.extensions["library"].selection(request.args.get("cursor"), PAGE_SIZE + 1, kind)
    except ValueError:
        return {"status": "bad-cursor"}, 400
    page = found[:PAGE_SIZE]
    return {"artworks": [_piece(art) for art in page],
            "next_cursor": page[-1]["id"] if len(found) > PAGE_SIZE else None}


@pages.post("/artworks")
def add_artwork():
    """Add one image to Your artwork: a multipart form with image, title, artist and external_id. An
    external_id sent before gives the artwork it made then, unchanged: no duplicate, no new image.
    With `collection`, a name, the artwork is also filed there, whether it is new or not."""
    try:
        image, form = request.files.get("image"), request.form
    except RequestEntityTooLarge:  # MAX_CONTENT_LENGTH (web.py)
        return _refusal("too-large", 413, message=_("Upload an image smaller than 25 MB."))
    title, artist, external_id = (form.get(key, "").strip() for key in ("title", "artist", "external_id"))
    if not title or len(title) > TEXT_MAX:
        return _refusal("bad-title", 400, message=_("Give the artwork a title up to 300 characters"))
    if len(artist) > TEXT_MAX:
        return _refusal("bad-artist", 400, message=_("Give the artist a name up to 300 characters"))
    if not external_id or len(external_id) > TEXT_MAX:
        return _refusal("bad-external-id", 400,
                        message=_("Give the image an external_id up to 300 characters"))
    collection = " ".join(form.get("collection", "").split())
    if len(collection) > COLLECTION_NAME_MAX:
        return _refusal("bad-collection", 400, message=_("Give the collection a name up to 80 characters"))
    if image is None:
        return _refusal("no-image", 400, message=_("Choose an image"))
    library = current_app.extensions["library"]
    known = library.find(SOURCE, external_id)
    if known is None:
        try:
            art_id = library.add(image.read(), title=title, artist=artist, source=SOURCE, source_id=external_id)
        except sqlite3.IntegrityError:  # the same external_id, sent twice at once: the other request added it
            known = library.find(SOURCE, external_id)
            if known is None:
                raise
        except (TooManyPixels, Image.DecompressionBombError):
            return _refusal("too-many-pixels", 413, message=_("Image exceeds the 40 megapixel limit"))
        except (ValueError, SyntaxError, OSError) as error:  # what Pillow raises for a file it cannot read
            if getattr(error, "errno", None) is not None:
                raise  # the disk, not the image
            return _refusal("bad-image", 415, message=_("Upload a JPEG, PNG, or WebP image"))
    if collection:  # only now: a refused image creates no collection
        library.add_to_collection(library.collection_for(collection), [known or art_id])
    if known is not None:
        return {"status": "exists", "artwork": _piece(library.get(known))}
    return {"status": "added", "artwork": _piece(library.get(art_id))}, 201


@pages.post("/artworks/<art_id>/keep")
def keep_artwork(art_id):
    """Move a discovery to My selection, as "Keep" on the Artwork page."""
    library = current_app.extensions["library"]
    try:
        library.keep(art_id)
        return {"status": "kept", "artwork": _piece(library.get(art_id))}
    except ValueError:
        return {"status": "unknown-artwork"}, 404


@pages.post("/artworks/<art_id>/hide")
def hide_artwork(art_id):
    """Delete a discovery and blacklist it, as "Never show again" on the Artwork page. A work of My selection
    stays. Every TV that has it on screen goes on to another work at once: "jobs" has one command for each."""
    try:
        sent = current_app.extensions["hide_work"](art_id)
    except ValueError:
        return {"status": "unknown-artwork"}, 404
    return {"status": "hidden", **({"jobs": [{"tv": job.tv, "job": job.id} for job in sent]} if sent else {})}


@pages.get("/artworks/<art_id>/tile.jpg")
def tile(art_id):
    return _jpeg(current_app.extensions["library"].tile, art_id)


@pages.get("/artworks/<art_id>/picture.jpg")
def picture(art_id):
    return _jpeg(current_app.extensions["library"].picture, art_id)


def _jpeg(read, art_id):
    """What Library.tile or Library.picture reads, kept for good at the address of the current revision."""
    try:
        data, revision = read(art_id)
    except (ValueError, OSError):
        return {"status": "unknown-artwork"}, 404
    if request.args.get("v") == str(revision):
        g.cache_control = TILE_CACHE  # web.py sets the response headers
    return Response(data, mimetype="image/jpeg")


@pages.get("/playlists")
def playlist_list():
    """Discovery, then the household's playlists, oldest first, as a remote offers them to POST /show. "on" is the
    switch of "Continuous artwork", for the whole household. Stored state only."""
    library = current_app.extensions["library"]
    cfg = current_app.extensions["configs"].load()
    day = site.art_period(cfg, datetime.now(ZoneInfo(cfg.timezone)))
    states = playlists.playing(cfg.model_copy(update={"daily_sources": None}), library, day)

    def row(source, name, ready, art):
        return {"id": source, "name": name, "ready": ready, "on": states[source] != playlists.STOPPED,
                "tile_url": _piece(art)["tile_url"] if art else None}

    # Discovery finds its work when asked, so /show never finds it empty.
    found = [row(playlists.DISCOVERY, _("Discovery"), True, next(iter(library.suggested(1)), None))]
    found += [row(item["id"], item["name"], library.playlist_ready(item["id"]),
                  library.get(item["works"][0]) if item["works"] else None)
              for item in library.playlists()]
    return {"playlists": found}


@pages.get("/playlists/<playlist_id>/artworks")
def playlist_artworks(playlist_id):
    """The works of a playlist in its own order, PAGE_SIZE at a time as artworks(). For Discovery, every work it
    found that is still here, kept or not, the last one first."""
    library = current_app.extensions["library"]
    if playlist_id == playlists.DISCOVERY:
        ids = [art["id"] for art in reversed(library.suggested(-1))]  # SQLite: no limit
    else:
        try:
            ids = library.get_playlist(playlist_id)["works"]
        except ValueError:
            return {"status": "unknown-playlist"}, 404
    cursor = request.args.get("cursor")
    if cursor is not None:
        if cursor not in ids:
            return {"status": "bad-cursor"}, 400
        ids = ids[ids.index(cursor) + 1:]
    found = []
    for art_id in ids[:PAGE_SIZE]:
        try:
            found.append(_piece(library.get(art_id)))
        except ValueError:  # deleted since the list was read
            continue
    return {"artworks": found, "next_cursor": ids[PAGE_SIZE - 1] if len(ids) > PAGE_SIZE else None}


def _explorer_names(cfg):
    """What each filter of Explorer can be, by key: the museums are those the household has on."""
    return {"theme": labels.COLLECTIONS, "genre": labels.CATEGORIES,
            "museum": {key: PROVIDERS[key] for key in LISTINGS if key in cfg.art.sources},
            "epoch": {key: years for key, (years, _style) in labels.EPOCHS.items()}}


def _explorer_value(by, key, name, count, genre=None):
    """One value of a filter. An epoch also has its style, which says nothing of a photograph or of Asian art."""
    value = {"key": key, "name": str(name), "count": count}  # str: the labels are translated here
    if by == "epoch":
        value["style"] = None if genre in labels.STYLELESS else str(labels.EPOCHS[key][1])
    return value


def _read_catalogue(read):
    """What ``read`` finds in Explorer's catalogue, or None when the catalogue cannot be read."""
    try:
        return read(current_app.extensions["explorer"].catalogue)
    except (sqlite3.Error, OSError) as error:
        current_app.logger.warning("The Explorer catalogue could not be read: %s", type(error).__name__)
        return None


def _explorer_filters(names):
    """The filters of this request, as the catalogue calls them. Raises ValueError for a value that does not exist."""
    chosen = {by: request.args.get(by) or None for by in FILTERS}
    if any(key is not None and key not in names[by] for by, key in chosen.items()):
        raise ValueError("Unknown filter")
    return {FILTERS[by]: key for by, key in chosen.items()}


def _thumb(work):
    return url_for("api.explorer_thumb", source=work["source"], source_id=work["source_id"])


@pages.get("/explorer")
def explorer():
    """The rows of Explorer: themes, genres, museums and epochs that have works, as its page counts them. The catalogue
    on disk only, as every route of Explorer: no museum is asked."""
    cfg = current_app.extensions["configs"].load()
    names = _explorer_names(cfg)
    scope = {"content": artwork.household_content(cfg), "sources": list(names["museum"])}

    def read(catalogue):
        facets = catalogue.facets(**scope)
        return {by: catalogue.tiles(FILTERS[by], names[by], facets=facets, **scope) for by in FILTERS}

    rows = _read_catalogue(read)
    if rows is None:
        return {"status": "unreadable-catalogue"}, 503
    return {by + "s": [{**_explorer_value(by, tile["key"], tile["name"], tile["count"]), "tile_url": _thumb(tile["cover"])}
                       for tile in tiles] for by, tiles in rows.items()}


@pages.get("/explorer/works")
def explorer_works():
    """The works of Explorer that every filter given lets through, PAGE_SIZE at a time, in the order of its page. The
    cursor is a place in that list."""
    cfg = current_app.extensions["configs"].load()
    names, cursor = _explorer_names(cfg), request.args.get("cursor", "0")
    try:
        chosen = _explorer_filters(names)
    except ValueError:
        return {"status": "bad-filter"}, 400
    if not re.fullmatch(r"[0-9]{1,9}", cursor):
        return {"status": "bad-cursor"}, 400
    start, museum = int(cursor), chosen.pop("museum")
    scope = {**chosen, "content": artwork.household_content(cfg), "sources": [museum] if museum else list(names["museum"])}
    found = _read_catalogue(lambda catalogue: (catalogue.count(**scope),
                                               catalogue.browse(**scope, offset=start, limit=PAGE_SIZE)))
    if found is None:
        return {"status": "unreadable-catalogue"}, 503
    total, works = found
    here = {(art["source"], art["source_id"]): art for art in current_app.extensions["library"].all()}
    after = start + PAGE_SIZE
    return {"total": total, "works": [_explorer_piece(work, here.get((work["source"], work["source_id"]))) for work in works],
            "next_cursor": str(after) if works and after < total else None}


def _explorer_piece(work, art):
    """One work of Explorer. ``art`` is the same work in Your artwork, or None: its picture is then larger than the
    thumbnail, the only one the catalogue has."""
    return {"work": f"{work['source']}:{work['source_id']}",
            "id": art["id"] if art else None, "kind": art["kind"] if art else None,
            "title": work["title"], "artist": work["artist"], "year": work["year"], "museum": PROVIDERS[work["source"]],
            "tile_url": _thumb(work), "picture_url": _piece(art)["picture_url"] if art else _thumb(work)}


class NotImported(ValueError):
    """A work chosen in Explorer could not be imported. ``reason`` is for the API, ``text`` for people."""

    def __init__(self, reason, text):
        super().__init__(reason)
        self.reason, self.text = reason, text


def _import_chosen(library, work, *, keep=False):
    """providers.import_chosen() for a job, which needs no request. Raises NotImported."""
    try:
        return providers.import_chosen(library, work["source"], work["source_id"], keep=keep)
    except Exception as error:  # whatever a museum or a picture does, the job says why
        log.warning("A work from %s could not be imported: %s", work["source"], type(error).__name__)
        if artwork.passing(error) or isinstance(error, providers.nga.IndexNotReady):
            raise NotImported("museum-failed", lazy_gettext("A museum did not answer. Try again in a few minutes.")) from error
        raise NotImported("no-image", lazy_gettext("The museum gives no image of this work that Art Frames can use.")) from error


def _chosen_work(name):
    """The work that explorer_works() calls ``name``, as (work, None): from Your artwork, else from the catalogue. Or
    (None, the refusal to send)."""
    source, _colon, ident = name.partition(":")
    library, work = current_app.extensions["library"], None
    if source in PROVIDERS:
        known = library.find(source, ident)
        if known:
            return library.get(known), None
        if source in current_app.extensions["configs"].load().art.sources and providers.usable(source):
            found = _read_catalogue(lambda catalogue: (catalogue.get(source, ident),))
            if found is None:
                return None, ({"status": "unreadable-catalogue"}, 503)
            work = found[0]
    return (work, None) if work else (None, ({"status": "unknown-work"}, 404))


@pages.post("/explorer/keep")
def keep_work():
    """Add a work of Explorer to My selection, or keep the discovery it already is. The job downloads it, in a queue
    of its own: it waits for no TV."""
    body = _body()
    if body is None or not isinstance(body.get("work"), str):
        return {"status": "bad-request"}, 400
    work, refusal = _chosen_work(body["work"])
    if refusal:
        return refusal
    library, screen = current_app.extensions["library"], find_screen("main")

    def run():
        try:
            art_id = _import_chosen(library, work, keep=True)
        except NotImported as error:
            return error.text, "error", {"result": error.reason, "artwork": None}
        return (lazy_gettext("“%(title)s” is in My selection.", title=work["title"]), "success",
                {"result": KEPT, "artwork": art_id})

    queued = Job(screen.id, screen.configs.load().tv_name, lazy_gettext("Keep “%(title)s”", title=work["title"]),
                 ("keep-work", work["source"], work["source_id"]), run=run, lane="keep-work", locked=True,
                 step_text=lazy_gettext("Downloading the work"), place="artwork")
    try:
        queued, _new = current_app.extensions["jobs"].submit(queued)
    except QueueFull:
        return {"status": "queue-full"}, 429
    return {"job": queued.id}, 202


@pages.get("/explorer/filters")
def explorer_filters():
    """What the works of these filters can be narrowed by. Each list follows the other filters but not its own; "total" is
    the count without its own, for "All"."""
    cfg = current_app.extensions["configs"].load()
    names = _explorer_names(cfg)
    try:
        chosen = _explorer_filters(names)
    except ValueError:
        return {"status": "bad-filter"}, 400
    found = _read_catalogue(lambda catalogue: catalogue.choices(
        **chosen, content=artwork.household_content(cfg), sources=list(names["museum"])))
    if found is None:
        return {"status": "unreadable-catalogue"}, 503
    answer = {}
    for by, column in FILTERS.items():
        total, counts = found[column]
        answer[by] = {"total": total, "values": [
            _explorer_value(by, key, names[by][key], count, chosen["category"]) for key, count in counts.items()]}
    return answer


@pages.get("/explorer/thumbs/<source>/<source_id>.webp")
def explorer_thumb(source, source_id):
    """A thumbnail of the catalogue, from the disk or not at all."""
    try:
        path = current_app.extensions["explorer"].catalogue.thumb_path(source, source_id)
        response = send_file(path, mimetype="image/webp")
    except (ValueError, OSError):
        return {"status": "unknown-work"}, 404
    g.cache_control = "private, max-age=86400"  # as on the Explorer page
    return response


@pages.get("/layouts")
def layouts():
    """The installed layouts. `ready` is False while a private setting is still empty."""
    from .web import missing_secrets  # web.py imports this module

    root = current_app.extensions["configs"].root
    return {"layouts": [{"id": item.id, "name": item.name, "ready": not missing_secrets(item, root)}
                        for item in apps.installed()]}


def _body():
    """The request's JSON object, or None."""
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else None


def hold_end(screen, cfg, hold):
    """When a hold chosen as `hold` (one of HOLDS) ends, as a datetime. None: when resumed.
    Any other word counts as "next-change"."""
    now = datetime.now(ZoneInfo(cfg.timezone))
    if hold == "resumed":
        return None
    if hold == "hour":
        return now + timedelta(hours=1)
    return rotation.hold_until_next_change(screen.controller.plan(cfg, now), now)


def queue_artwork(screen, art_id, hold, switch, **options):
    """Queue one artwork for a TV, then hold it: POST /show, and "Show on TV" on the pages (web.py).
    With `switch`, a TV in TV mode is switched to Art Mode. Returns the job. Raises ValueError for an
    unknown artwork, and QueueFull."""
    title = screen.library.get(art_id)["title"]
    until = hold_end(screen, screen.configs.load(), hold)
    report = {"art_mode": None} if switch else None
    return _queue(screen, title, ("show-artwork", art_id, hold, switch),
                  lambda ctl: ctl.show_artwork(art_id, until, art_mode=report), report, **options)


def queue_work(screen, work, hold, switch, **options):
    """Queue a work of Explorer (_chosen_work) for a TV, then hold it: POST /show with "work". The job downloads it
    first when it is not here yet: it is then a discovery. Returns the job. Raises QueueFull."""
    until = hold_end(screen, screen.configs.load(), hold)
    library, report = current_app.extensions["library"], {"artwork": None, **({"art_mode": None} if switch else {})}

    def action(ctl):
        report["artwork"] = _import_chosen(library, work)
        return ctl.show_artwork(report["artwork"], until, art_mode=report if switch else None)
    return _queue(screen, work["title"], ("show-work", work["source"], work["source_id"], hold, switch), action, report,
                  **options)


class EmptyPlaylist(ValueError):
    """The playlist exists but has no work ready to show."""


def queue_playlist(screen, playlist_id, hold, switch, **options):
    """Queue a playlist for a TV, then hold it: POST /show with "playlist", and "Show on TV" for a playlist on
    the pages (web.py). Every change of work on that TV takes one of its works until the hold ends. Returns
    the job. Raises ValueError for an unknown playlist, EmptyPlaylist for one with no work ready, and QueueFull.
    playlists.DISCOVERY is taken too: the job finds a new work first, so it takes longer."""
    if playlist_id == playlists.DISCOVERY:
        until = hold_end(screen, screen.configs.load(), hold)
        report = {"art_mode": None} if switch else None
        searcher, catalogue = current_app.extensions["searcher"], current_app.extensions["explorer"].catalogue
        return _queue(screen, lazy_gettext("Discovery"), ("show-playlist", playlist_id, hold, switch),
                      lambda ctl: ctl.show_discovery(searcher, catalogue, until, art_mode=report), report, **options)
    name = screen.library.get_playlist(playlist_id)["name"]
    if not screen.library.playlist_ready(playlist_id):
        raise EmptyPlaylist(_("This playlist has no artwork ready to show."))
    until = hold_end(screen, screen.configs.load(), hold)
    report = {"art_mode": None} if switch else None
    return _queue(screen, name, ("show-playlist", playlist_id, hold, switch),
                  lambda ctl: ctl.show_playlist(playlist_id, until, art_mode=report), report, **options)


def queue_radio(screen, start, switch, *, kept=None, every=radio.EVERY[0], until=radio.ENDS[0], **options):
    """Queue a radio from the work ``start`` for a TV: POST /radio, and the form of "More like this" (web.py). The
    choices are those of radio.plan(). The job looks for the first work. Returns the job. Raises ValueError when no
    radio can start from that work with these labels, and QueueFull."""
    searcher, catalogue = current_app.extensions["searcher"], current_app.extensions["explorer"].catalogue
    now = datetime.now(ZoneInfo(screen.configs.load().timezone))
    planned = radio.plan(start, catalogue, now, kept=kept, every=every, until=until)
    report = {"art_mode": None} if switch else None
    item = planned[0]
    return _queue(screen, lazy_gettext("More like “%(title)s”", title=start["title"]),
                  ("start-radio", item["start"]["id"], *item["tags"], every, until, switch),
                  lambda ctl: ctl.start_radio(planned, searcher, catalogue, art_mode=report), report, **options)


def _queue(screen, title, key, action, report, **options):
    label = lazy_gettext("Show %(app)s now", app=title)
    return current_app.extensions["tv_command"](screen, label, key, action, report, **options)


@pages.post("/show")
def show():
    """Queue one artwork, work of Explorer, layout or playlist for a TV, then hold it. As "Show now" on the pages, it never wakes
    the TV or leaves a programme; the job says why nothing was shown. With "artMode": true, and only then,
    a TV in TV mode is switched to Art Mode."""
    from .web import lazy_source_name, missing_secrets  # web.py imports this module

    body = _body()
    if body is None:
        return {"status": "bad-request"}, 400
    art_id, layout, playlist, name = (body.get(key) for key in ("artwork", "layout", "playlist", "work"))
    wanted = [item for item in (art_id, layout, playlist, name) if item is not None]
    if len(wanted) != 1 or not isinstance(wanted[0], str):
        return {"status": "bad-request"}, 400
    hold = body.get("hold", "next-change")
    if hold not in HOLDS:
        return {"status": "bad-hold"}, 400
    switch = body.get("artMode", False)
    if not isinstance(switch, bool):
        return {"status": "bad-request"}, 400
    screen = find_screen(body.get("tv", "main"))
    if screen is None:
        return {"status": "unknown-tv"}, 404
    try:
        if playlist is not None:
            job = queue_playlist(screen, playlist, hold, switch)
        elif art_id is not None:
            job = queue_artwork(screen, art_id, hold, switch)
        elif name is not None:
            work, refusal = _chosen_work(name)
            if refusal:
                return refusal
            job = queue_work(screen, work, hold, switch)
        else:
            cfg = screen.configs.load()
            chosen = apps.find(layout, apps.sources(cfg))
            if chosen is None:
                return {"status": "unknown-layout"}, 404
            if missing_secrets(chosen, current_app.extensions["configs"].root):
                return {"status": "needs-setup"}, 409
            until = hold_end(screen, cfg, hold)
            report = {"art_mode": None} if switch else None
            job = _queue(screen, lazy_source_name(chosen), ("show-app", chosen.id, hold, switch),
                         lambda ctl: ctl.show_app(chosen.id, until, art_mode=report), report)
    except QueueFull:
        return {"status": "queue-full"}, 429
    except EmptyPlaylist:
        return {"status": "empty-playlist"}, 409
    except ValueError:  # from queue_artwork or queue_playlist
        return {"status": "unknown-playlist" if playlist is not None else "unknown-artwork"}, 404
    return {"job": job.id}, 202


@pages.post("/radio")
def start_radio():
    """Start the radio "More like this" on a TV from one artwork or work of Explorer, with the choices its form starts with. As show(),
    it leaves a programme only with "artMode": true. The job finds the first work, then shows it."""
    body = _body()
    if body is None:
        return {"status": "bad-request"}, 400
    art_id, name = body.get("artwork"), body.get("work")
    if (art_id is None) == (name is None) or not isinstance(name if art_id is None else art_id, str):
        return {"status": "bad-request"}, 400
    switch = body.get("artMode", False)
    if not isinstance(switch, bool):
        return {"status": "bad-request"}, 400
    screen = find_screen(body.get("tv", "main"))
    if screen is None:
        return {"status": "unknown-tv"}, 404
    if name is not None:  # the work itself is not imported
        start, refusal = _chosen_work(name)
        if refusal:
            return refusal
    else:
        try:
            start = screen.library.get(art_id)
        except ValueError:
            return {"status": "unknown-artwork"}, 404
    try:
        job = queue_radio(screen, start, switch)
    except QueueFull:
        return {"status": "queue-full"}, 429
    except ValueError as error:
        return _refusal("too-little-known", 409, message=str(error))
    return {"job": job.id}, 202


@pages.post("/radio/next")
def next_in_radio():
    """Queue the next work of the radio on a TV, as "Next" on the TV's page. It never wakes the TV or leaves a
    programme. POST /resume stops the radio."""
    body = _body()
    if body is None:
        return {"status": "bad-request"}, 400
    screen = find_screen(body.get("tv", "main"))
    if screen is None:
        return {"status": "unknown-tv"}, 404
    held = screen.controller.rotation_status().hold
    if not held or not held.radio:
        return {"status": "no-radio"}, 409
    try:
        job = current_app.extensions["queue_radio_next"](screen)
    except QueueFull:
        return {"status": "queue-full"}, 429
    return {"job": job.id}, 202


@pages.post("/resume")
def resume():
    """End a TV's hold, a radio included. The next scheduler pass shows what the schedule says. Never contacts the TV."""
    body = _body()
    if body is None:
        return {"status": "bad-request"}, 400
    screen = find_screen(body.get("tv", "main"))
    if screen is None:
        return {"status": "unknown-tv"}, 404
    screen.controller.resume()
    return {"status": "resumed"}


@pages.get("/jobs/<job_id>")
def job(job_id):
    """Where a queued command is: "queued", "running", "shown", "kept" or "refused", with the reason. A finished
    command with artMode also says what happened to Art Mode, and can end "unconfirmed": no reply. One that named a
    work of Explorer also gives the artwork it became, or None."""
    found = current_app.extensions["jobs"].get(job_id)
    if found is None:
        return {"status": "unknown-job"}, 404
    record = found.public()
    state, reason = record["state"], None
    asked = "art_mode" in found.extra
    if found.finished:
        result = found.extra.get("result")
        if state != "cancelled" and (result in SHOWN or result is None and state == "done"):
            state = "shown"
        elif result == KEPT:
            state = "kept"
        elif asked and result in UNCONFIRMED:
            state, reason = "unconfirmed", result
        else:
            state, reason = "refused", "cancelled" if state == "cancelled" else result or "failed"
    answer = {"id": found.id, "tv": found.tv, "state": state, "reason": reason, "message": record["message"]}
    if asked:
        answer["art_mode"] = found.extra["art_mode"]
    if "artwork" in found.extra:
        answer["artwork"] = found.extra["artwork"]
    return answer
