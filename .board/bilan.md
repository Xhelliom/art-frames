Issue : codé

# Œuvres sur téléphone : la grille et la fiche d’une œuvre

## Fait
- Grille à deux colonnes sur téléphone (plus sur ordinateur) ; toucher une vignette ouvre `/artwork/<id>`.
- Fiche : toutes les actions de l’ancienne carte, œuvre gardée et découverte ; Retour revient à la même collection et au même endroit ; œuvre disparue : grille et message.
- « + » réunit « Ajouter une image » et « Importer des images » ; la barre du bas n’apparaît qu’une case cochée ; « Activité » réduit à son pictogramme.
- docs/using.md, français (.po et .mo), tests adaptés et `tests/test_artwork_page.py`.
- Captures 390 px claires et sombres publiées sur la carte ; recette écrite, 18 étapes d’autres cartes réécrites.

## Écarts avec la maquette
- L’interrupteur reste « Tourne sur la télé » (la carte « En pause » le renomme) ; pas de bouton « Choisir » (carte suivante).
- Les rangées de la fiche se déplient sur place, elles n’ouvrent pas d’autres écrans.
- L’onglet garde « Trouver des œuvres », en 13 px sur téléphone pour que les quatre onglets tiennent.

## Vérifications
- 583 tests des fichiers touchés ou voisins : verts ; ruff propre. La suite complète est laissée à la CI.
- En navigateur (images d’essai) : 10 vignettes visibles à 390 px, pas de débordement à 360 px, retour au même défilement, ajout, import, suppression, Garder, et l’interrupteur sans JavaScript.
- Pas essayé sur un vrai téléphone.

## À savoir
- Sur la fiche, éteindre « Tourne sur la télé » ne met à jour la ligne « Playlists » qu’au rechargement.
- Commits locaux 7887d99 et b7c876c ; rien n’est poussé.
