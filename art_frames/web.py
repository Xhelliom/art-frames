"""Authenticated, server-rendered management UI; mutation forms always require CSRF."""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import re
import secrets
import socket
import sqlite3
import unicodedata
from collections import Counter
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from functools import partial
from pathlib import Path
from urllib.parse import quote, urlsplit
from zoneinfo import ZoneInfo

from babel.dates import format_date, get_month_names
from babel.numbers import format_decimal
from flask import (
    Flask,
    abort,
    current_app,
    flash,
    g,
    get_flashed_messages,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from flask_babel import format_time, lazy_gettext, lazy_pgettext, ngettext, pgettext
from flask_babel import gettext as _
from flask_babel import refresh as refresh_language
from flask_babel.speaklater import LazyString
from PIL import Image
from pydantic import ValidationError
from samsungtvws.exceptions import ConnectionFailure
from werkzeug.exceptions import BadRequest, SecurityError
from werkzeug.local import LocalProxy
from werkzeug.routing import BuildError

from . import (
    __version__,
    analytics,
    analytics_web,
    api_web,
    apps,
    artwork,
    auth,
    names,
    picture_looks,
    playlists,
    providers,
    radio,
    ready,
    rotation,
    sensor_control,
    similar,
    site,
    starters,
    timezones,
    tv_recovery,
)
from .activity import view as activity_lines
from .activity import when as activity_time
from .artwork import household_content
from .config import (
    DAY_FULL_LABELS,
    DAY_KEYS,
    DAY_LABELS,
    DEFAULT_SWAP_SECONDS,
    MAX_BLOCKS,
    CardError,
    ConfigStore,
    ScheduleError,
    StaleForm,
    day_names,
    days_in_sentence,
    minutes,
    parse_schedule,
    private_write,
    rule_label,
    short_time,
    span_label,
    wake_time,
)
from .controller import ERRORS, Busy, Controller, app_copy, shown_error, shown_wake
from .displays import Displays
from .env import env
from .explorer import Catalogue, Filler
from .explorer import labels as explorer_labels
from .explorer import rules as explorer_rules
from .explorer.catalogue import FEED_ORIENTATION, is_feed
from .explorer.catalogue import PAGE as EXPLORER_PAGE
from .explorer.filler import SERIES as EXPLORER_SERIES
from .explorer.listings import LISTINGS as EXPLORER_MUSEUMS
from .filters import SearchFilters
from .i18n import current_locale, hour24
from .i18n import init_app as init_i18n
from .jobs import Job, Jobs, QueueFull, first_works_job, import_job
from .layouts import (
    REFRESH_CHOICES,
    TEXT_CONTEXT,
    apply_presets,
    choice_words,
    display_values,
    layout_text,
    preset_choice,
)
from .library import SEARCH_NAME_MAX, Library
from .network import FetchError
from .providers import STRICT
from .reach import Reach, host_allowed
from .search import PARTIAL, UNAVAILABLE, Results, Searcher, saved_filters
from .sensor_control import SensorHub
from .sensor_control import health_check as sensor_health
from .site_service import WebsitePending
from .television import (
    MOTION_SENSITIVITY_RANGE,
    MOTION_TIMER_CHOICES,
    DisplayError,
    WakeError,
    brightness_range,
    color_temperature_range,
)
from .thumbnails import Thumbnails
from .timewords import ago
from .tv_discovery import DiscoveryBusy, TVDiscovery, suggested_network
from .updates import Updates, fetch_latest, forced_setting

PACKAGE = Path(__file__).resolve().parent
MAX_KEYWORDS = 8  # saved searches that one playlist makes from its keywords
# The descriptions of two errors that have their own page (see the 404 and 400 handlers in create_app).
UNKNOWN_TV = "This TV is not configured"
STARTER_UNDO = "starter_undo"  # library state: the values before the last starter plan, for Undo
UNDO_SECONDS = 24 * 3600  # Undo for a starter plan lasts a day
SETUP_PAIRED = "setup_paired"  # library state: the address the setup's Pair step paired
PLAN_CHOSEN = "plan_chosen"  # library state: a starter plan was applied (the Home checklist)
REPLACE = "replace-artwork"  # the job that follows "Never show again" on a TV's page
CHECKLIST_DISMISSED = "checklist_dismissed"  # library state: Home hides the setup list
CHECKLIST_DONE_AT = "checklist_done_at"  # library state: when every step was done; the list shows one more day
TIMEZONE_OK = "timezone_ok"  # library state: UTC is the right timezone
CHECKLIST_SEEDED = "checklist_seeded"  # library state: the first Home visit decided whether the list shows
STALE_SESSION = "Refresh the page and try again"
COOKIES_OFF = lazy_gettext("Allow cookies for this address, then sign in.")
HOST_REFUSED = lazy_gettext("Art Frames does not answer to this address. "
                            "Use the IP address, or add this name to ART_FRAMES_HOSTS.")
BROKEN_PASSWORD = lazy_gettext(
    "Art Frames cannot read its saved password: auth.json in the data folder is damaged, or "
    "Art Frames may not read it. "
    "Start Art Frames with ART_FRAMES_RESET_PASSWORD=1, then create a new password with the "
    "setup code from the log. Your TVs and settings stay as they are.")
# The files signin.html loads before the browser signs in: the only static files served without a password.
SIGNIN_FILES = frozenset({"style.css", "favicon.svg", "Inter-Regular.ttf", "Inter-SemiBold.ttf"})
MAX_SEARCH_PAGE = 20  # Find art: a page is reached by asking for the ones before it
SESSION_DAYS = 30  # a sign-in lasts this long after the last visit
# The main TV and Config.displays (at most 7).
MAX_TVS = 8
OWN_ERRORS = (ValueError, WebsitePending, WakeError, TimeoutError, ConnectionError)
# Results that mean the TV did nothing; the activity record shows them as "Not done".
NOTHING_DONE = {"asleep", "watching", "tv-mode", "unpaired", "unknown", "busy", "blanked", "room-empty"}
SKIPPED = {"skipped": True}
# Results where the TV may have done something but did not confirm it; also shown as "Not done", with the caveat.
UNCONFIRMED = {"unconfirmed", "no-reply"}
# Places on the TV's Picture page that show a job's result inside a panel: place -> panel id.
# A flashed note for a panel has the category "<place>:<category>"; see panel_notes.
PANELS = {"look": "look", "display": "art-display", "options": "art-mode-options", "power": "screen-power", "standby": "standby-test",
          "blank": "soft-blank"}
# Places that show flashed notes inside a card: the Picture panels and the TV settings page's Address recovery card.
NOTE_PLACES = {**PANELS, "recovery": "address-recovery"}
# The pages of one TV. Their URLs carry the TV in the path: /tv/<tv>, /tv/<tv>/schedule, ...
TV_PAGES = ("tv_overview", "tv_schedule", "tv_picture", "tv_health", "tv_settings", "sensors.sensor_page", "tv_setup")
# Pages outside one TV that still keep the chosen TV in ?tv=, so switching TVs stays on them.
TV_AWARE_PAGES = ("gallery", "explorer", "discover", "playlists_page", "app_page", "apps_index", "activity", "household")
EXPLORER_FILTERS = ("by", "museum", "category", "collection", "department", "epoch")  # in its address
FOUND_PAGES = ("discover", "explorer")  # their forms name works that are not in Your artwork yet
MAX_DEPARTMENTS = 30  # of one museum, in Explorer's filter: the largest
RESULT_VIEWS = ("grid", "mosaic", "list")  # how Find art shows its results; the first is the default
UNFILED = "none"  # /gallery?collection=none: the artworks in no collection (a collection's ID is a UUID)
PAUSED_FILTER = "paused"  # /gallery?collection=paused: the paused artworks, a filter and not a collection
CHECKED_LENGTH = 8  # characters of an artwork's ID that /gallery?checked= keeps
NEW_COLLECTION = "new"  # the choice "into" of the forms that add works: the collection named in "into_name"
MAX_IMPORT = 250  # works checked at once: more than one page of results can hold
# Why an Art Mode action did nothing, after "Not done: ". The TV or Art Frames refused it,
# so the job shows "Not done", not "Failed".
REFUSALS = {
    "unpaired": lazy_gettext("pair this TV in TV settings first."),
    "not-art-mode": lazy_gettext("the TV is not on in Art Mode. Art Frames did not wake it or change anything."),
    "rejected": lazy_gettext("the TV rejected the request."),
    "invalid": lazy_gettext("choose one of the listed values."),
    "not-reported": lazy_gettext("this TV does not report that setting."),
    "screen-is-on": lazy_gettext("the TV answers and is not in standby. Nothing was sent."),
    "wake-window": lazy_gettext("wait until the morning wake is done. Nothing was changed."),
    "missing-mac": lazy_gettext("the TV does not answer. Add its MAC address in TV settings to use the wake signal."),
    "not-standby": lazy_gettext("the TV did not report standby. Nothing was sent."),
    "no-image": lazy_gettext("make a preview first. Nothing was sent."),
    "no-brightness": lazy_gettext("the TV does not report its brightness, so Art Frames could not restore it. Nothing was sent."),
    "not-blanked": lazy_gettext("the screen is not blanked. Nothing was sent."),
}
# The Schedule page saves each card on its own. POST /settings no longer changes the schedule or the turn-on time.
# "Switch every" choices for a rule whose layouts take turns, in seconds. The refresh choices are layouts.REFRESH_CHOICES.
SWITCH_CHOICES = (30, 60, 120, 300, 600, 900, 1800, 3600)


def today_in(zone):
    return datetime.now(ZoneInfo(zone)).date()


# The page a form POST belongs to, so a page drawn again after an error keeps its sidebar item and TV switcher.
PAGE_OF = {
    **dict.fromkeys(("save_turns", "add_block", "save_block", "delete_block", "save_wake",
                     "delete_wake", "customize_day", "reset_day", "apply_plan", "undo_plan"), "tv_schedule"),
    "save_tv_settings": "tv_settings", "save_mats": "tv_picture", "save_tv_setup": "tv_setup", "setup_pair": "tv_setup",
    **dict.fromkeys(("save_timezone", "save_language", "save_refresh", "save_artwork", "save_framing", "save_website", "follow_shared"), "household"),
    **dict.fromkeys(("sensors.find", "sensors.connect", "sensors.save_readings", "sensors.save_control",
                     "sensors.save_point", "sensors.switch", "sensors.save_away", "sensors.resume", "sensors.remove"),
                    "sensors.sensor_page"),
    **dict.fromkeys(("server.change_password", "server.save_updates", "server.check_updates", "server.import_settings"),
                    "server.server_page"),
    "delete_artworks": "gallery", "radio_form": "gallery", "launch_radio": "gallery",
    "artwork_page": "gallery", "artwork_settings": "gallery",
    "pause_artwork": "gallery", "pause_artworks": "gallery", "resume_artworks": "gallery",
}


def duration(seconds):
    """A duration in plain words: "30 sec", "1 min", "15 min", "1 hour", "3 hours"."""
    if seconds >= 60 and seconds % 3600 == 0:
        hours = seconds // 3600
        return ngettext("%(num)s hour", "%(num)s hours", hours)
    if seconds >= 60 and seconds % 60 == 0:
        return _("%(num)s min", num=seconds // 60)
    return _("%(num)s sec", num=seconds)


def joined(*parts, sep=" "):
    """Texts put together when drawn, so the result of a background job still follows the page's language."""
    return LazyString(lambda: sep.join(text for part in parts if (text := str(part))))


def choices(values, current, scale=1):
    """DurationSelect options as (value, label): the presets, plus a saved value that is not one."""
    values = sorted({*values, current}) if current else list(values)
    return [(value, duration(value * scale)) for value in values]


def form_days(form, name):
    """The posted day checkboxes `name` as weekday numbers, Monday 0. Other values are dropped."""
    return [int(day) for day in form.getlist(name) if day in {"0", "1", "2", "3", "4", "5", "6"}]


STALE = lazy_gettext("This schedule changed after the page opened. Here is the latest version. "
                     "Make your change again if you still need it.")


def schedule_version(schedule):
    """A short hash of the whole saved schedule, a model_dump() dict. A form drawn for another version is out of date."""
    data = json.dumps(schedule, sort_keys=True).encode()
    return hashlib.sha256(data).hexdigest()[:16]


def names_text(names):
    """Names in plain words: "A", "A and B", "A, B and C"."""
    names = [str(name) for name in names]
    if len(names) < 2:
        return "".join(names)
    return _("%(first)s and %(last)s", first=", ".join(names[:-1]), last=names[-1])


# The full weekdays in the middle of a sentence: French writes them with a small letter.
DAY_IN_SENTENCE = (lazy_pgettext("in a sentence", "Monday"), lazy_pgettext("in a sentence", "Tuesday"),
                   lazy_pgettext("in a sentence", "Wednesday"), lazy_pgettext("in a sentence", "Thursday"),
                   lazy_pgettext("in a sentence", "Friday"), lazy_pgettext("in a sentence", "Saturday"),
                   lazy_pgettext("in a sentence", "Sunday"))


# Why the TV shows Artwork now, in people's words: no block is at this time.
NO_BLOCK = lazy_gettext("No layout is scheduled now")


def hhmm(minute):
    """Minutes of the week or day as "HH:MM" of the day."""
    minute %= 1440
    return f"{minute // 60:02d}:{minute % 60:02d}"


def span_text(start, end):
    """A block's times in plain words. A value that is not a time shows as is."""
    return span_label(start, end)


def first_upper(text):
    """The text with a capital first letter: "all day" becomes "All day"."""
    return text[:1].upper() + text[1:]


def dash_span(start, end):
    """A stretch of the day in short words for a list: "6:00–8:00 AM", "11:00 AM–6:00 PM"."""
    if (start, end) == ("00:00", "24:00"):
        return span_label(start, end)
    (one, half), (two, other) = short_time(start), short_time(end)
    if hour24():
        return f"{start}–{end}"
    one, two = (time if ":" in time else f"{time}:00" for time in (one, two))
    return f"{one}–{two} {half}" if half == other else f"{one} {half}–{two} {other}"


def tight_span(start, end):
    """A block's label, as short as it can be: "6–9 AM", "11:30 AM–1 PM", "10 PM–12 AM".

    On a 24-hour clock: "6–9 h", "11:30–13:00".
    """
    if (start, end) == ("00:00", "24:00"):
        return _("All day")
    if hour24():
        if start.endswith(":00") and end.endswith(":00"):
            return f"{int(start[:2])}–{int(end[:2])} h"
        return f"{start}–{end}"
    (one, half), (two, other) = short_time(start), short_time(end)
    return f"{one}–{two} {half}" if half == other else f"{one} {half}–{two} {other}"


def full_day_names(days):
    """Weekdays (0 is Monday) in full words: "Sunday", "Saturday and Sunday", "Monday, Tuesday and Friday"."""
    return names_text(DAY_IN_SENTENCE[day] for day in sorted(days))


def block_values(form):
    """A block's posted layout, source and times, unvalidated. An end of 00:00 is midnight, the end of the day.

    The forms post one choice, `show`: a layout's ID, or "artwork:" and the source. `app` and `source` still
    work."""
    end = form.get("end", "")
    values = {"app": form.get("app", ""), "start": form.get("start", ""), "end": "24:00" if end == "00:00" else end}
    if "source" in form:  # only an Artwork block has one
        values["source"] = form["source"]
    app_id, is_artwork, source = form.get("show", "").partition(":")
    if app_id:
        values["app"] = app_id
        if is_artwork:
            values["source"] = source
    return values


def check_block(values):
    """A block's times, checked before the schedule is: a plain sentence for a missing or wrong time."""
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", values["start"]):
        raise CardError(_("Pick a start time."))
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d|24:00", values["end"]):
        raise CardError(_("Pick an end time."))
    if minutes(values["end"]) <= minutes(values["start"]):
        raise CardError(_("Pick an end time after the start time. A block ends at midnight at the latest."))


def wake_words(week, between=", "):
    """The wake times in plain words: "7:00 AM, every day", or "6:30 AM, Mon to Fri; 8:00 AM, Sat and Sun"."""
    groups = {}
    for weekday in range(7):
        at = week.day(weekday).wake
        if at:
            groups.setdefault(at, []).append(weekday)
    parts = []
    for at, weekdays in sorted(groups.items()):
        parts.append(clock(at) + between + days_in_sentence(weekdays))
    return "; ".join(parts)


def block_places(week, app_id):
    """Where a layout's blocks are, in plain words: "7:00 to 9:00 AM every day", "6:00 to 8:00 PM on Mon"."""
    places = [_("%(times)s every day", times=span_text(block.start, block.end))
              for block in week.default.blocks if block.app == app_id]
    for weekday, key in enumerate(DAY_KEYS):
        plan = week.days.get(key)
        if plan is not None:
            places += [_("%(times)s on %(day)s", times=span_text(block.start, block.end), day=DAY_LABELS[weekday])
                       for block in plan.blocks if block.app == app_id]
    return places


def shares_time(week):
    """Whether two or more layouts show at the same time on some day: blocks that overlap."""
    plans = [week.day(weekday) for weekday in range(7)]
    return any(len(plan.apps_at(edge)) > 1 for plan in plans for edge in plan.edges())


def own_plan_words(days, count):
    """ "Saturday has its own plan." or "Sat and Sun have their own plans." for `count` days named `days`."""
    return ngettext("%(days)s has its own plan.", "%(days)s have their own plans.", count, days=days)


def plan_use(week, weekday):
    """Which days use a tab's plan, in plain words, for the line under the day tabs. weekday None: every day's plan."""
    own = [day for day in range(7) if week.custom(day)]
    if weekday is not None:
        return own_plan_words(DAY_FULL_LABELS[weekday], 1) if week.custom(weekday) else ""
    if not own:
        return ""  # the Every day tab needs no note when every day uses it
    used = [day for day in range(7) if day not in own]
    owners = own_plan_words(day_names(own), len(own))
    if used:
        return _("Used on %(days)s. %(owners)s", days=day_names(used), owners=owners)
    return _("Not used: %(owners)s", owners=owners[0].lower() + owners[1:])


def slot_source(plan):
    """The source that the plan's Artwork block names, or None."""
    return next((app.source for app in plan.apps if app.source), None)


def artwork_note(cfg, library, now, source=None):
    """Why Artwork shows a plain frame on this TV: "off", "empty" or "". Schedule, Health and Now say it."""
    if source:
        return "" if artwork.todays(cfg, library, now, source=source) else "empty"
    if not cfg.art.enabled:
        return "off"
    return "" if artwork.todays(cfg, library, now) else "empty"


# What Health says for artwork_note(): the title, the detail and the fix button.
ARTWORK_CHECKS = {
    "empty": (lazy_gettext("No artwork is included yet"),
              lazy_gettext("Artwork shows when no layout is scheduled. Until you add artwork, the TV shows a plain frame."),
              "add-artwork"),
    "off": (lazy_gettext("Artwork is off"),
            lazy_gettext("Artwork shows when no layout is scheduled, so the TV shows a plain frame."), "artwork-on"),
}
# The short hint on Now and Home while the TV shows Artwork as a plain frame.
ARTWORK_HINTS = {"empty": lazy_gettext("Plain frame: no artwork is included yet"),
                 "off": lazy_gettext("Plain frame: artwork is off")}


def percent(minute):
    return round(minute / 1440 * 100, 4)


def works_name(source, lists):
    """What an Artwork block shows, as written on it. `lists` are the playlists by ID (Library.playlists)."""
    if source == playlists.SELECTION:
        return _("My selection")
    if source == playlists.DISCOVERY:
        return _("Discovery")
    item = lists.get(source)
    if item is None:  # no source, or a playlist deleted meanwhile
        return _("Continuous artwork")
    return item["name"] if item["works"] else _("%(name)s (empty)", name=item["name"])


def day_timeline(day, available, lists, custom_site=False, rotating=(), now_minute=None):
    """A day's timeline for schedule.html: one strip where the continuous artwork covers the whole day, the blocks
    laid over it, and the list of those blocks in hour order.

    `available` are the installed layouts, `lists` the playlists by ID, `rotating` the sources the continuous
    artwork takes turns from (playlists.sources) and `now_minute` the minute of the day, or None where the list
    marks no block as on now. Each layout keeps one tone (0-5) on every page. A custom website has no layout
    blocks. Blocks that overlap sit on rows of their own, so each stays visible; those of installed layouts and
    Artwork take turns (apps.plan).
    """
    if custom_site:
        available = []
    names = {apps.ARTWORK_ID: source_name(apps.ARTWORK), **{item.id: source_name(item) for item in available}}
    tones = {apps.ARTWORK_ID: "art", **{item.id: index % 6 for index, item in enumerate(available)}}
    shown = [(index, block) for index, block in enumerate(day.blocks)
             if not custom_site or block.app == apps.ARTWORK_ID]
    shown.sort(key=lambda item: (minutes(item[1].start), minutes(item[1].end), item[0]))

    def title(block):
        if block.app != apps.ARTWORK_ID:
            return names.get(block.app, block.app)
        # A block from an older version names no source: it shows what plays all day.
        return works_name(block.source, lists)

    ends = []  # where the last block of each row ends
    moments = []
    for index, block in shown:
        begin, finish = minutes(block.start), minutes(block.end)
        row = next((row for row, end in enumerate(ends) if end <= begin), len(ends))
        ends[row:row + 1] = [finish]
        others = [title(other) for _index, other in shown
                  if block.app in names and other.app in names and other.app != block.app
                  and minutes(other.start) < finish and begin < minutes(other.end)]
        app_id = block.app
        artwork = app_id == apps.ARTWORK_ID
        moments.append({
            "index": index, "app": app_id, "name": title(block), "missing": app_id not in names,
            "tone": tones.get(app_id, "missing"), "artwork": artwork, "start": block.start, "end": block.end,
            "source": block.source or "",
            "text": span_text(block.start, block.end), "times": first_upper(dash_span(block.start, block.end)),
            "label": title(block) if artwork else tight_span(block.start, block.end), "row": row,
            "left": percent(begin), "width": percent(finish - begin),
            "now": now_minute is not None and begin <= now_minute < finish,
            "turns": names_text(list(dict.fromkeys(others))) if others else ""})
    return {"moments": moments, "rows": max(len(ends), 1),
            "continuous": _("Custom page") if custom_site else continuous_text(rotating, lists)}


def rotating_names(rotating, lists):
    """The names of the sources that the continuous artwork takes turns from."""
    return [works_name(source, lists) if source in playlists.RESERVED else lists[source]["name"]
            for source in rotating if source in playlists.RESERVED or source in lists]


def continuous_text(rotating, lists):
    """What plays in the free hours, as the strip says it: "Continuous: My selection and Flowers, taking turns"."""
    names = rotating_names(rotating, lists)
    if not names:
        return _("Continuous artwork")
    if len(names) == 1:
        return _("Continuous: %(names)s", names=names[0])
    return _("Continuous: %(names)s, taking turns", names=names_text(names))


def every(seconds):
    """ "every minute", "every 2 min", "every hour", "every 30 sec"."""
    if seconds == 60:
        return _("every minute")
    if seconds == 3600:
        return _("every hour")
    return _("every %(duration)s", duration=duration(seconds))


def source_name(item):
    """A layout's one name on every page, in the page's language; the built-in Artwork too."""
    return _("Artwork") if item.id == apps.ARTWORK.id else layout_text(item.id, item.name)


def lazy_source_name(item):
    """source_name() for a lazy text, such as a job's label: in the language of the page that draws it."""
    return lazy_pgettext(TEXT_CONTEXT + item.id, item.name)


def folded(text):
    """A text as the Show now filter compares it, without case or accents (app.js does the same)."""
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c)).lower()


def plan_name(item, lists):
    """A plan's layout by name. An Artwork block with a source is named by it, as on the block (works_name); the
    Artwork that fills the free hours is the continuous artwork, as on the Schedule page."""
    if item.source:
        return works_name(item.source, lists)
    return _("Continuous artwork") if item.id == apps.ARTWORK.id else source_name(item)


def schedule_text(plan, lists):
    """Plain words for what a plan shows: the layout, or the layouts that take turns and how often they switch."""
    if not plan.apps:
        return ""
    names = names_text(plan_name(app, lists) for app in plan.apps)
    if not plan.rotate:
        return names
    return _("%(names)s take turns, switching %(every)s", names=names, every=every(plan.swap_seconds))


def when(moment, now):
    """A time as the user's clock: "7:00 AM" today, else "Mon 7:00 AM"."""
    moment = moment.astimezone(now.tzinfo)
    text = clock(moment.strftime("%H:%M"))
    if moment.date() == now.date():
        return text
    return _("%(day)s %(time)s", day=DAY_LABELS[moment.weekday()], time=text)


def at(moment, now):
    """A time in a sentence: "at 7:00 AM" today, else "on Mon at 7:00 AM"."""
    moment = moment.astimezone(now.tzinfo)
    text = clock(moment.strftime("%H:%M"))
    if moment.date() == now.date():
        return _("at %(time)s", time=text)
    return _("on %(day)s at %(time)s", day=DAY_LABELS[moment.weekday()], time=text)


def day_and_time(moment, day=True):
    """A moment as "Nov 1, 7:05 AM" ("1 nov., 07:05" in French), or only its time with day=False."""
    text = clock(moment.strftime("%H:%M"))
    if not day:
        return text
    date = format_date(moment, pgettext("date format", "MMM d"), locale=current_locale())
    return _("%(day)s, %(time)s", day=date, time=text)


# Plain sentences for TV and household settings errors, by the field that failed.
FIELD_ERRORS = {
    "daily_sources": lazy_gettext("Switch on My selection or at least one playlist in the Schedule."),
    "ip": lazy_gettext("Use the TV's local IP address, such as 192.168.1.50."),
    "mac": lazy_gettext("Use a MAC address such as AA:BB:CC:DD:EE:FF."),
    "broadcast": lazy_gettext("Use a private broadcast address, such as 192.168.1.255."),
    "tv_name": lazy_gettext("Give the TV a name of 1 to 60 characters."),
    "timezone": lazy_gettext("Pick a timezone from the list, such as America/New_York."),
    "language": lazy_gettext("Pick a language from the list."),
    "refresh_minutes": lazy_gettext("Refresh every 1 minute to 24 hours."),
    "change_at": lazy_gettext("Pick a time for the new day of artwork."),
    "change_every": lazy_gettext("Pick how often the artwork changes."),
    "entry": lazy_gettext("Use a page inside the website folder, such as index.html."),
    "path": lazy_gettext("Use a folder inside the sites folder, such as my-site/dist."),
    "ready_selector": lazy_gettext("Use a ready selector of up to 200 characters."),
    "at": lazy_gettext("Pick a turn-on time."),
}
MODEL_ERRORS = {
    "Scheduled wake needs both a TV IP and MAC address":
        lazy_gettext("A turn-on time needs the TV's IP and MAC address. Add them in TV settings, "
                     "or remove the turn-on time."),
    "Each TV needs its own name, identity, and address": lazy_gettext("Each TV needs its own name and IP address."),
}


def plain(error):
    """One plain sentence for a settings ValidationError. Never a field path or a model term."""
    item = error.errors(include_input=False, include_url=False)[0]
    text = item["msg"].removeprefix("Value error, ").rstrip(".")
    if text in MODEL_ERRORS:
        return str(MODEL_ERRORS[text])
    field = next((str(part) for part in reversed(item["loc"]) if str(part) in FIELD_ERRORS), None)
    return str(FIELD_ERRORS[field]) if field else _("Check the values and try again.")


# Real failures of an Art Mode action: the job shows "Failed".
NO_ANSWER = lazy_gettext("The TV did not answer. Check that it is on and in Art Mode.")
FAILURES = {"network": lazy_gettext("The TV does not answer, and the server could not send the wake signal.")}


def failure(error):
    """Log Art Frames' own messages; other libraries may echo URLs, tokens or page content."""
    trace = error.__traceback__
    while trace is not None and trace.tb_next is not None:
        trace = trace.tb_next
    own = trace is not None and Path(trace.tb_frame.f_code.co_filename).resolve().is_relative_to(PACKAGE)
    if own and type(error) in OWN_ERRORS:
        return f"{type(error).__name__}: {str(error)[:200]}"
    return type(error).__name__


def save_card(store, page, card, values, change, *, endpoint, anchor=None, message=None, done=None,
              url_values=None):
    """Save one card: store(change) writes the settings, then the page opens at the card with `message`
    ("Saved." in the page's language by default).

    An error draws the page again (400) with the posted values and one plain sentence under the card:
    a CardError's own text, a ValidationError through plain(), or a general sentence for any other
    failure, which is logged. A form drawn for an older schedule opens the latest one, with a note
    at the card the StaleForm names.
    """
    try:
        store(change)
    except StaleForm as stale:
        flash(str(stale.message or STALE), f"card-{stale.anchor}:error")
        return redirect(url_for(endpoint, _anchor=stale.anchor, **(url_values or {})))
    except CardError as error:
        text = str(error)
    except ValidationError as error:
        text = plain(error)
    except (ValueError, OSError) as error:
        current_app.logger.warning("The %s card could not be saved: %s", card, failure(error))
        text = _("The settings could not be saved. Try again.")
    else:
        if done:
            done()
        anchor = anchor() if callable(anchor) else anchor or card
        flash(message() if callable(message) else message or _("Saved."), f"card-{anchor}:success")
        return redirect(url_for(endpoint, _anchor=anchor, **(url_values or {})))
    return page({"card": card, "values": values, "error": text}, 400)


def scheduler_alive(displays):
    alive = getattr(displays, "alive", None)
    if callable(alive):
        alive = alive()
    if alive is None:
        thread = getattr(displays, "thread", None)
        alive = thread is None or thread.is_alive()  # None: not started (tests, startup)
    return bool(alive)


def clock(value):
    """A stored 24-hour "HH:MM" as "7:00 AM", or "07:00" in a language with a 24-hour clock."""
    hour, minute = (int(part) for part in value.split(":"))
    if hour24():
        return f"{hour:02d}:{minute:02d}"
    return f"{hour % 12 or 12}:{minute:02d} {'AM' if hour < 12 else 'PM'}"


def scale_label(hour):
    """An hour on the Schedule timeline's scale (0 to 24): "12 AM", "3 PM", or "15 h"."""
    if hour24():
        return f"{hour} h"
    return f"{hour % 12 or 12} {'AM' if hour % 24 < 12 else 'PM'}"


def panel_notes(place):
    """This request's flashed notes for one place, as (category, text).

    place is "notice" (the top of the page), a key of NOTE_PLACES, or a card's place "card-<id>" (a
    saved card on the Schedule, Picture, TV settings and Household settings pages). Templates call it,
    so no template knows how a panel note is marked.
    """
    notes = []
    for category, message in get_flashed_messages(with_categories=True):
        where, _, rest = category.partition(":")
        if rest and (where in NOTE_PLACES or where.startswith("card-")):
            if where == place:
                notes.append((rest, message))
        elif place == "notice":
            notes.append((category, message))
    return notes


def tv_state(status, demo):
    """A TV's state word and its status-dot tone, from its stored status only."""
    if demo:
        return {"word": _("Demo"), "tone": "not-done"}
    if status.get("playing"):
        return {"word": _("Watching TV"), "tone": "running"}
    if status.get("awake"):
        return {"word": _("Art Mode"), "tone": "done"}
    if status.get("paired") and status.get("known"):
        return {"word": _("Standby"), "tone": "not-done"}
    if status.get("paired"):
        return {"word": _("Status unknown"), "tone": "waiting"}
    return {"word": _("Not paired"), "tone": "warning"}


# A TV's health checks (health_checks): the tone of each row, and how many problems a TV has.
PROBLEM, OK, INFO = "problem", "ok", "info"
WAKE_TIME = re.compile(r"at (\d\d:\d\d)")


def wake_check(text, cfg):
    """The Health row of the last scheduled wake, from Controller._wake_result's fixed text. None without a wake."""
    words = wake_words(cfg.app_schedule.week)
    if not words:
        return None
    text = text if isinstance(text, str) else ""
    times = [clock(found) for found in WAKE_TIME.findall(text or "")]
    if not text:
        return {"id": "wake", "tone": INFO, "title": _("Turns on at %(times)s. It has not run yet.", times=words)}
    if text.startswith("Wake confirmed"):
        title = _("Last turn-on reached Art Mode at %(time)s", time=times[0]) if times else _("Last turn-on reached Art Mode")
        return {"id": "wake", "tone": OK, "title": title}
    if text.startswith("Wake not confirmed"):
        return {"id": "wake", "tone": INFO, "title": _("Last turn-on was late"),
                "detail": _("The TV reached Art Mode at %(time)s, after the turn-on time.", time=times[-1]) if len(times) > 1 else ""}
    if text.startswith("Wake was attempted"):
        return {"id": "wake", "tone": PROBLEM, "title": _("Last turn-on did not reach Art Mode"),
                "detail": _("Check the TV's MAC address, and turn on Power On with Mobile on the TV."), "fixes": ["connection"]}
    if text.startswith("Wake ended in TV mode"):
        title = _("Last turn-on at %(time)s ended in TV mode, not Art Mode", time=times[0]) if times else (
            _("Last turn-on ended in TV mode, not Art Mode"))
        return {"id": "wake", "tone": INFO, "title": title,
                "detail": _("Art Frames turned the TV on, but it came on in TV mode and stayed there after one request "
                            "to switch. To show art, press the power button on the TV's remote once: it switches the "
                            "TV to Art Mode.")}
    if "programme" in text:
        return {"id": "wake", "tone": INFO, "title": _("Last turn-on was skipped because someone was watching TV")}
    if "room is dark" in text:
        return {"id": "wake", "tone": INFO, "title": _("Last turn-on was skipped because the room was dark")}
    return {"id": "wake", "tone": INFO, "title": _("Last turn-on was skipped because the TV was not paired")}


# The next steps of the "did not turn on for someone" Health row, by sensor_control's wake result code.
WAKE_STEPS = {
    "not-confirmed": (lazy_gettext("Make sure the TV is plugged in."),
                      lazy_gettext("On the TV, turn on Settings › General › Network › Expert Settings › Power On with Mobile."),
                      lazy_gettext("Select Turn on now to test.")),
    "missing-mac": (lazy_gettext("Add the TV's MAC address in TV settings."),),
    "network": (lazy_gettext("Art Frames needs host networking to send the turn-on signal. See the hosting docs."),),
    "unpaired": (lazy_gettext("Pair the TV in TV settings."),),
}
HOSTING_DOCS = "https://github.com/brianmuse/art-frames/blob/main/docs/hosting.md"


def sensor_wake_row(row, cfg, state):
    """The sensor's "did not turn on for someone" row with real next steps and a Turn on now button.

    sensor_control.wake_check() writes the row; this keeps its detail and time, and replaces its one fix
    (the Sensor page, which cannot fix a failed turn-on). `state` is the stored sensor control state.
    Other rows pass through unchanged.
    """
    if row.get("id") != "sensor-wake" or row.get("tone") != PROBLEM:
        return row
    code = state.get("wake_result")
    steps = WAKE_STEPS.get(code, WAKE_STEPS["not-confirmed"])
    if code == "unpaired":
        fixes = ["pair"]
    elif code == "missing-mac" or not cfg.tv.mac:
        fixes = ["connection"]
    elif code == "network":
        fixes = ["wake", "docs"]
    else:
        fixes = ["wake", "connection"]
    title = _("%(name)s did not turn on for someone", name=cfg.tv_name)
    return {**row, "title": title, "steps": [str(step) for step in steps], "fixes": fixes,
            "docs": HOSTING_DOCS if code == "network" else ""}


def failing_apps(status_apps, apps_used):
    """The layouts whose last refresh failed on this TV, and the layouts that refreshed fine, as two lists of (layout, AppHealth)."""
    failed, fine = [], []
    for item in apps_used:
        record = status_apps.get(item.id)
        if record and record.last_error_at and (not record.last_success or record.last_error_at > record.last_success):
            failed.append((item, record))
        elif record and record.last_success:
            fine.append((item, record))
    return failed, fine


def help_parts(text):
    """A setting's help as (first sentence, the rest). The page shows the rest under "Learn more"."""
    match = re.match(r"(.+?[.!?])\s+(\S.*)", text or "", re.S)
    return (match.group(1), match.group(2)) if match else (text or "", "")


