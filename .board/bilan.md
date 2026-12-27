Issue : codé

Fait (commit 342b529, art_frames/similar.py) :
- Sujet Noël, « Noël » en français (.po et .mo) : le sapin n’est plus une forêt, et la recherche Unsplash contient « christmas ».
- Recherche Unsplash : garde couleur, espèce, saison et sujet ; retire les mots de prise de vue ; 6 mots au plus. Un titre sans rien à décrire (« bokeh photography ») n’est plus cherché.
- L’époque seule n’est plus une raison, radio comprise ; elle départage seulement.
- Pas de côté : un genre voisin demande un sujet ou un thème commun ; depuis une photo, une autre époque aussi.
- Radio : étiquette Noël testée ; sa dernière étape, l’époque seule, est retirée. Elle peut donc s’arrêter plus tôt.

Vérifié : ruff, tests similar, radio, radio_page, vocabulary et i18n. La suite complète est laissée à la CI.

Pas fait :
- L’essai avant / après (essai-avant-apres-2.md, qui remplace le premier envoi) porte sur un petit catalogue de test, pas sur la vraie collection : la copie du 27/12 n’était pas sur ce poste.
- Branche ni poussée ni mise en PR.
- Une photo de fleurs peut encore mener à une photo de fruits (même genre), ce que la carte autorise.
