Issue : partiel

Carte « Remplir maintenant » ajoute vraiment 200 œuvres nouvelles par musée.

Fait (78e68e0)
- Une vignette déjà sur le disque n'est plus comptée dans les 200 ; une vignette en échec ne l'était déjà pas.
- Un musée arrêté avant 200 sans échec est dit « plus rien à ajouter pour l'instant » (page et journal).
- Tests : vignette présente ou en échec, musée épuisé, dossier plein.

Déjà présent sur la base (88729ee)
- 200 → 400 → 600 → 699 : `test_each_series_adds_200_new_works_of_the_nga_and_explorer_counts_them`.

Pas fait : le plafond d'environ 192 n'est pas expliqué
- Non reproduit. Avec un vrai index NGA (2 435 peintures et photos) et des images simulées, sans réseau :
  200, 400 puis 600 visibles, la liste va jusqu'au bout.
- Côté serveur, Explorer rend les 600 œuvres sur 13 pages, sans doublon ni coupure.
- 192 = 4 pages de 48 : le défilement automatique est une piste, non vérifiée (Chrome n'atteignait pas le serveur local).
- Les journaux du constat (16:13 à 16:21) précèdent 88729ee (16:34), qui a touché au remplissage.
- Pour trancher, sur le pod : compter avant et après une série les lignes NGA avec `thumb_bytes` non nul,
  vérifier que le dossier de données survit aux redémarrages, et noter où le 192 s'affiche (compteur ou grille).

Vérifications
- test_explorer (86), test_explorer_page (25), test_i18n (19) verts sous `unshare` ; `ruff check` et
  `translations.py check` verts. Suite complète et CI : non lancées, rien n'est poussé. Aucune capture.
