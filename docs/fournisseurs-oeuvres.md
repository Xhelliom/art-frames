# Fournisseurs d'œuvres et recherche multi-sources — conclusion

*Exploration du 5 décembre 2026. Tous les chiffres viennent d'appels réels (curl), faits depuis le serveur de développement. Aucun code n'a été modifié.*

## La question

Pour la phase « Œuvres automatiques », il faut savoir quels fournisseurs offrent des images **libres, en paysage, d'au moins 3840×2160**, et comment construire autour d'eux :

- une recherche unique sur tous les fournisseurs ;
- l'import en masse ;
- des recherches enregistrées qui alimentent « Daily artwork ».

## En bref

1. **Le meilleur fournisseur pour la Frame n'est pas encore branché : la National Gallery of Art** (Washington). Sur 1 417 peintures en paysage, 1 401 dépassent 3840×2160. L'API ne demande pas de clé et les images sont en CC0. Elle n'a pas d'API de recherche : on interroge un index local, construit à partir de son jeu de données public.
2. **Rijksmuseum** : ≈ 55 % des œuvres en 4K, CC0, sans clé, mais lent (5 appels par œuvre).
3. **Les sources actuelles sont moyennes pour la 4K.**
   - Met : ≈ 50 %, avec un plafond vers 4000 px.
   - Cleveland : **0 %** avec l'image importée aujourd'hui (JPEG plafonné à 3400 px). La 4K n'existe qu'en TIFF de 73 Mo en médiane.
   - Chicago : le serveur d'images **s'arrête à 1686 px de large** et exige l'en-tête `AIC-User-Agent` (sinon défi Cloudflare, 403).
4. **Unsplash : à ne pas brancher par l'API.** La licence permet l'usage privé. En revanche, les règles de l'API interdisent les « wallpaper applications » et imposent d'afficher l'image depuis les URL d'Unsplash : Art Frames, qui télécharge, cadre et envoie l'image à la TV, va à l'encontre des deux règles.
5. **Aucune clé n'est nécessaire pour la première version** : Met, NGA, Rijksmuseum, Cleveland, Chicago et Wikimedia Commons s'en passent.

## 1. Fournisseurs mesurés

« 4K » ci-dessous signifie : largeur ≥ 3840, hauteur ≥ 2160 et image en paysage. L'échantillon est une recherche « paysage » parmi les peintures.

