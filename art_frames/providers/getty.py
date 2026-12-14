"""The J. Paul Getty Museum: its SPARQL endpoint, Linked Art records and IIIF manifests.

The CC0 notice on an object record ("License for Collection Metadata") covers only the record. An image is
open when its IIIF manifest and its view carry CC0 themselves: checked on 2026-12-05, such works offer
"Download image … for any purpose under Getty's Open Content Program" on their page, while the others
have only a thumbnail and no licence.

Only whole paintings come out: the main view, with Getty's "Open Content Quality" mark, in 4K, and with the
proportions of the unframed painting, so that it shows neither the frame nor a backdrop. The pixels
themselves are not examined.

Photographs are left out, as in doubt. On 2026-12-05, most of 1249 looked at were stereographs, parts of
albums, smaller than 4K or scanned with their mount. Even among those whose proportions matched the recorded
image and not the mount, some showed the mount, or were pale or stained.
"""

from __future__ import annotations

import re
from urllib.parse import urlencode

from ..network import get_json
from .base import LIMIT, Criteria, covers_4k, import_size, resolve

NAME = "J. Paul Getty Museum"
COLLECTION_URL = "https://www.getty.edu/art/collection/"
SPARQL = "https://data.getty.edu/museum/collection/sparql"
OBJECTS = "https://data.getty.edu/museum/collection/object/"
HOSTS = {"data.getty.edu", "media.getty.edu"}
THUMB_HOSTS = {"media.getty.edu"}
FILTERS = frozenset({"artist", "period", "work_type", "uhd"})
OFFERS = ("painting",)
OFFERS_4K = True
UNAVAILABLE = None
WORKERS = 6
CC0 = "http://creativecommons.org/publicdomain/zero/1.0/"
PAINTING, PHOTOGRAPH = "300033618", "300046300"  # Getty AAT types
WHOLE = "object-record-structure-whole"
UUID = r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}"
IMAGE = re.compile(rf"(https://media\.getty\.edu/iiif/image/{UUID})/full/(?:full|max)/0/default\.jpg")
MANIFEST = re.compile(r"https://media\.getty\.edu/iiif/manifest/3/[\w-]+")  # a UUID or a short code
PAGE = re.compile(r"https://www\.getty\.edu/art/collection/object/\w+")
PREFERRED = "http://vocab.getty.edu/aat/300404670"
MAIN_VIEW = re.compile(r"(front|main view|recto)\b(?!.*\b(detail|frame))", re.IGNORECASE)
UNFRAMED = frozenset({"Dimensions Set: Unframed", "Dimensions Set: Unframed (Display)"})
SIGHT = "Dimensions Set: Framed [Sight"  # what the frame leaves visible: the painting itself
SAME_SHAPE = 0.05  # how far the image's proportions may be from the painting's measured ones
# "(Dutch, 1619 - 1693)" at the end of a maker's description, which may hold parentheses of its own.
LIFE = re.compile(r"\s*\((?:[^()]|\([^()]*\))*\d(?:[^()]|\([^()]*\))*\)\s*$")


def _get(url):
    return get_json(url, hosts=HOSTS)


def _types(entry):
    return {str(kind.get("id", "")).rsplit("/", 1)[-1] for kind in entry.get("classified_as", [])}


def _title(data):
    names = [name for name in data.get("identified_by", []) if name.get("type") == "Name"]
    for name in names:
        if PREFERRED in {kind.get("id") for kind in name.get("classified_as", [])}:
            return str(name["content"]).strip()
    return ""


def _makers(production):
    """Each maker as Getty describes them ("Follower of …"), without nationality and dates."""
    makers = []
    for part in [production, *production.get("part", [])]:
        described = [
            str(text["content"])
            for text in part.get("referred_to_by", [])
            if "Producer Description" in {kind.get("_label") for kind in text.get("classified_as", [])}
        ]
        for name in described or [str(person["_label"]) for person in part.get("carried_out_by", [])]:
            makers.append(re.sub(r"^and\s+", "", LIFE.sub("", name).strip()))
    return "; ".join(dict.fromkeys(filter(None, makers))) or "Unknown artist"


def _proportions(data):
    """Width over height of every measured set: the unframed painting, its frame, its panel…"""
    sets = {}
    for dimension in data.get("dimension", []):
        for kind in dimension.get("classified_as", []):
            if kind.get("_label") in ("Width", "Height"):
                for group in dimension.get("member_of", []):
                    sets.setdefault(group["_label"], {})[kind["_label"]] = float(dimension["value"])
    return {
        label: size["Width"] / size["Height"]
        for label, size in sets.items()
        if size.get("Width", 0) > 0 and size.get("Height", 0) > 0
    }


def _shows_the_painting_alone(data, width, height):
    """Whether the image has the unframed painting's proportions, closer than any frame's or mount's."""
    sets = _proportions(data)
    unframed = [sets.pop(label) for label in UNFRAMED & sets.keys()]
    if len(unframed) != 1:
        return False
    away = abs(width / height / unframed[0] - 1)
    others = (shape for label, shape in sets.items() if not label.startswith(SIGHT))
    return away <= SAME_SHAPE and all(abs(width / height / shape - 1) > away for shape in others)


