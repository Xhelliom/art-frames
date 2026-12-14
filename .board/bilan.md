Issue : codé

Commit 872b582 (non poussé).

## Fait
- « aucune image 4K » : seulement si toutes les tailles reçues sont connues et trop petites.
- Taille inconnue : « OK, x s, taille des images non communiquée par la recherche ».
- Recherche vide : « a répondu, mais rien trouvé pour ce test ».
- La recherche du test ne demande plus `uhd` : Cleveland et Art Institute répondaient vide sans être interrogés.
- Mot propre à l'adaptateur (`TEST_QUERY`) : NASA « launch », BHL « birds ».
- Tests sans réseau dans tests/test_key_setup.py ; traduction française compilée.
- Verts : test_key_setup, test_i18n, test_i18n_reglages, test_nasa, test_bhl (230) ; ruff. Suite complète : CI.

## Test réel depuis cette machine (14/12)
| Musée | Avant | Après |
|---|---|---|
| Cleveland | aucune image 4K (0 résultat, sans interroger) | aucune image 4K (tailles reçues, ≤ 3400 px : juste) |
| Art Institute | aucune image 4K (0 résultat, sans interroger) | aucune image 4K (largeur 1686 px : juste) |
| NASA | aucune image 4K (0 résultat : faux) | lent, 6,4 s (5 images 4K avec « launch ») |
| Met | lent, 7,8 s | OK, 5,4 s |
| Rijksmuseum | lent, 6,4 s | OK, 5,4 s |
| Getty | OK, 5,0 s | lent, 6,9 s |
| NGA (index construit) | OK | OK |
| Commons | injoignable | OK, 5,0 s au 3e essai (serveur de recherche saturé) |
| SMK | injoignable | injoignable (connexion coupée, curl aussi) |
| Unsplash, Pexels, BHL, Europeana | clé nécessaire | clé nécessaire |

Les écarts OK/lent sont des variations de temps de réponse (seuil 6 s).
Les tailles Cleveland / Art Institute ci-dessus viennent d'une recherche directe sans `uhd`.

## Non vérifié
- Aucune clé sur cette machine : les 4 fournisseurs à clé n'ont pas été testés en réel, et le mot « birds » de BHL non plus.
- Les fournisseurs « actifs » du foyer sont inconnus ici (pas de configuration) : tous ont été essayés.
- Python du venv : certificats introuvables sans SSL_CERT_FILE (environnement local, hors carte).

## Hors carte, à décider
- NGA sans index construit : le test dit « injoignable » au lieu de « index pas encore prêt ».
- Commons « trop occupé » est aussi dit « injoignable ».