REFRESH_PRESETS = (  # Household settings → Refresh: (value, label, minutes, line under it)
    ("often", lazy_gettext("Often"), 5, lazy_gettext("Every 5 min. For photos and clocks.")),
    ("normal", lazy_pgettext("refresh preset", "Normal"), 15, lazy_gettext("Every 15 min. Good for most layouts.")),
    ("calm", lazy_gettext("Calm"), 60, lazy_gettext("Every hour. For dashboards that change slowly.")),
)


REFRESH_OPTIONS = [(key, label, line, {"refresh": str(minutes)}) for key, label, minutes, line in REFRESH_PRESETS]


def refresh_preset(minutes):
    """The refresh preset these minutes match, or "custom"."""
    return next((key for key, _, value, _ in REFRESH_PRESETS if value == minutes), "custom")


def refresh_saved(minutes):
    return _("Saved. Layouts refresh every %(duration)s, starting with the next update.",
             duration=duration(minutes * 60))


def changed_count(fields, values, configured=()):
    """How many of these layout settings differ from their default: the "N changed" of an Advanced row."""
    count = 0
    for field in fields:
        if field.type == "secret":
            count += field.key in configured
        elif field.type == "list":
            count += bool(values.get(field.key))
        else:
            count += values.get(field.key, field.default) != field.default
    return count


def choice_label(value, layout_id=None):
    """A choice value as people read it: "cover" is "Cover", "top_stories" is "Top stories". With the
    layout's ID, in the page's language."""
    words = choice_words(value)
    return layout_text(layout_id, words) if layout_id else words


def shown_value(layout_id, setting, value):
    """A saved value in a before-and-after list: a choice in the page's language, anything else as saved."""
    if setting.type != "choice":
        return str(value)
    words = choice_words(value)
    shown = layout_text(layout_id, words)
    return str(value) if shown == words else shown


SOURCE_LIMIT = 8_192  # .dayframe-source.json is a few hundred bytes


def app_source(chosen):
    """Where an installed layout came from, in plain words, from its .dayframe-source.json. None without one.

    Only whitelisted fields are read (see docs/cli-deployment.md). The link is kept only for GitHub.
    """
    path = chosen.manifest_path.parent / names.SOURCE_FILE
    try:
        # A link could point at any private JSON file, whose fields would then show on the page.
        if path.is_symlink() or not path.is_file() or path.stat().st_size > SOURCE_LIMIT:
            return None
        record = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict):
        return None
    text = lambda key: str(record.get(key) or "")[:200]  # noqa: E731
    kind, label, commit, ref = text("kind"), text("label"), text("commit")[:7], text("ref")
    if kind == "path":
        line = _("Local folder %(name)s", name=label) if label else _("A local folder")
    else:
        line = text("repository") or label or _("A Git repository")
        if ref:
            line += f" · {ref}"
    if commit:
        line = _("%(source)s at %(commit)s", source=line, commit=commit)
    try:
        installed = format_date(datetime.fromisoformat(text("installed_at")), pgettext("date format", "MMM d, y"),
                                locale=current_locale()) if text("installed_at") else ""
    except ValueError:
        installed = ""
    url = text("url")
    return {"text": line, "installed": installed,
            "url": url if url.startswith("https://github.com/") else ""}


def options_fingerprint(manifest):
    """A short hash of a layout's options on each TV: the ordered (key, type) of its display_settings.
    The On each TV form carries it, so a form drawn for other switches is refused. A new label or
    help text does not change it."""
    items = [[item.key, item.type] for item in manifest.display_settings]
    return hashlib.sha256(json.dumps(items).encode()).hexdigest()[:16]


def copy_matches(path, digest):
    """Whether the file at `path` holds the image with `digest`, so its URL never gets a 409."""
    try:
        if path.stat().st_size > site.MAX_ASSET:
            return False
        return hashlib.sha256(path.read_bytes()).hexdigest() == digest
    except OSError:
        return False


OPTIONS_STALE = lazy_gettext("This layout's options changed after the page opened. Here are its latest options.")


def missing_secrets(chosen, root):
    """The top-level private settings of a layout that are still empty: the layout needs setup until they are set."""
    if chosen.builtin:
        return []  # the built-in Artwork has no settings
    store = chosen.store(root)
    manifest = store.manifest() or chosen.manifest
    configured = store.public_values(manifest)[1]
    return [item for item in manifest.settings if item.type == "secret" and item.key not in configured]


def setting_words(label):
    """A setting's label inside a sentence: "Shared album link" is "shared album link", "API key" stays."""
    first = label.split(" ", 1)[0]
    return label if len(first) > 1 and first.isupper() else label[:1].lower() + label[1:]


def setup_text(chosen, missing):
    """Why a layout needs setup, in one sentence: "Photos needs a shared album link before it can show anything." """
    label = missing[0].label
    values = {"name": layout_text(chosen.id, chosen.name), "setting": setting_words(layout_text(chosen.id, label))}
    if setting_words(label)[:1].lower() in "aeiou":  # the article follows the English word
        return _("%(name)s needs an %(setting)s before it can show anything.", **values)
    return _("%(name)s needs a %(setting)s before it can show anything.", **values)


def test_text(record, now):
    """The result of Health's last "Test <app>" after the layout's last error, in words, or "".

    A passed test does not clear the problem: only a refresh on the TV does.
    """
    if not record.test_at or (record.last_error_at and record.test_at < record.last_error_at):
        return ""
    moment = clock(record.test_at.astimezone(now.tzinfo).strftime("%H:%M"))
    if record.test_error:
        return _("Test failed at %(time)s: %(error)s.", time=moment, error=record.test_error.rstrip("."))
    return _("Test passed at %(time)s. The next refresh on the TV clears this problem.", time=moment)


def timed_out(error):
    """Whether a layout's stored error says it took too long, so testing it again is the first fix."""
    text = (error or "").lower()
    return "in time" in text or "timed out" in text or "timeout" in text


def health_checks(screen, cfg, now, available, *, alive, demo, settings_root=None, sensor_rows=()):
    """This TV's health, top to bottom, from stored state only. Never contacts the TV.

    Each check is {"id", "tone" (PROBLEM, OK or INFO), "title", "detail", "when", "fixes", "app",
    "field", "test"}. "fixes" names the buttons the page draws: "pair", "check", "retry", "app" (the
    layout's page), "setup" (the layout's first empty setting, "field"), "test" (render the layout once, see
    preview_site; "test" holds the last result), "connection" (TV settings) and "sensor" (the Sensor
    page). Problems come first, in order; the first is the headline on Now, Home and the sidebar.
    `settings_root` holds the layouts' saved settings, to find layouts that need setup. `sensor_rows` are the rows
    of sensor_control.health_check() and hub_check(), without the Nones.
    """
    state = screen.library.state
    status, checked = state("tv_status", {}), state("tv_status_at")
    name = cfg.tv_name
    checks = []
    if alive:
        checks.append({"id": "scheduler", "tone": OK, "title": _("Art Frames is running")})
    else:
        checks.append({"id": "scheduler", "tone": PROBLEM, "title": _("The Art Frames scheduler stopped"),
                       "detail": _("Scheduled updates and wake times do not run. Restart Art Frames.")})
    paired = demo or status.get("paired")
    if paired:
        checks.append({"id": "paired", "tone": OK, "title": pgettext("health check", "Paired")})
    else:
        checks.append({"id": "paired", "tone": PROBLEM, "title": _("%(name)s is not paired", name=name),
                       "detail": _("Pair %(name)s to show pictures on it.", name=name), "fixes": ["pair"]})
    if paired:
        if not checked:
            checks.append({"id": "answer", "tone": INFO, "title": _("Art Frames has not checked %(name)s yet", name=name),
                           "detail": _("Checking never wakes the TV. Only the turn-on time or the sensor turns it on."),
                           "fixes": ["check"]})
        elif status.get("known"):
            checks.append({"id": "answer", "tone": OK, "title": _("%(name)s answered · %(state)s", name=name, state=tv_state(status, demo)["word"]),
                           "when": ago(checked, now)})
        else:
            checks.append({"id": "answer", "tone": INFO, "title": _("TV did not answer at the last check"),
                           "detail": _("It may be off or in deep standby. Art Frames never wakes it to check."),
                           "when": ago(checked, now), "fixes": ["check"]})
    error, error_at = state("scheduler_error"), state("scheduler_error_at")
    shown = state("last_display") or {}
    shown = shown if shown.get("device") == cfg.tv.identity else {}
    if error:
        checks.append({"id": "update", "tone": PROBLEM, "title": _("The last scheduled update failed"),
                       "detail": str(shown_error(str(error))).rstrip(".") + ".", "when": ago(error_at, now) if error_at else "",
                       "fixes": ["retry"]})
    elif shown.get("at"):
        checks.append({"id": "update", "tone": OK, "title": _("Last update reached the TV"), "when": ago(shown["at"], now)})
    elif paired:
        checks.append({"id": "update", "tone": INFO, "title": _("Nothing sent yet"),
                       "detail": _("Art Frames sends a picture when %(name)s is on in Art Mode.", name=name)})
    used = [item for item in available if apps.uses(cfg, item, available)]
    setup = [(item, missing) for item in used if settings_root is not None
             for missing in [missing_secrets(item, settings_root)] if missing]
    for item, missing in setup:
        checks.append({"id": f"setup-{item.id}", "tone": PROBLEM, "title": _("%(name)s needs setup", name=source_name(item)),
                       "detail": _("Add the %(setting)s so %(name)s can show pictures.",
                                   setting=setting_words(missing[0].label), name=source_name(item)),
                       "fixes": ["setup"], "app": item.id, "field": missing[0].key})
    used = [item for item in used if item not in {app for app, missing in setup}]
    if used:
        failed, fine = failing_apps(screen.controller.rotation_status(now).apps, used)
        for item, record in failed:
            checks.append({"id": f"app-{item.id}", "tone": PROBLEM, "title": _("%(name)s could not refresh", name=source_name(item)),
                           "detail": (record.last_error or "").rstrip(".") + "." if record.last_error else "",
                           "when": ago(record.last_error_at, now), "app": item.id, "test": test_text(record, now),
                           "fixes": ["test", "app"] if timed_out(record.last_error) else ["app", "test"]})
        if fine:
            title = _("%(names)s refresh OK", names=names_text(source_name(item) for item, record in fine))
            checks.append({"id": "apps", "tone": OK, "title": title})
        waiting = [item for item in used if item not in {app for app, record in failed + fine}]
        if waiting:
            title = ngettext("%(names)s has not refreshed on this TV yet", "%(names)s have not refreshed on this TV yet",
                             len(waiting), names=names_text(source_name(item) for item in waiting))
            checks.append({"id": "apps-waiting", "tone": INFO, "title": title})
    note = artwork_note(cfg, screen.library, now) if apps.sources(cfg, available) else ""
    if note:
        title, detail, fix = ARTWORK_CHECKS[note]
        checks.append({"id": "artwork", "tone": INFO, "title": str(title), "detail": str(detail), "fixes": [fix]})
    wake = wake_check(state("wake_result"), cfg)
    if wake:
        checks.append(wake)
    for row in sensor_rows:
        checks.append(dict(row))
    for check in checks:
        check.setdefault("test", "")
        check.setdefault("field", "")
        check.setdefault("detail", "")
        check.setdefault("when", "")
        check.setdefault("fixes", [])
        check.setdefault("app", "")
        check.setdefault("steps", [])
        check.setdefault("docs", "")
    checks.sort(key=lambda check: check["tone"] != PROBLEM)  # stable: problems first, each group in order
    return checks


def health_headline(checks):
    """The first problem, or None when every check passes; and the number of problems."""
    problems = [check for check in checks if check["tone"] == PROBLEM]
    return (problems[0] if problems else None), len(problems)


def renderer_ready(endpoint):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
            probe.settimeout(1)
            probe.connect(endpoint)
    except OSError:
        return False
    return True


def no_network():
    raise RuntimeError("Tests and the demo never call GitHub")


def discovery_line(art, library):
    """Why a discovery is on the TV, as one line. The banner already says what a radio started from."""
    if art["search_id"] == playlists.RADIO:
        try:
            return similar.reason_text(art["reason"])
        except KeyError:
            return ""
    start = next((one for one in library.all() if art["close_to"] and one["id"] == art["close_to"]), None)
    if start and art["reason"] == "artist":
        return _("Discovery: close to the works by %(artist)s that you kept", artist=start["artist"])
    try:
        why = similar.reason_text(art["reason"]) if art["reason"] else ""
    except KeyError:  # a label that another version of Art Frames wrote
        why = ""
    said = _("Discovery: close to “%(title)s”, which you kept", title=start["title"]) if start else _("Discovery")
    return " · ".join(filter(None, (said, why)))


