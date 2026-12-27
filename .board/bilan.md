Issue : codé

# En ce moment : un bandeau plus clair, avec des pictogrammes

## Fait
- Bandeau refait selon la maquette : mode et lien Planning, ce qui passe et pourquoi, cases de ce qui change, notes, bouton de retour.
- `playing_view()` rend des champs séparés. Le titre de l’œuvre n’est plus répété.
- La radio « Plus comme celle-ci » utilise le même bandeau.
- Français dans le catalogue `tv`.
- Captures à 390 px (clair et sombre) publiées sur la carte ; aucun débordement mesuré à 360 px.

## Écarts avec la maquette
- Une troisième case apparaît, sur toute la largeur, quand trois changements sont à dire (œuvre suivante ou rotation, fin du bloc, suite).
- Gardés parce que « tous les cas restent dits » : « redessinée toutes les… », « Prévu, pas encore à l’écran », « réglage de cette télé » (lien), télé en pause (ligne de note).
- Le lien « Playlists » est devenu le nom de la playlist, cliquable.
- La suite d’un choix à la main dit « Ma sélection », sans « retour aux œuvres en continu », comme la maquette.

## Vérifications
- 738 tests des modules touchés ou voisins : verts. Ruff : deux remarques corrigées ensuite.
- La suite complète est laissée à la CI.
- Non capturés : vues qui alternent et télé en pause (couvertes par les tests, pas vues à l’écran).
