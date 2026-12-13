Issue : codé

# Fons Heijnsbroek sur Commons, par une liste blanche d'artistes

## Fait (commit b56ff0f)
- `art_frames/providers/commons_artists.json` : compte FotoDutch, catégorie, noms d'auteur, licences, sujet « abstrait », 14 œuvres à deux écartées (par identifiant) et mots qui en signalent d'autres.
- `commons.py` : requête en plus par artiste (`deepcategory`, la catégorie elle-même ne contient que 4 fichiers), règles propres à ses fichiers, crédit « Fons Heijnsbroek · CC BY 2.0 · Wikimedia Commons », pause avant le téléchargement.
- `base.py` (hors des fichiers cités, nécessaire) : CC BY 2.0 et 4.0 ajoutés aux licences connues, sinon le filtre de contenu les masque.
- `docs/fournisseurs-oeuvres.md` : section ajoutée.
- Tests : `tests/test_commons_artists.py` et sa réponse réelle enregistrée ; `test_commons.py` teste les règles générales avec une liste vide ; `test_sources.py` suit les nouvelles licences.

## Vérifié
- Tests des fichiers touchés et voisins verts, `ruff check .` propre. Suite complète laissée à la CI.
- Sur les 148 vrais fichiers 4K : 91 acceptés (86 CC0, 5 CC BY), aucun masqué par le filtre de contenu.
- En direct sur Commons : « abstract » et « Heijnsbroek » renvoient ses tableaux.

## À savoir
- L'étude annonçait 92 : 6 fichiers sont écartés dans le doute (dessins ou tirages numériques, « black and white »). Deux d'entre eux sont peut-être de vraies peintures en noir et blanc (« Avatar 3. », « Dreapy 1. »).
- Les 14 œuvres à deux comprennent deux cas douteux : « Letter to friend Ben » et « In the old barn » (séjour avec un ami peintre).
- Le catalogue local d'Explorer ne liste pas ces tableaux : hors carte.
- La pause avant téléchargement ne vaut que pour ses tableaux ; les vignettes sont chargées par le navigateur, sans espacement possible.
- Pas de capture d'écran ni d'essai dans l'interface.
