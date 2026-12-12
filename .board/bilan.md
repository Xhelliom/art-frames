Issue : codé

Fait (cb44214 + commit docs, puis le commit de correction) :
- Bandeau de la télé : « choisi à la main », « au planning », « Ma sélection », « playlist X », « playlist X, seule jusqu’au … », « réglage de cette télé ». « Automatique » ne reste que pour la page de départ sans vue ni œuvre. Une playlist éteinte en cours de période reste nommée tant que son œuvre est à l’écran.
- Planning : ligne d’ordre (choix à la main, planning, ce qui tourne), renvoi à « Ce qui tourne », segment « Œuvre du jour » renommé « Ce qui tourne ».
- « Œuvre du jour » retiré des pages : interrupteur « Tourne sur la télé », carte « Rythme et filtres des œuvres », messages Santé et cadre uni.
- docs/using.md (« Who decides what the TV shows ») et docs/configuration.md (daily_sources par télé, colonne stopped). Traductions françaises.
- Recettes reprises sur les cartes 494bd447, 334013d1 et 8c12e97e.
- Restes relevés à la relecture : l’erreur daily_sources demande d’allumer une source dans « Ce qui tourne » (.po et .mo à jour) ; le segment « Ce qui tourne » de la bande du Planning mène à la page « Ce qui tourne » de la télé ; docs/api.md (`playlist` de POST /api/v1/show) ne parle plus des cases « Daily artwork ».

Pas fait :
- « Vue » / « Écran » : aucune réponse sur la carte, rien renommé.
- Les descriptions des vues (manifestes des layouts) disent encore « par-dessus l’œuvre du jour » : hors carte.
- docs/api.md (`artwork_of_day`) dit encore « daily artwork is off » : ne parle pas de sources, laissé tel quel.
- Aucune capture ni essai sur une vraie télé.

Vérifications : tests/test_tv_model.py, test_daily_sources.py, test_i18n*.py, test_schedule_page.py et test_api_show.py verts (247), ruff et translations check verts. Suite complète laissée à la CI. Pas de push ni de PR.
