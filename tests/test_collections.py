"""Collections (docs/collections.md): filing the artworks of Your artwork. Nothing here deletes an artwork."""

from datetime import UTC, datetime

import pytest

from art_frames.library import Library


@pytest.fixture
def works(library, image_bytes):
    return [library.add(image_bytes, title=f"Piece {i}") for i in range(3)]


def ids(rows):
    return {row["id"] for row in rows}


def counts(library):
    return {item["name"]: item["count"] for item in library.collections()}


def test_a_collection_is_created_empty_and_none_exists_by_default(library, works):
    assert library.collections() == []
    assert ids(library.works_without_collection()) == set(works)
    gallery = library.add_collection("  Ma   galerie ")
    [found] = library.collections()
    assert (found["id"], found["name"], found["count"]) == (gallery, "Ma galerie", 0)
    assert found["created_at"]
    assert library.collection_works(gallery) == []


@pytest.mark.parametrize("name", ["", "   ", "x" * 81])
def test_a_collection_needs_a_name_up_to_80_characters(library, name):
    gallery = library.add_collection("x" * 80)
    for change in (library.add_collection, library.collection_for,
                   lambda value: library.rename_collection(gallery, value)):
        with pytest.raises(ValueError):
            change(name)
    assert counts(library) == {"x" * 80: 0}


@pytest.mark.parametrize("same", ["Été", "ÉTÉ", "été", " été "])
def test_a_name_is_unique_whatever_its_case(library, same):
    library.add_collection("Été")
    sea = library.add_collection("Bord de mer")
    with pytest.raises(ValueError):
        library.add_collection(same)
    with pytest.raises(ValueError):
        library.rename_collection(sea, same)
    assert counts(library) == {"Été": 0, "Bord de mer": 0}


def test_renaming_keeps_the_works_and_can_change_only_the_case(library, works):
    gallery = library.add_collection("ma galerie")
    library.add_to_collection(gallery, works[:2])
    library.rename_collection(gallery, "Ma Galerie")
    assert counts(library) == {"Ma Galerie": 2}
    library.rename_collection(gallery, "Mes trouvailles")
    assert counts(library) == {"Mes trouvailles": 2}
    assert ids(library.collection_works(gallery)) == set(works[:2])


def test_an_artwork_can_be_in_two_collections_and_counts_once_in_each(library, works):
    gallery, sea = library.add_collection("Ma galerie"), library.add_collection("Bord de mer")
    assert library.add_to_collection(gallery, works[:2]) == 2
    assert library.add_to_collection(gallery, works[:2]) == 0  # already there
    assert library.add_to_collection(sea, [works[0], "removed-meanwhile"]) == 1
    assert counts(library) == {"Ma galerie": 2, "Bord de mer": 1}
    assert ids(library.collection_works(sea)) == {works[0]}
    assert ids(library.works_without_collection()) == {works[2]}


def test_taking_out_an_artwork_leaves_it_in_your_artwork_and_its_other_collections(library, works):
    gallery, sea = library.add_collection("Ma galerie"), library.add_collection("Bord de mer")
    for collection in (gallery, sea):
        library.add_to_collection(collection, works[:1])
    before = library.all()
    library.remove_from_collection(gallery, works[0])
    assert counts(library) == {"Ma galerie": 0, "Bord de mer": 1}
    library.remove_from_collection(sea, works[0])
    assert ids(library.works_without_collection()) == set(works)
    assert library.all() == before
    assert library.path_for(works[0], "original").exists()


def test_deleting_a_collection_deletes_no_artwork(library, works):
    gallery, sea = library.add_collection("Ma galerie"), library.add_collection("Bord de mer")
    library.add_to_collection(gallery, works)
    library.add_to_collection(sea, works[:1])
    before = library.all()
    library.delete_collection(gallery)
    assert counts(library) == {"Bord de mer": 1}
    assert library.all() == before
    assert all(library.path_for(art_id, "original").exists() for art_id in works)
    assert ids(library.works_without_collection()) == set(works[1:])
    library.add_collection("Ma galerie")  # its name is free again
    assert counts(library) == {"Bord de mer": 1, "Ma galerie": 0}


def test_deleting_an_artwork_takes_it_out_of_its_collections(library, works):
    gallery = library.add_collection("Ma galerie")
    library.add_to_collection(gallery, works)
    library.delete(works[0])
    assert counts(library) == {"Ma galerie": 2}


def test_filing_a_discovery_keeps_it(library, image_bytes):
    filed, other = (library.add(image_bytes, title=n, source="met", source_id=n, kind="discovery") for n in "12")
    shown = datetime(2026, 10, 1, tzinfo=UTC)
    for art_id in (filed, other):
        library.mark_shown(art_id, shown)
    assert library.works_without_collection() == []  # a discovery is not kept yet
    gallery = library.add_collection("Ma galerie")
    library.add_to_collection(gallery, [filed])
    assert library.get(filed)["kind"] == "selection"
    assert library.get(other)["kind"] == "discovery"
    assert library.purge(datetime(2026, 12, 1, tzinfo=UTC)) == [other]
    library.remove_from_collection(gallery, filed)
    assert ids(library.works_without_collection()) == {filed}  # still kept


def test_an_unknown_collection_is_refused_and_changes_nothing(library, image_bytes):
    found = library.add(image_bytes, title="Found", source="met", source_id="1", kind="discovery")
    for change in (lambda: library.add_to_collection("gone", [found]), lambda: library.collection_works("gone"),
                   lambda: library.rename_collection("gone", "Name"), lambda: library.delete_collection("gone")):
        with pytest.raises(ValueError):
            change()
    assert library.get(found)["kind"] == "discovery"


def test_an_application_finds_its_collection_after_it_was_renamed(library):
    gallery = library.add_collection("Ma galerie")
    assert library.collection_for("ma GALERIE") == gallery  # found by its name, which becomes the key
    library.rename_collection(gallery, "Mes trouvailles")
    assert library.collection_for("Ma galerie") == gallery
    assert library.collection_for("Mes trouvailles") == gallery  # a second name does not replace the key
    library.rename_collection(gallery, "Salon")
    assert library.collection_for("Ma galerie") == gallery
    library.add_collection("Ma galerie")  # someone may use the free name: the key still wins
    assert library.collection_for("Ma galerie") == gallery
    sea = library.collection_for("Bord de mer")
    assert library.collection_for("bord de mer") == sea != gallery
    assert counts(library) == {"Salon": 0, "Ma galerie": 0, "Bord de mer": 0}


def test_an_existing_catalog_opens_without_loss(library, works):
    playlist = library.add_playlist("Salon")
    library.add_to_playlist(playlist, works[:2])
    chosen = library.choose("2026-10-26")["id"]
    rows, playlists = library.all(), library.playlists()
    with library.connection() as db:  # a catalog from before collections
        db.execute("DROP TABLE playlist_collections")
        db.execute("DROP TABLE collection_artworks")
        db.execute("DROP TABLE collections")
        before = list(db.iterdump())
    reopened = Library(library.root)
    assert (reopened.all(), reopened.playlists(), reopened.collections()) == (rows, playlists, [])
    assert reopened.choose("2026-10-26")["id"] == chosen
    with reopened.connection() as db:
        assert set(before) <= set(db.iterdump())
        assert db.execute("SELECT version FROM schema_version").fetchone()[0] == 1  # an older version still opens it
    gallery = reopened.add_collection("Ma galerie")
    reopened.add_to_collection(gallery, works)
    assert counts(Library(library.root)) == {"Ma galerie": 3}  # opening again keeps what is filed
