Issue : codé

**Fait**
- « Plus comme celle-ci » est sous l’image d’« En ce moment », sur chaque œuvre de Vos œuvres (découvertes comprises) et d’Explorer.
- Le formulaire suit la maquette : image, étiquettes à retirer ou remettre (une au moins), rythme, durée, télé s’il y en a
  plusieurs, « Lancer sur … ». Il s’ouvre par-dessus la page ; sans JavaScript, c’est une page à part.
- Pendant la radio, « En ce moment » dit « Plus comme « Roses » », jusqu’à quand et ce qui suit, avec Garder, Ne plus montrer,
  Suivante, Arrêter et « En faire une playlist ». Ensuite, « Y ajouter les œuvres gardées depuis » complète cette playlist.
- Le Planning dit « Radio en cours ». Sans mise en page installée, il nomme maintenant aussi tout autre choix à la main
  (défaut signalé par la carte du moteur).
- docs/using.md a une partie sur Découverte et la radio ; docs/architecture.md est à jour.

**Choix à connaître**
- Lancer mène à « En ce moment » de la télé choisie, même depuis Explorer : c’est là que sont les boutons de la radio.
- Pendant une radio, « Plus comme celle-ci » n’est pas proposé sur « En ce moment », comme dans la maquette. Il reste ailleurs.
- Comme « Afficher sur la TV », « Lancer » peut faire quitter un programme : c’est une demande directe. La suite de la radio, non.
- Après « Arrêter », l’image change au passage suivant (30 secondes environ).
- Les étiquettes viennent du moteur : il peut y en avoir plus que dans la maquette (« Bouquets et natures mortes »).

**Vérifications (sous `unshare`)** : 14 nouveaux tests dans tests/test_radio_page.py et les fichiers voisins, verts ; ruff et
traductions propres. Dans Chromium avec une fausse télé et un faux musée : clair et sombre, 390 px, aucun débordement
à 360 px, parcours sans JavaScript, aucune erreur de page. La suite complète revient à la CI.

**Pas vérifié** : rien sur une vraie télé, ni avec le vrai catalogue ou de vrais musées. Sur les captures, l’image nommée
« Roses » est un autre tableau : ce sont des exemples fictifs.
