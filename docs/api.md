# JSON API

Devices and scripts on your home network can read Art Frames through a small JSON API under `/api/v1`. It only reads: no route changes a setting or sends a command to a TV.

## Authentication

1. In Art Frames, open **Server**, then **Devices**. Name the device and create a token. Art Frames shows the token once and keeps only its SHA-256 fingerprint.
2. Send the token in every request:

```sh
curl -H "Authorization: Bearer $TOKEN" http://192.0.2.10:8765/api/v1/ping
```

- A token opens the API only: never a page, a setting or a form. The API accepts no password and no sign-in cookie.
- To take a device's access away, revoke its token on the same page.
- The API sends no CORS headers, so a web page from another origin cannot read it.
- The tiles need the header too: a plain `<img src>` cannot send it.
- Art Frames serves plain HTTP. Do not forward its port from your router. For HTTPS, see [Access and networking](hosting.md#access-and-networking).

A refused request gets a JSON body with a `status`:

| Code | `status` | Why |
| --- | --- | --- |
| 401 | `signed-out` | No token, a wrong token or a revoked token |
| 401 | `setup` | Art Frames has no password yet |
| 429 | `too-many-tries` | Too many wrong tokens from this address. `Retry-After` gives the seconds to wait |
| 503 | `broken` | The password file is damaged |

## Routes

### `GET /api/v1/ping`

Checks the address and the token: `{"status": "ok"}`.

### `GET /api/v1/state?tv=main`

What one TV shows. `tv` is the TV's ID, `main` (the first TV) by default. An unknown ID gets 404 `{"status": "unknown-tv"}`.

**This route never contacts the TV.** It answers from what Art Frames stored: the schedule, its records of what it sent, and the last status the scheduler read. `checked_at` says how old that status is.

```json
{
  "tv": {"id": "main", "name": "Living room"},
  "power": "on",
  "art_mode": true,
  "checked_at": "2026-12-05T08:00:00+01:00",
  "screen": {"id": "artwork", "name": "Artwork"},
  "artwork": {"id": "…", "title": "Water Lilies", "artist": "Claude Monet", "tile_url": "/api/v1/artworks/…/tile.jpg?v=0"},
  "pause": null,
  "artwork_of_day": {"id": "…", "title": "Water Lilies", "artist": "Claude Monet", "tile_url": "/api/v1/artworks/…/tile.jpg?v=0"}
}
```

| Field | Meaning |
| --- | --- |
| `power` | `"on"`, `"standby"` (also off), or `null` when the last reading does not tell |
| `art_mode` | `true` or `false`, or `null` when the last reading does not tell. `power` `"on"` with `art_mode` `false` means someone watches TV |
| `checked_at` | When that status was saved, or `null`. An unchanged status is saved again every 5 minutes |
| `screen` | The layout the TV has on screen by Art Frames' records (`artwork` is the built-in Artwork), or `null`: no layout installed, a custom website, or a rotation that has shown nothing yet. With `art_mode` not `true`, the TV does not show it now |
| `artwork` | The artwork on that screen, or `null` when the screen shows no artwork |
| `pause` | `null`, or why the schedule does not change the screen: `{"reason": …, "until": …}` |
| `artwork_of_day` | Today's artwork for this TV, or `null`: none selected, or daily artwork is off |

`pause.reason` is one of:

- `hold`: one layout stays on screen until `until` (`null`: until you resume),
- `wake`: the morning wake is running or about to,
- `blanked`: the screen is blank (a test, or the room sensor),
- `screen-off`: the screen was just turned off,
- `watching`, `standby` or `unknown`: the last status is not Art Mode,
- `error`: the last update failed.

`until` is set only for a hold with an end.

### `GET /api/v1/artworks?cursor=`

The selected artworks, newest first, 24 per page.

```json
{
  "artworks": [{"id": "…", "title": "Water Lilies", "artist": "Claude Monet", "tile_url": "/api/v1/artworks/…/tile.jpg?v=0"}],
  "next_cursor": "…"
}
```

For the next page, send `next_cursor` as `cursor`. It is `null` on the last page. An unknown cursor gets 400 `{"status": "bad-cursor"}`. `artist` can be empty. `tile_url` is relative to the address of Art Frames.

### `GET /api/v1/artworks/<id>/tile.jpg`

The framed artwork, with its mat, as a 480×270 JPEG. Art Frames makes it on first use.

Use the `tile_url` from a list as it is. Its `v` changes when the framing is saved, so that address is sent with `Cache-Control: private, max-age=31536000, immutable`. Without `v`, or with an old one, the route sends the current picture with `no-store`. An unknown artwork gets 404 `{"status": "unknown-artwork"}`.

### `GET /api/v1/layouts`

The installed layouts. The built-in Artwork is not listed.

```json
{"layouts": [{"id": "weather", "name": "Weather", "ready": true}, {"id": "photos", "name": "Photos", "ready": false}]}
```

`ready` is `false` while the layout still needs a private setting, such as an album link. Set it on the layout's page. A TV with a custom website folder shows no layout, even though they are listed here.
