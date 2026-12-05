# Piloter Art Frames depuis la TV (Cimaise) — conclusion

*Exploration du 5 décembre 2026. Lecture du code d'Art Frames (`main` du fork) et des documents de Cimaise (`HANDOFF.md`, `docs/decisions.md`, `docs/tv-status.md`, `docs/home-button.md`, `packages/`). Aucun code modifié, aucun essai sur la TV.*

## La question

Depuis le canapé, avec la télécommande de la Frame 2019 et sans téléphone : choisir ce que la Frame affiche en mode Art, à partir d'un écran « Art Frames » dans Cimaise. Pour cela, il faut savoir trois choses : quels gestes proposer, quelle API ajouter à Art Frames, et comment revenir au mode Art une fois le choix fait.

## En bref

1. **Pour une première version, quatre gestes suffisent** : voir ce qui est affiché, afficher une œuvre de « Ma sélection », afficher un écran (Matin, Météo…) et revenir au programme. « Garder » et « Ne plus montrer » viendront quand les Découvertes existeront : elles ne sont aujourd'hui qu'une carte au backlog (« Séparer « Ma sélection » et « Découvertes » »).
2. **L'API** : un blueprint JSON `/api/v1`, à part de `web.py`. On s'y connecte avec des **jetons d'appareil** : nommés, révocables, gardés hachés, valables seulement sur `/api/v1`. **Pas de CORS** : la Frame a déjà appelé Overseerr, qui n'envoie aucun en-tête CORS, depuis l'app empaquetée. Il faut aussi une vignette de 480×270.
3. **Le retour au mode Art est le vrai sujet.** Quand Cimaise est ouverte, Art Frames lit « allumée, mode Art éteint » : pour lui, quelqu'un regarde la TV, donc il n'envoie rien. Un « Afficher » ne ferait rien tant qu'on ne bascule pas en mode Art. La recommandation : **Art Frames bascule lui-même en mode Art (`set_artmode`), mais seulement sur une demande explicite de l'API**. Cela n'a jamais été essayé avec une app au premier plan : il faut d'abord l'observer sur la Frame.

## 1. Gestes à la télécommande (première version)

| # | Geste | Ce qui se passe |
|---|---|---|
| 1 | Ouvrir la tuile **Art Frames** du Dock | En tête : ce que la Frame montre et l'œuvre du jour, avec le titre et l'artiste. En dessous, deux rangées : « Ma sélection » (vignettes) et « Écrans » (Matin, Météo, Actualités, Photos). |
| 2 | **OK sur une œuvre** | Elle s'affiche tout de suite. La TV passe en mode Art et l'œuvre y reste jusqu'au prochain changement prévu. |
| 3 | **OK sur un écran** | Même chose avec un écran (`show-app`, qui existe déjà côté web). |
| 4 | **« Revenir à l'œuvre du jour »** | Fin de la pause (`/screen/resume`, qui existe déjà) : le programme reprend la main. |
| — | Retour | Quitte l'écran sans rien changer. |

**Plus tard (V1.1)** : une rangée « Découvertes », avec « Garder » et « Ne plus montrer » dans le panneau d'une œuvre. Il faut d'abord que la carte « Séparer « Ma sélection » et « Découvertes » » soit faite.

**Écarté pour la V1** : recherche dans les musées, cadrage, luminosité, planning. Ces réglages restent sur la page web.

## 2. API à ajouter à Art Frames

**Ce qui existe.** Des formulaires HTML avec une session et un CSRF (`web.py`, `before_request access()`). Une connexion Basic avec le mot de passe administrateur, prévue pour les scripts. Quelques réponses JSON isolées (`/activity.json`, `/screen/preview-data`). Les gestes 3 et 4 existent déjà (`Controller.show_app`, `Controller.resume`). En revanche, **rien ne permet d'afficher une œuvre précise** : `artwork.todays` prend toujours l'œuvre du jour (`Library.choose`).

**Proposition** : un nouveau blueprint `art_frames/api_web.py`, sur le modèle de `sensor_web.py` et `server_web.py`. Un fichier à part limite les conflits avec les cartes de traduction, qui touchent `web.py`.

