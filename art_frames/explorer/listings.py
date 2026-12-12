"""How to read each museum's whole collection, a small step at a time.

A listing has KEY, HOSTS and WORKERS (thumbnails downloaded at once), ``due(progress, now)``, which says whether to
start one ("complete", "changes" or None), and ``step(task) -> Step``. A step makes a few requests at most and says
where it got to (a cursor of plain JSON values), so that the filler can stop after any of them. It raises when the
museum does not answer: nothing is saved, and the same step is made again later.

The adapters judge the works: a listing only finds them. Left out, for now (docs/explorer.md, section 7): Chicago
and Cleveland, which have no 4K image, Getty, whose records have no subjects, so that the search's own filters would
hide every one of their works; and the Rijksmuseum's photographs, scanned with their mounts.
"""

from __future__ import annotations

import csv
import http.client
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode
from xml.etree import ElementTree

from ..network import FetchError, download, fetch, get_json
from ..providers import commons, met, nga, rijks
from ..providers.base import import_size, pixels
from . import rules

HOUR, DAY = 3600, 86_400
COMPLETE_EVERY = 28 * DAY
CHANGES_EVERY = 20 * HOUR  # once a night
OVERLAP = 2 * DAY  # changes are asked from a little earlier: museums publish them late
REFUSALS = (403, 429, 503)  # a limit or a shield: stop asking for a while
GONE = (404, 410)
MAX_TRIES = 4  # an object that still cannot be read is left until the next complete listing


@dataclass
class Task:
    """What a step may use."""

    catalogue: object
    cursor: dict
    complete: bool
    since: float  # when the listing before this one started; 0: never
    errors: int  # how many times in a row this step failed
    folder: Path  # for large files
    wait: object  # wait(seconds): pause, or raise when the filler must stop


@dataclass
class Step:
    cursor: dict | None  # where to go on; None: the listing is over
    works: list = field(default_factory=list)  # to add or update
    seen: list = field(default_factory=list)  # IDs the museum still has, without reading them again
    gone: list = field(default_factory=list)  # IDs it no longer offers
    queue: list = field(default_factory=list)  # IDs to read later
    read: list = field(default_factory=list)  # IDs to take off that queue
    unread: list = field(default_factory=list)  # IDs that could not be read this time


def _monthly(progress, now):
    if now - progress["complete_at"] >= COMPLETE_EVERY:
        return "complete"
    return "changes" if now - progress["listed_at"] >= CHANGES_EVERY else None


def _date(timestamp):
    return datetime.fromtimestamp(timestamp - OVERLAP, UTC).strftime("%Y-%m-%d")


class Listing:
    SPACING = 0  # seconds between the starts of two of its calls, or batches of calls

    def __init__(self):
        self.asked = None

    def left(self):
        return 0 if self.asked is None else self.asked + self.SPACING - time.monotonic()

    def ready(self):
        """Whether a step can start now; if not, it waits for its turn."""
        return self.left() <= 0

    def turn(self, task):
        if (left := self.left()) > 0:
            task.wait(left)
        self.asked = time.monotonic()


class NGA(Listing):
    """Its dataset is on disk already (providers/nga.py): no request at all."""

    KEY, HOSTS, WORKERS = "nga", nga.HOSTS, 4
    STEP = 200

    def due(self, progress, now):
        return "complete" if nga.updated_at() > progress["started_at"] else None

    def step(self, task):
        rows = nga.browse(task.cursor.get("after", 0), self.STEP)
        works = [{**item, "small": item["thumb"].replace("!640,640", "!400,400")} for _, item in rows]
        return Step({"after": rows[-1][0]} if len(rows) == self.STEP else None, works)


