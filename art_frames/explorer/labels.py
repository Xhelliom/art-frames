"""What the pages call Explorer's categories, epochs and themes (rules.py has their keys, and calls
themes "collections").

They are translated when a page is drawn. A museum's departments keep its own words.
"""

from flask_babel import lazy_gettext, lazy_pgettext

CATEGORIES = {
    "portraits": lazy_pgettext("category of works", "Portraits"),
    "still-life": lazy_pgettext("category of works", "Flowers and still lifes"),
    "myths": lazy_pgettext("category of works", "Myths, religion and history"),
    "sea": lazy_pgettext("category of works", "Sea and boats"),
    "cities": lazy_pgettext("category of works", "Cities and monuments"),
    "landscapes": lazy_pgettext("category of works", "Landscapes"),
    "animals": lazy_pgettext("category of works", "Animals"),
    "daily-life": lazy_pgettext("category of works", "Daily life"),
    "photographs": lazy_pgettext("category of works", "Photographs"),
    "asia": lazy_pgettext("category of works", "Arts of Asia"),
}
EPOCHS = {  # (the years, the style): the style only holds for Europe
    "before-1400": (lazy_gettext("Before 1400"), lazy_gettext("Antiquity and Middle Ages")),
    "1400-1599": ("1400 – 1599", lazy_gettext("Renaissance")),
    "1600-1699": ("1600 – 1699", lazy_gettext("Golden Age and Baroque")),
    "1700-1799": ("1700 – 1799", lazy_gettext("Enlightenment")),
    "1800-1869": ("1800 – 1869", lazy_gettext("Romanticism and Realism")),
    "1870-1914": ("1870 – 1914", lazy_gettext("Impressionism and Belle Époque")),
    "since-1915": (lazy_gettext("Since 1915"), lazy_gettext("Modern art")),
}
STYLELESS = ("asia", "photographs")  # the categories whose epochs are years alone
COLLECTIONS = {
    "impressionists": lazy_gettext("The Impressionists"),
    "dutch-golden-age": lazy_gettext("The Dutch Golden Age"),
    "masterpieces": lazy_gettext("Museum masterpieces"),
    "seaside": lazy_gettext("By the sea"),
    "bouquets": lazy_gettext("Bouquets and still lifes"),
    "winter": lazy_gettext("Snow and winter"),
    "american-wilderness": lazy_gettext("The American wilderness"),
    "venice": lazy_gettext("Venice"),
    "asian-scrolls": lazy_gettext("Scrolls and screens of Asia"),
    "early-photography": lazy_gettext("The beginnings of photography"),
    "christmas": lazy_gettext("Christmas and the Nativity"),
    "spring": lazy_gettext("Spring in painting"),
    "summer": lazy_gettext("Summer in painting"),
    "autumn": lazy_gettext("Autumn in painting"),
    "night": lazy_gettext("Night and twilight"),
    "japan": lazy_gettext("Painters of Japan"),
}


def epoch(key, category=None):
    """An epoch in words. Photographs and Asian art get the years alone."""
    years, style = EPOCHS[key]
    return str(years) if category in STYLELESS else f"{years} · {style}"
