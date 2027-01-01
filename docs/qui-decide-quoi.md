# Qui décide ce que la télé affiche — étude d'ergonomie et de modèle

*Étude du 6 décembre 2026. Lecture du code sur `homelab` (25e70b4) et sur la branche de la carte « Jouer une playlist maintenant » du lot J : `playlists.py`, `artwork.py`, `library.py` (`choose`), `rotation.py`, `displays.py`, `config.py`, `web.py`, et les gabarits `playlists.html`, `household.html`, `schedule.html`, `screen.html`, `_sidebar.html`. Aucun code de l'application n'est modifié. Rien n'a été essayé sur une vraie télé. Les maquettes sont des pages HTML statiques publiées sur la carte ; elles n'ont pas pu être capturées en image sur cette machine, ni relues à l'œil dans un navigateur.*

## En bref

1. **Le moteur est correct, c'est son pilotage qui est éparpillé.** Ce qui passe en mode Art se règle à quatre endroits (page Playlists, réglages du foyer, dates de la playlist, « Afficher maintenant »), avec cinq notions là où l'opérateur en veut deux : mes œuvres, mes playlists.
2. **Oui, le modèle est trop riche pour l'usage décrit.** Trois choses vont au-delà de la cible : les recherches enregistrées comme source, la case « La jouer aussi hors de sa période », et les dates de saison placées au premier plan. Aucune n'est à jeter du moteur ; deux sortent de l'écran, la troisième se replie.
3. **Recommandation : la piste 1, « Ce qui tourne ».** Une liste unique, dans « Œuvres » : Ma sélection et chaque playlist, avec un interrupteur. Une playlist créée tourne d'office. Les dates deviennent une option repliée.
4. **Global ou par télé : global, avec une exception par télé** (« cette télé joue plutôt la playlist X »), visible seulement quand il y a deux télés. Avec une seule télé, rien ne change et rien de plus ne s'affiche.
5. **Rien n'est cassé à la migration** : les cases cochées, les dates, le rythme restent où ils sont rangés. Un seul changement de données : une recherche enregistrée cochée devient une playlist du même nom.
6. **Six cartes** sont déposées, non démarrées, à la suite du lot J. **Huit décisions de goût** attendent l'opérateur (§ 8).

## 1. Le modèle actuel

Maquette publiée : `modele-actuel.html`.

### L'ordre de priorité

Le plus haut gagne.

| # | Qui décide | Ce que c'est | Se règle | Portée |
|---|---|---|---|---|
| 0 | **L'écran** | Télé éteinte ou hors mode Art, pièce vide ou sombre (capteur de présence), heure d'allumage. Écran éteint, rien de la suite ne se voit. | Capteur, Réglages d'affichage, Planning (allumage) | par télé |
| 1 | **Le choix à la main** | « Afficher maintenant » : une œuvre, une vue, ou une playlist (lot J). Jusqu'au prochain créneau (4 h au plus), 1 heure, ou jusqu'à « Reprendre ». | En ce moment, Œuvres | par télé |
| 2 | **Le planning** | Des vues (Météo, Matin…) sur des créneaux, par jour de la semaine. Deux vues sur le même créneau alternent. | Planning | par télé |
| 3 | **L'œuvre du jour** | Tout le temps où le planning n'a rien. Une œuvre par période : un jour, ou 1, 3, 6 heures. | Réglages du foyer, Playlists, Vos œuvres | **tout le foyer** |

```
écran allumé ?  ──non──▶  rien
      │ oui
choix à la main en cours ?  ──oui──▶  ce choix, jusqu'à sa fin
      │ non
une vue au planning maintenant ?  ──oui──▶  cette vue
      │ non
œuvre du jour :
   une playlist est dans ses dates ?  ──oui──▶  elle seule, sur toutes les télés
      │ non
   les sources cochées, à tour de rôle  ──▶  une œuvre au hasard dans la source du tour
      │ rien de prêt
   Ma sélection
```

### Comment l'œuvre est tirée (étage 3)

