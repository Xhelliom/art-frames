# Explorer : ce que chaque musée permet de parcourir, et le poids du cache

*Étude du 12 décembre 2026, sur la base `homelab` (`91793e5`). Les chiffres viennent des jeux de données ouverts et d'appels réels, jugés par les adaptateurs et le filtre de contenu de l'application. Aucun code de produit n'a été modifié.*

## En bref

- **Environ 37 000 œuvres** passent aujourd'hui tous nos filtres et méritent l'onglet Explorer. Commons en fournit 80 %, puis viennent le Rijksmuseum, le Met et la National Gallery of Art (NGA).
- **Le cache tient largement sur `/data`** : environ 0,7 Go de vignettes et 40 Mo d'index, pour 4,7 Go libres sur 5 Go.
- **Trois musées seraient vides** avec les filtres actuels : Chicago et Cleveland (pas de 4K), Getty (pas de sujets dans ses fiches). Il faut une décision de l'opérateur (§ 7).
- **Le filtre n'accepte que les peintures et les photographies.** Une catégorie « Estampes et dessins » serait donc vide. Elle n'est pas proposée pour la première version.
- **Écarter les photographies du Rijksmuseum** : environ 49 000 passent les filtres, mais elles montrent leur carton de montage. Elles pèseraient à elles seules plus que tout le reste en nombre.
- **Premier remplissage : 5 à 6 nuits**, à cause de Commons. Les autres musées tiennent en une ou deux nuits. Ensuite, quelques minutes par nuit.

## 1. Combien d'œuvres passent les filtres

