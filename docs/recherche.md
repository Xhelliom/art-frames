# La recherche d'œuvres : ce qu'elle cherche, en quelle langue, et comment la rendre plus juste

*Étude du 6 décembre 2026, sur la base `homelab` (`fb0e6f0`, lot D compris). Les chiffres viennent d'appels réels aux sources, faits depuis le serveur de développement avec les adaptateurs de l'application. Aucun code de produit n'a été modifié.*

## En bref

- **Faut-il taper « fleurs » ou « flower » ?** En anglais, et au pluriel ou au singulier selon la source : le texte part tel quel. Sur 12 paires français/anglais du banc, avec 8 musées et les filtres d'origine, la page 1 montre en moyenne **2,3 œuvres** en français (4 requêtes sur 12 n'en montrent aucune) et **8,3** en anglais (1 sur 12).
- **Que regarde la recherche ?** Cela dépend de la source : tout le texte de la fiche (Met, Cleveland, Chicago, Commons, NASA), le titre seul (Rijksmuseum), le titre et l'artiste (NGA, Getty). Les sujets ou mots-clés de la NGA sont dans son index, mais **ne sont pas cherchés**.
- **Avec les réglages d'origine, la recherche ne montre presque rien.** Les trois musées activés par défaut sont Cleveland, Met et Chicago. Le filtre 4K, coché par défaut, vide Cleveland et Chicago. Résultat : **23 requêtes sur 30 n'affichent aucune œuvre** en page 1 (0,3 œuvre en moyenne). « flowers » : zéro.
- **Cleveland et Getty sont entièrement masqués par défaut.** Constat confirmé (détail plus bas).
- **À faire en premier :** activer NGA, Commons et Rijksmuseum (un réglage), puis traduire et élargir la requête avec un dictionnaire local, en affichant ce qui a été cherché.

## 1. Ce que fait la recherche aujourd'hui

