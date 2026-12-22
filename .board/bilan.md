Issue : codé

PR : https://github.com/Xhelliom/art-frames/pull/57 (base homelab).

Fait : le groupe « Foyer » du menu devient « Contenu » (Œuvres, puis Vues et chaque vue) et « Réglages »
(Réglages du foyer, Serveur). Adresses, conditions d’affichage et bloc de la télé inchangés. `docs/using.md`
mis à jour, entrée « Household » retirée du catalogue `commun` (« Content » et « Settings » réutilisés des
catalogues `filtres` et `reglages`). Captures ordinateur et téléphone publiées sur la carte.

Tests : test_app_shell (un test ajouté), test_i18n_commun (mis à jour), test_apps_page, test_i18n : 82 verts ;
ruff et translations.py check verts. Suite complète laissée à la CI.

Non fait : rien. `translations.py update commun` réordonne tout le .po : j’ai retiré l’entrée à la main.
