"""The ready-made playlists shipped with Art Frames: one TOML file each in ``ready_playlists``.

A file holds the playlist's "name" (English: translated when a page is drawn), its place in the list ("order"),
an optional "period" and "feature" (the dates it is put forward), each two [month, day], its "searches", the themes of Explorer it
"follows" ("collection:<key>", explorer/rules.py) and the "works" chosen by hand, as "provider:id". scripts/check_ready_playlists.py asks the museums about those again.

A search has "en", the words the museums are asked, "fr", its name in French, and may have "providers"
(every enabled one without), "artist" (the words are an artist's name) and "work_type".
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from . import providers
from .providers.content import screen

FOLDER = Path(__file__).parent / "ready_playlists"
NAME_CONTEXT = "ready playlist"  # of the names in the translation catalogs
# The search_id of a work chosen by hand, followed by its playlist's key.
CHOSEN = "ready:"
# What a work chosen by hand is screened with.
EVERYTHING = providers.ContentFilter(**{kind: frozenset(providers.CATEGORIES) for kind in providers.WORK_TYPES})


@dataclass(frozen=True)
class Ready:
    key: str
    name: str
    order: int
    period: tuple | None
    feature: tuple | None
    searches: tuple
    works: tuple  # (provider, ID)
    follows: tuple  # feeds of Explorer


def _days(value):
    return tuple(tuple(day) for day in value) if value else None


def _read(path):
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    return Ready(key=path.stem, name=data["name"], order=data["order"], period=_days(data.get("period")),
                 feature=_days(data.get("feature")), searches=tuple(data["searches"]),
                 works=tuple(tuple(work.split(":", 1)) for work in data["works"]),
                 follows=tuple(data["follows"]))


@cache
def catalogue():
    """Every ready-made playlist, in the order they are offered."""
    return tuple(sorted(map(_read, FOLDER.glob("*.toml")), key=lambda item: item.order))


def state_key(key):
    """Where the library keeps the ID of the playlist made from this one."""
    return "ready_playlist:" + key


def added(library, item, *names):
    """Whether the household has this one: made from it and still there, or one of the same name."""
    made = library.state(state_key(item.key))
    if made and library.has_playlist(made):
        return True
    wanted = {name.casefold() for name in (item.name, *names)}
    return any(playlist["name"].casefold() in wanted for playlist in library.playlists())


def problems(record, width, height):
    """Why a museum's record, with the size of its image, cannot stay among the works chosen by hand: it must be
    public domain or CC0, wider than high, in 4K and without nudity or violence, whatever its type (the default
    filter lets violence through in paintings: no Massacre of the Innocents at Christmas). Empty: it can."""
    record = {**record, "width": width, "height": height}
    found = list(screen(record, EVERYTHING))
    if record.get("license") not in ("CC0", "PD"):
        found.append("not public domain")
    if width and height:
        if width <= height:
            found.append("not landscape")
        if not providers.covers_4k(width, height):
            found.append("not 4K")
    return found


def import_work(library, playlist_id, key, source, object_id, content):
    """Put a work chosen by hand in the playlist, as a discovery that plays at once: it stays out of My
    selection. A work the household rejected stays out."""
    if library.is_blacklisted(source, object_id):
        return
    art_id = library.find(source, object_id) or providers.import_discovery(
        library, source, object_id, content, search_id=CHOSEN + key)
    library.add_to_playlist(playlist_id, [art_id], ready=True)
