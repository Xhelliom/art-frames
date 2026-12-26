Issue : codé

**Fait**
- « Œuvres en continu » : une ligne sous chaque nom (« Seulement les œuvres que vous avez gardées », « Se remplit
  seule », « Œuvres choisies à la main »), l’état (dates, en attente) à la suite.
- Planning comparé à la maquette : en tête « En ce moment, automatique », le nom en grand, « jusqu’à …, puis … » ;
  interrupteurs allumés en jaune.
- Mêmes mots dans le bandeau « En ce moment », Playlists, Réglages du foyer, Vues et les modèles de journée.
- docs/using.md (nouveau Planning) et docs/configuration.md. Français dans translations/planning. Moteur et format
  enregistré inchangés.
- Correctif : sans vue installée et avec le fournisseur `art`, le bandeau dit aussi « Œuvres en continu », avec ou
  sans œuvre livrée (il disait « Œuvres »). Testé dans les deux cas, en français et en anglais.
- Captures 390 px et ordinateur sur la carte ; recette de cette carte écrite, trois recettes d’autres cartes
  mises à jour.

**Vérifications (sous `unshare`)** : 569 tests verts sur 19 fichiers avant le correctif ; après lui, 316 verts sur
10 fichiers liés au bandeau et aux libellés, ruff propre. Captures dans Chromium (avant le correctif), aucun
débordement, page Planning aussi sans JavaScript. La suite complète revient à la CI.

**Après l’échec de la CI (PR 65)** : un seul test tombait, `test_now_and_home_name_the_daily_artwork_and_when_it_changes`.
Il attendait l’ancien bandeau, sans « Œuvres en continu », et je n’avais pas lancé son fichier. Attentes mises à
jour ; `tests/test_tv_model.py` : 11 verts, ruff propre. Commit sur la branche de la carte, non poussé : la CI ne
repassera qu’une fois le commit repris dans la branche du lot.

**Écarts avec la maquette, laissés**
- Le titre « Planning » et sa phrase restent, comme sur les autres pages.
- Le lien « Noms, dates et nouvelles playlists » reste sous la liste, et la note sur minuit dans le formulaire.
- Les pastilles des playlists sont toutes jaunes (la maquette en montre une grise et une rose).

**À savoir**
- Les noms des modèles (« Les infos le matin, l’art le reste du jour ») ne changent pas, seules leurs descriptions.
- Une playlist qui ne suit que des collections est dite « Œuvres choisies à la main ».
- « Créer et faire tourner » (Playlists) reste : c’est le bouton, pas le nom du réglage.
