"""The search filters, the same wherever works are looked for.

``SearchFilters`` is the criteria object: Find art reads it from the page address, a saved search or an
automatic playlist stores ``to_dict()`` as it is, and the unified search (search.py) applies it.
The controls that edit it are one template, templates/_filters.html.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace

from .providers import ADAPTERS, CATEGORIES, ERAS, STRICT, WORK_TYPES, ContentFilter, Criteria

ORIENTATIONS = ("landscape", "portrait")  # None: any
YEARS = range(-10000, 3001)


def _chosen(values, known, message):
    """The values, each once and in the order of ``known``. Raises ValueError for an unknown one."""
    if isinstance(values, str) or any(value not in known for value in values):
        raise ValueError(message)
    return tuple(value for value in known if value in values)


def _year(value):
    if value is None or value == "":
        return None
    year = int(value)
    if year not in YEARS:
        raise ValueError("Unknown year")
    return year


@dataclass(frozen=True)
class SearchFilters:
    query: str = ""
    artist: bool = False  # the query is an artist name
    exact: bool = False  # ask the museums the words as typed, without translating them
    museums: tuple[str, ...] = ()  # empty: every museum the household enabled
    types: tuple[str, ...] = ()  # of WORK_TYPES; empty: any work
    era: str | None = None  # of the photographs, one of ERAS
    date_begin: int | None = None
    date_end: int | None = None
    orientation: str | None = None  # None: any; a saved search keeps the one it was saved with
    uhd: bool = True
    content: ContentFilter = STRICT

    def __post_init__(self):
        def put(name, value):
            object.__setattr__(self, name, value)

        put("query", str(self.query).strip()[:120])
        put("museums", _chosen(self.museums, tuple(ADAPTERS), "Unknown museum"))
        put("types", _chosen(self.types, WORK_TYPES, "Unknown type of work"))
        if self.era is not None and self.era not in ERAS:
            raise ValueError("Unknown era of photographs")
        if self.era and not self.types:
            put("types", ("photograph",))  # an era is only ever asked of photographs
        elif self.era and "photograph" not in self.types:
            put("era", None)
        begin, end = _year(self.date_begin), _year(self.date_end)
        if begin is not None and end is not None and begin > end:
            begin, end = end, begin
        put("date_begin", begin)
        put("date_end", end)
        if self.orientation is not None and self.orientation not in ORIENTATIONS:
            raise ValueError("Unknown orientation")
        put("content", ContentFilter(**{
            kind: frozenset(_chosen(getattr(self.content, kind), CATEGORIES, "Unknown category")) for kind in WORK_TYPES
        }))

    @property
    def masked(self):
        """How many pairs of a type and a category the content filter hides."""
        return sum(len(getattr(self.content, kind)) for kind in WORK_TYPES)

    def sources(self, enabled):
        """The museums to ask among those ``enabled``. A chosen museum that was turned off is not replaced."""
        return [key for key in enabled if not self.museums or key in self.museums]

    def narrowed(self, enabled):
        """The same filters, with "every enabled museum" written as no choice at all."""
        return replace(self, museums=()) if set(self.museums) >= set(enabled) else self

    def criteria(self):
        """What to ask each museum: one request for each chosen type, so each API gets its own type,
        and the era goes with the photographs only."""
        return tuple(
            Criteria(self.query, artist=self.artist, date_begin=self.date_begin, date_end=self.date_end,
                     work_type=kind, orientation=self.orientation, sizes=True, uhd=self.uhd, content=self.content,
                     era=self.era if kind == "photograph" else None)
            for kind in (self.types or (None,))
        )

    # Saving

    def to_dict(self):
        """Plain JSON values, to be stored as they are."""
        data = asdict(replace(self, content=STRICT))
        data["museums"], data["types"] = list(self.museums), list(self.types)
        data["content"] = {kind: [c for c in CATEGORIES if c in getattr(self.content, kind)] for kind in WORK_TYPES}
        return data

    @classmethod
    def from_dict(cls, data):
        """Read what to_dict() wrote. A missing filter takes its default; an unknown one is refused."""
        values = dict(data)
        try:
            if "content" in values:
                values["content"] = ContentFilter(**values["content"])
            return cls(**values)
        except TypeError as error:
            raise ValueError("Unknown search filter") from error

    # The page address

    @classmethod
    def from_args(cls, args, household: ContentFilter):
        """The filters of a page address (a MultiDict). Without "filtered", the content filter is the household's."""
        orientation = args.get("orientation") or "any"
        content = household
        if "filtered" in args:
            content = ContentFilter(**{
                kind: frozenset(c for c in CATEGORIES if c in args.getlist(f"hide_{kind}")) for kind in WORK_TYPES
            })
        return cls(
            query=args.get("q", ""),
            artist=args.get("artist") == "1",
            exact=args.get("exact") == "1",
            museums=[*args.getlist("museum"), *args.getlist("source")],  # "source": older links
            types=args.getlist("type"),
            era=args.get("era") or None,
            date_begin=args.get("from"),
            date_end=args.get("to"),
            orientation=None if orientation == "any" else orientation,
            uhd=args.getlist("uhd")[-1:] != ["0"],
            content=content,
        )

    def to_args(self, household: ContentFilter | None = None):
        """The address values that say these filters, for url_for(). Defaults are left out."""
        values = {}
        if self.query:
            values["q"] = self.query
        if self.artist:
            values["artist"] = "1"
        if self.exact:
            values["exact"] = "1"
        if self.museums:
            values["museum"] = list(self.museums)
        if self.types:
            values["type"] = list(self.types)
        if self.era:
            values["era"] = self.era
        if self.date_begin is not None:
            values["from"] = str(self.date_begin)
        if self.date_end is not None:
            values["to"] = str(self.date_end)
        if self.orientation:
            values["orientation"] = self.orientation
        if not self.uhd:
            values["uhd"] = "0"
        if self.content != household:
            values["filtered"] = "1"
            for kind in WORK_TYPES:
                if hidden := [c for c in CATEGORIES if c in getattr(self.content, kind)]:
                    values[f"hide_{kind}"] = hidden
        return values

    # One gesture

    def toggled(self, spec):
        """These filters after one button: "uhd", "artist", "type:<type>", "era:<era>",
        "orientation:<orientation or any>" or "hide:<type>:<category>"."""
        name, _, value = spec.partition(":")
        if name in ("uhd", "artist") and not value:
            return replace(self, **{name: not getattr(self, name)})
        if name == "type" and value in WORK_TYPES:
            types = set(self.types) ^ {value}
            return replace(self, types=tuple(types), era=self.era if "photograph" in types else None)
        if name == "era" and value in ERAS:
            if self.era == value:
                return replace(self, era=None)
            return replace(self, era=value, types=tuple({*self.types, "photograph"}))
        if name == "orientation" and value in (*ORIENTATIONS, "any"):
            return replace(self, orientation=None if value == "any" else value)
        kind, _, category = value.partition(":")
        if name == "hide" and kind in WORK_TYPES and category in CATEGORIES:
            hidden = getattr(self.content, kind) ^ {category}
            return replace(self, content=replace(self.content, **{kind: hidden}))
        raise ValueError("Unknown filter")

    def without(self, name, household: ContentFilter):
        """These filters with one of them taken off: what the cross of its chip does."""
        changes = {
            "museums": {"museums": ()},
            "types": {"types": (), "era": None},
            "period": {"date_begin": None, "date_end": None},
            "orientation": {"orientation": None},
            "era": {"era": None},
            "uhd": {"uhd": False},
            "artist": {"artist": False},
            "content": {"content": household},  # never "show everything": back to the household's choice
        }
        return replace(self, **changes[name])
