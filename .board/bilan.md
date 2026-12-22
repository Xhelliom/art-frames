Issue : codé

- Fait : le bandeau d’« En ce moment » commence par « Automatique » ou « Choisi à la main ». Après un choix à la main, il annonce la vue du créneau, ou « retour aux œuvres : » playlist / Ma sélection.
- Fait : un seul bouton de retour, « Revenir à l’automatique » ; le choix en cours est marqué dans « Afficher maintenant » (bloc et menu de l’accueil).
- Commit 44955e9. Tests : 3 ajoutés dans test_now_banner (8 échouent sur la base), attentes des autres mises à jour.
- Verts en local : now_banner, now_page, i18n_planning, i18n_commun, i18n_tv, i18n, api_show, app_schedule, schedule_page, playlists, static_hooks, ux_tv, artwork_blocks, web.
- Reste : la CI de la PR (suite complète). Rien essayé sur une vraie télé ; captures en mode démo, rendues sans JavaScript.
- Hors carte, non changé : « 4 heures, puis retour au planning » (durées d’« Afficher maintenant ») et « après le maintien » (Planning, Accueil).