| Fournisseur | Licence | Clé | Critères acceptés par l'API | Taille connue avant import ? | Part 4K mesurée | Pour la Frame |
|---|---|---|---|---|---|---|
| **Met** (`v1.1/search`) | CC0 (`isPublicDomain` par objet) | non | `q`, `hasImages`, `artistOrCulture`, `dateBegin`/`dateEnd`, `departmentId`, `isHighlight`, `limit`/`offset`. `isPublicDomain` est **ignoré** (même total avec ou sans). | **Non** dans l'API. Une lecture partielle des 256 premiers Ko du JPEG donne les dimensions. | 12/24 (50 %). Plafond ≈ 4000 px ; 6 images entre 3805 et 3811 px de large. | Bon, mais il faut 1 appel par objet (12 par page). L'ancien `v1/search` a été retiré le 1/10/2026. |
| **Cleveland** | CC0 (`share_license_status`) | non | `q`, `artists`, `type`, `created_after`/`created_before`, `department`, `cc0`, `has_image`, `skip`/`limit` | **Oui**, dans la réponse (`images.full`/`print`/`web` avec largeur et hauteur) | 29/40 en TIFF `full`, **0/40 en JPEG `print`** (plafond 3400 px) | En 4K, uniquement via des TIFF de 9 à 496 Mo (médiane 73 Mo). Le code refuse aujourd'hui les TIFF, les fichiers de plus de 25 Mo et les images de plus de 40 Mpx. |
| **Art Institute of Chicago** | CC0 (`is_public_domain`) | non | `q`, ou requête Elasticsearch (`artist_title`, `date_start`, `classification_title`…) | **Oui** (`thumbnail.width`/`height` = image d'origine) | 14/40 (beaucoup d'images plafonnées à 3000 px) | Images servies seulement avec l'en-tête `AIC-User-Agent` (sinon 403 « Just a moment… ») et à certaines largeurs, 1686 px au plus : pas de 4K à l'import. Un navigateur ne peut pas envoyer l'en-tête : le serveur relaie les vignettes (843 px). |
| **National Gallery of Art** | CC0 (`openaccess=1`) | non | Pas d'API de recherche (`api.nga.gov` redirige). Le jeu de données CSV sur GitHub (`objects.csv` 83 Mo, `published_images.csv` 92 Mo) contient artiste, dates, classification, titre et dimensions. | **Oui** (colonnes `width`/`height`) | **1 401 / 1 417** peintures en paysage ; 21 448 / 64 009 images toutes catégories | Excellent. Le serveur IIIF livre `full/3840,` en 0,27 s. Il faut un index local (SQLite filtré, quelques Mo) rafraîchi chaque semaine. |
| **Rijksmuseum** (`data.rijksmuseum.nl`, Linked Art) | CC0 (vérifié sur l'objet) | non (l'ancienne API à clé répond 410) | `title`, `creator`, `type`, `creationDate`, `description`, `technique`, `material`, `imageAvailable` ; pagination par lien `next` | **Oui**, via `info.json` du serveur IIIF micr.io, mais après 4 sauts : objet → VisualItem → DigitalObject → info.json | 11/20 (55 %) ; les images dépassent souvent 5000 px | Très bonne qualité, mais lent : ≈ 0,7 s par œuvre. Il faut un cache. |
| **Smithsonian Open Access** | CC0 (`usage.access`) | **oui** (api.data.gov, gratuite ; la `DEMO_KEY` est limitée à 10 appels) | `q` façon Solr : `unit_code`, `object_type`, `online_media_type` | **Oui** (`resources[].width/height`) | SAAM, peintures : **0/20** (plafond 3000 px). Cooper Hewitt : 8/12, mais ce sont des objets de design. | Faible pour la peinture. À écarter. |
| **Europeana** | Mixte ; `reusability=open` donne ici 20/20 « Public Domain Mark » | **oui** (gratuite ; `api2demo` fonctionne) | `query`, `qf=TYPE:IMAGE`, `IMAGE_SIZE:extra_large` (> 4 Mpx, pas 4K), `IMAGE_ASPECTRATIO:landscape`, `what:` | Non dans la recherche | 7/8 parmi les images accessibles, mais **12/20 inaccessibles** : hôtes `http://` ou hors service, alors qu'Art Frames n'accepte que le HTTPS | Agrégateur hétérogène, avec un seul fournisseur dominant dans l'échantillon. Plus tard. |
| **Wikimedia Commons** | **Mixte** : sur 30 résultats « Monet ≥ 4K », 19 PD/CC0 et 11 CC BY ou BY-SA | non (User-Agent identifiable exigé) | Recherche CirrusSearch avec **filtre de taille côté serveur** (`filew:>3839 fileh:>2159`), `incategory:`, `haswbstatement:` | **Oui** (`imageinfo` : taille, URL, licence, auteur) | 26/30 avec le filtre ; 15/30 sans | Très large, mais les photos de salles sont inégales (cadres, reflets). À restreindre au PD/CC0. |
| **Paris Musées** | CC0 annoncé | **oui** (jeton gratuit, compte sur apicollections.parismusees.paris.fr) | GraphQL | non mesuré | **non mesuré** : 403 sans jeton | À évaluer si l'opérateur crée un compte. |

## 2. Unsplash

