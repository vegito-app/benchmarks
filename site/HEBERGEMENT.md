# Benchmarks Vegito

Depuis la racine du dépôt, exécuter `python3 -m http.server 8765 --bind 127.0.0.1 --directory site`.
Ouvrir [le catalogue](http://127.0.0.1:8765/) ou [la campagne de référence](http://127.0.0.1:8765/#job-0000000c22a1cddf).
Tester avec `node site/test-ranking.cjs` et `python3 -m unittest`.

## Hébergement statique

Servir uniquement `site/index.html` à la racine HTTPS de benchmarks.vegito.app, en UTF-8, avec revalidation du HTML. Aucun serveur applicatif ni jeton requis. Conserver les fragments #job-… et les paramètres de génération lors des redirections. Le fichier fonctionne également sous /benchmarks/. Ne pas remplacer le catalogue, les rapports ou runs/ lors du déploiement.

Autoriser les connexions vers https://storage.googleapis.com et https://images.vegito.app et les médias depuis https://storage.googleapis.com. Le HTML embarque ses styles et son script. En cas de CSP stricte, générer leurs empreintes à chaque livraison. L’API JSON publique Google gère CORS pour les mesures et la liste paginée. Les lectures échouées réessaient sur le CDN. Si la liste est indisponible, la campagne de référence et les liens directs restent accessibles. Le lecteur utilise les requêtes Range du stockage public. Le lien CDN est conservé séparément.

## Deux flux proposés, à activer par l’exploitant

1. Après fusion sur main et succès des tests HTTP, un job hébergé GitHub, limité aux changements du site, produit le HTML du SHA testé et sa somme SHA-256. Épingler les actions à leurs SHA complets et désactiver la persistance des identifiants. Le service ai-assistant récupère et vérifie cet artefact, puis remplace atomiquement le HTML via le bridge SSH existant sur /benchmarks. Conserver la version précédente pour restauration. Aucun accès de publication sur Nestor Full.
2. Pour une campagne, déclencher manuellement sur main au SHA vérifié. Garder Nestor Full isolé sans secrets, socket Docker partagé ou Safari, OBS sur :1 et plafond à 200 W. La capture quad-v1 dépend de la [PR 6](https://github.com/vegito-app/benchmarks/pull/6). Le lecteur démarre en quatre cadrans uniquement pour ces prises. Les anciennes restent dans leur format original.
3. Après publication des mesures, exécuter publication/release_notes.py hors GPU. Bloquer la release si la validation échoue ou si les objets CDN sont vides. Vérifier la correspondance entre le SHA exécuté, le tag et le JSON. Réserver le droit d’écriture au job de release. Une fusion du site ne crée aucune release de campagne. Les liens de tag sont déterministes et peuvent précéder la création de la release.

Exemple vérifiable avec la [release](https://github.com/vegito-app/benchmarks/releases/tag/campaign-52120636895), [Actions](https://github.com/vegito-app/benchmarks/actions/runs/52120636895) et le [JSON](https://storage.googleapis.com/moov-438615-europe-west1-public-images-web/vegito-app/benchmarks/campaign-job-0000000c22a1cddf.json).