class Rijks(Listing):
    """The set of paintings over OAI-PMH, 50 records a page. Only the size of the image is missing there."""

    KEY, HOSTS, WORKERS = "rijks", rijks.HOSTS, 4
    OAI = "https://data.rijksmuseum.nl/oai"
    PAINTINGS, TOP_1000 = "261208", "260214"
    # Sets that say nothing of a painting: all the published objects, those in the public domain, and so on.
    GENERAL = {PAINTINGS, TOP_1000, "260213", "260212", "260238", "260239", "260241", "260251"}
    NS = {
        "oai": "http://www.openarchives.org/OAI/2.0/", "edm": "http://www.europeana.eu/schemas/edm/",
        "ore": "http://www.openarchives.org/ore/terms/", "dc": "http://purl.org/dc/elements/1.1/",
        "dcterms": "http://purl.org/dc/terms/", "skos": "http://www.w3.org/2004/02/skos/core#",
    }
    ABOUT = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}about"
    RESOURCE = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}resource"
    LANG = "{http://www.w3.org/XML/1998/namespace}lang"

    due = staticmethod(_monthly)

    def step(self, task):
        token = task.cursor.get("token")
        params = {"verb": "ListRecords", "metadataPrefix": "edm", "set": self.PAINTINGS}
        if token:
            params = {"verb": "ListRecords", "resumptionToken": token}
        elif not task.complete:
            params["from"] = _date(task.since)
        data = fetch(f"{self.OAI}?{urlencode(params)}", hosts=self.HOSTS, limit=16_000_000)
        try:
            if b"<!DOCTYPE" in data:
                raise ValueError("unexpected document type")
            page = ElementTree.fromstring(data)
        except (ElementTree.ParseError, ValueError) as error:
            raise FetchError("The Rijksmuseum sent an unreadable list") from error
        refused = page.find("oai:error", self.NS)
        if refused is not None:
            if refused.get("code") == "noRecordsMatch":
                return Step(None)
            if refused.get("code") == "badResumptionToken" and token:
                return Step({})  # too old: the list starts again, works already stored are only updated
            raise FetchError("The Rijksmuseum refused the request")
        found, gone = [], []
        for record in page.iterfind(".//oai:record", self.NS):
            object_id = (record.findtext("oai:header/oai:identifier", "", self.NS)).rsplit("/", 1)[-1]
            if not object_id.isdigit():
                continue
            try:
                found.append(self._read(object_id, record))
            except (ValueError, AttributeError, KeyError):  # deleted, not free, or no painting in this record
                gone.append(object_id)
        known = task.catalogue.known(self.KEY, [item["source_id"] for item in found])
        lenient = task.errors >= MAX_TRIES

        def sized(item):
            old = known.get(item["source_id"])
            if old and old["small"] == item["small"] and old["width"]:
                return {**item, "image": old["image"], "width": old["width"], "height": old["height"]}
            base = item["image"]
            try:
                info = get_json(base + "/info.json", hosts=self.HOSTS)
            except FetchError as error:
                # One broken image must not hold back the list for ever.
                if error.status in GONE or lenient and error.status not in REFUSALS:
                    return None
                raise
            size = pixels(info.get("width"), info.get("height"))
            if not size["width"]:
                return None
            original = (size["width"], size["height"])
            imported = import_size(*original, info.get("maxArea"))
            wanted = "max" if imported == original else f"{imported[0]},{imported[1]}"
            return {**item, "image": f"{base}/full/{wanted}/0/default.jpg", **pixels(*imported)}

        with ThreadPoolExecutor(max_workers=self.WORKERS) as pool:
            works = [item for item in pool.map(sized, found) if item]
        following = (page.findtext(".//oai:resumptionToken", "", self.NS) or "").strip()
        return Step({"token": following} if following else None, works, gone=gone)

    def _read(self, object_id, record):
        """The candidate of one record, as rijks.artwork() makes it, its size aside; ``image`` is the image's base
        address. Raises ValueError for a work we may not use."""
        ns = self.NS
        work, image = record.find(".//edm:ProvidedCHO", ns), record.find(".//ore:Aggregation", ns)
        rights = image.find("edm:rights", ns).get(self.RESOURCE, "").replace("http://", "https://", 1)
        license = rijks.OPEN_RIGHTS.get(rights)
        address = rijks.IMAGE.fullmatch(image.find("edm:isShownBy", ns).get(self.RESOURCE, ""))
        named = {}  # the people, types, subjects and sets the record names, by address
        for tag in ("edm:Agent", "skos:Concept"):
            for entry in record.iterfind(f".//{tag}", ns):
                named[entry.get(self.ABOUT)] = entry
        kinds = {self._label(named[e.get(self.RESOURCE)]) for e in work.iterfind("dc:type", ns)
                 if e.get(self.RESOURCE) in named}
        if not license or not address or kinds != {"painting"}:
            raise ValueError("This work is not a painting we may use")
        base = address[1]
        makers = [self._label(named[e.get(self.RESOURCE)]) for e in work.iterfind("dc:creator", ns)
                  if e.get(self.RESOURCE) in named]
        year = self._text(work.findall("dcterms:created", ns))
        begin, end = rules.years(year)
        codes = [match.get(self.RESOURCE, "") for e in work.iterfind("dc:subject", ns)
                 if e.get(self.RESOURCE) in named
                 for match in named[e.get(self.RESOURCE)].iterfind("skos:exactMatch", ns)]
        sets = [spec.text for spec in record.iterfind("oai:header/oai:setSpec", ns)]
        own = [named[f"{rijks.OBJECTS}{spec}"] for spec in sets
               if spec not in self.GENERAL and f"{rijks.OBJECTS}{spec}" in named]
        return {
            "source": self.KEY, "source_id": object_id, "title": self._text(work.findall("dc:title", ns))[:300],
            "artist": "; ".join(dict.fromkeys(filter(None, makers)))[:300] or "Unknown artist",
            "year": year, "begin_year": begin, "end_year": end, "work_type": "painting", "era": None,
            "subjects": rijks.iconclass(codes), "image": base, "thumb": f"{base}/full/!640,640/0/default.jpg",
            "small": f"{base}/full/!400,400/0/default.jpg", "source_url": rijks.OBJECTS + object_id,
            "license": license, "rights": "Public domain · Rijksmuseum" + (" (CC0)" if license == "CC0" else ""),
            "classification": "Painting", "department": self._label(own[0]) if own else "Paintings",
            "highlight": self.TOP_1000 in sets,
        }

    def _text(self, entries):
        """The English text among several, else the first one."""
        entries = [entry for entry in entries if entry.text]
        english = [entry for entry in entries if entry.get(self.LANG) == "en"]
        return (english or entries)[0].text.strip() if entries else ""

    def _label(self, entry):
        return self._text(entry.findall("skos:prefLabel", self.NS))