« Passe » : image libre de droits, au moins 4K (`covers_4k`, 5 % d'agrandissement au plus), type peinture ou photographie, au moins un sujet, rien de signalé par les réglages d'origine (`screen()` avec `STRICT`). L'orientation n'est pas un motif de rejet ; la dernière colonne dit combien sont en paysage, le réglage d'origine de la recherche.

| Musée | Fonds libre avec image | Peintures qui passent | Photos qui passent | En paysage | Méthode |
|---|---|---|---|---|---|
| **NGA** | 63 912 | **1 361** | **866** | 2 154 | exact |
| **Met** | 260 568 objets du domaine public | **≈ 1 280** (1 050 à 1 510) | **≈ 1 120** (770 à 1 480) | ≈ 2 340 | 488 peintures et 400 photos tirées au sort |
| **Rijksmuseum** | ≈ 742 000 | **≈ 3 100** (2 870 à 3 340) | ≈ 49 000, **à écarter** | ≈ 1 650 (peintures) | 400 peintures et 200 photos |
| **Commons** | 69 679 peintures et 9 600 photos déjà ≥ 4K | **≈ 22 500** (20 500 à 24 500) | **≈ 7 200** (6 700 à 7 600) | ≈ 22 000 | 993 et 354 fichiers tirés au sort |
| **Getty** | 901 peintures | **0** (328 sans la règle des sujets) | hors adaptateur | 162 sur 344 | exact |
| **Chicago** | 59 180 | **0** (1 847 sans la 4K) | **0** (3 705 sans la 4K) | — | exact |
| **Cleveland** | 41 864 | **0** (3 964 avant tout filtre) | **0** (1 012 avant tout filtre) | — | exact |

Les fourchettes sont à 95 %. Celle des photos du Rijksmuseum est fragile : l'échantillon est pris au début de chaque année de création, pas au hasard dans tout le fonds.

**Ce qui bloque**

- **Met** : la taille. Seules 22 % des peintures et 12 % des photos tirées au sort sont en 4K.
- **Chicago** : le serveur d'images s'arrête à 1 686 px. 727 peintures libres ont pourtant un original en 4K, qu'on ne peut pas obtenir.
- **Cleveland** : le JPEG s'arrête en général à 3 400 px ; 39 œuvres seulement passent la 4K, aucune n'est une peinture ou une photo. 3 177 peintures existent en 4K, mais en TIFF (médiane 105 Mo). Les fiches n'ont pas de sujets non plus.
- **Getty** : l'adaptateur accepte 344 peintures sur 901. Toutes tombent ensuite sur « contenu inconnu », car `subjects` est toujours vide.
- **Estampes et dessins** : bloqués par leur type, pas par leur qualité. En 4K, avant filtre de contenu : 11 844 à la NGA, environ 8 300 au Met, environ 290 000 au Rijksmuseum.

## 2. Lister tout le fonds, musée par musée

| Musée | Liste complète | Mise à jour | Ce qui manque à la liste |
|---|---|---|---|
| **NGA** | 3 CSV sur GitHub (195 Mo), déjà lus par `nga.py` | fichiers publiés chaque jour ; on relit tout chaque semaine | rien |
| **Met** | `MetObjects.csv` (341 Mo, 503 588 objets), publié environ chaque semaine | `v1/objects?metadataDate=AAAA-MM-JJ` (4 315 objets modifiés en 12 jours) | l'adresse de l'image (1 appel par objet) et sa taille (début du JPEG) |
| **Rijksmuseum** | OAI-PMH, 50 fiches par appel. **Le set `261208` contient les 4 932 peintures en 99 appels** | `from=` (762 fiches modifiées en 7 jours, tout le musée) | la taille de l'image (1 `info.json` par œuvre) |
| **Getty** | 1 requête SPARQL donne les 901 peintures | relire les 901 chaque semaine ; le flux d'activité existe, mais compte 4,6 millions d'entrées | fiche et manifeste : 2 appels par œuvre |
| **Commons** | recherche `SEARCH` et `PHOTO_SEARCH` de `commons.py` | relire par tranches | rien, mais voir la limite ci-dessous |
| **Chicago** | archive `artic-api-data.tar.bz2` (125 Mo, 1,7 Go décompressée), chaque semaine | archive suivante | rien |
| **Cleveland** | API, `cc0=1&has_image=1`, par pages de 250 | `updated_since=AAAA-MM-JJ` | rien |

**Pièges rencontrés pendant l'étude**

- **Commons refuse d'aller au-delà de 10 000 résultats.** Il faut découper par largeur d'image (`filew:`). Cinq tranches essayées vont de 3 801 à 23 847 fichiers : il en faudra une douzaine.
- **L'OAI-PMH du Rijksmuseum remplace trois des quatre appels actuels** : une fiche porte titre, artiste, date, droits, sujets Iconclass, sets et adresse de l'image. Les archives « Data dumps » du site datent de novembre 2024 : à ne pas utiliser.
- **Les gros fichiers GitHub se coupent en route.** Le CSV du Met s'est interrompu trois fois, le JSON de Cleveland (347 Mo) s'est arrêté à 63 Mo. `network.download()` refuse un fichier incomplet, mais ne sait pas le reprendre. La reprise par `Range` a fonctionné pour le Met.
- **Cleveland répond 504 par pages de 1 000.** Par 250, les 41 905 fiches arrivent en une vingtaine de minutes.
- **Chicago refuse (403) une recherche au-delà de 1 000 résultats.** Sa documentation demande d'utiliser l'archive.
- **La taille d'une image du Met se lit dans les 64 premiers Ko** : 30 réussites sur 30, contre 28 avec 32 Ko. L'adaptateur en demande 256 aujourd'hui, soit quatre fois trop.

### Métadonnées utiles

| Musée | Département | Classification | Sujets | Dates chiffrées | Œuvres phares |
|---|---|---|---|---|---|
| **NGA** | `departmentabbr` (11 codes) | `classification` | termes `Keyword` et `Theme`, plus `School` et `Style` | `beginyear`, `endyear` | — |
| **Met** | `Department` (19) | `Classification` | `Tags` (88 % des peintures) | `Object Begin Date`, `Object End Date` | `Is Highlight` |
| **Rijksmuseum** | sets (`setSpec`) | `dc:type` | codes Iconclass, sans libellé | texte dans l'OAI ; chiffrées dans la fiche Linked Art | set `260214`, « Top 1000 » |
| **Getty** | `current_keeper` | `classified_as` | **aucun** | `timespan` | — |
| **Commons** | aucun : utiliser la catégorie du musée d'origine | aucune | catégories | texte libre | images remarquables ou de qualité |
| **Chicago** | `department_title` (16) | `artwork_type_title`, `classification_title` | `subject_titles`, `style_title` | `date_start`, `date_end` | `is_boosted` |
| **Cleveland** | `department` (19) et `collection` | `type` | **aucun** | `creation_date_earliest`, `creation_date_latest` | `is_highlight` (249) |

Titre, artiste et vignette existent partout.

## 3. Catégories communes

Dix catégories. Les huit premières disent **ce que l'image montre**, les deux dernières **ce qu'elle est**.

| Catégorie | NGA | Met | Rijks | Commons | Getty¹ |
|---|---|---|---|---|---|
| **Paysages** | 238 | ≈ 270 | ≈ 320 | ≈ 3 500 | 16 |
| **Mer et bateaux** | 137 | ≈ 100 | ≈ 330 | ≈ 1 470 | 6 |
| **Fleurs et natures mortes** | 120 | ≈ 100 | ≈ 300 | ≈ 630 | 20 |
| **Portraits** | 9 | ≈ 110 | ≈ 760 | ≈ 4 900 | 42 |
| **Villes et monuments** | 126 | ≈ 110 | ≈ 300 | ≈ 1 820 | 16 |
| **Scènes de vie** | 332 | ≈ 200 | ≈ 370 | ≈ 1 120 | 8 |
| **Animaux** | 87 | ≈ 190 | ≈ 150 | ≈ 700 | 7 |
| **Mythes, religion et histoire** | 202 | ≈ 140 | ≈ 510 | ≈ 2 530 | 71 |
| *À classer* (non affiché, compté) | 110 | ≈ 70 | ≈ 70 | ≈ 5 820 | 142 |
| **Photographies** | 866 | ≈ 1 120 | écartées | ≈ 7 200 | — |
| **Arts d'Asie** | — | ≈ 410 | — | à mesurer | — |

¹ D'après le titre seul, si l'opérateur accepte Getty (§ 7).

Les huit premières lignes et « À classer » comptent des peintures, chacune rangée une seule fois. « Photographies » et « Arts d'Asie » s'y ajoutent : un paysage japonais apparaît aux deux endroits. Dans l'échantillon, une œuvre en représente 14 au Met, 12 au Rijksmuseum et 70 sur Commons : les petits nombres sont des ordres de grandeur.

**Deux règles de rangement**

1. Une œuvre peut avoir plusieurs catégories (table de liaison), mais une seule **principale**. Priorité : portraits, fleurs, mythes, mer, villes, paysages, animaux, scènes. « Scènes de vie » passe en dernier, car les mots « homme » et « femme » sont presque partout.
2. Sans règle qui s'applique, l'œuvre est « À classer » : visible par musée, par époque et par collection, jamais dans une catégorie au hasard.

### Table de correspondance

Le titre est lu pour tous les musées, avec les mots anglais de la colonne NGA. S'y ajoute ce qui suit.

| Catégorie | NGA (`Theme`, `Keyword`) | Met (`Tags`) | Rijksmuseum (Iconclass) | Commons (catégories) | Chicago (`subject_titles`) |
|---|---|---|---|---|---|
| Paysages | landscape, waterway, exterior scene | Landscapes, Mountains, Rivers, Trees, Gardens | 25H, sauf 25H13 et 25H23 | Landscape paintings | landscapes, trees, mountains |
| Mer et bateaux | seascape, coast, harbor, marine, ship | Seascapes, Ships, Boats, Harbors | 25H13, 25H23, 46C2, 45H | Marine paintings, Paintings of ships | seascapes, boats, harbors |
| Fleurs et natures mortes | still life, fruit, flower, botanical | Still Life, Flowers, Fruit | 41E, 41A67, 25G4 | Still-life paintings, Paintings of flowers | still life, flowers, fruit |
| Portraits | portrait | Portraits, Self-portraits | 61B | Portrait paintings | portraits |
| Villes et monuments | architecture, cityscape, topographical | Cities, Buildings, Streets, Ruins | 25I, 48A | Cityscape paintings, Paintings of buildings | cityscapes, architecture |
| Scènes de vie | daily life, amusement, occupation, sports | Men, Women, Children, Musicians | 41, 42, 43, 47, 33, 48C | Genre paintings, Paintings of people | genre, leisure, work |
| Animaux | mammal, animal, bird | Horses, Dogs, Birds, Cows | 25F, 34, 47I2 | Animal paintings | animals, horses |
| Mythes, religion, histoire | Life of Christ, saints, Old Testament, classical | Saints, Madonna and Child, Angels | 11, 7, 9, 44, 46B | Religious / history / mythological paintings | religion, mythology |
| Photographies | `classification = Photograph` | `Classification = Photographs` | écartées | adaptateur photo | type Photograph |
| Arts d'Asie | — | `Department = Asian Art` | — | musée d'origine asiatique | Arts of Asia |

**Cleveland et Getty** n'ont que le titre. Pour Cleveland, le département règle « Arts d'Asie » : il couvre 2 976 de ses 3 964 peintures.

**Ce que l'essai a appris**, en relisant environ 70 titres classés :

- Sur Commons, ne lire que les catégories qui décrivent l'image (`DEPICTS`, déjà dans `commons.py`). Sinon « Palace Museum » envoie un éventail chinois dans « Villes ».
- Un code Iconclass de détail trompe : « 25G411 » (une fleur) est présent dans un portrait d'enfant. D'où la priorité donnée aux portraits.
- À la NGA, les portraits du XIXᵉ siècle (Catlin) portent le thème « North American Indian », pas « portrait ». Ils tombent dans « Scènes de vie ».

### Départements d'origine en filtre secondaire

Afficher le libellé du musée, sans le traduire ni le fusionner, et seulement quand **un seul musée** est choisi. Entre musées, les noms ne se recouvrent pas. La NGA ne donne que des codes (`CG-E`, `CPH`…) : utiliser `School` (American, French, Dutch…), plus parlant. Au Met, les peintures qui passent viennent de « European Paintings », « Asian Art » et « The American Wing ».

## 4. Époques

Sept époques, d'après le milieu de la fourchette de dates. Une fourchette de plus de 120 ans donne « Époque inconnue ».

| Époque | NGA peintures | Met peintures¹ | Rijks peintures | Commons peintures |
|---|---|---|---|---|
| **Avant 1400** · Antiquité et Moyen Âge | 16 | 440 | 0 | ≈ 70 |
| **1400 – 1599** · Renaissance | 76 | 934 | ≈ 200 | ≈ 1 120 |
| **1600 – 1699** · Siècle d'or et baroque | 141 | 903 | ≈ 1 740 | ≈ 3 020 |
| **1700 – 1799** · Lumières | 104 | 894 | ≈ 300 | ≈ 2 670 |
| **1800 – 1869** · Romantisme et réalisme | 661 | 1 193 | ≈ 440 | ≈ 4 210 |
| **1870 – 1914** · Impressionnisme et Belle Époque | 332 | 867 | ≈ 420 | ≈ 5 960 |
| **Depuis 1915** · Moderne | 27 | 26 | ≈ 10 | ≈ 1 260 |
| *Inconnue* | 4 | 423 | 0 | ≈ 4 210 |

¹ Avant le contrôle 4K : diviser par cinq environ.

Les époques de style ne valent que pour l'Europe : pour « Arts d'Asie », n'afficher que les années. Les photographies gardent le critère actuel « anciennes / modernes » (`photo_era`) : presque toutes celles de la NGA et du Met datent d'avant 1915, presque toutes celles de Commons sont récentes.

## 5. Collections toutes faites

Une collection est une **règle écrite dans le code**, recalculée à chaque rafraîchissement. On ne l'affiche qu'à partir de 40 œuvres. Ainsi, rien n'est à entretenir à la main.

| # | Collection | Règle | Œuvres mesurées |
|---|---|---|---|
| 1 | **Les impressionnistes** | 15 artistes : Monet, Renoir, Pissarro, Sisley, Morisot, Cassatt, Caillebotte, Degas, Manet, Boudin, Cézanne, Van Gogh, Gauguin, Seurat, Signac | NGA 134 · Commons ≈ 770 · Met 161 avant 4K |
| 2 | **Le Siècle d'or néerlandais** | Rijksmuseum, peintures de 1600 à 1699 | ≈ 1 740 |
| 3 | **Chefs-d'œuvre des musées** | Met `Is Highlight`, Rijksmuseum « Top 1000 » | Met 240 avant 4K · Rijks : 1 040 objets de tous types, peintures à compter |
| 4 | **Au bord de la mer** | catégorie Mer et bateaux, peintures en paysage | NGA 143 · Rijks ≈ 370 · Commons ≈ 1 690, avant le tri paysage |
| 5 | **Bouquets et natures mortes** | catégorie Fleurs et natures mortes | NGA 120 · Rijks ≈ 320 · Commons ≈ 630 |
| 6 | **Neige et hiver** | winter, snow, ice, skating dans le titre ou les sujets | NGA 31 · Commons ≈ 140 · Rijks ≈ 12 · Met 71 avant 4K |
| 7 | **Grands espaces américains** | 13 artistes : Cole, Church, Bierstadt, Moran, Cropsey, Durand, Kensett, Gifford, Heade, Inness, Lane, Whittredge, Homer | NGA 61 · Commons ≈ 350 |
| 8 | **Venise** | Venice, Grand Canal | NGA 17 · Commons ≈ 140 · Rijks ≈ 12 |
| 9 | **Rouleaux et paravents d'Asie** | Met, « Asian Art », en paysage | ≈ 410 avant le tri paysage |
| 10 | **Les débuts de la photographie** | NGA et Met, photographies d'avant 1915 | NGA 860 · Met ≈ 1 120 |

Les estimations de Commons sous 400 reposent sur une poignée d'œuvres. Les collections 6 et 8 sont les plus incertaines : à confirmer dès que l'index existe. La 9 demande un tri : une partie de ces rouleaux ne montre que de la calligraphie.

## 6. Plan du cache

### Ce qu'on garde

- **Index** : un fichier à part, `/data/explorer/index.sqlite3`, et non des tables dans `catalog.sqlite3`. Il se reconstruit, alors que le catalogue est précieux : on peut l'effacer sans rien perdre, et il n'alourdit pas les écritures de la bibliothèque.
- **Table `work`** : source, identifiant, titre, artiste, année affichée, années de début et de fin, type, catégorie principale, époque, département, classification, sujets, licence, largeur, hauteur, adresses (image, vignette, page), état de la vignette, dernière fois vue. Clé unique `(source, source_id)`.
- **Autour** : `work_category` et `work_collection` (liaisons), `progress` (une ligne par musée : étape, curseur, dernier succès, erreurs).
- **Vignettes** : WebP, qualité 75, **400 px sur le grand côté**, dans `/data/explorer/thumbs/<source>/<2 caractères>/<id>.webp`. Servies par l'application : ni adresse d'image à ajouter à la CSP, ni appel aux musées pendant la navigation.

Le JPEG qualité 80 pèse de 1,3 à 2,2 fois plus. À 400 px, les œuvres restent nettes dans une grille (planche d'essai publiée sur la carte).

### Volume

Mesuré sur 30 à 40 vignettes par ligne.

| Source | Œuvres | WebP moyen | Total |
|---|---|---|---|
| NGA | 2 227 | 14 ko | 31 Mo |
| Met | ≈ 2 400 | 14 ko | 34 Mo |
| Rijksmuseum, peintures | ≈ 3 100 | 9 ko | 29 Mo |
| Getty (si accepté) | 328 | 13 ko | 4 Mo |
| Commons, peintures | ≈ 22 500 | 15 ko | 342 Mo |
| Commons, photos | ≈ 7 200 | 21 ko | 152 Mo |
| Perte des blocs de 4 ko | ≈ 37 700 fichiers | ≈ 2 ko | ≈ 75 Mo |
| **Vignettes** | **≈ 37 700** | | **≈ 670 Mo** |
| Index (937 octets par œuvre, recherche plein texte comprise) | | | ≈ 35 Mo |
| Passager : CSV du Met et second index pendant le rafraîchissement | | | ≈ 380 Mo |
| **Pointe** | | | **≈ 1,1 Go** |

**Le volume suffit, sans l'agrandir.** `art-frames-data` fait 5 Go, dont 164 Mo utilisés. Longhorn garde deux copies : compter environ 1,4 Go réels sur les disques.

| Si on ajoute… | Vignettes en plus | Verdict |
|---|---|---|
| Chicago et Cleveland sans la 4K (≈ 10 500 œuvres) | ≈ 0,15 Go | tient |
| Estampes et dessins de la NGA et du Met (≈ 20 000) | ≈ 0,5 Go | tient |
| Photographies du Rijksmuseum (≈ 49 000) | ≈ 0,5 Go | tient, mais montées sur carton |
| Estampes et dessins du Rijksmuseum (≈ 290 000) | ≈ 4,5 Go | **ne tient pas** : la place manque, et on atteint le nombre de fichiers permis (327 680 sur ce volume) |

**Garde-fous** : un plafond de 2 Go pour `/data/explorer`, et l'arrêt du remplissage sous 1 Go libre. Les réglages et la bibliothèque partagent ce volume : le cache ne doit jamais le remplir.

### Rafraîchissement de nuit

Entre 1 h et 6 h, un seul fil, sur le modèle de `nga.Refresher`. `jobs.py` ne convient pas tel quel : sa file est perdue au redémarrage.

1. **Lister** ce qui a changé, musée par musée, et écrire dans l'index par lots. L'avancement est enregistré après chaque lot : un redémarrage reprend au même endroit.
2. **Vérifier** taille, licence et contenu avec le même code que la recherche (`covers_4k`, `screen`).
3. **Ranger** : catégories, époque, collections.
4. **Télécharger** les vignettes manquantes, les musées à tour de rôle, pour que chaque section se remplisse dès la première nuit.
5. **Nettoyer** : une œuvre absente de deux listes complètes de suite est retirée, avec sa vignette.

Une erreur sur un musée n'arrête pas les autres. Les réglages de contenu peuvent changer : garder dans l'index les motifs de rejet et filtrer à l'affichage, pour ne rien retélécharger.

**Mémoire** : le conteneur est limité à 768 Mo et son `/tmp` à 64 Mo, en mémoire. Les gros fichiers s'écrivent dans `/data/explorer` et se lisent ligne par ligne, comme pour la NGA. Ne pas charger le JSON de Cleveland d'un bloc.

### Durée et quotas

| Musée | Limite | Rythme proposé | Premier remplissage | Ensuite |
|---|---|---|---|---|
| **NGA** | aucune connue pour les CSV | 4 vignettes à la fois | ≈ 30 min | 10 min par semaine |
| **Met** | 80 requêtes/s annoncées ; 12 réponses 403 sur 500 objets lus à 5 de front | 3 de front, pause et nouvel essai sur 403 | 19 117 objets, ≈ 3 h | quelques minutes |
| **Rijksmuseum** | aucune trouvée | 4 de front | ≈ 1 h | quelques minutes |
| **Getty** | aucune trouvée | 6 de front, comme l'adaptateur | ≈ 15 min | 15 min par semaine |
| **Commons** | 429 reçu à un appel par seconde ; aucun à un appel toutes les 6 s | API : 1 appel toutes les 6 s ; vignettes une par une | **≈ 18 h** | ≈ 4 h de relecture, étalées sur le mois |
| **Chicago** (si accepté) | 60 requêtes/min ; images une par une, 1 s d'écart | archive, puis 1 image/s | ≈ 2 h 30 | archive chaque semaine |
| **Cleveland** (si accepté) | aucune trouvée | pages de 250 | ≈ 6 h, à 4 s par vignette | `updated_since` |

Ces durées viennent de la connexion du serveur de développement, lente ce jour-là (souvent moins de 1 Mo/s). Elles n'ont pas été mesurées depuis le cluster.

**Commons, deux précautions.** Demander la vignette de 500 px, une largeur que Wikimedia sert, puis la réduire à 400. Certaines petites vignettes pèsent pourtant de 1 à 5 Mo (5 sur 30, cause non cherchée) : plafonner à 1 Mo et laisser ces œuvres sans vignette plutôt que de ralentir la nuit. *Cause trouvée en construisant le catalogue : pour un fichier large de 3 840 px, Commons donnait l'original à la place d'une vignette. Corrigé dans `commons.py` ; le plafond reste.*

## 7. À décider par l'opérateur

1. **Chicago et Cleveland** : les laisser hors d'Explorer (recommandé, c'est la règle « 4K, dans le doute on écarte »), ou les montrer avec une mention « pas en 4K » ?
2. **Getty** : accepter ses peintures d'après le titre seul ? Le filtre de contenu ne lirait que le titre ; 16 des 344 sont déjà signalées ainsi. Recommandé : non pour l'import automatique, oui dans Explorer, où l'on choisit à l'œil.
3. **Estampes et dessins** de la NGA et du Met (environ 20 000 œuvres 4K, dont beaucoup en portrait ou avec marges) : une deuxième version, avec un nouveau type accepté par le filtre ?
4. **Poids de Commons** : 80 % du catalogue. Recommandé : dans les grilles de toutes sources, alterner les musées, comme le fait la recherche, pour que Commons ne recouvre pas les autres.

## 8. Pour la carte « catalogue local »

*Fait : voir « Explorer's local catalogue » dans [architecture.md](architecture.md). Getty, Chicago et Cleveland attendent la décision du § 7.*

Dans l'ordre, chaque étape étant utile seule :

1. Index et tâche de nuit avec la **NGA** seule : les données sont déjà sur disque, il ne manque que les vignettes.
2. **Rijksmuseum** par OAI-PMH et **Getty** s'il est accepté : courts, une nuit.
3. **Met** : ajouter à `network.download()` la reprise d'un téléchargement coupé, et lire 64 Ko au lieu de 256 pour la taille.
4. **Commons** en dernier, par tranches de largeur.

Une œuvre présente à la fois dans un musée et sur Commons : garder celle du musée. `commons.py` écarte déjà les copies du Met, de la NGA et du Rijksmuseum, mais pas celles de Getty, Chicago et Cleveland.

## Annexe : méthode et limites

- **Exact** : NGA (index construit par `nga.py` sur les CSV du jour), Chicago (archive du 6 décembre), Cleveland (les 41 905 fiches de l'API), Getty (les 901 peintures lues par l'adaptateur).
- **Échantillons**, lus par les adaptateurs puis `screen()` : Met 500 peintures (12 sans réponse, exclues), 400 photos, 200 estampes, 200 dessins ; Rijksmuseum 400 peintures, 200 photos, 200 estampes, 200 dessins ; Commons 993 peintures et 354 photos en tri aléatoire.
- **Catégories** : essai de règles par mots et codes Iconclass, relu sur environ 70 titres, sans mesure d'exactitude. La table du § 3 reprend ces règles, avec quelques codes Iconclass ajoutés ou précisés après l'essai (25H13, 41A67, 46B) : les comptes du Rijksmuseum bougeront un peu. Les mots anglais ratent les titres chinois, finnois ou slovaques de Commons : c'est l'essentiel de ses œuvres « À classer ».
- **Non mesuré** : les doublons entre Commons et les musées, les vignettes des photos du Met (comptées comme ses peintures), le débit depuis le cluster.
- NASA, Unsplash et Pexels ne sont pas dans cette étude : la carte ne les demandait pas.
