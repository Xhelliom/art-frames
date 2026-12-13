Issue : codé

Carte « Étude : sources publiques d'art contemporain en 4K, sous licence libre ».

- Fait : docs/etude-contemporain.md. Plus de 10 sources évaluées (licence citée, API, part d'œuvres d'après 1950, exemples), classement et recommandation. Aucun code de production.
- Recommandation : 1) Fons Heijnsbroek par le fournisseur Commons (CC0, 92 tableaux 4K en paysage, échantillon 20/20) ; 2) David Revoy, Pepper&Carrot (CC BY 4.0, 17 illustrations 4K, 58 fichiers mesurés). Jasmine Becket-Griffith (CC0) : à ajouter à la main.
- Règle appliquée : CC BY au plus (consigne de l'opérateur, plus stricte que la carte). CC BY-SA est donc écarté : 119 tableaux de six peintres sur Commons, et MOMus.
- Limites : l'API du SMK a coupé toutes les connexions ; Paris Musées, Unsplash, Pexels, Art UK et Artvee non mesurés (écartés). Trois pages de licence lues par un moteur de recherche seulement, c'est dit dans l'étude.
- Contrôle : « uv run ruff check . » passe ; son échec précédent venait du réseau (pypi.org injoignable). Aucun test lancé : seule la documentation change.
- Reste : décider pour CC BY-SA. Commons rejette aujourd'hui ces tableaux : il faudra une liste blanche d'artistes (décrite dans l'étude).
