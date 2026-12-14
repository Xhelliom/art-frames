Issue : codé

Carte « Remplir maintenant » réessaie les musées en attente et dit où en est chacun.

Fait
- Un clic sur « Remplir maintenant » remet à zéro l'attente de tous les musées. Le débit poli ne change pas.
- Panne réseau (DNS, délai, connexion) : nouvel essai après 2, 4, 8, 16 min, puis de moins en moins souvent
  (6 h au plus). La série reste ouverte pendant ces quatre essais. Les vignettes n'y perdent aucun essai.
- Explorer affiche chaque musée : « N œuvres », « en attente, nouvel essai à HH:MM » ou « ne répond pas ».
- Bilan de fin : « Remplissage incomplet … N musées n'ont pas répondu » au lieu d'un succès.

À savoir
- « N œuvres » est le total visible du musée dans Explorer, pas le seul apport de la série.
- De jour sans série, rien n'interroge les musées : l'heure affichée est alors celle de la nuit (1 h au plus tôt).
- Pendant les essais rapides (jusqu'à environ 30 min), la série reste « en cours » et le bouton reste caché.
- Le bilan et les échecs sont en mémoire : un redémarrage les efface.

Vérifications
- test_explorer (82), test_explorer_page (23), test_i18n (19) verts, sous `unshare`, sans réseau.
  `ruff check` et `scripts/translations.py check` verts.
- Suite complète et CI : non lancées, rien n'est poussé. Aucune capture, pas d'essai dans un navigateur.
