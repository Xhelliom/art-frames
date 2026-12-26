"""What to ask the museums for a word typed in French.

Most collections are searched in English. ``terms()`` gives the English words to send for a French query,
from the dictionary in query_terms.json: the main word first, then the variants (plural or singular,
synonyms), each chosen one by one because a loose synonym brings back trees and sherds. A query the
dictionary does not know, such as an English one or an artist's name, goes as it is.
To add a word, add a line to the data file: the key in lowercase and without accents, the terms in order.
"""

from __future__ import annotations

import json
import unicodedata
from functools import cache
from pathlib import Path

DICTIONARY = Path(__file__).with_name("query_terms.json")
DUTCH = Path(__file__).with_name("query_terms_nl.json")  # the Rijksmuseum searches Dutch titles


def normalise(text):
    """Lowercase, no accents, straight apostrophes, single spaces: how a query meets the dictionary."""
    text = unicodedata.normalize("NFKD", str(text or "")).casefold()
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(text.replace("’", "'").replace("‘", "'").split())


@cache
def _read(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    return {normalise(key): tuple(values) for key, values in data.items() if key != "_"}


def _dictionary():
    return _read(DICTIONARY)


def terms(query):
    """The words to ask for ``query``, the main one first. The query itself when there is no entry."""
    return _dictionary().get(normalise(query)) or (str(query).strip(),)


def dutch(query):
    """The Dutch words to ask the Rijksmuseum for ``query``, after the English ones. Empty for a word not in the dictionary."""
    return _read(DUTCH).get(normalise(query)) or ()
