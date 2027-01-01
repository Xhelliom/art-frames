Issue : codé

# Œuvres : choisir plusieurs œuvres, avec une petite barre et des panneaux

## Fait
- « Choisir » à côté de « + », ou appui long : cases rondes, « N choisies », croix, « Tout choisir ».
- Barre du bas sur une ligne : Playlist, Ranger, Supprimer (une quatrième place tient). Panneaux avec le nombre d’œuvres, puis « Nouvelle… ».
- Retour ferme le panneau, puis le mode. Sans JavaScript, « Choisir » est un lien et les panneaux s’ouvrent aussi.
- Français (.po et .mo), docs/using.md, `tests/test_choose_artworks.py`.
- Captures 390 px claires et sombres sur la carte ; recette écrite, 4 étapes de 3 autres cartes réécrites.

## Ce qui change au-delà de la carte
- Ajouter à une playlist depuis Vos œuvres reste sur la grille (avant : saut vers la page Playlists), pour que les œuvres restent choisies.
- La barre du choix d’Explorer et de Trouver est inchangée.
- 4 tests échouaient déjà sur la base (artiste et crédit Pexels cherchés dans la grille) : ils lisent maintenant la fiche.

## Vérifications
- Dernier lot de fichiers touchés ou voisins, rendu navigateur compris : 596 tests, dont 2 en échec, ensuite repris.
  Le test navigateur neuf est corrigé (6 verts, 3 fois de suite) ; `test_a_failed_download_does_not_stop_the_other_works`
  a échoué une fois avec 8 processus, puis passé 2 fois avec un seul. La suite complète est laissée à la CI.
- En navigateur (images d’essai) : les parcours de la carte, 360 px sans débordement, clavier, sans JavaScript.
- Pas essayé sur un vrai téléphone (appui long et geste Retour simulés dans Chromium).

## À savoir
- Commits locaux sur la branche ; rien n’est poussé.
