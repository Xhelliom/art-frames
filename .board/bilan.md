Issue : codé

Audit écrit dans `docs/audit-interface.md` (commité, non poussé), avec les trois compléments de l'opérateur
(automatique ou à la main, retrait de « Ce qui tourne », ordre du menu). Aucun code de l'application modifié.

## Fait
- 13 points confus vérifiés dans le code, dont un défaut : « True œuvre » / « False œuvre » sur la page Playlists.
- Point 2 corrigé après relecture (reproduit en démo) : le flou est « le planning reprend (Œuvres) » quand un choix
  finit hors créneau, pas l'annonce de la vue de 17:00, qui était juste. Cartes 3 et 4 ajustées.
- Choix de la source par bloc « Œuvres » étudié : ce que le moteur sait, ce qui manque, les priorités.
- Retrait de l'onglet « Ce qui tourne » : où va chaque réglage, avec une ou deux télés.
- 7 cartes proposées, dans l'ordre, et 5 questions à l'opérateur.
- Appli lancée en démo avec des données à part ; captures et document publiés sur la carte ; serveur arrêté.

## Pas fait
- Aucune carte créée : la demande dit « Ne créer aucune carte » (l'en-tête générique d'exploration disait le contraire).
- Deux télés : lu dans le code, pas essayé. Rien essayé sur une vraie télé.
- Pas de tests lancés : document seul.