| Route | Rôle |
|---|---|
| `GET /api/v1/state?tv=main` | Allumée ou non, mode Art, ce qui est affiché (écran, œuvre), pause en cours, œuvre du jour |
| `GET /api/v1/artworks?kind=selection&cursor=` | Pages de 24 : `id`, titre, artiste, URL de la vignette |
| `GET /api/v1/artworks/<id>/tile.jpg` | Nouvelle variante de 480×270, `immutable`. **Choix de légèreté, non mesuré** : Cimaise pose que « la TV de 2019 est le goulot » (`HANDOFF.md` §2 et `docs/decisions.md`, décisions initiales) et que chaque image doit justifier son coût (`HANDOFF.md` §1). Le poids et le temps de décodage de 480×270 face à `thumb` (800×450) n'ont été mesurés ni l'un ni l'autre. |
| `GET /api/v1/layouts` | Écrans installés et prêts (`needs_setup` faux) |
| `POST /api/v1/show` `{tv, artwork \| layout, hold, artMode}` | `202` avec l'identifiant de la tâche. Passe par la file existante (`display_operation`, `Jobs`) |
| `POST /api/v1/resume` `{tv}` | Retour au programme |
| `GET /api/v1/jobs/<id>` | Suivi : en file, en cours, affiché, refusé (avec le motif) |
| *(V1.1)* `POST /api/v1/artworks/<id>/keep` · `/hide` | Garder / Ne plus montrer |

**Authentification d'un appareil.**
- Dans la page Serveur, une section « Appareils » permet de créer un jeton nommé (par exemple « Frame salon »).
- Le jeton n'est **montré qu'une fois**. Le serveur n'en garde que l'empreinte SHA-256, sur le modèle de `auth.py`.
- On peut le révoquer, et la page montre sa dernière utilisation.
- Il s'envoie dans l'en-tête `Authorization: Bearer …`. Il n'ouvre **que** `/api/v1` : ni les pages, ni les réglages, ni `Basic`.
- Pas de cookie, donc pas de CSRF à vérifier. Les échecs sont limités par le `Throttle` existant. Le filtre `lan_hosts` reste actif.
- C'est ce qu'on attend d'une API domotique (Home Assistant, Stream Deck, scripts). Cela devrait rester **acceptable pour l'amont** (`brianmuse/art-frames`), car rien n'y est propre à Cimaise.

**CORS : non.** Cimaise a appelé Overseerr depuis la Frame avec un paquet qui déclare son origine (`<access origin>`). Le serveur n'envoie aucun en-tête CORS, et Stéphane a répondu « Tout 200 » aux trois appels de la sonde, dont un XHR avec `X-Api-Key`. Le document en déduit que l'app empaquetée n'est bloquée ni par l'absence de CORS ni par le pré-vol 405 (`tv-status.md`, 30/10, « Overseerr en HTTPS depuis la Frame »). Le même appel **sans** `<access origin>` est noté non testé (`tv-status.md`, « Non testé ») : le module Art Frames déclare donc l'origine. Pour l'aperçu `npm run dev` dans un navigateur, il faudra une maquette de l'API côté serveur de développement de Cimaise. Celui-ci sert déjà des fichiers `/__mocks/…`, par exemple la session Plex (`decisions.md`, « Écrans du module Plex »).

**Côté Cimaise**, le module reprend le modèle d'Overseerr : client XHR à rappels, chunk chargé à la demande, entrée dans `modules/registry.ts`. L'URL et le jeton sont pré-remplis dans le paquet par `local-config.mjs` (`artframes.env`), comme pour Home Assistant. Le jeton est alors en clair dans le `.wgt` : c'est le compromis déjà accepté pour Home Assistant (`decisions.md`, 29/10).

## 3. Le passage de Cimaise au mode Art

**Ce que fait Art Frames aujourd'hui** (lu dans le code) :
- `Television.status()` interprète « allumée + mode Art éteint » comme `playing` : quelqu'un regarde.
- `publish()` et `select()` ne font rien hors du mode Art confirmé.
- `show_app` dit : « *never wakes the TV or leaves a programme* ».
- La seule bascule existante est `_art_mode_after_wake()`, avec un seul `set_artmode`. Elle ne sert qu'après **son propre** réveil d'une TV éteinte (commit 5edc5b0).
- Le préréveil envoie déjà une image en veille sans l'afficher. Un envoi hors mode Art est donc possible ; reste à savoir s'il l'est aussi pendant qu'une app est au premier plan.

