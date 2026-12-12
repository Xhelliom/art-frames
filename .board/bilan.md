Issue : codé

**Fait** (`art_frames/library.py`)
- Deux tables, créées vides à l’ouverture : `collections` et `collection_artworks`. La version du schéma ne change pas : une version plus ancienne ouvre toujours le catalogue et les ignore.
- Créer, renommer, supprimer, ranger, retirer, lister avec compteurs, œuvres d’une collection, œuvres sans collection.
- Une œuvre peut être dans zéro, une ou plusieurs collections. Ranger une découverte la garde. Aucune opération ne supprime une œuvre.
- Nom unique sans tenir compte des majuscules, accents compris (« Été » = « ÉTÉ »), et des espaces en trop.
- Trois messages d’erreur traduits en français, et un mot dans `docs/architecture.md`.

**À savoir pour les cartes suivantes**
- La clé est vide tant qu’aucune application n’a désigné la collection. `Library.collection_for(nom)` la pose : elle cherche par clé, puis par nom, sinon crée la collection. C’est le §6 de l’étude, prêt pour le champ `collection` de l’API, que rien n’appelle encore.
- Conséquence : une collection créée à la main puis renommée **avant** le premier envoi de l’application n’est pas reconnue sous son ancien nom ; l’application en crée une autre.
- « Sans collection » ne liste que les œuvres gardées, pas les découvertes.
- Ranger dans une collection supprimée est refusé ; une œuvre supprimée entre-temps est laissée de côté.

**Vérifié**
- `tests/test_collections.py` : 17 tests, un par critère au moins, dont l’ouverture d’un catalogue d’avant les collections.
- `ruff` et `translations.py check` passent. La suite complète revient à la CI de la PR.

**Pas fait, hors de la carte** : aucun écran, aucune route, aucun lien avec les playlists. Donc ni capture ni recette.
