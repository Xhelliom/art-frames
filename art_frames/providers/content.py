"""The sensitive-content filter: what a candidate shows, judged from its title and its museum's subjects.

Only texts are read, never the picture, so the filter errs on the side of leaving out: a work without
subjects, or whose type, size or licence is unknown, is a doubt, and a doubt is left out like a flag.
Explorer alone shows the works whose only doubt is that they have no subjects.

``hurtful()`` is another rule, without a setting: what Art Frames never chooses by itself. A person who browses
Explorer or searches still sees those works.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from .base import CATEGORIES, LICENSES, WORK_TYPES, ContentFilter

DOUBTS = ("type", "content", "size", "license")


def _folded(text):
    """Words in lower case without accents, one space apart."""
    text = text.casefold()
    if not text.isascii():
        text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return " ".join(re.findall(r"[^\W_]+", text))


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

# What Art Frames never chooses by itself: a racist insult in the words of a title or of a museum's subjects, or a scene
# of slavery or of segregation. In doubt it is left out: the museums have thousands of other works. "Gypsy" is not here
# (the orchestrator's choice, 2026-12-27, not the operator's): it is the usual title of a great many paintings.
HURTFUL = _words(
    # Insults, and the words of the racial castes.
    r"nigg(?:er|a)\w*|negro(?:e?s)?|negress(?:es)?|negras?|negrit[oa]s?|negrinh[oa]s?",
    r"negres?|negresses?|negrillons?|negers?|negerin(?:nen)?|dark(?:ey|ie|y)s?|pick?aninn(?:y|ies)|piccaninn(?:y|ies)",
    r"coons?|sambos?|mammy|mammies|golliwo[gk]\w*|gollywog\w*|jigaboos?|blackamoors?|zwarte piet\w*|aunt jemima",
    r"mulatt?(?:oe?s?|as?|res?|ress(?:es?)?|ten|tin)|quadroons?|octoroons?|half (?:breeds?|castes?)",
    r"casta paintings?|pinturas? de castas?|savages|noble savage|(?:les|des|aux) sauvages|redskins?|squaws?|injuns?",
    r"eskimos?|esquimaux|coolies?|chinam[ae]n|chinks?|japs?|gooks?|kaffirs?|kaffers?|hottentots?|wetbacks?|kikes?",
    r"wogs?|bougnoules?|jewess(?:es)?",
    # Slavery.
    r"slaves?|slavery|slavers?|slaving|slave(?:holder|owner|trader)s?|enslav\w+|esclav(?:es?|age|os?|as?|itud)",
    r"escrav(?:os?|as?|idao)|schiav[oaie]|schiavitu|sklav(?:e|en|in|innen|erei)|slaaf|slavin(?:nen)?|(?:christen)?slaven",
    r"slavernij|traite des (?:noirs|blanches)|negriers?|traite negriere|middle passage|underground railroad",
    r"emancipat(?:ion|ed)|contrabands?|freedm[ae]n|uncle tom s cabin|(?:black|white) eunuchs?",
    r"plantations?|cotton pick(?:ers?|ing)",
    # Segregation, and the terror that went with it.
    r"segregation|racially segregated|segregated (?:schools?|bus(?:es)?|facilit(?:y|ies))|jim crow|apartheid",
    r"whites only|(?<!hand )(?<!multi )colou?red (?:people|persons?|m[ae]n|wom[ae]n|boys?|girls?|child(?:ren)?|folks?"
    r"|troops?|soldiers?|infantry|cavalry|artillery|battery|regiments?|army|teamsters?|schools?|only|text|waiting)",
    r"ku klux|kkk|klans(?:man|men)|lynch(?:ings?|ed|ers?| mobs?| law)|blackface|minstrel shows?",
)
# The same words with another meaning: places and colours in Spanish, a family of Genoa, a ruin near Rome, the raccoon,
# plants, trees.
HARMLESS = _words(
    r"(?:cano|rio|cerro|monte|cabo|arroyo|lago|laguna|playa|punta|pena|piedras?|sierra|isla|pico|valle|mar|bosque|selva"
    r"|puerto|casa|torre|toro|gato|perro|caballo|cisne|aguila|oso|espana|pinturas?|virgen|vestido|traje|sombrero|fondo)"
    r" negr[oa]s?",
    r"(?:di|dal) negro|torre (?:di|dei|degli) schiavi",
    r"coon (?:hunt(?:s|ers?|ing)?|dogs?|hounds?|skins?|cats?)|maine coons?",
    r"kaffir (?:lil(?:y|ies)|limes?)|hottentots? (?:holland|figs?)|(?:great |lesser )slave lake|slave river",
    r"(?:tea|trees?|pine|spruce|fir|larch|poplar|eucalyptus|olive|bamboo|palm|teak|banana|forest) plantations?",
    r"plantations? d(?:es?|u)?",  # in French, any planting
)


@lru_cache(maxsize=20_000)  # thousands of works share the same subjects
def _hurtful(text):
    return tuple(m[0] for m in HURTFUL.finditer(HARMLESS.sub(" ", _folded(text))))


def hurtful(item):
    """The words of a candidate's title or subjects for which Art Frames never chooses it by itself. Empty: it may.
    Every choice nobody makes asks this one rule, at the time it chooses: it needs nothing stored in a catalogue."""
    texts = [str(text) for text in (item.get("title"), *(item.get("subjects") or [])) if text]
    return tuple(dict.fromkeys(word for text in texts for word in _hurtful(text)))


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
        # No subject: hidden in the search by hand and never chosen by the app. Explorer shows such a work, unless its
        # title is flagged (operator, 2026-12-27, instead of the decision of 2026-12-06): explorer/catalogue.py, _shown().
        not item.get("subjects"),
        not (item.get("width") and item.get("height")),
        item.get("license") not in LICENSES,
    )
    return (*reasons, *(name for name, doubted in zip(DOUBTS, doubts, strict=True) if doubted))
