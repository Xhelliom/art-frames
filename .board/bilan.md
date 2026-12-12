Issue : codé

Fait : docs/explorer.md (étude seule, aucun code de production).
- Pour les 7 musées : comment lister tout le fonds, combien d’œuvres passent les filtres actuels, quelles métadonnées.
- 10 catégories communes avec table de correspondance, 7 époques, 10 collections par règle.
- Plan du cache : ≈ 37 700 œuvres, ≈ 0,7 Go de vignettes WebP de 400 px, ≈ 35 Mo d’index, pointe ≈ 1,1 Go pour 4,7 Go libres sur /data. Premier remplissage : 5 à 6 nuits, surtout Commons.

Chiffres exacts pour la NGA, Chicago, Cleveland et Getty ; estimés sur échantillon pour le Met, le Rijksmuseum et Commons (fourchettes dans le document).

À décider par l’opérateur (§ 7) :
- Chicago, Cleveland et Getty seraient vides avec les filtres actuels.
- Les estampes et dessins sont exclus par le filtre de type : pas de catégorie pour eux en première version.
- Commons pèse 80 % du catalogue.
- Les photographies du Rijksmuseum passent les filtres mais montrent leur carton de montage : écartées du plan.

Pas fait :
- Exactitude du rangement par catégorie non mesurée (environ 70 titres relus à l’œil).
- Doublons entre Commons et les musées, et débit depuis le cluster : non mesurés.

Vérifications : document seul, aucun test lancé. Pas de push ni de PR. Pas de recette : rien de visible dans l’application.
Livrable publié sur la carte : planche d’essai des vignettes 400 px.