- **Une œuvre en pause n'est jamais tirée** (`artwork.selected = 0`), ni dans Ma sélection ni dans une playlist. Elle garde ses playlists et collections : « Remettre » rend tout. « Afficher sur la TV » la montre quand même.
- **Une playlist dans ses dates passe seule** (`playlists.sources`, `in_season`). Cochée ou non, pour toutes les télés. Elle remplace même l'œuvre déjà tirée pour la journée (`Library.choose`, `season`). Deux playlists dans leurs dates alternent.
- **Sinon, les sources cochées jouent à tour de rôle** (`cfg.art.daily_sources`, `playlists.following`) : une source par période. Trois sortes de sources : « Ma sélection », une recherche enregistrée, une playlist.
- **Dans la source, le tirage est au hasard** sans redite tant que tout n'est pas passé (`order = shuffle`), ou dans l'ordre (`sequential`).
- **Une recherche enregistrée** apporte une œuvre nouvelle, importée 3 heures avant le changement (`artwork.prepare`, `LEAD`).
- **Une playlist** alterne ses œuvres choisies à la main et ses mots-clés. Un mot-clé apporte une œuvre nouvelle par tour. Ses découvertes ne rejouent qu'après avoir été montrées une fois (`_playlist_rows`).
- **Secours : Ma sélection**, pour qu'une playlist vide ou un musée en panne ne laissent pas l'écran vide.
- **Deux télés** : les mêmes sources, mais chaque télé a son propre tour (`art_turns.display_id`) et ne montre pas la même œuvre que l'autre le même jour.

### Le planning ne place aucune playlist

La carte supposait qu'une playlist se pilote aussi dans le planning. **Ce n'est pas le cas** : `app_schedule` ne contient que des vues. Le quatrième endroit est « Afficher maintenant » (lot J).

## 2. Ce qui est confus, vérifié dans le code

