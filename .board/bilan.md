Issue : codé

- Fait : le bandeau d’« En ce moment » commence par « Automatique » ou « Choisi à la main ». Après un choix à la main, il annonce la vue du créneau, ou « retour aux œuvres : » playlist / Ma sélection.
- Fait : un seul bouton de retour, « Revenir à l’automatique » ; le choix en cours est marqué dans « Afficher maintenant » (bloc et menu de l’accueil).
- CI de la PR 59, 3 échecs corrigés :
  - `test_ready_playlists` (dû à la carte) : « Choisi à la main » du bandeau écrasait « Choisie à la main » de la page Playlists ; contexte de traduction ajouté.
  - 2 tests de `test_artwork` : échouaient déjà sur `homelab` (55c4a96) ; attentes alignées sur le texte « checked under » et la puce « Œuvres » du Planning, voulus et déjà exigés par `test_schedule_page`.
- Verts en local : artwork, ready_playlists, now_banner, now_page, i18n, i18n_tv, i18n_planning, i18n_commun, schedule_page, tv_model.
- Reste : la CI de la PR (suite complète). Rien essayé sur une vraie télé.
- Hors carte, non changé : « 4 heures, puis retour au planning » (durées d’« Afficher maintenant ») et « après le maintien » (Planning, Accueil).
