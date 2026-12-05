"""The sensitive-content filter: what a candidate shows, judged from its title and its museum's subjects.

Only texts are read, never the picture, so the filter errs on the side of leaving out: a work without
subjects, or whose type, size or licence is unknown, is a doubt, and a doubt is left out like a flag.
"""

from __future__ import annotations

import re
import unicodedata

from .base import CATEGORIES, LICENSES, WORK_TYPES, ContentFilter

DOUBTS = ("type", "content", "size", "license")


def _folded(text):
    """Words in lower case without accents, one space apart."""
    text = unicodedata.normalize("NFKD", text.casefold())
    return " ".join(re.findall(r"[^\W_]+", "".join(c for c in text if not unicodedata.combining(c))))


def _words(*patterns):
    return re.compile(r"\b(" + "|".join(patterns) + r")\b")


# English then French, as _folded() writes them.
TERMS = {
    "nudity": _words(
        r"nudes?|nudity|naked|undressed|topless|breasts?|erotic\w*|sexual\w*|sex|prostitut\w*|brothels?",
        r"courtesans?|bathers?|bathing|odalisques?|bacchanal\w*|nymphs?|orgy|orgies|phall\w+|genitals?",
        r"susannah? and the elders|leda",
        r"nue?s?|nudite|denude\w*|baigneu(r|se)s?|erotisme|erotiques?|seins?|sexes?|nymphes?|maisons? closes?",
        r"suzanne et les vieillards",
    ),
    "violence": _words(
        r"wars?|warfare|wartime|battles?|battlefields?|combats?|massacres?|slaughter\w*|murder\w*|assassin\w*",
        r"kill(s|ed|er|ers|ing|ings)?|deaths?|dead|dying|corpses?|cadavers?|skulls?|skeletons?|blood(y|ied)?",
        r"bleeding|executions?|executed|behead\w*|decapitat\w*|severed|guillotine\w*|gallows|hanged|tortur\w*",
        r"martyr\w*|crucif\w+|calvary|lamentation|pieta|entombment|descent from the cross|flagellation",
        r"wounds?|wounded|violence|violent|suicides?|rape|raped|holofernes|salome|(saint|st) sebastian",
        r"hell|inferno|last judge?ment|macabre|vanitas|slain|victims?|atrocit\w+",
        r"guerres?|batailles?|carnages?|meurtres?|tueries?|morte?s?|mourante?s?|cadavres?|squelettes?",
        r"sang|sanglante?s?|pendue?s?|potence|supplices?|calvaire|mise au tombeau|descente de croix",
        r"blessee?s?|blessures?|violee?s?|enfers?|vanite",
    ),
}
PAINTED_NUDES = _words(r"venus|aphrodite")  # in a photograph, more likely the planet
SKULL = re.compile(r"\bcrânes?\b")  # with its accent: "cranes" are birds
STILL_LIFE = re.compile(r"\bnatures? mortes?\b")


def flags(item):
    """The categories a candidate's title or subjects belong to, in the order of CATEGORIES."""
    raw = [str(text) for text in (item.get("title"), *(item.get("subjects") or [])) if text]
    texts = [STILL_LIFE.sub(" ", _folded(text)) for text in raw]
    found = {category for category, terms in TERMS.items() if any(terms.search(text) for text in texts)}
    if item.get("work_type") != "photograph" and any(PAINTED_NUDES.search(text) for text in texts):
        found.add("nudity")
    if any(SKULL.search(unicodedata.normalize("NFC", text.casefold())) for text in raw):
        found.add("violence")
    return tuple(category for category in CATEGORIES if category in found)


def screen(item, content: ContentFilter):
    """Why a candidate is left out: excluded categories, then doubts. Empty: it may be shown and imported."""
    kind = item.get("work_type")
    excluded = content.excluded(kind)
    reasons = [category for category in flags(item) if category in excluded]
    doubts = (
        kind not in WORK_TYPES,
        not item.get("subjects"),
        not (item.get("width") and item.get("height")),
        item.get("license") not in LICENSES,
    )
    return (*reasons, *(name for name, doubted in zip(DOUBTS, doubts, strict=True) if doubted))
