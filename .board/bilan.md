Issue : codé

# Trouver des œuvres sur téléphone : la même grille, la même barre, les filtres repliés

## Fait
- Vignettes, « À vous », « Choisir » ou appui long, barre Ajouter / Playlist / Ranger / Afficher, panneaux, fiche, avancement : ceux d’Explorer, dans le même code (`_works.html`, appelé par les deux pages ; `app.js`).
- Ancienne barre, ses cases, son aperçu, leur JS, CSS et traductions : retirés.
- Téléphone : filtres derrière le bouton à côté de la recherche, avec leur nombre ; tous y sont, chacun se retire (la croix manquait à « Époque des photos »). Le bouton marche sans JavaScript.
- Réponses des musées sur une ligne repliée ; un musée en panne ou lent s’y voit sans déplier.
- Badges de contenu signalé sur la vignette et dans la fiche. Grille, mosaïque, liste sur grand écran ; grille seule sur téléphone.
- Après une action réussie le choix se ferme, comme dans Explorer ; il n’est gardé que si le serveur refuse.
- docs/using.md, tests, français (.po, .mo). docs/recherche.md ne décrit pas l’écran : inchangé.

## Différences avec la maquette ou avec avant
- « Enregistrer cette recherche » (et « Recherches enregistrées ») reste sur sa propre ligne sous la recherche.
- Le nombre du bouton compte « 4K » (actif d’origine) et ne compte le contenu que s’il diffère du réglage du foyer, bien que sa puce soit colorée.
- Pas de « Plus comme celle-ci » dans la fiche d’un résultat : il n’existait pas.
- La liste « Dans » n’est plus dans la barre : on range avec « Ranger » (ou la fiche).
- L’onglet garde son nom « Trouver des œuvres ».
- Changer de page ou de filtre pendant un choix le perd, comme dans Explorer.

## Recettes
- Écrite sur la carte. Huit étapes d’autres cartes réécrites (« cocher » n’existe plus).
- Les étapes d’autres cartes qui nomment une puce de filtre n’ont pas été réécrites : sur téléphone, ouvrir d’abord le bouton.

## Vérifications
- Sous `unshare` : 372 tests verts sur les fichiers touchés et voisins, dont les deux parcours Chromium ; avant les derniers réglages, 897 tests sur un lot plus large, 5 échecs de libellés corrigés ensuite. La suite complète est laissée à la CI.
- Captures 390 px claires et sombres sur la carte ; 8 vignettes sans défiler ; pas de débordement à 360 px. Images d’essai dessinées.
- Pas essayé sur un vrai téléphone, ni « Afficher » sur une vraie télé.
- Commits locaux sur la branche ; rien n’est poussé.
