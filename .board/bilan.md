Issue : codé

PR : https://github.com/Xhelliom/art-frames/pull/56 (base homelab)

Fait : ligne « Œuvres » dans la frise, avec ou sans vue installée ; ajout, déplacement et modification
avec les trois choix (tout ce qui tourne, Ma sélection, une playlist) ; le nom est écrit sur le bloc et
sur la ligne « Sur le téléviseur » ; playlist sans œuvre marquée « (vide) » ; l’aperçu d’un modèle nomme
les blocs Œuvres. docs/using.md, français. starters.py n’avait pas à changer (le correctif est dans web.py).
« Mes œuvres » est écrit « Ma sélection », le mot déjà utilisé par l’application.

Vérifié : tests des fichiers touchés et ruff verts en local ; ajout, glisser et modification essayés dans
Chromium, avec et sans vue. La CI de la PR passe la suite complète.

À savoir :
- sans vue installée ou avec un site personnalisé, un bloc « Tout ce qui tourne » ne change rien à
  l’écran (choix du moteur) : seul un bloc qui nomme Ma sélection ou une playlist prend l’écran ;
- sur téléphone, un bloc court reste sans texte, comme les blocs des vues.

Hors carte, constaté :
- la phrase « Maintenant » en haut du Planning dit « Œuvres » sans le nom de la playlist ;
- en anglais, 11 h → minuit s’écrit « 11:00–12:00 AM » sur la ligne de la télé (code non touché ici).
