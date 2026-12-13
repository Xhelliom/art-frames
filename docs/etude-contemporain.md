# Art contemporain en 4K sous licence libre : quelles sources ajouter

*Étude du 11 au 13 décembre 2026. Les chiffres viennent d'appels réels aux API et de la lecture des fichiers images, sauf mention contraire. Aucun code de production.*

## En bref

1. **Aucun musée ne propose, sous licence sûre, un fonds d'art d'après 1950 en 4K.** Leurs images libres sont celles d'artistes morts depuis plus de 70 ans. Les œuvres récentes y sont absentes, en petite taille, ou sous une licence que je n'ai pas pu confirmer.
2. **Ce qui marche : des artistes qui libèrent eux-mêmes leurs œuvres.** Deux passent toutes les règles :
   - **Fons Heijnsbroek**, peintre abstrait néerlandais né en 1951, sur Wikimedia Commons : **92 tableaux 4K en paysage**, presque tous en CC0 ;
   - **David Revoy**, illustrateur français, auteur de *Pepper&Carrot* : **17 illustrations 4K en paysage** sur son site, en CC BY 4.0.
3. **Recommandation** : ajouter d'abord Heijnsbroek, par le fournisseur Commons déjà en place, puis Revoy. C'est une petite collection (environ 110 images), pas un équivalent de Saatchi.
4. **En complément, à la main** : Jasmine Becket-Griffith, peintre américaine, donne 625 tableaux en CC0. Le téléchargement passe par un panier, donc pas d'import automatique.

## Règles appliquées

- **Licence** : domaine public, CC0 ou CC BY. **CC BY-SA est exclu** : la carte l'acceptait, la consigne suivante de l'opérateur a fixé « CC BY au plus ».
- **Taille** : au moins 3840 × 2160 dans le fichier d'origine, sans agrandissement.
- **Période** : œuvre faite après 1950.
- **Doute sur la licence, la taille ou le contenu : on écarte.** Une licence est sûre quand l'artiste la donne lui-même, ou quand l'œuvre est clairement dans le domaine public. Une étiquette posée par un tiers sur l'œuvre d'un artiste encore protégé ne suffit pas.

## Classement

| Rang | Source | Licence | API, clé | Œuvres d'après 1950 | En 4K | Verdict |
|---|---|---|---|---|---|---|
| 1 | **Wikimedia Commons, Fons Heijnsbroek** | CC0 (86), CC BY 2.0 (6) | MediaWiki, sans clé | toutes (1985–2020) | **92** en paysage, œuvres à deux exclues ; échantillon **20/20** | **À ajouter en premier** |
| 2 | **David Revoy, *Pepper&Carrot*** | CC BY 4.0 | pas d'API ; dossier public, ou Commons | toutes (depuis 2014) | **17 sur 58**, toutes mesurées | **À ajouter ensuite** |
| 3 | **Jasmine Becket-Griffith (Strangeling)** | CC0 | API JSON pour les fiches ; fichiers par panier | toutes (1999–2021) | 98 en paysage, taille **annoncée, non vérifiée** | À la main seulement |
| – | MOMus (Thessalonique), par Europeana | CC BY-SA 4.0 | Europeana, clé gratuite | 1 701 fiches | 200 sur 640 œuvres à plat | Écarté : licence |
| – | Commons, autres peintres | surtout CC BY-SA | MediaWiki, sans clé | variable | voir plus bas | Écarté : licence |
| – | École des beaux-arts d'Athènes, par Europeana | CC BY-SA 4.0 | Europeana, clé gratuite | 2 072 | 0/20 (1200 px) | Écarté : licence et taille |
| – | Musée d'art de Tartu, par Europeana | CC0 | Europeana, clé gratuite | 1 235 | 0/20 | Écarté : taille |
| – | GAM de Turin, par Europeana | CC BY 4.0 | Europeana, clé gratuite | 422 | 0/8 (1024 px au plus) | Écarté : taille |
| – | SMK (Copenhague) | domaine public, CC0 | API, sans clé | 14 trouvées par Europeana | 6 des 8 lues | Écarté pour cet usage |
| – | Galerie nationale de Finlande | CC0 | export complet, sans clé | 33 sur 36 552 fiches avec image | 1, une lettre | Écarté : presque rien |
| – | Smithsonian Open Access | CC0 | API, clé gratuite | moins de 49 peintures | 1 des 40 lues, d'époque incertaine | Écarté : taille et époque |
| – | Paris Musées | CC0 | GraphQL, jeton | protégées : basse définition | 3000 px annoncés | Écarté : taille |
| – | Unsplash, Pexels | licences maison | API, clé | non mesurable | non mesuré | Écarté : contenu |
| – | Art UK | au cas par cas | aucune API publique trouvée | nombreuses | basse définition | Écarté |
| – | Artvee | « domaine public » | aucune API trouvée | quelques-unes | non mesuré | Écarté |
| – | Openverse | celle de chaque site | API, sans clé à petit débit | mélangées | 14/20 annoncées | Écarté : licence |

