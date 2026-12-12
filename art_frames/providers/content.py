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
        r"susannah? and the elders|leda|shunga",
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
FRENCH_STILL_LIFE = re.compile(r"\bnatures? mortes?\b")  # "morte" is part of the name of the genre
# In French, English, Dutch and German, also inside a compound such as "jachtstilleven".
STILL_LIFE = _words(FRENCH_STILL_LIFE.pattern, r"still li(?:fe|fes)", r"\w*stilleven\w*", r"\w*stil{2,3}eben\w*")
# What a still life shows without being violent: game, and the skull (or crâne) of a vanitas.
STILL_LIFE_TERMS = _words(r"dead|deaths?|skulls?|vanitas|vanites?|morte?s?")
# Names and set phrases that only sound violent: places, a feast, plants, a ship, an instrument, a rank.
NAMES = _words(
    r"dead sea(?: scrolls)?|death valley|day of the dead|book of the dead|aigues mortes|hell s half acre",
    r"hell gate|skull rock",
    r"dead (?:(?:beech|oak|pine|elm|willow|birch) )?(?:trees?|branch(?:es)?)",
    r"bleeding hearts?|dragon s blood|(?:man|men) of war|joueu(?:r|se) de viole|prince(?:ss|sse)? of the blood",
)


def triggers(item):
    """The words of a candidate's title or subjects that flag it: {category: words}, without the other ones."""
    raw = [str(text) for text in (item.get("title"), *(item.get("subjects") or [])) if text]
    folded = [_folded(text) for text in raw]
    # Never in a photograph, which shows the real thing.
    still_life = item.get("work_type") != "photograph" and any(STILL_LIFE.search(text) for text in folded)
    texts = [NAMES.sub(" ", FRENCH_STILL_LIFE.sub(" ", text)) for text in folded]
    found = {category: [m[0] for text in texts for m in terms.finditer(text)] for category, terms in TERMS.items()}
    if item.get("work_type") != "photograph":
        found["nudity"] += [m[0] for text in texts for m in PAINTED_NUDES.finditer(text)]
    found["violence"] += [m[0] for text in raw for m in SKULL.finditer(unicodedata.normalize("NFC", text.casefold()))]
    if still_life:
        found["violence"] = [
            word for word in found["violence"] if not (STILL_LIFE_TERMS.fullmatch(word) or SKULL.fullmatch(word))
        ]
    return {category: tuple(dict.fromkeys(found[category])) for category in CATEGORIES if found[category]}


def flags(item):
    """The categories a candidate's title or subjects belong to, in the order of CATEGORIES."""
    return tuple(triggers(item))


def screen(item, content: ContentFilter):
    """Why a candidate is left out: excluded categories, then doubts. Empty: it may be shown and imported."""
    kind = item.get("work_type")
    excluded = content.excluded(kind)
    reasons = [category for category in flags(item) if category in excluded]
    doubts = (
        kind not in WORK_TYPES,
        not item.get("subjects"),  # Kept on purpose (operator, 2026-12-06): no subject stays hidden in manual search.
        not (item.get("width") and item.get("height")),
        item.get("license") not in LICENSES,
    )
    return (*reasons, *(name for name, doubted in zip(DOUBTS, doubts, strict=True) if doubted))