| Sujet | Ce que disent les pages d'Unsplash (lues le 5/12/2026) |
|---|---|
| Clé | Créer une « application » sur unsplash.com/oauth/applications, puis envoyer l'en-tête `Authorization: Client-ID <Access Key>`. Sans clé, vérifié : 401. |
| Quotas | Mode démo : 50 requêtes JSON par heure. En production, après validation (captures d'écran, écrire à partnerships@unsplash.com) : 1 000 par heure. Les fichiers images ne sont pas comptés. |
| Licence | Gratuite, commerciale ou non, sans autorisation. Interdits : vendre des copies non modifiées, et « compiler des images pour reproduire un service similaire ou concurrent ». Un affichage privé sur une TV est couvert **par la licence**. |
| Attribution (règles de l'API) | « Photo by [photographe] on Unsplash », avec un lien vers le profil et vers Unsplash portant `?utm_source=<app>&utm_medium=referral`. |
| Hotlinking | **Obligatoire** : afficher les URL `photo.urls.*` renvoyées par l'API, « pour tous les usages ». Seule exception : une image remaniée qui n'est plus l'image source. |
| Téléchargement | Appeler `photo.links.download_location` (authentifié) quand l'utilisateur « choisit » l'image, par exemple comme fond d'écran. |
| Filtres | `/search/photos` : `query`, `orientation=landscape`, `color`, `order_by`, `content_filter`, `collections`, `per_page` ≤ 30. **Aucun filtre de taille**, mais `width`/`height` figurent dans chaque résultat. Recadrage par paramètres imgix (`w`, `h`, `fit`, `crop`, `q`), en gardant `ixid`. |
| Usage | Règle 3 : « You cannot replicate the core user experience of Unsplash (unofficial clients, **wallpaper applications**, etc.) ». Règle 4 : expériences « non-automated ». |

**Conclusion** : un import automatique quotidien par l'API heurte trois règles (wallpaper, non automatisé, hotlinking), et la validation en production serait vraisemblablement refusée. En revanche, la **licence** permet à l'opérateur de télécharger lui-même une photo sur unsplash.com et de l'ajouter avec l'envoi d'image existant. 4K non mesurée : pas de clé.

## 3. Recommandation : fournisseurs

| Rôle | Fournisseurs |
|---|---|
| **À brancher** | NGA (nouveau, prioritaire), Rijksmuseum (nouveau), Met (garder) |
| **À garder pour la recherche à la main, sans le filtre 4K** | Cleveland, tant que l'import des TIFF n'est pas décidé ; Chicago, dont les images s'arrêtent à 1686 px de large |
| **Deuxième vague** | Wikimedia Commons (PD/CC0 seulement), Europeana (HTTPS seulement) |
| **Écartés** | Smithsonian (≤ 3000 px pour la peinture), Unsplash par l'API |

## 4. Recommandation : recherche multi-fournisseurs

Chaque fournisseur devient un **adaptateur** au même contrat. Il reçoit `recherche(critères, curseur)` et renvoie des candidats normalisés : source, identifiant, titre, artiste, année, licence, vignette, et **largeur/hauteur quand elles sont connues**. Il renvoie aussi le curseur suivant. Les critères qu'un fournisseur ne sait pas filtrer sont appliqués après coup ; la galerie l'indique (« filtré après coup »).

- **Envoi en parallèle** : un fil par fournisseur, avec un délai de 6 s chacun. La page affiche ce qui est arrivé. Une puce par fournisseur indique « ok », « lent, résultats partiels » ou « indisponible » (la gestion actuelle du 403 se généralise). Une panne n'empêche jamais les autres résultats de s'afficher.
- **Pagination** : un curseur composite, qui garde la position dans chaque fournisseur (`offset` Met, `skip` Cleveland, `page` Chicago, lien `next` Rijksmuseum, position dans l'index NGA). « Charger plus » avance chaque fournisseur encore actif. Les résultats sont entrelacés, chacun leur tour.
- **Taille avant import** : elle vient directement des API de Cleveland, Chicago, NGA, Rijksmuseum (info.json) et Commons. Pour le Met, il faut une lecture partielle (256 Ko) du JPEG, faite seulement quand le filtre 4K est actif et mise en cache.
- **Dédoublonnage** : à l'intérieur d'une source, par `(source, source_id)`, comme la contrainte `UNIQUE` actuelle. Entre sources, par une clé « artiste + titre + année » normalisée, en préférant le musée à Commons (Commons recopie souvent NGA ou le Met).
- **Cache** : 1 heure par (fournisseur, critères, curseur). Il protège Rijksmuseum (lent) et les quotas.
- **Import en masse** : on coche, puis « Importer (N) ». Une tâche de fond importe les œuvres une par une et affiche sa progression. Un échec n'arrête pas les autres. Chaque œuvre est revalidée côté serveur, comme aujourd'hui.

## 5. Ce qui change dans Art Frames

*Décisions de l'opérateur intégrées : deux profils, une seule mécanique ; préparation à l'avance ; purge à 30 jours.*

- **Deux profils, une table.** La table `artwork` gagne une colonne `kind` (`selection` | `discovery`), l'identifiant de la recherche d'origine et `shown_at`.
  - « Ma sélection » : œuvres choisies une à une ou en masse, permanentes.
  - « Découvertes » : œuvres importées par une recherche enregistrée.
  - « **Garder** » fait passer la découverte dans « Ma sélection ».
  - « **Ne plus montrer** » efface l'œuvre et ajoute `(source, source_id)` à une liste noire, que chaque recherche consulte.
- **Où vit une recherche enregistrée** : dans `catalog.sqlite3`, nouvelle table `searches` (nom, fournisseurs, critères en JSON, curseurs). Elle change à chaque import, ce qui ne convient pas au fichier de réglages.
- **Comment « Daily artwork » choisit.** Ses sources cochées (« Ma sélection » et/ou des recherches) remplacent `art.sources`, qui désigne aujourd'hui les « Museums for Find art ». Elles vont dans `config.Art`, sous un nouveau nom pour éviter la confusion.
  - **Quelques heures avant `change_at`**, une tâche choisit la source du jour à tour de rôle parmi les sources cochées.
  - Si c'est une recherche, elle prend le premier candidat non vu, non blacklisté et conforme aux critères. Elle le télécharge, le cadre (rendu `display` déjà fait) et le marque « prêt pour le jour J ». C'est **au plus une nouvelle œuvre par changement** (et par écran, `display_art_days`).
  - Au changement, `choose()` prend l'œuvre prête. Si la préparation a échoué, une œuvre de « Ma sélection » s'affiche.
  - Une découverte n'est montrée qu'une fois.
- **Purge** : 30 jours après son affichage, une découverte non gardée est effacée du serveur. Cela couvre la ligne et ses 4 variantes (`original`, `display`, `thumb`, `plain`), ainsi que ses lignes `art_days`/`display_art_days`. `Library` n'a aujourd'hui **aucune** méthode de suppression : il faut l'écrire.
- **Côté Frame** : `Controller._remove_old` et `TV._delete_old` retirent déjà les anciens envois d'Art Frames (`owned_images:`). Il faut un test qui le garantit pour les découvertes : après le jour d'une découverte, puis un jour de « Ma sélection », l'envoi de la découverte est supprimé de la TV. Et une découverte purgée n'est jamais renvoyée.
- **Où saisir les clés d'API** : dans la page des réglages du foyer, à la place du volet « Museums for Find art », sous forme de champs `SecretStr` comme la clé du capteur (jamais réaffichés). **La première version n'en a pas besoin** : la carte n'est à créer que si un fournisseur à clé est retenu.

## 6. Découpage en cartes

| # | Carte | Fichiers | Dépend de |
|---|---|---|---|
| 1 | Contrat d'adaptateur commun ; les 3 musées actuels déclarent largeur, hauteur et critères | `art_frames/sources.py` → paquet `art_frames/providers/` (`__init__`, `met`, `cleveland`, `artic`), `tests/test_sources*.py` | — |
| 2 | Fournisseur NGA : index local depuis le jeu de données CSV | `art_frames/providers/nga.py`, tests | 1 |
| 3 | Fournisseur Rijksmuseum (Linked Art + IIIF, cache) | `art_frames/providers/rijks.py`, tests | 1 |
| 4 | Recherche multi-fournisseurs : parallèle, délais, curseur composite, dédoublonnage | `art_frames/search.py` (nouveau), tests | 1 |
| 5 | « Ma sélection » / « Découvertes » : Garder, Ne plus montrer, purge à 30 jours | `art_frames/library.py`, `art_frames/web.py` (`/gallery`), `templates/gallery.html`, `tests/test_library.py` | — |
| 6 | Galerie de résultats multi-sources, modes d'affichage, critères, import en masse | `art_frames/web.py` (`/discover`, `/import`), `templates/discover.html`, `static/app.js`, `art_frames/jobs.py` | 4 |
| 7 | Recherches enregistrées | `art_frames/library.py` (table `searches`), `art_frames/web.py`, `templates/discover.html` | 6 |
| 8 | « Daily artwork » : sources cochées, préparation à l'avance, repli sur « Ma sélection » | `art_frames/config.py` (`Art`), `art_frames/artwork.py`, `art_frames/site.py`, `art_frames/displays.py`, `art_frames/library.py` (`choose`), `art_frames/controller.py`, `templates/household.html`, `art_frames/web.py` | 5, 7 |
| 9 | Test : les découvertes sont supprimées de la Frame et jamais renvoyées après la purge | `tests/test_controller.py` (ou `tests/test_discoveries.py`) | 8 |

**En parallèle** : d'abord 1 et 5 ; puis 2, 3 et 4 ensemble ; ensuite 6 puis 7, en chaîne parce qu'elles touchent toutes deux `web.py` et `discover.html` ; enfin 8, puis 9.

## Questions pour l'opérateur

1. **Seuil 4K** : 3840×2160 strict ? Au Met, 6 images sur 24 font entre 3805 et 3811 px de large et seraient exclues. Faut-il une tolérance (par exemple « couvre l'écran avec au plus 5 % d'agrandissement ») ?
2. **Cleveland en 4K** : accepter de télécharger des TIFF (médiane 73 Mo, jusqu'à 496 Mo) pour les réduire, ou se contenter du JPEG à 3400 px, hors filtre 4K ?
3. **Licences avec attribution** (Commons CC BY / BY-SA) : les accepter en affichant l'auteur dans la galerie, ou se limiter au domaine public / CC0 ?
4. **Unsplash** : abandonner l'API et garder l'ajout à la main depuis unsplash.com, ou demander quand même l'accès en production ? Il faudrait alors respecter le hotlinking, ce qui est incompatible avec l'envoi d'une image cadrée à la TV.
5. **Rythme entre sources** : si « Ma sélection » et deux recherches sont cochées, la règle du « chacune son tour » (1 jour sur 3 pour la sélection) convient-elle, ou faut-il une découverte chaque jour avec la sélection en repli seulement ?
6. **Paris Musées / Europeana / Smithsonian** : créer les comptes (clés gratuites) pour une évaluation plus poussée, ou s'en tenir aux sources sans clé ?

## Peintres listés sur Wikimedia Commons

*Ajouté le 13 décembre 2026, d'après la [recommandation 1 de l'étude](etude-contemporain.md).*

Wikimedia Commons n'offre que des œuvres CC0 ou du domaine public, déclarées comme reproductions fidèles. La liste [`art_frames/providers/commons_artists.json`](../art_frames/providers/commons_artists.json) fait une exception pour les artistes dont les œuvres sont libérées par eux-mêmes ou avec leur autorisation. Elle en compte neuf : **Fons Heijnsbroek** (peinture abstraite), **David Revoy** (illustration, [ci-dessous](#david-revoy)) et sept [peintres à autorisation vérifiée](#peintres-à-autorisation-vérifiée).

| Champ | Rôle |
|---|---|
| `name` | Nom affiché comme auteur et dans le crédit |
| `account`, `category` | Le fichier doit venir de ce compte **et** être dans une catégorie qui finit par ce nom (la recherche lit aussi les sous-catégories) |
| `authors` | Valeurs admises du champ « auteur » du fichier, mot pour mot |
| `licences` | Parmi `cc0`, `cc-by-*` et `cc-by-sa-*` (2.0, 3.0, 4.0). Seules celles écrites ici sont admises pour l'artiste |
| `subject` | Sujet donné à chaque œuvre : sans sujet, le filtre de contenu masquerait un tableau abstrait |
| `excluded_pages`, `shared_work_words` | Œuvres faites avec un autre artiste (14 à ce jour, par identifiant), et mots qui en signalent de nouvelles |

Ce tableau décrit un artiste suivi par son compte, comme Fons Heijnsbroek. Pour ces fichiers, la catégorie « reproduction », « Own work », « self-published » et la mention de l'appareil photo ne sont pas exigés ou refusés comme ailleurs. Le reste vaut : paysage d'au moins 3840 × 2160, aucun doute sur la licence, aucun défaut signalé (cadre, dessin, noir et blanc…), pas de copie de musée. Les mots-clés du titre et des catégories passent toujours par le filtre de contenu.

- **Crédit** : `CC0 · Wikimedia Commons`, ou `Fons Heijnsbroek · CC BY 2.0 · Wikimedia Commons`.
- **Recherche** : une requête de plus par peintre listé, pour les recherches de peintures (ou sans type) hors portrait.
- **Débit** : les appels restent espacés d'au moins une seconde, et le téléchargement d'un de ces tableaux attend aussi son tour.
- **Explorer** : son catalogue local ne liste pas encore ces tableaux.

### Peintres à autorisation vérifiée

*Ajoutés le 13 décembre 2026.* Décision de l'opérateur : l'usage est strictement domestique, CC BY-SA et CC BY sont acceptés pour ces peintres, avec l'auteur et la licence affichés. Les autres sources et les autres fichiers de Commons ne changent pas.

| Peintre | Licences | Tableaux choisis |
|---|---|---|
| Alexey Akindinov | CC BY-SA 4.0 | 14 |
| Heini Waser | CC BY-SA 3.0 | 21 |
| Pavel Otdelnov | CC BY-SA 4.0 | 18 |
| Andrey Mironov | CC BY-SA 4.0 | 22 |
| Pablo Rey | CC BY-SA 4.0 | 5 |
| Rajasekharan Parameswaran | CC BY-SA 3.0, CC BY-SA 4.0 | 41 |
| Giovanni Guida | CC BY 3.0 | 8 |
- **Autorisation** : chaque fichier doit porter la catégorie « Items with VRTS permission confirmed » : Wikimedia a reçu et vérifié l'autorisation du titulaire des droits (ticket VRT), que le fichier ait été publié par le peintre ou par un tiers. Sans elle, il est écarté, même publié par le peintre.
- **Choix** (`pages`) : chaque tableau a été regardé sur vignette, puis ajouté par son identifiant. Sont laissés de côté les photos, les dessins, les vues d'exposition, les nus et tout ce qui est douteux. Un nouveau fichier n'entre donc pas tout seul.
- **Contrôles** à chaque lecture : autorisation, licence de la liste, auteur mot pour mot, paysage d'au moins 3840 × 2160, aucun doute de licence ni défaut signalé. La mention GFDL, seconde licence fréquente des fichiers CC BY-SA, n'est pas un doute.
- **Crédit** : `Pavel Otdelnov · CC BY-SA 4.0 · Wikimedia Commons`, avec la licence du fichier.
- **Sujet** : `peinture`, pour le filtre de contenu.
- **Recherche** : comme pour David Revoy, sur les mots du titre, de l'auteur et des catégories (noms et catégories Commons, souvent en anglais), pour les recherches de peintures ou sans type, hors portrait.
- **Explorer** : son catalogue local ne les liste pas, et les playlists prêtes non plus.

### David Revoy

Ses copies sur Commons sont publiées par d'autres que lui et mêlent illustrations, croquis, commandes (Framasoft) et quelques fichiers en CC BY-SA. Elles sont donc **choisies une à une**, par identifiant (`pages`) : rien d'autre de lui n'entre. La liste compte 15 des 17 illustrations 4K de l'[étude](etude-contemporain.md) ; *Light-in-the-Darkness* (2024) et *Signing-session-in-Paris* (2025) ne sont pas sur Commons.

- **Contrôles** : chaque fichier choisi doit toujours être en CC BY 4.0, signé « David Revoy », en paysage d'au moins 3840 × 2160, et donner `source` (`https://www.peppercarrot.com/`) comme origine. Sinon il disparaît.
- **Crédit** : `David Revoy · CC BY 4.0 · Wikimedia Commons`.
- **Type** : *Illustration*. Une recherche « peintures » ne les montre pas.
- **Recherche** : la liste des fichiers choisis est lue par appels de 50, gardés une heure ; sont gardées les œuvres dont le titre, l'auteur ou les catégories contiennent chaque mot cherché, ou un mot qui commence ainsi (« Revoy », « pepper », « rabbit », « illustration »).
- **Ajouter une illustration** : la regarder, puis ajouter son identifiant à `pages`.