## Sources retenues

### 1. Fons Heijnsbroek, sur Wikimedia Commons

- **Licence** : sa page d'utilisateur annonce « free download images **CC0** in high resolution » ([User:FotoDutch](https://commons.wikimedia.org/wiki/User:FotoDutch)). Chaque fichier porte aussi sa propre licence.
- **Pourquoi elle est sûre** : cette page porte le bandeau « Verified account », au nom réel de Fons Heijnsbroek, avec un ticket d'autorisation Wikimedia (n° 2022110110009918). C'est donc le peintre qui publie ses propres tableaux.
- **API** : `https://commons.wikimedia.org/w/api.php`, sans clé. Elle donne taille, licence, auteur et date. Le fournisseur existe déjà dans Art Frames.
- **Décompte** : 148 images d'au moins 3840 × 2160 dans la catégorie [Paintings by Fons Heijnsbroek](https://commons.wikimedia.org/wiki/Category:Paintings_by_Fons_Heijnsbroek) ; 143 publiées par son compte en CC0 ou CC BY ; 106 en paysage ; **92** après retrait de 14 œuvres faites, ou peut-être faites, avec un autre artiste, dont l'accord n'est pas prouvé.
- **Qualité** : sur les 20 images regardées, 9 remplissent le cadre et conviennent bien à la télé. Les 11 autres sont des gouaches ou aquarelles sur papier blanc : beaucoup de blanc à l'écran. L'opérateur voudra peut-être commencer par les toiles.

