"""Themed playlists: their yearly period, which of them the daily artwork takes, and theme words in English.

A playlist holds works added by hand and is fed by saved searches, museums and themes (Library.playlists()). Its period is a
pair of (month, day), repeated each year, and may cross New Year. During its period a playlist replaces
every other source of the daily artwork; out of it, it plays only when checked among them.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

# My selection among cfg.art.daily_sources; the others are Discovery, saved searches and playlists.
SELECTION = "selection"
# Discovery, off by default: at each of its turns, a new work close to those the household keeps (artwork.py).
DISCOVERY = "discovery"
# The search_id of the works a radio brings (radio.py). A radio is chosen by hand on one TV: it is no source.
RADIO = "radio"
RESERVED = (SELECTION, DISCOVERY)  # the sources that are no playlist
WORKS = "works"  # a playlist's turn that shows a work it already has; its other turns name a saved search or a feed of Explorer


def in_season(playlist, day: date):
    """Whether ``day`` is in the playlist's period, both ends included. A playlist without one never is."""
    start, end = playlist["starts"], playlist["ends"]
    if start is None:
        return False
    today = (day.month, day.day)
    if start <= end:
        return start <= today <= end
    return today >= start or today <= end


def season_end(playlist, day: date):
    """The date the period running on ``day`` ends."""
    month, last = playlist["ends"]
    year = day.year + ((day.month, day.day) > (month, last))
    try:
        return date(year, month, last)
    except ValueError:  # 29 February in a common year
        return date(year, month, 28)


# What a source of the daily artwork does (playing()).
PLAYING = "playing"  # it takes its turns
DATES_ONLY = "dates_only"  # it has dates and plays only during them
ALL_YEAR = "all_year"  # checked all year, and alone during its dates
ALONE = "alone"  # its dates are running: it replaces the others
STOPPED = "stopped"  # it plays in no case
THIS_TV = "this_tv"  # this TV's own setting gives it its turns


def exception(cfg, library):
    """The sources this TV plays instead of the household's, those that still exist; [] when it follows the
    household. It wins over seasons and switches. With one TV there is no such thing."""
    if not (cfg.displays and cfg.daily_sources):
        return []
    known = {*RESERVED, *(item["id"] for item in library.playlists())}
    return [source for source in cfg.daily_sources if source in known]


def set_exception(configs, tv, chosen):
    """Store the sources of one TV ("main" or a display's ID); none means like the whole household."""
    def change(raw):
        where = raw if tv == "main" else next(item for item in raw["displays"] if item["id"] == tv)
        where["daily_sources"] = list(chosen) or None

    configs.mutate(change)


def forget(configs, source):
    """Take a deleted source out of every TV's own sources, and out of the blocks that name it: they show
    everything that plays again."""
    def change(raw):
        for where in (raw, *raw["displays"]):
            week = where["app_schedule"]["week"]
            for plan in (week["default"], *filter(None, week["days"].values())):
                for block in plan["blocks"]:
                    if block.get("source") == source:
                        del block["source"]
            if source in (where.get("daily_sources") or []):
                where["daily_sources"] = [item for item in where["daily_sources"] if item != source] or None

    configs.mutate(change)


def playing(cfg, library, day: str):
    """What each of My selection, Discovery and the playlists does on the change ``day``, by ID: one of PLAYING,
    DATES_ONLY, ALL_YEAR, ALONE or STOPPED; on a TV with its own sources, THIS_TV or STOPPED. My selection, checked while another playlist is alone, still
    reads PLAYING: it comes back when that one's dates end."""
    on = date.fromisoformat(day[:10])
    own = exception(cfg, library)
    if own:
        return {source: THIS_TV if source in own else STOPPED
                for source in (*RESERVED, *(item["id"] for item in library.playlists()))}
    checked = set(cfg.art.daily_sources)
    states = {source: PLAYING if source in checked else STOPPED for source in RESERVED}
    for item in library.playlists():
        if item["stopped"]:
            state = STOPPED
        elif item["starts"] is None:
            state = PLAYING if item["id"] in checked else STOPPED
        elif in_season(item, on):
            state = ALONE
        else:
            state = ALL_YEAR if item["id"] in checked else DATES_ONLY
        states[item["id"]] = state
    return states


def switch(configs, library, source, on: bool):
    """Switch My selection, Discovery or a playlist on or off for the whole household. A playlist without dates is
    checked among the daily sources or not; one with dates is stopped or not. The list is never left empty:
    My selection comes back."""
    if source not in RESERVED:
        item = library.get_playlist(source)
        dated = item["starts"] is not None
    else:
        dated = False
    if dated:
        library.set_playlist_stopped(source, not on)
        if on:
            return
    elif source not in RESERVED:
        library.set_playlist_stopped(source, False)

    def change(raw):
        daily = [item for item in raw["art"].get("daily_sources", [SELECTION]) if item != source]
        raw["art"]["daily_sources"] = [*daily, source] if on and not dated else daily or [SELECTION]

    configs.mutate(change)


DATES_MODES = ("with_rest", "only", "alone")  # no dates, among the rest / dates only / all year, alone in dates


def dates_mode(item, checked):
    """Which of the three choices of "Dates (option)" a playlist is in, ``checked`` being the daily sources."""
    if item["starts"] is None:
        return "with_rest"
    return "alone" if item["id"] in checked else "only"


