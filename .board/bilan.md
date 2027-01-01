Issue : codé

# Explorer sur téléphone : la grille et la fiche d’une œuvre

## Fait
- Grille d’un thème, d’une catégorie ou d’un musée : vignettes sur deux colonnes sur téléphone (plus sur ordinateur), sans texte dessous, titre et artiste pour le lecteur d’écran, « À vous », case sur chaque vignette.
- Haut réduit (flèche, nom, nombre ; période et département sur une ligne) ; la première page se réduit comme Vos œuvres.
- Fiche en plein écran sur téléphone : ajouter, afficher sur la TV, plus comme celle-ci, playlist, collection, dimensions, droits, fiche du musée, note « le musée ne décrit pas ». Retour du téléphone la ferme.
- La barre des cochées ne se montre que si une œuvre est cochée.
- Styles de vignette, de case, de fiche et rangées de playlist repris de « Vos œuvres ». Trouver des œuvres n’est pas touché.
- Français (.po, .mo), docs/using.md, tests/test_explorer_page.py ; captures 390 px claires et sombres ; recette écrite, étapes de 5 autres cartes réécrites.

## À savoir
- Sans JavaScript, chaque vignette garde ses faits et ses boutons dessous (une colonne sur téléphone), et la barre reste toujours visible, comme avant.
- La fiche garde le bouton « Cocher » de l’ancienne boîte, absent de la maquette.
- La fiche range avec la liste « Ranger dans » et un bouton « Ranger », pas avec des rangées comme les playlists : le choix reste valable pour les ajouts suivants, comme avant.
- L’appui long sur une vignette d’Explorer ne fait plus rien (le choix multiple est la carte suivante).
- web.py n’a pas eu à changer.

## Vérifications
- Sous `unshare` : test_explorer_page, test_static_hooks, test_radio_page, test_i18n, test_i18n_reglages, test_vocabulary, test_file_on_add, test_playlist_explorer, test_discovery_source : 158 verts. La suite complète est laissée à la CI.
- Chromium : 360, 390 et 1280 px sans débordement, clair et sombre ; 10 vignettes visibles à 390×844 ; suite chargée en descendant ; Retour rend la même position.
- Captures avec des images d’essai ; pas essayé sur un vrai téléphone.
- Commits locaux sur la branche ; rien n’est poussé.
