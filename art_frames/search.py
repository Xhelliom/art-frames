"""One search over several providers, asked in parallel. A slow or broken one never holds back the others.

Each answer has a status per provider: OK, PARTIAL (no answer in time: its results come with a later
"load more", which waits for the same request) or UNAVAILABLE (it failed and will be tried again).
The cursor is JSON-serialisable: the position of every provider still active, and the works already
returned, so that a later page never repeats one. It is None when there is nothing more to ask.

``find()`` and ``page()`` take the filters of filters.py, the ones a saved search stores.
``next_candidate()`` gives a saved search's next work, and keeps its cursor in the library.

The merged page is ranked (_rank), not just interleaved; only the answers that arrived are ranked.

The criteria's content filter applies to every result, so a saved search gets no flagged or doubtful work.
"""

from __future__ import annotations

import logging
import re
import threading
import time
import unicodedata
from concurrent.futures import Future, wait
from dataclasses import dataclass, field, replace
from itertools import zip_longest

from .filters import SearchFilters
from .providers import ADAPTERS, WORK_TYPES, ContentFilter, Criteria, covers_4k, keys
from .providers.content import hurtful, screen, triggers
from .query_terms import dutch
from .query_terms import terms as translations

TIMEOUT = 6  # seconds, per provider
TTL = 3600  # seconds an answer is reused
MAX_PAGES = 10  # of results one call of next_candidate() reads at most
OK, PARTIAL, UNAVAILABLE = "ok", "partial", "unavailable"
COPIES = frozenset({"commons"})  # sources that largely republish museum works: the museum's record wins
UNNAMED = frozenset({"", "unknown", "unknown artist", "anonymous"})
MULTILINGUAL = frozenset({"commons"})  # sources that understand French: they get the typed words too
DUTCH = frozenset({"rijks"})  # sources whose titles are Dutch: they get the Dutch terms too

log = logging.getLogger(__name__)


@dataclass
class Results:
    items: list[dict]
    status: dict[str, str]  # for each provider asked this time
    cursor: dict | None
    hidden: int = 0  # works the content filter left out this time
    errors: dict[str, Exception] = field(default_factory=dict)  # why each unavailable provider failed
    terms: tuple[str, ...] = ()  # what was asked in place of the words typed; empty when they went as typed


def _words(text):
    text = unicodedata.normalize("NFKD", str(text or "")).casefold()
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(re.findall(r"[^\W_]+", text))


def _years(text):
    sign = -1 if re.search(r"\bb\.?\s?c\b", str(text or ""), re.IGNORECASE) else 1
    return [sign * int(year) for year in re.findall(r"\b\d{3,4}\b", str(text or ""))]


def _work_key(item):
    """Artist, title and year, normalised; None when the work is not identified well enough."""
    # Some museums add the artist's nationality and life dates in parentheses.
    artist = _words(re.sub(r"\([^)]*\)", " ", item.get("artist") or ""))
    title = _words(item.get("title"))
    if not title or artist in UNNAMED:
        return None
    years = _years(item.get("year"))
    return "|".join((artist, title, str(years[0]) if years else _words(item.get("year"))))


def _matches(item, criteria: Criteria, filtered):
    """Whether a candidate passes the criteria its provider's API did not apply. Unknown values do not."""
    if not item.get("thumb"):  # no picture, no result
        return False
    width, height = item.get("width"), item.get("height")
    if criteria.uhd and "uhd" not in filtered and not covers_4k(width, height):
        return False
    if criteria.orientation and "orientation" not in filtered:
        if not width or not height or width == height:
            return False
        if criteria.orientation != ("landscape" if width > height else "portrait"):
            return False
    if criteria.work_type and "work_type" not in filtered and item.get("work_type") != criteria.work_type:
        return False
    if criteria.era and item.get("era") != criteria.era:  # whatever the adapter filters
        return False
    if criteria.artist and "artist" not in filtered:
        if not set(_words(criteria.query).split()) <= set(_words(item.get("artist")).split()):
            return False
    if (criteria.date_begin, criteria.date_end) != (None, None) and "period" not in filtered:
        years = _years(item.get("year"))
        if not years:
            return False
        if criteria.date_begin is not None and max(years) < criteria.date_begin:
            return False
        if criteria.date_end is not None and min(years) > criteria.date_end:
            return False
    return True


def _turns(lists):
    """The items of several lists, each list giving one in turn."""
    return [item for turn in zip_longest(*lists) for item in turn if item is not None]


def _has(words, term):
    """Whether every word of ``term`` is among ``words`` (sets of normalised words)."""
    wanted = set(_words(term).split())
    return bool(wanted) and wanted <= words


