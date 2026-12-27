"""The radio "More like this": a choice by hand on one TV that goes on by itself.

It starts from one work, the labels kept among its own, a rhythm and an end. Its works are discoveries
(search_id playlists.RADIO), a few of them made ready ahead. The household's rhythm of the artwork is neither read nor
changed.

A radio is a dict in the TV's hold (rotation.Hold.radio), so it survives a restart and ends with the hold:

- id, start (the work it comes from), tags (the labels kept), every (minutes), since;
- all (every label of the start), genre: what widens the search once the tags have nothing new left, and step, how far
  that went (similar.widened);
- shown and ready: the IDs of its works, in order; next_at: when the next one is due;
- tried_at: the last search that failed; dry: nothing close is left;
- playlist: the one it was made into.

This module makes a radio and finds its works. rotation.py keeps it, and the controller shows it.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, time, timedelta

from flask_babel import gettext as _

from . import artwork, providers, similar
from .explorer import rules
from .filters import YEARS, SearchFilters
from .library import SEARCH_NAME_MAX
from .playlists import RADIO

log = logging.getLogger(__name__)
EVERY = (15, 60)  # minutes between two works
ENDS = ("2h", "midnight", "stop")  # in two hours, at the next midnight, or until someone stops it
AHEAD = 2  # works made ready at most
RETRY = timedelta(minutes=5)  # before a search that failed is tried again
START = ("source", "source_id", "title", "artist", "year")
FEEDING_SEARCHES = 3  # saved searches a playlist gets at most, besides the themes
# The word that finds a label in the museums, where the first of similar.SUBJECTS is not the best one.
QUERIES = {
    "flowers": "flowers", "tables": "still life", "boats": "ships", "mountains": "mountains", "night": "night",
    "trains": "railway", "cattle": "cattle", "wildlife": "animals", "farming": "harvest",
    # The genres.
    "still-life": "still life", "myths": "mythology", "cities": "city", "landscapes": "landscape",
    "animals": "animals", "daily-life": "interior", "asia": "Asia",
}


class NoRadio(ValueError):
    """No radio plays on this TV."""


class NothingClose(ValueError):
    """The radio found no first work. ``miss`` says why: "close", "catalogue" or "failed" (artwork.DISCOVERY_MISS)."""

    def __init__(self, miss):
        super().__init__({
            "catalogue": _("Explore has no work to offer yet."),
            "failed": _("A museum did not answer. Try again in a few minutes."),
        }.get(miss) or _("Nothing new is close to this work for now."))
        self.miss = miss


def tags(start, catalogue):
    """The labels to offer before a radio from ``start``, as (tag, whether it is kept at first). The period starts
    off: it says little. similar.tag_text(tag, start["artist"]) puts one in words."""
    found = similar.offered(similar.labels(start, catalogue))
    return [(tag, not tag.startswith("epoch:") or len(found) == 1) for tag in found]


def end(choice, now):
    """When a radio with this end (one of ENDS) stops, or None."""
    if choice == "2h":  # two real hours, also on the night the clock changes
        return (now.astimezone(UTC) + timedelta(hours=2)).astimezone(now.tzinfo)
    if choice == "midnight":
        return datetime.combine(now.date() + timedelta(days=1), time(), tzinfo=now.tzinfo)
    return None


def plan(start, catalogue, now, *, kept=None, every=EVERY[0], until=ENDS[0]):
    """A radio from ``start``, a work of the library or of Explorer's catalogue, and when it ends: (radio, datetime
    or None). ``kept`` are the tags kept among those of tags(), by default those it starts with. Raises ValueError."""
    if every not in EVERY or until not in ENDS:
        raise ValueError("Unknown rhythm or end of a radio")
    offers, found = tags(start, catalogue), similar.labels(start, catalogue)
    if not offers:
        raise ValueError(_("Too little is known about this work to find others like it."))
    kept = [tag for tag, on in offers if (on if kept is None else tag in kept)]
    if not kept:
        raise ValueError(_("Keep at least one label."))
    # A work of the catalogue has a number there, which means nothing in the library.
    own = start["id"] if isinstance(start.get("id"), str) else f"{start['source']}:{start['source_id']}"
    return {"id": str(uuid.uuid4()), "start": {"id": own, **{key: start[key] for key in START}, "work_type": found.kind},
            "tags": kept, "all": [tag for tag, _on in offers], "genre": found.genre,
            "every": every, "since": now.isoformat(), "step": 0, "shown": [], "ready": [], "next_at": None,
            "tried_at": None, "dry": False, "playlist": None}, end(until, now)


def name(radio):
    """What a radio is called, in the language of the page, short enough for a playlist."""
    title = radio["start"]["title"]
    room = SEARCH_NAME_MAX - len(_("More like “%(title)s”", title=""))
    return _("More like “%(title)s”", title=title if len(title) <= room else title[:room - 1].rstrip() + "…")


# Finding its works


def find(cfg, library, searcher, catalogue, radio):
    """Import a new work for the radio: (its ID, the step it was found at, ""), or (None, the step, why): "close"
    once even the widest labels have nothing new, "catalogue" when Explorer has gathered nothing, "failed" for now.
    Call it with artwork.discovering held."""
    content, step, item = artwork.household_content(cfg), radio["step"], None
    if catalogue is None:
        return None, step, "catalogue"
    for _try in range(artwork.TRIES):
        item = None
        try:
            item, step = _closest(cfg, library, searcher, catalogue, radio, step, content)
            if item is None:
                return None, step, "close" if artwork.works_to_discover(cfg, catalogue) else "catalogue"
            return providers.import_discovery(library, item["source"], item["source_id"], content, search_id=RADIO,
                                              reason=item["reason"], close_to=item["start"]), step, ""
        except Exception as error:  # whatever a museum or a picture does, the work on screen stays
            log.warning("A new work could not be prepared for a radio: %s", type(error).__name__)
            if item is None or artwork.passing(error):
                break
            library.mark_seen(item["source"], item["source_id"])  # it would fail again: go on to the next
    return None, step, "failed"


def _closest(cfg, library, searcher, catalogue, radio, step, content):
    """The next suggestion, or None, and the step of similar.widened() it was found at."""
    history = [{**art, "start": art["close_to"], "aside": art["reason"].startswith("aside:")}
               for art in works(library, radio["shown"][-20:] + radio["ready"])]
    steps = similar.widened(radio["tags"], radio["all"], radio["genre"])
    for number in range(step, len(steps)):
        for after in (history, ()) if history else ((),):  # variety first; a radio on one artist cannot have it
            if found := similar.near(library, catalogue, cfg.art.sources, start=radio["start"], wanted=steps[number],
                                     content=content, after=after, searcher=searcher):
                return found[0], number
    return None, step


def works(library, art_ids):
    """The artworks of these IDs that still exist, in this order."""
    known = {art["id"]: art for art in library.all()}
    return [known[art_id] for art_id in art_ids if art_id in known]


# Making it a playlist


def feeds(cfg, radio):
    """What goes on filling the playlist a radio becomes: (the themes of Explorer it follows, [(name, criteria)] of the
    searches to save). The themes kept, the artist, and without a theme the subjects or the genre; else its period.
    The names are in the language of the page."""
    wanted, start = similar.only(radio["tags"]), radio["start"]
    dates = next(((first, last) for key, first, last in rules.EPOCHS if key == wanted.epoch), (None, None))
    begin, last = (year if year in YEARS else None for year in dates)
    kind = "photograph" if start["work_type"] == "photograph" else "painting"
    searches = []

    def search(label, query, **more):
        criteria = SearchFilters(query=query, types=(kind,), orientation="landscape", date_begin=begin, date_end=last,
                                 content=artwork.household_content(cfg), **more).to_dict()
        criteria.pop("museums")
        searches.append((label[:SEARCH_NAME_MAX], criteria))

    if wanted.artist:
        artist = similar.tag_text("artist:" + wanted.artist, start["artist"] or "")
        search(artist, artist, artist=True)
    if not wanted.themes:
        for tag in [f"subject:{key}" for key in sorted(wanted.subjects)] or [f"genre:{key}" for key in wanted.genres[:1]]:
            key = tag.partition(":")[2]
            search(similar.tag_text(tag), QUERIES.get(key) or similar.SUBJECTS[key][1].split()[0])
    if not (searches or wanted.themes):
        search(name(radio), kind)
    return [f"collection:{key}" for key in sorted(wanted.themes)], searches[:FEEDING_SEARCHES]
