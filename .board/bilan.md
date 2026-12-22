Issue : codé

Fait (anglais et français, sans changement de comportement) :
- « Afficher maintenant » : « 4 heures, puis retour à l’automatique (jusqu’à …) » / « then back to automatic ».
- Planning : « Ensuite …, au retour à l’automatique. » / « back to automatic ».
- Accueil et « En ce moment » : « … (retour à l’automatique) » / « (back to automatic) ».

Tests des fichiers touchés : test_i18n_planning, test_schedule_page, test_vocabulary passent ;
`scripts/translations.py check` ne signale rien. La suite complète est laissée à la CI.

Non fait, hors de la carte : avec un maintien sans fin, la suite dit encore « Quand vous reprendrez le planning »
(« When you resume the schedule »).

Recette : écrite sur cette carte ; l’étape « retour au planning » de la carte ed026ce7 est réécrite.