1. Le même texte est envoyé en parallèle à chaque musée activé (`search.py`). Ni traduction, ni correction, ni synonymes.
2. Chaque musée renvoie une page de 12 candidats au plus. Un musée qui met plus de 6 s est noté « lent » et ses œuvres arrivent à la page suivante.
3. L'application retire ce que l'API n'a pas filtré (4K, orientation, type), puis les doublons.
4. Le filtre de contenu masque les œuvres signalées **et les doutes** : sans sujets, ou d'un type autre que peinture ou photographie, ou de taille ou licence inconnue (`providers/content.py`).
5. Les résultats sont pris **à tour de rôle** (un de chaque musée, dans l'ordre des réglages), puis **classés** : mot principal dans le titre, puis un autre terme dans le titre, puis dans les sujets ; à égalité, NASA après les musées, peintures et photos avant le reste, 4K d'abord, sinon l'ordre des tours. Le classement ne porte que sur les réponses arrivées, sans attendre les sources lentes, et pas sur une recherche par artiste (voir « Mise en œuvre (recommandation 4 b : classement) »).

Filtres d'origine : paysage, 4K, nus masqués dans les peintures, nus et violence dans les photos (`filters.py`, `config.py`). Musées d'origine : `["cleveland", "met", "artic"]` (`config.py:491`). Je n'ai pas lu la configuration de l'installation de l'opérateur : ses musées activés peuvent différer.

## 2. Tableau par fournisseur

« Observé » : déduit de comptages comparés (annexe A), pas d'une documentation.

| Fournisseur | Champs cherchés | Langue utile | Mots entiers ou partiels | Pluriels | Opérateurs (observés) | Accents | Filtres appliqués par l'API | Filtres appliqués chez nous |
|---|---|---|---|---|---|---|---|---|
| **Met** | Plein texte de l'API (étendue exacte non vérifiée) ; artiste ou culture avec « Artiste » | anglais | entiers, avec racinisation | à peu près équivalents (flower 39 489, flowers 39 474) | tous les mots ; `"…"` et `OR` fonctionnent ; `-` ignoré ; `*` sans effet | inégal : Noel = Noël, mais Venetië 0 / Venetie 64 | artiste, période, type | domaine public, 4K (lue dans le JPEG), orientation, contenu |
| **Art Institute of Chicago** | Plein texte, **pour classer seulement** : un mot inventé renvoie autant de résultats (62 318) que « flowers » | anglais | sans objet | sans objet | `"…"` filtre (still life : 43) ; autres sans effet | sans effet sur le total | domaine public, artiste (filtre), période, type | **4K : aucune réponse** (`artic.py:128`), orientation, contenu |
| **Cleveland** | Plein texte (`q`) ; `artists` avec « Artiste » | anglais | entiers (flow 111, flower 1 819) | à peu près équivalents (1 819 / 1 808) | tous les mots ; `OR` fonctionne ; `-` sans effet | Noel = Noël | CC0, image, artiste, période, type | **4K : aucune réponse** (`cleveland.py:62`), orientation, contenu |
| **National Gallery of Art** | Index local : **titre + attribution** (attribution seule avec « Artiste »). Sujets présents, non cherchés | anglais (titres parfois doublés en français) | **mots entiers** | **non** : flower 25, flowers 19 | tous les mots ; aucun opérateur | ignorés | aucune API : artiste, période, type, orientation, 4K en SQL local | contenu |
| **Rijksmuseum** | **Titre seul** (`title`), ou `creator` avec « Artiste » | anglais et néerlandais | mots entiers | **non** : flower 7, flowers 52 | tous les mots ; aucun opérateur | **significatifs** : Venetië 7, Venetie 0 | artiste, période, type (peintures si rien n'est choisi) | 4K, orientation, contenu |
| **Getty** | Titre + artiste (SPARQL `CONTAINS`) | anglais | **morceaux de mots** : « cat » trouve « Catherine » | le singulier trouve le pluriel (flower 9, flowers 8) | tous les mots ; `OR` est cherché comme les lettres « or » | **significatifs** : Noel 0, Noël 2 | peintures, artiste, période | 4K (dans l'adaptateur), orientation, contenu |
| **Wikimedia Commons** | Recherche Wikimedia sur la page du fichier (nom, description, catégories) | **multilingue** (fleurs 1 527, flowers 1 441) | entiers, avec racinisation | à peu près équivalents | `"…"`, `OR`, `-`, `*` reconnus par l'API ; **l'application supprime les guillemets** ; l'effet de `OR` avec nos filtres reste à vérifier | inégaux : Noel 128 / Noël 127, mais Venetie 58 / Venetië 397 | 4K, licence, type (par la requête) | licence vérifiée, artiste, période, orientation, qualité, contenu |
| **NASA** | Plein texte de la médiathèque | anglais | entiers, avec racinisation | équivalents (457 / 457) | `*` et `"…"` donnent 0 ; `OR` et `-` sans effet utile | **significatifs** : Noel 14, Noël 0 | photos depuis 2000, période | crédit NASA, 4K paysage, contenu |

Paris Musées n'est pas branché dans l'application : une traduction « vers le français » ne servirait aujourd'hui qu'à Commons, qui reçoit déjà le texte français.

## 3. Banc d'essai : 30 requêtes

### Méthode et limites

- Les 30 requêtes reprennent les exemples de la carte, **complétés par moi** (pendants français ou anglais, « bouquet », « flower », « Monet », « nymphéas ») : je n'ai pas eu d'historique des recherches de l'opérateur.
- Chaque requête passe par `adapter.search()` avec le filtre 4K, jusqu'à 3 pages de 12 candidats, arrêt dès 10 œuvres 4K.
- Pertinence : j'ai noté **à l'œil, sur vignette et titre**, 928 œuvres distinctes. 2 = c'est le sujet ; 1 = lien secondaire (objet décoré, motif, sujet en arrière-plan) ; 0 = hors sujet (nom d'artiste, homonyme). Un seul notateur (un agent, pas l'opérateur) : les écarts de quelques dixièmes ne sont pas significatifs.
- Le **nombre exact** d'œuvres 4K par source n'est connu que pour la NGA (son index ne contient que cela) ; ailleurs il faudrait lire chaque fiche. Le chiffre donné est donc celui des 3 premières pages au plus.
- Une seule passe, un seul jour. Les échecs ont été relancés. La NASA échouait par moments (« Network is unreachable », voir § 6) : pour sa dernière relance, l'IPv4 a été forcé.

### Résultats par requête

Dans les colonnes des sources : **œuvres 4K trouvées** (« + » : il reste des pages) · note moyenne des 10 premières, de 0 à 2 · (total annoncé par la source avant nos contrôles 4K et droits ; Commons filtre déjà la taille, la NGA est un index 4K). « Vu p. 1 » : ce que l'écran montre en page 1 avec les filtres d'origine (paysage, 4K, contenu), toutes sources confondues, et la note des 10 premières.

| Requête | Met | NGA | Rijks | Getty | Commons | NASA | Chicago¹ | Cleveland¹ | Vu p. 1 : 8 musées | Vu p. 1 : musées par défaut |
|---|---|---|---|---|---|---|---|---|---|---|
| fleurs | **2+** · 0,5 (2309) | **1** · 0,0 (1) | 0 (0) | 0 (0) | **8+** · 1,4 (1527) | 0 (0) | — (62318) | — (42) | **0** | **0** |
| flowers | **3+** · 2,0 (39474) | **12+** · 1,4 (19) | **10+** · 2,0 (52) | **7** · 2,0 (8) | **15+** · 1,4 (1441) | 0 (457) | — (62318) | — (1808) | **9** · 1,3 | **0** |
| flower | **10+** · 0,6 (39489) | **12+** · 1,4 (25) | **4** · 1,5 (7) | **8** · 2,0 (9) | **15+** · 1,2 (1436) | 0 (457) | — (62318) | — (1819) | **3** · 1,3 | **0** |
| bouquet | **1+** · 0,0 (2902) | **9** · 0,2 (9) | **1** · 2,0 (1) | **2** · 2,0 (2) | **11+** · 1,2 (114) | 0 (2) | — (62318) | — (32) | **0** | **0** |
| Noël | **6+** · 0,0 (325) | **9** · 0,1 (9) | 0 (0) | **1** · 0,0 (2) | **15+** · 0,0 (127) | 0 (0) | — (62318) | — (10) | **4** · 0,0 | **0** |
| Christmas | 0 (547) | **3** · 0,7 (3) | 0 (0) | 0 (0) | **19** · 1,9 (35) | 0 (98) | — (62318) | — (47) | **3** · 2,0 | **0** |
| mer | **9+** · 0,9 (71) | **12** · 1,4 (12) | 0 (0) | **4** · 0,0 (7) | **11+** · 0,5 (1034) | 0 (2352) | — (62318) | — (13) | **3** · 0,7 | **2** · 1,0 |
| sea | **8+** · 1,6 (4136) | **12+** · 1,2 (87) | **12+** · 1,6 (18) | **3** · 0,7 (7) | **10+** · 1,6 (1455) | 0 (3502) | — (62318) | — (276) | **18** · 1,7 | **2** · 2,0 |
| chat | **4+** · 0,0 (42) | **2** · 2,0 (2) | **2** · 0,0 (2) | 0 (0) | **13+** · 0,3 (1671) | 0 (147) | — (62318) | — (14) | **2** · 0,5 | **0** |
| cat | **4+** · 1,0 (1595) | **12+** · 1,2 (21) | **4** · 2,0 (5) | **7** · 0,3 (12) | **9+** · 1,7 (63676) | 0 (53) | — (62318) | — (84) | **2** · 2,0 | **0** |
| montagne | **6+** · 0,3 (170) | **2** · 1,0 (2) | 0 (0) | 0 (0) | **10+** · 1,6 (200) | 0 (0) | — (62318) | — (10) | **6** · 1,7 | **1** · 0,0 |
| mountain | **8+** · 1,5 (8384) | **12+** · 1,8 (77) | **3** · 1,7 (4) | **1** · 2,0 (2) | **5+** · 1,8 (951) | 0 (1171) | — (62318) | — (546) | **8** · 1,9 | **0** |
| neige | **3** · 2,0 (12) | **6** · 1,3 (6) | 0 (0) | **1** · 2,0 (1) | **13+** · 1,4 (295) | 0 (0) | — (62318) | — (3) | **3** · 2,0 | **0** |
| snow | **1+** · 0,0 (1631) | **12+** · 1,3 (16) | **2** · 2,0 (3) | **1** · 2,0 (1) | **15+** · 1,6 (267) | **1+** · 2,0 (535) | — (62318) | — (113) | **11** · 1,9 | **0** |
| nuit | **3+** · 0,3 (46) | **6** · 1,2 (6) | 0 (0) | 0 (0) | **13+** · 1,8 (129) | 0 (0) | — (62318) | — (8) | **2** · 2,0 | **0** |
| night | **3+** · 0,7 (2149) | **12+** · 1,5 (50) | **10+** · 1,4 (15) | 0 (1) | **9+** · 1,9 (474) | 0 (2389) | — (62318) | — (437) | **8** · 1,4 | **0** |
| portrait de femme | 0 (1823) | 0 (0) | 0 (0) | 0 (0) | **1+** · 2,0 (396) | 0 (0) | — (62318) | — (1) | **0** | **0** |
| portrait of a woman | 0 (19849) | **12+** · 1,1 (26) | **11+** · 1,9 (79) | **4** · 2,0 (10) | **16+** · 2,0 (729) | 0 (4) | — (62318) | — (227) | **0** | **0** |
| estampe japonaise | 0 (0) | 0 (0) | 0 (0) | 0 (0) | **7+** · 1,4 (253) | 0 (0) | — (62318) | — (0) | **0** | **0** |
| japanese print | **7+** · 0,7 (1938) | 0 (0) | 0 (0) | 0 (0) | 0 (352) | 0 (3) | — (62318) | — (1082) | **1** · 0,0 | **1** · 0,0 |
| nature morte | **1** · 2,0 (20) | **1** · 2,0 (1) | 0 (0) | 0 (0) | **10+** · 2,0 (1884) | 0 (0) | — (62318) | — (0) | **5** · 2,0 | **0** |
| still life | **4+** · 2,0 (1483) | **12+** · 2,0 (45) | **10+** · 2,0 (162) | **12** · 2,0 (18) | **11+** · 2,0 (3095) | 0 (54) | — (62318) | — (103) | **19** · 2,0 | **1** · 2,0 |
| paysage d'automne | 0 (1) | 0 (0) | 0 (0) | 0 (0) | **5** · 1,4 (6) | 0 (0) | — (62318) | — (0) | **3** · 1,7 | **0** |
| autumn landscape | **7+** · 1,6 (299) | **1** · 2,0 (1) | **1** · 2,0 (1) | **1** · 2,0 (1) | **17+** · 2,0 (145) | 0 (1) | — (62318) | — (60) | **8** · 2,0 | **1** · 2,0 |
| Paris | **1+** · 0,0 (11924) | **12+** · 0,7 (120) | **11** · 1,4 (14) | **3** · 1,3 (5) | **12+** · 1,0 (16541) | 0 (142) | — (62318) | — (2267) | **9** · 1,4 | **0** |
| Venise | 0 (3282) | 0 (0) | 0 (0) | 0 (0) | 0 (481) | 0 (0) | — (62318) | — (2) | **0** | **0** |
| Venice | **5+** · 2,0 (3296) | **12+** · 1,9 (76) | **6** · 1,8 (7) | **2** · 2,0 (2) | 0 (3420) | 0 (10) | — (62318) | — (524) | **13** · 2,0 | **0** |
| Hokusai | **13+** · 2,0 (493) | 0 (0) | 0 (0) | 0 (0) | **5+** · 1,6 (127) | 0 (12) | — (62318) | — (43) | **1** · 2,0 | **1** · 2,0 |
| Monet | 0 (100) | **12+** · 1,9 (22) | 0 (0) | **4** · 2,0 (5) | **12+** · 2,0 (361) | 0 (1) | — (62318) | — (18) | **13** · 2,0 | **0** |
| nymphéas | 0 (0) | **3** · 2,0 (3) | 0 (0) | 0 (0) | **10** · 2,0 (21) | 0 (0) | — (62318) | — (0) | **3** · 2,0 | **0** |

¹ **Chicago et Cleveland : toujours 0 en 4K, par construction.** Les deux adaptateurs répondent vide dès que le filtre 4K est coché : le serveur d'images de Chicago s'arrête à 1686 px et le JPEG de Cleveland à 3400 px. Seul le total annoncé est donné ; il n'y a pas de pertinence à noter. Le total de Chicago ne dépend pas de la requête.

### Pourquoi des zéros

| Source | Requêtes sur 30 avec au moins une œuvre 4K | Note moyenne (10 premières 4K) | Visibles avec les filtres d'origine | Cause principale des zéros et des pertes |
|---|---|---|---|---|
| Met | 22 | 1,10 | 25 / 106 | Rien en 4K dans les 36 premiers candidats (images plafonnées vers 4000 px, œuvres sous droits) ; en page 1, 32 œuvres 4K sur 44 ne sont ni peinture ni photo, donc masquées. |
| NGA | 24 | 1,29 | 48 / 173 | Mot absent du titre (français, pluriel) ; en page 1, 126 sur 199 sont des estampes, dessins ou objets, masqués. |
| Rijksmuseum | 14 | **1,70** | 37 / 83 | Titre seul ; français inconnu ; environ la moitié des peintures sont en portrait. |
| Getty | 16 | 1,53 | **0 / 59** | Aucun sujet dans ses fiches : tout est masqué. Peintures seulement. |
| Commons | 27 | 1,48 | 110 / 239 | Fiches sans catégorie « ce que montre l'image » : masquées. « Venice » et « Venise » : les 36 premiers fichiers sont refusés (« pas une reproduction propre d'une peinture »). |
| NASA | 1 | 2,00 (1 œuvre) | 1 / 1 | Requêtes d'art : presque rien ne passe ses règles de crédit et de 4K. |
| Chicago, Cleveland | 0 | — | — | Filtre 4K (voir ¹). |

Sources qui n'ont pas répondu : Getty a dépassé le délai réseau sur « paysage d'automne », « Venise » et « ukiyo-e » ; relancées, les trois rendent 0. La NASA a échoué sur « floral » (variante) ; relancée avec succès.

Au total, sur les 661 œuvres 4K des « 10 premières », **221 (33 %)** passent les filtres d'origine : 489 sont en paysage et 310 passent le filtre de contenu.

**Temps de la première page** (pendant le banc, donc avec des appels concurrents) : NGA immédiat ; NASA 0,4 s ; Rijksmuseum 0,9 s (max. 4,9) ; Commons 1,3 s (max. 3,0) ; Met 3,5 s (max. 9,5) ; Getty 4,7 s (max. 18,1), **au-delà des 6 s dans 15 cas sur 43**.

### Ce que disent les requêtes

- **Seul Commons comprend vraiment le français.** Ailleurs, un mot français ne trouve que par accident : un titre resté en français ou un nom propre. « Noël » ramène surtout des artistes prénommés ou nommés Noël (note 0,0 en page 1).
- **Le singulier et le pluriel ne donnent pas la même chose** : « flower » affiche 3 œuvres par défaut, « flowers » 9. Au Met, « flower » remonte des assiettes signées *Joseph Flower*.
- **« bouquet »** : 0 affiché ; la NGA répond par des *bouquets d'arbres* et par le peintre Auguste Bouquet.
- **Les portraits disparaissent** : « portrait of a woman » trouve plus de 40 œuvres 4K et en **affiche 0**, parce que le filtre d'origine est « paysage ».
- **Les noms d'artistes marchent** (Hokusai, Monet), mais les estampes de Hokusai sont masquées par défaut (type autre que peinture ou photo).

### Masquage par défaut de Cleveland et Getty : confirmé

`cleveland.py` et `getty.py` écrivent `"subjects": []` ; `screen()` compte l'absence de sujets comme un doute ; la recherche masque tout doute, même quand aucune catégorie n'est exclue. Vérifié sur des réponses réelles avec `Searcher` :

- Cleveland, « flowers » et « still life » sans filtre 4K : **0 affichée, 12 masquées** à chaque fois (motif « content » sur les 12) ;
- Getty, « still life » : **0 affichée, 9 masquées** (motif « content ») ;
- banc : 0 des 59 œuvres Getty des « 10 premières » n'est visible par défaut.

Elles ne sont pas perdues : le lien « N œuvres masquées · afficher » les montre. Mais aucune n'apparaît d'elle-même, et les recherches enregistrées (import automatique) ne les prennent jamais.

## 4. Recommandations, de la plus simple à la plus ambitieuse

### 0. Préalable, sans code : les musées activés

| Musées (filtres d'origine, 30 requêtes) | Requêtes sans aucune œuvre en page 1 | Œuvres en page 1, moyenne |
|---|---|---|
| Cleveland, Met, Chicago (réglage d'origine) | **23 / 30** | 0,3 |
| Les 8 | **6 / 30** | 5,2 |

Activer NGA, Commons et Rijksmuseum apporte l'essentiel. Faut-il en faire le réglage d'origine ? Décision de l'opérateur.

### a. Traduire et élargir la requête avant l'envoi

Simulé sur les 13 requêtes françaises, à partir des vraies réponses (page 1 de chaque variante, une source alternant entre ses variantes, doublons retirés). Commons garde aussi le texte français.

- **A1** : traduction anglaise seule.
- **A2** : anglais, pluriel ou singulier et synonymes (2,1 requêtes par source en moyenne, 5 au plus avec le français pour Commons).
- **A3** : A2, avec le néerlandais à la place pour le Rijksmuseum.

« Note » : somme des notes des 10 premiers résultats fusionnés, divisée par 10 (une place vide vaut 0). « Bons » : nombre de notes 2 parmi ces 10.

| 8 musées, filtres d'origine | Note | Bons / 10 | Œuvres en page 1 | Requêtes à zéro |
|---|---|---|---|---|
| Aujourd'hui (français tel quel) | 0,34 | 1,6 | 2,4 | 4 / 13 |
| A1 | 1,21 | 5,5 | 9,1 | 1 / 13 |
| **A2** | **1,35** | **6,3** | **15,6** | **0 / 13** |
| A3 | 1,35 | 6,5 | 14,8 | 0 / 13 |

| 8 musées, 4K seul | Note | Bons / 10 | Œuvres en page 1 | Requêtes à zéro |
|---|---|---|---|---|
| Aujourd'hui | 0,74 | 3,2 | 8,8 | 2 / 13 |
| A1 | 1,52 | 6,5 | 24,2 | 0 / 13 |
| **A2** | **1,58** | **6,9** | **43,2** | **0 / 13** |
| A3 | 1,60 | 7,1 | 41,8 | 0 / 13 |

Avec les seuls musées d'origine, le gain reste faible (note 0,02 → 0,20 ; requêtes à zéro 11 → 3) : **a ne remplace pas le préalable 0.**

Ce que le banc apprend sur le dictionnaire :

| Requête (filtres d'origine) | Aujourd'hui | A1 | A2 | Leçon |
|---|---|---|---|---|
| fleurs | 0,0 | 0,9 | 1,3 | pluriel **et** singulier |
| Noël | 0,0 | 0,6 | 1,8 | les synonymes font tout (*nativity*, *adoration of the shepherds*) |
| Venise | 0,0 | 2,0 | 1,8 | la traduction suffit |
| paysage d'automne | 0,5 | 1,9 | 1,8 | *autumn* seul ajoute un peu de bruit |
| portrait de femme | 0,0 | 0,0 | 0,0 | rien à traduire de plus : c'est le filtre « paysage » (en 4K seul : 0,0 → 1,7) |
| estampe japonaise | 0,0 | 0,0 | 0,0 | c'est le masquage des estampes (en 4K seul : 0,4 → 0,9 avec *ukiyo-e*) |

En 4K seul, « fleurs » baisse de A1 (1,8) à A2 (1,2) : *bouquet* et *floral* ramènent des arbres et des tessons. Le classement (b) remonte à 1,7. **Choisir les synonymes un par un, et garder le mot principal prioritaire.**

**Néerlandais (Rijksmuseum)** : sur 12 sujets, l'ajouter à l'anglais porte les œuvres 4K distinctes en page 1 de 117 à 139 (+19 % ; surtout neige, montagne, mer, portrait), sans gain mesurable sur la note fusionnée. Utile mais secondaire.

**Dictionnaire local ou petit modèle ?** Dictionnaire d'abord : gratuit, immédiat, hors ligne, prévisible, testable. Quelques centaines d'entrées (sujets, genres, saisons, fêtes, villes) couvrent les requêtes du banc. Un mot absent part tel quel, comme aujourd'hui. Les noms d'artistes ne se traduisent pas. **Réserve :** j'ai choisi moi-même les variantes du banc ; ces gains sont ceux d'un dictionnaire soigné sur ces sujets.

**Coût :** les appels sont multipliés par environ 2. À surveiller : Commons espace ses appels d'1 s (3 variantes = environ 2 s de plus), le Met demande une fiche par candidat, Getty dépasse déjà souvent 6 s. Lancer les variantes seulement là où elles servent (le mot anglais principal partout, les synonymes sur NGA, Rijksmuseum et Getty, rapides ou en local ; à mesurer pour le Met et Commons).

### a bis. Chercher aussi dans les sujets de la NGA

L'index les contient déjà (15 576 œuvres sur 21 062). Comptage sur l'index du jour, peintures et photos en paysage avec sujets, avant filtre de contenu :

| Requête | Aujourd'hui | Avec les sujets |
|---|---|---|
| flowers | 12 | 25 |
| flower | 1 | 12 |
| mountain | 13 | 35 |
| snow | 9 | 15 |
| night | 5 | 10 |
| still life | 39 | 108 |

Quelques lignes dans `nga.py`, aucun appel de plus. La pertinence de ces ajouts n'a pas été notée.

### b. Classer les résultats fusionnés

Règle simulée, sans modèle : mot cherché (ou variante) dans le titre (3), dans les sujets (2) ; puis NASA en dernier, peintures et photos avant le reste ; à égalité, l'ordre actuel.

| 8 musées | Note sans classement | Avec classement |
|---|---|---|
| 30 requêtes, filtres d'origine | 0,73 | 0,73 |
| 30 requêtes, 4K seul | 1,14 | 1,22 (bons 5,0 → 5,5) |
| A2, filtres d'origine | 1,35 | 1,42 (bons 6,3 → 6,7) |
| A2, 4K seul | 1,58 | **1,79** (bons 6,9 → 8,3) |

Le classement ne sert qu'avec un vivier large : **après** a, pas avant. Il ne porte que sur la page reçue de chaque source. La « qualité » (marques Commons, définition) viendrait en second critère ; son effet n'a pas été mesuré.

### c. Recherche en langage naturel, par un agent

« des fleurs printanières, lumineuses, pas de nature morte » → un appel à un modèle, qui rend un JSON imposé par schéma (*structured outputs*) : requêtes par source, filtres existants (type, période, orientation, musées), mots à exclure. L'application applique ensuite **ses propres** filtres : le modèle ne touche ni au filtre de contenu ni aux droits. « Pas de nature morte » doit être appliqué chez nous (titre, sujets), peu de sources sachant exclure. « Lumineuses » ne se vérifie pas sur du texte.

Coût estimé par recherche (hypothèse : 1 200 jetons en entrée ; 300 en sortie, 600 pour Opus avec sa réflexion ; tarifs Anthropic au 3/11/2026) :

| Modèle | Prix par million (entrée / sortie) | Par recherche | 600 recherches par mois |
|---|---|---|---|
| `claude-haiku-5-5` | 0,10 $ / 0,50 $ | ≈ 0,0003 $ | ≈ 0,16 $ |
| `claude-sonnet-5-5` | 2 $ / 10 $ | ≈ 0,005 $ | ≈ 3 $ |
| `claude-opus-5-5` | 4 $ / 20 $ | ≈ 0,017 $ | ≈ 10 $ |

- **Latence : non mesurée** (pas de clé). Ordre de grandeur attendu : 1 à 2 s avec Haiku, 2 à 5 s avec les autres, **en plus** des musées. À mesurer avant de décider ; mettre la réponse en cache par texte saisi.
- **Clé** dans les réglages, facultative. La carte cite « le même principe qu'Unsplash » : il n'y a aujourd'hui **aucune clé Unsplash dans le code** (écarté, voir `fournisseurs-oeuvres.md`). Ce réglage serait donc à créer, comme l'appel HTTPS en POST (`network.py` ne fait que des GET) ou la dépendance au SDK.
- **Repli sans clé, ou si l'appel échoue ou tarde :** le dictionnaire (a), sans message bloquant.
- **Vie privée :** le texte saisi part chez le fournisseur du modèle. À dire dans les réglages.
- **Gain : non mesuré.** A2 en est une approximation écrite à la main pour des requêtes courtes. L'apport propre de c est la phrase longue ; elle n'a pas été essayée au banc, mais les sources qui exigent tous les mots (NGA, Rijksmuseum, Getty) rendront très probablement zéro.

### d. Dire ce qui a été cherché, et ce qui a été écarté

Sous la barre de recherche, par exemple :

> Recherché : *flowers, flower, bouquet* (Rijksmuseum : + *bloemen*) · 6 musées
> Écartées : 12 en portrait · 9 sans description (Getty) · Chicago et Cleveland n'ont pas d'image 4K

Le banc le justifie : deux tiers des œuvres 4K trouvées ne sont pas affichées par défaut, et deux sources sur huit ne répondent jamais en 4K, sans que l'écran en dise la raison. Un clic sur un terme doit permettre de le retirer. Coût faible, aucun appel de plus. Elle doit arriver **avec** a : une traduction invisible déroute.

## 5. Recommandation finale

| Ordre | Quoi | Effort | Gain mesuré (page 1) |
|---|---|---|---|
| **1** | Activer NGA, Commons, Rijksmuseum | réglage | requêtes sans résultat 23 → 6 sur 30 (chiffre avec les 8 musées) |
| **2** | **a (A2, dictionnaire français → anglais + pluriels et synonymes) avec d (afficher ce qui a été cherché)** | moyen | requêtes françaises : note 0,34 → 1,35 ; bons 1,6 → 6,3 sur 10 ; œuvres 2,4 → 15,6 ; zéros 4 → 0 sur 13 |
| 3 | Sujets de la NGA dans la recherche | petit | « still life » 39 → 108 candidates, « flowers » 12 → 25 |
| 4 | b, classement | petit à moyen | après 2 : note 1,35 → 1,42 (4K seul : 1,58 → 1,79) |
| 5 | Néerlandais pour le Rijksmuseum | petit, une fois a faite | +19 % d'œuvres 4K au Rijksmuseum |
| 6 | c, langage naturel | gros | à mesurer ; garder pour après |

**Commencer par 2** côté code, après le réglage 1.

### Deux décisions pour l'opérateur (je ne les prends pas)

| Question | Gain mesuré (30 requêtes, 8 musées, page 1) | Ce qu'on risque |
|---|---|---|
| Ne plus masquer, à la recherche manuelle, les œuvres dont le seul défaut est de n'avoir **aucun sujet** (Getty, une partie de Commons ; Cleveland hors 4K) | œuvres 5,2 → 7,3 ; zéros 6 → 3 ; note 0,73 → 0,91 | afficher une œuvre sensible que seul le titre n'aurait pas signalée |
| Ne plus filtrer sur « paysage » par défaut | œuvres 5,2 → 7,1 ; zéros 6 → 3 ; note 0,73 → 0,88 | des portraits à recadrer ou à encadrer sur la Frame |

## 6. Constats hors carte

- ~~`network.py:26-30` (`public_address`) prenait la première adresse par ordre alphabétique~~ — **corrigé** : IPv4 est désormais préférée à IPv6 (cause des « Network is unreachable » vus avec la NASA sur un serveur sans IPv6).
- Chicago, sans filtre 4K, ne dit jamais « aucun résultat » : après les œuvres proches viennent tous les autres tableaux.
- Commons, comptage inexpliqué : « cat » annonce 63 676 fichiers contre 290 pour « dog », et « cat dog » 63 684 contre 225 pour « dog cat ».

## Annexe A. Sondes (total annoncé par la source)

| Sonde | Met | Chicago | Cleveland | NGA | Rijks | Getty | Commons | NASA |
|---|---|---|---|---|---|---|---|---|
| flower | 39489 | 62318 | 1819 | 25 | 7 | 9 | 1436 | 457 |
| flowers | 39474 | 62318 | 1808 | 19 | 52 | 8 | 1441 | 457 |
| flow | 9744 | 62318 | 111 | 0 | 0 | 9 | 19060 | 2999 |
| flower* | 39489 | 62318 | 1817 | 25 | 7 | 9 | 1463 | 0 |
| Noel | 325 | 62318 | 10 | 9 | 0 | 0 | 128 | 14 |
| Noël | 325 | 62318 | 10 | 9 | 0 | 2 | 127 | 0 |
| fleurs | 2309 | 62318 | 42 | 1 | 0 | 0 | 1527 | 0 |
| fleur | 2221 | 62318 | 49 | 0 | 0 | 0 | 1526 | 0 |
| still life | 1483 | 62318 | 103 | 45 | 162 | 18 | 3095 | 54 |
| "still life" | 1197 | 43 | 103 | 45 | 162 | 18 | 1878 | 0 |
| still OR life | 6063 | 62318 | 3109 | 0 | 0 | 3 | 61999 | 54 |
| cat dog | 182 | 62318 | 2 | 0 | 1 | 0 | 63684 | 2 |
| cat -dog | 182 | 62318 | 2 | 0 | 1 | 0 | 63394 | 2 |
| cat OR dog | 1006 | 62318 | 335 | 0 | 0 | 0 | 63684 | 2 |
| xqzv flowers | 0 | 62318 | 0 | 0 | 0 | 0 | 0 | 0 |
| Venetie | 64 | 62318 | 0 | 0 | 0 | 0 | 58 | 8 |
| Venetië | 0 | 62318 | 0 | 0 | 7 | 0 | 397 | 0 |
| Monet water lilies | 285 | 62318 | 1 | 0 | 0 | 0 | 32 | 0 |

## Annexe B. Variantes utilisées

| Requête | A1 | A2 | Néerlandais (A3) |
|---|---|---|---|
| fleurs | flowers | flowers, flower, bouquet, floral | bloemen |
| Noël | Christmas | Christmas, nativity, adoration of the shepherds | kerstmis, aanbidding der herders |
| mer | sea | sea, seascape | zee, zeegezicht |
| chat | cat | cat, cats | kat |
| montagne | mountain | mountain, mountains | berglandschap |
| neige | snow | snow, winter landscape | sneeuw, winterlandschap |
| nuit | night | night, moonlight | nacht, maanlicht |
| portrait de femme | portrait of a woman | + portrait of a lady | portret van een vrouw |
| estampe japonaise | japanese print | + ukiyo-e | japanse prent |
| nature morte | still life | still life | stilleven |
| paysage d'automne | autumn landscape | + autumn | herfstlandschap, herfst |
| Venise | Venice | Venice, grand canal | Venetië |
| nymphéas | water lilies | water lilies | waterlelies |

Les scripts du banc, les réponses brutes (`raw.jsonl`) et les notes sont joints à la carte (`recherche-banc.zip`), hors du dépôt. Les vignettes notées ne sont pas jointes ; les sorties des sondes sont celles du tableau ci-dessus.

## Mise en œuvre (recommandation 2, a + d)

Le dictionnaire est `art_frames/query_terms.json` (clé en minuscules sans accents → termes anglais, le principal d'abord, trois au plus) ; `art_frames/query_terms.py` le lit. `Searcher.find()` demande chaque terme à chaque musée, Commons recevant aussi le texte tapé ; « chercher exactement » (`exact=1` dans l'adresse) envoie le texte tel quel. Un nom d'artiste ou un mot inconnu part inchangé. Pour enrichir : ajouter une ligne au fichier ; `tests/test_query_terms.py` vérifie sa forme.

### Banc rejoué : mesuré avant / après

Le banc de `recherche-banc.zip` (carte d'audit d2689d77) a été rejoué le 6 décembre 2026 avec le code de cette branche, en réel, sur les 13 requêtes françaises. Conditions de la simulation A2 de l'audit : 8 musées, 4K seul (aucun filtre de contenu ni d'orientation), première page, les 10 premiers résultats, chaque œuvre notée 0-2 avec les notes à l'œil de l'audit (`ratings.py`, `sheets.json`). Toutes les œuvres revenues, avant comme après, y avaient déjà une note : aucune n'a été notée de nouveau. Note d'une requête = somme des notes des 10 premiers ÷ 10, comme `analyse.py` (moins de 10 résultats pénalise la note).

- **Avant** : `exact=1`, le texte tapé part tel quel (le comportement de la base).
- **Après** : `Searcher.find()` traduit par le dictionnaire, Commons reçoit aussi le texte français.

| | avant | après | simulation A2 de l'audit |
|---|---|---|---|
| note moyenne des 13 requêtes françaises | **0,38** | **1,52** | 0,34 → 1,35 |
| requêtes sans résultat | **3 / 13** (fleurs, portrait de femme, Venise) | **0 / 13** | 4 → 0 |

Avant, la mesure en direct trouve 3 requêtes sans résultat, non 4 : les réponses des musées ont changé depuis la collecte du banc d'origine (paysage d'automne, sans résultat alors, en a 5 aujourd'hui). L'après est à 0, comme prévu.

Détail (note, œuvres vues sur 10) :

| requête | avant | après |
|---|---|---|
| fleurs | 0,0 (0) | 1,5 (10) |
| Noël | 0,0 (6) | 1,8 (10) |
| mer | 0,2 (3) | 1,7 (10) |
| chat | 0,1 (4) | 1,3 (10) |
| montagne | 1,0 (7) | 1,9 (10) |
| neige | 0,6 (3) | 1,9 (10) |
| nuit | 0,4 (2) | 1,8 (10) |
| portrait de femme | 0,0 (0) | 1,2 (8) |
| estampe japonaise | 0,1 (1) | 0,1 (2) |
| nature morte | 1,2 (6) | 2,0 (10) |
| paysage d'automne | 0,7 (5) | 1,7 (10) |
| Venise | 0,0 (0) | 1,9 (10) |
| nymphéas | 0,6 (3) | 1,0 (5) |

Ce que la mesure dit :
- Le dictionnaire atteint la simulation, et un peu au-dessus (1,52 contre 1,35) : même ordre de grandeur, la différence tient aux résultats du jour et aux œuvres déjà notées.
- Deux requêtes restent faibles : **estampe japonaise** (« japanese print » et « ukiyo-e » ne ramènent que 2 œuvres en 4K) et **nymphéas** (5 œuvres, une seule traduction, « water lilies »). Pistes hors de cette carte : « woodblock print » pour l'estampe.
- Pour 3 requêtes (portrait de femme, estampe japonaise, nature morte), NASA n'a pas répondu après plusieurs essais (erreur réseau) ; elle ne ramène aucune œuvre sur ces sujets, la note n'en dépend pas.
- Le premier rejeu en parallèle a été refusé par le Met, Commons et NASA (limites de débit) ; les chiffres viennent d'un second rejeu à la suite, avec reprise des requêtes incomplètes. Le banc a besoin du bundle de certificats du système (`SSL_CERT_FILE`) hors de l'environnement du dépôt.

Coût : chaque musée reçoit un appel par terme (2 à 3 pour un mot du dictionnaire, Commons un de plus pour le texte tapé). Les appels de Commons et du Met n'ont pas été chronométrés.

## Mise en œuvre (recommandations 3 et 5 : sujets de la NGA, néerlandais pour le Rijksmuseum)

**Sujets de la NGA.** L'index garde une colonne `subject_text` (les sujets et thèmes, sans accents ni majuscules). La recherche par mots demande que chaque mot soit un mot entier du titre, de l'artiste **ou** des sujets ; la recherche « Artiste » reste sur l'artiste seul. Un index ancien, sans cette colonne, reste cherché par titre et artiste jusqu'à sa reconstruction, qui a lieu aussitôt (comme pour la colonne des sujets).

**Néerlandais.** `art_frames/query_terms_nl.json` donne, pour les mêmes clés que le dictionnaire français, un ou deux termes néerlandais (Annexe B, étendue à tout le dictionnaire). `Searcher.search()` les demande **au Rijksmuseum seul**, après les termes anglais ; pas pour une recherche exacte, un nom d'artiste ou un mot inconnu du dictionnaire. La note « Recherché : … » ne les cite pas.

### Mesuré avant / après (6 décembre 2026, réseau réel)

**NGA**, index du jour reconstruit (21 062 œuvres, 15 576 avec sujets) ; peintures et photos en paysage ayant des sujets, avant filtre de contenu :

| Requête | avant | après |
|---|---|---|
| still life | 39 | **108** |
| flowers | 12 | **25** |
| flower | 1 | 12 |
| mountain | 13 | 35 |
| snow | 9 | 15 |
| night | 5 | 10 |

Tous les chiffres de l'audit sont retrouvés à l'identique. `nga.search()` renvoie, toutes œuvres confondues, 148 résultats pour « still life » (45 avant) et 45 pour « flowers » (19 avant).

**Rijksmuseum**, 12 sujets français du banc, 4K seul, première page de `Searcher.find()` sur ce musée, œuvres distinctes : **109 → 128 (+17 %)**, contre +19 % à l'audit (117 → 139) ; le jour et le mode de comptage diffèrent. Gains surtout pour montagne (4 → 11), mer (16 → 21), portrait de femme (6 → 8) ; nature morte, Noël, Venise, paysage d'automne, nymphéas : inchangés.

**Banc de 13 requêtes françaises**, 8 musées, 4K seul, 10 premiers, mêmes notes 0-2 : note moyenne **1,52 → 1,53**, requêtes sans résultat 0 → 0. Autrement dit, **ces deux ajouts élargissent les candidats mais ne changent pas la première page du banc** (la note ne bouge que pour portrait de femme, 1,2 → 1,5, du fait du néerlandais, et un peu en baisse pour paysage d'automne, 1,7 → 1,5, œuvres du jour). Leur intérêt est dans la profondeur : plus d'œuvres au fil des pages et pour les recherches enregistrées. Une œuvre revenue, non notée, a compté pour 0.

Coût : un appel de plus par terme néerlandais, pour le Rijksmuseum seulement.

## Mise en œuvre (recommandation 4 b : classement)

`Searcher.search()` prend toujours les résultats à tour de rôle, puis les **classe** (`_rank`, tri stable) : mot principal du dictionnaire dans le titre, puis un autre terme dans le titre, puis un terme dans les sujets ; à égalité, une œuvre de musée avant NASA, une peinture ou une photo avant le reste, une image 4K d'abord ; sinon l'ordre des tours. Le classement ne porte que sur les réponses **arrivées** : une source lente reste « partielle » et ses œuvres viennent à la page suivante, comme avant. Une recherche par artiste n'est pas classée. Aucun appel de plus.

### Mesuré avant / après (6 décembre 2026, réseau réel)

Même méthode que les sections précédentes : 13 requêtes françaises, 8 musées, **4K seul** (aucun filtre de contenu ni d'orientation), première page, 10 premiers résultats, notes 0-2 de l'audit (`ratings.py`, `sheets.json`), `SSL_CERT_FILE` positionné, requêtes à la suite. « Avant » : même code avec `_rank` neutralisé ; « après » : classement actif, rejoués l'un après l'autre le même jour. Seule la liste de départ des œuvres vues diffère.

| 13 requêtes françaises, 8 musées, 4K seul | avant | après | audit (simulation A2) |
|---|---|---|---|
| note moyenne | **1,55** | **1,57** | 1,58 → 1,79 |
| bons (note 2) sur 10, moyenne | **7,0** | **7,3** | 6,9 → 8,3 |
| requêtes sans résultat | 0 / 13 | 0 / 13 | 0 / 13 |

| requête | avant | après |
|---|---|---|
| fleurs | 1,5 (6 bons) | 1,6 (7) |
| Noël | 1,8 (9) | 2,0 (10) |
| mer | 1,7 (8) | 1,5 (7) |
| chat | 1,4 (6) | 1,5 (7) |
| montagne | 1,9 (9) | 1,9 (9) |
| neige | 1,9 (9) | 1,7 (8) |
| nuit | 1,7 (7) | 1,6 (6) |
| portrait de femme | 1,5 (6) | 1,5 (6) |
| estampe japonaise | 0,1 (0) | 0,1 (0) |
| nature morte | 2,0 (10) | 2,0 (10) |
| paysage d'automne | 1,7 (7) | 2,0 (10) |
| Venise | 1,9 (9) | 2,0 (10) |
| nymphéas | 1,0 (5) | 1,0 (5) |

**Le gain de l'audit n'est pas retrouvé.** Le classement donne +0,02 (1,55 → 1,57), non +0,21 (1,58 → 1,79). Trois raisons probables, non vérifiées une à une :
- le point de départ est déjà à 1,55 : le dictionnaire et le néerlandais, faits depuis, remontent déjà les bonnes œuvres, que l'audit n'avait pas ;
- cinq requêtes montent (Noël, paysage d'automne, Venise, fleurs, chat), trois baissent (mer, neige, nuit) : la page reçue de chaque source ne change pas, et le classement ne fait que la réordonner ;
- l'audit simulait sur les réponses du jour de la collecte ; ici les réponses sont celles d'aujourd'hui.

Limites de la mesure : le **Met** a refusé de nombreux appels (`FetchError`, limites de débit : 17 fois avant, 30 fois après, avec reprises) et **NASA** a échoué à plusieurs reprises (`OSError`), **Getty** a dépassé le délai (12 fois, avant) ; les reprises sont limitées à 3 essais et ne comptent ni NASA ni Getty. Les 10 premiers ne sont donc pas strictement comparables d'un rejeu à l'autre. Trois œuvres de « après » (fleurs, mer, neige) ne figurent pas dans les notes du banc : elles comptent 0, ce qui sous-estime légèrement l'« après ». **Les termes classés.** Après relecture, `_rank` reçoit tous les termes réellement demandés (anglais, puis néerlandais pour le Rijksmuseum, puis le mot tapé pour Commons ; le terme principal reste en tête), non plus les seuls termes anglais. Les 13 requêtes ci-dessus et les 30 ci-dessous ont été rejouées avec ce code.

### Banc complet de 30 requêtes (6 décembre 2026)

Archive retrouvée : `recherche-banc.zip`, carte d'audit d2689d77. Les 30 requêtes de `run.py` (13 françaises, 15 anglaises ou mixtes, 2 noms d'artistes, ces derniers non classés) rejouées en réel avec `Searcher.find()`, 8 musées, 4K seul, première page, 10 premiers, notes 0-2 de `ratings.py`. « Avant » : `_rank` neutralisé ; « après » : classement actif, l'un après l'autre. Une œuvre revenue sans note compte 0.

| | avant | après |
|---|---|---|
| 30 requêtes : note moyenne | **1,38** | **1,37** |
| 30 requêtes : bons (note 2) sur 10 | 6,3 | 6,3 |
| 13 françaises : note | 1,55 | 1,57 |
| 15 anglaises ou mixtes : note | 1,29 | 1,25 |
| 2 noms d'artistes : note | 0,90 | 0,90 |
| requêtes sans résultat | 1 / 30 (Hokusai) | 1 / 30 (Hokusai) |
| œuvres sans note | 1 / 238 | 8 / 239 |

**Le gain de l'audit (1,58 → 1,79, 4K seul) n'est pas retrouvé sur le banc complet.** Le classement est neutre en moyenne (1,38 → 1,37) : il monte sur paysage d'automne (1,7 → 2,0), Noël (1,8 → 2,0), Venise (1,9 → 2,0), chat, Paris, fleurs ; il baisse sur mer et sea (1,7 → 1,5), neige et snow (1,9 → 1,7), Venice (1,9 → 1,5, dont 2 œuvres non notées comptées 0), nuit. Les requêtes anglaises (-0,04) n'y gagnent rien. Mêmes raisons probables que ci-dessus, non vérifiées une à une. Limites : réponses du jour, non celles de la collecte ; le Met et NASA ont refusé des appels (reprises limitées) ; les 8 œuvres non notées de « après » sous-estiment un peu cette colonne (au plus 0,1 sur la moyenne d'une requête).

## Après le lot G

*Banc de 30 requêtes rejoué une fois le 8 décembre 2026, en réel et hors CI, sur `homelab` (`4190d63`) : traduction et élargissement, sujets NGA et néerlandais pour le Rijksmuseum, classement, nouveaux défauts et correctif IPv6 ensemble.*

**Réglages** : ceux d'origine d'aujourd'hui, soit 6 musées (Met, Cleveland, Chicago, NGA, Commons, Rijksmuseum), orientation « Toutes », 4K et filtre de contenu. **Mesures** : « note » = somme des notes 0-2 des 10 premiers ÷ 10 (une place vide vaut 0) ; « bons » = notes 2 parmi ces 10 ; « œuvres » = œuvres en page 1.

### Avant / après

« Avant » est recalculé depuis les réponses de l'audit (`raw.jsonl`, 6 décembre), sans nouvel appel. La première colonne est la situation que voyait l'utilisateur ; la deuxième retrouve les chiffres de l'audit avec 8 musées ; la troisième applique les réglages d'aujourd'hui aux réponses de l'audit, pour séparer l'effet des réglages de celui du code.

| 30 requêtes | Avant : 3 musées, filtres d'origine | Avant : 8 musées, filtres d'origine | Avant : 6 musées, « Toutes » | **Après le lot G** |
|---|---|---|---|---|
| Note | 0,04 | 0,73 | 0,88 | **1,40** |
| Bons sur 10 | 0,2 | 3,4 | 4,0 | **6,5** |
| Œuvres en page 1 | 0,3 | 5,2 | 7,1 | **13,8** |
| Requêtes à zéro | 23 | 6 | 3 | **0** |

| Par groupe : note / bons / œuvres / requêtes à zéro | Avant : 3 musées | Avant : 6 musées, « Toutes » | Après |
|---|---|---|---|
| 13 françaises | 0,02 / 0,1 / 0,2 / 11 | 0,38 / 1,8 / 3,1 / 3 | **1,62 / 7,6 / 20,5 / 0** |
| 15 anglaises ou mixtes | 0,05 / 0,3 / 0,3 / 11 | 1,28 / 5,7 / 10,4 / 0 | **1,25 / 5,7 / 8,7 / 0** |
| 2 noms d'artistes | 0,10 / 0,5 / 0,5 / 1 | 1,10 / 5,5 / 8,0 / 0 | **1,05 / 5,0 / 8,0 / 0** |

- **Le français est réglé en moyenne**, et fait mieux que l'anglais : il passe par le dictionnaire, l'anglais non.
- **L'anglais ne gagne rien au code** (1,28 → 1,25 à réglages égaux) : son gain vient des réglages. Quelques requêtes montrent moins d'œuvres qu'à l'audit (Venice 14 → 8, still life 28 → 18, snow 12 → 9) ; les réponses sont d'un autre jour et la cause n'a pas été cherchée.
- **Chicago et Cleveland ne rendent rien en 4K** : des 6 musées, 4 alimentent la page. Places des 10 premiers : Rijksmuseum 109, Commons 82, NGA 29, Met 15.

Détail par requête (note / bons / œuvres) :

| Requête | Avant : 3 musées | Avant : 6 musées, « Toutes » | Après |
|---|---|---|---|
| fleurs | 0,0 / 0 / 0 | 0,0 / 0 / 0 | 2,0 / 10 / 22 |
| flowers | 0,0 / 0 / 0 | 1,4 / 5 / 20 | 2,0 / 10 / 16 |
| flower | 0,0 / 0 / 0 | 1,1 / 4 / 8 | 1,1 / 4 / 8 |
| bouquet | 0,0 / 0 / 0 | 0,2 / 1 / 1 | 0,2 / 1 / 1 |
| Noël | 0,0 / 0 / 0 | 0,0 / 0 / 6 | 2,0 / 10 / 28 |
| Christmas | 0,0 / 0 / 0 | 0,8 / 4 / 4 | 0,8 / 4 / 4 |
| mer | 0,2 / 1 / 2 | 0,2 / 1 / 3 | 1,7 / 8 / 30 |
| sea | 0,4 / 2 / 2 | 1,7 / 8 / 18 | 1,7 / 8 / 17 |
| chat | 0,0 / 0 / 0 | 0,1 / 0 / 4 | 1,4 / 6 / 11 |
| cat | 0,0 / 0 / 0 | 1,0 / 5 / 5 | 0,8 / 4 / 4 |
| montagne | 0,0 / 0 / 1 | 1,0 / 5 / 7 | 1,9 / 9 / 26 |
| mountain | 0,0 / 0 / 0 | 1,8 / 8 / 10 | 1,4 / 6 / 8 |
| neige | 0,0 / 0 / 0 | 0,6 / 3 / 3 | 1,9 / 9 / 32 |
| snow | 0,0 / 0 / 0 | 1,9 / 9 / 12 | 1,5 / 7 / 9 |
| nuit | 0,0 / 0 / 0 | 0,4 / 2 / 2 | 1,6 / 6 / 38 |
| night | 0,0 / 0 / 0 | 1,5 / 5 / 10 | 1,5 / 5 / 10 |
| portrait de femme | 0,0 / 0 / 0 | 0,0 / 0 / 0 | 1,5 / 6 / 10 |
| portrait of a woman | 0,0 / 0 / 0 | 0,9 / 4 / 5 | 0,9 / 4 / 5 |
| estampe japonaise | 0,0 / 0 / 0 | 0,1 / 0 / 1 | 0,1 / 0 / 2 |
| japanese print | 0,0 / 0 / 1 | 0,0 / 0 / 1 | 0,0 / 0 / 1 |
| nature morte | 0,0 / 0 / 0 | 1,2 / 6 / 6 | 2,0 / 10 / 18 |
| still life | 0,2 / 1 / 1 | 2,0 / 10 / 28 | 2,0 / 10 / 18 |
| paysage d'automne | 0,0 / 0 / 0 | 0,7 / 3 / 5 | 2,0 / 10 / 23 |
| autumn landscape | 0,2 / 1 / 1 | 1,6 / 8 / 8 | 1,8 / 9 / 9 |
| Paris | 0,0 / 0 / 0 | 1,4 / 6 / 12 | 1,5 / 7 / 12 |
| Venise | 0,0 / 0 / 0 | 0,0 / 0 / 0 | 2,0 / 10 / 22 |
| Venice | 0,0 / 0 / 0 | 1,9 / 9 / 14 | 1,5 / 7 / 8 |
| Hokusai | 0,2 / 1 / 1 | 0,2 / 1 / 1 | 0,2 / 1 / 1 |
| Monet | 0,0 / 0 / 0 | 2,0 / 10 / 15 | 1,9 / 9 / 15 |
| nymphéas | 0,0 / 0 / 0 | 0,6 / 3 / 3 | 1,0 / 5 / 5 |

### Les 5 pires requêtes restantes

Les motifs de masquage viennent d'une sonde faite après le rejeu (`reveal`, mêmes réglages) ; « type » désigne une œuvre qui n'est ni peinture ni photographie, « contenu » une fiche sans sujets ou un autre doute.

| Requête | Note / bons / œuvres | Cause probable |
|---|---|---|
| japanese print | 0,0 / 0 / 1 | Les estampes ne sont ni peinture ni photo : masquées (2 sur 2 dans la sonde). La seule œuvre montrée est hors sujet (un tableau de Theodore Robinson, au Met). |
| estampe japonaise | 0,1 / 0 / 2 | Même cause. La traduction (*japanese print*, *ukiyo-e*) fonctionne, mais 3 œuvres sont masquées pour le type et 3 pour le contenu ; les 2 montrées ne sont pas des estampes japonaises. |
| bouquet | 0,2 / 1 / 1 | 13 masquées contre 1 montrée : surtout des estampes et dessins de la NGA (type), et des fiches Commons sans sujets. Le mot n'est pas dans le dictionnaire : ni synonymes ni néerlandais. |
| Hokusai | 0,2 / 1 / 1 | 8 masquées : estampes du Met (type) et fiches Commons sans sujets. |
| Christmas | 0,8 / 4 / 4 | **L'anglais n'est pas élargi** : le dictionnaire n'a que des clés françaises. « Noël » demande aussi *nativity* et *adoration of the shepherds* et montre 28 œuvres (note 2,0). Les 4 montrées sont bonnes. |

*Cat* (0,8 / 4 / 4) est ex æquo avec *Christmas* et relève de la même cause (« chat » : 11 œuvres).

**Pour la suite.** Dans ces 5 requêtes, hormis les deux sur l'estampe, ce qui s'affiche est juste : il manque surtout des œuvres.

1. **Élargir aussi les requêtes anglaises** (des clés anglaises dans le dictionnaire) : petit, sans modèle. Vise *Christmas*, *cat*, *portrait of a woman*.
2. **Décider du sort des estampes** (et des fiches sans sujets, masquées sur décision de l'opérateur) : c'est ce qui plafonne *japanese print*, *estampe japonaise*, *Hokusai* et *bouquet*.
3. **Recherche par agent** : le banc ne la justifie pas. Sur ces 5 requêtes courtes, un agent pourrait élargir *Christmas*, ce que le dictionnaire fait aussi, mais ne démasquerait rien. Son apport propre, la phrase longue, n'est pas mesuré par ce banc.

### Limites

- **Le banc a attendu chaque source (jusqu'à 90 s) ; l'application n'attend que 6 s.** Pendant le rejeu, 14 appels réussis sur 31 au Met et 10 sur 50 au Rijksmuseum ont dépassé 6 s : leurs œuvres arriveraient à la page suivante. 66 des 235 places des 10 premiers viennent d'une source qui a eu, pour cette requête, un appel lent ou en échec (majorant). La page 1 à l'écran peut donc être plus pauvre que ce tableau.
- Le Met a refusé 9 appels ; 5 requêtes ont été reprises (Christmas, mer, neige, estampe japonaise, Venice). À la fin, toutes les sources avaient répondu.
- Notes : 233 des 235 places avaient une note de l'audit ; les 2 œuvres nouvelles ont été notées à l'œil par un agent (« View on the Hudson in Autumn », 2 pour l'automne ; « Alaeutian Chief and Two Warriors », 0 pour *snow*). Aucune n'est comptée 0 faute de note.
- Une seule passe, un seul jour ; 30 requêtes choisies par un agent, pas l'historique de l'opérateur.
