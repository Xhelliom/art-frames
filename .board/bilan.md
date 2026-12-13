Issue : codé

# David Revoy sur Commons, dans la liste blanche d'artistes

## Fait (commit 403ab85)
- `commons_artists.json` : David Revoy, **15 fichiers choisis un à un** (les comptes qui les publient mêlent croquis, commandes et CC BY-SA), source `https://www.peppercarrot.com/`, CC BY 4.0 seulement.
- `commons.py` : un fichier choisi doit rester en CC BY 4.0, signé David Revoy, issu de peppercarrot.com, paysage ≥ 3840 × 2160. La recherche lit la liste en un appel et la filtre par les mots cherchés.
- Type *Illustration* : Commons l'annonce désormais. Une recherche « peintures » ne les montre pas.
- Crédit : « David Revoy · CC BY 4.0 · Wikimedia Commons », la forme déjà en place.
- `docs/fournisseurs-oeuvres.md` complété.
- Tests : `tests/test_commons_revoy.py` avec une réponse réelle enregistrée ; une ligne de `test_commons_artists.py` ajustée (la recherche fait un appel de plus).

## Vérifié
- 475 tests des fichiers touchés et voisins verts, `ruff check .` propre. Suite complète laissée à la CI.
- Les 15 vignettes regardées : illustrations finies, aucun croquis ni commande.
- Pas d'essai en direct de la recherche ni dans l'interface : Commons ne répondait plus depuis le serveur.

## Pas fait
- 15 et non 17 : *Light-in-the-Darkness* (2024) et *Signing-session-in-Paris* (2025) ne sont pas sur Commons.
- Explorer ne les liste pas (comme Heijnsbroek).

## À savoir
- *Magic system of Hereva* est dans les 17 de l'étude, mais c'est un schéma décoré (triangle et médaillons) : à retirer de `pages` si indésirable.
- Commons a d'autres illustrations 4K de Revoy hors de l'étude, notamment de 2025 et 2026 : non ajoutées.
