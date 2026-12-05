"""The JSON API for devices and scripts, under /api/v1.

A request signs in with a device token (Server → Devices) in the header "Authorization: Bearer <token>".
The token opens this API only: never a page, a setting or a form. The API reads no password and no
sign-in cookie, so its requests need no CSRF token. It sends no CORS headers.
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from flask import Blueprint, Response, current_app, g, request, url_for

from . import apps, artwork

PREFIX = "/api/v1"
PAGE_SIZE = 24
# A tile address names the framing's revision, so what it serves never changes.
TILE_CACHE = "private, max-age=31536000, immutable"
pages = Blueprint("api", __name__, url_prefix=PREFIX)


def covers(path):
    return path == PREFIX or path.startswith(PREFIX + "/")


def _refusal(status, code, headers=None):
    return {"status": status}, code, headers or {}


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
        return _refusal("signed-out", 401, {"WWW-Authenticate": "Bearer"})
    throttle = signin.devices.throttle
    wait = throttle.wait(client)
    if wait:
        return _refusal("too-many-tries", 429, {"Retry-After": str(wait)})
    if not signin.devices.check(credentials.token):
        throttle.failed(client)
        current_app.logger.warning("A request with a wrong device token came from %s", client)
        return _refusal("signed-out", 401, {"WWW-Authenticate": 'Bearer error="invalid_token"'})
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
    return {"id": art["id"], "title": art["title"], "artist": art["artist"],
            "tile_url": url_for("api.tile", art_id=art["id"], v=revision)}


def _viewing(status):
    """(power, art mode) from the TV's last status reading. None for what that reading does not tell."""
    if not (status.get("paired") and status.get("known")):
        return None, None
    awake, playing = bool(status.get("awake")), bool(status.get("playing"))
    return "on" if awake or playing else "standby", awake


@pages.get("/state")
def state():
    """What one TV shows, from stored state only: this never contacts the TV."""
    try:
        screen = current_app.extensions["displays"].get(request.args.get("tv", "main"))
    except ValueError:
        return {"status": "unknown-tv"}, 404
    cfg = screen.configs.load()
    now = datetime.now(ZoneInfo(cfg.timezone))
    status = screen.controller.rotation_status(now)
    power, art_mode = _viewing(screen.library.state("tv_status") or {})
    shown = apps.find(status.current_app, apps.sources(cfg)) if status.current_app else None
    today = _piece(artwork.todays(cfg, screen.library, now))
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
        "artwork": today if shown and shown.artwork else None,
        "pause": pause,
        "artwork_of_day": today,
    }


@pages.get("/artworks")
def artworks():
    """The selected artworks, PAGE_SIZE at a time. `next_cursor` is None on the last page."""
    try:
        found = current_app.extensions["library"].selection(request.args.get("cursor"), PAGE_SIZE + 1)
    except ValueError:
        return {"status": "bad-cursor"}, 400
    page = found[:PAGE_SIZE]
    return {"artworks": [_piece(art) for art in page],
            "next_cursor": page[-1]["id"] if len(found) > PAGE_SIZE else None}


@pages.get("/artworks/<art_id>/tile.jpg")
def tile(art_id):
    try:
        data, revision = current_app.extensions["library"].tile(art_id)
    except (ValueError, OSError):
        return {"status": "unknown-artwork"}, 404
    if request.args.get("v") == str(revision):
        g.cache_control = TILE_CACHE  # web.py sets the response headers
    return Response(data, mimetype="image/jpeg")


@pages.get("/layouts")
def layouts():
    """The installed layouts. `ready` is False while a private setting is still empty."""
    from .web import missing_secrets  # web.py imports this module

    root = current_app.extensions["configs"].root
    return {"layouts": [{"id": item.id, "name": item.name, "ready": not missing_secrets(item, root)}
                        for item in apps.installed()]}
