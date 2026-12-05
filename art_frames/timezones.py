"""Timezone choices for the timezone picker, and the common aliases people type, such as pst or est.

The picker lists one current IANA name per region, from zone.tab in the tzdata package. So it leaves out
legacy names (EST5EDT, Etc/GMT+5, US/Eastern) and renamed links (Asia/Calcutta). Common zones come first:
the US and Canada, then Europe, then the rest.
"""

from datetime import UTC, datetime
from functools import cache, lru_cache
from importlib.resources import files
from typing import NamedTuple
from zoneinfo import ZoneInfo, available_timezones

from flask_babel import gettext as _

from .i18n import current_locale


def N_(text):
    """Marks a common zone's name or city for the catalogs. It stays English here, so typed aliases keep
    working; choices() translates it for the page."""
    return text


class Common(NamedTuple):
    zone: str  # IANA name
    name: str
    abbreviations: tuple  # shown in the label and searched
    search_words: tuple  # searched only
    city: str


COMMON = (
    Common("America/New_York", N_("Eastern Time"), ("EST", "EDT"), ("ET", "Eastern"), N_("New York")),
    Common("America/Chicago", N_("Central Time"), ("CST", "CDT"), ("CT", "Central"), N_("Chicago")),
    Common("America/Denver", N_("Mountain Time"), ("MST", "MDT"), ("MT", "Mountain"), N_("Denver")),
    Common("America/Phoenix", N_("Arizona Time"), ("MST",), ("Arizona",), "Phoenix"),  # MST all year, no DST
    Common("America/Los_Angeles", N_("Pacific Time"), ("PST", "PDT"), ("PT", "Pacific"), N_("Los Angeles")),
    Common("America/Anchorage", N_("Alaska Time"), ("AKST", "AKDT"), ("Alaska",), N_("Anchorage")),
    Common("Pacific/Honolulu", N_("Hawaii Time"), ("HST",), ("Hawaii",), N_("Honolulu")),
    Common("America/Halifax", N_("Atlantic Time"), ("AST", "ADT"), ("Atlantic",), N_("Halifax")),
    Common("America/St_Johns", N_("Newfoundland Time"), ("NST", "NDT"), ("Newfoundland",), N_("St. John's")),
    Common("Europe/London", N_("UK Time"), ("GMT", "BST"), (), N_("London")),
    Common("Europe/Lisbon", N_("Western European Time"), ("WET", "WEST"), (), N_("Lisbon")),
    Common("Europe/Berlin", N_("Central European Time"), ("CET", "CEST"), (), N_("Berlin")),
    Common("Europe/Paris", N_("Central European Time"), ("CET", "CEST"), (), N_("Paris")),
    Common("Europe/Athens", N_("Eastern European Time"), ("EET", "EEST"), (), N_("Athens")),
    # IST is ambiguous: it also means Irish and Israel Standard Time. India is the common meaning.
    Common("Asia/Kolkata", N_("India Time"), ("IST",), (), N_("Kolkata")),
    Common("Asia/Tokyo", N_("Japan Time"), ("JST",), (), N_("Tokyo")),
    Common("Asia/Seoul", N_("Korea Time"), ("KST",), (), N_("Seoul")),
    Common("Asia/Singapore", N_("Singapore Time"), ("SGT",), (), N_("Singapore")),
    Common("Asia/Hong_Kong", N_("Hong Kong Time"), ("HKT",), (), N_("Hong Kong")),
    Common("Australia/Sydney", N_("Australian Eastern Time"), ("AEST", "AEDT"), (), N_("Sydney")),
    Common("Australia/Adelaide", N_("Australian Central Time"), ("ACST", "ACDT"), (), N_("Adelaide")),
    Common("Australia/Perth", N_("Australian Western Time"), ("AWST",), (), N_("Perth")),
    Common("Pacific/Auckland", N_("New Zealand Time"), ("NZST", "NZDT"), (), N_("Auckland")),
    Common("UTC", N_("Coordinated Universal Time"), (), ("UTC", "Z", "Zulu"), ""),
)

# A typed alias maps to the first row that lists it, except these. Python's MST is a fixed UTC−7 with no DST,
# the same as Phoenix, so a typed "mst" means Phoenix even though Denver shows MST in its label.
ALIAS_ZONES = {"mst": "America/Phoenix"}


@cache
def _known():
    """Every zone name ZoneInfo can load, in its exact case. The same on case-sensitive and case-insensitive disks."""
    return frozenset(available_timezones())


@cache
def zone_names():
    """Every current IANA zone name, plus UTC."""
    table = files("tzdata.zoneinfo").joinpath("zone.tab").read_text(encoding="utf-8")
    names = {line.split("\t")[2] for line in table.splitlines() if line and not line.startswith("#")}
    return sorted(names & _known()) + ["UTC"]


@cache
def _lookup():
    """Lowercase alias, zone name or IANA name -> IANA name."""
    found = dict(ALIAS_ZONES)
    for row in COMMON:
        for word in (*row.abbreviations, *row.search_words, row.name):
            found.setdefault(word.lower(), row.zone)
    for zone in zone_names():
        found.setdefault(zone.lower(), zone)
    return found


def normalize(value):
    """The value to store for a typed timezone.

    A name ZoneInfo knows in its exact case stays as entered, so a re-save never moves a stored zone such as
    GMT or EST. Anything else that matches an alias or zone name in any case ("pst", "america/new_york")
    becomes its IANA name. Other values come back unchanged, for the config validator to reject.
    """
    value = (value or "").strip()
    if value in _known():
        return value
    return _lookup().get(value.lower(), value)


def offset(zone, now=None):
    """The zone's UTC offset now, such as "UTC−5" or "UTC+5:30"."""
    delta = (now or datetime.now(UTC)).astimezone(ZoneInfo(zone)).utcoffset()
    minutes = int(delta.total_seconds()) // 60
    sign = "−" if minutes < 0 else "+"
    hours, rest = divmod(abs(minutes), 60)
    return f"UTC{sign}{hours}" + (f":{rest:02d}" if rest else "")


def choices(now=None):
    """Picker options, common zones first: dicts with value, label and keywords (extra search words).

    Offsets change on the UTC hour or half hour (Lord Howe Island in October), so the list is
    built once per half hour.
    """
    now = (now or datetime.now(UTC)).astimezone(UTC)
    return _choices(now.replace(minute=now.minute // 30 * 30, second=0, microsecond=0), current_locale())


@lru_cache(maxsize=4)
def _choices(moment, _language):  # _language only keys the cache: gettext reads the page's language
    options, seen = [], set()
    for row in COMMON:
        title, city = _(row.name), _(row.city) if row.city else ""
        name = f"{title} ({'/'.join(row.abbreviations)})" if row.abbreviations else title
        label = ", ".join(part for part in (name, city, offset(row.zone, moment)) if part)
        # A translated name is still found by its English one.
        english = [word for word, shown in ((row.name, title), (row.city, city)) if word != shown]
        options.append({"value": row.zone, "label": label,
                        "keywords": " ".join((*row.abbreviations, *row.search_words, *english))})
        seen.add(row.zone)
    for zone in zone_names():
        if zone not in seen:
            city = zone.rsplit("/", 1)[-1].replace("_", " ")
            options.append({"value": zone, "label": f"{city}, {offset(zone, moment)}", "keywords": ""})
    return tuple(options)
