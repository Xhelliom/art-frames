Issue : codé

**Fait** (`web.py`, `library.py`, `jobs.py`, `_playlists.html`, `_works.html`, `gallery.html`, `discover.html`, `explorer.html`, `app.js`, `style.css`, traductions, `docs/using.md`)
- Un choix « Ranger dans » : Sans collection, une collection existante, ou « Nouvelle collection… » avec son nom.
- Il est dans l’import en masse, dans la barre des œuvres cochées de Trouver des œuvres et d’Explorer, et dans leur vue agrandie.
- Les œuvres ajoutées y sont rangées, et le message final nomme la collection.
- Après un import en masse, « Voir les nouvelles œuvres » ouvre la collection choisie.

**Choix faits**
- Le choix vaut pour tout ajout depuis la page : œuvres cochées, bouton d’une carte, ajout à une playlist, affichage sur la télé. La barre reste visible tant qu’une collection est choisie.
- Une image ou une œuvre déjà présente est rangée aussi, sans doublon. Si toutes les œuvres cochées sont déjà là, le bouton dit « Ranger … ».
- Le nom d’une collection qui existe déjà la réutilise.
- Si la collection a été supprimée entre-temps, rien n’est ajouté et la page le dit.

**Corrigé au passage**
- Le bilan de l’import en masse (« 3 importées… ») ne s’affichait pas : son adresse était mal formée. Le défaut était là avant cette carte.

**À savoir**
- « Ajouter une image » (une seule) ne propose pas de collection : la carte ne le demandait pas.
- Une nouvelle collection est créée même si toutes les images sont ensuite refusées ; elle reste vide.
- Ranger depuis un musée une œuvre déjà présente retélécharge son image.

**Vérifié**
- 13 tests ajoutés dans `tests/test_file_on_add.py`. Passent aussi les tests de l’import en masse, des collections, de Trouver des œuvres, d’Explorer, du vocabulaire et des traductions, ainsi que `ruff` et `translations.py check`.
- Parcours réel des trois pages dans un navigateur, en français, avec des œuvres d’essai ; mise en page vue à 1280 et 390 px. Captures sur la carte.
- Pas fait : la suite complète (CI de la PR), l’essai sur une vraie télé et avec de vrais musées. Le correctif du bilan d’import n’a pas de test automatique : il est vérifié dans le navigateur.