def set_dates_mode(configs, library, playlist_id, mode):
    """Write the switch that goes with a dates choice (the dates themselves are saved by the caller): on
    for "with_rest" and "alone" (checked among the daily sources), "only" playing only in its dates."""
    library.set_playlist_stopped(playlist_id, False)

    def change(raw):
        daily = [item for item in raw["art"].get("daily_sources", [SELECTION]) if item != playlist_id]
        raw["art"]["daily_sources"] = [*daily, playlist_id] if mode != "only" else daily or [SELECTION]

    configs.mutate(change)


def convert_searches(configs, library):
    """Make each checked saved search that feeds no playlist a playlist of the same name, fed by it, and
    check that playlist in its place. Done once; run again, it finds nothing left to do."""
    fed = {key for item in library.playlists() for key in item["searches"]}
    checked = set(configs.load().art.daily_sources)
    swaps = {}
    for found in library.searches():
        if found["id"] in checked and found["id"] not in fed:
            playlist_id = library.add_playlist(found["name"])
            library.update_playlist(playlist_id, found["name"], None, [found["id"]])
            swaps[found["id"]] = playlist_id
    if swaps:
        configs.mutate(lambda raw: raw["art"].update(
            daily_sources=[swaps.get(item, item) for item in raw["art"]["daily_sources"]]))


def sources(cfg, library, day: str):
    """What the daily artwork takes turns from on the change ``day`` (an art period), and whether that is a
    season: the playlists whose period it is in, else the checked sources that still exist. A TV with its
    own sources takes turns from those, season or not. With Discovery on, My selection has no turn while it has
    no work to show: Discovery then brings masterpieces."""
    own = exception(cfg, library)
    if own:
        return _worth_a_turn(library, own), False
    on = date.fromisoformat(day[:10])
    lists = library.playlists()
    season = [item["id"] for item in lists if in_season(item, on) and not item["stopped"]]
    if season:
        return season, True
    known = {*RESERVED, *(item["id"] for item in lists if not item["stopped"]),
             *(item["id"] for item in library.searches())}
    return _worth_a_turn(library, [source for source in cfg.art.daily_sources if source in known]), False


def _worth_a_turn(library, checked):
    if DISCOVERY in checked and SELECTION in checked and not library.has_selection():
        return [source for source in checked if source != SELECTION]
    return checked


def following(items, previous):
    """The item whose turn comes after ``previous``; the first one when ``previous`` is not among them."""
    return items[(items.index(previous) + 1) % len(items) if previous in items else 0]


def of_day(cfg, library, day: str):
    """The playlist the change ``day`` shows on this TV, or None, and whether it is in its season."""
    source, season = source_of_day(cfg, library, day)
    return (None if source in RESERVED else source), season


def source_of_day(cfg, library, day: str):
    """The source of the change ``day`` on this TV: a playlist, DISCOVERY, else None (or SELECTION), and whether
    it is a playlist in its season.

    It gives the day its source when it has none yet, so that the sources keep taking turns. A day that
    already shows a work keeps its source, unless a season started.
    """
    checked, season = sources(cfg, library, day)
    lists = {item["id"] for item in library.playlists()}
    turn = library.art_turn(day)
    if turn and turn["source"] in checked:
        source = turn["source"]
    elif not {DISCOVERY, *lists}.intersection(checked) or not season and library.is_chosen(day):
        return None, False
    else:
        source = following(checked, library.previous_art_source(day))
        library.set_art_turn(day, source, done=source == SELECTION)
    return (source if source in lists or source in RESERVED else None), season


# The museums describe their works in English: the theme words a household is likely to type in French.
THEMES = {
    "noel": "christmas", "sapin": "christmas tree", "creche": "nativity", "hiver": "winter", "printemps": "spring", "ete": "summer", "automne": "autumn",
    "paques": "easter", "neige": "snow", "marine": "seascape", "marines": "seascape", "mer": "sea",
    "plage": "beach", "port": "harbor", "ports": "harbor", "bateau": "boats", "bateaux": "boats",
    "paysage": "landscape", "paysages": "landscape", "montagne": "mountain", "montagnes": "mountain",
    "foret": "forest", "forets": "forest", "arbre": "trees", "arbres": "trees", "riviere": "river",
    "rivieres": "river", "campagne": "countryside", "jardin": "garden", "jardins": "garden",
    "fleur": "flowers", "fleurs": "flowers", "ville": "city", "villes": "city",
    "nuit": "night", "ciel": "sky",
    "animaux": "animals", "oiseau": "birds", "oiseaux": "birds", "chat": "cats", "chats": "cats",
    "chien": "dogs", "chiens": "dogs", "cheval": "horses", "chevaux": "horses", "portraits": "portrait",
    "nature morte": "still life", "natures mortes": "still life", "vendanges": "grape harvest",
}


def english(words):
    """The theme ``words`` as the museums are asked: a known French theme in English, any other as typed."""
    typed = words.strip()
    folded = unicodedata.normalize("NFKD", typed.casefold())
    folded = " ".join(re.findall(r"[^\W_]+", "".join(c for c in folded if not unicodedata.combining(c))))
    return THEMES.get(folded, typed)
