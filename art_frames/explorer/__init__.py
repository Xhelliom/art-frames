"""Explorer's local catalogue: the works of each museum that may be browsed, with their thumbnails on disk.

``Catalogue`` (catalogue.py) holds them, ``rules`` files them under categories, epochs and collections,
``listings`` reads each museum's whole collection, and ``Filler`` (filler.py) runs the listings at night.
The study behind it, with its figures, is docs/explorer.md.
"""

from .catalogue import Catalogue
from .filler import Filler

__all__ = ["Catalogue", "Filler"]
