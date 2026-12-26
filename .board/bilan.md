Issue : codé

**Fait**
- `/state` : l’œuvre à l’écran et celle du jour ont en plus `kind` (« discovery » ou « selection », donc gardée) et `reason`
  (la phrase de la page, dans la langue du foyer). `radio` donne le nom et la fin de la radio en cours, ou `null`.
- `POST /radio` lance « Plus comme celle-ci » depuis une œuvre, avec les choix par défaut du formulaire (toutes les étiquettes
  sauf l’époque, 15 min, 2 h). `POST /radio/next` passe à la suivante. `POST /resume` l’arrête.
- `hide` sur l’œuvre à l’écran la remplace aussitôt, sur chaque télé qui l’a. La réponse donne alors les tâches (`jobs`).
- La page et l’API appellent les mêmes fonctions : filtres, musées, « seen » et liste noire sont donc ceux du moteur.
- docs/api.md décrit tout cela, avec un exemple de `/state` et de lancement.

**Choix à connaître**
- Comme `/show`, `/radio` ne quitte pas un programme, sauf avec `"artMode": true`. `/radio/next` ne le fait jamais.
- `reason` est vide dès que l’œuvre est gardée.
- `hide` sur une œuvre qui n’est sur aucune télé répond exactement comme avant, sans `jobs`.
- `/jobs` a de nouvelles raisons de refus : not-ready, no-radio, nothing-close, no-catalogue, museum-failed.
- Aucun nouveau libellé : les traductions existantes servent, .po et .mo ne changent pas.
- Pas de recette ni de rendu publié : aucun écran ne change ici, l’usage viendra avec l’écran de Cimaise.

**Vérifications (sous `unshare`)** : 15 tests dans tests/test_api_radio.py et les fichiers voisins (API, page de la radio,
« En ce moment », Découverte, web), verts ; ruff et traductions propres. La suite complète revient à la CI.

**Pas vérifié** : rien sur une vraie télé, avec de vrais musées ou depuis Cimaise.
