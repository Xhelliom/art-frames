Issue : codé

Tag `v0.1.2` d'upstream fusionné par une vraie fusion (commit f42751a).

**Fait**
- `app.js` n'appelle plus `crypto.randomUUID` (seul un commentaire le nomme).
- Version 0.1.2, dépendances d'upstream reprises, `pytest-xdist` gardé. `uv lock --check` et les fichiers
  `requirements*.lock` concordent avec `uv.lock`.
- `libatomic1` dans `renderer/Dockerfile`, actions de `release.yml` à jour.
- Conflits : `web.py` affiche « The layout is preparing data », toujours traduit (FR : « La vue prépare des
  données ») ; `test_app_install.py` garde la version de homelab, qui avait déjà la garde du kill (avec `ps -ww`).

**Vérifications (sous `unshare`)**
- test_static_hooks 2, test_app_install 152, test_web 54, test_i18n_tv 24, test_i18n 19 : tous passent ; ruff propre.
- `rsync` n'est pas installé sur la machine : sans lui, 5 tests de test_app_install échouent, sur la base
  comme après la fusion. Les 152 passent avec `nix shell nixpkgs#rsync`.

**Non vérifié** : l'image du renderer n'a pas été construite ; la suite complète revient à la CI de la PR.