class Met(Listing):
    """Its list of all objects tells which to read (a CSV file of 340 MB); each is then one request, and the start
    of its image another."""

    TYPES = ("painting", "photograph")  # Explorer holds no print (docs/explorer.md), though a search offers them
    KEY, HOSTS, WORKERS = "met", met.HOSTS, 3
    LIST = "https://media.githubusercontent.com/media/metmuseum/openaccess/master/MetObjects.csv"
    LIST_HOSTS = {"media.githubusercontent.com"}
    MAX_LIST, RESUMES = 600_000_000, 20
    # One object a second: 180 in a row were then read without a refusal, against about 100 as fast as possible.
    STEP, SPACING = 12, 12
    MANY = 40_000  # changed objects: beyond, the complete list is shorter to read
    COLUMNS = {"Object ID", "Is Public Domain", "Classification", "Object Name"}

    due = staticmethod(_monthly)

    def step(self, task):
        stage = task.cursor.get("stage") or ("list" if task.complete else "changes")
        return getattr(self, "_" + stage)(task)

    def _list(self, task):
        path = task.folder / "met.csv.part"
        try:
            download(self.LIST, path, hosts=self.LIST_HOSTS, limit=self.MAX_LIST, resumes=self.RESUMES)
            listed = self._listed(path)
        finally:
            path.unlink(missing_ok=True)
        if not listed:
            raise FetchError("The Met's list of objects holds no painting")
        known = task.catalogue.ids(self.KEY)
        # Works already known are only marked: what changed in them comes with the changes.
        return Step({"stage": "changes" if task.since else "read"}, seen=[key for key in listed if key in known],
                    queue=[key for key in listed if key not in known])

    def _listed(self, path):
        media = [met.MEDIUM[kind] for kind in self.TYPES]
        names = {*media, *(medium[:-1] for medium in media)}
        with open(path, encoding="utf-8-sig", newline="") as stream:
            rows = csv.DictReader(stream)
            if not self.COLUMNS <= set(rows.fieldnames or ()):
                raise FetchError("The Met's list of objects has unexpected columns")
            listed = []
            for number, row in enumerate(rows):
                if number % 2000 == 0:
                    time.sleep(0.01)  # half a million rows: let the app's other threads run
                if row["Is Public Domain"] == "True" and {row["Classification"], row["Object Name"]} & names \
                        and (row["Object ID"] or "").isdigit():
                    listed.append(row["Object ID"])
            return listed

    def _changes(self, task):
        # All its objects at once would take 4 MB.
        raw = json.loads(fetch(f"{met.API}/v1/objects?metadataDate={_date(task.since)}", hosts=self.HOSTS,
                               limit=10_000_000))
        changed = [str(int(key)) for key in raw.get("objectIDs") or []]
        if len(changed) > self.MANY:  # the museum rewrote everything: read again only what we have
            changed = sorted(task.catalogue.ids(self.KEY).intersection(changed))
        return Step({"stage": "read"}, queue=changed)

    def _read(self, task):
        batch = task.catalogue.queued(self.KEY, self.STEP)
        if not batch:
            return Step(None)
        self.turn(task)
        with ThreadPoolExecutor(max_workers=self.WORKERS) as pool:
            results = list(pool.map(lambda entry: self._object(entry[0]), batch))
        if all(isinstance(result, Exception) for result in results):
            # One object that never answers must not hold back the others, which a silent museum does for all.
            if task.errors < MAX_TRIES:
                raise results[0]
        step = Step({"stage": "read"})
        for (key, tries), result in zip(batch, results, strict=True):
            if isinstance(result, Exception):
                (step.read if tries + 1 >= MAX_TRIES else step.unread).append(key)
                continue
            step.read.append(key)
            if result:
                step.works.append(result)
            else:
                step.gone.append(key)
        return step

    def _object(self, object_id):
        """One work; None when the museum does not offer it, the error when it did not answer."""
        try:
            data = met.record(object_id)
            item = met.candidate(object_id, data)
            if item["work_type"] not in self.TYPES:
                return None
            item |= met.image_size(item["image"])
        except FetchError as error:
            return None if error.status in GONE else error
        except (OSError, http.client.HTTPException) as error:
            return error
        except (ValueError, KeyError, TypeError) as error:
            return None if type(error) is ValueError else FetchError("The Met sent an unreadable record")
        begin, end = data.get("objectBeginDate"), data.get("objectEndDate")
        dated = isinstance(begin, int) and isinstance(end, int) and (begin, end) != (0, 0)
        return {**item, "small": item["thumb"], "begin_year": begin if dated else None, "end_year": end if dated else None,
                "department": data.get("department") or "", "classification": data.get("classification") or "",
                "highlight": bool(data.get("isHighlight"))}