def _rank(item, terms):
    """What puts a work first (smaller is better): the main term in the title, any term in the title, any term
    in the subjects; then a museum before NASA, a painting or photograph before the rest, a 4K image first.
    The sort is stable: works that tie keep the order of the turns."""
    title = set(_words(item.get("title")).split())
    subjects = [set(_words(subject).split()) for subject in item.get("subjects") or []]
    return (
        not _has(title, terms[0]),
        not any(_has(title, term) for term in terms),
        not any(_has(words, term) for words in subjects for term in terms),
        item["source"] == "nasa",
        item.get("work_type") not in ("painting", "photograph"),
        not covers_4k(item.get("width"), item.get("height")),
    )


def saved_filters(saved):
    """The filters of a saved search (Library.searches()). Raises ValueError for one that cannot be read."""
    return SearchFilters.from_dict({**saved["criteria"], "museums": saved["providers"]})


class Searcher:
    def __init__(self, adapters=ADAPTERS, *, timeout=TIMEOUT, clock=time.monotonic):
        self.adapters, self.timeout, self.clock = adapters, timeout, clock
        self._cache = {}  # (source, criteria, position) -> (future, expiry; None while running)
        self._lock = threading.Lock()

    def _offers(self, source, criteria):
        """Whether the source has works of the type asked (any type, when none is asked). A source never gets
        a type it does not offer: its API has no word for it."""
        return criteria.work_type is None or criteria.work_type in getattr(self.adapters[source], "OFFERS", WORK_TYPES)

    def _ask(self, source, criteria, position) -> Future:
        """The cached or running request for this page, else a new one in its own thread."""
        key = (source, criteria, position)
        with self._lock:
            now = self.clock()
            for old in [k for k, (_, expiry) in self._cache.items() if expiry is not None and expiry <= now]:
                del self._cache[old]
            if key in self._cache:
                return self._cache[key][0]
            future = Future()
            self._cache[key] = (future, None)
        adapter = self.adapters[source]

        def run():
            try:
                answer = adapter.search(criteria, position)
            except Exception as error:  # whatever one provider does, the others must still answer
                log.warning("Search failed at %s: %s", source, type(error).__name__)
                with self._lock:
                    del self._cache[key]  # a failure is not reused
                future.set_exception(error)
            else:
                with self._lock:
                    self._cache[key] = (future, self.clock() + TTL)
                future.set_result(answer)

        # A daemon thread per request: a hung provider cannot use up a shared pool or delay shutdown.
        threading.Thread(target=run, name=f"search-{source}", daemon=True).start()
        return future

    def search(self, criteria, sources, cursor: dict | None = None, *, reveal=False, translate=False) -> Results:
        """The next results of the checked ``sources``, taking turns in the order given.

        ``criteria`` is one Criteria, or several that differ by their type of work (and so by their era):
        each source is then asked once for each.

        ``reveal``, for a search by hand only, keeps the works the content filter leaves out: each item
        then has ``flagged``, the reasons, and ``triggers``, the words behind them.

        ``translate`` asks each source the English terms of the query (query_terms.py) in place of the words
        typed, each term as a request of its own, the multilingual sources the typed words as well, and
        the Rijksmuseum the Dutch terms after the English ones.
        An artist's name goes as typed. ``Results.terms`` says what was asked in place of the query.
        """
        sources = list(dict.fromkeys(sources))
        if any(source not in self.adapters for source in sources):
            raise ValueError("Unknown museum")
        # A provider that needs a key the household has not given is never asked.
        sources = [source for source in sources
                   if not getattr(self.adapters[source], "NEEDS_KEY", False) or keys.has(source)]
        asks = [criteria] if isinstance(criteria, Criteria) else list(criteria)
        content = asks[0].content
        # A size we do not know is a doubt. The filter is ours: it does not split the cache.
        asks = [replace(ask, sizes=True, content=ContentFilter()) for ask in asks]
        typed = asks[0].query
        translated = translate and not asks[0].artist
        queries = translations(typed) if translated else (typed,)
        in_dutch = dutch(typed) if translated and queries != (typed,) else ()
        # Every term really asked, the main one first: a title in French or Dutch counts as much as an English one.
        asked = queries + tuple(word for word in (typed, *in_dutch) if word not in queries)
        # What the cursor follows: a source, and a type and a term when it is asked for several.
        legs = {}
        for source in sources:
            words = queries + ((typed,) if source in MULTILINGUAL and typed not in queries else ())
            if source in DUTCH:
                words += tuple(word for word in in_dutch if word not in words)
            for ask in asks:
                if not self._offers(source, ask):
                    continue
                for word in words:
                    name = source + (f"/{ask.work_type}" if len(asks) > 1 else "") + (f"/{word}" if len(words) > 1 else "")
                    legs[name] = (source, replace(ask, query=word))
        if cursor is None:
            cursor = {"next": dict.fromkeys(legs), "ids": [], "works": {}}
        positions = {leg: cursor["next"][leg] for leg in legs if leg in cursor["next"]}
        futures = {leg: self._ask(*legs[leg], position) for leg, position in positions.items()}
        wait(futures.values(), timeout=self.timeout)  # all started together: the same limit for each

        status, errors, answers, following = {}, {}, {}, {}
        for leg, future in futures.items():
            source, ask = legs[leg]
            if not future.done() or future.exception():
                following[leg] = positions[leg]
                if future.done():
                    status[source], errors[source] = UNAVAILABLE, future.exception()
                elif status.get(source) != UNAVAILABLE:
                    status[source] = PARTIAL
                continue
            status.setdefault(source, OK)
            items, position = future.result()
            if position is not None:
                following[leg] = position
            filtered = self.adapters[source].FILTERS
            answers.setdefault(source, []).append([dict(item) for item in items if _matches(item, ask, filtered)])
        found = {source: _turns(lists) for source, lists in answers.items()}

        ids, works = set(cursor["ids"]), dict(cursor["works"])
        for source in sorted(found, key=lambda source: source in COPIES):  # museums claim their works first
            kept = []
            for item in found[source]:
                identity = f"{item['source']}:{item['source_id']}"
                work = _work_key(item)
                # One provider may hold distinct works with one label, such as two prints.
                if identity in ids or (work and works.get(work, source) != source):
                    continue
                ids.add(identity)
                if work:
                    works[work] = source
                kept.append(item)
            found[source] = kept

        items = _turns(found[source] for source in sources if source in found)
        if not asks[0].artist:  # the page received, ranked: nothing waits for a slow provider
            items.sort(key=lambda item: _rank(item, asked))
        more = {"next": following, "ids": sorted(ids), "works": works} if following else None
        # After the duplicates: a copy must not replace a museum record that is left out.
        screened = [{**item, "flagged": screen(item, content), "triggers": triggers(item)} for item in items]
        kept = [item for item in screened if reveal or not item["flagged"]]
        said = queries if queries != (typed,) else ()
        return Results(kept, status, more, len(screened) - len(kept), errors, said)

    def find(self, filters: SearchFilters, enabled, cursor: dict | None = None, *, reveal=False) -> Results:
        """The next results of the ``filters``, among the museums ``enabled`` by the household."""
        return self.search(filters.criteria(), filters.sources(enabled), cursor, reveal=reveal,
                           translate=not filters.exact)

    def page(self, filters: SearchFilters, enabled, number: int, *, reveal=False) -> Results:
        """One numbered page, so that an address can say it. Earlier pages are asked again: the cache has them."""
        results = self.find(filters, enabled, reveal=reveal)
        for _ in range(number - 1):
            if results.cursor is None:
                return Results([], {}, None)
            results = self.find(filters, enabled, results.cursor, reveal=reveal)
        return results

    def next_candidate(self, library, search_id, enabled, *, uhd=False, pick=None):
        """The next work of a saved search that is new to the library (Library.is_new) and meets its filters,
        among the museums ``enabled``; None when none is found now.

        It gives the same work until that work is imported or marked seen. The stored cursor asks for the page
        being read, so it only moves past a page with nothing new. After the last page it starts again, for the
        works the museums added since.

        ``uhd`` asks for 4K works even of a search saved without that filter. ``pick`` chooses among the new
        works of the page, instead of the first one.
        """
        saved = library.get_search(search_id)
        filters = saved_filters(saved)
        if uhd:
            filters = replace(filters, uhd=True)
        sources = filters.sources(enabled)
        stored = saved["cursor"]
        # A position says nothing about other museums: when they change, start again.
        cursor = stored["at"] if stored and stored["sources"] == sources else None
        restarted = cursor is None
        for _ in range(MAX_PAGES):
            results = self.find(filters, enabled, cursor)
            if OK not in results.status.values():
                if restarted:
                    break  # nobody answers: the stored place is kept
                cursor, restarted = None, True  # the museums left do not answer: the others may have new works
                continue
            new = [item for item in results.items  # nobody looks at it before the TV does: see hurtful()
                   if library.is_new(item["source"], item["source_id"]) and not hurtful(item)]
            found = (pick(new) if pick else new[0]) if new else None
            if not found:
                cursor = results.cursor
            library.set_search_cursor(search_id, None if cursor is None else {"sources": sources, "at": cursor})
            if found or cursor is None:
                return found
        return None


search = Searcher().search  # the application's searches share one cache
