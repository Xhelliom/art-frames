Issue : codé

**Fait** (`web.py`, `library.py`, `gallery.html`, `delete-artworks.html`, `_playlists.html`, `style.css`, traductions, `docs/using.md`)
- Une œuvre de Ma sélection : « Supprimer » au pied de sa carte. La question s’ouvre sur place et nomme les playlists et les collections touchées.
- Les œuvres cochées : « Supprimer… » dans la barre du bas ouvre une page de confirmation avec les vignettes, les playlists et les collections. « Annuler » revient avec les œuvres toujours cochées.
- L’œuvre quitte ses playlists et ses collections, et tous ses fichiers image sont effacés (original, rendu, vignettes).
- `Library.delete` retire aussi l’œuvre du cycle de chaque playlist ; avant, seul celui de Ma sélection était nettoyé.

**Choix faits**
- Une playlist qui joue l’œuvre par une collection suivie est nommée aussi.
- Si un fichier ne peut pas être effacé, l’œuvre reste, cochée, et la page le dit.
- Une découverte ne se supprime pas ici : elle garde « Ne plus montrer ».

**À savoir**
- Une œuvre supprimée n’est plus retrouvée par les recherches automatiques. On peut la rajouter à la main, et une application qui la renvoie par l’API la recrée (déjà le cas avant).
- L’image déjà envoyée à la télé y reste jusqu’au prochain changement.

**Vérifié**
- 6 tests ajoutés dans `tests/test_delete_artworks.py`. Passent aussi les tests de la bibliothèque, des collections, des playlists suivies, des découvertes, des recherches, du web, du vocabulaire, du foyer et des traductions, ainsi que `ruff` et `translations.py check`.
- Parcours réel dans un navigateur, en français, à 1280 et 390 px, avec des images d’essai : captures sur la carte.
- Pas fait : la suite complète (CI de la PR) et l’essai sur une vraie télé.
