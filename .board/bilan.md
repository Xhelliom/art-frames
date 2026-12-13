Issue : codé

# Playlists prêtes à l’emploi suivies des thèmes d’Explorer

## Fait
- Chacune des dix playlists prêtes suit un thème d’Explorer (`follows = ["collection:…"]`).
- « Ajouter » importe tout de suite les premières œuvres du thème (jusqu’à 5), tirées du catalogue local,
  puis une nouvelle à son tour. Le catalogue est reclassé à ce moment-là, sans attendre la nuit.
- Nouveaux thèmes : Noël, printemps, été, automne, nuit, Japon (peintures seulement, sans nudité ni violence
  pour les cinq premiers, donc pas de Massacre des Innocents à Noël). Libellés français.
- Réutilisés : « Neige et hiver » (hiver, neige), « Au bord de la mer », « Bouquets et natures mortes ».
- Un thème suivi mais sous les 40 œuvres n’est plus annoncé « Rien à prendre ».
- Tests sans réseau dans `tests/test_ready_playlists.py`.

## À savoir
- La carte disait `works = [ ]` : les fichiers listaient en fait 21 à 35 œuvres choisies à la main (commit
  ee4505e). Elles sont conservées et toujours importées (avec réseau). Les retirer reste à décider ; la
  vérification en ligne de ces listes (carte précédente) n’était pas terminée.
- Avant la première nuit d’Explorer, le catalogue est vide : le thème n’apporte rien.
- Comme partout, les fichiers image viennent du musée à l’import ; le catalogue ne garde que les vignettes.
- « Japon (estampes) » : Explorer n’a aucune estampe, son thème apporte donc des peintures japonaises.
- Les thèmes se reconnaissent aux mots des titres et sujets : quelques erreurs de classement possibles,
  non mesurées sur un vrai catalogue.
