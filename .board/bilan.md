Issue : codé

# Fournisseur Europeana (HTTPS et domaine public seulement)

## Fait (commit 4cc3809)
- `art_frames/providers/europeana.py`. Sans clé : source grisée dans les réglages, jamais interrogée.
- La clé se saisit dans les réglages du foyer (champ secret) et part en en-tête, jamais dans une adresse.
- Seuls sortent : JPEG paysage de 3840 px ou plus, Public Domain Mark ou CC0, en HTTPS, taille lue dans la notice.
- Type incertain, ou ni sujet ni description en anglais ou français : masqué par défaut, jamais importé seul.
- Tests sans réseau : `tests/test_europeana.py`, réponses enregistrées avec la clé de démonstration.
- Essai réel (hors tests) : deux œuvres importées, taille réelle égale à celle de la notice.

## À savoir
- **Choix à confirmer** : les images ne viennent que d’une liste d’hôtes approuvés (`HOSTS`), comme le veut le
  contrat des adaptateurs. « Tout hôte HTTPS » donnerait plus d’œuvres, mais lèverait cette garde.
- **Peu d’œuvres visibles** : sur 27 images valides (3 recherches), 2 passent le filtre. Les autres viennent
  surtout de SMK (ni sujet ni description ; la source SMK existe déjà) ou sont des cartes de la British Library.
- La liste d’hôtes vient d’un relevé ponctuel : d’autres sites pourront s’y ajouter.
- Une recherche lit une notice par œuvre (12 au plus) : elle est plus lente qu’une source à une seule requête.
- Europeana n’entre pas dans le catalogue d’Explorer (hors carte).

## Non fait
- Ni push ni PR. La branche porte aussi ed3fdb7, absent de `homelab` : une PR vers `homelab` l’inclurait.
- Suite complète non lancée (CI de la PR). Lancés : europeana, sources, key_setup, i18n, i18n_reglages, ruff.

# Étude : sources publiques d’art contemporain en 4K, sous licence libre

- Fait : docs/etude-contemporain.md. Plus de 10 sources évaluées (licence citée, API, part d'œuvres d'après 1950, exemples), classement et recommandation. Aucun code de production.
- Recommandation : 1) Fons Heijnsbroek par le fournisseur Commons (CC0, 92 tableaux 4K en paysage, échantillon 20/20) ; 2) David Revoy, Pepper&Carrot (CC BY 4.0, 17 illustrations 4K, 58 fichiers mesurés). Jasmine Becket-Griffith (CC0) : à ajouter à la main.
- Règle appliquée : CC BY au plus (consigne de l'opérateur, plus stricte que la carte). CC BY-SA est donc écarté : 119 tableaux de six peintres sur Commons, et MOMus.
- Limites : l'API du SMK a coupé toutes les connexions ; Paris Musées, Unsplash, Pexels, Art UK et Artvee non mesurés (écartés). Trois pages de licence lues par un moteur de recherche seulement, c'est dit dans l'étude.
- Contrôle : « uv run ruff check . » passe ; son échec précédent venait du réseau (pypi.org injoignable). Aucun test lancé : seule la documentation change.
- Reste : décider pour CC BY-SA. Commons rejette aujourd'hui ces tableaux : il faudra une liste blanche d'artistes (décrite dans l'étude).