class Commons(Listing):
    """Its search, cut into ranges of widths because it never lists more than 10,000 files. One call at a time,
    SPACING seconds apart."""

    KEY, HOSTS, WORKERS = "commons", commons.HOSTS, 1
    SPACING = 6
    STEP = 50
    MOST = 9_500  # files in a range, with a margin under the API's 10,000
    WIDEST = 200_000
    START = (("painting", 3840, 5000), ("painting", 5001, 8000), ("painting", 8001, WIDEST),
             ("photograph", 3658, 5000), ("photograph", 5001, 8000), ("photograph", 8001, WIDEST))
    THUMBNAIL = 500  # one of the widths Wikimedia serves, then reduced like the others
    MUSEUM = re.compile(
        r"(?:paintings?|collections?|works|photographs|images) (?:in|of|from|by) (?:the )?"
        r"((?:[^|]*\b)?(?:museum|gallery|galerie|musée|museo|muzeum|louvre|hermitage|rijksdienst|institute|"
        r"institut|nationalmuseum|staatsgalerie|pinakothek|kunsthalle)\b[^|]*)", re.IGNORECASE)

    def due(self, progress, now):
        return "complete" if now - progress["complete_at"] >= COMPLETE_EVERY else None

    def step(self, task):
        ranges = [tuple(entry) for entry in task.cursor.get("ranges", self.START)]
        kind, low, high = ranges[0]
        with commons.slowly(lambda: self.turn(task)):
            if "offset" not in task.cursor:
                total = commons.count(kind, low, high)
                if total > self.MOST and low < high:
                    # Narrow images are by far the most common: cut the open range near its start.
                    middle = low + (high - low) // 2 if high < self.WIDEST else min(low * 3 // 2, high - 1)
                    return Step({"ranges": [(kind, low, middle), (kind, middle + 1, high), *ranges[1:]]})
                if total:
                    return Step({"ranges": ranges, "offset": 0})
                return self._after(ranges)
            offset = task.cursor["offset"]
            items, more = commons.browse(kind, low, high, offset, self.STEP)
        works = [self._work(item) for item in items]
        offset += self.STEP
        if more and offset + self.STEP <= 10_000:
            return Step({"ranges": ranges, "offset": offset}, works)
        return self._after(ranges, works)

    @staticmethod
    def _after(ranges, works=()):
        return Step({"ranges": ranges[1:]} if ranges[1:] else None, list(works))

    def _work(self, item):
        begin, end = rules.years(item["year"])
        museum = next((match[1].strip() for text in item["categories"] if (match := self.MUSEUM.match(text))), "")
        museum = re.split(r"\b(?:in|at) (?:the )?", museum)[-1]  # "Paintings by Vermeer in the Mauritshuis"
        return {
            **{key: value for key, value in item.items() if key != "categories"},
            "small": re.sub(rf"/((?:lossy-page1-)?){commons.THUMBNAIL}px-", rf"/\g<1>{self.THUMBNAIL}px-", item["thumb"]),
            "begin_year": begin, "end_year": end, "department": museum[:120],
            "classification": item["work_type"].capitalize(),
        }


LISTINGS = {listing.KEY: listing for listing in (NGA(), Rijks(), Met(), Commons())}