def _view(manifest, image):
    """The manifest's view of this image, once both the manifest and the view put it under CC0."""
    for view in manifest["items"]:
        body = IMAGE.fullmatch(view["items"][0]["items"][0]["body"]["id"])
        if body and body[1] == image:
            if manifest.get("rights") != CC0 or view.get("rights") != CC0:
                raise ValueError("This artwork's image is not under CC0")
            marks = {
                (word, value)
                for entry in view.get("metadata", [])
                for word in entry["label"].get("en", [])
                for value in entry["value"].get("en", [])
            }
            label = " ".join(view["label"]["en"])
            if ("Open Content Quality", "Yes") not in marks or not MAIN_VIEW.match(label):
                raise ValueError("This artwork has no good main view")
            return view
    raise ValueError("This artwork has no approved museum image available")


def _links(data, pattern):
    return next(link["id"] for link in data["subject_of"] if pattern.fullmatch(link["id"]))


def _read(object_id):
    data = _get(OBJECTS + object_id)
    kinds = _types(data)
    if data["id"] != OBJECTS + object_id or data["type"] != "HumanMadeObject":
        raise ValueError("This is not the museum record asked for")
    if PAINTING not in kinds or PHOTOGRAPH in kinds or WHOLE not in kinds:
        raise ValueError("Only whole paintings are sure enough")
    title, address = _title(data), IMAGE.fullmatch(data["representation"][0]["id"])
    if not title or not address:
        raise ValueError("This artwork has no approved museum image available")
    base = address[1]
    view = _view(_get(_links(data, MANIFEST)), base)
    original = (int(view["width"]), int(view["height"]))
    if not covers_4k(*original) or not _shows_the_painting_alone(data, *original):
        raise ValueError("This artwork has no good 4K image of the painting alone")
    width, height = import_size(*original)
    if not covers_4k(width, height):
        raise ValueError("This image cannot be imported in 4K")
    wanted = "max" if (width, height) == original else f"{width},{height}"
    production = data["produced_by"]
    dated = (production.get("timespan") or {}).get("identified_by") or [{}]
    return {
        "source": "getty",
        "source_id": object_id,
        "title": title[:300],
        "artist": _makers(production)[:300],
        "year": str(dated[0].get("content", "")),
        "work_type": "painting",
        "era": None,  # no photographs come out
        "subjects": [],  # its records give no subject terms we can read
        "license": "CC0",
        "rights": "Public domain · J. Paul Getty Museum (CC0, Open Content)",
        "source_url": _links(data, PAGE),
        "image": f"{base}/full/{wanted}/0/default.jpg",
        "thumb": f"{base}/full/!640,640/0/default.jpg",
        "width": width,  # of the image an import gets
        "height": height,
    }


def artwork(object_id):
    """A fresh record, checked again. Raises ValueError for a work we may not or cannot use."""
    object_id = str(object_id)
    if not re.fullmatch(UUID, object_id):
        raise ValueError("Invalid museum object ID")
    try:
        return _read(object_id)
    except (KeyError, IndexError, TypeError, AttributeError, StopIteration) as error:
        raise ValueError("This museum record could not be read") from error


def _query(criteria, words, offset):
    maker = "crm:P108i_was_produced_by/crm:P9_consists_of?/crm:P14_carried_out_by/rdfs:label ?name"
    if criteria.artist:
        match = f"?s {maker} . BIND(LCASE(?name) AS ?text)"
    else:
        match = f"?s rdfs:label ?title . OPTIONAL {{ ?s {maker} }} BIND(LCASE(CONCAT(?title, ' ', COALESCE(?name, ''))) AS ?text)"
    # The words hold letters and digits only, so they cannot leave their quotes.
    filters = [f'CONTAINS(?text, "{word}")' for word in words]
    if (criteria.date_begin, criteria.date_end) != (None, None):
        match += " ?s crm:P108i_was_produced_by/crm:P4_has_time-span ?span ."
        for bound, predicate, compare, end in (
            (criteria.date_begin, "P82b_end_of_the_end", ">=", "01-01T00:00:00"),
            (criteria.date_end, "P82a_begin_of_the_begin", "<=", "12-31T23:59:59"),
        ):
            if bound is not None:
                variable = "?last" if compare == ">=" else "?first"
                match += f" ?span crm:{predicate} {variable} ."
                year = max(1, min(int(bound), 9999))
                filters.append(f'{variable} {compare} "{year:04d}-{end}"^^xsd:dateTime')
    return (
        "PREFIX crm: <http://www.cidoc-crm.org/cidoc-crm/> PREFIX aat: <http://vocab.getty.edu/aat/> "
        "PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#> PREFIX xsd: <http://www.w3.org/2001/XMLSchema#> "
        f"SELECT DISTINCT ?s WHERE {{ ?s a crm:E22_Human-Made_Object ; crm:P2_has_type aat:{PAINTING} , "
        f"<https://data.getty.edu/local/thesaurus/{WHOLE}> ; crm:P138i_has_representation ?image . "
        f"{match} FILTER({' && '.join(filters)}) "
        f"FILTER NOT EXISTS {{ ?s crm:P2_has_type aat:{PHOTOGRAPH} }} }} "
        f"ORDER BY ?s LIMIT {LIMIT + 1} OFFSET {offset}"
    )


def search(criteria: Criteria, cursor: int | None = None):
    words = re.findall(r"[^\W_]+", criteria.query.lower())
    if not words or criteria.work_type not in (None, "painting"):
        return [], None
    page = cursor or 1
    url = f"{SPARQL}?{urlencode({'query': _query(criteria, words, (page - 1) * LIMIT)})}"
    ids = [row["s"]["value"].removeprefix(OBJECTS) for row in _get(url)["results"]["bindings"]]
    items = resolve(ids[:LIMIT], artwork, workers=WORKERS)
    return items, page + 1 if len(ids) > LIMIT else None
