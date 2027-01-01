# Collections : entre les musées et les playlists

*Proposition du 12 décembre 2026, à valider avant de coder. Lecture du code sur `homelab` (a144de3), de la branche du lot F, pas encore fusionnée, et de la carte « API : importer une image dans Vos œuvres ». Aucun code de l'application n'est modifié. Le suivi d'une collection par une playlist a été essayé sur le vrai tirage (`Library.choose`), avec un script jetable ; rien n'a été essayé sur une télé.*

## En bref

1. **Trois mots, trois questions.** Musée : où je cherche. Collection : où je range. Playlist : ce qui tourne. Une collection ne joue jamais elle-même : une playlist la joue.
2. **Une œuvre peut être dans plusieurs collections, ou dans aucune.** Ranger ne copie rien et ne déplace rien.
3. **Les œuvres existantes ne bougent pas.** Elles restent dans « Ma sélection », sans collection, et tournent comme avant.
4. **Une playlist suit une collection par un lien, pas par une copie.** Une image déposée dans « Ma galerie » fait partie de la playlist aussitôt, et peut passer dès le changement suivant.
5. **« Collection » désigne désormais les vôtres.** L'onglet « Collections » d'Explorer devient « Thèmes », et les musées ont des « œuvres ».
6. **Huit petites cartes**, dont une existe déjà (l'API), et une neuvième pour un manque trouvé en route. Les six premières suffisent pour que « Ma galerie » tourne sur la télé.

Quatre décisions attendent l'opérateur (§ 7). Chacune a une réponse par défaut.

## 1. Les trois notions

| | Musée | Collection | Playlist |
|---|---|---|---|
| Question | Où je cherche ? | Où je range ? | Qu'est-ce qui tourne ? |
| Contient | Des œuvres qu'on n'a pas encore | Des œuvres de « Vos œuvres » | Des ingrédients : collections, œuvres choisies, mots-clés |
| Qui la remplit | Le musée | Vous, ou une application par l'API | Vous, puis elle suit ses ingrédients |
| Interrupteur « Tourne » | Non | **Non** | Oui |
| Dates | Non | Non | Oui (option) |
| Exemple | Rijksmuseum | Ma galerie, alimentée par frame-art-catalog | Salon = Ma galerie + 2 œuvres + « marine » |

**« Ma sélection » reste ce qu'elle est** : toutes les œuvres gardées, rangées ou non. Ce n'est pas une collection. Une collection en est une partie.

**Les Découvertes ne se rangent pas.** Art Frames les efface 30 jours après leur passage. Ranger une découverte la garde donc : elle passe dans « Ma sélection », comme avec le bouton « Garder ».

## 2. Une œuvre dans plusieurs collections ?

**Oui : zéro, une ou plusieurs.**

| | Une seule (un dossier) | Plusieurs (recommandé) |
|---|---|---|
| « Cette marine de Ma galerie va aussi dans Bord de mer » | Impossible sans la sortir de Ma galerie | Oui |
| Une application renvoie une œuvre rangée ailleurs à la main | Il faut choisir qui gagne | Les deux rangements coexistent |
| Dupliquer l'œuvre pour contourner | Interdit par la bibliothèque : une seule ligne par source et identifiant | Inutile |
| Risque | — | Croire que « retirer de la collection » supprime l'œuvre |

Le risque se règle par les mots : **« Retirer de Ma galerie »** laisse l'œuvre dans « Vos œuvres ». Supprimer une collection ne supprime aucune œuvre.

Le cadrage, le passe-partout et « Tourne sur la télé » restent attachés à l'œuvre. Ils sont donc les mêmes dans toutes ses collections.

### Ce que deviennent les œuvres existantes

| Aujourd'hui | Après |
|---|---|
| Œuvre de « Ma sélection » | Inchangée, sans collection. Un filtre « Sans collection » la retrouve. |
| Découverte | Inchangée. |
| Playlist et ses œuvres | Inchangées : elles comptent comme « choisies à la main ». |
| Recherches et mots-clés | Inchangés. |
| Ce qui tourne, dates, exception par télé | Inchangés. |

Aucune collection n'est créée d'office et rien n'est deviné d'après le musée : le musée est déjà écrit sur chaque œuvre. On range d'anciennes œuvres en les cochant, comme pour une playlist.

Une image de frame-art-catalog déjà ajoutée à la main ne porte pas l'identifiant qu'enverra l'API. Si l'API la renvoie, elle apparaîtra en double.

## 3. Comment une playlist suit une collection

### Le principe

La playlist retient « je suis Ma galerie », pas la liste des œuvres. La liste se calcule à chaque tirage :

```
œuvres de la playlist  =  œuvres choisies à la main
                        +  œuvres de chaque collection suivie
                        +  œuvres apportées par ses mots-clés
                        (une œuvre présente deux fois compte une fois)
```

Copier les œuvres à leur arrivée paraît plus simple, mais il faudrait copier à chaque porte d'entrée (API, import en masse, Explorer, page Vos œuvres), puis défaire au retrait, sans savoir si l'œuvre avait aussi été ajoutée à la main.

### Un exemple suivi

« Salon » suit « Ma galerie », qui contient A, B et C. Une œuvre par jour.

| Moment | Ce qui se passe | Salon | À la télé |
|---|---|---|---|
| Lundi à mercredi | B, A puis C passent | 3 œuvres | C |
| Mercredi 14 h | frame-art-catalog envoie D dans « Ma galerie » | **4 œuvres**, aussitôt | C : on ne coupe pas ce qui est affiché |
| Jeudi, changement | A, B et C sont déjà passées ; D est la seule qui reste | 4 œuvres | **D** |
| Vendredi | Un nouveau tour commence | 4 œuvres | A, B ou C |

Cet enchaînement a été obtenu avec le vrai tirage. **D passe jeudi parce que le tour était fini.** Avec 30 œuvres dont 10 restent à passer, D se mêle à ces 10 : elle passe au plus tard au onzième tour de la playlist. Voir la question 3.

### Les autres cas

| Cas | Résultat |
|---|---|
| La playlist passe seule (dates) ou a été lancée à la main, et n'avait encore rien à montrer | « Ma sélection » dépannait ; **D la remplace tout de suite**, sans attendre le changement. Essayé. |
| La même situation, en tirage ordinaire | D attend le changement suivant. Essayé. |
| L'œuvre quitte la collection | Elle quitte la playlist, sauf si elle y est aussi à la main ou par une autre collection. |
| « Tourne sur la télé » éteint sur l'œuvre | Elle reste rangée et ne passe nulle part. |
| La collection est vide | La playlist joue ses autres ingrédients, sinon « Ma sélection ». |
| La collection est supprimée | Le lien disparaît, les œuvres restent. La confirmation nomme les playlists touchées. |
| La collection est renommée | Rien ne change pour la playlist. |
| On veut écarter une seule œuvre d'une seule playlist | Pas possible au début : la retirer de la collection, ou composer la playlist à la main. |

### Composer librement une playlist

| Ingrédient | Aujourd'hui | Proposition |
|---|---|---|
| Œuvres choisies, ajouts manuels | Oui | Inchangé. C'est la même chose : des œuvres posées une à une. |
| Mots-clés | Oui, 8 au plus | Inchangé. |
| Recherche enregistrée, limitée à un musée | Oui, avec un mot | Inchangé. |
| **Collection** | Non | Cartes 5 et 6. |
| **Musée entier**, sans mot | Non : plusieurs musées ne répondent rien à une recherche sans mot | Carte 8, en piochant dans le catalogue local d'Explorer. Limité à ses quatre musées : NGA, Met, Rijksmuseum, Wikimedia Commons. |

L'alternance ne change pas : un tour pour les œuvres que la playlist possède (à la main et par collection, mélangées), puis un tour par mot-clé.

### Raccourci

Sur une collection, **« En faire une playlist »** crée une playlist du même nom, qui la suit, allumée. C'est le chemin le plus court pour « Ma galerie ».

## 4. Le conflit de vocabulaire

« Collection » a aujourd'hui trois sens :

| Où | Sens |
|---|---|
| Glossaire de `translating.md` | « « Collection » is only a museum's » |
| Trouver des œuvres | Le fonds d'un musée : « Collection momentanément indisponible. » |
| Explorer, onglet « Collections » | Dix rangements tout faits : Les impressionnistes, Venise… |

Le troisième est le plus gênant : deux listes de « Collections » à deux onglets d'écart, l'une qu'on remplit, l'autre non.

**Proposition : le mot passe du côté de l'opérateur.** C'est le sien, et celui du champ prévu dans l'API. Donner un autre nom aux rangements personnels (« album », « étagère ») garderait deux vocabulaires : celui de l'application et celui de la maison. De plus, « album » désigne déjà l'album partagé de la vue Photos.

| Texte actuel | Devient | En anglais |
|---|---|---|
| Explorer : « Collections » | **Thèmes** | Themes |
| « ← Toutes les collections » | ← Tous les thèmes | ← All the themes |
| « Collection momentanément indisponible. » | Musée momentanément indisponible. | Museum temporarily unavailable. |
| « Cherchez dans les collections de musées du domaine public… » | Cherchez parmi les œuvres du domaine public des musées… | Search the museums' public-domain works… |

« Sélections » aurait heurté « Ma sélection ». « Thèmes » sert déjà pour les sujets de la vue Actualités, sur une page de réglages à part : la gêne est faible.

**Le glossaire, quand la carte 1 passera** (la ligne « Your artwork » perd sa dernière phrase) :

| English | French | Means |
| --- | --- | --- |
| museum | musée | Where you search. It has works, never a « collection ». |
| collection | collection | Where you file works of Your artwork, such as « Ma galerie ». It never plays by itself. |
| theme | thème | A ready-made group of museum works in Explore, such as « Les impressionnistes ». |
| playlist | playlist | What plays. It can follow collections. |

**Dans le code, on ne renomme pas Explorer** (`work_collection`, `rules.COLLECTIONS`, `?by=collection`). Ses tables sont dans un autre fichier SQLite et les adresses déjà enregistrées restent bonnes. Un commentaire dans `explorer/rules.py` dit que les pages les appellent « thèmes ».

## 5. Ce que l'on voit

Maquette : `collections-maquette.png`, publiée sur la carte.

- **Vos œuvres**, onglet Ma sélection : une rangée de filtres « Toutes · Ma galerie 24 · Bord de mer 8 · Sans collection 112 · + Nouvelle ». Le menu principal ne gagne pas d'onglet.
- **Œuvres cochées** : la barre du bas propose « Ranger dans… » à côté de la playlist.
- **Une collection ouverte** : ses œuvres, « En faire une playlist », Renommer, Supprimer, et les playlists qui la suivent.
- **Playlist** : une partie « De quoi elle est faite », avec les collections suivies, les œuvres choisies et les mots-clés. Une œuvre venue d'une collection porte son nom, et n'a pas de bouton « Retirer » : on la retire dans la collection.
- **Ce qui tourne** : inchangé. Aucune collection n'y figure.

## 6. Ce qui change dessous

Trois tables dans `catalog.sqlite3`, à côté des playlists. Elles s'ajoutent à vide ; une version plus ancienne les ignore.

| Table | Contenu |
|---|---|
| `collections` | identifiant, nom (80 caractères, unique sans tenir compte des majuscules), **clé**, date |
| `collection_artworks` | collection, œuvre, date de rangement |
| `playlist_collections` | playlist, collection suivie |

**La clé** est le nom sous lequel une application a désigné la collection la première fois. Si vous renommez « Ma galerie » en « Mes trouvailles », frame-art-catalog continue d'envoyer « Ma galerie » et tombe au bon endroit. Sans elle, une deuxième « Ma galerie » apparaîtrait.

### Le champ `collection` de l'API

1. Facultatif. C'est un nom. On cherche par clé, puis par nom ; sinon la collection est créée. Rien à préparer dans Art Frames.
2. Renvoyer une œuvre connue ne la duplique pas et la range dans la collection demandée, sans la sortir des autres.
3. Conséquence : une œuvre retirée à la main de « Ma galerie » y revient si l'application la renvoie. L'application ne doit donc envoyer que ce qui est nouveau.
4. Aujourd'hui, `Library.add` **garde l'ancienne image** quand l'identifiant est connu, et **recrée** une œuvre supprimée. La carte API doit dire si c'est voulu, par exemple pour un agrandissement refait.

### Deux pièges pour celui qui codera

- **La liste des œuvres d'une playlist est lue à plusieurs endroits** : le tirage (`_playlist_rows`), la préparation (`artwork.prepare`), les compteurs, « Afficher maintenant », le bandeau. Ne changer que le tirage donnerait une playlist qui joue en affichant « 0 œuvre », et qui, avec des mots-clés, n'aurait jamais de tour pour ses œuvres de collection. `Library.playlists()` doit donc rendre la liste complète dans `works`, et la part ajoutée à la main à côté.
- **Ranger doit garder** (`kind='selection'`). Sinon le ménage des découvertes effacerait une œuvre rangée.

## 7. Questions pour l'opérateur

Sans réponse, les cartes prennent la valeur en gras.

1. **Plusieurs collections par œuvre ?** **Oui.** Passer plus tard de « une seule » à « plusieurs » serait facile ; l'inverse obligerait à trier.
2. **« Thèmes » pour l'onglet d'Explorer ?** **Oui.**
3. **Une œuvre qui arrive passe-t-elle la première ?** **Non : au hasard parmi celles qui restent à passer**, comme aujourd'hui. Dire oui ferait voir vite ce qu'on vient d'envoyer, mais un envoi de 20 images occuperait 20 tours de suite.
4. **Les œuvres de « Ma galerie » tournent-elles aussi avec « Ma sélection » ?** **Oui**, comme déjà les œuvres d'une playlist. Pour ne voir que la galerie, on éteint « Ma sélection » dans « Ce qui tourne ».

## 8. Découpage en cartes

Base `homelab`, après la fusion du lot F, qui touche aussi `library.py`, `web.py` et `gallery.html`. Une carte à la fois : elles partagent ces fichiers.

| # | Carte | Fini quand | Fichiers principaux | Après |
|---|---|---|---|---|
| 1 | **Réserver le mot « collection » aux rangements** | Explorer dit « Thèmes » ; aucune page n'appelle « collection » le fonds d'un musée ; le glossaire est à jour | `web.py`, `explorer.html`, `discover.html`, traductions, `translating.md`, `using.md` | — |
| 2 | **Socle : créer une collection et y ranger des œuvres** | Créer, renommer, supprimer, ranger, retirer ; une œuvre dans deux collections ; ranger une découverte la garde ; un catalogue existant s'ouvre sans perte | `library.py` | — |
| 3 | **API : importer une image dans « Vos œuvres »** *(existe : lot O)* | Ses critères actuels, plus : `collection` crée ou retrouve la collection, même renommée ; un renvoi ne duplique pas | `api_web.py`, `docs/api.md` | 2 |
| 4 | **Vos œuvres : filtrer par collection et ranger les œuvres cochées** | Filtres avec compteurs et « Sans collection » ; « Ranger dans… » ; renommer et supprimer, avec une confirmation claire | `gallery.html`, `web.py` | 1, 2 |
| 5 | **Moteur : une playlist suit une collection** | Le tableau du § 3 passe en tests ; le compteur, « Afficher maintenant » et le bandeau comptent les œuvres suivies | `library.py`, `artwork.py`, `web.py` | 2 |
| 6 | **Page Playlists : choisir les collections suivies** | Cocher des collections ; voir d'où vient chaque œuvre ; « En faire une playlist » sur une collection | `playlists.html`, `gallery.html`, `web.py` | 4, 5 |
| 7 | **Ranger dès l'ajout** | Le choix d'une collection dans l'import en masse, Trouver des œuvres et Explorer | `gallery.html`, `_works.html`, `web.py`, `app.js` | 4 |
| 8 | **Une playlist à partir d'un musée ou d'un thème** *(plus tard)* | « Rijksmuseum » ou « Venise » alimente une playlist sans mot-clé, une œuvre nouvelle par tour | `explorer/catalogue.py`, `artwork.py`, `playlists.html` | 1, 6 |

**Pour « Ma galerie » sur la télé** : les cartes 1 à 6. La 1 est courte et doit passer avant la 4, sinon « Collections » aurait deux sens à l'écran. Les 7 et 8 sont du confort.

**Hors découpage, trouvé en lisant le code : on ne peut pas supprimer une œuvre gardée.** `Library.delete` existe, mais aucune page ne l'appelle ; seul « Ne plus montrer » efface, et seulement une découverte. Avec une application qui envoie des images, le manque se verra. Carte proposée : **« Supprimer une œuvre de Vos œuvres »**, indépendante des autres.