**Ce que Cimaise a observé** :
- La Frame lance Cimaise par le réseau (`POST :8001/api/v2/applications/cimaise001.Cimaise`, sans jeton). Cimaise revient avec son état depuis Netflix ou le Smart Hub en « moins de 2 s » (ressenti de Stéphane, non chronométré ; appels envoyés depuis le PC), et l'appel ne fait rien si elle est déjà affichée (`tv-status.md`, 07/11, « Bouton cimaise » par le réseau).
- Home Assistant (`samsungtv_smart`) expose `art_mode_status` et `samsungtv_smart.set_art_mode`, mais voit `source = TV/HDMI` quelle que soit l'app, Cimaise comprise (`tv-status.md`, 07/11).
- Home, Retour, Volume et les touches dédiées ne peuvent pas être enregistrés par l'app (`home-button.md`, piste 1 du tableau des pistes, qui porte sur le retour vers Cimaise). Le document ne dit rien d'un passage d'une app au mode Art.
- Que `hide()` ramène au Smart Hub vient d'un avis de forum ; ce n'est pas testé sur la Frame (`decisions.md`, « Pastille Smart Hub et indicateur Réseau », 29/10).
- **Jamais observé** (`tv-status.md`, section « Non testé ») : un `POST` Smart View en mode Art, l'autorun après le mode Art, la persistance de l'app après le mode Art. La carte « Vérifier que l'autorun « dernière application » rouvre cimaise (mode Art, coupure courant) » est au backlog.
- Contrainte du HANDOFF : *le mode Art natif de la Frame est conservé* (§1). Et le §7 (« Phase 2 — widgets du homelab ») note déjà une idée : piloter le mode Art (choix d'œuvre, bascule) avec `samsungtvws` depuis le homelab, côté Home Assistant et non dans l'app.

**Non vérifié (mes hypothèses)** :
- **Power depuis une app.** Aucun document de Cimaise n'en parle. Le seul texte à ce sujet est un commentaire d'Art Frames (`television.py`, « Screen off and on »), selon lequel un appui court sur `KEY_POWER` *envoyé par le réseau* fait passer une Frame allumée du mode Art au mode TV. Que Power à la télécommande, avec Cimaise au premier plan, mène au mode Art est une **hypothèse** (le comportement habituel de la Frame), à observer en C0.
- Je ne connais aucune API web Tizen qui bascule en mode Art depuis l'app. Je n'en ai pas trouvé dans Cimaise, mais je n'ai pas fait de recherche exhaustive.

**Options pour revenir au mode Art après le choix**

| Option | Pour | Contre |
|---|---|---|
| **A. Art Frames bascule, sur demande** (`artMode: true` dans `POST /show`). Ordre : envoyer l'image, la sélectionner sans l'afficher, puis `set_artmode` une fois. L'œuvre choisie apparaît directement. | Un seul acteur parle au canal Art. Réutilise le garde-fou de `_art_mode_after_wake` (relecture juste avant, une seule demande, jamais de touche). Utile aussi pour Home Assistant et les scripts. | Comportement à observer sur la LS03R avec une app au premier plan. C'est une exception explicite à la règle « on ne quitte pas un programme ». |
| B. Cimaise appelle Home Assistant (`set_art_mode`) | Cimaise parle déjà à Home Assistant | Deux clients sur le canal Art, ce qui risque une course avec Art Frames. Un intermédiaire de plus. L'autorisation WebSocket de Home Assistant a été redemandée deux fois à l'écran. |
| C. Cimaise se ferme (`exit` / `hide`) | Rien côté serveur | D'après un avis de forum, non testé, `hide()` mène au Smart Hub (`decisions.md`, 29/10). Rien n'indique qu'on arrive en mode Art ; à mon avis, cela ne règle rien. |

**Recommandation : option A**, après une observation sur la Frame (carte C0 ci-dessous) qui répond à cinq questions :
1. `set_artmode(True)` passe-t-il en mode Art pendant que Cimaise est affichée, et en combien de temps ?
2. Cimaise reste-t-elle en mémoire, pour revenir avec son état au prochain appui ?
3. Un envoi d'image avec `select(show=False)` est-il accepté en mode TV ?
4. L'autorun de Cimaise se déclenche-t-il à la sortie du mode Art ?
5. Power à la télécommande, avec Cimaise au premier plan, mène-t-il au mode Art ?

Si le point 1 échoue, il n'y a **pas de V1 « afficher tout de suite »**. Le repli est « afficher au prochain passage en mode Art » : on change d'œuvre maintenant, puis l'utilisateur passe lui-même en mode Art. Ce repli suppose que le point 5 soit vérifié.

### Observé sur la Frame (carte C0, 5 décembre 2026)

Essai fait avec Cimaise au premier plan, par un client distinct d'Art Frames (détail : `docs/tv-status.md` de Cimaise, livrable `observation-mode-art.md`). **L'option A est retenue** et codée : `artMode: true` sur `POST /api/v1/show` (`docs/api.md`).

- `set_artmode(True)` bascule en mode Art en moins de 3 s (vu deux fois).
- Un envoi d'image puis `select_image(show=False)` est accepté en mode TV, Cimaise inchangée. La séquence complète affiche bien l'image en mode Art.
- Cimaise reste ouverte sous le mode Art et revient au même écran. Power à la télécommande, Cimaise au premier plan, mène au mode Art.
- Le canal Art se tait par moments (connexion acceptée, pas de réponse, ou pas de `ms.channel.ready`). Art Frames n'envoie rien avant `ms.channel.ready`, traite une demande sans réponse comme « non confirmée » et ne la répète pas.
- Sélectionner une image coupe la rotation automatique de la TV (`auto_rotation_changed: off`).

Non essayé : ce code d'Art Frames sur la Frame, une sortie du mode Art autrement que par Power, un long séjour en mode Art.

## 4. Découpage en cartes

**Art Frames** (toutes sur le fork, écrites pour pouvoir être proposées à l'amont)

| # | Carte | Fichiers | Dépend de |
|---|---|---|---|
| AF1 | Jetons d'appareil pour une API | `art_frames/auth.py`, `art_frames/api_web.py` (nouveau, contrôle `Bearer`), `art_frames/web.py` (enregistrement du blueprint, exemption du CSRF pour `/api/v1`), `art_frames/server_web.py` et `templates/server.html` (section Appareils), `tests/test_device_tokens.py` | — |
| AF2 | API v1 en lecture : état, œuvres, écrans, vignette 480×270 | `art_frames/api_web.py`, `art_frames/library.py` (variante `tile`), `docs/api.md` (nouveau), `tests/test_api_read.py` | AF1 |
| AF3 | Afficher une œuvre précise maintenant (pause sur une œuvre), puis reprendre | `art_frames/rotation.py` (`Hold`/`Record` + `art_id`), `art_frames/artwork.py` (`compose` avec l'œuvre imposée), `art_frames/controller.py` (`show_artwork`), `art_frames/api_web.py` (`POST show`, `resume`, `jobs`), `tests/test_api_show.py` | AF2 |
| AF4 | Bascule explicite en mode Art pour une demande d'affichage | `art_frames/television.py` (`switch_to_art`, à partir de `_art_mode_after_wake`), `art_frames/controller.py`, `art_frames/api_web.py` (`artMode`), `tests/test_api_art_mode.py` | AF3, C0 |
| AF5 | *(V1.1)* Garder / Ne plus montrer par l'API | `art_frames/api_web.py`, `tests/test_api_read.py` | AF2 + « Séparer Ma sélection et Découvertes » |

**Cimaise**

| # | Carte | Fichiers | Dépend de |
|---|---|---|---|
| C0 | Observer sur la Frame le passage en mode Art avec Cimaise ouverte (les 5 questions du §3) | `docs/tv-status.md`. Un script ponctuel `samsungtvws` lancé depuis le serveur, sans code dans l'app. | — |
| C1 | Module Art Frames : client, réglages, pré-remplissage | `packages/artframes/src/api/{client,config,xhr,types}.ts`, `packages/launcher/src/settings/artframes.ts`, `packages/launcher/src/modules/registry.ts`, `scripts/build/local-config.mjs` (`artframes.env`, `<access origin>`), `tests/artframes-api.test.mjs`, `tests/local-config.test.mjs`, `docs/decisions.md` | AF2 |
| C2 | Écran Art Frames : rangées Ma sélection et Écrans, Afficher, Revenir à l'œuvre du jour | `packages/artframes/src/ui/home.ts`, `packages/artframes/src/artframes.css`, `apps/tv/src/chunks/artframes.ts`, `packages/launcher/src/catalog/defaults.ts`, `tests/artframes-ui.test.mjs` | C1, AF3 (et AF4 pour la bascule) |
| C3 | *(V1.1)* Rangée Découvertes, Garder / Ne plus montrer | `packages/artframes/src/ui/*.ts`, `tests/artframes-ui.test.mjs` | C2, AF5 |

**Ordre** : C0 et AF1 en parallèle. Ensuite AF2, puis AF3 et C1. Enfin C2, puis AF4 si C0 est concluant.

## Questions pour l'opérateur

1. **Durée de l'affichage choisi** : « jusqu'au prochain changement » (4 h au plus, la valeur par défaut de la page web), « 1 heure », ou « jusqu'à ce que je reprenne » ?
2. **Faut-il quitter Cimaise ?** OK sur une œuvre doit-il toujours basculer en mode Art et fermer Cimaise, ou faut-il deux choix : « Afficher » et « Préparer pour le mode Art » ?
3. **Jeton dans le paquet** : accepter qu'il soit en clair dans le `.wgt`, comme celui de Home Assistant, ou le saisir à la main sur la TV ?
4. **Amont** : proposer AF1 à AF4 à `brianmuse/art-frames`, ou les garder dans le fork ?
5. **Découvertes** : attendre la V1.1, ou faire passer « Séparer Ma sélection et Découvertes » avant le module Cimaise ?
