# Affiches anciennes : étude de qualité

Carte d'étude, aucun code. Question : brancher les affiches anciennes (voyage, WPA des années 1930, Belle Époque) comme source d'œuvres pour la Frame ? Règle de l'opérateur : 4K de bonne qualité, dans le doute on écarte.

« 4K » = au moins 3840×2160. Mesures faites le 2026-12-06 depuis le poste de développement.

## Règle de mesure

Le filtre réel des fournisseurs est `covers_4k` (`art_frames/providers/base.py:100`) : une image passe si elle couvre 3840×2160 avec au plus 5 % d'agrandissement, **portrait compris**. Concrètement : largeur ≥ 3657 px et hauteur ≥ 2057 px. Une affiche portrait de 3840 px de large ou plus passe donc. (Une première version de cette étude comptait à tort un filtre « paysage 4K » et trouvait 0 partout.)

## Ce qui a pu être mesuré

| Source | Accès direct depuis cette machine | Contournement essayé | Mesuré ? |
|---|---|---|---|
| Wikimedia Commons | API ouverte | | **Oui**, 53 fichiers (3 recherches) |
| Library of Congress (WPA) | **403** Cloudflare sur `loc.gov` (API, `info:iiif`, `?fo=json`) | `tile.loc.gov` (images) répond **200** sans Cloudflare, mais on ne peut pas trouver l'URL d'une image sans l'API ; fichiers LOC repris sur Commons | Via Commons seulement (20 fichiers) |
| Gallica / BnF | **403** Cloudflare (IIIF `info.json`, `.item`, SRU) | fichiers Gallica repris sur Commons (« BNF Gallica ») | Via Commons seulement (20 fichiers) |
| Paris Musées | API : pas de réponse / clé requise ; site : 404 sur la collection | fichiers « Paris Musées » repris sur Commons (CC0) | Via Commons seulement (27 fichiers, 2 recherches) |

**Limite explicite** : l'accès direct aux trois sources, par API ou IIIF, est impossible d'ici (Cloudflare 403, ou pas de clé). Les chiffres LOC, Gallica et Paris Musées ci-dessous portent sur les copies **déjà présentes sur Commons**, un sous-ensemble non représentatif (ce sont des affiches choisies par des contributeurs). Une mesure sur les sources elles-mêmes reste à faire depuis le homelab.

## Résultats Commons : part qui passe `covers_4k`

| Recherche | Fichiers | Portrait | Passent `covers_4k` | Part | Licence |
|---|---|---|---|---|---|
| « WPA poster Works Progress Administration » | 20 | 19 | **2** | 10 % | domaine public (un CC0) |
| « vintage travel poster » | 20 | 20 | **2** | 10 % | domaine public, un CC BY-SA 4.0 (à écarter) |
| « affiche Belle Époque Chéret » | 13 | 13 | **1** | 8 % | domaine public |
| **Total des trois** | **53** | 52 | **5** | **9 %** | |

Les 5 qui passent sont tous en portrait : Little Jessie James WPA (5840×9157), New York City municipal airports WPA (9046×11422), Mojave Trails (5400×7200), Steens Mountain (5400×7200), Cleveland cycles (4510×6074).

### Par source, via les copies Commons (20 fichiers max par recherche)

| Source (recherche Commons) | Fichiers | Portrait | Passent `covers_4k` | Licence des gagnants |
|---|---|---|---|---|
| Library of Congress WPA / Federal Art Project | 20 | 20 | 0 (4 ont un côté ≥ 3840) | |
| Gallica / BnF « affiche BNF Gallica » | 20 | 20 | 3 (6019×7548, 7734×12012, 7491×10791) | domaine public |
| Paris Musées / Carnavalet « affiche » | 20 | 15 | 5 | CC0 |
| Paris Musées « affiche Belle Époque » | 7 | 4 | 4 (dont deux frises paysage 8468×4809 et 8864×5476) | CC0 |

Paris Musées est la seule source avec de vrais paysages 4K, mais ce sont des frises et affiches d'exposition, pas des affiches de voyage ou WPA.

- **Format** : 52 fichiers sur 53 sont en portrait (rapport habituel 2:3 à 3:4). La seule image en paysage fait 1291×685. Sur la Frame 16:9, une affiche 2:3 affichée en entier ne prend qu'environ 37 % de la largeur : le cadrage par défaut « contain » pose l’image entière sur un fond #e9e2d7 ou sur la couleur du passe-partout, avec une marge de chaque côté. La remplir en rognant couperait le titre et le lettrage, qui font l'affiche.
- **Taille** : la grande majorité fait 1 000 à 2 000 px de large (les affiches Flickr de voyage : 1 024 px de haut au maximum). Les numérisations vraiment grandes (WPA de la LOC : jusqu'à 9046×11422 ; Mojave et Steens Mountain : 5400×7200) sont des exceptions, toutes en portrait. Les rares belles images en hauteur (≥ 2160 px) tiendraient en plein écran mais en bande étroite.
- **Licence** : le domaine public domine (œuvres fédérales américaines, œuvres anciennes). Il y a des intrus (CC BY-SA, copies de Pinterest) : un filtre sur la licence est indispensable.
- **Qualité** : non jugée à l'œil, aucune image n'a été téléchargée. Les affiches anciennes numérisées présentent en général des pliures, des taches et des marges variables, et beaucoup de fichiers Commons sont des recadrages ou des « edit » (ex. « maid poster cropped »). Rien n'a pu être mesuré ici : on ne peut pas garantir l'absence de ces défauts sans tri humain, ce qui va à l'encontre de l'import automatique.

## Recommandation

**Ne rien brancher en automatique pour l'instant.**

1. Le blocage principal est le **rendu**, plus la taille : environ 9 % des fichiers Commons passent `covers_4k`, mais presque tous sont en portrait. Une affiche 2:3 occupe environ 37 % de la largeur de la Frame en « contain », avec de grandes marges ; la rogner en « cover » coupe le titre et le lettrage.
2. Le filtre de qualité ne peut pas être automatique (pliures, taches, recadrages, licences mixtes) ; la qualité visuelle n'a pas été jugée à l'œil.
3. LOC, Gallica et Paris Musées restent inaccessibles directement depuis cette machine ; les mesures passent par Commons. Gallica garde en plus une licence d'usage non commercial.

Pistes si l'opérateur tient aux affiches :
- un fournisseur **Commons** filtré par `covers_4k` et par licence (domaine public/CC0) serait techniquement possible et sans Cloudflare, mais seulement après la décision de rendu portrait ;
- ouvrir une carte pour un mode « portrait » (deux affiches côte à côte), qui est un sujet de rendu ;
- ou les ajouter **à la main** ;
- mesurer LOC, Gallica et Paris Musées depuis le homelab si l'opérateur le valide.
