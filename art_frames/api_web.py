"""The JSON API for devices and scripts, under /api/v1.

A request signs in with a device token (Server → API access tokens) in the header "Authorization: Bearer <token>".
The token opens this API only: never a page, a setting or a form. The API reads no password and no
sign-in cookie, so its requests need no CSRF token. It sends no CORS headers.
"""

from __future__ import annotations

from flask import Blueprint, current_app, request

PREFIX = "/api/v1"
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
