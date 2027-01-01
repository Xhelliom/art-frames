Issue : codé

# Œuvres : « En pause » au lieu de « Tourne sur la télé »

## Fait
- Fiche : interrupteur « En pause », « Ne passe plus toute seule, même en playlist ».
- Grille : vignette grisée, pictogramme pause, nom accessible. Filtre « En pause N », seulement s’il y en a.
- Barre du choix : « Mettre en pause », ou « Remettre » quand toutes les choisies sont en pause ; une seule écriture, sans refaire les images.
- La donnée reste `artwork.selected` : les œuvres déjà éteintes sont en pause sans migration.
- Enregistrer un cadrage ne touche plus à la pause : elle a ses propres routes.
- La phrase « Chaque œuvre ajoutée a « Tourne sur la télé » coché par défaut » est retirée.
- Français (.po, .mo), docs, `tests/test_pause.py` ; captures 390 px claires et sombres sur la carte ; recette écrite, 2 étapes d’autres cartes réécrites.
- Page Playlists : une œuvre en pause dit « En pause » (et non plus « Ne tourne pas sur la télé ») ; rien à changer dans Planning.
- docs/using.md ne demande plus d’activer « Plays on the TV » sur la fiche.

## À savoir
- Sans JavaScript, la barre montre « Mettre en pause » et « Remettre » ensemble quand la grille mêle les deux, et la fiche a un bouton « Enregistrer » pour la pause.
- Dans les captures de la carte, les images sont des images d’essai ; pas essayé sur un vrai téléphone.
- La liste de l’API (`kind=selection`) laisse déjà de côté les œuvres en pause ; seule sa doc a changé.
- Les études datées (docs/collections.md, docs/audit-interface.md) citent encore « Tourne sur la télé » : laissées telles quelles.

## Vérifications
- Fichiers de tests touchés et voisins, sous `unshare` : verts. La suite complète est laissée à la CI.
- En navigateur : 360, 390 et 1280 px sans débordement, clair et sombre, avec et sans JavaScript.
- Commits locaux sur la branche ; rien n’est poussé.
