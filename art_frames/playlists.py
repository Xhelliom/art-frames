"""Themed playlists: their yearly period, which of them the daily artwork takes, and theme words in English.

A playlist holds works added by hand and is fed by saved searches (Library.playlists()). Its period is a
pair of (month, day), repeated each year, and may cross New Year. During its period a playlist replaces
every other source of the daily artwork; out of it, it plays only when checked among them.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

# My selection among cfg.art.daily_sources; the others are saved searches and playlists.
SELECTION = "selection"
WORKS = "works"  # a playlist's turn that shows a work it already has; its other turns name a saved search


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


def sources(cfg, library, day: str):
    """What the daily artwork takes turns from on the change ``day`` (an art period), and whether that is a
    season: the playlists whose period it is in, else the checked sources that still exist."""
    on = date.fromisoformat(day[:10])
    lists = library.playlists()
    season = [item["id"] for item in lists if in_season(item, on)]
    if season:
        return season, True
    known = {SELECTION, *(item["id"] for item in lists), *(item["id"] for item in library.searches())}
    return [source for source in cfg.art.daily_sources if source in known], False


def following(items, previous):
    """The item whose turn comes after ``previous``; the first one when ``previous`` is not among them."""
    return items[(items.index(previous) + 1) % len(items) if previous in items else 0]


def of_day(cfg, library, day: str):
    """The playlist the change ``day`` shows on this TV, or None, and whether it is in its season.

    It gives the day its source when it has none yet, so that the sources keep taking turns. A day that
    already shows a work keeps its source, unless a season started.
    """
    checked, season = sources(cfg, library, day)
    lists = {item["id"] for item in library.playlists()}
    turn = library.art_turn(day)
    if turn and turn["source"] in checked:
        source = turn["source"]
    elif not lists.intersection(checked) or not season and library.is_chosen(day):
        return None, False
    else:
        source = following(checked, library.previous_art_source(day))
        library.set_art_turn(day, source, done=source == SELECTION)
    return (source if source in lists else None), season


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