Échantillon de 20, tiré au hasard parmi les 92 (taille lue dans le fichier d'origine) : **20/20 en 4K**, et la taille annoncée par l'API est exacte 20 fois sur 20.

| # | Œuvre | Année | Taille | Licence |
|---|---|---|---|---|
| 1 | [A large symbolic painting on canvas with spiritual and religio…](<https://commons.wikimedia.org/wiki/File:A_large_symbolic_painting_on_canvas_with_spiritual_and_religious_asscociation,_painted_in_1988_by_Dutch_artist,_Fons_Heijnsbroek.tif>) | 1988 | 4663 × 3543 | CC0 |
| 2 | ['After Monet 2.' - abstract watercolor painting, a mixture of…](<https://commons.wikimedia.org/wiki/File:%27After_Monet_2.%27_-_abstract_watercolor_painting,_a_mixture_of_red,_yellow_and_blue_colors_-_contemporary_abstract_art_by_Dutch_artist_Fons_Heijnsbroek_in_2008_-_abstract_gouache_art_on_paper._Free_image_in_high_resolutions_TIFF.tif>) | 2008 | 4458 × 3543 | CC0 |
| 3 | ['Afterflow' - abstract watercolor painting in a mixture of red…](<https://commons.wikimedia.org/wiki/File:%27Afterflow%27_-_abstract_watercolor_painting_in_a_mixture_of_red_colors_-_contemporary_abstract_expressionism_by_Fons_Heijnsbroek,_2008_-_free_art_image_in_high_resolution,_TIFF.tif>) | 2008 | 4252 × 3411 | CC0 |
| 4 | [Black-white painting on paper of the old ship-yard Kromhout in…](<https://commons.wikimedia.org/wiki/File:Black-white_painting_on_paper_of_the_old_ship-yard_Kromhout_in_Amsterdam_with_boats_in_the_water_-_made_in_1985_by_Dutch_artist_Fons_Heijnsbroek.tif>) | 1985 | 5669 × 4252 | CC0 |
| 5 | [Abstract colorful painting 'Twisting' - watercolor art on pape…](<https://commons.wikimedia.org/wiki/File:Abstract_colorful_painting_%27Twisting%27_-_watercolor_art_on_paper,_by_Dutch_artist_Fons_Heijnsbroek;_free_art_image_in_high_resolution_CCO.tif>) | 2011 | 8844 × 7072 | CC0 |
| 6 | [Abstract painting, 1989; 'Abstract landscape with dark diagona…](<https://commons.wikimedia.org/wiki/File:Abstract_painting,_1989;_%27Abstract_landscape_with_dark_diagonal%27_-_colorful_painting_on_canvas_by_Dutch_artist_Fons_Heijnsbroek_-_photo_in_high_resolution,_free_download_CC0.jpg>) | 1989 | 4724 × 3543 | CC BY 2.0 |
| 7 | [Abstract colorful painting in mixed colors 'Horizing Curl' - w…](<https://commons.wikimedia.org/wiki/File:Abstract_colorful_painting_in_mixed_colors_%27Horizing_Curl%27_-_watercolor_art_on_paper,_by_Dutch_artist_Fons_Heijnsbroek;_free_art_image_in_high_resolution_CCO.tif>) | 2011 | 4999 × 4488 | CC0 |
| 8 | [Landscape for 2012.jpg…](<https://commons.wikimedia.org/wiki/File:Landscape_for_2012.jpg>) | 2011 | 7069 × 5315 | CC0 |
| 9 | ['Written house (Schiller)' - gouache painting on paper - abstr…](<https://commons.wikimedia.org/wiki/File:%27Written_house_(Schiller)%27_-_gouache_painting_on_paper_-_abstract_art,_made_in_2007_by_Dutch_painter_Fons_Heijnsbroek.tif>) | 2007 | 4376 × 3543 | CC0 |
| 10 | ['Music painting' contemporary abstract art - colorful watercol…](<https://commons.wikimedia.org/wiki/File:%27Music_painting%27_contemporary_abstract_art_-_colorful_watercolor_sketch_on_paper_and_gouache_in_red_and_blue_colors,_by_Dutch_artist_Fons_Heijnsbroek;_free_download_abstract_expressionism_art_image_CC0,_high_resolution_TIFF.tif>) | 2020 | 4216 × 3414 | CC0 |
| 11 | [Oil painting of Burgundian hilly landscape in Summer, I painte…](<https://commons.wikimedia.org/wiki/File:Oil_painting_of_Burgundian_hilly_landscape_in_Summer,_I_painted_in_plein_air_in_1994_around_the_village_Torcy.tif>) | 1994 | 4409 × 3780 | CC0 |
| 12 | [Abstract modern painting art - watercolor on paper in red, blu…](<https://commons.wikimedia.org/wiki/File:Abstract_modern_painting_art_-_watercolor_on_paper_in_red,_blue_and_yellow_colors_with_title_%27Flavours%27_-_painted_in_2003_by_Dutch_artist_Fons_Heijnsbroek_-_free_download_art_image_in_high_resolution.tif>) | 2003 | 5896 × 4715 | CC0 |
| 13 | ['Grandiose landscape with Window', large abstract painting, ma…](<https://commons.wikimedia.org/wiki/File:%27Grandiose_landscape_with_Window%27,_large_abstract_painting,_made_in_acryl_paint_on_canvas_by_Dutch_artist_Fons_Heijnsbroek_in_1990;_free_image_in_art,_CC0.jpg>) | 1990 | 6071 × 4724 | CC0 |
| 14 | ['Color Signs 7.' - abstract gouache painting on paper with bru…](<https://commons.wikimedia.org/wiki/File:%27Color_Signs_7.%27_-_abstract_gouache_painting_on_paper_with_brushstrokes_and_paint_texture,_created_by_Dutch_artist_Fons_Heijnsbroek_in_2004.png>) | 2004 | 5213 × 3883 | CC0 |
| 15 | [Abstract painting with transparent look-through interior, titl…](<https://commons.wikimedia.org/wiki/File:Abstract_painting_with_transparent_look-through_interior,_titled_%27Gushing_Blue%27._This_watercolor_art_is_created_in_2008_by_Fons_Heijnsbroek_-_free_download_art_image_CC0,_high_resolutions_TIFF.tif>) | 2008 | 5333 × 4391 | CC0 |
| 16 | [Abstract gouache painting 'Gratitude for life' - watercolor ar…](<https://commons.wikimedia.org/wiki/File:Abstract_gouache_painting_%27Gratitude_for_life%27_-_watercolor_art_in_lines_on_paper,_made_in_2012_by_Dutch_painter_artist_Fons_Heijnsbroek.tif>) | 2012 | 4444 × 3651 | CC0 |
| 17 | [Abstract snow landscape painting in the Dutch dunes by Fons He…](<https://commons.wikimedia.org/wiki/File:Abstract_snow_landscape_painting_in_the_Dutch_dunes_by_Fons_Heijnsbroek,_painted_in_1989.jpg>) | 1990 | 4724 × 3661 | CC0 |
| 18 | [Abstract modern painting art on canvas with oil paint - title,…](<https://commons.wikimedia.org/wiki/File:Abstract_modern_painting_art_on_canvas_with_oil_paint_-_title,_%27no._5.080%27_-_painted_on_canvas_in_1998_by_artist_Fons_Heijnsbroek_-_free_download_art_image_in_high_resolution.jpg>) | 1999 | 4938 × 4252 | CC0 |
| 19 | ['Snow dunes' - abstract winter landscape painting on canvas, p…](<https://commons.wikimedia.org/wiki/File:%27Snow_dunes%27_-_abstract_winter_landscape_painting_on_canvas,_painted_in_1990_by_Fons_Heijnsbroek_-_art_in_free_image,_high_resolution.jpg>) | 1990 | 6882 × 5863 | CC0 |
| 20 | ['In the old barn' - a small watercolor sketch on paper which I…](<https://commons.wikimedia.org/wiki/File:%27In_the_old_barn%27_-_a_small_watercolor_sketch_on_paper_which_I_painted_in_2009_in_The_Netherlands,_during_a_stay_in_the_countryside_-_Dutch_artist_Fons_Heijnsbroek.tif>) | 2009 | 4197 × 3189 | CC0 |

Les œuvres sont proches du 4:3 : en plein écran 16:9, le haut et le bas sont coupés.

### 2. David Revoy, *Pepper&Carrot*

- **Licence** : « Pepper&Carrot webcomics, translations and artworks are licensed under a Creative Commons Attribution 4.0 International license unless otherwise noted (eg. fan-arts) » ([page À propos](https://www.peppercarrot.com/en/about/index.html)). Il faut citer l'auteur. Les dessins de fans et la série *MiniFantasyTheater* (CC BY-SA) sont à laisser de côté.
- **Accès** : pas d'API. Les fichiers sont dans un [dossier public](https://www.peppercarrot.com/0_sources/0ther/artworks/hi-res/). Commons en a une copie avec une API : 103 images 4K en paysage, en CC BY 4.0, dont la source indiquée est le site de l'artiste. On y trouve aussi des croquis et des illustrations de commande (Framasoft) : à trier.
- **Contenu** : illustration numérique, fantastique et colorée. C'est de l'illustration, pas l'équivalent des toiles de Saatchi.

Les 58 fichiers du dossier ont été mesurés, donc plus que l'échantillon demandé : **17 en 4K**, tous en paysage.

| Illustration | Taille |
|---|---|
| [2015-01-20 first cover-](https://www.peppercarrot.com/0_sources/0ther/artworks/hi-res/2015-01-20_first_cover-_by-David-Revoy.jpg) | 6400 × 3600 |
| [2015-06-08 magic-system-of-hereva](https://www.peppercarrot.com/0_sources/0ther/artworks/hi-res/2015-06-08_magic-system-of-hereva_by-David-Revoy.jpg) | 5397 × 3036 |
| [2015-12-29 landscape-cover-for-the-website](https://www.peppercarrot.com/0_sources/0ther/artworks/hi-res/2015-12-29_landscape-cover-for-the-website_by-David-Revoy.jpg) | 4434 × 2768 |
| [2016-11-14 vertical-cover-book-two screen](https://www.peppercarrot.com/0_sources/0ther/artworks/hi-res/2016-11-14_vertical-cover-book-two_screen_by-David-Revoy.jpg) | 6048 × 3403 |
| [2017-10-11 run](https://www.peppercarrot.com/0_sources/0ther/artworks/hi-res/2017-10-11_run_by-David-Revoy.jpg) | 4112 × 3394 |
| [2018-03-28 The-rendezvous](https://www.peppercarrot.com/0_sources/0ther/artworks/hi-res/2018-03-28_The-rendezvous_by-David-Revoy.jpg) | 5610 × 3630 |
| [2019-02-27 Flight-of-Spring extended-version](https://www.peppercarrot.com/0_sources/0ther/artworks/hi-res/2019-02-27_Flight-of-Spring_extended-version_by-David-Revoy.jpg) | 7578 × 2922 |
| [2019-10-19 Shichimi](https://www.peppercarrot.com/0_sources/0ther/artworks/hi-res/2019-10-19_Shichimi_by-David-Revoy.jpg) | 4096 × 2160 |
| [2020-01-25 cover book-project](https://www.peppercarrot.com/0_sources/0ther/artworks/hi-res/2020-01-25_cover_book-project_by-David-Revoy.jpg) | 5872 × 3751 |
| [2020-09-06 Autumn-Run](https://www.peppercarrot.com/0_sources/0ther/artworks/hi-res/2020-09-06_Autumn-Run_by-David-Revoy.jpg) | 4036 × 2188 |
| [2021-08-28 The-Treasure](https://www.peppercarrot.com/0_sources/0ther/artworks/hi-res/2021-08-28_The-Treasure_by-David-Revoy.jpg) | 4062 × 2400 |
| [2022-02-21 The-market](https://www.peppercarrot.com/0_sources/0ther/artworks/hi-res/2022-02-21_The-market_by-David-Revoy.jpg) | 5689 × 3200 |
| [2023-11-22 Cozy](https://www.peppercarrot.com/0_sources/0ther/artworks/hi-res/2023-11-22_Cozy_by-David-Revoy.jpg) | 4166 × 2427 |
| [2024-02-07 Down-in-a-Rabbit-Hole](https://www.peppercarrot.com/0_sources/0ther/artworks/hi-res/2024-02-07_Down-in-a-Rabbit-Hole_by-David-Revoy.jpg) | 3840 × 2160 |
| [2024-05-05 Ten-Years-Anniversary](https://www.peppercarrot.com/0_sources/0ther/artworks/hi-res/2024-05-05_Ten-Years-Anniversary_by-David-Revoy.jpg) | 4200 × 2800 |
| [2024-11-11 Light-in-the-Darkness](https://www.peppercarrot.com/0_sources/0ther/artworks/hi-res/2024-11-11_Light-in-the-Darkness_by-David-Revoy.jpg) | 6400 × 2650 |
| [2025-02-28 Signing-session-in-Paris](https://www.peppercarrot.com/0_sources/0ther/artworks/hi-res/2025-02-28_Signing-session-in-Paris_by-David-Revoy.jpg) | 3840 × 2160 |

### 3. Jasmine Becket-Griffith (Strangeling) : à la main

- **Licence** : « has made 625 high resolution image files of her most beloved paintings available free of copyright restrictions through Creative Commons 0 licensing » ([liste des œuvres](https://downloads.strangeling.com/list-of-cc0-works)). Seules les œuvres de cette liste sont libres.
- **API** : [fiches en JSON](https://downloads.strangeling.com/edd-api/products/?number=3), sans clé. Elles annoncent la taille : 214 œuvres en 4K, dont 98 en paysage.
- **Le blocage** : sur 20 fiches tirées au hasard, l'image servie directement fait **600 px de large**. Le grand fichier demande un panier et une adresse e-mail, et les liens expirent en 72 heures, volontairement, pour limiter le trafic. Je n'ai pas passé de commande : la taille réelle n'est donc pas vérifiée.
- **Usage conseillé** : l'opérateur télécharge celles qui lui plaisent, puis les ajoute avec **Upload artwork**. Style : fantastique, fées et personnages aux grands yeux.
- **Exemples** : [Zeus And Europa](https://downloads.strangeling.com/downloads/zeus-and-europa), [Winged Seer](https://downloads.strangeling.com/downloads/winged-seer), [Water Elementals](https://downloads.strangeling.com/downloads/water-elementals).

## Sources écartées

### MOMus, musées d'art de Thessalonique (par Europeana)

C'est le fonds le plus proche de la demande : peinture grecque moderne et contemporaine, 200 œuvres 4K sur 640 œuvres à plat mesurées, dont 123 en paysage. Deux raisons de l'écarter :

- **Licence trop large** : CC BY-SA 4.0 sur les 6 116 fiches.
- **Licence incertaine** : la même étiquette couvre tout, y compris des artistes étrangers morts récemment, sans trace de leur accord. La page de l'œuvre chez MOMus n'affiche aucune licence. Europeana prévient : « Europeana cannot guarantee that this is always correct » ([conditions](https://www.europeana.eu/en/rights/terms-of-use)).

Échantillon de 20 : 4 en 4K. Exemples : [Obeisance](https://www.momus.gr/collections/0016833), [Greek landscape](https://www.momus.gr/collections/0009506), [Door in Mykonos](https://www.momus.gr/collections/0009927).

### Commons, autres peintres

Plusieurs peintres ont une autorisation vérifiée par Wikimedia et de belles images 4K, mais en **CC BY-SA**. Nombre d'images 4K en paysage avec autorisation vérifiée : Rajasekharan Parameswaran (46), Heini Waser (21), Pavel Otdelnov (16), Andrey Mironov (16), Alexey Akindinov (13), Pablo Rey (7). Soit **119 images de plus** si l'opérateur acceptait CC BY-SA.

Giovanni Guida a 8 images en CC BY 3.0 avec autorisation vérifiée. Leur taille vient de l'API et n'a pas été relue dans les fichiers : à mesurer avant de l'ajouter.

Exemples : [Waser, Winterwald](https://commons.wikimedia.org/wiki/File:Heini_Waser,_65_Winterwald.jpg), [Otdelnov, Shopping mall](https://commons.wikimedia.org/wiki/File:Shopping_mall.jpg), [Akindinov, Waterfall](https://commons.wikimedia.org/wiki/File:Alexey_Akindinov._Waterfall._2018.jpg).

Une recherche large sur Commons ne convient pas : elle ramène des fresques, des graffitis et des photos de tableaux publiées par d'autres que le peintre. Commons exige l'accord du peintre ([œuvres dérivées](https://commons.wikimedia.org/wiki/Commons:Derivative_works)) et demande de vérifier chaque image avant de la réutiliser ([réutilisation](https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia)).

### Europeana, autres fonds

API avec clé gratuite (`api2demo` pour essayer). La licence est donnée fiche par fiche par chaque musée, sans garantie d'Europeana (voir MOMus).

- **École des beaux-arts d'Athènes** (collection d'université) : CC BY-SA 4.0, 1200 px au plus, 0/20. Exemples : [117428](https://exhibition.asktdigital.gr/exhibits/117428/), [113275](https://exhibition.asktdigital.gr/exhibits/113275/), [117135](https://exhibition.asktdigital.gr/exhibits/117135/).
- **Musée d'art de Tartu** : CC0, 0/20 selon les tailles d'Europeana (le plus grand : 2582 × 2174). Exemples : [1640902](https://www.muis.ee/museaalView/1640902), [2098512](https://www.muis.ee/museaalView/2098512), [261276](https://www.muis.ee/museaalView/261276).
- **GAM de Turin** : CC BY 4.0, 1024 px au plus sur 8 fiches, et des serveurs sans HTTPS.
- **Musée national d'art de Roumanie** : CC BY-SA 4.0, donc exclu.

### SMK, Statens Museum for Kunst

- **Licence** : domaine public ou CC0, pour des œuvres d'artistes « who passed away more than 70 years ago » ([téléchargement libre](https://www.smk.dk/en/article/free-download-of-images/), lu par un moteur de recherche). Cette règle exclut presque tout l'art d'après 1950.
- **API** : `api.smk.dk`, sans clé, déjà branchée dans Art Frames. **Elle a coupé toutes mes connexions** pendant l'étude : les chiffres viennent d'Europeana.
- **Contemporain** : 14 œuvres, dont une série de 2005 marquée « domaine public » alors que la règle du musée l'exclut. Licence douteuse.
- **Exemples** : [kks2006-4](https://open.smk.dk/artwork/image/kks2006-4), [kks2006-5](https://open.smk.dk/artwork/image/kks2006-5), [kks2004-63](https://open.smk.dk/artwork/image/kks2004-63).

### Galerie nationale de Finlande

- **Licence** : « All images are under CC0 license » ([documentation de l'API](https://www.kansallisgalleria.fi/api/swagger)).
- **API** : export complet sans clé ; recherche avec clé gratuite.
- **Contemporain** : export lu en entier, 89 243 fiches. Sur 36 552 avec image, 33 sont datées d'après 1950, dont des retirages d'estampes japonaises anciennes. Une seule atteint la 4K : une lettre.
- **Exemples** : [471875](https://www.kansallisgalleria.fi/en/object/471875), [529202](https://www.kansallisgalleria.fi/en/object/529202), [473096](https://www.kansallisgalleria.fi/en/object/473096).

### Smithsonian Open Access

- **Licence** : CC0, pour les seules images jugées libres de droits ([FAQ](https://dashboard.si.edu/openaccess/faq), lue par un moteur de recherche : la page refuse les robots). La licence est aussi dans chaque fiche.
- **API** : `api.si.edu`, clé gratuite (`DEMO_KEY` pour essayer).
- **Contemporain** : 49 peintures portent une date d'après 1950, mais c'est souvent une autre date que celle de l'œuvre. Les peintures du musée d'art américain s'arrêtent à 3000 px.
- **Exemples** : [Robert F. Kennedy](https://npg.si.edu/object/npg_NPG.69.54), [Humorous Figures](https://americanart.si.edu/collections/search/artwork/?id=18280), [Landscape](https://americanart.si.edu/collections/search/artwork/?id=27788).

### Paris Musées

- **Licence** : CC0 pour les œuvres libres ; « those works that are still in copyright will be in low definition » ([annonce](https://parismusees.paris.fr/en/actualite/open-content-150000-works-from-the-museum-collections-of-the-city-of-paris-freely)).
- **API** : GraphQL, jeton gratuit avec compte. Non testée, faute de jeton.
- **Taille** : la même page annonce 3000 pixels, donc moins que la 4K.
- **Exemples** : [Peinture](https://www.parismuseescollections.paris.fr/fr/musee-d-art-moderne/oeuvres/peinture-5), [Portrait de l'artiste](https://www.parismuseescollections.paris.fr/fr/musee-d-art-moderne/oeuvres/portrait-de-l-artiste), [Figure](https://www.parismuseescollections.paris.fr/en/node/205075).

### Unsplash et Pexels

- **Licence** : [Unsplash](https://unsplash.com/license) et [Pexels](https://www.pexels.com/license/) ont leur propre licence, ni CC0 ni CC BY.
- **Contenu** : elle couvre la photo, pas le tableau photographié. Unsplash le dit : d'autres accords peuvent être nécessaires, dont le « copyright for what's depicted within the image » ([aide](https://help.unsplash.com/en/articles/2612329-releases-and-trademarks)).
- **API** : clé gratuite. Je n'en avais pas : part de contemporain et tailles non mesurées.
- **Exemples** : [1](https://unsplash.com/photos/M5Yp7iNcS74), [2](https://unsplash.com/photos/xJmL5rlztZs), [3](https://unsplash.com/photos/aMPfitH2tT0).

### Art UK

- **Licence** : affichée œuvre par œuvre. Environ 70 000 images sont réutilisables, en basse définition ; la haute définition se demande à chaque collection ([Creative Commons](https://www.artuk.org/about/creative-commons), lu par un moteur de recherche : le site refuse les robots).
- **API** : aucune API publique trouvée.
- **Exemples** : [No. 9/68](https://artuk.org/discover/artworks/no-968-200873), [Claim](https://artuk.org/discover/artworks/claim-21991), [Exit](https://artuk.org/discover/artworks/exit-63489).

### Artvee

- **Licence** : « All public domain files can be freely used for personal and commercial projects » ([À propos](https://artvee.com/about-us)). Artvee recopie d'autres sites et n'est pas à l'origine de la licence.
- **API** : aucune trouvée. L'essentiel du fonds est antérieur à 1950.
- **Exemples** : [abstraits](https://artvee.com/c/abstract/), [Wols](https://artvee.com/artist/wols-wolfgang-schulze/), [Maurice Perronnet](https://artvee.com/artist/maurice-perronnet/).

### Openverse

Moteur de recherche d'images sous licence libre ([API](https://api.openverse.org/v1/images/?q=abstract+painting&license=cc0,by)). Je l'écarte parce qu'il reprend la licence déclarée par chaque site : une recherche y montre un tableau de Roy Lichtenstein, encore protégé, étiqueté CC BY par un visiteur de musée ([exemple](https://www.flickr.com/photos/76562640@N00/5945992403)).

### Musées déjà branchés

- **National Gallery of Art** : une seule estampe datée d'après 1950 parmi ses images libres (3237 × 4000, d'après Daumier), et aucune peinture ni aucun dessin. S'y ajoutent 82 planches de l'*Index of American Design*, des relevés d'objets et non de l'art contemporain.
- **Cleveland** : aucune peinture, aucun dessin, aucune estampe en CC0 d'après 1950.
- **Chicago** : 14 objets, dont une seule peinture, et des images limitées à 1686 px.

## Recommandation

1. **Ajouter Fons Heijnsbroek par le fournisseur Commons.** C'est le meilleur rapport entre effort et résultat : pas de nouveau site, pas de clé, licence prouvée.
2. **Ajouter ensuite David Revoy**, si l'opérateur aime l'illustration. Passer par Commons, avec une liste choisie à partir des 17 images ci-dessus.
3. **Ne pas brancher d'autre source pour l'instant.** Les tableaux de Jasmine Becket-Griffith s'ajoutent à la main.

### Ce qu'il faudra changer dans Art Frames

Aujourd'hui, le fournisseur Commons **rejette les 92 tableaux** de Heijnsbroek (lu dans `art_frames/providers/commons.py`) :

- il exige la catégorie « Artworks digital representation of 2D work », qu'aucun des 92 ne porte ;
- il refuse la mention « self-published » et les images dont la source est « Own work », ce qui est utile pour les photos de visiteurs, mais pas quand l'auteur est le peintre ;
- il n'accepte que CC0 et domaine public : CC BY est à ajouter, avec le nom de l'auteur et la licence affichés.

La solution la plus sûre est une **liste blanche d'artistes** : pour chacun, le compte ou la catégorie Commons, le nom d'auteur attendu et les licences admises. Les autres fichiers gardent les règles actuelles.

Deux points à prévoir :

- **Filtre de contenu** : une œuvre sans sujet est masquée. Les tableaux abstraits ne disent pas ce qu'ils montrent ; la liste blanche doit leur donner un sujet, par exemple « abstrait ».
- **Débit** : Commons a répondu « 429, trop de requêtes » pendant les mesures. Il faut espacer les téléchargements.

## Questions pour l'opérateur

1. **Accepter CC BY-SA pour un affichage chez soi ?** Cela ajouterait 119 tableaux de six peintres, à l'autorisation vérifiée. C'est le moyen le plus simple d'élargir le choix.
2. **Écrire à MOMus ?** Si le musée confirme par écrit que sa licence couvre les œuvres, et si CC BY-SA est accepté, 123 œuvres 4K en paysage deviennent utilisables.

## Limites de l'étude

- Les décomptes sur Commons portent sur les fichiers d'au moins 3840 × 2160 trouvés par sa recherche. D'autres artistes ont pu m'échapper.
- Pages que je n'ai pas pu ouvrir et que je cite d'après un moteur de recherche : SMK, Smithsonian, Art UK.
- Non mesurés : Paris Musées, Unsplash, Pexels, Art UK et Artvee, tous écartés pour une autre raison que la seule taille, sauf Paris Musées, dont la taille maximale est annoncée par le musée.
