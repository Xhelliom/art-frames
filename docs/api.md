# JSON API

Devices and scripts on your home network can read Art Frames, add an image and choose what a TV shows through a small JSON API under `/api/v1`. No route changes a setting. These routes add to Your artwork: [`POST /artworks`](#post-apiv1artworks), [`explorer/keep`](#post-apiv1explorerkeep), and [`show`](#post-apiv1show) with a `work`. These routes act on what a TV shows: [`show`](#post-apiv1show), [`radio`](#post-apiv1radio), [`radio/next`](#post-apiv1radionext) and [`resume`](#post-apiv1resume), and [`hide`](#post-apiv1artworksidhide) for a work that is on screen.

## Authentication

1. In Art Frames, open **Server**, then **Devices**. Name the device and create a token. Art Frames shows the token once and keeps only its SHA-256 fingerprint.
2. Send the token in every request:

```sh
curl -H "Authorization: Bearer $TOKEN" http://192.0.2.10:8765/api/v1/ping
```

- A token opens the API only: never a page, a setting or a form. The API accepts no password and no sign-in cookie.
- To take a device's access away, revoke its token on the same page.
- The API sends no CORS headers, so a web page from another origin cannot read it.
- The pictures need the header too: a plain `<img src>` cannot send it.
- Art Frames serves plain HTTP. Do not forward its port from your router. For HTTPS, see [Access and networking](hosting.md#access-and-networking).

A refused request gets a JSON body with a `status`. `signed-out` also has a `message` in the household's language:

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
  "artwork": {
    "id": "…", "title": "Wheat Field with Cypresses", "artist": "Vincent van Gogh",
    "year": "1889", "museum": "The Metropolitan Museum of Art",
    "tile_url": "/api/v1/artworks/…/tile.jpg?v=0", "picture_url": "/api/v1/artworks/…/picture.jpg?v=0",
    "kind": "discovery", "reason": "Same artist"
  },
  "playlist": null,
  "radio": {"name": "More like “Roses”", "until": "2026-12-05T10:00:00+01:00"},
  "pause": {"reason": "hold", "until": "2026-12-05T10:00:00+01:00"},
  "artwork_of_day": {
    "id": "…", "title": "Water Lilies", "artist": "Claude Monet",
    "year": "1906", "museum": "Art Institute of Chicago",
    "tile_url": "/api/v1/artworks/…/tile.jpg?v=0", "picture_url": "/api/v1/artworks/…/picture.jpg?v=0",
    "kind": "selection", "reason": null
  }
}
```

| Field | Meaning |
| --- | --- |
| `power` | `"on"`, `"standby"` (also off), or `null` when the last reading does not tell |
| `art_mode` | `true` or `false`, or `null` when the last reading does not tell. `power` `"on"` with `art_mode` `false` means someone watches TV |
| `checked_at` | When that status was saved, or `null`. An unchanged status is saved again every 5 minutes |
| `screen` | The layout the TV has on screen by Art Frames' records (`artwork` is the built-in Artwork), or `null`: no layout installed, a custom website, or a rotation that has shown nothing yet. With `art_mode` not `true`, the TV does not show it now |
| `artwork` | The artwork on that screen (the chosen one during an artwork hold, a work of the playlist during a playlist hold), or `null` when the screen shows no artwork |
| `artwork.kind` | `"discovery"`: a work found for the household, which `keep` or `hide` can settle. `"selection"`: a work of My selection, kept or added by hand |
| `artwork.reason` | Why this discovery was chosen, one line in the household's language, such as "Discovery: close to the works by Vincent van Gogh that you kept". `null` for a work of My selection, or when the reason is not known |
| `radio` | `null`, or the radio "More like this" that plays: `{"name", "until"}`. `name` is in the household's language. `until` is `null` when it plays until someone stops it |
| `playlist` | `{"id", "name"}` of the playlist held on that TV, or named by the Artwork block on screen, or `null`. Discovery has the `id` `discovery` |
| `pause` | `null`, or why the schedule does not change the screen: `{"reason": …, "until": …}` |
| `artwork_of_day` | Today's artwork for this TV, with the same fields as `artwork`, or `null`: none selected, or daily artwork is off |

`pause.reason` is one of:

- `hold`: one layout, one chosen artwork, one playlist or a radio stays on screen until `until` (`null`: until you resume),
- `wake`: the morning wake is running or about to,
- `blanked`: the screen is blank (a test, or the room sensor),
- `screen-off`: the screen was just turned off,
- `watching`, `standby` or `unknown`: the last status is not Art Mode,
- `error`: the last update failed.

`until` is set only for a hold with an end.

### `GET /api/v1/artworks?kind=&cursor=`

`kind=selection` (default) lists the artworks of **My selection** that are not paused. `kind=discovery` lists the **Discoveries**. Both come newest first, 24 per page. Another `kind` gets 400 `{"status": "bad-kind"}`.

```json
{
  "artworks": [{
    "id": "…", "title": "Water Lilies", "artist": "Claude Monet", "year": "1906", "museum": "Art Institute of Chicago",
    "tile_url": "/api/v1/artworks/…/tile.jpg?v=0", "picture_url": "/api/v1/artworks/…/picture.jpg?v=0"
  }],
  "next_cursor": "…"
}
```

For the next page, send `next_cursor` as `cursor`, with the same `kind`. It is `null` on the last page. An unknown cursor gets 400 `{"status": "bad-cursor"}`; this includes the cursor of an artwork deleted meanwhile, such as by `hide`, so start again from the first page.

Every artwork the API gives has these fields:

| Field | Meaning |
| --- | --- |
| `id` | Send it to `show`, `radio`, `keep` or `hide` |
| `title` | The title |
| `artist` | The artist. Can be empty |
| `year` | The date as the museum writes it, so a text: `"1906"`, `"c. 1665"`. Can be empty |
| `museum` | The name of the museum or of the source, such as `"Wikimedia Commons"`. `null` for an image added by hand or by an application |
| `tile_url` | The small [framed picture](#get-apiv1artworksidtilejpg), for a list |
| `picture_url` | The [whole picture](#get-apiv1artworksidpicturejpg), for a page about one artwork |

Both addresses are relative to the address of Art Frames.

### `POST /api/v1/artworks`

Adds one image to **Your artwork**, in My selection, with its title and artist. Send a `multipart/form-data` form, not JSON:

```sh
curl -H "Authorization: Bearer $TOKEN" \
  -F "image=@harbour.jpg" -F "title=The harbour" -F "artist=Claude Monet" \
  -F "external_id=frame-art-catalog:harbour-01" \
  http://192.0.2.10:8765/api/v1/artworks
```

| Field | Meaning |
| --- | --- |
| `image` | The file: JPEG, PNG or WebP, up to 40 megapixels. The whole request is at most 25 MB |
| `title` | 1 to 300 characters |
| `artist` | Optional, up to 300 characters |
| `external_id` | Your own name for this image, 1 to 300 characters. All tokens share these names, so start yours with the name of your application |
| `collection` | Optional. The name of the collection to file the artwork in, up to 80 characters. See below |

A new image gets 201:

```json
{
  "status": "added",
  "artwork": {
    "id": "…", "title": "The harbour", "artist": "Claude Monet", "year": "", "museum": null,
    "tile_url": "/api/v1/artworks/…/tile.jpg?v=0", "picture_url": "/api/v1/artworks/…/picture.jpg?v=0"
  }
}
```

**Sending the same `external_id` again makes no duplicate.** It gets 200 with `"status": "exists"` and the artwork already there. Art Frames ignores the new image, title and artist, so a retry is safe. To add a new version of an image, send it with another `external_id`.

Use the artwork's `id` with [`show`](#post-apiv1show) to put it on a TV. Adding an image sends nothing to a TV by itself. Art Frames ignores other fields.

#### `collection`

Add `-F "collection=My gallery"` to file the artwork in that collection. There is nothing to prepare: Art Frames creates the collection when there is none. Upper and lower case make no difference.

- **Always send the same name.** The first name an application sends stays tied to the collection. If someone then renames "My gallery" to "My finds" in Art Frames, `My gallery` still files there.
- **A retry files once.** With an `external_id` already known, the artwork is filed in the collection you name and stays in its other collections. An artwork that someone took out of the collection comes back if you send it again, so send only what is new.
- Without `collection`, or with an empty one, the artwork's collections do not change.
- A refused image creates no collection.

A refused image gets a `status`, and a `message` in the household's language:

| Code | `status` | Why |
| --- | --- | --- |
| 400 | `bad-title`, `bad-artist`, `bad-external-id` | The field is too long, or a required one is empty |
| 400 | `bad-collection` | The collection's name is over 80 characters |
| 400 | `no-image` | No file in `image` |
| 413 | `too-large` | The request is over 25 MB |
| 413 | `too-many-pixels` | The image is over 40 megapixels |
| 415 | `bad-image` | The file is not a JPEG, PNG or WebP image, or it is damaged |

### `GET /api/v1/artworks/<id>/tile.jpg`

The framed artwork, with its mat, as a 480×270 JPEG. Art Frames makes it on first use.

Use the `tile_url` from a list as it is. Its `v` changes when the framing is saved, so that address is sent with `Cache-Control: private, max-age=31536000, immutable`. Without `v`, or with an old one, the route sends the current picture with `no-store`. An unknown artwork gets 404 `{"status": "unknown-artwork"}`.

### `GET /api/v1/artworks/<id>/picture.jpg`

The whole picture as a JPEG, neither cropped nor matted, whatever its framing on the TV. It keeps its proportions and is at most 1040×780: a smaller image is not enlarged. Art Frames makes it on first use from the image it stored, and asks no museum.

Use `picture_url` as it is: `v`, the cache and the 404 are those of `tile.jpg`.

### `POST /api/v1/artworks/<id>/keep`

Moves a discovery to **My selection**, as **Keep** on the Artwork page. The answer is `{"status": "kept", "artwork": …}`. An artwork already kept gets the same answer, so a retry is safe. An unknown artwork gets 404 `{"status": "unknown-artwork"}`.

### `POST /api/v1/artworks/<id>/hide`

As **Never show again** on the Artwork page: deletes a discovery and blacklists its source, so it does not come back. The answer is `{"status": "hidden"}`. There is no undo. It only works on a discovery: a kept artwork stays, and gets 404 `{"status": "unknown-artwork"}`, as does an unknown one.

**A work on screen is replaced at once**, as on the TV's page: every TV that has it goes on to another work of the same source, or of its radio. The answer then also has `jobs`, one command for each of these TVs. Follow them with [`jobs`](#get-apiv1jobsid):

```json
{"status": "hidden", "jobs": [{"tv": "main", "job": "…"}]}
```

Without `jobs`, nothing is sent to a TV. A TV that is off or shows a programme is left alone: its job is `refused`, and the picture changes when the TV is back in Art Mode.

Neither request needs a body. `keep` never sends anything to a TV.

### `GET /api/v1/playlists`

What [`show`](#post-apiv1show) takes as `playlist`: **Discovery** first, then the household's playlists, oldest first. It reads what Art Frames stored and contacts neither a TV nor a museum.

**My selection is not in this list**: `show` does not take it as a playlist. Its works are in [`artworks`](#get-apiv1artworkskindcursor).

```sh
curl -H "Authorization: Bearer $TOKEN" http://192.0.2.10:8765/api/v1/playlists
```

```json
{
  "playlists": [
    {"id": "discovery", "name": "Discovery", "ready": true, "on": false, "tile_url": null},
    {"id": "…", "name": "Flowers", "ready": true, "on": true, "tile_url": "/api/v1/artworks/…/tile.jpg?v=0"},
    {"id": "…", "name": "Winter", "ready": false, "on": true, "tile_url": null}
  ]
}
```

| Field | Meaning |
| --- | --- |
| `id` | Send it to `show` as `playlist` |
| `name` | The playlist's name. For Discovery, its name in the household's language |
| `ready` | `false`: the playlist has no work ready to show, and `show` answers `empty-playlist`. Always `true` for Discovery, which finds its works when asked |
| `on` | The switch of the playlist in **Continuous artwork**, for the whole household. A playlist with dates can be on and wait for them. A TV with its own sources does not change this |
| `tile_url` | The [tile](#get-apiv1artworksidtilejpg) of one of its works, or `null` without a work. A playlist that is not ready can have one. For Discovery, the last work it found that is still here |

### `GET /api/v1/playlists/<id>/artworks?cursor=`

The works of one playlist, in its order: those added to it, then those of the collections it follows, each once. A work that has not been on a TV yet is listed too. The answer has the form and the pages of [`artworks`](#get-apiv1artworkskindcursor): 24 `artworks`, then `next_cursor`.

With `discovery` as `id`: the works Discovery found that are still here, the last one first, including those you kept.

An unknown playlist gets 404 `{"status": "unknown-playlist"}`. A cursor that is not in the playlist, such as a work taken out of it meanwhile, gets 400 `{"status": "bad-cursor"}`: start again from the first page.

### `GET /api/v1/explorer`

The rows of **Explore**: what the household can browse by theme, genre, museum and epoch. Names are in the household's language. The household's content filter and museums apply, as on the Explore page.

No `GET` route under `/explorer` asks a museum: they read the catalogue that Art Frames stored. To act on a work of Explore, send its `work` to [`show`](#post-apiv1show), [`explorer/keep`](#post-apiv1explorerkeep) or [`radio`](#post-apiv1radio).

```json
{
  "themes": [{"key": "winter", "name": "Snow and winter", "count": 498, "tile_url": "/api/v1/explorer/thumbs/commons/29840616.webp"}],
  "genres": [{"key": "landscapes", "name": "Landscapes", "count": 7261, "tile_url": "…"}],
  "museums": [{"key": "rijks", "name": "Rijksmuseum", "count": 2844, "tile_url": "…"}],
  "epochs": [{"key": "1870-1914", "name": "1870 – 1914", "style": "Impressionism and Belle Époque", "count": 9915, "tile_url": "…"}]
}
```

| Field | Meaning |
| --- | --- |
| `key` | Send it to `explorer/works` and `explorer/filters` as `theme`, `genre`, `museum` or `epoch` |
| `count` | How many works `explorer/works` gives for it |
| `tile_url` | The [thumbnail](#get-apiv1explorerthumbsmuseumnumberwebp) of one of its works. In one row, two entries have the same one only when there is no other |
| `style` | Epochs only: the style of these years, for a second line |

An entry without a work is left out, and so is a theme of fewer than 40 works. A row is empty while the catalogue is not filled yet.

### `GET /api/v1/explorer/works?theme=&genre=&museum=&epoch=&cursor=`

The works that all the filters given let through, 24 per page. Every filter is optional.

```json
{
  "total": 215,
  "works": [{
    "work": "commons:29840616", "id": null, "kind": null,
    "title": "Street in Røros in Winter", "artist": "Harald Sohlberg", "year": "1903", "museum": "Wikimedia Commons",
    "tile_url": "/api/v1/explorer/thumbs/commons/29840616.webp", "picture_url": "/api/v1/explorer/thumbs/commons/29840616.webp"
  }],
  "next_cursor": "24"
}
```

| Field | Meaning |
| --- | --- |
| `total` | How many works the filters let through, on all pages |
| `work` | The name of the work in Explore: the museum's key, `:`, the museum's number. Send it to `show`, `explorer/keep` or `radio` |
| `id`, `kind` | When the work is already in Art Frames: its artwork `id`, and `"selection"` (My selection) or `"discovery"`. Otherwise both are `null` |
| `title`, `artist`, `year`, `museum` | As for [every artwork](#get-apiv1artworkskindcursor) |
| `tile_url` | The [thumbnail](#get-apiv1explorerthumbsmuseumnumberwebp) of the catalogue: the whole work, without a mat |
| `picture_url` | With an `id`, the [whole picture](#get-apiv1artworksidpicturejpg). Without one, the thumbnail again: Art Frames has nothing larger |

For the next page, send `next_cursor` as `cursor`, with the same filters. It is `null` on the last page. The catalogue grows at night: a list read meanwhile can repeat or miss a work.

### `GET /api/v1/explorer/filters?theme=&genre=&museum=&epoch=`

What these works can be narrowed by, with the same filters as `explorer/works`:

```json
{
  "theme": {"total": 9915, "values": [{"key": "winter", "name": "Snow and winter", "count": 215}]},
  "genre": {"total": 215, "values": [{"key": "landscapes", "name": "Landscapes", "count": 150}]},
  "museum": {"total": 215, "values": [{"key": "rijks", "name": "Rijksmuseum", "count": 12}]},
  "epoch": {"total": 498, "values": [{"key": "1870-1914", "name": "1870 – 1914", "style": "Impressionism and Belle Époque", "count": 215}]}
}
```

- **Each list follows the other filters but not its own.** With `theme=winter&epoch=1870-1914`, `epoch` has every epoch of the theme, and `genre` counts only the works of that theme and epoch.
- `count` is the `total` of `explorer/works` once that value is chosen.
- `total` is the count without this filter, for a line "All". It is not the sum of the list: a work can have several genres and themes, or no genre and no epoch.
- A value that would give no work is left out.
- `style` is `null` with the genre `asia` or `photographs`, which these styles do not describe.

`explorer/works` and `explorer/filters` can refuse a request, and all three routes can answer 503:

| Code | `status` | Why |
| --- | --- | --- |
| 400 | `bad-filter` | No such theme, genre, museum or epoch, or the household has turned that museum off |
| 400 | `bad-cursor` | `explorer/works`: not a `next_cursor` |
| 503 | `unreadable-catalogue` | The catalogue cannot be read for now |

### `GET /api/v1/explorer/thumbs/<museum>/<number>.webp`

The catalogue's thumbnail of a work: the whole work as a WebP image, 400 px on its long side at most. Use `tile_url` as it is. It is sent with `Cache-Control: private, max-age=86400`. A thumbnail that is not stored gets 404 `{"status": "unknown-work"}` and is never downloaded.

### `POST /api/v1/explorer/keep`

Adds a work of Explore to **My selection**. A work that is already a discovery is kept, and one already in My selection stays there: no duplicate, so a retry is safe. Nothing is sent to a TV.

```sh
curl -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"work": "commons:29840616"}' http://192.0.2.10:8765/api/v1/explorer/keep
```

The answer is 202 `{"job": "…"}` at once: the job downloads the image from the museum. Follow it with [`jobs`](#get-apiv1jobsid) until `state` is `kept` or `refused`; `artwork` is then the `id` of the work. It does not wait for the commands of a TV.

| Code | `status` | Why |
| --- | --- | --- |
| 400 | `bad-request` | Not a JSON object, or no `work` |
| 404 | `unknown-work` | No such work in Explore, or the household has turned that museum off |
| 429 | `queue-full` | Too many works are waiting to be kept |
| 503 | `unreadable-catalogue` | The catalogue cannot be read for now |

### `GET /api/v1/layouts`

The installed layouts. The built-in Artwork is not listed.

```json
{"layouts": [{"id": "weather", "name": "Weather", "ready": true}, {"id": "photos", "name": "Photos", "ready": false}]}
```

`ready` is `false` while the layout still needs a private setting, such as an album link. Set it on the layout's page. A TV with a custom website folder shows no layout, even though they are listed here.

### `POST /api/v1/show`

Shows one artwork, one work of Explore, one layout or one playlist on a TV now, then holds it there. Send a JSON object:

```sh
curl -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"tv": "main", "artwork": "…"}' http://192.0.2.10:8765/api/v1/show
```

| Field | Meaning |
| --- | --- |
| `tv` | The TV's ID, `main` by default |
| `artwork` | An artwork's `id`. Send one of `artwork`, `work`, `layout` and `playlist`, not several |
| `work` | A work of [Explore](#get-apiv1explorerworksthemegenremuseumepochcursor), such as `commons:29840616`. See [below](#work) |
| `layout` | A layout's `id`, as "Show now" on the pages |
| `playlist` | A playlist's `id`, or `discovery`: a new work is then found first, so the job takes longer. A work of it shows at once, and until the hold ends every change of work on this TV takes one of its works, at the artwork rhythm of Household settings. Other TVs and what is switched on in **Playing** do not change. `resume`, or the end of the hold, gives the automatic choice back |
| `hold` | `next-change` (default: until the schedule changes next, 4 hours at most), `hour`, or `resumed` (until you resume) |
| `artMode` | `false` (default), or `true`: switch a TV in TV mode to Art Mode to show the choice |

The answer is 202 `{"job": "…"}`: the command waits in the TV's queue. Follow it with `jobs`. Like "Show now", it never wakes the TV and, without `artMode`, never leaves a programme. The hold starts only when the TV takes the picture.

| Code | `status` | Why |
| --- | --- | --- |
| 400 | `bad-request` | Not a JSON object, not exactly one of `artwork`, `work`, `layout` and `playlist`, or `artMode` that is not `true` or `false` |
| 400 | `bad-hold` | An unknown `hold` |
| 404 | `unknown-tv`, `unknown-artwork`, `unknown-layout`, `unknown-playlist` | No such TV, artwork, layout or playlist |
| 404 | `unknown-work` | No such work in Explore, or the household has turned that museum off |
| 409 | `empty-playlist` | The playlist has no work ready to show. No hold started |
| 409 | `needs-setup` | The layout still needs a private setting |
| 429 | `queue-full` | This TV already has too many commands waiting |
| 503 | `unreadable-catalogue` | `work`: the catalogue cannot be read for now |

#### `work`

- **The job downloads the image, not the request.** It takes longer than for an `artwork`. When the museum fails, the job is `refused` with `museum-failed` or `no-image`.
- **Showing is not keeping.** The work becomes a discovery, not a work of My selection. Art Frames removes it 30 days after a TV last showed it, or 30 days after the download if no TV took it. To keep it, send the `artwork` of the job to [`keep`](#post-apiv1artworksidkeep), or the same `work` to [`explorer/keep`](#post-apiv1explorerkeep).
- A work already in Art Frames is shown as it is, without a new download or a duplicate.
- A person chose this work, so what Art Frames never picks by itself is accepted: a work without a description, or one hidden with **Never show again**.

#### `artMode`

Send `"artMode": true` when the person asks to see the choice now, even over a programme or an app. For a TV that is on and in TV mode, Art Frames:

1. sends the picture and selects it without showing it,
2. reads power and Art Mode again, then asks for Art Mode once,
3. waits up to 15 seconds for Art Mode, then shows the picture.

It never sends a remote key. A TV in standby, off or in an unknown state gets no request. Art Frames sends nothing before the TV's art channel says it is ready, and does not repeat a request that got no reply.

Selecting a picture turns the TV's own artwork rotation off (seen on a 2019 Frame: `auto_rotation_changed: off`).

### `POST /api/v1/radio`

Starts the radio **More like this** on a TV: new works close to one artwork, one after the other. Send a JSON object:

```sh
curl -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"tv": "main", "artwork": "…"}' http://192.0.2.10:8765/api/v1/radio
```

| Field | Meaning |
| --- | --- |
| `tv` | The TV's ID, `main` by default |
| `artwork` | The `id` of the artwork to start from: a discovery or a work of My selection. Send `artwork` or `work`, not both |
| `work` | A work of [Explore](#get-apiv1explorerworksthemegenremuseumepochcursor) to start from. It is not added to Your artwork |
| `artMode` | As for [`show`](#artmode): `false` by default |

The choices are those the form starts with: every label of the work except its period, a new work every 15 minutes, for 2 hours. The household's filters, museums and "Never show again" list apply, as everywhere.

The answer is 202 `{"job": "…"}`. The job looks for a first work, then shows it, so it takes longer than `show`. The radio starts only when the TV takes the picture. It replaces any other choice by hand on that TV. A radio is then in [`state`](#get-apiv1statetvmain) as `radio`:

```sh
curl -H "Authorization: Bearer $TOKEN" http://192.0.2.10:8765/api/v1/jobs/…       # until "state" is "shown"
curl -H "Authorization: Bearer $TOKEN" "http://192.0.2.10:8765/api/v1/state?tv=main"
```

| Code | `status` | Why |
| --- | --- | --- |
| 400 | `bad-request` | Not a JSON object, not exactly one of `artwork` and `work`, or `artMode` that is not `true` or `false` |
| 404 | `unknown-tv`, `unknown-artwork`, `unknown-work` | No such TV, artwork or work of Explore |
| 409 | `too-little-known` | Too little is known about this artwork to find others like it. Has a `message` in the household's language |
| 429 | `queue-full` | This TV already has too many commands waiting |
| 503 | `unreadable-catalogue` | `work`: the catalogue cannot be read for now |

### `POST /api/v1/radio/next`

Goes on to the radio's next work now: `{"tv": "main"}` gets 202 `{"job": "…"}`. It never wakes the TV or leaves a programme: the work then changes when the TV is back in Art Mode. When nothing close is left, the radio ends and the schedule shows.

Without a radio on that TV, the answer is 409 `{"status": "no-radio"}`. `unknown-tv`, `bad-request` and `queue-full` are as for `radio`.

To stop the radio, send [`resume`](#post-apiv1resume).

### `POST /api/v1/resume`

Ends the hold of a TV, a radio included: `{"tv": "main"}` gets `{"status": "resumed"}`. It sends nothing itself; the next scheduler pass shows what the schedule says, such as the artwork of the day. A `show` or a `radio` that is still queued or running holds its picture afterwards, so wait for its job first.

### `GET /api/v1/jobs/<id>`

```json
{"id": "…", "tv": "main", "state": "refused", "reason": "watching", "message": "A TV programme is playing. Switch to Art Mode before sending an image."}
```

`state` is `queued`, `running`, `shown`, `kept` (`explorer/keep` only), `refused` or, with `artMode` only, `unconfirmed`: the TV did not reply, so this is neither a success nor a failure. `reason` is set for `refused` and `unconfirmed`, and `message` says the result in the household's language.

A finished `show` with `work`, or `explorer/keep`, also has `artwork`: the `id` of the work in Your artwork, for `keep` or `hide`. It is set even when the TV refused the picture, and `null` when the work could not be downloaded.

A finished command that asked for `artMode` also has `art_mode`:

| `art_mode` | Meaning |
| --- | --- |
| `switched` | Art Frames switched the TV to Art Mode |
| `already` | The TV was already in Art Mode |
| `tv-mode` | The TV stayed in TV mode. No hold started |
| `unconfirmed` | The TV did not reply. With `reason` `unconfirmed`, the request went out and the hold started. With `no-reply`, no Art Mode request went out and no hold started |
| `null` | Art Mode was not reached: see `reason` |

| `reason` | Why nothing is confirmed on screen |
| --- | --- |
| `watching` | A TV programme is playing |
| `tv-mode` | `artMode`: the TV stayed in TV mode, or took no picture there |
| `no-reply` | `artMode`: the TV stopped replying before the Art Mode request |
| `asleep` | The TV is in standby or off |
| `unknown` | The TV's viewing state could not be confirmed |
| `unpaired` | The TV is not paired |
| `changed` | The TV left Art Mode during the update |
| `blanked`, `room-empty` | The screen is blank: a test, or the room sensor |
| `busy` | Another update ran for too long |
| `unconfirmed` | The picture was sent and the hold started, but the TV did not confirm the switch |
| `pending` | The website is still preparing data |
| `not-ready` | `radio/next`: no other work is ready yet. The one on screen stays |
| `no-radio` | `radio/next`: the radio ended before the command ran |
| `nothing-close` | `radio`: nothing new is close to this artwork for now |
| `no-catalogue` | `radio`: Explore has gathered no work to offer yet |
| `museum-failed` | `radio`, `work`: a museum did not answer. Try again in a few minutes |
| `no-image` | `work`: the museum gives no image of this work that Art Frames can use. Another try rarely helps |
| `backoff` | The last update failed. The scheduler tries again in a few minutes |
| `cancelled` | The command was cancelled before it started |
| `failed` | The update failed |

Art Frames keeps jobs in memory only: after a restart, or after many newer commands, an old ID gets 404 `{"status": "unknown-job"}`.