def create_app(root: Path, *, config_path=None, password=None, demo=False, testing=False, reach=None, updates=None):
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    # A password file must be long. Without one, auth.json holds the password, or first-run setup makes it.
    if not demo and password is not None and len(password) < auth.FILE_MINIMUM:
        raise ValueError(
            "Set ART_FRAMES_PASSWORD_FILE (or DAYFRAME_PASSWORD_FILE) to a file containing a password "
            f"of at least {auth.FILE_MINIMUM} characters, or leave it unset to create a password in the browser"
        )
    configs = ConfigStore(root, config_path)
    configs.load()  # fail early on invalid installation settings
    try:
        # A layout whose source was renamed gets each TV's options back from its earlier scope.
        apps.keep_tv_options(configs, apps.installed())
    except (ValueError, OSError) as error:
        apps.log.warning("Could not restore TV options from an earlier install: %s", type(error).__name__)
    library = Library(root)
    playlists.convert_searches(configs, library)  # a checked saved search becomes a playlist, once
    providers.nga.use(root)
    thumbnail_cache = Thumbnails(root / "thumbnails")
    providers.keys.use(root)
    controller = Controller(configs, library, demo=demo)
    displays = Displays(configs, library, controller, demo=demo)
    # Tests run each queued command as it is added; a test can set mode "manual" and drain().
    jobs = displays.jobs = Jobs(mode="inline" if testing else "thread")
    key_file = root / ".session-secret"
    if not key_file.exists():
        private_write(key_file, secrets.token_bytes(32))
    secret_key = key_file.read_bytes()
    signin = auth.Auth(root, secret_key, password)
    if env("RESET_PASSWORD") == "1" and not demo:
        auth.log.warning(signin.reset())
    if signin.mode == "broken":
        auth.log.error(signin.problem())
    if reach is None:
        reach = Reach(env("BIND", "127.0.0.1"), env("PORT", "8765"), found=[], bridge=False)
    if updates is None:
        updates = Updates(root, default_on=signin.mode != "file", forced=forced_setting(env("UPDATE_CHECK")),
                          fetch=no_network if testing or demo else fetch_latest)
    # "*" in ART_FRAMES_HOSTS accepts any home network name (reach.host_allowed); Flask checks a plain list.
    hosts = env("HOSTS", "localhost,127.0.0.1,[::1]").split(",")
    lan_hosts = "*" in hosts
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=secret_key,
        MAX_CONTENT_LENGTH=25_000_000,
        SESSION_COOKIE_HTTPONLY=True,
        # Lax, not Strict: a link from another app or a QR code then opens signed in. Every POST still needs CSRF.
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=env("SECURE_COOKIES") == "1",
        # A sign-in lasts 30 days from the last visit: Flask sends the cookie again on each request.
        PERMANENT_SESSION_LIFETIME=timedelta(days=SESSION_DAYS),
        SESSION_REFRESH_EACH_REQUEST=True,
        TRUSTED_HOSTS=None if lan_hosts else hosts,
        TESTING=testing,
    )
    init_i18n(app, lambda: displays.configs.load().language)
    app.extensions.update(
        configs=configs, library=library, controller=controller, displays=displays, tv_discovery=TVDiscovery(), jobs=jobs,
        auth=signin, reach=reach, updates=updates,
    )
    # The Sensor page and its control loop (sensor_web.py, sensor_control.py). __main__.py starts the loop.
    # sensor_web imports save_card from this module, so its blueprint is imported here, after this module loads.
    from .sensor_web import now_status, room_view
    from .sensor_web import pages as sensor_pages

    app.extensions["searcher"] = Searcher()  # Find art's searches share its cache
    displays.searcher = app.extensions["searcher"]
    app.extensions["sensors"] = SensorHub(displays, demo=demo)

    def explorer_settings():
        cfg = app.extensions["configs"].load()  # not "configs", which below becomes the current request's
        return cfg.art.sources, household_content(cfg), cfg.timezone
    app.extensions["explorer"] = Filler(Catalogue(root / "explorer"), explorer_settings)  # __main__ starts it
    displays.catalogue = app.extensions["explorer"].catalogue
    app.register_blueprint(sensor_pages)
    from .server_web import pages as server_pages

    app.register_blueprint(server_pages)
    app.register_blueprint(api_web.pages)
    app.jinja_env.globals.update(
        timezone_choices=timezones.choices,  # for timezone_field() in _ui.html
        duration=duration, choices=choices, day_names=day_names, rule_label=rule_label, clock=clock,
        help_parts=help_parts, choice_label=choice_label, setting_words=setting_words, changed_count=changed_count,
        SWITCH_CHOICES=SWITCH_CHOICES, REFRESH_CHOICES=REFRESH_CHOICES, REFRESH_OPTIONS=REFRESH_OPTIONS, refresh_preset=refresh_preset, DAYS=DAY_LABELS,
        scale_label=scale_label, layout_text=layout_text, source_name=source_name,
        DEFAULT_SWAP_SECONDS=DEFAULT_SWAP_SECONDS,
    )
    # Resolve a stable target from each URL, never from another tab's session state.
    configs = LocalProxy(lambda: g.screen.configs)
    library = LocalProxy(lambda: g.screen.library)

    def client():
        return request.remote_addr or "unknown"

    def wants_json():
        return request.accept_mimetypes.best == "application/json" or request.path.endswith(".json")

    def form_token():
        """The token for the sign-in and setup forms, kept in this browser's session cookie."""
        if "form_token" not in session:
            session["form_token"] = secrets.token_urlsafe(32)
        return session["form_token"]

    def bare(template, status=200, **words):
        """A page before sign-in. It has no TV or settings, so it skips the page context. A request that
        cannot build URLs (an untrusted host) gets plain text."""
        try:
            body = app.jinja_env.get_template(template).render(form_token=form_token(), **words)
        except Exception:
            body = _("Sign in to Art Frames")
        return body, status, {"Content-Type": "text/html; charset=utf-8"}

    def signed_out():
        """The answer to a request without a sign-in. A page poll gets JSON, so app.js reloads to the form."""
        if wants_json():
            return {"status": "signed-out"}, 401, {"X-Sign-In": "required"}
        target = request.full_path.rstrip("?") if request.method == "GET" else "/"
        return bare("signin.html", 401, next=target, mode=signin.mode)

    def start_session():
        """Sign this browser in for SESSION_DAYS from its last visit."""
        session.clear()  # also drops the form token and the signed-out note
        session.permanent = True
        session["auth"] = signin.mark()
        session["csrf"] = secrets.token_urlsafe(32)

    def no_cookie():
        """A form post with no session cookie at all: the browser blocks cookies for this address."""
        return app.config["SESSION_COOKIE_NAME"] not in request.cookies

    def same_origin():
        """A sign-in or setup form must come from this site's own page.

        The form token is the main check: a page on another site cannot read it. Headers cannot be the
        main check, because on a plain-HTTP home address (http://192.168.1.20) browsers send no
        Sec-Fetch-Site, and some send "Origin: null". A header that names another site still refuses."""
        expected = session.get("form_token")
        supplied = request.form.get("form_token", "")
        if not expected or not hmac.compare_digest(supplied.encode(), expected.encode()):
            return False
        if request.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
            return False
        origin = request.headers.get("Origin")
        return origin in (None, "null") or urlsplit(origin).netloc == request.host

    def basic_user():
        """The HTTP Basic sign-in of a script or curl: True, False (wrong) or None (none sent).
        Art Frames never asks for Basic auth (no WWW-Authenticate), so browsers show the sign-in form."""
        credentials = request.authorization
        if not credentials or credentials.type != "basic":
            return None
        return (credentials.username in (names.LOGIN_USER, "art-frames")
                and signin.check(credentials.password or ""))

    @app.before_request
    def access():
        # A request Flask could not route (an untrusted host, a bad address) gets Flask's plain 400.
        # Nothing below may build a URL for it.
        if isinstance(request.routing_exception, SecurityError):
            abort(400, str(HOST_REFUSED))
        if isinstance(request.routing_exception, BadRequest):
            return None
        if lan_hosts and not host_allowed(request.host, hosts):
            abort(400, str(HOST_REFUSED))
        # The JSON API signs in with a device token only. It reads no cookie, so it needs no CSRF token.
        if api_web.covers(request.path):
            return api_web.access(signin, client(), demo=demo)
        # The sign-in page needs its stylesheet, fonts and icon before the browser signs in. Only those are public.
        if request.path == "/health" or (
                request.endpoint == "static" and (request.view_args or {}).get("filename") in SIGNIN_FILES):
            return None
        if not demo:
            if signin.mode == "broken":
                if wants_json():
                    return {"status": "broken", "message": BROKEN_PASSWORD}, 503
                return bare("signin.html", 503, mode="broken", next="/", done="", error=BROKEN_PASSWORD)
            if signin.mode == "setup":
                # Before the password exists, only first-run setup opens.
                if request.endpoint in ("first_run", "first_run_save"):
                    return None
                if request.method == "GET" and not wants_json():
                    return redirect(url_for("first_run"))
                return {"status": "setup"}, 401, {"X-Sign-In": "required"}
            signed = signin.valid_mark(session.get("auth"))
            # After a form sign-out, this browser's cached Basic sign-in no longer counts: it signs in
            # with the form again. A script sends no cookie, so Basic still works for it.
            credentials = request.authorization
            if not signed and credentials and credentials.type == "basic" and not session.get("signed_out"):
                wait = signin.throttle.wait(client())
                if wait:
                    return _("Too many sign-in tries. Wait a minute."), 429, {"Retry-After": str(wait)}
                signed = basic_user()
                if signed:
                    signin.throttle.passed(client())
                else:
                    signin.throttle.failed(client())
                    app.logger.warning("A sign-in with a wrong password came from %s", client())
            if not signed:
                if request.endpoint == "sign_in":
                    return None
                return signed_out()
        g.signed_in = True  # error_page shows the app shell only after this point
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        # A TV page names its TV in the path (/tv/<tv>/...); every other page and POST uses ?tv=.
        try:
            g.screen = displays.get((request.view_args or {}).get("tv") or request.args.get("tv", "main"))
        except ValueError:
            abort(404, UNKNOWN_TV)
        if request.method == "POST":
            supplied = request.form.get("csrf", "")
            if not hmac.compare_digest(supplied, session["csrf"]):
                abort(400, STALE_SESSION)

    def too_many_tries(wait):
        return ngettext("Too many tries. Wait %(num)s seconds, then try again.",
                        "Too many tries. Wait %(num)s seconds, then try again.", wait)

    def safe_next(value):
        """A page on this site to open after sign-in; never another site."""
        value = value or ""
        home = url_for("dashboard", tv=None)
        # Browsers drop tabs and new lines from an address, so "/\t/evil.example" would open another site.
        if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in value) or "\\" in value:
            return home
        if not value.startswith("/") or value.startswith("//"):
            return home
        parts = urlsplit(value)
        if parts.scheme or parts.netloc:
            return home
        return value

    @app.route("/sign-in", methods=["GET", "POST"])
    def sign_in():
        target = safe_next(request.values.get("next"))
        if g.get("signed_in"):
            return redirect(target)
        words = {"next": target, "mode": signin.mode, "done": request.args.get("done", "")}
        if request.method == "GET":
            return bare("signin.html", 200, **words)
        if no_cookie():
            return bare("signin.html", 400, **words, error=COOKIES_OFF)
        if not same_origin():
            return bare("signin.html", 400, **words, error=_("Open Art Frames again, then sign in."))
        wait = signin.throttle.wait(client())
        if wait:
            return bare("signin.html", 429, **words, error=too_many_tries(wait))
        if not signin.check(request.form.get("password", "")):
            signin.throttle.failed(client())
            app.logger.warning("A sign-in with a wrong password came from %s", client())
            return bare("signin.html", 401, **words, error=_("That password is not right. Try again."))
        signin.throttle.passed(client())
        start_session()
        app.logger.info("Signed in from %s", client())
        return redirect(target)

    @app.post("/sign-out")
    def sign_out():
        session.clear()
        session["signed_out"] = True
        return redirect(url_for("sign_in", tv=None, done="out"))

    @app.post("/sign-out-everywhere")
    def sign_out_everywhere():
        signin.sign_out_everywhere()
        session.clear()
        session["signed_out"] = True
        return redirect(url_for("sign_in", tv=None, done="everywhere"))

    def first_run_page(status=200, **words):
        typed = words.pop("code", request.args.get("code", ""))
        return bare("first_run.html", status, code=typed, code_ok=signin.check_code(typed),
                    minimum=auth.MINIMUM, **words)

    @app.get("/setup")
    def first_run():
        if signin.mode != "setup":
            return redirect(url_for("dashboard", tv=None))
        return first_run_page()

    @app.post("/setup")
    def first_run_save():
        if signin.mode != "setup":
            return redirect(url_for("dashboard", tv=None))
        code = request.form.get("code", "")
        if no_cookie():
            return first_run_page(400, code=code, error=COOKIES_OFF)
        if not same_origin():
            return first_run_page(400, code=code, error=_("Open the setup page again, then try again."))
        wait = signin.throttle.wait(client())
        if wait:
            return first_run_page(429, code=code, error=too_many_tries(wait))
        if signin.code_expired():
            fresh = auth.show_code(signin.new_code())
            app.logger.warning("The setup code expired. The new setup code is %s", fresh)
            print(f"New Art Frames setup code: {fresh}", flush=True)
            return first_run_page(400, code="", error=_("That setup code expired. Art Frames made a new one. "
                                                        "Find it in the log, then try again."))
        if not signin.check_code(code):
            signin.throttle.failed(client())
            app.logger.warning("A wrong setup code came from %s", client())
            return first_run_page(400, code="", error=_("That setup code is not right. Copy it from the log again."))
        try:
            signin.set_password(request.form.get("password", ""), request.form.get("repeat", ""), setup=True)
        except auth.PasswordError as error:
            return first_run_page(400, code=code, error=str(error))
        signin.throttle.passed(client())
        start_session()
        flash(_("Your password is saved. This device stays signed in for %(days)s days after each visit.",
                days=SESSION_DAYS), "success")
        return redirect(url_for("dashboard", tv=None))

    @app.url_defaults
    def target_tv(endpoint, values):
        if endpoint not in {"static", "health"} and "screen" in g:
            values.setdefault("tv", g.screen.id)

    @app.after_request
    def headers(response):
        response.headers.update(
            {
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "same-origin",
                "X-Frame-Options": "DENY",
                # The tile image URL carries its SHA-256, so its content never changes. The API sets
                # g.cache_control for its own picture addresses (api_web.py).
                "Cache-Control": "private, max-age=86400, immutable" if request.endpoint == "sent_image" and response.status_code == 200 else g.get("cache_control", "no-store"),
                "Content-Security-Policy": "default-src 'self'; style-src 'self'; script-src 'self'; "
                "img-src 'self' https://images.unsplash.com; "  # Unsplash's API terms require the hotlink
                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
            }
        )
        return response

    def sidebar_count(name, count):
        """A sidebar count runs on every page, so an unreadable record logs and shows no count, never a 500."""
        try:
            return count()
        except Exception as error:
            app.logger.warning("The %s count could not be read: %s", name, failure(error))
            return 0

    @app.context_processor
    def context():
        cfg = configs.load()
        job = jobs.get(request.args.get("job", "")) if "job" in request.args else None
        # Home shows every TV, and the Artwork pages send to any TV, so they watch a job of any TV.
        every_tv = request.endpoint in ("dashboard", "gallery", "artwork_page", "explorer", "discover", "playlists_page")
        job = job if job and (job.tv == g.screen.id or every_tv) and job.source == "you" else None
        finished = bool(job) and job.finished  # read once, so the page shows the note or the watcher
        tvs = [{**item, "state": tv_state(displays.get(item["id"]).library.state("tv_status", {}), demo)}
               for item in displays.items()]
        installed = apps.usable(cfg)
        # The sidebar shows Artwork when layouts are installed (Artwork shows outside their blocks), or when the
        # website asks for it.
        uses_artwork = bool(installed) or "art" in cfg.site.providers
        # The pages describe the first layout's entry page and artwork need, as its renders use them.
        cfg = apps.configure(cfg, installed[0]) if installed else cfg
        return {
            # The page this request draws; a form POST draws the page it belongs to.
            "nav_page": PAGE_OF.get(request.endpoint, request.endpoint),
            "installed_apps": installed,
            "uses_artwork": uses_artwork,
            # The layout whose settings page is open.
            "current_app": (request.view_args or {}).get("app_id", ""),
            "tvs": tvs,
            "current_tv": next(item for item in tvs if item["id"] == g.screen.id),
            "switch_url": switch_url,
            "tv_state": tv_state,
            "version": __version__,
            "update": updates.view(),
            "password_mode": signin.mode,
            "scheduler_ok": scheduler_alive(displays),
            # The number of problems on this TV's Health page, for the dot next to Health.
            "health_count": sidebar_count("Health", lambda: health_headline(checks_of(g.screen, None, None, installed))[1]),
            "job_note": job.public() if finished else None,
            "watch_job": job if job and not finished else None,
            "activity_count": jobs.active(),
            "cfg": cfg,
            "demo": demo,
            "csrf": session.get("csrf", ""),
            "panel_notes": panel_notes,
            "providers": providers.PROVIDERS,
            "now": datetime.now(ZoneInfo(cfg.timezone)),
            # The first installed layout's manifest: the Now page links to its settings page.
            "layout_manifest": installed[0].manifest if installed else None,
            "screens": displays.items(),
            "screen_id": g.screen.id,
        }

    def switch_url(tv_id):
        """The same page for another TV, so the TV switcher keeps the section. Other pages open its Overview."""
        endpoint = PAGE_OF.get(request.endpoint, request.endpoint)
        if endpoint == "tv_health" and "days" in request.args:
            return url_for(endpoint, tv=tv_id, days=request.args["days"])
        if endpoint == "app_page" and not displays.get(tv_id).configs.load().site.path:
            return url_for(endpoint, tv=tv_id, app_id=request.view_args["app_id"])
        if endpoint in TV_PAGES or endpoint in TV_AWARE_PAGES and endpoint != "app_page":
            return url_for(endpoint, tv=tv_id)
        return url_for("tv_overview", tv=tv_id)

    @app.errorhandler(413)
    def too_large(error):
        return error_page(error, message=_("Upload an image smaller than 25 MB."))

    def error_page(error, **words):
        """A styled error page. An unknown TV in the address leaves no TV for the sidebar: it shows the first TV.
        A request refused before it reached Art Frames (such as one for an untrusted host) gets the plain page."""
        if not g.get("signed_in"):
            return error  # the plain page: no sidebar, TV names or layout names before sign-in
        try:
            if "screen" not in g:
                g.screen = displays.get("main")
            return render_template("error.html", **words), error.code
        except (AttributeError, RuntimeError, ValueError, BuildError):
            return error

    @app.errorhandler(404)
    def not_found(error):
        if error.description == UNKNOWN_TV:
            return error_page(error, title=_("We can't find that TV"), message=_("It may have been removed."), action="home")
        return error_page(error, title=_("We can't find that page"),
                          message=_("It may have moved, or it was removed."), action="home")

    @app.errorhandler(400)
    def bad_request(error):
        if error.description == STALE_SESSION:
            # A form posts to its own route; reload the page the form belongs to.
            page = PAGE_OF.get(request.endpoint)
            try:
                url = request.url if request.method == "GET" else url_for(page) if page else url_for("dashboard", tv=None)
            except BuildError:
                url = url_for("dashboard", tv=None)
            return error_page(error, title=_("This page was open too long"), message=_("Reload it and try again."),
                              action="reload", reload_url=url)
        message = error.description if error.description and not error.description.startswith("The browser") else ""
        return error_page(error, message=(message.rstrip(".") + ".") if message else _("Check the address and try again."))

    def saved(fn, name):
        """Run a change and return its result text and category."""
        try:
            fn()
            return lazy_gettext("Saved."), "success"
        except ValidationError as error:
            messages = [
                ".".join(map(str, item["loc"])) + ": " + item["msg"]
                for item in error.errors(include_input=False, include_url=False)
            ]
            return " · ".join(messages), "error"
        except Busy:
            return lazy_gettext("Another update is running. Try again in a moment."), "info"
        except CardError as error:
            return str(error), "error"
        except (ValueError, OSError) as error:
            app.logger.warning("%s failed: %s", name, failure(error))
            return lazy_gettext("That action could not be completed. Check the image, source, or TV settings "
                                "and try again."), "error"
        except Exception as error:
            app.logger.warning("%s failed: %s", name, failure(error))
            return lazy_gettext("That action could not be completed. Your artwork is unchanged."), "error"

    def operation(fn, destination="gallery"):
        text, category = saved(fn, request.endpoint)
        flash(str(text), category)
        return redirect(url_for(destination))

    def queue(label, key, run, endpoint="tv_overview", *, place="notice", anchor=None, values=None, **options):
        """Queue a TV command and return to the page at once. The result shows when the job is done.

        `values` are the page's URL values; the TV's Now page opens on its "On the TV" tab by default.
        """
        screen = g.screen
        values = ({"view": "tv"} if endpoint == "tv_overview" else {}) if values is None else values
        job = Job(screen.id, screen.configs.load().tv_name, label, (screen.id, *key), run=run,
                  controller=screen.controller, place=place, **options)
        try:
            job, added = jobs.submit(job)
        except QueueFull as error:
            if place in PANELS:
                return display_note(str(error), "error", place)
            flash(str(error), "error")
            return redirect(url_for(endpoint, **values))
        if not job.finished:
            # "queued" marks the note, so the page script removes it when the result arrives.
            said = _("Queued: %(label)s", label=label) if added else _("Already queued: %(label)s", label=label)
            flash(said, f"{place}:info queued" if place in PANELS else "info queued")
        return redirect(url_for(endpoint, job=job.id, _anchor=anchor, **values))

    health_state = {"failed": ""}

    @app.get("/health")
    def health():
        # No configuration, file names, network details or tokens in the body.
        endpoint = None if demo else env("RENDERER_SOCKET")
        failed = (
            "scheduler" if not scheduler_alive(displays)
            else "renderer" if endpoint and not renderer_ready(endpoint)
            else ""
        )
        if failed != health_state["failed"]:
            health_state["failed"] = failed
            if failed:
                app.logger.warning("Health check failed: %s unavailable", failed)
            else:
                app.logger.info("Health check recovered")
        if failed:
            return {"status": "unavailable"}, 503
        return {"status": "ok"}

    def held_name(hold):
        """The name of the playlist, of Discovery or of the radio that a hold keeps on a TV."""
        if hold.radio:
            return radio.name(hold.radio)
        return (_("Discovery") if hold.playlist_id == playlists.DISCOVERY
                else library.get_playlist(hold.playlist_id)["name"])

    def named(playlist):
        """A playlist in a sentence that says what plays, by its "id" and "name"; Discovery goes by its name alone."""
        return playlist["name"] if playlist["id"] == playlists.DISCOVERY else _("playlist %(name)s", name=playlist["name"])

    def discovery_note(screen, cfg, stands_in=True):
        """What Discovery does instead of bringing works close to those kept, and why, or "". Stored state and a
        count of Explorer's catalogue only. Without ``stands_in``, a work of Discovery is on screen: only what
        kind of work it brings is worth saying."""
        empty = not any(art["kind"] == "selection" for art in library.all())
        if not stands_in:
            return _("My selection is empty, so Discovery brings museum masterpieces.") if empty else ""
        miss = screen.library.state(artwork.DISCOVERY_MISS)
        if miss in (None, "catalogue"):  # never tried, or the catalogue may have been filled since
            try:
                miss = "" if artwork.works_to_discover(cfg, app.extensions["explorer"].catalogue) else "catalogue"
            except (OSError, sqlite3.Error):
                miss = "catalogue"
        if empty:
            return (_("My selection is empty, and Explore has no masterpiece to offer yet.") if miss in ("catalogue", "close")
                    else _("My selection is empty, so Discovery brings museum masterpieces."))
        return {"catalogue": _("Explore has no work to offer yet, so My selection shows instead."),
                "close": _("Nothing new is close to your works for now, so My selection shows instead."),
                "failed": _("A museum did not answer, so My selection shows instead. Art Frames will try again."),
                }.get(miss, "")

    def hold_view(cfg, status, now, available):
        """The hold's words, or None without a hold: {"app", "until", "time"}. A chosen artwork is named by its title,
        and its banner has its own "text" (on which TV it shows)."""
        hold = status.hold
        if hold is None:
            return None
        moment = when(hold.until, now) if hold.until else ""
        if hold.radio and hold.until and hold.until - now < timedelta(days=1):  # its clock is enough, also after midnight
            moment = clock(hold.until.astimezone(now.tzinfo).strftime("%H:%M"))
        until = _("until you resume") if hold.until is None else _("until %(time)s", time=moment)
        if hold.builtin:
            text = (_("Shown on %(tv)s until you resume", tv=cfg.tv_name) if hold.until is None else
                    _("Shown on %(tv)s until %(time)s", tv=cfg.tv_name, time=moment))
            name = held_name(hold) if hold.playlist_id or hold.radio else library.get(hold.art_id)["title"]
            if hold.radio:
                text = (_("%(name)s plays on %(tv)s until you resume", name=name, tv=cfg.tv_name) if hold.until is None else
                        _("%(name)s plays on %(tv)s until %(time)s", name=name, tv=cfg.tv_name, time=moment))
            return {"app": name, "until": until, "time": moment, "text": text}
        shown = apps.find(hold.app, available)
        return {"app": source_name(shown) if shown else hold.app, "until": until, "time": moment}

    def artwork_holds():
        """(TV ID, hold banner) for each TV that holds a chosen artwork, for the Artwork pages."""
        found = []
        for item in displays.items():
            screen = displays.get(item["id"])
            cfg = screen.configs.load()
            now = datetime.now(ZoneInfo(cfg.timezone))
            status = screen.controller.rotation_status(now)
            if status.hold and status.hold.art_id:
                found.append((screen.id, hold_view(cfg, status, now, [])))
        return found

    def playlist_holds():
        """(TV ID, hold banner) for each TV that holds a playlist, for the Playlists page."""
        found = []
        for item in displays.items():
            screen = displays.get(item["id"])
            cfg = screen.configs.load()
            now = datetime.now(ZoneInfo(cfg.timezone))
            hold = screen.controller.rotation_status(now).hold
            if hold and hold.playlist_id:
                name = held_name(hold)
                text = (_("%(name)s plays on %(tv)s until you resume", name=name, tv=cfg.tv_name) if hold.until is None else
                        _("%(name)s plays on %(tv)s until %(time)s", name=name, tv=cfg.tv_name, time=when(hold.until, now)))
                found.append((screen.id, {"text": text}))
        return found

    def setup_keys(available):
        """{app id: the key of its first empty private setting}, for each layout that needs setup."""
        return {chosen.id: missing[0].key for chosen in available if (missing := missing_secrets(chosen, root))}

    def period_words(playlist):
        if not playlist["starts"]:
            return _("No period")
        return _("From %(start)s to %(end)s, every year", start=month_day(playlist["starts"]),
                 end=month_day(playlist["ends"]))

    def show_menu(screen, cfg, now, available):
        """What "Show now" offers on one TV: its layouts, the works, the playlists and how long a hold lasts.

        None for a TV with a custom website, or that is not paired (outside demo mode).
        """
        if cfg.site.path or not demo and not screen.library.state("tv_status", {}).get("paired"):
            return None
        plan = screen.controller.plan(cfg, now, available)
        until = rotation.hold_until_next_change(plan, now)
        nearest = plan.next_change is not None and until == plan.next_change
        hours = int(rotation.MAX_HOLD.total_seconds() // 3600)
        if nearest:
            names = names_text(source_name(item) for item in plan.next_apps) or _("The schedule")
            following = _("Until the next slot (%(name)s %(time)s)", name=names, time=at(until, now))
        else:
            following = ngettext("%(num)s hour, then back to automatic (until %(time)s)",
                                 "%(num)s hours, then back to automatic (until %(time)s)", hours,
                                 time=when(until, now))
        works = library.all()
        known = {art["id"] for art in works}
        listed = [{"id": item["id"], "name": item["name"], "period": period_words(item),
                   "works": [art_id for art_id in item["works"] if art_id in known]} for item in library.playlists()]
        hold = screen.controller.rotation_status(now).hold
        # What was chosen by hand, which "Show now" marks.
        held = {"artwork": hold and not hold.radio and hold.art_id, "playlist": hold and hold.playlist_id,
                "app": hold.app if hold and not hold.builtin else None}
        return {"tv": screen.id, "artworks": works, "playlists": listed, "held": held,
                "apps": [{"id": item.id, "name": source_name(item)} for item in available],
                # Layouts with an empty private setting cannot show anything yet: the menu links to their settings.
                "setup": setup_keys(available),
                "next": following}

    def tile(screen_id, available=None):
        """One home-screen tile from stored state only. Never contacts the TV."""
        screen = displays.get(screen_id)
        cfg, state = screen.configs.load(), screen.library.state
        now = datetime.now(ZoneInfo(cfg.timezone))
        available = apps.usable(cfg) if available is None else available
        checked, upload = state("tv_status_at"), state("last_upload") or {}
        sent = upload.get("device") == cfg.tv.identity and (screen.configs.root / "tv-upload.jpg").exists()
        badges = [_("No mats")] if cfg.mats == "never" else []
        # The badges of the layout this TV shows now; layouts that take turns show each badge once.
        for shown in screen.controller.plan(cfg, now, available).apps:
            values = site.display_settings(cfg, screen.library, shown) or {}
            changed = (layout_text(shown.id, item.badge) for item in shown.manifest.display_settings
                       if item.badge and values.get(item.key) != item.default)
            badges += [badge for badge in changed if badge not in badges]
        summary = now_summary(screen, available)
        return {
            "id": screen_id, "name": cfg.tv_name, "status": state("tv_status", {}),
            "checked": ago(checked, now) if checked else "",
            "stale": not rotation.stored_time(checked) or (now - rotation.stored_time(checked)).total_seconds() > 3600,
            "sent": ago(upload["at"], now) if sent else "", "sent_revision": upload.get("image_sha256") if sent else "",
            "wake": clock(wake_time(cfg, now.date())) if wake_time(cfg, now.date()) else "", "badges": badges,
            "hold": summary["hold"], "show": summary["show"], "now": summary,
        }

    def moved(endpoint, code=302):
        """Redirect an older page URL to its /tv/<tv>/... page, keeping the other query values."""
        values = request.args.to_dict(flat=False)
        values.pop("tv", None)
        return redirect(url_for(endpoint, **values), code)

    def included_artworks():
        """How many works of My selection take part in the daily artwork. Every TV draws from them."""
        return sum(bool(item["selected"]) and item["kind"] == "selection" for item in library.all())

    def has_artwork():
        return included_artworks() > 0

    def setup_checklist(available):
        """Home's first-run checklist for the first TV, or None once dismissed or a day after it was done."""
        if library.state(CHECKLIST_DISMISSED):
            return None
        cfg, shared = configs.load(), displays.configs.load()
        week = cfg.app_schedule.week
        # Artwork shows without a choice. The step is done once the TV has a block, or a starter plan was picked
        # (the Artwork-only plan has no blocks).
        chose = bool(library.state(PLAN_CHOSEN)) or any(week.day(day).blocks for day in range(7))
        if library.state(CHECKLIST_SEEDED) is None:
            # The first Home visit after this release: a TV that was paired and scheduled before never sees it.
            library.set_state(CHECKLIST_SEEDED, True)
            # An older save that chose a default layout or a turn-on time counts as set up too.
            if setup_paired(cfg) and (chose or cfg.app_schedule.default is not None or week.has_wake()):
                library.set_state(CHECKLIST_DISMISSED, True)
                return None
        usable = apps.usable(cfg)
        # Only a layout that some TV's schedule uses needs its setup finished.
        waiting = next((item for item in usable if (usage := app_usage(item, usable))
                        and any(row["used"] for row in usage) and app_state(item, usage)["tone"] == "setup"), None)
        tv = cfg.tv_name
        steps = [
            {"label": _("Find %(tv)s on your network", tv=tv), "done": bool(cfg.tv.ip), "href": url_for("tv_setup")},
            {"label": _("Pair %(name)s", name=tv), "done": setup_paired(cfg), "href": url_for("tv_setup")},
            {"label": _("Set your timezone"), "done": shared.timezone != "UTC" or bool(library.state(TIMEZONE_OK)),
             "href": url_for("household", _anchor="timezone"), "timezone": True},
            {"label": _("Add your first artwork"), "done": has_artwork(), "href": url_for("discover")},
        ]
        if usable:
            steps.append({"label": _("Choose when layouts show on %(tv)s", tv=tv), "done": chose, "href": url_for("tv_plans")})
            steps.append({"label": _("Finish setting up %(name)s", name=waiting.name) if waiting
                          else _("Finish layout setup"),
                          "done": waiting is None,
                          "href": url_for("app_page", app_id=waiting.id) if waiting else url_for("apps_index")})
        optional = [{"label": _("Turn %(tv)s on at a set time", tv=tv), "done": week.has_wake(),
                     "href": url_for("tv_schedule", _anchor="wake-form")}]
        done = all(step["done"] for step in steps)
        finished = library.state(CHECKLIST_DONE_AT)
        if finished:
            # Done once: it shows "Setup is done" for a day, and never comes back as "Set up your first TV".
            if not done or datetime.now(UTC) - datetime.fromisoformat(finished) > timedelta(days=1):
                return None
        elif done and not usable:
            return None  # nothing to choose yet: it comes back with the Choose step once a layout is installed
        elif done:
            library.set_state(CHECKLIST_DONE_AT, datetime.now(UTC).isoformat())
        return {"steps": steps, "optional": optional, "done": done,
                "count": sum(step["done"] for step in steps), "next": next((s for s in steps if not s["done"]), None)}

    @app.get("/")
    def dashboard():
        """Home: every TV at a glance. The older TV page URL (/?tv=...) moved to /tv/<tv>."""
        if "tv" in request.args or "view" in request.args:
            return moved("tv_overview")
        available = apps.installed()  # each tile leaves them out for a TV with a custom website folder
        return render_template("home.html", home=True, tiles=[tile(item["id"], available) for item in displays.items()],
                               checklist=None if demo else setup_checklist(available), no_artwork=not has_artwork())

    @app.post("/home/checklist/dismiss")
    def dismiss_checklist():
        library.set_state(CHECKLIST_DISMISSED, True)
        flash(_("The setup list is hidden. TV settings and Household settings have everything it linked to."),
              "success")
        return redirect(url_for("dashboard"))

    @app.post("/home/checklist/timezone")
    def checklist_timezone():
        """The checklist's "Use <browser zone>" and "Keep UTC" buttons. They return to Home."""
        zone = request.form.get("timezone", "").strip()
        if zone == "UTC":
            library.set_state(TIMEZONE_OK, True)
            return redirect(url_for("dashboard"))
        try:
            displays.configs.mutate(lambda raw: raw.update(timezone=timezones.normalize(zone)))
        except (ValidationError, ValueError):
            flash(_("Art Frames does not know that timezone. Choose it in Household settings."), "error")
            return redirect(url_for("household", _anchor="timezone"))
        flash(_("Timezone set to %(zone)s.", zone=timezones.normalize(zone)), "success")
        return redirect(url_for("dashboard"))

    def stamp(value):
        """A stored ISO time as "Nov 1, 7:05 AM" in this TV's timezone."""
        moment = rotation.stored_time(value)
        return day_and_time(moment.astimezone(ZoneInfo(configs.load().timezone))) if moment else ""

    def now_line(cfg, now, available, screen=None):
        """What the TV shows now and what comes next, for the Now, Schedule and Home pages."""
        screen = g.screen if screen is None else screen
        available = apps.sources(cfg, available)  # Artwork too: it can be on screen or held
        plan = screen.controller.plan(cfg, now, available)
        status = screen.controller.rotation_status(now)
        current = apps.find(status.current_app, available) if status.current_app else None
        hold = status.hold
        lists = {item["id"]: item for item in screen.library.playlists()}
        if current and plan.rotate and not hold:  # the plan's Artwork knows its block's source
            current = next((item for item in plan.apps if item.id == current.id), current)
        # During a hold the next change is the hold's end, when the schedule's plan for that time goes on.
        # A hold until resume has no end, so the plan for now stands in for it.
        after = screen.controller.plan(cfg, hold.until.astimezone(now.tzinfo), available) if hold is not None and hold.until else plan
        if hold is not None and hold.until is None:
            following = _("When you go back to automatic")
        elif hold is not None:
            names = names_text(plan_name(item, lists) for item in after.apps) or _("The schedule")
            following = _("%(names)s %(time)s (back to automatic)", names=names, time=at(hold.until, now))
        elif plan.next_change:
            following = _("%(names)s %(time)s", names=names_text(plan_name(item, lists) for item in plan.next_apps),
                          time=at(plan.next_change, now))
        else:
            following = ""
        return plan, status, {
            "text": schedule_text(plan, lists), "rotate": plan.rotate, "apps": plan.apps,
            "showing": plan_name(current, lists) if current and (plan.rotate or status.hold) else "",
            "missing": plan.missing, "fallback": plan.fallback,
            "next": following,
            "after": after,  # the plan when the hold ends
            "swaps": status.swaps,
            "status": status,  # a rotation.RotationStatus, for pages that show holds, pauses and layout health
        }

    def on_tv(screen, cfg, now, available, status):
        """The last picture Art Frames sent to this TV, and whether the TV shows it. Stored state only.

        "state" is "confirmed" (the TV confirmed it), "switched" (a rotation selected another layout's
        stored picture since), "changed" (Check TV found a picture Art Frames did not send) or
        "unconfirmed". "app" names what the TV shows; "sent_app" the layout of the sent picture.
        None when Art Frames has not sent a picture to this TV, or its record is unreadable.
        "title" and "label" name what the TV shows in a page's words (showing), and "since" says from when,
        only for a picture the TV confirmed.
        """
        state, device = screen.library.state, cfg.tv.identity
        upload = state("last_upload") or {}
        sent_at = rotation.stored_time(upload.get("at"))
        if upload.get("device") != device or sent_at is None or not (screen.configs.root / "tv-upload.jpg").exists():
            return None
        shown = state("last_display") or {}
        shown = shown if shown.get("device") == device else {}
        artwork = state("tv_artwork") or {}
        artwork = artwork if artwork.get("device") == device else {}
        made_by = apps.find(upload.get("app"), available)
        current = apps.find(status.current_app, available) if status and status.current_app else None
        name = source_name(made_by) if made_by else ""
        result = {"revision": upload.get("image_sha256", ""), "app": name, "sent_app": name,
                  "sent": ago(sent_at, now), "state": "unconfirmed", "note": _("Not confirmed by the TV yet."),
                  "tv_revision": "", "switched": "", "app_id": "", "app_revision": "", "since": "", "shows": ""}

        def switched():
            note = (_("The TV now shows %(app)s's stored picture.", app=source_name(current)) if current
                    else _("The TV now shows another layout's stored picture."))
            result.update(state="switched", app=source_name(current) if current else "", note=note)
            if current is None:
                return
            # The swap time, from the confirmed selection that _swap records.
            if shown.get("app") == current.id and rotation.stored_time(shown.get("at")):
                result["switched"] = ago(shown["at"], now)
            # Art Frames' copy of that layout's stored image, when it has one that matches.
            copy = app_copy(screen.configs.root, current.id)
            stored = (rotation.Rotation(screen.library, device).images().get(current.id) or {}).get("image_sha256")
            if copy is not None and stored and copy_matches(copy, stored):
                result.update(app_id=current.id, app_revision=stored)
        checked = rotation.stored_time(artwork.get("checked_at"))
        shown_at = rotation.stored_time(shown.get("at"))
        if checked and checked >= sent_at and artwork.get("content_id") != upload.get("content_id"):
            if artwork.get("content_id") in state("owned_images:" + device, []):
                switched()
            else:
                result.update(state="changed", note=_("The TV shows something else. Someone may have used the remote."),
                              tv_revision=artwork.get("image_sha256", ""))
        elif made_by and current and current.id != made_by.id and status.rotate:
            # A rotation swap selects another layout's stored picture; the rotation record says which.
            switched()
        elif shown_at and shown_at >= sent_at:
            if shown.get("image_sha256") == upload.get("image_sha256"):
                result.update(state="confirmed", note=_("Confirmed by the TV."),
                              since=day_and_time(sent_at.astimezone(now.tzinfo), day=sent_at.astimezone(now.tzinfo).date() != now.date()))
            else:
                switched()
        shown_app = current if result["state"] == "switched" else made_by if result["state"] != "changed" else None
        result["shows"] = shown_app.id if shown_app else ""
        result["title"], result["label"] = showing(screen, cfg, now, shown_app, result["app"], status)
        chosen = chosen_piece(screen, cfg, now, shown_app, status)
        if chosen:
            result["title"] = result["label"] = chosen
        result["artwork"] = not chosen and shown_app is not None and shown_app.id == apps.ARTWORK.id
        return result

    def chosen_piece(screen, cfg, now, shown_app, status):
        """The title of the held artwork when the TV's picture is that piece, else None."""
        art_id = status.hold.art_id if status and status.hold else None
        if not art_id or shown_app is None or shown_app.id != apps.ARTWORK.id:
            return None
        if screen.library.state("display_key:" + cfg.tv.identity) != artwork.revision(cfg, screen.library, now, art_id):
            return None
        return screen.library.get(art_id)["title"]

    def showing(screen, cfg, now, shown_app, name, status):
        """What is on the TV, as (name, line): the daily artwork with its piece and next change, or a layout
        with how often it is redrawn. Any other picture keeps `name`.

        The piece is named only when the TV's picture is the artwork of now, never an earlier period's.
        """
        if shown_app is None:
            return name, name
        if shown_app.id != apps.ARTWORK.id:
            minutes_between = cfg.site.refresh_minutes
            return name, _("%(name)s (redrawn %(every)s)", name=name, every=every(minutes_between * 60))
        title = line = pgettext("tab", "Artwork")
        if artwork.todays(cfg, screen.library, now) is None:  # a plain frame: the page's artwork hint says why
            return title, line
        piece = delivered_piece(screen, cfg, now, status)
        if piece:
            line = _("Artwork: %(piece)s", piece=", ".join(filter(None, (piece["title"], piece["artist"]))))
        return title, line + " · " + _("changes at %(time)s", time=clock(site.next_art_change(cfg, now)))

    def delivered_piece(screen, cfg, now, status, source=None):
        """The day's artwork (the block's, with `source`) when the TV's picture is that piece, else None."""
        piece = artwork.todays(cfg, screen.library, now, source=source)
        if piece is None:
            return None
        record = (rotation.Rotation(screen.library, cfg.tv.identity).images().get(apps.ARTWORK.id) or {}
                  if status and status.rotate else {})
        delivered = record.get("key") or screen.library.state("display_key:" + cfg.tv.identity)
        return piece if delivered == artwork.revision(cfg, screen.library, now, source=source) else None

    def work_on_tv(screen):
        """The artwork row whose picture this TV has: the day's, the block's or the held one. None when a layout
        shows, after the remote, or while the TV still has another picture. Stored state only."""
        cfg = screen.configs.load()
        now = datetime.now(ZoneInfo(cfg.timezone))
        available = apps.sources(cfg, apps.usable(cfg))
        plan, status, _line = now_line(cfg, now, available, screen)
        picture = on_tv(screen, cfg, now, available, status)
        hold = status.hold
        if picture and picture["state"] != "changed" and not (plan.apps or plan.custom_site or hold) and "art" in cfg.site.providers:
            # Without an installed layout the starter website draws the day's artwork. Its revision also counts the
            # refresh periods, so it is that of the last delivery.
            shown_at = rotation.stored_time((screen.library.state("last_display") or {}).get("at"))
            if shown_at is None or site.art_period(cfg, shown_at := shown_at.astimezone(now.tzinfo)) != site.art_period(cfg, now):
                return None
            piece = artwork.todays(cfg, screen.library, now)
            key = screen.library.state("display_key:" + cfg.tv.identity)
            return piece if piece and key == site.revision(cfg, screen.library, shown_at) else None
        if not picture or picture["shows"] != apps.ARTWORK.id:
            return None
        shown = (hold.art_id, hold.playlist_id, None) if hold else (None, None, slot_source(plan))
        piece = artwork.piece(cfg, screen.library, now, *shown)
        record = (rotation.Rotation(screen.library, cfg.tv.identity).images().get(apps.ARTWORK.id) or {}
                  if status.rotate and not hold else {})
        delivered = record.get("key") or screen.library.state("display_key:" + cfg.tv.identity)
        return piece if piece and delivered == artwork.revision(cfg, screen.library, now, *shown) else None

    def work_view(piece):
        """The work under the picture of the Now page. "state" says what can be done with it: "discovery" (keep it
        or never show it again), "kept" (just kept from this page: undo) or "selection"."""
        state = piece["kind"]
        if state == "selection" and piece["search_id"] and request.args.get("kept") == piece["id"]:
            state = "kept"
        return {"id": piece["id"], "title": piece["title"], "state": state,
                "by": ", ".join(filter(None, (piece["artist"], str(piece["year"] or "")))),
                "reason": discovery_line(piece, library) if state != "selection" else ""}

    # Why the schedule does not switch layouts now (Rotation.status "paused"), in plain words.
    PAUSED = {
        "standby": lazy_gettext("Paused while the TV is in standby"),
        "screen-off": lazy_gettext("Paused while the screen is off"),
        "blanked": lazy_gettext("Paused while the screen is blank"),
        "watching": lazy_gettext("Paused while someone watches TV"),
        "unknown": lazy_gettext("Paused until the TV answers"),
        "wake": lazy_gettext("Paused during the morning wake"),
        "error": lazy_gettext("Paused after a failed update. See Health."),
    }

    def room_dark(library):
        """Whether sensor control's room dark rule holds the blank (CONTROL "dark")."""
        return bool(library is not None and (library.state(sensor_control.CONTROL) or {}).get("dark"))

    def sensor_blanked(library):
        """Whether the sensor blanked the screen because no one is in the room (sensor_control.AWAY_ACTIONS)."""
        return bool(library is not None and (library.state(sensor_control.CONTROL) or {}).get("blanked"))

    def playlist_now(cfg, library, now, status=None, source=None):
        """The playlist this TV shows now, or Discovery, or None: the playlist held on it, else the one of the schedule's block
        (`source`), else the daily artwork's.

        "last" is the last day of its period, "" outside a period.
        """
        held = status.hold.playlist_id if status and status.hold else None
        day, last = site.art_period(cfg, now), ""
        if source and source not in playlists.RESERVED and not library.has_playlist(source):
            source = None
        if playlists.DISCOVERY in (held, not held and source,
                                   not held and not source and playlists.source_of_day(cfg, library, day)[0]):
            return {"id": playlists.DISCOVERY, "name": _("Discovery"), "last": "",
                    "waiting": artwork.discovery_waits(cfg, library, now, held=bool(held), block=bool(source))}
        if held:
            playlist_id = held
        elif source == playlists.SELECTION:
            return None
        elif source:
            playlist_id, season = source, False
        else:
            playlist_id, season = playlists.of_day(cfg, library, day)
        piece = artwork.todays(cfg, library, now, held, source)
        if playlist_id is None:
            # Switched off since: the work it gave this period stays until the next change.
            turn = library.art_turn(day) if piece else None
            if not turn or not any(item["id"] == turn["source"] and piece["id"] in item["works"]
                                   for item in library.playlists()):
                return None
            playlist_id, season = turn["source"], False
        item = library.get_playlist(playlist_id)
        if not held and season:
            end = playlists.season_end(item, date.fromisoformat(day[:10]))
            last = month_day((end.month, end.day))
        return {"id": playlist_id, "name": item["name"], "last": last, "waiting": piece is None or piece["id"] not in item["works"]}

    def standing_in(screen, cfg, now):
        """What shows while a held playlist has nothing ready."""
        piece = artwork.todays(cfg, screen.library, now) or {}
        return _("My selection") if piece.get("kind") == "selection" else pgettext("tab", "Artwork")

    def following_names(screen, cfg, moment, plan):
        """What the schedule shows at `moment` by name: the layouts, and for Artwork the sources it takes."""
        if not plan.apps and (plan.custom_site or "art" not in cfg.site.providers):
            return _("Custom page") if plan.custom_site else _("Starter page")
        lists = {item["id"]: item for item in screen.library.playlists()}
        names = []
        for item in plan.apps or [apps.ARTWORK]:
            if not item.builtin:
                names.append(source_name(item))
                continue
            if item.source in playlists.RESERVED or item.source in lists:
                chosen = [item.source]
            elif cfg.art.enabled:
                chosen, _season = playlists.sources(cfg, screen.library, site.art_period(cfg, moment))
            else:
                names.append(_("Continuous artwork"))
                continue
            names += [lists[one]["name"] if one in lists and lists[one]["works"]
                      else _("Discovery") if one == playlists.DISCOVERY else _("My selection")
                      for one in chosen or [playlists.SELECTION]]
        return names_text(dict.fromkeys(names))

    def hold_sentence(screen, cfg, now, status, line, hold):
        """The Schedule's banner: what a choice by hand shows, until when, and what follows it."""
        held = status.hold
        what = (named({"id": held.playlist_id, "name": hold["app"]}) if held.playlist_id
                else _("« %(title)s »", title=hold["app"]) if held.art_id and not held.radio else hold["app"])
        moment = held.until.astimezone(now.tzinfo) if held.until else now
        until = hold["until"] if held.until else _("until you go back to automatic")
        if held.radio:
            return _("Radio playing: %(what)s, %(until)s, then %(next)s.", what=what, until=until,
                     next=following_names(screen, cfg, moment, line["after"]))
        return _("On screen: %(what)s, %(until)s, then %(next)s.", what=what, until=until,
                 next=following_names(screen, cfg, moment, line["after"]))

    def playing_view(screen, cfg, now, plan, status, line, hold, playlist, on_screen, available):
        """The Now page's banner, part by part: the mode, what plays and why, and the cells of what changes next.
        Stored state only. A part with nothing to say is left out; the work's title is under the picture.

        "what" and each cell's "value" say the thing, "why" and "label" say what it is.
        """
        # Without a confirmed or sent picture, or after the remote, the page says what is planned, not what shows.
        sure = demo or on_screen is not None and on_screen["state"] != "changed"
        playlist_waits = bool(playlist and playlist["waiting"])

        def discovery(item):
            """What the banner adds while Discovery plays: whether it does, and discovery_note()."""
            plays = bool(item and item["id"] == playlists.DISCOVERY)
            return {"discovery": plays, "note": discovery_note(screen, cfg, item["waiting"]) if plays else "",
                    "playlist": bool(item) and not plays}

        def cell(icon, value, label=""):
            return {"icon": icon, "value": value, "label": label}

        def hold_cells(held, endless):
            """Until when the choice stays, and what follows it."""
            cells = [cell("hourglass", hold["time"], _("Until")) if held.until
                     else cell("hourglass", _("No end time"), endless)]
            if held.until or held.radio:
                moment = held.until.astimezone(now.tzinfo) if held.until else now
                cells.append(cell("sync", following_names(screen, cfg, moment, line["after"]), _("Then")))
            return cells

        if hold and status.hold.radio:
            return {"manual": True, "mode": _("More like this"), "mode_icon": "sensor",
                    "what": status.hold.radio["start"]["title"], "what_icon": "collection",
                    "why": [_("Starting point")], "cells": hold_cells(status.hold, _("Until you stop it")),
                    "radio": radio_view(screen, status.hold.radio), "switch": None, "waiting": "", **discovery(None)}
        if hold:
            held = status.hold
            waiting = playlist["name"] if playlist_waits and held.playlist_id else ""
            icon, why = "collection", []
            if waiting:
                what = standing_in(screen, cfg, now)
            elif held.playlist_id:
                what = hold["app"]
                why = [_("New works, close to those you keep") if held.playlist_id == playlists.DISCOVERY
                       else _("Playlist")]
            else:
                what = _("One artwork") if held.art_id else hold["app"]
                icon = "collection" if held.art_id else "app"
                why = [_("It stays on screen")]
            return {"manual": True, "mode": pgettext("origin", "Chosen by hand"), "mode_icon": "hand",
                    "what": what, "what_icon": icon, "why": why, "cells": hold_cells(held, _("Until you resume")),
                    "switch": None, "waiting": waiting, **discovery(playlist if held.playlist_id else None)}
        # Without an installed layout the starter website shows: the day's artwork when it asks for it.
        starter = not plan.apps and not plan.custom_site
        current = next((item for item in plan.apps if item.id == status.current_app), None) if plan.rotate else None
        shown = current or (None if plan.rotate else plan.app)
        art = (starter and "art" in cfg.site.providers) or shown is not None and shown.id == apps.ARTWORK.id
        slot = shown.source if art and shown else None
        playlist = playlist if art or plan.custom_site else None
        following, redrawn = None, ""
        if art:
            what = pgettext("tab", "Artwork")
            if (cfg.art.enabled or slot) and artwork.todays(cfg, screen.library, now, source=slot):
                following = site.next_art_start(cfg, now).replace(tzinfo=now.tzinfo)  # the TV's clock
        elif not plan.apps:
            what = _("Custom page") if plan.custom_site else _("Starter page")
            redrawn = _("redrawn %(every)s", every=every(cfg.site.refresh_minutes * 60))
        else:
            what = source_name(shown) if shown else line["text"]  # which layouts take turns, and how often
            if not plan.rotate:
                redrawn = _("redrawn %(every)s", every=every(cfg.site.refresh_minutes * 60))
        own = bool(art and not slot and playlists.exception(cfg, screen.library))
        waiting = playlist["name"] if playlist and playlist["waiting"] else ""
        kind = last = ""
        if playlist and not waiting:
            what = playlist["name"]
            kind = _("Playlist") if playlist["id"] != playlists.DISCOVERY else ""
            last = _("Alone until %(date)s", date=playlist["last"]) if playlist["last"] else ""
        elif art and (artwork.todays(cfg, screen.library, now, source=slot) or {}).get("kind") == "selection":
            what = _("My selection")
        # In the free hours, the Schedule page's name for what rotates.
        continuous = bool(art and not slot and (starter or plan.key == "default"))
        scheduled = bool(plan.apps and plan.key != "default")
        why = (_("Planned, not on screen yet") if not sure else "", _("At set times") if scheduled else "", kind,
               _("Continuous artwork") if continuous else "", last, redrawn)
        cells = []
        # A slot that starts first takes the artwork off the TV before it changes.
        if following and (plan.next_change is None or following <= plan.next_change):
            cells.append(cell("clock", when(following, now), _("Next artwork")))
        if plan.next_change:
            upcoming = screen.controller.plan(cfg, plan.next_change, available)
            names = following_names(screen, cfg, plan.next_change, upcoming)
            icon = "app" if any(not item.builtin for item in upcoming.apps) else "collection"
            time = when(plan.next_change, now)
            if scheduled:  # the block ends then
                cells += [cell("hourglass", time, _("Until")), cell(icon, names, _("Then"))]
            else:
                cells.append(cell(icon, time, names))
        return {"manual": False, "mode": pgettext("origin", "Automatic"), "mode_icon": "sync",
                "what": what, "what_icon": "collection" if art else "app", "why": list(filter(None, why)),
                "cells": cells, "waiting": waiting, **discovery(playlist), "own": own}

    def radio_view(screen, item):
        """The playlist that a radio became, for the Now page: {"playlist": its name or "", "more": whether works kept
        since are not in it yet}."""
        made = next((one for one in screen.library.playlists() if one["id"] == item["playlist"]), None)
        kept = [art["id"] for art in radio.works(screen.library, item["shown"]) if art["kind"] == "selection" and art["selected"]]
        return {"playlist": made["name"] if made else "", "more": bool(made) and not set(kept) <= set(made["works"])}

    def radio_over_line(screen, cfg, now):
        """That a radio ended before its time, and why, or ""."""
        over = rotation.Rotation(screen.library, cfg.tv.identity).radio_over(now)
        return _("%(name)s has stopped: nothing else is close to it. Back to automatic.", name=radio.name(over)) if over else ""

    def now_summary(screen, available=None):
        """What one TV shows, why, until when, what comes next, and whether it is healthy.

        The Now page and the Home tiles both use it. Stored state only: it never contacts the TV.
        """
        cfg = screen.configs.load()
        now = datetime.now(ZoneInfo(cfg.timezone))
        available = apps.usable(cfg) if available is None else available
        shown = apps.sources(cfg, available)  # the installed layouts and Artwork
        plan, status, line = now_line(cfg, now, shown, screen)
        switch = None
        if plan.rotate and not status.hold:
            if status.paused and status.paused != "hold":
                text = str(PAUSED.get(status.paused, ""))
                if status.paused == "blanked" and sensor_blanked(screen.library):
                    text = _("Paused: screen blank, room empty")
                switch = {"paused": text}
            elif status.next_switch and (plan.next_change is None or status.next_switch < plan.next_change):
                ids = [item.id for item in plan.apps]
                following = plan.apps[(ids.index(status.current_app) + 1) % len(ids)] if status.current_app in ids else plan.apps[0]
                switch = {"app": source_name(following), "at": status.next_switch.isoformat(), "time": when(status.next_switch, now)}
                if status.next_switch <= now:
                    # The swap is due or overdue: no timer, since each load would count down to a new "now".
                    switch = {"app": source_name(following), "soon": True}
        checks = checks_of(screen, cfg, now, available)
        headline, problems = health_headline(checks)
        # Artwork on screen as a plain frame: say why, so "Artwork" never reads as the day's piece.
        source = None if status.hold else slot_source(plan)
        shows_artwork = any(item.builtin for item in plan.apps)
        note = artwork_note(cfg, screen.library, now, source) if shows_artwork else ""
        checked = screen.library.state("tv_status_at")
        # A chosen artwork is held also on a TV without installed layouts.
        hold = hold_view(cfg, status, now, shown) if shown or status.hold and status.hold.builtin else None
        # A chosen piece held on the TV is not the playlist's turn.
        playlist = (playlist_now(cfg, screen.library, now, status, source)
                    if (status.hold and status.hold.playlist_id) or source or cfg.art.enabled
                    and (shows_artwork or "art" in cfg.site.providers)
                    and not (status.hold and status.hold.art_id) else None)
        on_screen = on_tv(screen, cfg, now, shown, status)
        playing = playing_view(screen, cfg, now, plan, status, line, hold, playlist, on_screen,
                               apps.sources(cfg, available))
        if not hold:
            playing["switch"] = switch
            if not playing["cells"] and not switch:
                playing["cells"] = [{"icon": "clock", "value": _("No change planned"), "label": ""}]
        return {
            "checked": ago(checked, now) if checked else "",
            "plan": plan, "status": status, "line": line, "switch": switch, "playing": playing,
            "on_tv": on_screen, "hold": hold, "radio_over": radio_over_line(screen, cfg, now) if not hold else "",
            "show": show_menu(screen, cfg, now, shown),
            "playlist_id": playlist["id"] if playlist and playing and (playing["playlist"] or playing["discovery"])
            and not playlist["waiting"] else None,
            "headline": headline, "problems": problems,
            "wake": wake_words(cfg.app_schedule.week, " · "),
            "artwork": note, "artwork_hint": str(ARTWORK_HINTS.get(note, "")),
        }

    @app.get("/tv/<tv>")
    def tv_overview(tv):
        """What the TV shows now, why, and what comes next. Never contacts the TV.

        ?preview=1 opens the Preview first dialog (the menu item's link without JavaScript).
        ?pick= names the Show now tab and ?q= filters its works, so both work without JavaScript.
        """
        cfg = configs.load()
        available = apps.usable(cfg)
        summary = now_summary(g.screen, available)
        preview = configs.root / "screen-preview.jpg"
        revision = hashlib.sha256(preview.read_bytes()).hexdigest() if preview.exists() else ""
        preview_app = apps.find(g.screen.controller.preview_app(revision), apps.sources(cfg, available)) if revision else None
        setup = setup_keys(available)
        # The dialog never picks a layout that needs setup for you.
        choice = next((item for item in (preview_app, summary["plan"].app) if item and item.id not in setup), None)
        artwork = library.state("tv_artwork", {})
        if artwork.get("device") != cfg.tv.identity:
            artwork = {}
        pick = request.args.get("pick")
        query = request.args.get("q", "")
        works = summary["show"]["artworks"] if summary["show"] else []
        return render_template(
            "screen.html", pick=pick if pick in ("playlist", "screen") else "artwork", query=query,
            matches={art["id"] for art in works if folded(query.strip()) in folded(f"{art['title']} {art['artist']}")},
            now=summary, work=work_view(piece) if (piece := work_on_tv(g.screen)) else None,
            schedule=summary["line"], apps_supported=apps.supported(),
            status=library.state("tv_status", {}),
            preview_revision=revision, preview_name=preview_app.name if preview_app else "",
            preview_choice=choice.id if choice else "", setup_apps=setup,
            preview_open=request.args.get("preview") == "1", preview_apps=apps.sources(cfg, available),
            artwork=artwork, checked=stamp(artwork["checked_at"]) if artwork else "",
            room=room_view(g.screen, cfg),
            screen_status=now_status(g.screen, cfg, library.state("tv_status", {}), demo),
        )

    def checks_of(screen, cfg=None, now=None, available=None):
        """health_checks() of one TV, with this app's scheduler and demo state."""
        cfg = screen.configs.load() if cfg is None else cfg
        now = datetime.now(ZoneInfo(cfg.timezone)) if now is None else now
        available = apps.usable(cfg) if available is None else available
        hub = app.extensions["sensors"]
        control = screen.library.state(sensor_control.CONTROL) or {}
        wake = sensor_control.wake_check(screen.library, cfg, now.timestamp())
        rows = [sensor_health(hub.link(screen.id), cfg.sensor, now.timestamp()),
                sensor_wake_row(wake, cfg, control) if wake else None]
        if hub.alive is False:
            rows.append(sensor_control.hub_check(hub, any_sensor_enabled()))
        return health_checks(screen, cfg, now, available, alive=scheduler_alive(displays), demo=demo, settings_root=root,
                             sensor_rows=[row for row in rows if row])

    def any_sensor_enabled():
        """Whether any TV lets its sensor control it."""
        for item in displays.items():
            try:
                if displays.get(item["id"]).configs.load().sensor.enabled:
                    return True
            except ValueError:
                continue
        return False

    @app.get("/tv/<tv>/health")
    def tv_health(tv):
        """Is this TV OK, and what to fix: checks, suggested fixes, recent problems, then charts. Never contacts the TV."""
        cfg = configs.load()
        checks = checks_of(g.screen, cfg)
        headline, problems = health_headline(checks)
        return render_template(
            "health.html", checks=checks, headline=headline, problem_count=problems,
            fixes=analytics.findings(configs.root, cfg.timezone, display=analytics_web.display_record(library, cfg)),
            fixes_link=url_for("tv_picture"),
            **analytics_web.chart_context(g.screen, cfg, request.args.get("days", 7)),
        )

    @app.get("/tv/<tv>/display")
    def tv_display(tv):
        """The older Display page URL; the page is now Display settings. The browser keeps the #anchor."""
        return moved("tv_picture", 301)

    def picture_page(edit=None, code=200):
        """Mats, Art Mode brightness, light sensor and options, and the screen tests, from the last stored reading."""
        display = analytics_web.display_record(library, configs.load())
        standby_test = library.state("standby_test", {})
        if standby_test.get("device") != configs.load().tv.identity:
            standby_test = {}
        controller = g.screen.controller  # stored state only: it never contacts the TV
        blank = controller.blank_record()
        blank_at = rotation.stored_time(blank.get("at")) if blank else None
        return render_template(
            "display.html",
            status=library.state("tv_status", {}),
            display=display, display_checked=stamp(display["checked_at"]) if display else "",
            standby_test=standby_test,
            standby_checked=stamp(standby_test["checked_at"]) if standby_test.get("checked_at") else "",
            blanked=blank is not None,
            blanked_since=blank_at.astimezone(ZoneInfo(configs.load().timezone)).strftime("%H:%M") if blank_at else "",
            brightness_range=brightness_range(display),
            sleep_choices=MOTION_TIMER_CHOICES, color_range=color_temperature_range(display),
            sensitivity_range=range(MOTION_SENSITIVITY_RANGE[0], MOTION_SENSITIVITY_RANGE[1] + 1),
            errors={edit["card"]: edit["error"]} if edit else {},
            mats=edit["values"]["mats"] if edit else configs.load().mats,
            **look_context(display, configs.load()),
        ), code

    def look_context(display, cfg):
        """The Look card, and what the sensor sets while sensor control is on. Stored state only."""
        sensor_on = cfg.sensor.enabled
        match = picture_looks.current(display, cfg.mats, sensor_on)
        looks = [{"key": look.key, "name": str(look.name), "line": str(picture_looks.line(look, sensor_on)),
                  "checked": match is look,
                  "usable": picture_looks.usable(look, sensor_on)} for look in picture_looks.LOOKS]
        lux = None
        if sensor_on:
            link = app.extensions["sensors"].link(g.screen.id)
            lux, _reading = sensor_control.light_now(link, cfg.sensor, datetime.now().timestamp())
        return {"looks": looks, "look_match": match, "sensor_on": sensor_on, "sensor_lux": lux,
                "sensor_hours_end": cfg.sensor.hours_end}

    @app.get("/tv/<tv>/picture")
    def tv_picture(tv):
        return picture_page()

    @app.post("/tv/<tv>/picture/mats")
    def save_mats(tv):
        """Mats on this TV: each artwork's own mat, or none. Saves only this setting."""
        values = {"mats": request.form.get("mats", "")}

        def change(raw):
            if values["mats"] not in {"show", "never"}:
                raise CardError(_("Choose one of the listed options."))
            raw["mats"] = values["mats"]
        return save_card(configs.mutate, picture_page, "mats", values, change, endpoint="tv_picture")

    @app.post("/tv/<tv>/picture/look")
    def apply_look(tv):
        """Apply a look in one job: the TV light sensor, brightness and color temperature through the
        Controller (each step checks power and Art Mode, and never wakes the TV), then the mats.

        With sensor control on, only color temperature and mats change. The job reads the settings again
        when it runs, so a look queued before sensor control turned on cannot set the brightness or turn the
        TV light sensor back on. If the first step finds the TV off or not in Art Mode, nothing changes, the
        mats included. If a later step fails, the note says what changed.
        """
        look = picture_looks.BY_KEY.get(request.form.get("look", ""))
        cfg = configs.load()
        if look is None or not picture_looks.usable(look, cfg.sensor.enabled):
            return display_note(_("Not done: choose one of the looks."), "info", "look")
        screen_configs, screen_library = g.screen.configs, g.screen.library

        def stopped(error):
            """Why a later step stopped, in art_mode_note's words."""
            if isinstance(error, Busy):
                return lazy_gettext("another TV update is running.")
            if isinstance(error, DisplayError):
                if error.code == "out-of-range":
                    return lazy_gettext("it takes a whole number from %(low)s to %(high)s.",
                                        low=error.low, high=error.high)
                return REFUSALS.get(error.code, lazy_gettext("it did not answer."))
            app.logger.warning("Apply look failed: %s", failure(error))
            return lazy_gettext("it did not answer.")

        def read_back(done):
            return joined(*[picture_looks.shown(field, result.reported) for field, result in done], sep=", ")

        def run(ctl):
            fresh = screen_configs.load()
            if not picture_looks.usable(look, fresh.sensor.enabled):
                return lazy_gettext("Not done: sensor control is on now, so %(look)s does not apply. "
                                    "Nothing changed.", look=look.name), "info", SKIPPED
            steps = picture_looks.steps(look, analytics_web.display_record(screen_library, fresh),
                                        fresh.sensor.enabled)
            done = []
            try:
                for field, value in steps:
                    if field == "light_sensor":
                        result = ctl.set_light_sensor(value)
                    elif field == "brightness":
                        result = ctl.set_brightness(value)
                        reported = sensor_control.as_level(result.reported)
                        sensor_control.accept_level(screen_library, value if reported is None else reported)
                    else:
                        result = ctl.set_option(field, value)
                    done.append((field, result))
            except Exception as error:
                if not done:
                    if isinstance(error, DisplayError) and error.code in {"not-art-mode", "asleep", "watching",
                                                                         "unknown"}:
                        return (lazy_gettext("Turn the TV on in Art Mode, then apply again. Nothing changed."),
                                "info", SKIPPED)
                    raise  # art_mode_note says why: nothing changed yet
                return lazy_gettext("Partly applied %(look)s. Read back from the TV: %(said)s. Then the TV stopped: "
                                    "%(reason)s The mats did not change.", look=look.name, said=read_back(done),
                                    reason=stopped(error)), "info"
            if look.mats is not None:
                screen_configs.mutate(lambda raw: raw.update(mats=look.mats))
            if not done:
                return lazy_gettext("Applied %(look)s. Mats saved.", look=look.name), "success"
            if all(result.reported == result.requested for _field, result in done):
                return lazy_gettext("Applied %(look)s. Read back from the TV: %(said)s.", look=look.name,
                                    said=read_back(done)), "success"
            return lazy_gettext("Applied %(look)s, but the TV reports other values: %(said)s.", look=look.name,
                                said=read_back(done)), "info"
        return art_job(lazy_gettext("Apply %(look)s", look=look.name), ("look", look.key), run,
                       lambda result: result, "look")

    @app.post("/screen/check-tv")
    def check_tv():
        check = g.screen.controller.check_artwork

        def run():
            try:
                result = check()
            except Exception as error:
                app.logger.warning("TV artwork check failed: %s", failure(error))
                result = "check-failed"
            return check_note(result)
        endpoint, values = back_page()
        return queue(lazy_gettext("Check TV artwork"), ("check-tv",), run, endpoint, values=values, step_text="Reading the TV artwork")

    def check_note(result):
        messages = {
            "checked": lazy_gettext("TV artwork checked."),
            "check-failed": lazy_gettext("The TV could not provide its artwork. Art Frames keeps the last "
                                         "successful check."),
            "unpaired": lazy_gettext("Pair this TV in TV settings first."),
            "unknown": lazy_gettext("The TV could not be reached. Art Frames keeps the last successful check."),
            "asleep": lazy_gettext("The TV is asleep. Art Frames keeps the last successful check."),
            "watching": lazy_gettext("A TV programme is playing. Switch to Art Mode to check its artwork."),
            "busy": lazy_gettext("Another TV update is running. Try checking again when it finishes."),
        }
        return (messages.get(result, lazy_gettext("The TV artwork could not be checked.")),
                "success" if result == "checked" else "info", SKIPPED if result in NOTHING_DONE else {})

    def display_note(text, category, place="display"):
        """Results show inside their panel, next to the controls (see display.html and _art_mode_options.html)."""
        flash(str(text), f"{place}:{category}")
        return redirect(url_for("tv_picture", _anchor=PANELS[place]))

    def art_job(label, key, action, describe, place="display"):
        """Queue an Art Mode action; its result shows in the panel of that place. Never wakes the TV."""
        ctl, name = g.screen.controller, request.endpoint
        return queue(label, key, lambda: art_mode_note(lambda: action(ctl), describe, name), "tv_picture",
                     place=place, anchor=PANELS[place])

    def art_mode_note(fn, describe, name):
        """Run an Art Mode action and return what the TV says.

        A refusal (the TV is not in Art Mode, not paired, a value out of range) is "Not done"
        and neutral. Only a real failure, such as no answer, is an error.
        """
        try:
            return describe(fn())
        except Busy:
            return (lazy_gettext("Not done: another TV update is running. Try again when it finishes."),
                    "info", SKIPPED)
        except DisplayError as error:
            if error.code in FAILURES:
                return FAILURES[error.code], "error"
            if error.code == "out-of-range":
                return lazy_gettext("Not done: choose a whole number from %(low)s to %(high)s.", low=error.low,
                                    high=error.high), "info", SKIPPED
            if error.code in REFUSALS:
                return lazy_gettext("Not done: %(reason)s", reason=REFUSALS[error.code]), "info", SKIPPED
            return NO_ANSWER, "error"
        except Exception as error:
            app.logger.warning("%s failed: %s", name, failure(error))
            return NO_ANSWER, "error"

    def readback(name, shown=str):
        """Describe a Readback: fixed text plus the requested and reported value.

        "Done" only when the TV reports the requested value, even if its reply to the request was lost.
        """
        def describe(result):
            requested, reported = result.requested, result.reported
            if reported is None or reported == "unknown":
                return (lazy_gettext("Not done: the TV did not report its %(setting)s setting afterward.",
                                     setting=name), "info", SKIPPED)
            value = shown(reported)
            if reported == requested:
                if not result.acknowledged:
                    return lazy_gettext("Done. The TV did not reply, but it now reports %(value)s.",
                                        value=value), "success"
                return lazy_gettext("Done. %(setting)s is now %(value)s.",
                                    setting=LazyString(lambda: first_upper(str(name))), value=value), "success"
            if not result.acknowledged:
                return lazy_gettext("Not done: the TV did not confirm the request. It reports %(value)s.",
                                    value=value), "info", SKIPPED
            return lazy_gettext("Not done: the TV accepted the request but still reports %(value)s.",
                                value=value), "info", SKIPPED
        return describe

    def minutes_text(value):
        """ "15 minutes", for a number of minutes as text."""
        return LazyString(lambda: ngettext("%(num)s minute", "%(num)s minutes", int(value)))

    def sleep_word(value):
        return lazy_pgettext("switch", "Off") if value == "off" else minutes_text(value)

    def on_off(value):
        return {"on": lazy_pgettext("switch", "On"), "off": lazy_pgettext("switch", "Off")}.get(
            value, str(value).capitalize())

    @app.post("/screen/display/refresh")
    def refresh_display():
        """Read the Art Mode settings. Both panels use this; "place" picks where the result shows."""
        place = request.form.get("place", "display")
        place = place if place in PANELS else "display"
        return art_job(lazy_gettext("Read Art Mode settings"), ("display-settings",), lambda ctl: ctl.display_settings(),
                       lambda _result: (lazy_gettext("Done. The TV reported its Art Mode settings."), "success"), place)

    @app.post("/screen/display/brightness")
    def set_brightness():
        raw = request.form.get("brightness", "").strip()
        if not re.fullmatch(r"-?[0-9]{1,4}", raw):
            return display_note(_("Not done: enter brightness as a whole number."), "info")
        value = int(raw)
        screen_library = g.screen.library

        def run(ctl):
            result = ctl.set_brightness(value)
            # Sensor control takes this level as its own, so a brightness set here starts no pause.
            reported = sensor_control.as_level(result.reported)
            sensor_control.accept_level(screen_library, value if reported is None else reported)
            return result
        return art_job(lazy_gettext("Set brightness to %(value)s", value=value), ("brightness", value), run,
                       readback(lazy_gettext("brightness")))

    @app.post("/screen/display/light-sensor")
    def set_light_sensor():
        choice = request.form.get("sensor", "")
        if choice not in {"on", "off"}:
            return display_note(_("Not done: choose On or Off."), "info", "options")
        label = lazy_gettext("Turn the light sensor on") if choice == "on" else lazy_gettext("Turn the light sensor off")
        return art_job(label, ("light-sensor", choice), lambda ctl: ctl.set_light_sensor(choice == "on"),
                       readback(lazy_gettext("light sensor"), on_off), "options")

    # Art Mode options (_art_mode_options.html). Each change is a queued job that runs only in
    # Art Mode, reads the setting back and reports "Done" or "Not done: <reason>".

    @app.post("/screen/display/sleep-after")
    def set_sleep_after():
        choice = request.form.get("motion_timer", "")
        if choice not in MOTION_TIMER_CHOICES:
            return display_note(_("Not done: choose one of the listed times."), "info", "options")
        label = lazy_gettext("Turn Sleep After off") if choice == "off" else LazyString(
            lambda: ngettext("Set Sleep After to %(num)s minute", "Set Sleep After to %(num)s minutes", int(choice)))
        return art_job(label, ("motion-timer", choice), lambda ctl: ctl.set_option("motion_timer", choice),
                       readback(lazy_gettext("Sleep After"), sleep_word), "options")

    def whole(name):
        raw = request.form.get(name, "").strip()
        return int(raw) if re.fullmatch(r"-?[0-9]{1,2}", raw) else None

    @app.post("/screen/display/motion-sensitivity")
    def set_motion_sensitivity():
        value = whole("motion_sensitivity")
        if value is None:
            return display_note(_("Not done: enter motion sensitivity as a whole number."), "info", "options")
        return art_job(lazy_gettext("Set motion sensitivity to %(value)s", value=value), ("motion-sensitivity", value),
                       lambda ctl: ctl.set_option("motion_sensitivity", value),
                       readback(lazy_gettext("motion sensitivity")), "options")

    @app.post("/screen/display/color-temperature")
    def set_color_temperature():
        value = whole("color_temperature")
        if value is None:
            return display_note(_("Not done: enter color temperature as a whole number."), "info", "options")
        return art_job(lazy_gettext("Set color temperature to %(value)s", value=value), ("color-temperature", value),
                       lambda ctl: ctl.set_option("color_temperature", value),
                       readback(lazy_gettext("color temperature")), "options")

    def word(value):
        """Fixed display words for the probe's known values."""
        return {"on": lazy_pgettext("switch", "On"), "off": lazy_pgettext("switch", "Off"),
                "standby": lazy_gettext("Standby")}.get(value, lazy_gettext("Not reported"))

    def screen_off_message(probe):
        if not probe["answers"]:
            return lazy_gettext("Power-off key sent. The TV no longer answers on the network."), "success"
        return (lazy_gettext("Power-off key sent. The TV still answers. Power: %(power)s. Art Mode: %(art_mode)s.",
                             power=word(probe["power"]), art_mode=word(probe["art_mode"])), "success")

    def screen_check_message(probe):
        if not probe["answers"]:
            text = lazy_gettext("The TV does not answer on the network.")
        else:
            text = lazy_gettext("The TV answers on the network. Power: %(power)s. Art Mode: %(art_mode)s.",
                                power=word(probe["power"]), art_mode=word(probe["art_mode"]))
        if (since := probe.get("since_off")) is not None:
            text = joined(text, LazyString(lambda: ngettext("%(num)s second since the power-off key.",
                                                           "%(num)s seconds since the power-off key.", since)))
        return text, "info"

    def screen_on_message(result):
        method = (lazy_pgettext("screen on method", "power key") if result.method == "power key"
                  else lazy_pgettext("screen on method", "wake signal"))
        seconds = result.seconds
        if result.result == "confirmed":
            return LazyString(lambda: ngettext("The TV came back in %(num)s second using the %(method)s.",
                                               "The TV came back in %(num)s seconds using the %(method)s.",
                                               seconds, method=method)), "success"
        if result.result == "tv-mode":
            return LazyString(lambda: ngettext(
                "The TV came on in TV mode, not Art Mode, after %(num)s second using the %(method)s.",
                "The TV came on in TV mode, not Art Mode, after %(num)s seconds using the %(method)s.",
                seconds, method=method)), "info"
        if result.result == "watching":
            return lazy_gettext("A TV programme is playing, so the wake signal was not sent."), "info", SKIPPED
        return LazyString(lambda: ngettext("Art Mode was not confirmed after %(num)s second using the %(method)s.",
                                           "Art Mode was not confirmed after %(num)s seconds using the %(method)s.",
                                           seconds, method=method)), "info"

    def standby_load_message(result):
        """Plain sentences for the standby test: the art channel, the upload, the selection and the power state."""
        seconds = round(result["seconds"])
        text = [LazyString(lambda: ngettext("Test done in %(num)s second.", "Test done in %(num)s seconds.", seconds))]
        if not result["answered"]:
            text.append(lazy_gettext("The art channel did not answer, so nothing was uploaded."))
        elif not result["uploaded"]:
            text.append(lazy_gettext("The art channel answered, but the upload failed."))
        else:
            text.append(lazy_gettext("The art channel answered and the upload worked."))
            text.append({
                "sent": lazy_gettext("The TV accepted the image as the next one to show."),
                "no-reply": lazy_gettext("The TV did not confirm that it selected the image."),
                "skipped": lazy_gettext("The TV left standby during the upload, so the image was not selected."),
            }.get(result["selected"], ""))
        if result["stayed"] is True:
            text.append(lazy_gettext("The TV stayed in standby."))
        elif result["stayed"] is False:
            text.append(lazy_gettext("The TV did not stay in standby. Power: %(power)s.",
                                     power=word(result["power_after"])))
        else:
            text.append(lazy_gettext("The TV did not report its power afterward."))
        worked = result["answered"] and result["uploaded"] and result["selected"] == "sent" and result["stayed"] is True
        return joined(*text), "success" if worked else "info"

    @app.post("/screen/display/screen-off")
    def screen_off():
        return art_job(lazy_gettext("Try the power-off key"), ("screen-off",), lambda ctl: ctl.screen_off(), screen_off_message, "power")

    @app.post("/screen/display/check-screen")
    def check_screen():
        return art_job(lazy_gettext("Read TV power"), ("check-screen",), lambda ctl: ctl.check_screen(), screen_check_message, "power")

    @app.post("/screen/display/screen-on")
    def screen_on():
        return art_job(lazy_gettext("Turn screen on"), ("screen-on",), lambda ctl: ctl.screen_on(), screen_on_message, "power")

    def blank_message(result):
        saved = (result.get("saved") or {}).get("brightness")
        readback = result["readback"]
        if not result["shown"]:
            return lazy_gettext("The TV did not confirm the black image, so the brightness was not changed. "
                                "Saved image and brightness %(saved)s. Use Undo blank to show them again.",
                                saved=saved), "info"
        if readback.reported != readback.requested:
            return lazy_gettext("Black image shown, but the TV reports brightness %(reported)s, not %(requested)s. "
                                "Saved image and brightness %(saved)s.", reported=word_or_number(readback.reported),
                                requested=readback.requested, saved=saved), "info"
        return lazy_gettext("Screen blanked: black image at brightness %(reported)s. "
                            "Saved image and brightness %(saved)s.", reported=readback.reported,
                            saved=saved), "success"

    def undo_blank_message(result):
        readback, brightness = result["readback"], result["brightness"]
        if readback.reported != readback.requested:
            text = [lazy_gettext("Blank undone, but the TV reports brightness %(reported)s, not %(brightness)s.",
                                 reported=word_or_number(readback.reported), brightness=brightness)]
            category = "info"
        elif result["restored"]:
            text = [lazy_gettext("Blank undone: image and brightness %(brightness)s restored.", brightness=brightness)]
            category = "success"
        else:
            text = [lazy_gettext("Blank undone: brightness %(brightness)s restored.", brightness=brightness)]
            category = "success"
        if result["restored"] is False:
            text.append(lazy_gettext("The TV did not show the saved image. The next update sends the current image."))
        elif result["restored"] is None:
            text.append(lazy_gettext("No image was saved. The next update sends the current image."))
        if result.get("dark"):
            text.append(lazy_gettext("The room is dark, so sensor control blanks the screen again."))
        return joined(*text), category

    def word_or_number(value):
        return value if isinstance(value, int) else lazy_gettext("nothing")

    @app.post("/screen/display/blank")
    def soft_blank():
        return art_job(lazy_gettext("Blank the screen"), ("blank",), accepted(lambda ctl: ctl.soft_blank()), blank_message, "blank")

    @app.post("/screen/display/undo-blank")
    def undo_blank():
        def undo(ctl):
            result = ctl.undo_blank()
            if result.get("owner") == "sensor":
                # The sensor's blank: sensor control no longer holds it, and the empty-room count starts
                # again, so the dim and the blank follow their usual times.
                state = sensor_control.merge(ctl.library, sensor_control.CONTROL, blanked=False, empty_again=True)
                result = {**result, "dark": bool(state.get("dark"))}
            return result
        return art_job(lazy_gettext("Undo blank"), ("undo-blank",), accepted(undo), undo_blank_message, "blank")

    def accepted(action):
        """Sensor control takes the blank's brightness as its own, like Set brightness, so it starts no pause."""
        screen_library = g.screen.library

        def run(ctl):
            result = action(ctl)
            readback = result["readback"]
            if readback is not None:  # None: the TV did not show the black image, so the brightness is unchanged
                reported = sensor_control.as_level(readback.reported)
                sensor_control.accept_level(screen_library, readback.requested if reported is None else reported)
            return result
        return run

    @app.post("/screen/display/standby-load")
    def standby_load():
        return art_job(lazy_gettext("Load the next image in standby (test)"), ("standby-load",), lambda ctl: ctl.standby_load(),
                       standby_load_message, "standby")

    @app.get("/screen/tv-artwork.jpg")
    def tv_artwork_image():
        artwork = library.state("tv_artwork", {})
        path = configs.root / "tv-artwork.jpg"
        if artwork.get("device") != configs.load().tv.identity or not path.exists():
            abort(404)
        with path.open("rb") as handle:
            image = handle.read(site.MAX_ASSET + 1)
        if len(image) > site.MAX_ASSET:
            abort(413)
        digest = hashlib.sha256(image).hexdigest()
        if digest != artwork.get("image_sha256") or request.args.get("v") != digest:
            abort(409)
        return send_file(io.BytesIO(image), mimetype="image/jpeg")

    @app.get("/screen/sent.jpg")
    def sent_image():
        """The image Art Frames last sent to this TV: a small copy for Home, or ?size=large for the Now page.

        With ?app=<id>, the copy of the image this TV stores for that layout (shown after a rotation swap).
        """
        identity = configs.load().tv.identity
        if "app" in request.args:
            app_id = request.args["app"]
            path = app_copy(configs.root, app_id) if app_id == apps.ARTWORK_ID or apps.find(app_id) else None
            expected = (rotation.Rotation(library, identity).images().get(app_id) or {}).get("image_sha256")
            if path is None or not expected or not path.exists():
                abort(404)
        else:
            upload = library.state("last_upload") or {}
            path, expected = configs.root / "tv-upload.jpg", upload.get("image_sha256")
            if upload.get("device") != identity or not path.exists():
                abort(404)
        with path.open("rb") as handle:
            image = handle.read(site.MAX_ASSET + 1)
        if len(image) > site.MAX_ASSET:
            abort(413)
        digest = hashlib.sha256(image).hexdigest()
        if digest != expected or request.args.get("v") != digest:
            abort(409)
        if request.args.get("size") == "large":
            try:  # a broken file is 404 at both sizes
                with Image.open(io.BytesIO(image)) as picture:
                    picture.verify()
            except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                abort(404)
            return send_file(io.BytesIO(image), mimetype="image/jpeg")
        try:
            with Image.open(io.BytesIO(image)) as picture:
                picture.draft("RGB", (640, 360))  # decode a 4K JPEG at reduced size
                small = picture.convert("RGB")
            small.thumbnail((640, 360), Image.Resampling.LANCZOS)
        except (OSError, ValueError, Image.DecompressionBombError):
            abort(404)
        output = io.BytesIO()
        small.save(output, "JPEG", quality=80)
        output.seek(0)
        return send_file(output, mimetype="image/jpeg")

    @app.post("/screen/preview")
    def preview_site():
        """Queue a render. A JSON caller gets the job ID and watches /activity.json for the result."""
        render = g.screen.controller.preview_site
        # A preview of one installed layout; without a choice, the layout this TV shows now.
        app_id = request.form.get("app", "")
        app_id = app_id if app_id in {item.id for item in apps.sources(configs.load())} else None
        # Only Health's "Test <app>" (back=health, or test=1) records a result; a routine preview records nothing.
        test = bool(app_id) and (request.form.get("back") == "health" or request.form.get("test") == "1")
        # A layout with an empty private setting can't make a picture: say what to add, and queue nothing.
        chosen = apps.find(app_id, apps.sources(configs.load())) if app_id else None
        missing = missing_secrets(chosen, root) if chosen else []
        if missing:
            text = _("Add the %(setting)s to make a preview.", setting=setting_words(missing[0].label))
            if request.accept_mimetypes.best == "application/json":
                return {"status": "failed", "message": text}, 409
            flash(text, "error")
            return redirect(url_for("app_page", app_id=app_id, _anchor=f"field-{missing[0].key}"))

        def run():
            try:
                image = render(app_id=app_id, test=test)
            except WebsitePending:
                return (lazy_gettext("The layout is preparing data. Try again in a moment."), "info",
                        {"pending": True, **SKIPPED})
            except Busy:
                return lazy_gettext("Another update is running. Try again in a moment."), "info", SKIPPED
            except Exception as error:
                app.logger.warning("Website preview failed: %s", failure(error))
                return lazy_gettext("The preview could not be made. Check the layout and try again."), "error"
            return lazy_gettext("Preview updated."), "success", {"revision": hashlib.sha256(image).hexdigest()}
        label, key = lazy_gettext("Make a preview"), ("preview", app_id, test)
        if chosen:
            label = lazy_gettext("Make a %(app)s preview", app=lazy_source_name(chosen))
        if request.accept_mimetypes.best == "application/json":
            screen = g.screen
            try:
                job, _added = jobs.submit(Job(screen.id, screen.configs.load().tv_name, label, (screen.id, *key), run=run,
                                         controller=screen.controller, step_text="Making the preview"))
            except QueueFull as error:
                return {"status": "failed", "message": str(error)}, 429
            if not job.finished:
                return {"status": "queued", "job": job.id}, 202
            if job.extra.get("pending"):
                return {"status": "pending"}, 202
            if "revision" in job.extra:
                revision = job.extra["revision"]
                return {"status": "ready", "image": url_for("screen_image", v=revision), "revision": revision}
            return {"status": "failed", "message": str(job.message)}, 409 if job.category == "info" else 500
        if request.form.get("back"):
            # Health's "Test <app>" returns to Health; the result shows there when the job ends.
            endpoint, values = back_page()
            return queue(lazy_gettext("Test %(name)s", name=lazy_source_name(chosen)) if chosen else label, key, run, endpoint,
                         values=values, step_text=lazy_gettext("Testing the layout"))
        # Without JavaScript, the page opens again with the Preview first dialog open.
        return queue(label, key, run, values={"preview": "1"}, step_text="Making the preview")

    @app.get("/screen/preview.jpg")
    def screen_image():
        path = configs.root / "screen-preview.jpg"
        if not path.exists():
            abort(404)
        with path.open("rb") as handle:
            image = handle.read(site.MAX_ASSET + 1)
        if len(image) > site.MAX_ASSET:
            abort(413)
        revision = request.args.get("v", "")
        if len(revision) == 64 and all(c in "0123456789abcdef" for c in revision) and revision != hashlib.sha256(image).hexdigest():
            abort(409, "The preview changed. Reload this page.")
        return send_file(io.BytesIO(image), mimetype="image/jpeg")

    @app.get("/screen/preview-data")
    def preview_data():
        if request.args.get("mode", "current") != "current" or demo:
            abort(400)
        cfg = configs.load()
        now = datetime.now(ZoneInfo(cfg.timezone))
        shown = g.screen.controller.plan(cfg, now).app
        extras = site.snapshot(apps.configure(cfg, shown), library, now, app=shown, display=g.screen.id,
                               purpose="preview")
        data = json.loads(extras[names.SNAPSHOT_PATH][1])
        # Only the already selected artwork is exported, never config/feed URLs or TV tokens.
        if art := data.get("art"):
            for key in ("image",):
                if key in art:
                    content_type, body = extras[art[key]]
                    art[key] = "data:" + content_type + ";base64," + base64.b64encode(body).decode("ascii")
        return data

    def shown_framing(art):
        """The artwork with the framing it is shown with: the form offers that, not the stored default."""
        try:
            fit, x, y, zoom = library.framing(art)
        except OSError:
            return art
        return {**art, "fit": fit, "focal_x": x, "focal_y": y, "zoom": zoom}

    @app.get("/gallery")
    def gallery():
        """Your artwork. "collection" narrows My selection to one collection, to the artworks in none (UNFILED) or to
        the paused ones (PAUSED_FILTER);
        "checked" keeps artworks checked after they were filed (checked_values); it or "choose" shows the boxes
        and the bar that act on several artworks."""
        view = "discovery" if request.args.get("view") == "discoveries" else "selection"
        everything = library.all()
        listed, filed, chosen = [], {}, None  # filed: {artwork ID: its collections}
        artworks = [art for art in everything if art["kind"] == view]
        checked, unfiled, paused = set(), [], 0
        if view == "selection":
            listed, asked = library.collections(), request.args.get("collection", "")
            filed = filed_in(listed)
            short = set(request.args.get("checked", "").split(","))
            checked = {art["id"] for art in artworks if art["id"][:CHECKED_LENGTH] in short}
            unfiled = [art for art in artworks if art["id"] not in filed]
            paused = sum(not art["selected"] for art in artworks)
            if asked == PAUSED_FILTER:
                chosen = {"id": PAUSED_FILTER}
                # Those just put back from here stay in sight, still checked, until the next visit.
                artworks = [art for art in artworks if not art["selected"] or art["id"] in checked]
                if not artworks:  # the filter goes with its last artwork
                    return redirect(url_for("gallery"))
            elif asked == UNFILED:
                chosen = {"id": UNFILED}
                # The artworks just filed from here stay in sight, still checked, until the next visit.
                artworks = [art for art in artworks if art["id"] not in filed or art["id"] in checked]
            elif asked:
                chosen = next((item for item in listed if item["id"] == asked), None)
                if chosen is None:  # deleted meanwhile
                    return redirect(url_for("gallery"))
                artworks = [art for art in artworks if chosen in filed.get(art["id"], ())]
        lists = library.playlists()
        followers = [item["name"] for item in lists if chosen and chosen["id"] in item["collections"]]
        return render_template("gallery.html", view=view, holds=artwork_holds(), playlists=lists,
                               followers=len(followers), follower_names=names_text(followers), collections=listed, filed=filed, chosen=chosen,
                               opened=chosen if chosen and chosen["id"] not in (UNFILED, PAUSED_FILTER) else None,
                               unfiled_key=UNFILED, unfiled=len(unfiled), paused_key=PAUSED_FILTER, paused=paused,
                               checked=checked,
                               artworks=artworks, counts=Counter(art["kind"] for art in everything),
                               choosing=bool(checked) or "choose" in request.args,
                               all_checked=checked_values([art["id"] for art in artworks]).get("checked"))

    def grid_place():
        """The grid an artwork's page was opened from, as address values: its forms keep them, and Back uses them."""
        return {key: request.args[key] for key in ("collection", "view") if request.args.get(key)}

    @app.get("/artwork/<art_id>")
    def artwork_page(art_id):
        """One artwork with all its actions. Gone meanwhile: back to its grid, which says so."""
        place = grid_place()
        everything = library.all()
        art = next((item for item in everything if item["id"] == art_id), None)
        if art is None:
            if not session.get("_flashes"):  # the action that led here may have said it already
                flash(_("Artwork was not found"), "error")
            return redirect(url_for("gallery", **place))
        listed = library.collections()
        filed = filed_in(listed).get(art_id, [])
        lists = library.playlists()
        came = {**place, "view": "discoveries"} if art["kind"] == "discovery" and not place else place
        return render_template(
            "artwork.html", art=shown_framing(art), place=place, filed=filed,
            others=[item for item in listed if item not in filed], playlists=lists,
            playing=[item["name"] for item in lists if art_id in item["works"]],
            touched=deletion_places([art_id], lists, {art_id: filed}),
            reason=discovery_reasons([art], everything).get(art_id), holds=artwork_holds(),
            back_url=url_for("gallery", _anchor="art-" + art_id, **came))

    def discovery_reasons(artworks, everything):
        """{artwork ID: why Discovery chose it, in words}, for those it brought."""
        titles, found = {art["id"]: art["title"] for art in everything}, {}
        for art in artworks:
            if art["kind"] != "discovery" or not art["reason"]:
                continue
            start = titles.get(art["close_to"])  # gone when the household deleted it since
            try:
                why = similar.reason_text(art["reason"])
            except KeyError:  # a label that another version of Art Frames wrote
                why = ""
            found[art["id"]] = " · ".join(filter(None, (_("Close to “%(title)s”", title=start) if start else "", why)))
        return found

    def filed_in(collections):
        """{artwork ID: the collections it is in}."""
        filed = {}
        for item in collections:
            for art in library.collection_works(item["id"]):
                filed.setdefault(art["id"], []).append(item)
        return filed

    def deletion_places(art_ids, lists, filed):
        """What deleting these artworks changes: the names of the playlists that play them, also through a
        collection, and of their collections. ``lists``: library.playlists(); ``filed``: {artwork ID: collections}."""
        art_ids = set(art_ids)
        playing = [item["name"] for item in lists if not art_ids.isdisjoint(item["works"])]
        shelves = {item["id"]: item["name"] for art_id in art_ids for item in filed.get(art_id, ())}
        return {"playlists": len(playing), "playlist_names": names_text(playing),
                "collections": len(shelves), "collection_names": names_text(sorted(shelves.values(), key=str.casefold))}

    @app.post("/gallery/delete")
    def delete_artworks():
        """Delete kept artworks ("artwork") and their image files. Without "confirmed", the page that asks first."""
        works = list(dict.fromkeys(request.form.getlist("artwork")))
        endpoint, values = back_page()
        sheet = values.pop("art_id", None) if endpoint == "artwork_page" else None
        if "confirmed" not in request.form:
            chosen = set(works)
            artworks = [art for art in library.all() if art["id"] in chosen and art["kind"] == "selection"]
            if not artworks:
                flash(_("Check at least one work."), "error")
                return redirect(url_for("gallery", **values, choose=1))
            ids = [art["id"] for art in artworks]
            return render_template("delete-artworks.html", artworks=artworks, back=values,
                                   cancel={**values, **checked_values(ids)},
                                   places=deletion_places(ids, library.playlists(), filed_in(library.collections())))
        deleted, failed = 0, []
        for art_id in works:
            try:
                if library.get(art_id)["kind"] != "selection":
                    continue  # a discovery has its own "Never show again"
                library.delete(art_id)
            except ValueError:
                continue  # deleted meanwhile
            except OSError as error:
                app.logger.warning("An artwork could not be deleted: %s", failure(error))
                failed.append(art_id)
            else:
                deleted += 1
        if deleted:
            flash(ngettext("%(num)s work deleted.", "%(num)s works deleted.", deleted), "success")
        if failed:
            flash(ngettext("%(num)s work could not be deleted. Try again.",
                           "%(num)s works could not be deleted. Try again.", len(failed)), "error")
        if not deleted and not failed:
            flash(_("Artwork was not found"), "error")
        if sheet and failed:
            return redirect(url_for("artwork_page", art_id=sheet, **values))
        return redirect(url_for("gallery", **values, **checked_values(failed)))

    def change_pause(paused):
        """Pause the artworks checked in My selection ("artwork"), or put them back. They stay checked."""
        works = request.form.getlist("artwork")
        _endpoint, values = back_page()
        values.update(checked_values(works) or {"choose": "1"})
        count = library.set_paused(works, paused) if works else 0
        if not works:
            flash(_("Check at least one work."), "error")
        elif not count:
            flash(_("Artwork was not found"), "error")
        elif paused:
            flash(ngettext("%(num)s work paused.", "%(num)s works paused.", count), "success")
        else:
            flash(ngettext("%(num)s work resumed.", "%(num)s works resumed.", count), "success")
        return redirect(url_for("gallery", **values))

    @app.post("/gallery/pause")
    def pause_artworks():
        return change_pause(True)

    @app.post("/gallery/resume")
    def resume_artworks():
        return change_pause(False)

    def checked_values(art_ids):
        """The address value that keeps these artworks checked in My selection. Only the start of each ID, so that
        hundreds of them still fit in an address."""
        return {"checked": ",".join(art_id[:CHECKED_LENGTH] for art_id in art_ids)} if art_ids else {}

    def sheet_page():
        """The artwork's page a form came from, or None."""
        endpoint, values = back_page()
        return redirect(url_for(endpoint, **values)) if endpoint == "artwork_page" else None

    def change_collections(change, done, **values):
        """Run a change to the collections, say how it went and return to My selection, at ``values``. The change
        may return other address values, for when it went well."""
        try:
            values = change() or values
        except ValueError as error:
            flash(str(error), "error")
        else:
            flash(done, "success")
        return sheet_page() or redirect(url_for("gallery", **values))

    @app.post("/collections")
    def create_collection():
        return change_collections(lambda: {"collection": library.add_collection(request.form.get("name", ""))},
                                  _("Collection created."))

    @app.post("/collections/works")
    def file_artworks():
        """File the artworks checked in My selection ("artwork") in a collection ("collection"), or in a new one
        ("do" = "create", "collection_name"). They stay checked: a playlist can follow."""
        works = request.form.getlist("artwork")
        endpoint, values = back_page()
        sheet = values.pop("art_id", None) if endpoint == "artwork_page" else None
        values.update(checked_values(works) if works or sheet else {"choose": "1"})
        if not works:
            flash(_("Check at least one work."), "error")
            return redirect(url_for("gallery", **values))
        try:
            collection_id = (library.add_collection(request.form.get("collection_name", ""))
                             if request.form.get("do") == "create" else request.form.get("collection", ""))
            added = library.add_to_collection(collection_id, works)
        except ValueError as error:
            flash(str(error), "error")
        else:
            name = next(item["name"] for item in library.collections() if item["id"] == collection_id)
            flash(ngettext("%(num)s work filed in %(name)s.", "%(num)s works filed in %(name)s.", added, name=name)
                  if added else _("Already in %(name)s.", name=name), "success")
        return sheet_page() if sheet else redirect(url_for("gallery", **values))

    def collection_into():
        """The collection a form that adds works files them in, as (ID, name): "into", or the one named "into_name",
        created if there is none. Two empty texts for no collection. ValueError when it cannot be used."""
        into, name = request.form.get("into", ""), request.form.get("into_name", "")
        if name.strip() or into == NEW_COLLECTION:  # without JavaScript, the name may come alone
            into = library.add_collection(name, reuse=True)
        if not into:
            return "", ""
        found = next((item["name"] for item in library.collections() if item["id"] == into), None)
        if found is None:  # deleted meanwhile
            raise ValueError(_("Collection was not found"))
        return into, found

    def into_choice():
        """What Find art and Explorer need to offer the collections; the last choice comes in the address ("into")."""
        listed, asked = library.collections(), request.args.get("into", "")
        return {"collections": listed, "into": asked if any(item["id"] == asked for item in listed) else ""}

    @app.post("/collections/<collection_id>/rename")
    def rename_collection(collection_id):
        return change_collections(lambda: library.rename_collection(collection_id, request.form.get("name", "")),
                                  _("Collection renamed."), collection=collection_id)

    @app.post("/collections/<collection_id>/playlist")
    def play_collection(collection_id):
        """Make a playlist of a collection: it has the same name, follows it and is switched on. Asked twice, the
        first one is switched on again: no second playlist."""
        name = next((item["name"] for item in library.collections() if item["id"] == collection_id), None)
        if name is None:  # deleted meanwhile
            flash(_("Collection was not found"), "error")
            return redirect(url_for("gallery"))
        playlist_id = next((item["id"] for item in library.playlists() if collection_id in item["collections"]
                            and item["name"].casefold() == name.casefold()), None)
        made = playlist_id is None
        if made:
            playlist_id = library.add_playlist(name)
            library.follow_collections(playlist_id, [collection_id])
        playlists.switch(displays.configs, library, playlist_id, True)
        flash(_("Playlist created.") if made else _("This playlist already exists: it is switched on."), "success")
        return redirect(url_for("playlists_page", _anchor="playlist-" + playlist_id))

    @app.post("/collections/<collection_id>/delete")
    def delete_collection(collection_id):
        return change_collections(lambda: library.delete_collection(collection_id),
                                  _("Collection deleted. Its works are still in Your artwork."))

    @app.post("/collections/<collection_id>/remove")
    def remove_from_collection(collection_id):
        return change_collections(
            lambda: library.remove_from_collection(collection_id, request.form.get("artwork", "")),
            _("Removed. The work is still in Your artwork."), collection=collection_id)

    @app.post("/upload")
    def upload():
        def run():
            image = request.files.get("image")
            if not image:
                raise ValueError(_("Choose an image"))
            library.add(
                image.read(), title=request.form.get("title", ""), artist=request.form.get("artist", "")
            )

        return operation(run)

    IMPORT_STATUSES = ("imported", "small", "duplicate", "failed")

    def import_summary(counts, collection=""):
        """The result of a bulk import in one line, leaving out what is zero. ``collection``: the name of the one the
        images were filed in."""
        imported, small, duplicate, failed = (int(counts.get(name, 0)) for name in IMPORT_STATUSES)
        parts = []
        if imported:
            parts.append(ngettext("%(num)s imported", "%(num)s imported", imported))
        if small:
            parts.append(ngettext("%(num)s skipped (too small)", "%(num)s skipped (too small)", small))
        if duplicate:
            parts.append(ngettext("%(num)s already in your artwork", "%(num)s already in your artwork", duplicate))
        if failed:
            parts.append(ngettext("%(num)s could not be read", "%(num)s could not be read", failed))
        text = ", ".join(parts) or _("Nothing to import")
        return f"{text}. {_('Collection: %(name)s.', name=collection)}" if collection and (imported or duplicate) else text

    @app.post("/gallery/import")
    def import_images():
        """Add many images at once, in a collection if one is chosen (collection_into). The page sends them one by
        one; without JavaScript, all in one request."""
        force = "force" in request.form
        as_json = request.accept_mimetypes.best == "application/json"
        try:
            into, collection = collection_into()
        except ValueError as error:
            if as_json:
                return {"error": str(error)}, 400
            flash(str(error), "error")
            return redirect(url_for("gallery"))
        results = []
        for file in request.files.getlist("images"):
            if not file.filename:  # an empty picker sends an empty part
                continue
            try:
                status = library.import_image(file.read(), file.filename or "", force=force, collection_id=into)
            except Exception as error:
                app.logger.warning("An imported image failed: %s", failure(error))
                status = "failed"
            results.append({"name": file.filename or "", "status": status})
        if as_json:
            return {"results": results, "collection": into}
        counts = Counter(item["status"] for item in results)
        filed = counts["imported"] or counts["duplicate"]
        flash(import_summary(counts, collection), "success" if counts["imported"] else "info")
        return redirect(url_for("gallery", collection=into if into and filed else None))

    @app.get("/gallery/import/summary")
    def import_summary_text():
        counts = {name: min(max(request.args.get(name, 0, type=int), 0), 100_000) for name in IMPORT_STATUSES}
        into = request.args.get("into", "")
        name = next((item["name"] for item in library.collections() if item["id"] == into), "")
        return {"text": import_summary(counts, name), "url": url_for("gallery", collection=into if name else None)}

    @app.get("/artwork/<art_id>/<variant>.jpg")
    def artwork_image(art_id, variant):
        try:
            library.get(art_id)
            if variant != "original":
                library.ensure_framing(art_id)  # a changed household default reaches the pictures one by one
            if variant == "tile":
                library.tile(art_id)  # drawn on first use
            path = library.path_for(art_id, variant)
        except (ValueError, OSError):
            abort(404)
        return send_file(path, mimetype="image/jpeg")

    @app.post("/artwork/<art_id>")
    def artwork_settings(art_id):
        def save():
            library.update(
                art_id,
                fit=request.form.get("fit", "contain"),
                x=float(request.form.get("x", ".5")),
                y=float(request.form.get("y", ".5")),
                zoom=float(request.form["zoom"]) if "zoom" in request.form else None,
                mat_width=float(request.form["mat_width"]) if "mat_width" in request.form else None,
                mat_color=request.form.get("mat_color"),
            )
        if request.accept_mimetypes.best == "application/json":
            try:
                save()
            except (ValueError, OSError) as error:
                app.logger.info("Artwork framing was rejected: %s", failure(error))
                return {"status": "failed", "message": _("Your changes could not be saved. Try again.")}, 400
            except Exception as error:
                app.logger.warning("Artwork framing could not be saved: %s", failure(error))
                return {"status": "failed", "message": _("Your changes could not be saved. Try again.")}, 500
            return {"status": "saved"}
        if request.form.get("back", "").startswith("artwork:"):
            text, category = saved(save, request.endpoint)
            flash(str(text), category)
            return sheet_page()
        return operation(save)

    @app.post("/artwork/<art_id>/pause")
    def pause_artwork(art_id):
        """The switch of an artwork's page: on ("paused" sent) or off. Its framing form never changes it."""
        def save():
            if not library.set_paused([art_id], "paused" in request.form):
                raise ValueError(_("Artwork was not found"))
        if request.accept_mimetypes.best == "application/json":
            try:
                save()
            except Exception as error:
                app.logger.warning("An artwork could not be paused: %s", failure(error))
                return {"status": "failed"}, 400
            return {"status": "saved"}
        text, category = saved(save, request.endpoint)
        flash(str(text), category)
        return sheet_page() or redirect(url_for("artwork_page", art_id=art_id, **grid_place()))

    def discovery_action(fn, stays=False):
        """Run an action on a discovery and return to Discoveries; with ``stays``, to the artwork's page."""
        text, category = saved(fn, request.endpoint)
        flash(str(text), category)
        return (stays and sheet_page()) or redirect(url_for("gallery", view="discoveries"))

    def now_page(**values):
        return redirect(url_for("tv_overview", view="tv", **values))

    def work_gone():
        flash(_("This work changed or was removed meanwhile. Nothing was done."), "info")
        return now_page()

    @app.post("/artwork/<art_id>/keep")
    def keep_artwork(art_id):
        """Keep a discovery, from Discoveries or, with back=now, from the TV's page, which then offers to undo it."""
        if request.form.get("back") != "now":
            return discovery_action(lambda: library.keep(art_id), stays=True)
        try:
            library.keep(art_id)
            title = library.get(art_id)["title"]
        except ValueError:
            return work_gone()
        piece = work_on_tv(g.screen)
        if piece is None or piece["id"] != art_id:  # the TV changed since the page was drawn
            flash(_("“%(title)s” is in My selection.", title=title), "success")
            return now_page()
        return now_page(kept=art_id, _anchor="now-picture")

    @app.post("/artwork/<art_id>/unkeep")
    def unkeep_artwork(art_id):
        """Undo "Keep" on the TV's page."""
        try:
            library.unkeep(art_id)
        except ValueError:
            return work_gone()
        return now_page(_anchor="now-picture")

    @app.post("/artwork/<art_id>/reject")
    def reject_artwork(art_id):
        """Never show a discovery again, from Discoveries or, with back=now, from the TV's page. From there, every
        TV that has it goes on to another work of the same source at once."""
        if request.form.get("back") != "now":
            return discovery_action(lambda: library.reject(art_id))
        try:
            sent = hide_work(art_id)
        except ValueError:
            return work_gone()
        watched = next((job for job in sent if job.tv == g.screen.id), None)
        if watched is None or not watched.finished:
            flash(_("It will never show again."), "info queued" if watched else "success")
        return now_page(job=watched.id if watched else None)

    def hide_work(art_id):
        """Never show a discovery again, and queue another work on every TV that has it: this page and the API
        (api_web.py). Returns those jobs. Raises ValueError for a work that is kept or unknown."""
        screens = []
        for item in displays.items():
            try:
                screen = displays.get(item["id"])
                piece = work_on_tv(screen)
            except ValueError:  # removed meanwhile
                continue
            if piece and piece["id"] == art_id:
                screens.append((screen, screen.library.turns_of(art_id)))
        app.extensions["library"].reject(art_id)  # an API request has no TV's page (g.screen)
        sent = []
        for screen, turns in screens:
            try:
                sent.append(replace_work(screen, turns))
            except QueueFull:
                continue  # the scheduler's next pass changes the picture
        return sent
    app.extensions["hide_work"] = hide_work

    def change_words(name, result, text, category):
        """What a command that asks for another work says, by the delivery's result: (text, category)."""
        if result in {"published", "selected"}:
            return lazy_gettext("The picture on %(name)s has changed.", name=name), "success"
        if result in {"asleep", "watching", "changed", "unknown"}:
            return lazy_gettext("%(name)s is left as it is. It changes when it is back in Art Mode.", name=name), category
        if result in {"busy", "backoff"}:
            return lazy_gettext("The picture on %(name)s changes in a few minutes.", name=name), category
        return text, category

    def replace_work(screen, turns):
        """Queue another work on a TV whose picture was just deleted. Returns the job; raises QueueFull."""
        searcher, catalogue = app.extensions["searcher"], app.extensions["explorer"].catalogue
        name = screen.configs.load().tv_name
        send = delivery_run(screen.controller, lambda ctl: ctl.replace_artwork(turns, searcher, catalogue), "reject_artwork")

        def run():
            text, category, extra = send()
            if extra["result"] in {"same-image", "unchanged"}:
                text, category = lazy_gettext("The picture on %(name)s has changed.", name=name), "success"
                extra = {**extra, "result": "same-image"}  # done, for the API: a scheduler pass was faster
            else:
                text, category = change_words(name, extra["result"], text, category)
            return joined(lazy_gettext("It will never show again."), text), category, extra

        job = Job(screen.id, name, lazy_gettext("Show another artwork"), (screen.id, REPLACE, *(turn["day"] for turn in turns)),
                  run=run, controller=screen.controller, staged=True, place="artwork")
        return jobs.submit(job)[0]

    @app.get("/discover/thumbnail/<source>")
    def discover_thumbnail(source):
        """A museum's thumbnail, fetched and kept by this server. Only that museum's image hosts are asked: this is
        no open proxy. Without a picture, the work stays with a "no preview" one."""
        adapter = providers.ADAPTERS.get(source)
        hosts = getattr(adapter, "THUMB_HOSTS", None)
        if source not in configs.load().art.sources or not hosts:
            abort(404)
        url = request.args.get("url", "")
        try:
            parts = urlsplit(url)
            allowed = (parts.scheme == "https" and parts.hostname in hosts and not parts.username
                       and not parts.password and parts.port in (None, 443))
        except ValueError:
            allowed = False
        if not allowed:
            abort(403)
        try:
            image, mimetype = thumbnail_cache.get(url, hosts=hosts, redirects=getattr(adapter, "THUMB_REDIRECTS", 0))
        except (ValueError, OSError, KeyError) as error:
            app.logger.warning("No thumbnail from %s: %s", source, failure(error))
            return app.response_class(render_template("_no_preview.html"), mimetype="image/svg+xml")
        g.cache_control = "private, max-age=86400"
        return send_file(io.BytesIO(image), mimetype=mimetype)

    def museum_choices(enabled):
        """The enabled museums as the filters show them (templates/_filters.html)."""
        return [{"key": key, "name": providers.PROVIDERS[key], "initial": providers.PROVIDERS[key].removeprefix("The ")[:1],
                 "types": providers.ADAPTERS[key].OFFERS, "uhd": providers.ADAPTERS[key].OFFERS_4K} for key in enabled]

    def unavailable_reason(error):
        if isinstance(error, providers.nga.IndexNotReady):
            return "The list of works is still downloading. Try again in a few minutes."
        if isinstance(error, FetchError) and error.status == 403:
            return _("This museum is blocking automated access right now.")
        return _("This museum could not be reached right now.")

    def saved_searches(enabled, household, shape):
        """The saved searches as Find art lists them. "href" opens one; without it, "note" says why not."""
        listed = []
        for saved in library.searches():
            item = {"id": saved["id"], "name": saved["name"], "href": None, "note": ""}
            try:
                filters = saved_filters(saved)
            except ValueError:  # written by another version: it can still be renamed or deleted
                item["note"] = _("This search can no longer be read.")
            else:
                museums = tuple(key for key in filters.museums if key in enabled)
                if filters.museums and not museums:
                    item["note"] = _("Its museums are turned off.")
                else:
                    filters = replace(filters, museums=museums).narrowed(enabled)
                    item["href"] = url_for("discover", **shape, **filters.to_args(household))
            listed.append(item)
        return listed

    def change_searches(change, done):
        """Run a change to the saved searches, say how it went and return to Find art as it was."""
        try:
            change()
        except ValueError as error:
            flash(str(error), "error")
        else:
            flash(done, "success")
        endpoint, values = back_page()
        return redirect(url_for(endpoint, **values))

    @app.post("/searches")
    def save_search():
        """Save the filters in the address, as Find art shows them, under the name the form gives."""
        cfg = configs.load()
        try:
            filters = SearchFilters.from_args(request.args, household_content(cfg))
        except ValueError:
            abort(400)
        if not filters.query or any(key not in cfg.art.sources for key in filters.museums):
            abort(400)
        criteria = filters.narrowed(cfg.art.sources).to_dict()
        museums = criteria.pop("museums")
        return change_searches(lambda: library.add_search(request.form.get("name", ""), museums, criteria),
                               _("Search saved."))

    @app.post("/searches/<search_id>/rename")
    def rename_search(search_id):
        return change_searches(lambda: library.rename_search(search_id, request.form.get("name", "")),
                               _("Search renamed."))

    @app.post("/searches/<search_id>/delete")
    def delete_search(search_id):
        return change_searches(lambda: library.delete_search(search_id), _("Search deleted."))

    # Themed playlists (playlists.py): shared by every TV.

    def month_day(value):
        """A (month, day) of a playlist's period, such as "January 6"."""
        return format_date(date(2000, *value), pgettext("date format", "MMMM d"), locale=current_locale())

    def posted_period():
        """The period a form gives as ((month, day), (month, day)), or None when its four fields are empty.
        An incomplete one is left to the library to refuse."""
        names = ("start_month", "start_day", "end_month", "end_day")
        values = [request.form.get(name, "") for name in names]
        if not any(values):
            return None
        try:
            numbers = [int(value) for value in values]
        except ValueError:
            return (None, None)
        return tuple(numbers[:2]), tuple(numbers[2:])

    def change_playlists(change, done, anchor=None):
        """Run a change to the playlists, say how it went and return to their page. A change may return a
        job: the page then follows it."""
        job = None
        try:
            job = change()
        except ValueError as error:
            flash(str(error), "error")
        else:
            flash(done, "success")
        watch = {"job": job.id} if job else {}
        return redirect(url_for("playlists_page", _anchor=anchor, **watch))

    def state_words(item, state):
        """What a source does, in words, with its dates when it has some. item is None for My selection and Discovery."""
        dates = (_("from %(start)s to %(end)s", start=month_day(item["starts"]), end=month_day(item["ends"]))
                 if item and item["starts"] else "")
        words = {playlists.PLAYING: _("Plays"),
                 playlists.DATES_ONLY: _("Plays %(dates)s", dates=dates),
                 playlists.ALL_YEAR: _("Plays all year, and alone %(dates)s", dates=dates),
                 playlists.ALONE: _("Plays alone %(dates)s", dates=dates),
                 playlists.STOPPED: _("Stopped") + (f" ({dates})" if dates else "")}
        return words[state]

    def household_states(cfg, now):
        """What each source does for the whole home, whatever TV the page is opened from."""
        home = cfg.model_copy(update={"daily_sources": None})
        return playlists.playing(home, library, site.art_period(cfg, now))

    def rest_of_time(cfg, now):
        """What plays outside the layouts, for the whole home: My selection, Discovery and each playlist with its state
        in words, and "season", the sentence naming the playlists alone in their dates (the others then wait)."""
        states = household_states(cfg, now)
        lists = library.playlists()
        on = date.fromisoformat(site.art_period(cfg, now)[:10])
        alone = [item for item in lists if states[item["id"]] == playlists.ALONE]
        until, season = "", ""
        if alone:
            end = max(playlists.season_end(item, on) for item in alone)
            until = month_day((end.month, end.day))
            names = names_text(item["name"] for item in alone)
            season = (_("%(name)s plays alone until %(date)s", name=names, date=until) if len(alone) == 1
                      else _("%(names)s play alone, in turns, until %(date)s", names=names, date=until))
        rows = []
        for source, item in (*((source, None) for source in playlists.RESERVED), *((item["id"], item) for item in lists)):
            state = states[source]
            if state == playlists.ALONE:
                end = playlists.season_end(item, on)
                words = _("Plays alone until %(date)s", date=month_day((end.month, end.day)))
            elif alone and state in (playlists.PLAYING, playlists.ALL_YEAR):
                words = _("Waiting until %(date)s", date=until)
            else:
                words = state_words(item, state)
            # The Schedule page says a state only when it tells more than the switch: dates, alone, waiting.
            plain = state == playlists.PLAYING and not alone or state == playlists.STOPPED and not (item and item["starts"])
            if source == playlists.DISCOVERY:
                origin = _("New works, close to those you keep")
            elif item is None:
                origin = _("Only the works you kept")
            elif item["searches"] or item["explorer"]:  # keywords and saved searches, museums and themes
                origin = _("Fills by itself")
            else:
                origin = _("Works chosen by hand")
            rows.append({"id": source, "name": item["name"] if item else works_name(source, {}), "state": state,
                         "origin": origin,
                         "words": words, "note": "" if plain else words,
                         "action": url_for("switch_selection") if source == playlists.SELECTION
                         else url_for("switch_playlist", playlist_id=source)})
        return {"rows": rows, "season": season}

    def tv_choice(rows):
        """The sources this TV plays instead of the household's, or None with one TV."""
        home = displays.configs.load()
        if not home.displays:
            return None
        main = g.screen.id == "main"
        where = home if main else next(item for item in home.displays if item.id == g.screen.id)
        return {"id": g.screen.id, "name": home.tv_name if main else where.name,
                "own": [row["id"] for row in rows if row["id"] in (where.daily_sources or [])]}

    @app.get("/playing")
    def playing_moved():
        """The older "Playing" page: what plays is now chosen in the Schedule."""
        return redirect(url_for("tv_schedule", _anchor="rest-of-time"))

    @app.post("/tv/<tv>/playing")
    def save_tv_playing(tv):
        """Give one TV its own sources ("mode" = "own" with "source"), or the household's again."""
        screen = g.screen

        def turns():
            cfg = screen.configs.load()
            day = site.art_period(cfg, datetime.now(ZoneInfo(cfg.timezone)))
            return day, playlists.sources(cfg, screen.library, day)

        _day, before = turns()
        chosen = request.form.getlist("source") if request.form.get("mode") == "own" else []
        known = {*playlists.RESERVED, *(item["id"] for item in library.playlists())}
        playlists.set_exception(displays.configs, tv, [source for source in chosen if source in known])
        day, after = turns()
        if after != before:  # at once: what this TV was given for now no longer counts
            screen.library.forget_art(day)
        flash(_("Saved."), "success")
        return redirect(url_for("tv_schedule", exceptions=1, _anchor="tv-exceptions"))

    @app.get("/playlists")
    def playlists_page():
        works = {art["id"]: art for art in library.all()}
        searches = {item["id"]: item for item in library.searches()}
        cfg = configs.load()
        now = datetime.now(ZoneInfo(cfg.timezone))
        rows = {row["id"]: row for row in rest_of_time(cfg, now)["rows"]}
        checked = set(cfg.art.daily_sources)
        shelves = library.collections()
        filed = {shelf["id"]: {art["id"] for art in library.collection_works(shelf["id"])} for shelf in shelves}
        feeds = explorer_feeds(cfg)

        def made_of(item):
            """What the playlist is made of: the collections, museums and themes it follows, where each work comes
            from, and how many come from each part. A work can come from several."""
            followed = [shelf for shelf in shelves if shelf["id"] in item["collections"]]
            origins, counts = {}, Counter()
            for art in (works[art_id] for art_id in item["works"] if art_id in works):
                inside = [shelf for shelf in followed if art["id"] in filed[shelf["id"]]]
                origin = {"collections": inside, "search": None, "feed": None, "lost": False,
                          "lost_feed": False, "chosen": False}
                if art["id"] in item["added"]:
                    if str(art["search_id"]).startswith(ready.CHOSEN):  # of a ready-made playlist
                        origin["chosen"] = True
                    elif art["search_id"] in item["searches"]:
                        origin["search"] = searches.get(art["search_id"])
                    elif art["search_id"] in item["explorer"]:
                        origin["feed"] = feeds.get(art["search_id"])
                    # A discovery is never added by hand: what found it was removed since.
                    elif art["kind"] == "discovery":
                        origin["lost_feed" if is_feed(art["search_id"]) else "lost"] = True
                    else:
                        origin["chosen"] = True
                # Numbers, never booleans: a Counter's first update copies the values as they are.
                counts.update(collections=int(bool(inside)), chosen=int(origin["chosen"]),
                              searches=int(bool(origin["search"] or origin["lost"])),
                              explorer=int(bool(origin["feed"] or origin["lost_feed"])))
                origins[art["id"]] = origin
            return {"followed": followed, "origins": origins, "counts": counts,
                    "browsed": [feeds[key] for key in item["explorer"] if key in feeds]}

        listed = []
        for item in library.playlists():
            listed.append({**item, **made_of(item), "period": period_words(item), "state": rows[item["id"]]["state"],
                           "words": rows[item["id"]]["words"],
                           "mode": playlists.dates_mode(item, checked),
                           "keywords": [found["name"] for found in keyword_searches(item, searches.values())],
                           "keyword_ids": [found["id"] for found in keyword_searches(item, searches.values())],
                           "artworks": [works[art_id] for art_id in item["works"] if art_id in works],
                           "feeds": [searches[key] for key in item["searches"] if key in searches]})
        months = get_month_names("wide", context="stand-alone", locale=current_locale())
        offered, featured = ready_offers(cfg)
        return render_template("playlists.html", ready_offers=offered, ready_featured=featured, holds=playlist_holds(), playlists=listed, max_keywords=MAX_KEYWORDS, searches=list(searches.values()),
                               collections=shelves, explorer_feeds=list(feeds.values()), months=[(number, months[number]) for number in range(1, 13)])

    def ready_name(item):
        return pgettext(ready.NAME_CONTEXT, item.name)

    def ready_offers(cfg):
        """The ready-made playlists as the page lists them, and those it puts forward today."""
        offered, featured = [], []
        today = today_in(cfg.timezone)
        for item in ready.catalogue():
            starts, ends = item.period or (None, None)
            shown = {"key": item.key, "name": ready_name(item), "works": len(item.works),
                     "added": ready.added(library, item, ready_name(item)),
                     "period": period_words({"starts": starts, "ends": ends})}
            offered.append(shown)
            if item.feature and not shown["added"] and playlists.in_season(
                    {"starts": item.feature[0], "ends": item.feature[1]}, today):
                featured.append(shown)
        return offered, featured

    @app.post("/playlists/ready/<key>")
    def add_ready_playlist(key):
        """Add a ready-made playlist, switched on at once: its period, its searches, the themes of Explorer it
        follows and its works chosen by hand. The first works of its themes and those chosen by hand are imported
        now. It is then a playlist like any other."""
        item = next((item for item in ready.catalogue() if item.key == key), None)
        if item is None:
            abort(404)
        cfg = configs.load()
        name = ready_name(item)
        if ready.added(library, item, name):
            flash(_("You already have this playlist."), "info")
            return redirect(url_for("playlists_page"))
        french = str(current_locale()).startswith("fr")

        def create():
            saved = {(found["name"], found["criteria"].get("query")): found["id"] for found in library.searches()}
            searches = []
            for wanted in item.searches:
                word = wanted["fr" if french else "en"]
                criteria = SearchFilters(query=wanted["en"], artist=wanted.get("artist", False),
                                         types=[wanted["work_type"]] if "work_type" in wanted else (),
                                         orientation="landscape",
                                         content=household_content(cfg)).to_dict()
                criteria.pop("museums")
                searches.append(saved.get((word, criteria["query"]))
                                or library.add_search(word, wanted.get("providers", []), criteria))
            playlist_id = library.add_playlist(name, item.period)
            library.update_playlist(playlist_id, name, item.period, searches)
            library.follow_explorer(playlist_id, item.follows)
            library.set_state(ready.state_key(key), playlist_id)
            playlists.switch(displays.configs, library, playlist_id, True)
            from_catalogue = queue_first_works(cfg, playlist_id, list(item.follows))
            return queue_ready_works(cfg, playlist_id, item) or from_catalogue

        return change_playlists(create, _("Playlist created."), None)

    def queue_ready_works(cfg, playlist_id, item):
        """Import the works chosen by hand. Returns the job, or None when the queue is full."""
        # Read here: the job runs after the request.
        shelf, content = g.screen.library, household_content(cfg)

        def add_one(source, object_id):
            if shelf.has_playlist(playlist_id):  # not deleted meanwhile
                ready.import_work(shelf, playlist_id, item.key, source, object_id, content)

        try:
            job, _added = jobs.submit(import_job(g.screen.id, cfg.tv_name, item.works, add_one,
                                                 into=(playlist_id,)))
        except QueueFull as error:
            flash(str(error), "error")
            return None
        return job

    def feed_names():
        """What can feed a playlist in Explorer, by key (is_feed): each of its museums, then each theme."""
        return {**{f"museum:{key}": providers.PROVIDERS[key] for key in EXPLORER_MUSEUMS},
                **{f"collection:{key}": name for key, name in explorer_labels.COLLECTIONS.items()}}

    def explorer_feeds(cfg):
        """feed_names() with, for each, how many works Explorer can feed a playlist with ("count": none when the museum is turned
        off, the theme too small or the catalogue not filled yet), and how many a playlist that follows it can take
        ("held": a small theme too)."""
        enabled = [key for key in EXPLORER_MUSEUMS if key in cfg.art.sources]
        try:
            found = app.extensions["explorer"].catalogue.facets(
                content=household_content(cfg), sources=enabled, orientation=FEED_ORIENTATION, minimum=1,
                described=True)
        except sqlite3.Error as error:
            app.logger.warning("The Explorer catalogue could not be read: %s", failure(error))
            found = {"sources": {}, "collections": {}}
        feeds = {}
        for feed, name in feed_names().items():
            by, _colon, key = feed.partition(":")
            held = found["sources" if by == "museum" else "collections"].get(key, 0)
            small = by == "collection" and held < explorer_rules.COLLECTION_MINIMUM
            feeds[feed] = {"key": feed, "by": by, "name": name, "address": {"by": by, by: key},
                           "count": 0 if small else held, "held": held}
        return feeds

    def posted_feeds():
        """The museums and themes a form checks ("feed"), without those that do not exist."""
        return [key for key in feed_names() if key in request.form.getlist("feed")]

    def posted_keywords(raw):
        """The keywords typed, comma separated: trimmed, without doubles, at most MAX_KEYWORDS."""
        found = {}
        for word in raw.split(","):
            word = " ".join(word.split())
            if word:
                found.setdefault(word.casefold(), word)
        if len(found) > MAX_KEYWORDS:
            raise ValueError(_("Give at most %(num)s keywords", num=MAX_KEYWORDS))
        if any(len(word) > SEARCH_NAME_MAX for word in found.values()):
            raise ValueError(_("Give the search a name up to 80 characters"))
        return list(found.values())

    def keyword_criteria(word, content):
        criteria = SearchFilters(query=playlists.english(word), orientation="landscape",
                                 content=content).to_dict()  # an import keeps its own criterion
        criteria.pop("museums")
        return criteria

    def keyword_searches(item, searches):
        """The saved searches of a playlist that its keywords made: named by the keyword, in every museum,
        and with exactly the criteria keyword_search() gives (the content filter apart, which follows the
        household). A search attached by hand, with any other filter, is not one."""
        def made(found):
            wanted = keyword_criteria(found["name"], STRICT)
            return {**found["criteria"], "content": None} == {**wanted, "content": None}

        return [found for found in searches if found["id"] in item["searches"] and not found["providers"]
                and made(found)]

    def keyword_search(cfg, word):
        return library.add_search(word, [], keyword_criteria(word, household_content(cfg)))

    def queue_first_works(cfg, playlist_id, searches):
        """Import a playlist's first works now from what feeds it since this change, saved searches and feeds of
        Explorer, under the guards of a turn (artwork.discover). They play in it at once. Returns the job, or None when the queue is full."""
        # Read here: the job runs after the request.
        shelf, searcher = g.screen.library, app.extensions["searcher"]
        catalogue = app.extensions["explorer"].catalogue

        def add_one(search_id):
            if not shelf.has_playlist(playlist_id):  # deleted meanwhile: nothing more to look for
                return False
            if is_feed(search_id):
                file_catalogue(catalogue)
            art_id = artwork.discover(cfg, shelf, searcher, search_id, playlist=True, catalogue=catalogue)
            if not art_id:
                return False
            if not shelf.add_to_playlist(playlist_id, [art_id], ready=True):  # deleted during the download
                shelf.discard_unshown(art_id)  # never shown, so purge() would keep it for ever
                return False
            return True

        try:
            job, _added = jobs.submit(first_works_job(g.screen.id, cfg.tv_name, playlist_id, searches, add_one))
        except QueueFull as error:
            flash(str(error), "error")
            return None
        return job

    def file_catalogue(catalogue):
        """File the catalogue again now when the themes' rules changed, without waiting for the night."""
        try:
            while catalogue.file_again():
                pass
        except sqlite3.Error as error:  # the night will do it
            app.logger.warning("The Explorer catalogue could not be filed again: %s", failure(error))

    @app.post("/playlists")
    def create_playlist():
        """A new playlist, switched on at once. "fill" gives it one saved search for each keyword ("keywords",
        the playlist's name when none), in every enabled museum. "feed" is a museum or a theme of Explorer that
        feeds it: the name alone is then not searched. With dates it plays during them; without, it
        takes its turns with the rest. Its first works are then looked for at once."""
        cfg = configs.load()
        name = request.form.get("name", "").strip()

        def create():
            period = posted_period()
            feeds = posted_feeds()
            words = (posted_keywords(request.form.get("keywords", "")) or ([] if feeds else [name])
                     if "fill" in request.form else [])
            title = name or (words[0] if words else "")  # the playing page asks for keywords only
            playlist_id = library.add_playlist(title, period)
            searches = [keyword_search(cfg, word) for word in words]
            if searches:
                library.update_playlist(playlist_id, title, period, searches)
            library.follow_explorer(playlist_id, feeds)
            playlists.switch(displays.configs, library, playlist_id, True)
            return queue_first_works(cfg, playlist_id, searches + feeds) if searches or feeds else None

        return change_playlists(create, _("Playlist created."))

    @app.post("/playlists/<playlist_id>")
    def save_playlist(playlist_id):
        """Save a playlist. "keywords" is the whole list of its keywords: one that is new gets a saved search,
        one that is gone loses its own. The searches checked ("search") are the ones attached by hand."""
        cfg = configs.load()

        def save():
            item = library.get_playlist(playlist_id)
            checked = set(cfg.art.daily_sources)
            words = posted_keywords(request.form.get("keywords", ""))
            known = keyword_searches(item, library.searches())
            kept = {found["name"].casefold(): found["id"] for found in known if found["name"].casefold()
                    in {word.casefold() for word in words}}
            period = posted_period()
            mode = request.form.get("dates")
            if mode == "with_rest":
                period = None
            elif mode in ("only", "alone") and period is None:
                raise ValueError(_("Give its first and last day"))
            ids, made = [], []
            try:
                for word in words:
                    key = kept.get(word.casefold())
                    if not key:
                        key = keyword_search(cfg, word)
                        made.append(key)
                    ids.append(key)
                library.update_playlist(playlist_id, request.form.get("name", ""), period,
                                        [*request.form.getlist("search"), *ids])
            except Exception:
                for key in made:  # refused: leave no search behind
                    library.delete_search(key)
                raise
            for found in known:
                if found["id"] not in ids and not any(found["id"] in other["searches"]
                                                      for other in library.playlists()):
                    library.delete_search(found["id"])
            if mode in playlists.DATES_MODES and mode != playlists.dates_mode(item, checked):
                playlists.set_dates_mode(displays.configs, library, playlist_id, mode)

        return change_playlists(save, _("Playlist saved."), "playlist-" + playlist_id)

    @app.post("/playlists/<playlist_id>/collections")
    def follow_collections(playlist_id):
        """Set the collections a playlist follows: those checked ("collection"), none when none is."""
        return change_playlists(
            lambda: library.follow_collections(playlist_id, request.form.getlist("collection")),
            _("Playlist saved."), "playlist-" + playlist_id)

    @app.post("/playlists/<playlist_id>/explorer")
    def follow_explorer(playlist_id):
        """Set the museums and themes of Explorer that feed a playlist: those checked ("feed"), none when none is.
        The first works of those that are new are looked for at once."""
        def follow():
            before, feeds = library.get_playlist(playlist_id)["explorer"], posted_feeds()
            library.follow_explorer(playlist_id, feeds)
            new = [feed for feed in feeds if feed not in before]
            return queue_first_works(configs.load(), playlist_id, new) if new else None

        return change_playlists(follow, _("Playlist saved."), "playlist-" + playlist_id)

    def play_switch(source):
        """Switch My selection, Discovery or a playlist on or off for the household, then return to where "back" says."""
        on = bool(request.form.get("on"))
        back = request.form.get("back", "playlists")
        try:
            playlists.switch(displays.configs, library, source, on)
        except ValueError as error:
            flash(str(error), "error")
        else:
            if source == playlists.DISCOVERY:
                flash(_("Discovery switched on.") if on else _("Discovery switched off."), "success")
            else:
                flash(_("Playlist switched on.") if on else _("Playlist switched off."), "success")
        if back == "schedule":
            return redirect(url_for("tv_schedule", _anchor="rest-of-time"))
        return redirect(url_for("household" if back == "household" else "playlists_page"))

    @app.post("/playlists/selection/plays")
    def switch_selection():
        return play_switch(playlists.SELECTION)

    @app.post("/playlists/<playlist_id>/plays")
    def switch_playlist(playlist_id):
        return play_switch(playlist_id)

    @app.post("/playlists/<playlist_id>/delete")
    def delete_playlist(playlist_id):
        def delete():
            library.delete_playlist(playlist_id)
            playlists.forget(displays.configs, playlist_id)

        return change_playlists(delete, _("Playlist deleted."))

    @app.post("/playlists/<playlist_id>/remove")
    def remove_from_playlist(playlist_id):
        return change_playlists(
            lambda: library.remove_from_playlist(playlist_id, request.form.get("artwork", "")),
            _("Removed from the playlist."), "playlist-" + playlist_id)

    @app.post("/playlists/works")
    def add_to_playlist():
        """Put the works checked in My selection ("artwork") or in Find art and Explorer ("work") in a new playlist
        ("do" = "create", "playlist_name") or in one that exists ("playlist"). Search results are imported
        first, and filed in the collection chosen with them (collection_into)."""
        found = request.form.get("back") in FOUND_PAGES
        works = checked_works() if found else request.form.getlist("artwork")
        endpoint, values = back_page()
        if not found and endpoint != "artwork_page":
            endpoint = "gallery"
        sheet = endpoint == "artwork_page"

        def back(**more):
            kept = kept_checks(works) if found else {} if sheet else checked_values(works) or {"choose": "1"}
            if found and not works:
                kept = {"choose": "1"}
            return redirect(url_for(endpoint, **values, **kept, **more))

        if not works:
            flash(_("Check at least one work."), "error")
            return back()
        created = request.form.get("do") == "create"
        into = collection = ""
        try:
            if found:
                into, collection = collection_into()
                values["into"] = into or None
            playlist_id = (library.add_playlist(request.form.get("playlist_name", "")) if created
                           else library.get_playlist(request.form.get("playlist", ""))["id"])
        except ValueError as error:
            flash(str(error), "error")
            return back()
        if not found:
            library.add_to_playlist(playlist_id, works)
            if created:
                playlists.switch(displays.configs, library, playlist_id, True)
            flash(_("Playlist created.") if created else _("Added to the playlist."), "success")
            return back()  # from Your artwork the works stay checked: filing can follow
        screen = g.screen
        shelf = screen.library  # not `library`: that one needs the request, and the job runs after it

        def import_into(source, object_id):
            shelf.add_to_playlist(playlist_id, [import_filed(screen, into, source, object_id)])

        owned = owned_ids(shelf, works)
        if found and len(owned) == len(works):  # nothing to download: no job
            shelf.add_to_playlist(playlist_id, owned)
            if into:
                shelf.add_to_collection(into, owned)
            if created:
                playlists.switch(displays.configs, library, playlist_id, True)
            flash(_("Playlist created.") if created else _("Added to the playlist."), "success")
            return back()
        job = import_job(screen.id, screen.configs.load().tv_name, works, import_into,
                         into=(playlist_id, *([into] if into else [])), collection=collection)
        try:
            job, added = jobs.submit(job)
        except QueueFull as error:
            if created:
                library.delete_playlist(playlist_id)
            flash(str(error), "error")
            return back()
        if created:
            playlists.switch(displays.configs, library, playlist_id, True)
        if not job.finished:
            said = (_("Queued: %(label)s", label=job.label) if added
                    else _("Already queued: %(label)s", label=job.label))
            flash(said, "info queued")
        return redirect(url_for(endpoint, job=job.id, **values))  # the choice is over

    @app.get("/discover")
    def discover():
        cfg = configs.load()
        enabled = [key for key in cfg.art.sources if providers.usable(key)]  # no key, no search
        # The household's content filter, unless this search chose its own: then it stays in the address.
        household = household_content(cfg)
        try:
            filters = SearchFilters.from_args(request.args, household)
            toggle = request.args.get("toggle")
            changed = filters.toggled(toggle) if toggle else None
            page = max(1, min(MAX_SEARCH_PAGE, int(request.args.get("page", "1"))))
        except ValueError:
            abort(400)
        if any(key not in enabled for key in filters.museums):
            abort(400, _("That museum is not enabled"))
        view = request.args.get("view")
        view = view if view in RESULT_VIEWS else RESULT_VIEWS[0]
        filing = into_choice()
        # How the results show, and the collection chosen for the added works: kept in every link.
        shape = {**({"view": view} if view != RESULT_VIEWS[0] else {}),
                 **({"into": filing["into"]} if filing["into"] else {})}
        if changed:
            # A filter's button: open the address that says the new filters, from the first page.
            tv = {"tv": request.args["tv"]} if "tv" in request.args else {}
            return redirect(url_for("discover", focus=toggle, **tv, **shape,
                                    **changed.narrowed(enabled).to_args(household)))
        filters = filters.narrowed(enabled)
        reveal = request.args.get("reveal") == "1"
        found, unavailable = Results([], {}, None), ""
        if filters.query:
            found = app.extensions["searcher"].page(filters, enabled, page, reveal=reveal)
        failed = {key: unavailable_reason(found.errors[key]) for key, state in found.status.items()
                  if state == UNAVAILABLE}
        if failed and len(failed) == len(found.status):
            unavailable = next(iter(failed.values()))
        asked = filters.sources(enabled)
        values = filters.to_args(household)
        removable = ("museums", "types", "era", "period", "artist", "orientation", "uhd")
        if filters.content != household:
            removable += ("content",)
        remove = {name: url_for("discover", **shape, **filters.without(name, household).to_args(household))
                  for name in removable}
        values = {**values, **shape, **({"reveal": "1"} if reveal else {})}
        owned = {(art["source"], art["source_id"]) for art in library.all() if art["kind"] == "selection"}
        job = jobs.get(request.args.get("job", "")) if "job" in request.args else None
        return render_template(
            "discover.html",
            saved=saved_searches(enabled, household, shape),
            results=found.items,
            filters=filters,
            # What the phone's filter button counts: one per chip that narrows, as its cross takes it off.
            active_filters=sum((bool(filters.museums), bool(filters.types), filters.era is not None,
                                filters.date_begin is not None or filters.date_end is not None, filters.artist,
                                filters.uhd, filters.orientation is not None, filters.content != household)),
            museums=museum_choices(enabled),
            values=values,
            remove=remove,
            clear=url_for("discover", q=filters.query or None, **shape),
            view=view,
            views=[(key, label, url_for("discover", **{**values, "view": key if key != RESULT_VIEWS[0] else None},
                                        page=page if page > 1 else None))
                   for key, label in zip(RESULT_VIEWS, (_("Grid"), _("Mosaic"), _("List")), strict=True)],
            owned=owned,
            playlists=library.playlists(),
            **filing,
            importing=job.public() if job and job.progress and not job.finished else None,
            answers=[(key, providers.PROVIDERS[key], state, sum(art["source"] == key for art in found.items))
                     for key, state in found.status.items()],
            focus=request.args.get("focus", ""),
            page=page,
            unavailable=unavailable,
            failed={} if unavailable else failed,
            slow=[providers.PROVIDERS[key] for key, state in found.status.items() if state == PARTIAL],
            collection_url=providers.COLLECTIONS[asked[0]] if len(asked) == 1 else None,
            more_collections=any(key not in enabled for key in providers.PROVIDERS),
            has_more=found.cursor is not None and page < MAX_SEARCH_PAGE,
            hidden=found.hidden,
            searched=found.terms,
            exact_values=dict(values, exact="1"),
            reveal=reveal,
            holds=artwork_holds(),
            kept=set(request.args.getlist("work")),
            # "Choose" without JavaScript, or the works an error left chosen.
            choosing="choose" in request.args or "work" in request.args,
            proxied={key for key, adapter in providers.ADAPTERS.items() if getattr(adapter, "THUMB_HOSTS", None)},
        )

    @app.get("/explorer")
    def explorer():
        """Browse the local catalogue by museum, category or theme ("collection" in the code). Nothing here asks a museum: a page that
        is not filled yet says so. ?part=works gives one page of works alone, for the scroll (app.js)."""
        cfg = configs.load()
        catalogue = app.extensions["explorer"].catalogue
        enabled = [key for key in EXPLORER_MUSEUMS if key in cfg.art.sources]
        by = request.args.get("by", "museum")
        names = {"museum": {key: providers.PROVIDERS[key] for key in enabled},
                 "category": explorer_labels.CATEGORIES, "collection": explorer_labels.COLLECTIONS}
        if by not in names:
            abort(400)
        chosen, epoch = request.args.get(by, ""), request.args.get("epoch", "")
        source, _colon, department = request.args.get("department", "").partition(":")
        try:
            page = max(1, int(request.args.get("page", "1")))
        except ValueError:
            abort(400)
        if (chosen and chosen not in names[by] or epoch and epoch not in explorer_labels.EPOCHS
                or source and source not in enabled or page > 10_000):
            abort(400)
        content = household_content(cfg)
        shared = {"by": by, "chosen": chosen, "tabs": [("museum", _("By museum")), ("category", _("By category")),
                                                       ("collection", _("Themes"))],
                  "more_museums": any(key not in enabled for key in EXPLORER_MUSEUMS),
                  "fill": None if demo else explorer_filling(cfg, catalogue, enabled)}
        try:
            if not chosen:
                return render_template("explorer.html", **shared, holds=artwork_holds(),
                                       tiles=catalogue.tiles(by, names[by], content=content, sources=enabled))
            scope = {"content": content, "category": chosen if by == "category" else None,
                     "collection": chosen if by == "collection" else None,
                     "sources": [chosen] if by == "museum" else enabled}
            narrow = {"epoch": epoch or None, "department": department or None}
            within = {**scope, "sources": [source]} if source and by != "museum" else scope
            if source and by == "museum" and source != chosen:
                abort(400)
            works = catalogue.browse(**within, **narrow, offset=(page - 1) * EXPLORER_PAGE)
            total = catalogue.count(**within, **narrow)
            part = request.args.get("part") == "works"
            # The epochs of one museum's department, the departments of every museum.
            epochs = departments = {}
            if not part:
                epochs = catalogue.narrowing(**within, **narrow)[0]
                departments = catalogue.narrowing(**scope, **narrow)[1]
        except sqlite3.Error as error:
            app.logger.warning("The Explorer catalogue could not be read: %s", failure(error))
            return render_template("explorer.html", **{**shared, "chosen": ""}, holds=artwork_holds(), tiles=[],
                                   unreadable=True), 503
        filing = into_choice()
        values = {**{key: request.args[key] for key in EXPLORER_FILTERS if request.args.get(key)},
                  **({"into": filing["into"]} if filing["into"] else {})}
        owned = {(art["source"], art["source_id"]) for art in library.all() if art["kind"] == "selection"}
        shown = {"works": works, "values": values, "page": page, "owned": owned,
                 "kept": set(request.args.getlist("work")), "has_more": page * EXPLORER_PAGE < total,
                 # "Choose" without JavaScript, or the works an error left chosen.
                 "choosing": "choose" in request.args or "work" in request.args}
        if part:
            return render_template("_explorer_works.html", **shown)
        groups = []
        for key, found in departments.items():
            largest = list(found.items())[:MAX_DEPARTMENTS]
            if key == source and department in found and department not in dict(largest):
                largest.append((department, found[department]))
            groups.append((providers.PROVIDERS[key], [(f"{key}:{name}", name, count) for name, count in largest]))
        return render_template(
            "explorer.html", **shared, **shown, total=total, name=names[by][chosen], holds=artwork_holds(),
            playlists=library.playlists(), departments=groups, **filing,
            epochs=[(key, explorer_labels.epoch(key, chosen), count) for key, count in epochs.items()],
        )

    def explorer_filling(cfg, catalogue, enabled):
        """What the page shows of the filling: a series and its progress, the night or neither, then how each
        museum is doing and, after a series, what it brought."""
        filler = app.extensions["explorer"]
        series, museums = filler.series, []
        try:
            for key, (state, retry_at) in filler.states(enabled).items():
                at = None if retry_at is None else format_time(
                    datetime.fromtimestamp(retry_at, ZoneInfo(cfg.timezone)), "short", rebase=False)
                museums.append({"key": key, "name": providers.PROVIDERS[key], "state": state, "at": at,
                                "count": catalogue.count(content=household_content(cfg), sources=[key])})
        except (sqlite3.Error, OSError) as error:
            app.logger.warning("The Explorer catalogue could not be read: %s", failure(error))
        if series is None:
            values = {key: request.args[key] for key in (*EXPLORER_FILTERS, "into") if request.args.get(key)}
            return {"running": False, "night": filler.night(), "action": url_for("explorer_fill", **values),
                    "museums": museums, "report": filler.report}
        return {"running": True, "done": sum(series.values()), "total": EXPLORER_SERIES * len(series),
                "museums": museums}

    @app.post("/explorer/fill")
    def explorer_fill():
        """Start a series of the filler by day ("Fill now"); nothing when one runs, or at night."""
        if demo:  # its filler's thread is not started, and it asks no museum
            abort(404)
        app.extensions["explorer"].fill_now()
        endpoint, values = back_page()
        return redirect(url_for(endpoint, **values))

    @app.get("/explorer/thumb/<source>/<source_id>.webp")
    def explorer_thumb(source, source_id):
        """A thumbnail of the local catalogue. One that is missing is never fetched here."""
        try:
            path = app.extensions["explorer"].catalogue.thumb_path(source, source_id)
        except ValueError:
            abort(404)
        if not path.is_file():
            abort(404)
        g.cache_control = "private, max-age=86400"
        return send_file(path, mimetype="image/webp")

    def checked_works():
        """The works a form of Find art or Explorer names, as (source, source_id): the one of a card's button ("only"),
        else every checked one ("work", each "source:id"). 400 for a name that is not one."""
        names = request.form.getlist("only") or request.form.getlist("work")
        works = list(dict.fromkeys(tuple(name.partition(":")[::2]) for name in names))
        if len(works) > MAX_IMPORT or not all(source and ident and len(ident) <= 300 for source, ident in works):
            abort(400)
        return works

    def kept_checks(works):
        """The address values that keep ``works`` chosen after an action that failed ("work", each "source:id")."""
        return {"work": [f"{source}:{ident}" for source, ident in works]}

    def import_work(screen, source, object_id):
        """Add one search result to Your artwork, checked again here. Returns its ID. It needs no request:
        a bulk import runs it in the background."""
        if source not in screen.configs.load().art.sources or not providers.usable(source):
            raise ValueError("Museum is not enabled")
        return providers.import_artwork(screen.library, source, object_id)

    def owned_ids(shelf, works):
        """The IDs of the ``works``, as (source, source_id), that are in Your artwork already."""
        found = (shelf.find(source, object_id) for source, object_id in works)
        return [art_id for art_id in found if art_id and shelf.get(art_id)["kind"] == "selection"]

    def import_filed(screen, into, source, object_id):
        """import_work, then file the work in the collection ``into``, if there is one. Returns the work's ID.
        A work of Your artwork is not downloaded again."""
        owned = owned_ids(screen.library, [(source, object_id)])
        art_id = owned[0] if owned else import_work(screen, source, object_id)
        if into:
            screen.library.add_to_collection(into, [art_id])
        return art_id

    def import_found(work=None, into=""):
        """Add the search result ``work``, by default the one the form names ("source", "source_id"),
        to Your artwork and to the collection ``into``, if any. Returns its ID."""
        source, object_id = work or (request.form.get("source"), request.form.get("source_id", ""))
        return import_filed(g.screen, into, source, object_id)

    @app.post("/import")
    def import_image():
        """Add one search result at once ("source", "source_id"), or queue the works checked in Find art or
        Explorer, to file in the collection chosen with them (collection_into)."""
        if "source" in request.form:
            return operation(import_found)
        works = checked_works()
        endpoint, values = back_page()
        if not works:
            flash(_("Check at least one work."), "error")
            return redirect(url_for(endpoint, **values, **({"choose": "1"} if endpoint in FOUND_PAGES else {})))
        kept = kept_checks(works) if endpoint in FOUND_PAGES else {}
        try:
            into, collection = collection_into()
        except ValueError as error:
            flash(str(error), "error")
            return redirect(url_for(endpoint, **values, **kept))
        if endpoint in FOUND_PAGES:
            values["into"] = into or None
        screen = g.screen
        owned = owned_ids(screen.library, works)
        if into and len(owned) == len(works):  # they are here already: only filed, without a job
            added = screen.library.add_to_collection(into, owned)
            flash(ngettext("%(num)s work filed in %(name)s.", "%(num)s works filed in %(name)s.", added, name=collection)
                  if added else _("Already in %(name)s.", name=collection), "success")
            return redirect(url_for(endpoint, **values))
        job = import_job(screen.id, screen.configs.load().tv_name, works, partial(import_filed, screen, into),
                         into=(into,) if into else (), collection=collection)
        try:
            job, added = jobs.submit(job)
        except QueueFull as error:
            flash(str(error), "error")
            return redirect(url_for(endpoint, **values, **kept))
        if not job.finished:
            said = _("Queued: %(label)s", label=job.label) if added else _("Already queued: %(label)s", label=job.label)
            flash(said, "info queued")
        return redirect(url_for(endpoint, job=job.id, **values))  # the choice is over: only an error keeps it

    @app.post("/screen/show-playlist")
    def show_playlist():
        """"Show on TV" for a playlist, as POST /api/v1/show does with "playlist" and artMode: every change of work on
        the TV takes one of its works until the hold ends. The form names the playlist ("playlist"), the TV
        ("tv", by default the one in the address), how long to hold ("hold", as show_app) and the page to go back to."""
        screen = api_web.find_screen(request.form.get("tv", g.screen.id))
        if screen is None:
            abort(404, UNKNOWN_TV)
        endpoint, values = back_page()
        hold = request.form.get("hold", "next-change")
        try:
            job = api_web.queue_playlist(screen, request.form.get("playlist", ""),
                                         hold if hold in api_web.HOLDS else "next-change", True, place="artwork")
        except ValueError as error:  # an unknown or empty playlist, or a full queue
            flash(str(error), "error")
            return redirect(url_for(endpoint, **values))
        if not job.finished:
            flash(_("Queued: %(label)s", label=job.label), "info queued")
        return redirect(url_for(endpoint, job=job.id, **values))

    @app.post("/screen/show-artwork")
    def show_artwork():
        """"Show on TV": one artwork on one TV now, as POST /api/v1/show does with artMode.

        The form names the artwork ("artwork"), or a search result to add first ("source", "source_id", or
        the one work checked in Find art), the TV ("tv", by default the one in the address) and how long to hold it ("hold", as show_app).
        """
        screen = api_web.find_screen(request.form.get("tv", g.screen.id))
        if screen is None:
            abort(404, UNKNOWN_TV)
        endpoint, values = back_page()
        found = {"id": request.form.get("artwork", "")}
        works = checked_works()
        if len(works) > 1 or not works and request.form.get("back") in FOUND_PAGES and "source" not in request.form:
            flash(_("Check one work to show it on a TV."), "error")
            return redirect(url_for(endpoint, **values))
        if works or "source" in request.form:
            try:
                into, _name = collection_into()
            except ValueError as error:
                flash(str(error), "error")
                return redirect(url_for(endpoint, **values))
            if endpoint in FOUND_PAGES:
                values["into"] = into or None
            text, category = saved(lambda: found.update(id=import_found(*works, into=into)), request.endpoint)
            if category != "success":
                flash(str(text), category)
                return redirect(url_for(endpoint, **values))
        hold = request.form.get("hold", "next-change")
        try:
            job = api_web.queue_artwork(screen, found["id"], hold if hold in api_web.HOLDS else "next-change",
                                        True, place="artwork")
        except ValueError as error:  # an unknown artwork, or a full queue
            flash(str(error), "error")
            return redirect(url_for(endpoint, **values))
        if not job.finished:
            flash(_("Queued: %(label)s", label=job.label), "info queued")
        return redirect(url_for(endpoint, job=job.id, **values))

    # The radio "More like this" (radio.py): its form, then its buttons on the TV's page.

    def radio_start(source):
        """The work a radio starts from, named by "artwork" (an ID of Your artwork) or "work" (Explorer's
        "source:id") in the address or the form, as (work, its picture's address). 404 for an unknown one."""
        if "work" not in source:
            try:
                start = library.get(source.get("artwork", ""))
            except ValueError:
                abort(404)
            return start, url_for("artwork_image", art_id=start["id"], variant="thumb")
        museum, _colon, ident = source["work"].partition(":")
        start = None
        if museum in configs.load().art.sources:
            try:
                start = app.extensions["explorer"].catalogue.get(museum, ident)
            except sqlite3.Error as error:
                app.logger.warning("The Explorer catalogue could not be read: %s", failure(error))
        if start is None:
            abort(404)
        return start, url_for("explorer_thumb", source=museum, source_id=ident)

    def radio_page(source, *, error="", code=200):
        """The form of "More like this". After an error, ``source`` is the posted form and its choices show again."""
        start, picture = radio_start(source)
        posted = code != 200
        came = urlsplit(request.referrer or "")
        back = source.get("cancel", "") if posted else (
            f"{came.path}?{came.query}" if came.netloc == request.host and came.path != request.path else "")
        offers = [{"tag": tag, "text": similar.tag_text(tag, start["artist"] or ""),
                   "on": tag in source.getlist("tag") if posted else on}
                  for tag, on in radio.tags(start, app.extensions["explorer"].catalogue)]
        return render_template(
            "radio.html", start=start, picture=picture, offers=offers, error=error,
            by=", ".join(filter(None, (start["title"], start["artist"], str(start["year"] or "")))),
            named={key: source[key] for key in ("artwork", "work") if key in source},
            every=source.get("every", str(radio.EVERY[0])), until=source.get("until", radio.ENDS[0]),
            chosen_tv=source.get("tv", g.screen.id), cancel=safe_next(back) if back else url_for("tv_overview")), code

    @app.get("/radio")
    def radio_form():
        """What a radio starts from and looks for, to choose before it starts. app.js opens it as a dialog."""
        return radio_page(request.args)

    @app.post("/radio")
    def launch_radio():
        """Start the radio on the TV chosen ("tv"), with the labels kept ("tag"), a new work "every" 15 or 60 minutes,
        "until" one of radio.ENDS. The first work is looked for in the job."""
        screen = api_web.find_screen(request.form.get("tv", g.screen.id))
        if screen is None:
            abort(404, UNKNOWN_TV)
        every, until = request.form.get("every", ""), request.form.get("until", "")
        if every not in map(str, radio.EVERY) or until not in radio.ENDS:
            abort(400)
        start, _picture = radio_start(request.form)
        try:
            job = api_web.queue_radio(screen, start, True, kept=request.form.getlist("tag"), every=int(every), until=until,
                                      place="artwork")
        except QueueFull as error:
            return radio_page(request.form, error=str(error), code=409)
        except ValueError as error:  # no label is kept, or the work has none
            return radio_page(request.form, error=str(error), code=400)
        if not job.finished:
            flash(_("Looking for a first work…"), "info queued")
        return redirect(url_for("tv_overview", tv=screen.id, view="tv", job=job.id))

    def radio_next(screen):
        """What the job of a radio's next work is made of, for the page and the API: (label, key, run)."""
        searcher, catalogue = app.extensions["searcher"], app.extensions["explorer"].catalogue
        name = screen.configs.load().tv_name
        send = delivery_run(screen.controller, lambda ctl: ctl.next_in_radio(searcher, catalogue), "next_in_radio")

        def run():
            text, category, extra = send()
            if extra["result"] in {"same-image", "unchanged"}:
                return (lazy_gettext("No other work is ready yet. Try again in a few minutes."), "info",
                        {**extra, "result": "not-ready"})
            return *change_words(name, extra["result"], text, category), extra
        return lazy_gettext("Next work of the radio"), ("radio-next",), run

    def queue_radio_next(screen):
        """Queue the radio's next work for a request without a page (api_web.py). Returns the job; raises QueueFull."""
        label, key, run = radio_next(screen)
        return jobs.submit(Job(screen.id, screen.configs.load().tv_name, label, (screen.id, *key), run=run,
                               controller=screen.controller, staged=True, place="artwork"))[0]
    app.extensions["queue_radio_next"] = queue_radio_next

    @app.post("/screen/radio/next")
    def next_in_radio():
        """The radio's next work, now."""
        return queue(*radio_next(g.screen), staged=True, place="artwork")

    @app.post("/screen/radio/playlist")
    def radio_playlist():
        """Make the radio a playlist, or add the works kept since to the one it became."""
        try:
            playlist_id = g.screen.controller.radio_playlist()
            flash(_("Playlist ready: %(name)s. It holds the works you kept and goes on filling in the same spirit.",
                    name=library.get_playlist(playlist_id)["name"]), "success")
        except radio.NoRadio:
            flash(_("The radio is already over. Nothing was done."), "info")
        except ValueError as error:
            flash(str(error), "error")
        return now_page()

    def settings_app(app_id, available=None):
        """The installed layout whose page this request is for. 404 for another ID, or for a TV with a custom website."""
        chosen = apps.find(app_id, available)
        if configs.load().site.path or chosen is None:
            abort(404)
        return chosen

    @app.get("/site/settings")
    def site_settings():
        """The older layout settings URL (/site/settings?app=<id>, or the first layout's without ?app=)."""
        available = apps.installed()
        chosen = apps.find(request.args.get("app"), available) if request.args.get("app") else (available[0] if available else None)
        if chosen is None:
            abort(404)
        # Without ?app= the target is the first layout, which changes when layouts change: not a permanent move.
        return redirect(url_for("app_page", app_id=chosen.id), 301 if request.args.get("app") else 302)

    # Shown under the settings card when its form was drawn for an older version of the layout.
    APP_STALE = lazy_gettext("This layout changed after the page opened. Here are its latest settings. "
                             "Make your change again if you still need it.")

    def app_usage(chosen, available=None):
        """Every TV, whether its schedule shows the layout and where (its blocks' words),
        its values for the layout's per-TV options, and whether the layout's last refresh failed there."""
        available = apps.installed() if available is None else available
        rows = []
        for item in displays.items():
            screen = displays.get(item["id"])
            cfg = screen.configs.load()
            used = apps.uses(cfg, chosen, available)
            places = block_places(cfg.app_schedule.week, chosen.id) if used else []
            health = rotation.Rotation(screen.library, cfg.tv.identity).health()
            failed, fine = failing_apps(health, [chosen]) if used else ([], [])
            rows.append({"id": item["id"], "name": item["name"], "used": used, "places": places,
                         "custom_site": bool(cfg.site.path), "failed": failed[0][1] if failed else None,
                         "refreshed": bool(fine),
                         "values": site.display_settings(cfg, screen.library, chosen) or {}})
        return rows

    def app_state(chosen, usage, missing=None):
        """A layout's state for the Layouts list and its page, with the words that explain it.

        "tone" is "setup" (a private setting is empty), "failing" (its last refresh failed on a TV that
        shows it), "unused" (no TV shows it), "waiting" (no TV has refreshed it yet) or "ok".
        "missing_keys" names the empty settings.
        """
        missing = missing_secrets(chosen, root) if missing is None else missing
        failing = [row for row in usage if row["failed"]]
        used = [row for row in usage if row["used"]]
        state = {"missing_keys": [item.key for item in missing], "text": "", "failing": failing}
        if missing:
            return {**state, "tone": "setup", "word": _("Needs setup"), "text": setup_text(chosen, missing)}
        if failing:
            names = names_text(row["name"] for row in failing)
            error = (failing[0]["failed"].last_error or "").rstrip(".")
            text = _("%(name)s could not refresh on %(tvs)s.", name=layout_text(chosen.id, chosen.name), tvs=names)
            return {**state, "tone": "failing", "word": _("Not refreshing"),
                    "text": text + (f" {error}." if error else "")}
        if not used:
            return {**state, "tone": "unused", "word": _("Not on a TV"), "text": _("Use it on a TV from its page.")}
        if not any(row["refreshed"] for row in used):
            return {**state, "tone": "waiting", "word": _("Not refreshed yet")}
        return {**state, "tone": "ok", "word": pgettext("layout state", "Working")}

    @app.route("/apps", methods=["GET", "POST"], defaults={"rest": ""})
    @app.route("/apps/<path:rest>", methods=["GET", "POST"])
    def old_layouts_url(rest):
        """The older /apps URLs. Layouts now live under /layouts. A 308 keeps the method and the form,
        so an open page's POST still saves. Sign-in and CSRF checks run before this, as on every page."""
        target = "/layouts" + (f"/{quote(rest)}" if rest else "")
        if request.query_string:
            target += "?" + request.query_string.decode("ascii", "replace")
        return redirect(target, 308)

    @app.get("/layouts")
    def apps_index():
        """Every installed layout: whether it needs setup or fails, the TVs that show it, and where it came from."""
        cfg = configs.load()
        if cfg.site.path:
            abort(404)
        available = apps.installed()
        rows = []
        for chosen in available:
            usage = app_usage(chosen, available)
            rows.append({"app": chosen, "state": app_state(chosen, usage), "source": app_source(chosen),
                         "on": [row for row in usage if row["used"]]})
        return render_template("apps.html", rows=rows)

    def app_page_view(chosen, edit=None, code=200):
        """One layout's page. `edit` is {"card", "values", "error"}: the posted values and one plain sentence."""
        available = apps.installed()
        store = chosen.store(root)
        manifest = store.manifest()
        public, configured = store.public_values(manifest)
        usage = app_usage(chosen, available)
        errors = {}
        if edit:
            errors[edit["card"]] = edit["error"]
            if edit["card"] == "settings":
                public = {**public, **edit["values"]}
        preview = configs.root / "screen-preview.jpg"
        revision = hashlib.sha256(preview.read_bytes()).hexdigest() if preview.exists() else ""
        if revision and g.screen.controller.preview_app(revision) != chosen.id:
            revision = ""  # the saved preview shows another layout
        cfg = configs.load()
        here = next(row for row in usage if row["id"] == g.screen.id)
        refresh = displays.configs.load().site.refresh_minutes
        presets = []
        for preset in manifest.presets:
            choice = preset_choice(preset, public)
            needs = preset.options[choice].refresh_minutes if choice is not None else None
            presets.append({"preset": preset, "choice": choice, "refresh": refresh,
                            "needs": needs if needs and refresh > needs else None})
        return render_template(
            "site-settings.html", presets=presets, tr=partial(layout_text, manifest.id),
            manifest=manifest, manifest_token=store.fingerprint(manifest),
            values=public, configured=configured, app_id=chosen.id, errors=errors,
            usage=usage, state=app_state(chosen, usage), source=app_source(chosen),
            here=here, preview_revision=revision, options_token=options_fingerprint(chosen.manifest),
            can_show=bool(demo or library.state("tv_status", {}).get("paired")) and not cfg.site.path,
            many_apps=len(available) > 1,
        ), code

    @app.get("/layouts/<app_id>")
    def app_page(app_id):
        """One installed layout's page: its settings, shared by every TV, the TVs that show it, its options on
        each TV and a preview on this TV."""
        return app_page_view(settings_app(app_id))

    def posted_settings(manifest, form):
        """The posted values of the settings card, to draw it again after an error. Private values never return."""
        values = {}
        for item in manifest.settings:
            if item.type == "checkbox":
                values[item.key] = item.key in form
            elif item.type not in ("secret", "list") and item.key in form:
                values[item.key] = form[item.key][:4096]
        return values

    @app.post("/layouts/<app_id>")
    def save_app(app_id):
        if not configs.load().site.path and apps.find(app_id) is None:
            # An open page of a layout that was removed since: say so instead of a bare 404.
            flash(_("This layout is no longer installed."), "error")
            return redirect(url_for("apps_index"))
        chosen = settings_app(app_id)
        store = chosen.store(root)
        manifest = store.manifest()
        if manifest is None or request.form.get("manifest") != store.fingerprint(manifest):
            flash(str(APP_STALE), "card-settings:error")
            return redirect(url_for("app_page", app_id=chosen.id, _anchor="settings"))
        form = apply_presets(manifest, request.form)

        def change(form):
            if any(key.startswith("clear_") and form.get(key[6:]) for key in form):
                raise CardError(_("Choose Replace or Remove, not both."))
            try:
                store.update(form)
            except ValueError as error:
                if str(error).startswith("Site changed"):
                    raise CardError(str(APP_STALE)) from error
                if "size limit" in str(error):
                    raise CardError(_("These settings are too long to save. Shorten a list or a text field.")) from error
                if "settings item" in str(error):
                    raise CardError(
                        _("A list on this page changed. Reload the page, then make your change again.")) from error
                raise
        def message():
            if not any(row["used"] for row in app_usage(chosen, apps.installed())):
                return _("Saved.")
            minutes = displays.configs.load().site.refresh_minutes
            return _("Saved. TVs that show %(name)s change at their next update, within %(duration)s.",
                     name=layout_text(chosen.id, chosen.name), duration=duration(minutes * 60))
        return save_card(change, lambda edit, code: app_page_view(chosen, edit, code), "settings",
                         posted_settings(manifest, form), form, endpoint="app_page", url_values={"app_id": chosen.id},
                         message=message)

    @app.post("/layouts/<app_id>/refresh")
    def app_refresh(app_id):
        """Make the household refresh as short as the layout's preset needs, such as a photo every 5 minutes."""
        chosen = settings_app(app_id)
        raw_value = request.form.get("minutes", "")
        minutes = int(raw_value) if re.fullmatch(r"[0-9]{1,4}", raw_value) else 0  # ASCII digits only
        if minutes not in REFRESH_CHOICES:
            abort(400)
        displays.configs.mutate(lambda raw: raw["site"].update(refresh_minutes=minutes))
        flash(refresh_saved(minutes), "card-settings:success")
        return redirect(url_for("app_page", app_id=chosen.id, _anchor="settings"))

    @app.post("/site/settings")
    def save_site_settings():
        """The older form of a layout's settings: it posts to /site/settings?app=<id>."""
        available = apps.installed()
        app_id = request.args.get("app") or (available[0].id if available else "")
        chosen = settings_app(app_id, available)
        text, category = saved(lambda: chosen.store(root).update(request.form), request.endpoint)
        flash(str(text), category)
        return redirect(url_for("app_page", app_id=chosen.id))

    @app.post("/site/tv-settings")
    def save_app_tv_settings():
        """The layout's options on each TV. Any TV may save them, also one whose schedule does not show the layout yet."""
        available = apps.usable(configs.load())
        if not available:
            abort(404)
        # The form names its layout by manifest ID; the first layout's form always did.
        chosen = apps.find(request.form.get("manifest", ""), available)
        if chosen is None:
            flash(_("The installed layout changed. Reload the page."), "error")
            return redirect(url_for("tv_overview"))
        known = {item["id"] for item in displays.items()}
        posted = request.form.getlist("tvs")

        def save(form):
            if form.get("options") != options_fingerprint(chosen.manifest):
                raise StaleForm("on-each-tv", OPTIONS_STALE)
            if any(tv not in known for tv in posted):
                raise CardError(_("A TV on this page was removed. Reload the page, then make your change again."))
            scopes = {item.scope for item in available}
            for tv in dict.fromkeys(posted):
                values = {item.key: f"tv.{tv}.{item.key}" in form for item in chosen.manifest.display_settings}

                def update(raw, values=values):
                    # Keep only installed layouts' values, so old layout scopes don't pile up.
                    kept = {scope: stored for scope, stored in raw["app_settings"].items() if scope in scopes}
                    raw["app_settings"] = {**kept, chosen.scope: values}
                displays.get(tv).configs.mutate(update)
        return save_card(save, lambda edit, code: app_page_view(chosen, edit, code), "on-each-tv", {},
                         request.form, endpoint="app_page", anchor="on-each-tv", url_values={"app_id": chosen.id})

    def delivery_note(fn, name, library=None):
        """Run a send, refresh or wake and return its result text and category."""
        try:
            result = fn()
        except WakeError as error:
            messages = {
                "unpaired": lazy_gettext("Pair this TV in TV settings before waking it."),
                "missing-mac": lazy_gettext("Add this TV’s MAC address in TV settings to use the wake signal."),
                "network": lazy_gettext("The server could not send the network wake packet. Check its network "
                                        "connection."),
                "state-unknown": lazy_gettext("Wake packets were sent, but the TV still has not confirmed its viewing "
                                              "state. Check IP Remote and Power On with Mobile on the TV, then "
                                              "try again."),
                "not-confirmed": lazy_gettext("Wake packets were sent, but the TV did not enter Art Mode. Check "
                                              "Power On with Mobile and the TV’s MAC address in TV settings."),
            }
            return messages.get(str(error), lazy_gettext("The wake request could not be confirmed. Check the TV’s "
                                                         "network settings.")), "error"
        except artwork.NothingToDiscover:
            return lazy_gettext("Discovery found no work, and My selection is empty. Add artwork first."), "error"
        except api_web.NotImported as error:
            return error.text, "error"
        except radio.NothingClose as error:  # its own text was written outside the page's language
            return {"catalogue": lazy_gettext("Explore has no work to offer yet."),
                    "failed": lazy_gettext("A museum did not answer. Try again in a few minutes."),
                    }.get(error.miss, lazy_gettext("Nothing new is close to this work for now.")), "error"
        except radio.NoRadio:
            return lazy_gettext("The radio is already over. Nothing was done."), "info", SKIPPED
        except WebsitePending:
            return lazy_gettext("The layout is preparing data. The scheduled update will retry "
                                "automatically."), "info"
        except Exception as error:
            app.logger.warning("%s failed: %s", name, failure(error))
            return lazy_gettext("The TV update failed. Check that the TV is reachable and in Art Mode."), "error"
        return delivery_text(result, library)

    def delivery_text(result, library=None):
        if result == "room-empty" or result == "blanked" and sensor_blanked(library):
            # Sensor control's blank, not a test: no Undo blank hint.
            if room_dark(library):
                return lazy_gettext("The room is dark, so the screen stays blank. It comes back when the light is on "
                                    "and someone is there."), "info", SKIPPED
            return lazy_gettext("The room is empty, so the screen is blank. Art Frames did not send the "
                                "image."), "info", SKIPPED
        messages = {
                "published": lazy_gettext("The TV confirmed this artwork is selected."),
                # A forced update or a preview send skips bytes the TV confirms it already shows.
                "same-image": lazy_gettext("The TV already shows this exact image, so Art Frames did not upload "
                                           "it again."),
                "selected": lazy_gettext("The TV now shows the layout's stored image. Nothing new was made or "
                                         "uploaded."),
                "unconfirmed": lazy_gettext("The image was uploaded, but the TV did not confirm switching to it. "
                                            "Check TV to see its reported artwork."),
                "unpaired": lazy_gettext("Pair your TV in TV settings before sending an image."),
                "unknown": lazy_gettext("Could not confirm the TV’s viewing state. No image was sent. If the screen "
                                        "is asleep, use Wake TV, then show the preview again."),
                "watching": lazy_gettext("A TV programme is playing. Switch to Art Mode before sending an image."),
                "tv-mode": lazy_gettext("The TV stayed in TV mode, so nothing new is on screen."),
                "no-reply": lazy_gettext("The TV stopped replying, so Art Frames did not ask it to switch to Art "
                                         "Mode."),
                "asleep": lazy_gettext("The TV is asleep. Use Wake TV, then show the preview again."),
                "blanked": lazy_gettext("The screen is blanked for a test. Use Undo blank in Display settings, "
                                        "Tests. No image was sent."),
                "busy": lazy_gettext("Another update is running. Try again when it finishes."),
                "changed": lazy_gettext("The TV left Art Mode during the update. Its current viewing was preserved."),
                "no-preview": lazy_gettext("Make a preview first. Nothing was sent."),
                "preview-changed": lazy_gettext("The preview changed. Reload this page, then show it again."),
            }
        return (messages.get(result, lazy_gettext("The TV did not confirm an update.")),
                "success" if result in {"published", "same-image", "selected"} else "info",
                SKIPPED if result in NOTHING_DONE or result in UNCONFIRMED else {})

    def delivery_run(ctl, action, name, report=None):
        """A job's run for a send. Its record also keeps the delivery's result code, which the API reports."""
        def run():
            outcome = {"result": "failed"}

            def attempt():
                try:
                    outcome["result"] = action(ctl)
                except WebsitePending:
                    outcome["result"] = "pending"
                    raise
                except radio.NoRadio:
                    outcome["result"] = "no-radio"
                    raise
                except api_web.NotImported as error:
                    outcome["result"] = error.reason
                    raise
                except radio.NothingClose as error:
                    outcome["result"] = {"catalogue": "no-catalogue", "failed": "museum-failed"}.get(error.miss, "nothing-close")
                    raise
                return outcome["result"]

            text, category, *extra = delivery_note(attempt, name, ctl.library)
            return text, category, {**(extra[0] if extra else {}), **outcome, **(report or {})}
        return run

    def display_operation(label, key, action, endpoint="tv_overview", **options):
        run = delivery_run(g.screen.controller, action, request.endpoint)
        return queue(label, key, run, endpoint, **options)

    def tv_command(screen, label, key, action, report=None, place="notice"):
        """Queue a send for one TV, as display_operation does, for a request without a page (api_web.py).
        The job keeps what `action` writes into the dict `report`. Returns the job; raises QueueFull."""
        run = delivery_run(screen.controller, action, request.endpoint, report)
        job = Job(screen.id, screen.configs.load().tv_name, label, (screen.id, *key), run=run,
                  controller=screen.controller, staged=True, place=place)
        return jobs.submit(job)[0]
    app.extensions["tv_command"] = tv_command

    def pass_note(kind, result, ctl, failed):
        """A scheduler pass in the activity record: only a wake, a delivery or a new failure."""
        if failed:
            stored = ERRORS.get((ctl._reported or ("status",))[0], ERRORS["status"])
            return joined(shown_error(stored), ".", sep=""), "error"
        if kind == "wake" and result == "woke":
            text = ctl.library.state("wake_result") or "Wake was attempted"
            said = joined(shown_wake(text), ".", sep="")
            if text.startswith("Wake confirmed"):
                return said, "success"
            # The TV reached Art Mode late: done. Attempted but not confirmed, or skipped: not done.
            return said, "info", {} if text.startswith("Wake not confirmed") else SKIPPED
        if kind == "update" and result in {"published", "unconfirmed", "selected"}:
            text, *rest = delivery_text(result)
            # With several layouts installed, say which layout rendered (swaps are only counted; see swap_if_due).
            if ctl.last_app and len(apps.installed()) > 1:
                text = joined(f"{ctl.last_app}:", text)
            return text, *rest
        return None
    jobs.describe = pass_note

    @app.post("/refresh")
    def refresh():
        endpoint, values = back_page()
        return display_operation(lazy_gettext("Update the TV now"), ("refresh",), lambda ctl: ctl.tick(force=True), staged=True,
                                 endpoint=endpoint, values=values)

    @app.post("/screen/send-preview")
    def send_preview():
        revision = request.form.get("preview_revision", "")
        previewed = apps.find(g.screen.controller.preview_app(revision) or "")
        if previewed and (refused := needs_setup(previewed)):
            return refused
        return display_operation(lazy_gettext("Show preview now"), ("send-preview", revision), lambda ctl: ctl.send_preview(revision), staged=True)

    @app.post("/screen/show-app")
    def show_app():
        """Render one layout for this TV now, send it, then hold it on screen.

        The form names the layout ("app") and how long to hold it ("hold"): "next-change" (until
        the schedule changes next, at most 4 hours without a change), "hour" or "resumed".
        """
        cfg = configs.load()
        chosen = apps.find(request.form.get("app", ""), apps.sources(cfg))
        endpoint, values = back_page()
        if chosen is None:
            flash(_("Choose an installed layout."), "error")
            return redirect(url_for(endpoint, **values))
        if refused := needs_setup(chosen):
            return refused
        hold = request.form.get("hold", "next-change")
        until = api_web.hold_end(g.screen, cfg, hold)
        return display_operation(lazy_gettext("Show %(app)s now", app=lazy_source_name(chosen)), ("show-app", chosen.id, hold),
                                 lambda ctl: ctl.show_app(chosen.id, until), staged=True,
                                 endpoint=endpoint, values=values)

    def needs_setup(chosen):
        """For a layout with an empty private setting: a redirect to that setting, and nothing is queued.
        None when the layout is set up."""
        missing = missing_secrets(chosen, root)
        if not missing:
            return None
        flash(_("Set up %(name)s first.", name=source_name(chosen)), "error")
        return redirect(url_for("app_page", app_id=chosen.id, _anchor=f"field-{missing[0].key}"))

    def back_page():
        """Where a form of a TV command returns, as (endpoint, URL values): Home, Schedule, Health, Your artwork,
        Playlists, Explorer and Find art (with their filters in the address), a layout's page ("app:<id>", an installed layout) or, by
        default, the TV's Now page."""
        back = request.form.get("back", "")
        if sheet := re.fullmatch(r"artwork:([\w-]+)", back):
            return "artwork_page", {"art_id": sheet[1], **grid_place(),
                                    **({"tv": request.args["current"]} if "current" in request.args else {})}
        if back in ("gallery", "explorer", "discover", "playlists"):
            # Find art keeps its search and filters (museum, type and hide_* are lists).
            kept = (("q", "museum", "source", "page", "artist", "type", "era", "from", "to", "orientation", "uhd",
                     "filtered", "reveal", "view", "into", *(f"hide_{kind}" for kind in providers.WORK_TYPES))
                    if back == "discover" else (*EXPLORER_FILTERS, "page", "into") if back == "explorer"
                    else ("collection",) if back == "gallery" else ())  # the collection that is open
            values = {key: request.args.getlist(key) for key in kept if key in request.args}
            # Resume on another TV's banner names the page's TV in "current", so the page stays on it.
            if "current" in request.args:
                values["tv"] = request.args["current"]
            return "playlists_page" if back == "playlists" else back, values
        if back == "home":
            return "dashboard", {"tv": None}
        if back == "schedule":
            return "tv_schedule", {}
        if back == "health":
            return "tv_health", {}
        kind, _, app_id = back.partition(":")
        # A TV with a custom website has no layout pages (they are 404 there): go to Now instead.
        if kind == "app" and apps.find(app_id) is not None and not configs.load().site.path:
            return "app_page", {"app_id": app_id}
        return "tv_overview", {"view": "tv"}

    def back_url():
        endpoint, values = back_page()
        return url_for(endpoint, **values)

    @app.post("/screen/resume")
    def resume_schedule():
        """End a hold. The next scheduler pass shows what the schedule says. Never contacts the TV."""
        g.screen.controller.resume()
        flash(_("The schedule decides what %(name)s shows again.", name=configs.load().tv_name), "success")
        return redirect(back_url())

    @app.get("/settings")
    def settings():
        """The older TV settings URL; the page moved to /tv/<tv>/settings."""
        return moved("tv_settings")

    # Per-card saves on the Schedule, Picture, TV settings and Household settings pages. Each card is a form
    # that posts to its own route and to its own #anchor, so the browser returns to the card after an error.

    def own_site(screen_id):
        """A TV's own website settings, or None when it uses the household's. The main TV has none."""
        if screen_id == "main":
            return None
        return next(item for item in displays.configs.load().displays if item.id == screen_id).site


    def tv_settings_page(edit=None, code=200):
        """TV settings: name, connection, pairing and address recovery. `edit` shows posted values again."""
        cfg = configs.load()
        search = tv_recovery.summary(library, cfg)
        if search and search["at"] is not None:
            moment = datetime.fromtimestamp(search["at"], ZoneInfo(cfg.timezone))
            search["time"] = day_and_time(moment, day=moment.date() != datetime.now(moment.tzinfo).date())
        recovery = g.screen.controller.recovery
        values = edit["values"] if edit else {
            "tv_name": cfg.tv_name, "tv_ip": cfg.tv.ip, "tv_mac": cfg.tv.mac, "broadcast": cfg.tv.broadcast}
        # Old links to the sections that moved: app.js sends #app-schedule and #wake to Schedule,
        # #mats to Picture, and #website, #artwork and #museum-sources to Household settings.
        moves = {"app-schedule": url_for("tv_schedule"), "wake": url_for("tv_schedule", _anchor="wake-form"),
                 "mats": url_for("tv_picture", _anchor="mats"),
                 **{anchor: url_for("household", _anchor=anchor) for anchor in ("website", "artwork", "museum-sources")}}
        return render_template(
            "configure.html",
            values=values, hash_moves=moves,
            name_error=edit["error"] if edit and edit["card"] == "name" else "",
            connection_error=edit["error"] if edit and edit["card"] == "connection" else "",
            tv_network=suggested_network(cfg.tv.ip),
            address_search=search,
            address_searching=bool(recovery and recovery.searching()),
            status=library.state("tv_status", {}),
        ), code

    @app.get("/tv/<tv>/settings")
    def tv_settings(tv):
        return tv_settings_page()

    @app.post("/tv/<tv>/settings")
    def save_tv_settings(tv):
        """Save the TV's name (the Name card) or its address (the Address fold). A form saves only the fields
        it posts; the others keep their saved values. An error shows under its card, with the typed values."""
        form = request.form
        saved = configs.load()
        card = "connection" if "tv_ip" in form else "name"
        kept = {"tv_name": saved.tv_name, "tv_ip": saved.tv.ip, "tv_mac": saved.tv.mac, "broadcast": saved.tv.broadcast}
        values = {key: form[key].strip() if key in form else kept[key] for key in kept}
        values["broadcast"] = values["broadcast"] or "255.255.255.255"

        def change(raw):
            if card == "name":
                # The Name card changes only the name. The address is read under the lock and never
                # rewritten from this request's earlier load, so a recovered address stays.
                raw["tv_name"] = values["tv_name"]
                return
            ip = values["tv_ip"]
            # A page opened before address recovery posts the old address back unchanged: keep the new one.
            shown = form.get("tv_ip_shown")
            if shown is not None and ip == shown.strip() and raw["tv"]["ip"] != ip:
                ip = raw["tv"]["ip"]
            raw["tv_name"] = values["tv_name"]
            raw["tv"].update(ip=ip, mac=values["tv_mac"], broadcast=values["broadcast"])

        # A name save keeps the address-recovery proposal: it changes nothing about the address.
        return save_card(configs.mutate, tv_settings_page, card, values, change, endpoint="tv_settings",
                         done=clear_recovery if card == "connection" else None)

    def clear_recovery():
        """A saved address ends an address-recovery proposal (TV settings and the setup's Find step)."""
        recovery = g.screen.controller.recovery
        if recovery is not None:
            recovery.clear_proposal(configs.load())  # under the recovery's state lock
        else:
            tv_recovery.clear_proposal(library, configs.load())

    # The Schedule page: a day timeline. Tabs: "every" (every day's plan) and mon..sun (a day's own plan).
    # Each change saves on its own, through a normal POST, and the page opens again at the timeline.
    # Editors (the add, block, wake and take-turns forms) are hidden parts of the page that
    # open by their #id (CSS :target), so they work without JS. app.js drags blocks and fills the same forms.

    def schedule_apps():
        """The installed layouts a schedule can use. 404 without one: there is nothing to place."""
        available = apps.usable(configs.load())
        if not available:
            abort(404)
        return available

    def day_tab(day):
        """The tab of a URL's day: "every" or mon..sun. 404 for anything else."""
        day = day or "every"
        if day != "every" and day not in DAY_KEYS:
            abort(404)
        return day

    def day_words(weekday):
        """A tab's days in the middle of a sentence: "every day" or "Monday". weekday None: every day's plan."""
        return _("every day") if weekday is None else DAY_IN_SENTENCE[weekday]

    def schedule_now(cfg, now, available):
        """The Schedule page's header: what the schedule shows now, then until when and what follows. None during
        a choice by hand, which the banner says."""
        controller = g.screen.controller
        if controller.rotation_status(now).hold:
            return None
        shown = apps.sources(cfg, available)
        plan = controller.plan(cfg, now, shown)
        what = following_names(g.screen, cfg, now, plan)
        if plan.rotate:
            what = _("%(names)s, taking turns", names=what)
        then = ""
        if moment := plan.next_change:
            later = controller.plan(cfg, moment, shown)
            # Within a day the clock is enough: "until 6:00 AM".
            until = clock(moment.strftime("%H:%M")) if moment - now < timedelta(days=1) else when(moment, now)
            then = _("until %(time)s, then %(next)s", time=until, next=following_names(g.screen, cfg, moment, later))
        return {"what": what, "then": then}

    def schedule_page(edit=None, code=200):
        """The Schedule page. `edit` is {"card", "values", "error"} after a failed save."""
        cfg = configs.load()
        available = apps.usable(cfg)
        now = datetime.now(ZoneInfo(cfg.timezone))
        schedule = cfg.app_schedule
        week = schedule.week
        today = now.weekday()
        asked = (request.view_args or {}).get("day") or request.args.get("day") or request.form.get("day")
        # Without a day in the address, the page opens on today's tab when today has its own plan.
        tab = day_tab(asked or (DAY_KEYS[today] if week.custom(today) else "every"))
        weekday = None if tab == "every" else DAY_KEYS.index(tab)
        custom = weekday is not None and week.custom(weekday)
        plan_day = week.default if weekday is None else week.day(weekday)
        # A turn-on time needs no layout. Blocks need an installed layout and no custom website.
        wake_editable = weekday is None or custom
        editable = wake_editable
        # The now line shows on today's tab, and on Every day when today follows it.
        shows_now = weekday == today or (weekday is None and not week.custom(today))
        weekend = weekday in (5, 6) and not custom
        cards = {"turns": {"swap": week.swap_seconds},
                 "wake-form": {"at": plan_day.wake or "07:00"},
                 "customize": {"days": [5, 6] if weekend else [] if weekday is None else [weekday]},
                 "copy-plan": {"days": []}}
        # What a moment can show: My selection, Discovery, each playlist, and the installed layouts unless a custom website
        # shows instead. A link from another page picks a layout with ?show=.
        layouts = [] if cfg.site.path else available
        asked_show = request.args.get("show")
        cards["add-moment"] = {"app": asked_show, "start": "07:00", "end": "09:00"} \
            if any(item.id == asked_show for item in layouts) else \
            {"app": apps.ARTWORK_ID, "source": playlists.SELECTION, "start": "07:00", "end": "09:00"}
        for index, block in enumerate(plan_day.blocks):
            cards[f"block-{index}"] = {"app": block.app, "start": block.start, "end": block.end,
                                       "source": block.source or ""}
        lists = {item["id"]: item for item in library.playlists()}
        # Discovery says why it cannot bring what its line promises, once it plays somewhere on this TV.
        discovers = (playlists.DISCOVERY in (cfg.daily_sources or cfg.art.daily_sources)
                     or any(block.source == playlists.DISCOVERY for block in plan_day.blocks))
        errors = {}
        if edit:
            cards[edit["card"]] = edit["values"]
            errors[edit["card"]] = edit["error"]
        tabs = [{"key": "every", "label": _("Every day"), "custom": False}] + [
            {"key": key, "label": DAY_LABELS[index], "custom": week.custom(index)} for index, key in enumerate(DAY_KEYS)]
        _plan, status, line = now_line(cfg, now, available)
        shown = apps.sources(cfg, available)
        rest = rest_of_time(cfg, now)
        # An artwork, a playlist or a radio is held also on a TV without installed layouts.
        hold = hold_view(cfg, status, now, shown) if available or status.hold and status.hold.builtin else None
        # A choice by hand shows instead of the schedule: then no block is "on now".
        on_now = now.hour * 60 + now.minute if shows_now else None
        if hold:
            hold["text"] = hold_sentence(g.screen, cfg, now, status, line, hold)
        rotating = playlists.sources(cfg, library, site.art_period(cfg, now))[0]
        timeline = day_timeline(plan_day, available, lists, bool(cfg.site.path), rotating,
                                None if hold else on_now)
        return render_template(
            "schedule.html", rest=rest, current=schedule_now(cfg, now, available), tv_choice=tv_choice(rest["rows"]), cards=cards, errors=errors, tab=tab, tabs=tabs, custom=custom,
            day_name=day_words(weekday), day_title="" if weekday is None else DAY_FULL_LABELS[weekday],
            editable=editable,
            wake_editable=wake_editable,
            timeline=timeline, wake=plan_day.wake,
            moments_data=moments_data(timeline, week, weekday, available, lists, rotating, bool(cfg.site.path)),
            work_choices=[(source, works_name(source, lists))
                          for source in (*playlists.RESERVED, *lists)],
            discovery_note=discovery_note(g.screen, cfg) if discovers else "",
            layouts=layouts,
            empty_lists={key for key, item in lists.items() if not item["works"]},
            now_minute=on_now, swap_seconds=week.swap_seconds,
            hold=hold,
            schedule_version=schedule_version(schedule.model_dump()),
            plan_use=plan_use(week, weekday), weekday=weekday, turns_note=schedule.turns_note,
            # The turns line shows only where layouts take turns: blocks that overlap.
            show_turns=shares_time(week),
            own_days=[day for day in range(7) if week.custom(day)],
            artwork=artwork_note(cfg, library, now), every=every,
            apps_supported=apps.supported(),
            custom_site=bool(cfg.site.path),
        ), code

    def moments_data(timeline, week, weekday, available, lists, rotating, custom_site):
        """What app.js writes a moment's sentence from: the day's moments that take the screen, what rotates
        outside them, and what is on at midnight when the next day has another plan (else None)."""
        def entry(moment):
            return {key: moment[key] for key in ("index", "name", "start", "end", "artwork", "source")}
        midnight = None
        if weekday is not None:
            after = day_timeline(week.day((weekday + 1) % 7), available, lists, custom_site)["moments"]
            midnight = [entry(item) for item in after if item["start"] == "00:00" and not item["missing"]]
        names = rotating_names(rotating, lists)
        return {"moments": [entry(item) for item in timeline["moments"] if not item["missing"]],
                "midnight": midnight, "rest": names_text(names), "several": len(names) > 1, "custom": custom_site}

    @app.get("/tv/<tv>/schedule")
    def tv_schedule(tv):
        return schedule_page()

    def save_schedule(card, values, change, *, day="every", message=None, needs_apps=True):
        """Save one change of the schedule. change(saved schedule dict, apps) returns the new schedule dict.
        A change of blocks or layouts needs an installed layout (else 404). A turn-on time or a day's plan does not."""
        available = schedule_apps() if needs_apps else apps.usable(configs.load())

        def update(raw):
            raw["app_schedule"] = parse_schedule(change(raw["app_schedule"], available)).model_dump()
        url = {"day": day}  # also "every": without a day, the page may open on today's tab
        return save_card(configs.mutate, schedule_page, card, values, update, endpoint="tv_schedule",
                         anchor="timeline", message=message, url_values=url)

    def same_version(saved):
        """The form was drawn for this saved schedule. Else StaleForm: the note shows above the timeline."""
        # The saved file may leave out defaults, so compare the parsed schedule, as the page draws it.
        if request.form.get("schedule_version", "") != schedule_version(parse_schedule(saved).model_dump()):
            raise StaleForm("timeline")

    def day_of(saved, day):
        """The saved dict of a tab's plan, for a change. A day without its own plan cannot change (StaleForm)."""
        week = saved.setdefault("week", {})
        if day == "every":
            return week.setdefault("default", {"blocks": [], "wake": None})
        plan = (week.get("days") or {}).get(day)
        if plan is None:
            raise StaleForm("timeline", _("%(day)s uses every day's plan. Customize it first.",
                                          day=DAY_FULL_LABELS[DAY_KEYS.index(day)]))
        return plan

    @app.post("/tv/<tv>/schedule/turns")
    def save_turns(tv):
        raw = request.form.get("swap", "")
        values = {"swap": int(raw) if re.fullmatch(r"[0-9]{1,5}", raw) else 0}

        def change(saved, available):
            same_version(saved)
            saved["week"]["swap_seconds"] = values["swap"]
            return saved
        return save_schedule("turns", values, change, day=day_tab(request.form.get("day")))

    def check_source(source):
        """An Artwork block's source: "" (everything that plays), My selection, Discovery or a playlist that still exists."""
        if source and source not in playlists.RESERVED and not library.has_playlist(source):
            raise ScheduleError(_("Choose My selection or a playlist."))

    def placed(app_id, available):
        """The layout or the built-in Artwork that a block can show."""
        return apps.find(app_id, [apps.ARTWORK, *available])

    def check_apart(blocks, new):
        """Say which moment is in the way, before the schedule refuses two Artwork blocks at one time."""
        if new["app"] != apps.ARTWORK_ID:
            return
        for other in blocks:
            if (other["app"] == apps.ARTWORK_ID and (new.get("source") or other.get("source"))
                    and minutes(other["start"]) < minutes(new["end"])
                    and minutes(new["start"]) < minutes(other["end"])):
                lists = {item["id"]: item for item in library.playlists()}
                raise CardError(_("Two Artwork blocks cannot share a time. %(name)s is already set, %(times)s.",
                                  name=works_name(other.get("source"), lists),
                                  times=span_text(other["start"], other["end"])))

    @app.post("/tv/<tv>/schedule/<day>/blocks")
    def add_block(tv, day):
        day = day_tab(day)
        values = block_values(request.form)
        chosen = placed(values["app"], apps.usable(configs.load()))

        def change(saved, available):
            same_version(saved)
            if not placed(values["app"], available):
                raise ScheduleError(_("Choose an installed layout."))
            check_block(values)
            block = dict(values)
            source = block.pop("source", "")
            if block["app"] == apps.ARTWORK_ID and source:
                check_source(source)
                block["source"] = source
            blocks = day_of(saved, day)["blocks"]
            if len(blocks) >= MAX_BLOCKS:
                raise CardError(_("This day has %(count)s blocks. Use at most %(max)s. Remove a block first.",
                                  count=len(blocks), max=MAX_BLOCKS))
            check_apart(blocks, block)
            blocks.append(block)
            return saved

        def added():
            name = source_name(chosen)
            if chosen.id == apps.ARTWORK_ID:
                name = works_name(values.get("source"), {item["id"]: item for item in library.playlists()})
            return _("Added %(name)s, %(times)s.", name=name, times=span_text(values["start"], values["end"]))
        return save_schedule("add-moment", values, change, day=day, needs_apps=False, message=added)

    @app.post("/tv/<tv>/schedule/<day>/blocks/<int:index>")
    def save_block(tv, day, index):
        day = day_tab(day)
        values = block_values(request.form)

        def change(saved, available):
            same_version(saved)
            check_block(values)
            blocks = day_of(saved, day)["blocks"]
            if index >= len(blocks):
                raise StaleForm("timeline")
            # The editor can move the block to a playlist or another installed layout. A form without a choice keeps it.
            app_id = blocks[index]["app"]
            if values["app"]:
                chosen = placed(values["app"], available)
                if not chosen:
                    raise ScheduleError(_("Choose an installed layout."))
                app_id = chosen.id
            # A form without a source keeps the block's.
            source = values.get("source", blocks[index].get("source") if app_id == blocks[index]["app"] else "")
            if app_id != apps.ARTWORK_ID:
                source = ""
            check_source(source)
            block = {"app": app_id, "start": values["start"], "end": values["end"],
                     **({"source": source} if source else {})}
            check_apart([*blocks[:index], *blocks[index + 1:]], block)
            blocks[index] = block
            values["app"] = app_id
            return saved
        return save_schedule(f"block-{index}", values, change, day=day, needs_apps=False,
                             message=lambda: _("Saved: %(times)s.",
                                               times=first_upper(span_text(values["start"], values["end"]))))

    @app.post("/tv/<tv>/schedule/<day>/blocks/<int:index>/delete")
    def delete_block(tv, day, index):
        day = day_tab(day)

        def change(saved, available):
            same_version(saved)
            blocks = day_of(saved, day)["blocks"]
            if index >= len(blocks):
                raise StaleForm("timeline")
            blocks.pop(index)
            return saved
        return save_schedule("timeline", None, change, day=day, needs_apps=False, message=_("Removed the block."))

    @app.post("/tv/<tv>/schedule/<day>/wake")
    def save_wake(tv, day):
        """The day's wake time: turn the TV on in Art Mode at a set time. It never contacts the TV."""
        day = day_tab(day)
        values = {"at": request.form.get("at", "")}

        def change(saved, available):
            same_version(saved)
            if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", values["at"]):
                raise CardError(_("Pick a turn-on time."))
            day_of(saved, day)["wake"] = values["at"]
            return saved
        return save_schedule("wake-form", values, change, day=day, needs_apps=False,
                             message=lambda: _("%(name)s turns on at %(time)s.", name=configs.load().tv_name,
                                               time=clock(values["at"])))

    @app.post("/tv/<tv>/schedule/<day>/wake/delete")
    def delete_wake(tv, day):
        day = day_tab(day)

        def change(saved, available):
            same_version(saved)
            day_of(saved, day)["wake"] = None
            return saved
        return save_schedule("timeline", None, change, day=day, needs_apps=False,
                             message=_("Removed the turn-on time."))

    @app.post("/tv/<tv>/schedule/<day>/customize")
    def customize_day(tv, day):
        """Give the picked days their own plan: a copy of every day's plan each. Days that already have one keep it.
        A form without day toggles picks only `day`."""
        if day_tab(day) == "every":
            abort(404)
        picked = form_days(request.form, "days") if "days_shown" in request.form else [DAY_KEYS.index(day)]
        values = {"days": picked}

        def change(saved, available):
            same_version(saved)
            if not picked:
                raise CardError(_("Pick at least one day."))
            week = parse_schedule(saved).week
            for weekday in picked:
                if not week.custom(weekday):
                    saved["week"]["days"][DAY_KEYS[weekday]] = week.default.model_dump()
            return saved
        # The page opens on the started day, or on the first picked day when the started day is not picked.
        shown = day if not picked or DAY_KEYS.index(day) in picked else DAY_KEYS[picked[0]]

        def started():
            owners = DAY_FULL_LABELS[picked[0]] if len(picked) == 1 else day_names(picked)
            return ngettext("%(days)s has its own plan now. It starts as a copy of every day's plan.",
                            "%(days)s have their own plan now. It starts as a copy of every day's plan.",
                            len(picked), days=owners)
        return save_schedule("customize", values, change, day=shown, needs_apps=False, message=started)

    @app.post("/tv/<tv>/schedule/<day>/copy")
    def copy_day(tv, day):
        """Copy a day's own plan to other days. Their own plans, if any, are replaced."""
        if day_tab(day) == "every":
            abort(404)
        values = {"days": [item for item in form_days(request.form, "days") if DAY_KEYS[item] != day]}

        def change(saved, available):
            same_version(saved)
            if not values["days"]:
                raise CardError(_("Pick at least one other day."))
            plan = day_of(saved, day)
            for weekday in values["days"]:
                saved["week"]["days"][DAY_KEYS[weekday]] = json.loads(json.dumps(plan))
            return saved
        return save_schedule("copy-plan", values, change, day=day, needs_apps=False,
                             message=lambda: _("Copied %(day)s's plan to %(days)s. Change each day on its own.",
                                               day=DAY_IN_SENTENCE[DAY_KEYS.index(day)],
                                               days=full_day_names(values["days"])))

    @app.post("/tv/<tv>/schedule/turns-note")
    def dismiss_turns_note(tv):
        """Hide the note about the one turn speed that older time rules now share."""
        configs.mutate(lambda raw: raw["app_schedule"].update(turns_note=False))
        return redirect(url_for("tv_schedule", day=day_tab(request.form.get("day")), _anchor="timeline"))

    @app.post("/tv/<tv>/schedule/<day>/reset")
    def reset_day(tv, day):
        """A day uses every day's plan again. Its own plan is removed."""
        if day_tab(day) == "every":
            abort(404)

        def change(saved, available):
            same_version(saved)
            saved["week"]["days"][day] = None
            return saved
        return save_schedule("timeline", None, change, day=day, needs_apps=False,
                             message=_("%(day)s uses every day's plan again.", day=DAY_FULL_LABELS[DAY_KEYS.index(day)]))

    # Starter plans (starters.py): a ready-made schedule for this TV. The page shows what changes first,
    # and Undo puts the old values back while the schedule has not changed since.

    def plan_day_words(day_plan, available):
        """One day's plan in words: "News 6:00 to 9:00 AM · turns on at 6:30 AM"."""
        if day_plan is None:
            return _("Same as every day")
        lists = {item["id"]: item for item in library.playlists()}
        parts = [f"{block_name(block, available, lists)} {span_label(block['start'], block['end'])}"
                 for block in day_plan["blocks"]] or [_("Artwork all day")]
        if day_plan.get("wake"):
            parts.append(_("turns on at %(time)s", time=clock(day_plan["wake"])))
        return " · ".join(parts)

    def block_name(block, available, lists):
        """A saved block's name; an Artwork block also says what it shows."""
        if block["app"] == apps.ARTWORK_ID:
            return _("Artwork: %(piece)s", piece=works_name(block.get("source"), lists))
        return app_name(block["app"], available)

    def app_name(app_id, available):
        found = apps.find(app_id, available)
        return source_name(found) if found else app_id

    def switch_word(value):
        return on_off("on" if value else "off")

    def starter_preview(plan, day):
        """What the plan changes on this TV: {"lines": [{label, before, after}], "notes": [...], "after": dict}."""
        cfg = configs.load()
        shared = displays.configs.load()
        available = apps.usable(cfg)
        saved = cfg.app_schedule.model_dump()
        can_wake = bool(cfg.tv.ip and cfg.tv.mac)
        after = starters.schedule_after(plan, saved, day, can_wake)
        lines, notes = [], []

        def line(label, before, now):
            if before != now:
                lines.append({"label": label, "before": before, "after": now})
        days = [day] + ([key for key in DAY_KEYS] if plan.weekdays_only and day == "every" else [])
        for key in days:
            label = _("Every day") if key == "every" else DAY_FULL_LABELS[DAY_KEYS.index(key)]
            source = (saved["week"]["default"] if key == "every" else saved["week"]["days"].get(key))
            target = (after["week"]["default"] if key == "every" else after["week"]["days"].get(key))
            line(label, plan_day_words(source, available), plan_day_words(target, available))
        wake_note = clock(plan.wake) if plan.wake and not can_wake else ""
        options, settings = starters.declared(plan, available)
        for app_id, values in options.items():
            chosen = apps.find(app_id, available)
            current = display_values(chosen.manifest, cfg.app_settings.get(chosen.scope, {}))
            labels = {item.key: layout_text(app_id, item.label) for item in chosen.manifest.display_settings}
            for key, value in values.items():
                line(_("%(name)s on this TV: %(setting)s", name=app_name(app_id, available), setting=labels[key]),
                     switch_word(current[key]), switch_word(value))
        for app_id, values in settings.items():
            chosen = apps.find(app_id, available)
            store = chosen.store(root)
            public, _private = store.public_values(store.manifest())
            known = {item.key: item for item in chosen.manifest.settings}
            for key, value in values.items():
                setting = layout_text(app_id, known[key].label)
                line(_("%(name)s on every TV: %(setting)s", name=app_name(app_id, available), setting=setting),
                     shown_value(app_id, known[key], public.get(key, "")), shown_value(app_id, known[key], value))
        if plan.art:
            line(_("Artwork on every TV"), switch_word(shared.art.enabled), switch_word(True))
        if plan.refresh and shared.site.refresh_minutes > plan.refresh:
            line(_("Refresh on every TV"), duration(shared.site.refresh_minutes * 60), duration(plan.refresh * 60))
        album = None
        if plan.album and (photos := apps.find(starters.PHOTOS, available)):
            store = photos.store(root)
            manifest = store.manifest()
            if any(item.key == "album_url" for item in manifest.settings) and "album_url" not in store.public_values(manifest)[1]:
                found = next(item for item in manifest.settings if item.key == "album_url")
                album = {"label": layout_text(photos.id, found.label)}
        return {"lines": lines, "notes": notes, "after": after, "options": options, "settings": settings,
                "album": album, "wake_note": wake_note}

    def starter_bar(plan):
        """The plan's day as bar parts for a small 24-hour picture: [{left, width, kind}] in percent."""
        parts = [{"left": 0, "width": 100, "kind": "rest"}]  # Artwork, where no block is
        for _app, start, end in plan.blocks:
            begin, finish = minutes(start), minutes(end)
            parts.append({"left": round(begin / 14.4, 2), "width": round((finish - begin) / 14.4, 2), "kind": "block"})
        if plan.wake:
            parts.append({"left": round(minutes(plan.wake) / 14.4, 2), "width": 0, "kind": "wake"})
        return parts

    @app.get("/tv/<tv>/plans")
    def tv_plans(tv):
        cfg = configs.load()
        available = apps.usable(cfg)
        if not available:
            abort(404)
        day = day_tab(request.args.get("day"))
        offered = starters.offered(available, day)
        chosen = starters.find(request.args.get("plan", ""))
        if chosen is not None and chosen not in offered:
            abort(404)
        preview = starter_preview(chosen, day) if chosen else None
        return render_template(
            "plans.html", plans=[{"plan": plan, "bar": starter_bar(plan)} for plan in offered], chosen=chosen,
            preview=preview, day=day, day_name=day_words(None if day == "every" else DAY_KEYS.index(day)),
            schedule_version=schedule_version(cfg.app_schedule.model_dump()), first_run=request.args.get("from") == "setup")

    class PlanStale(Exception):
        """The schedule changed after the plan page loaded."""

    def undo_fresh(undo, cfg):
        """Undo is offered for a day, and only while the schedule is still the one the plan wrote."""
        return bool(undo) and undo.get("version") == schedule_version(cfg.app_schedule.model_dump()) and (
            datetime.now(UTC).timestamp() - undo.get("at", 0) < UNDO_SECONDS)

    @app.post("/tv/<tv>/plans")
    def apply_plan(tv):
        cfg = configs.load()
        available = apps.usable(cfg)
        day = day_tab(request.form.get("day"))
        plan = starters.find(request.form.get("plan", ""))
        if not available or plan is None or plan not in starters.offered(available, day):
            abort(404)
        version = request.form.get("schedule_version")
        preview = starter_preview(plan, day)
        # The undo record keeps, for each value, what was there before and what the plan wrote. Undo puts a
        # value back only while it still holds what the plan wrote.
        undo = {"plan": plan.name, "day": day, "at": datetime.now(UTC).timestamp(), "options": {}, "settings": {},
                "shared": {}}
        album = request.form.get("album_url", "").strip()
        if album and preview["album"] is None:
            album = ""  # the link is saved already, or the plan does not ask for it

        def update(raw):
            # Check the version in the same write, so two tabs cannot both apply over each other.
            if version != schedule_version(parse_schedule(raw.get("app_schedule") or {}).model_dump()):
                raise PlanStale
            undo["schedule"] = parse_schedule(raw.get("app_schedule") or {}).model_dump()
            raw["app_schedule"] = parse_schedule(preview["after"]).model_dump()
            for app_id, values in preview["options"].items():
                chosen = apps.find(app_id, available)
                stored = display_values(chosen.manifest, raw["app_settings"].get(chosen.scope, {}))
                undo["options"][chosen.scope] = {key: {"before": stored[key], "after": value}
                                                 for key, value in values.items()}
                raw["app_settings"][chosen.scope] = {**raw["app_settings"].get(chosen.scope, {}), **values}
        try:
            configs.mutate(update)
        except PlanStale:
            flash(STALE, "card-timeline:error")
            return redirect(url_for("tv_plans", day=day, plan=plan.key))
        except (ValidationError, ValueError) as error:
            flash(plain(error) if isinstance(error, ValidationError) else _("The template could not be applied. Try again."),
                  "card-timeline:error")
            return redirect(url_for("tv_plans", day=day, plan=plan.key))
        undo["version"] = schedule_version(configs.load().app_schedule.model_dump())
        shared = displays.configs.load()
        changes = {}
        if plan.art and not shared.art.enabled:
            changes["art"] = True
            undo["shared"]["art"] = {"before": False, "after": True}
        if plan.refresh and shared.site.refresh_minutes > plan.refresh:
            changes["refresh"] = plan.refresh
            undo["shared"]["refresh"] = {"before": shared.site.refresh_minutes, "after": plan.refresh}
        stores = {app_id: apps.find(app_id, available).store(root) for app_id in preview["settings"]}
        for app_id, values in preview["settings"].items():
            before = stores[app_id].get_values(values)
            undo["settings"][app_id] = {key: {"before": before[key], "after": None} for key in before}
        # The undo record is saved before the layout and household writes, so a failed write can still be undone.
        library.set_state(STARTER_UNDO, undo)
        for app_id, values in preview["settings"].items():
            stores[app_id].set_values(values)
            for key, value in stores[app_id].get_values(values).items():
                undo["settings"][app_id][key]["after"] = value
            library.set_state(STARTER_UNDO, undo)
        if album:
            apps.find(starters.PHOTOS, available).store(root).set_values({"album_url": album})
        if changes:
            displays.configs.mutate(lambda raw: (
                raw["art"].update(enabled=True) if "art" in changes else None,
                raw["site"].update(refresh_minutes=changes["refresh"]) if "refresh" in changes else None))
        library.set_state(PLAN_CHOSEN, True)
        flash(_("Applied “%(plan)s”.", plan=_(plan.name)), "card-timeline:success")
        return redirect(url_for("tv_schedule", day=day, _anchor="timeline"))

    @app.post("/tv/<tv>/plans/undo")
    def undo_plan(tv):
        undo = library.state(STARTER_UNDO)
        cfg = configs.load()

        def too_late():
            library.delete_state(STARTER_UNDO)
            flash(_("The schedule changed since, or the template is more than a day old, so Art Frames can't undo it."),
                  "card-timeline:error")
            return redirect(url_for("tv_schedule", _anchor="timeline"))
        if not undo_fresh(undo, cfg):
            return too_late()
        available = apps.usable(cfg)
        kept = []  # the values changed since the plan: Undo leaves them

        def update(raw):
            # Check the version in the same write, so a schedule saved in another tab is never overwritten.
            if undo["version"] != schedule_version(parse_schedule(raw.get("app_schedule") or {}).model_dump()):
                raise PlanStale
            raw["app_schedule"] = undo["schedule"]
            for scope, values in undo["options"].items():
                current = raw["app_settings"].setdefault(scope, {})
                for key, change in values.items():
                    if current.get(key, change["after"]) == change["after"]:
                        current[key] = change["before"]
                    elif current.get(key) != change["before"]:
                        kept.append(key)
        try:
            configs.mutate(update)
        except PlanStale:
            return too_late()
        for app_id, values in undo["settings"].items():
            chosen = apps.find(app_id, available)
            if chosen is None:
                continue
            store = chosen.store(root)
            current = store.get_values(values)
            labels = {item.key: item.label for item in chosen.manifest.settings}
            restore = {key: change["before"] for key, change in values.items()
                       if change["after"] is not None and current.get(key) == change["after"]}
            kept += [f"{app_name(app_id, available)} {layout_text(app_id, labels.get(key, key))}"
                     for key, change in values.items()
                     if key not in restore and current.get(key) != change["before"]]
            if restore:
                store.set_values(restore)
        if shared_undo := undo["shared"]:
            shared = displays.configs.load()
            now = {"art": shared.art.enabled, "refresh": shared.site.refresh_minutes}
            back = {key: change["before"] for key, change in shared_undo.items() if now[key] == change["after"]}
            kept += [{"art": _("Artwork"), "refresh": _("Refresh")}[key] for key, change in shared_undo.items()
                     if key not in back and now[key] != change["before"]]
            if back:
                displays.configs.mutate(lambda raw: (
                    raw["art"].update(enabled=back["art"]) if "art" in back else None,
                    raw["site"].update(refresh_minutes=back["refresh"]) if "refresh" in back else None))
        library.delete_state(STARTER_UNDO)
        message = _("Undid “%(plan)s”.", plan=_(undo["plan"]))
        if kept:
            message += " " + _("These changed since, so Art Frames kept them: %(names)s.", names=", ".join(kept))
        flash(message, "card-timeline:success")
        return redirect(url_for("tv_schedule", day=undo.get("day", "every"), _anchor="timeline"))

    def starter_offer(day):
        """For the Schedule page: the Undo of a plan just applied, and plans to offer on an empty day."""
        cfg = configs.load()
        undo = library.state(STARTER_UNDO)
        if not undo_fresh(undo, cfg):
            undo = None
        available = apps.usable(cfg)
        # After a plan, the Schedule keeps a quiet link to change it.
        return {"undo": undo, "plans": starters.offered(available, day)[:3] if available else [],
                "chosen": bool(available) and bool(library.state(PLAN_CHOSEN))}
    app.jinja_env.globals["starter_offer"] = starter_offer

    # Household settings: shared by every TV. They write the shared settings, not one TV's.

    def checked_sources(daily):
        """The Daily artwork sources that still exist. With none left, My selection shows, so it is checked."""
        known = daily_choices()
        return [source for source in daily if source in known] or ["selection"]

    def daily_choices():
        """Everything the Daily artwork card can check, in its order."""
        return [*playlists.RESERVED, *(item["id"] for item in library.playlists())]

    def household_page(edit=None, code=200):
        shared = displays.configs.load()
        own = [{"id": item.id, "name": item.name, "refresh": item.site.refresh_minutes}
               for item in shared.displays if item.site is not None]
        installed = apps.usable(shared)
        cards = {
            "timezone": {"timezone": shared.timezone},
            "language": {"language": shared.language},
            "refresh": {"refresh": shared.site.refresh_minutes},
            "artwork": {"enabled": shared.art.enabled, "order": shared.art.order, "change_at": shared.art.change_at,
                        "change_every": shared.art.change_every, "supply": "art" in shared.site.providers,
                        "daily": checked_sources(shared.art.daily_sources),
                        "exclude_painting": list(shared.art.exclude_painting),
                        "exclude_photograph": list(shared.art.exclude_photograph),
                        "exclude_illustration": list(shared.art.exclude_illustration),
                        "exclude_print": list(shared.art.exclude_print)},
            "framing": {"default_fit": displays.library.default_fit()},
            "museum-sources": {"sources": list(shared.art.sources)},
            "website": {"path": shared.site.path, "entry": shared.site.entry,
                        "ready_selector": shared.site.ready_selector, "data": json.dumps(shared.site.data, indent=2)},
        }
        errors = {}
        if edit:
            if edit["values"] is not None:  # a card without fields, such as follow_shared, keeps the saved values
                cards[edit["card"]] = edit["values"]
            errors[edit["card"]] = edit["error"]
        provider_keys = {key: {"saved": providers.keys.has(key), "url": adapter.KEY_URL, "help": _(adapter.KEY_HELP),
                               "refused": key in cards["museum-sources"].get("refused", [])}
                         for key, adapter in providers.ADAPTERS.items() if providers.needs_key(key)}
        return render_template("household.html", cards=cards, errors=errors, provider_keys=provider_keys, own_site=own, shared=shared,
                               searches=library.searches(), playlists=library.playlists(),
                               household_apps=installed, included=included_artworks(),
                               timezone_ok=bool(displays.get("main").library.state(TIMEZONE_OK))), code

    @app.get("/household")
    def household():
        return household_page()

    def save_household(card, values, change, message=None):
        """Save one Household settings card into the shared settings."""
        return save_card(displays.configs.mutate, household_page, card, values, change, endpoint="household",
                         message=message)

    @app.post("/household/timezone")
    def save_timezone():
        values = {"timezone": request.form.get("timezone", "").strip()}
        # "pst" -> America/Los_Angeles; "EST" stays
        return save_household("timezone", values, lambda raw: raw.update(timezone=timezones.normalize(values["timezone"])),
                              message=lambda: _("Saved. Schedules use %(zone)s now.",
                                                zone=displays.configs.load().timezone))

    @app.post("/household/language")
    def save_language():
        values = {"language": request.form.get("language", "")}
        # The page and its note use the new language at once.
        return save_card(displays.configs.mutate, household_page, "language", values,
                         lambda raw: raw.update(language=values["language"]), endpoint="household",
                         done=refresh_language, message=lambda: _("Saved."))

    @app.post("/household/refresh")
    def save_refresh():
        raw_value = request.form.get("refresh", "").strip()
        values = {"refresh": int(raw_value) if re.fullmatch(r"[0-9]{1,4}", raw_value) else 0}
        preset = {key: minutes for key, _, minutes, _ in REFRESH_PRESETS}.get(request.form.get("preset", ""))
        if preset:  # Often, Normal or Calm; Custom uses the select
            values["refresh"] = preset
        return save_household("refresh", values, lambda raw: raw["site"].update(refresh_minutes=values["refresh"]),
                              message=refresh_saved(values["refresh"]))

    @app.post("/household/artwork")
    def save_artwork():
        form = request.form
        values = {"enabled": "enabled" in form, "order": form.get("order", "shuffle"),
                  "change_at": form.get("change_at", ""),
                  "supply": "supply" in form}
        saved = displays.configs.load().art
        # A page drawn before these settings existed posts no period and no filters: keep the saved ones.
        values["change_every"] = form.get("change_every", saved.change_every)
        for key in ("exclude_painting", "exclude_photograph", "exclude_illustration", "exclude_print"):
            values[key] = form.getlist(key) if "content_shown" in form else list(getattr(saved, key))
        if "daily_shown" in form:
            values["daily"] = [source for source in daily_choices() if source in form.getlist("daily")]
        else:
            values["daily"] = list(saved.daily_sources)

        def change(raw):
            raw["art"].update(enabled=values["enabled"], order=values["order"], change_at=values["change_at"],
                              change_every=values["change_every"], exclude_painting=values["exclude_painting"],
                              exclude_photograph=values["exclude_photograph"],
                              exclude_illustration=values["exclude_illustration"],
                              exclude_print=values["exclude_print"], daily_sources=values["daily"])
            if "supply_shown" in form:  # only a website without installed layouts asks for artwork itself
                raw["site"]["providers"] = ["art"] if values["supply"] else []
        def message():
            cfg = displays.configs.load()
            if not cfg.art.enabled:
                return _("Saved.")
            time = clock(site.next_art_change(cfg, datetime.now(ZoneInfo(cfg.timezone))))
            return _("Saved. The next artwork comes at %(time)s.", time=time)
        return save_household("artwork", values, change, message=message)

    @app.post("/household/framing")
    def save_framing():
        """The default framing of artworks whose framing nobody set by hand. Each picture follows when it is shown."""
        values = {"default_fit": request.form.get("default_fit", "")}

        def change(raw):
            try:
                displays.library.set_default_fit(values["default_fit"])
            except ValueError:
                raise CardError(_("Choose one of the three framings.")) from None
        return save_household("framing", values, change, message=lambda: _("Saved. Each artwork follows when it is next shown."))

    @app.post("/household/museums/<source>/test")
    def test_museum(source):
        """Try one provider, with its saved key if it needs one, and say how it went in the page's language."""
        if source not in providers.ADAPTERS:
            abort(404)
        result = providers.test(source)
        name = providers.PROVIDERS[source]
        seconds = format_decimal(round(result["ms"] / 1000, 1), format="0.0", locale=current_locale())
        texts = {
            "ok": _("%(name)s: OK, %(seconds)s s", name=name, seconds=seconds),
            "slow": _("%(name)s: slow, %(seconds)s s", name=name, seconds=seconds),
            "key_needed": _("%(name)s: a key is needed", name=name),
            "refused": _("%(name)s: key refused", name=name),
            "blocked": _("%(name)s: blocked by an anti-robot protection", name=name),
            "unreachable": _("%(name)s: unreachable", name=name),
            "no_4k": _("%(name)s: no 4K image found", name=name),
            "size_unknown": _("%(name)s: OK, %(seconds)s s, image size not given by the search", name=name,
                              seconds=seconds),
            "nothing_found": _("%(name)s: answered, but nothing found for this test", name=name),
        }
        return jsonify(state=result["state"], ms=result["ms"], text=texts[result["state"]])

    @app.post("/household/museums")
    def save_museums():
        """Which museums and image banks Find art searches, and the API keys of those that ask for one. A key is
        never sent back to the page: an empty field keeps the saved key."""
        values = {"sources": request.form.getlist("sources"), "refused": []}
        wanted = [key for key in providers.ADAPTERS if providers.needs_key(key)]
        given = {key: request.form.get(f"key_{key}", "").strip() for key in wanted}
        removed = [key for key in wanted if "remove_" + key in request.form and not given[key]]
        # A key pasted here is asked about once, outside the settings lock. Only a refusal by the provider
        # counts: with no answer the key is kept and said to be unverified.
        verdicts = {key: providers.check_key(key, value) for key, value in given.items()
                    if value and providers.keys.valid(value)}
        values["refused"] = [key for key, verdict in verdicts.items() if verdict == "refused"]
        unverified = [key for key, verdict in verdicts.items() if verdict == "unverified"]

        def change(raw):
            for key, value in given.items():
                if value and not providers.keys.valid(value):
                    raise CardError(_("That API key is not valid. Copy it again from the %(name)s page.",
                                      name=providers.PROVIDERS[key]))
            if values["refused"]:
                raise CardError(" ".join(
                    _("Key refused by %(name)s: check that it is %(kind)s.", name=providers.PROVIDERS[key],
                      kind=_(providers.ADAPTERS[key].KEY_KIND)) for key in values["refused"]))
            chosen = [key for key in values["sources"] if key not in removed]
            for key, value in given.items():
                if value:
                    providers.keys.set(key, value)
                    if key not in chosen:
                        chosen.append(key)  # a key pasted turns its provider on, with no second pass
            for key in removed:
                providers.keys.delete(key)
            raw["art"].update(sources=chosen)

        def message():
            notes = [(_("%(name)s: key not verified", name=providers.PROVIDERS[key]) if key in unverified
                      else _("%(name)s: key valid ✓", name=providers.PROVIDERS[key]))
                     for key, value in given.items() if value]
            return " · ".join([_("Saved."), *notes])

        return save_household("museum-sources", values, change, message=message)

    @app.post("/household/website")
    def save_website():
        form = request.form
        values = {key: form.get(key, "").strip() for key in ("path", "entry", "ready_selector")}
        values["data"] = form.get("data", "{}")
        locked = bool(apps.usable(displays.configs.load()))

        def change(raw):
            try:
                data = json.loads(values["data"] or "{}")
            except (ValueError, RecursionError):  # RecursionError: data nested too deep
                data = None
            if not isinstance(data, dict):
                raise CardError(_('Page data must be a JSON object, such as {"city": "Lisbon"}.'))
            if not locked:  # an installed layout sets its own folder and entry page
                raw["site"].update(path=values["path"], entry=values["entry"] or "index.html")
            raw["site"].update(ready_selector=values["ready_selector"], data=data)
        return save_household("website", values, change)

    @app.post("/household/follow-shared")
    def follow_shared():
        """A TV with its own website settings uses the household's again. Making new per-TV settings is gone."""
        target = request.form.get("display", "")
        if target not in {item.id for item in displays.configs.load().displays}:
            flash(_("This TV no longer exists."), "card-website:error")
            return redirect(url_for("household", _anchor="website"))

        def change(raw):
            for item in raw["displays"]:
                if item["id"] == target:
                    item["site"] = None
        return save_household("website", None, change)

    def recovery_note(text, category):
        """Address recovery results show inside its card on the Settings page, next to Find this TV."""
        flash(str(text), f"recovery:{category}")
        return redirect(url_for("tv_settings", _anchor=NOTE_PLACES["recovery"]))

    @app.post("/settings/find-tv")
    def find_tv():
        """Start an address search for this TV. A later scheduler pass applies the result."""
        recovery = g.screen.controller.recovery
        if recovery is None:
            return recovery_note(_("Finding a TV is unavailable in demo mode."), "info")
        started = recovery.request(configs.load())
        return recovery_note(*{
            "started": (_("Searching for this TV. Reload this page in a minute to see the result."), "info"),
            "searching": (_("A search for this TV is already running."), "info"),
            "busy": (_("Art Frames is searching for another TV. Try again in a minute."), "info"),
            "incomplete": (_("Save the TV's IP and MAC address first."), "error"),
        }[started])

    @app.post("/settings/tv-address")
    def tv_address():
        """Accept or dismiss a proposed TV address. Only the stored proposal can be applied."""
        recovery, cfg = g.screen.controller.recovery, configs.load()
        if recovery is None:
            return redirect(url_for("tv_settings"))
        if request.form.get("action") == "keep":
            recovery.dismiss(cfg)
            return recovery_note(_("Kept the saved address."), "success")
        result = recovery.accept(cfg, request.form.get("ip", ""))
        if result == "updated":
            return recovery_note(_("Updated the TV address."), "success")
        if result == "stale":
            return recovery_note(_("That address is no longer proposed. Check the TV settings and try again."), "error")
        return recovery_note(tv_recovery.MESSAGES[result], "error")

    def add_tv_error(values):
        """Why a new TV can't be added, as one plain sentence, or "" when it can."""
        shared = displays.configs.load()
        tvs = [(shared.tv_name, shared.tv.ip), *((item.name, item.tv.ip) for item in shared.displays)]
        name, ip = values["name"], values["tv_ip"]
        if len(tvs) >= MAX_TVS:
            return _("Art Frames supports up to eight TVs. Remove one to add another.")
        if not name:
            return _("Give this TV a name.")
        if len(name) > 60:
            return str(FIELD_ERRORS["tv_name"])
        if any(other.casefold() == name.casefold() for other, _ in tvs):
            return _("Another TV is named %(name)s. Pick another name.", name=name)
        owner = next((other for other, address in tvs if ip and address == ip), None)
        if owner:
            return _("%(owner)s already uses %(ip)s. Each TV needs its own address.", owner=owner, ip=ip)
        if not ip:
            return _("Add the TV's address. Find TVs fills it in.")
        return ""

    # Guided setup of one TV: find it, name it, pair it, then choose what it shows (the Templates page).

    def setup_paired(cfg):
        """The TV is paired: its status says so, or the setup's Pair step worked for its current address."""
        return bool(library.state("tv_status", {}).get("paired")) or (
            bool(cfg.tv.ip) and library.state(SETUP_PAIRED) == cfg.tv.ip)

    def tv_setup_page(values=None, error="", code=200, change=False):
        cfg = configs.load()
        paired = setup_paired(cfg)
        step = "find" if not cfg.tv.ip or error or change else "pair" if not paired else "done"
        values = values or {"tv_name": cfg.tv_name, "tv_ip": cfg.tv.ip, "tv_mac": cfg.tv.mac}
        return render_template("setup.html", step=step, values=values, error=error,
                               tv_network=suggested_network(cfg.tv.ip), discovery_autostart=not cfg.tv.ip and not demo,
                               has_apps=bool(apps.usable(cfg))), code

    @app.get("/tv/<tv>/setup")
    def tv_setup(tv):
        # "Change the address" after a failed pair opens the Find step again.
        return tv_setup_page(change=request.args.get("step") == "find")

    @app.post("/tv/<tv>/setup")
    def save_tv_setup(tv):
        """Step 1: the TV's name and address, then the Pair step."""
        values = {key: request.form.get(key, "").strip() for key in ("tv_name", "tv_ip", "tv_mac")}
        if not values["tv_name"]:
            return tv_setup_page(values, _("Give this TV a name."), 400)
        if not values["tv_ip"]:
            return tv_setup_page(values, _("Choose your TV, or enter its address yourself."), 400)
        shared = displays.configs.load()
        others = [(shared.tv_name, shared.tv.ip, "main"), *((item.name, item.tv.ip, item.id) for item in shared.displays)]
        owner = next((name for name, ip, owner_id in others if ip == values["tv_ip"] and owner_id != g.screen.id), None)
        if owner:
            return tv_setup_page(values, _("%(owner)s already uses %(ip)s. Each TV needs its own address.",
                                           owner=owner, ip=values["tv_ip"]), 400)

        def change(raw):
            raw["tv_name"] = values["tv_name"]
            raw["tv"].update(ip=values["tv_ip"], mac=values["tv_mac"])
        old_ip = configs.load().tv.ip
        try:
            configs.mutate(change)
        except ValidationError as error:
            return tv_setup_page(values, plain(error), 400)
        clear_recovery()
        if old_ip != values["tv_ip"]:  # a new address pairs again; the TV check sets it back if the old pairing works
            library.set_state("tv_status", {**library.state("tv_status", {}), "paired": False})
        return redirect(url_for("tv_setup"))

    @app.post("/tv/<tv>/setup/pair")
    def setup_pair(tv):
        """Step 2: pair, with the same command as TV settings. The page reloads when the job ends."""
        ctl, screen_library, cfg = g.screen.controller, g.screen.library, configs.load()
        if not cfg.tv.ip:
            return redirect(url_for("tv_setup"))
        name, address = cfg.tv_name, cfg.tv.ip

        def run():
            try:
                ctl.pair()
            except Busy:
                return "Another update is running. Try again in a moment.", "info"
            except Exception as error:
                app.logger.warning("pair failed: %s", failure(error))
                # The TV answered, but nobody selected Allow: Deny or a timed-out prompt raises a samsungtvws
                # ConnectionFailure (UnauthorizedError is one). television.pair says "Pairing was not completed"
                # when the TV closed without a token. A socket error or timeout means it did not answer.
                if isinstance(error, ConnectionFailure) or "Pairing was not completed" in str(error):
                    return (f"{name} answered, but Allow was not selected on the TV. Select Try again, "
                            "then select Allow on the TV within 30 seconds."), "error"
                return f"{name} did not answer. Check that it is on and that the address is right, then try again.", "error"
            screen_library.set_state(SETUP_PAIRED, address)
            screen_library.set_state("tv_status", {**screen_library.state("tv_status", {}), "paired": True})
            return f"{name} is paired.", "success"
        return queue("Pair TV", ("pair",), run, "tv_setup", place="setup", values={},
                     step_text="Waiting for you to select Allow on the TV")

    @app.route("/tvs/new", methods=["GET", "POST"])
    def add_tv():
        values = {key: request.form.get(key, "").strip() for key in ("name", "tv_ip", "tv_mac")}
        error = ""
        if request.method == "POST":
            error = add_tv_error(values)
            if not error:
                try:
                    display_id = displays.add(values["name"], values["tv_ip"], values["tv_mac"])
                except ValidationError as failed:
                    error = plain(failed)
                except ValueError as failed:
                    app.logger.warning("A TV could not be added: %s", failure(failed))
                    error = _("The TV could not be added. Try again.")
                else:
                    flash(_("%(name)s added. Next, pair it.", name=values["name"]), "success")
                    return redirect(url_for("tv_setup", tv=display_id))
        return render_template("add_tv.html", tv_network=suggested_network(configs.load().tv.ip), values=values,
                               discovery_autostart=not demo and request.method == "GET",
                               error=error), 400 if error else 200

    @app.post("/tvs/discover")
    def discover_tvs():
        if demo:
            return {"error": _("TV discovery is unavailable in demo mode.")}, 400
        try:
            devices = app.extensions["tv_discovery"].scan(request.form.get("network", ""))
            return {"devices": devices}
        except DiscoveryBusy as error:
            return {"error": str(error)}, 429
        except ValueError as error:
            return {"error": str(error)}, 400

    @app.post("/settings")
    def save_settings():
        def change(raw):
            form = request.form
            raw["tv_name"] = form.get("tv_name", raw["tv_name"]).strip()
            raw["site"].update(
                path=form.get("site_path", "").strip(),
                entry=form.get("site_entry", "index.html").strip(),
                refresh_minutes=int(form.get("site_refresh", 15)),
                ready_selector=form.get("ready_selector", "").strip(),
                providers=json.loads(form["inherited_providers"]) if "inherited_providers" in form else form.getlist("providers"),
                data=json.loads(form.get("site_data", "{}")),
            )
            raw["timezone"] = timezones.normalize(form.get("timezone", "UTC"))  # "pst" -> America/Los_Angeles; "EST" stays
            raw["art"].update(
                enabled="art_enabled" in form,
                order=form.get("order", "shuffle"),
                change_at=form.get("change_at", "00:00"),
                sources=form.getlist("sources"),
            )
            ip = form.get("tv_ip", "").strip()
            # A page opened before address recovery posts the old address back unchanged: keep the new one.
            shown = form.get("tv_ip_shown")
            if shown is not None and ip == shown.strip() and raw["tv"]["ip"] != ip:
                ip = raw["tv"]["ip"]
            raw["tv"].update(
                ip=ip,
                mac=form.get("tv_mac", "").strip(),
                broadcast=form.get("broadcast", "255.255.255.255").strip(),
            )
            raw["mats"] = form.get("mats", raw["mats"])

        recovery = g.screen.controller.recovery

        def save():
            if g.screen.id == "main":
                configs.mutate(change)
            else:
                configs.mutate(change, inherit_site="shared_site" in request.form)
            if recovery is not None:
                recovery.clear_proposal(configs.load())  # under the recovery's state lock
            else:
                tv_recovery.clear_proposal(library, configs.load())
        return operation(save, "tv_settings")

    @app.post("/pair")
    def pair():
        ctl, name = g.screen.controller, request.endpoint
        if not configs.load().tv.ip:
            flash(_("Save the TV's address first."), "error")
            return redirect(url_for("tv_settings", _anchor="connection"))
        def run():
            text, category = saved(ctl.pair, name)
            return (lazy_gettext("TV paired.") if category == "success" else text), category
        return queue(lazy_gettext("Pair TV"), ("pair",), run, "tv_settings",
                     step_text="Waiting for you to select Allow on the TV")

    @app.post("/wake")
    def wake_now():
        endpoint, values = back_page()
        return display_operation(lazy_gettext("Turn on now"), ("wake",), lambda ctl: ctl.wake_screen(), endpoint, values=values,
                                 step_text="Turning the TV on")

    def activity_record():
        """The record with times in the TV's own timezone, already formatted for people."""
        record, zones = jobs.snapshot(), {}
        for entry in (entry for entries in record.values() for entry in entries):
            if entry["tv"] not in zones:
                try:
                    zones[entry["tv"]] = ZoneInfo(displays.get(entry["tv"]).configs.load().timezone)
                except ValueError:
                    zones[entry["tv"]] = None  # the TV was removed; keep the server's time
            stamp = entry["finished_at"] or entry["started_at"] or entry["queued_at"]
            moment = datetime.fromisoformat(stamp).astimezone(zones[entry["tv"]])
            seconds = entry["duration"]
            now = datetime.now(moment.tzinfo)
            if seconds is None:
                took = ""
            elif seconds < 60:
                took = _("%(seconds)s s", seconds=format_decimal(seconds, locale=current_locale()))
            else:
                took = _("%(num)s min", num=round(seconds / 60))
            entry.update(time=activity_time(moment, now), ago=ago(stamp, now), took=took)
        return record

    def activity_view(record):
        """The record ordered, filtered and grouped for people, from the page's query string."""
        args = request.args  # "only" and "show" are the names older links used
        return activity_lines(record, schedule=args.get("schedule") == "1",
                              filter_tv=args.get("filter_tv", args.get("only", "")),
                              outcome=args.get("outcome", args.get("show", "all")))

    @app.get("/activity.json")
    def activity_json():
        record = activity_record()
        if request.args.get("view") == "1":  # the drawer: the same view the page shows
            return {**record, "view": activity_view(record)}
        return record

    @app.get("/activity")
    def activity():
        return render_template("activity.html", activity=activity_view(activity_record()))

    @app.post("/activity/<job_id>/cancel")
    def cancel_job(job_id):
        job = jobs.get(job_id)
        if job is None or job.tv != g.screen.id:
            abort(404)
        cancelled = jobs.cancel(job_id)
        if request.accept_mimetypes.best == "application/json":
            if cancelled:
                return {"status": "cancelled"}
            return {"status": "started", "message": _("That command already started, so it cannot be cancelled.")}, 409
        flash(_("Cancelled.") if cancelled else _("That command already started, so it cannot be cancelled."),
              "success" if cancelled else "info")
        return redirect(url_for("activity"))

    analytics_web.register(app)
    return app


def seed_demo(library):
    if library.all():
        return
    from PIL import Image, ImageDraw

    for index, (title, colors) in enumerate(
        [
            ("Still water", ("#d7d2bf", "#7d9294", "#384f54")),
            ("Last light", ("#e4c8a5", "#bf8d6f", "#725b55")),
            ("A quiet landscape", ("#d0d5c8", "#909e7f", "#596953")),
        ]
    ):
        image = Image.new("RGB", (1600, 900), colors[0])
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 420, 1600, 900), fill=colors[1])
        draw.polygon(((0, 700), (500, 540), (1000, 700), (1600, 580), (1600, 900), (0, 900)), fill=colors[2])
        output = io.BytesIO()
        image.save(output, "JPEG")
        library.add(
            output.getvalue(),
            title=title,
            artist="Art Frames demo",
            source="demo",
            source_id=str(index),
            rights="Generated demo placeholder · not a museum artwork",
        )