| # | Constat | Où |
|---|---|---|
| 1 | **Une playlist se pilote à quatre endroits**, sans règle écrite au même endroit : page Playlists, cases « L'œuvre vient de » des réglages du foyer, ses dates, et « Afficher maintenant ». | `playlists.html`, `household.html`, lot J |
| 2 | **« La jouer aussi hors de sa période » coche en réalité une case d'une autre page**, pour tout le foyer. | `create_playlist` dans `web.py` |
| 3 | **Une playlist créée à partir d'œuvres cochées ne joue jamais** : elle n'a pas de dates et n'est cochée nulle part. Rien ne le dit. | `add_to_playlist` dans `web.py` |
| 4 | **Une playlist qui se remplit seule démarre vide.** Elle reçoit une œuvre par tour ; avec trois sources et un changement par jour, une œuvre tous les trois jours. D'ici là, « Ma sélection » joue à sa place. | `artwork.prepare`, `Library.choose` |
| 5 | **Les découvertes d'une playlist s'effacent** 30 jours après leur dernier passage si on ne les a pas gardées. Une playlist qui se remplit seule ne grossit donc pas indéfiniment. À confirmer sur une base réelle : lu dans le code, pas observé. | `Library.purge`, `KEEP_DISCOVERY` |
| 6 | **Deux notions pour la même chose** : une recherche enregistrée cochée et une playlist à mots-clés font toutes deux « des œuvres nouvelles sur un thème ». | `daily_choices` |
| 7 | **L'étage des œuvres est le seul réglé pour tout le foyer**, alors que le planning et « Afficher maintenant » sont par télé. Les réglages sont sous « Foyer », l'effet se voit sous le nom d'une télé. | `displays.py`, `_sidebar.html` |
| 8 | **« Œuvre du jour » est faux dès que l'œuvre change toutes les heures**, et le mot sert aussi d'interrupteur par œuvre (« Inclure dans l'œuvre du jour »). | `household.html`, `gallery.html` |
| 9 | **« Écran » a deux sens** : la télé (« Écran éteint », le code dit `screen`) et, dans les cartes du lot J, une vue comme Météo. L'application dit déjà « Vues ». | lot J, traductions |

## 3. La cible de l'opérateur, et ce qui la dépasse

> « Je veux définir mes œuvres qui tournent sur la télé. Je veux définir des playlists sur des mots-clés et que ça tourne tout seul. Et puis il y a le mode Art qui fait défiler aléatoirement les œuvres cochées en œuvre du jour, et c'est tout. »

| Ce que fait le modèle actuel | Dans la cible ? | Proposition |
|---|---|---|
| Ma sélection, tirée au hasard | Oui | Garder. |
| Playlist à mots-clés qui se remplit seule | Oui | Garder ; lui donner des œuvres dès sa création. |
| Cocher ce qui tourne | Oui | Garder, à un seul endroit. |
| Rythme (chaque jour, ou toutes les 1, 3, 6 heures) | À la marge | Garder, avec sa valeur par défaut. Un lien, pas une question. |
| Dates de saison d'une playlist | Non | Replier en option de la playlist. |
| « La jouer aussi hors de sa période » | Non | Retirer de l'écran : c'est l'interrupteur. |
| Recherche enregistrée comme source | Non | Retirer de l'écran : la convertir en playlist. |
| Sources à tour de rôle (une par période) | Non, « au hasard parmi ce qui est coché » | Question 2. |
| Ordre « dans l'ordre » | Non | Replier. |
| Interrupteur par œuvre | Oui, c'est « mes œuvres qui tournent » | Garder, renommer (question 8). |

**La question franche : le modèle est-il trop riche ?** Pour l'usage décrit, oui, sur l'écran. Le moteur fait bien son travail et le chemin par défaut est déjà court : ajouter une œuvre la fait tourner sans rien choisir, et créer une playlist à mots-clés la coche toute seule. Ce qui perd l'habitant, ce sont les chemins à côté (constats 2 à 4) et le fait que la règle n'est écrite nulle part en entier. On ne gagne rien à récrire le moteur ; on gagne à ne montrer que deux notions.

## 4. Trois pistes

Maquettes publiées sur la carte, en pages HTML statiques.

### Piste 1 — « Ce qui tourne » : un seul endroit, un interrupteur par playlist

`piste-1-ce-qui-tourne.html`

- Un onglet **« Ce qui tourne »** en tête de « Œuvres ». Une phrase : « En mode Art, vos télés tirent au hasard parmi ce qui est allumé ici. » Puis une ligne par chose qui peut tourner : Ma sélection, chaque playlist, avec un interrupteur et son état (« tourne », « seule du 1ᵉʳ déc. au 6 janv. », « arrêtée »).
- **Créer une playlist** : des mots-clés, un bouton. Elle est allumée d'office.
- Sur une playlist : le même interrupteur, « Jouer maintenant » (lot J), et **« Dates (option) »** replié.
- Le bandeau du lot J (« ce qui joue et pourquoi ») en tête, avec les mêmes mots que la liste.
- Avec deux télés : un bloc replié **« Une télé joue autre chose »**.
- Les réglages du foyer gardent le rythme et perdent la liste des sources.

### Piste 2 — « Quand joue quoi » : une page par télé, tout sur une frise

`piste-2-quand-joue-quoi.html`

- La page Planning de la télé devient « Quand joue quoi ». Une ligne « Vues », une ligne « Mode Art » sur la journée, et une frise de l'année pour les périodes.
- Une playlist se **pose** sur un créneau (« Marines le soir ») ou sur une période (« Noël »). Le reste du temps, Ma sélection.
- Tout est par télé ; « Copier vers Chambre… » pour deux télés.

### Piste 3 — « En mode Art, cette télé joue… » : une seule question

`piste-3-une-source-par-tele.html`

- Sur la page de la télé, un choix entre trois : Ma sélection, une playlist, tout mélangé.
- Une playlist n'a plus ni dates ni interrupteur : un nom et des mots-clés.

### Comparaison, mesurée à la cible

| | Aujourd'hui | 1 — Ce qui tourne | 2 — Quand joue quoi | 3 — Une question |
|---|---|---|---|---|
| Choix pour que des œuvres ajoutées tournent | 0 | 0 | 0 | 0 |
| Choix pour qu'une playlist à mots-clés tourne | 1 (créer) | 1 (créer) | 3 (créer, ouvrir la télé, poser) | 2 (créer, choisir pour la télé) |
| … pour une playlist faite d'œuvres cochées | 2, sur deux pages, sans indication | 1 | 3 | 2 |
| Endroits où une playlist se pilote | 4 | 1, plus « Jouer maintenant » | 1 par télé | 1 par télé |
| Notions à comprendre | 5 | 2, plus 1 repliée | 3 (créneau, période, reste) | 1 |
| Plusieurs playlists qui alternent | Oui | Oui | Par créneaux | Non, ou tout |
| Noël arrive tout seul | Oui | Oui (option) | Oui, par télé | Non |
| Une télé différente de l'autre | Non | Oui (option) | Oui, toujours | Oui, toujours |
| Moteur à changer | — | Presque rien | Beaucoup : le planning ne connaît que des vues | Un peu ; les dates perdent leur effet |
| Risque pour les réglages en place | — | Faible | Fort : les périodes passent du foyer aux télés | Moyen : dates abandonnées |

## 5. Global au foyer ou par télé ?

| Option | Une seule télé (le cas courant) | Deux télés |
|---|---|---|
| **(a) Tout global** — c'est l'état actuel | Rien à comprendre : « le foyer », c'est la télé. | Les deux puisent aux mêmes sources. Seul « Afficher maintenant » les distingue, et il passe aussi devant le planning. « Marines dans la chambre » est impossible durablement. |
| **(b) Global, avec une exception par télé** | Identique à (a) : le bloc d'exception n'apparaît pas. | Par défaut les deux télés suivent le foyer. On peut dire « Chambre joue plutôt Marines ». L'exception est un réglage, pas une pause : le planning de la télé continue. |
| **(c) Tout par télé** | Un cran de plus pour rien : il faut aller sur la page de la télé pour régler ce qui vaut pour toute la maison. Une playlist créée ne joue nulle part tant qu'on ne l'a pas donnée à la télé. | Chaque télé a sa liste. Il faut régler deux fois ce qui est commun, et penser aux deux à chaque nouvelle playlist. |

**Recommandation : (b).** Le cas à une télé ne paie rien, et le cas à deux télés obtient ce qui manque sans dédoubler les réglages. C'est aussi le plus petit changement : un champ facultatif par télé, que `DisplayConfig.load` applique comme il applique déjà le planning et le capteur de chaque télé.

Ce que (b) n'est pas : la playlist lancée à la main du lot J. Celle-là reste une pause, pour une soirée, et rend la main.

## 6. Recommandation

**La piste 1, avec l'exception par télé de l'option (b).**

- Elle colle aux mots de l'opérateur : « mes œuvres qui tournent » est une liste, une playlist est une ligne de cette liste, le mode Art « tire au hasard parmi ce qui est allumé ».
- Elle garde le chemin le plus court qui existe déjà (0 ou 1 choix) et supprime les chemins qui échouent sans rien dire (constats 2, 3).
- Elle ne touche presque pas au moteur. La piste 2 demande d'apprendre les playlists au planning et de déplacer les périodes vers chaque télé : beaucoup de travail et de risque pour un besoin (« Marines le soir ») que l'opérateur n'a pas exprimé. À rouvrir si ce besoin vient.
- La piste 3 est la plus courte à expliquer, mais elle retire Noël qui arrive tout seul et l'alternance de playlists. Son idée utile, « cette télé joue plutôt… », est reprise comme exception.

**La règle, telle qu'elle s'écrira à l'écran** :

1. Ce que vous avez choisi à la main, jusqu'à sa fin.
2. Sinon, la vue prévue au planning de la télé.
3. Sinon, une œuvre tirée parmi ce qui tourne. Une playlist dans ses dates passe seule.

Le bandeau du lot J dit laquelle des trois s'applique, avec ces mots.

### Ce qu'on migre, sans casser les réglages

| Réglage existant | Devient | Changement de données |
|---|---|---|
| Cases « L'œuvre vient de » (`cfg.art.daily_sources`) | Les interrupteurs de « Ce qui tourne » | Aucun : l'interrupteur écrit la même liste. |
| « Ma sélection » cochée ou non | Sa ligne, allumée ou non | Aucun. |
| Playlist cochée, sans dates | Allumée, « tourne » | Aucun. |
| Playlist avec dates, non cochée | Allumée, « seulement du … au … » | Aucun. |
| Playlist avec dates, cochée | Allumée, « toute l'année, et seule du … au … » | Aucun. |
| Playlist sans dates, non cochée | Éteinte, « arrêtée » : elle ne jouait déjà pas | Aucun. La ligne le dit enfin. |
| Éteindre une playlist qui a des dates | Elle ne joue plus, même dans ses dates | **Nouveau** : une colonne « arrêtée » sur la playlist, à 0 par défaut. Sans elle, les dates la relanceraient. |
| Recherche enregistrée cochée | Une playlist du même nom, nourrie par cette recherche, allumée | **Conversion**, une fois, au démarrage. Son identifiant dans la liste est remplacé par celui de la playlist. La recherche reste dans « Trouver des œuvres ». |
| Recherche enregistrée non cochée | Inchangée, dans « Trouver des œuvres » | Aucun. |
| Rythme, heure du changement | Le lien « Changer le rythme » | Aucun. |
| Ordre (au hasard, dans l'ordre) | Replié | Aucun. |
| « Inclure dans l'œuvre du jour », par œuvre | Même interrupteur, autre libellé | Aucun. |
| Exception par télé | Nouveau champ facultatif sur la télé | Absent = suit le foyer. Écrit seulement quand on le règle, comme `change_every`, pour qu'une version plus ancienne relise les réglages. |

## 7. Cartes d'implémentation

Déposées dans la phase « Pilotage depuis la TV », non démarrées, base `homelab`. Elles s'enchaînent, la première après la dernière carte du lot J : elles touchent les mêmes fichiers (`web.py`, `playlists.html`, `screen.html`).

1. **Moteur : un interrupteur « tourne » par source, et une seule fonction qui dit ce qui tourne et pourquoi.**
2. **Page « Ce qui tourne » dans Œuvres**, et retrait de la liste des sources des réglages du foyer.
3. **Page Playlists réduite à : nom, mots-clés, interrupteur ; dates repliées.**
4. **Une playlist qui se remplit seule a des œuvres dès sa création.**
5. **Exception par télé : « cette télé joue plutôt… ».**
6. **La même règle écrite partout : bandeau, Planning, documentation.**

Le lot J n'est pas modifié. Son bandeau et sa commande « Jouer une playlist maintenant » sont réutilisés tels quels.

## 8. Questions pour l'opérateur (décisions de goût, non tranchées)

Chaque carte prend la valeur entre parenthèses, faute de réponse.

1. **Le nom du lieu.** « Ce qui tourne », « Mode Art », ou garder « Œuvre du jour » ? (« Ce qui tourne ». « Mode Art » désigne déjà l'état de la télé dans l'application.)
2. **Le tirage.** À tour de rôle entre sources, comme aujourd'hui : une playlist de 10 œuvres passe aussi souvent que 200 œuvres de Ma sélection. Ou un seul chapeau : chaque œuvre a la même chance, et une petite playlist passe rarement. (À tour de rôle : rien à changer, et une playlist qu'on vient de créer se voit.)
3. **Les dates de saison.** Les garder repliées, ou les retirer tout à fait ? Et pendant ses dates, la playlist passe seule (aujourd'hui) ou se mêle au reste ? (Gardées, repliées, seule pendant ses dates.)
4. **Par télé.** L'exception (b), montrée seulement s'il y a deux télés ? (Oui.)
5. **Les recherches enregistrées cochées** deviennent des playlists du même nom. D'accord ? (Oui.)
6. **Les découvertes d'une playlist** : les garder tant que la playlist existe (plus de place sur le disque, la playlist grossit), ou les laisser s'effacer après 30 jours sans passage, comme aujourd'hui ? (Les garder.)
7. **« Écran » ou « Vue »** pour Météo, Matin… Déjà posée dans l'étude du lot J. Cette étude plaide pour « Vue » : « écran » veut déjà dire la télé. (« Vue ».)
8. **L'interrupteur par œuvre** : « Inclure dans l'œuvre du jour » devient « Tourne sur la télé » ? (Oui, si la question 1 retient « Ce qui tourne ».) Tranché depuis : l'interrupteur est inversé et dit « En pause ».
