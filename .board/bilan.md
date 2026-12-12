Issue : codé

**Fait**
- Explorer : l’onglet s’appelle « Thèmes » (« Themes »), avec le retour « ← Tous les thèmes ».
- Trouver des œuvres : « Cherchez parmi les œuvres du domaine public des musées », « Musée momentanément indisponible » et « Essayez un autre musée activé ».
- Glossaire de `docs/translating.md` : musée, collection, thème et playlist, selon le §4. `docs/using.md` est à jour ; les playlists n’y sont plus décrites comme des « themes ».
- Le code d’Explorer et ses adresses gardent leurs noms ; un commentaire l’explique dans `explorer/rules.py`.
- Un test de vocabulaire empêche le retour des anciens textes.

**Vérifié**
- Tests des fichiers touchés (Explorer, vocabulaire, traductions, web) : ils passent. `ruff` et `translations.py check` aussi.
- Pas d’essai dans un navigateur, donc pas de capture. La suite complète revient à la CI de la PR.

**Laissé tel quel, hors de la carte**
- La vue Matin, sans œuvre ni agenda, dit « Votre collection, à votre rythme. » : elle parle des œuvres du foyer, pas d’un musée. À revoir avec les cartes suivantes.
- Le site public (`site/index.html`), le README et l’étude `docs/explorer.md` parlent encore des collections des musées ou d’Explorer.
