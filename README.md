# Benchmarks dans Nestor Full

Ce dépôt réutilise la session Nestor Full existante. Exécuter depuis son terminal graphique avec l’utilisateur non privilégié de Nestor. Le bridge SSH seul ne voit ni la carte ni le bureau. Aucun service supplémentaire à installer.

## PolyStrata

```bash
git clone -b feat/polystrata-nestor git@github.com:vegito-app/benchmarks.git
cd benchmarks
python3 loop.py --cycles 3 --pause 120
```

Un cycle démarre le serveur PolyStrata, attend le modèle Qwen4-35B-A3B UD-Q3_K_XL, mesure une première réponse puis répète exactement le même prompt à chaud. Il arrête le serveur avant la pause, exprimée en secondes. Par défaut, un seul cycle. La vitesse de décodage exclut le chargement du modèle et le traitement du prompt. Le cache du second passage rend les deux mesures distinctes.

Le runtime préparé dans Nestor doit être présent dans `/workspaces/ai-nestor/.containers/nestor/benchmarks/poly-real` ou indiqué avec `--root`. Il fournit build/strata-poly, src/terminal, tools/bin/python, cuda/lib, config.json et les poids GGUF référencés. Version attendue v0.2.20-poly.18, contexte 4096. Le dépôt ne contient ni poids ni binaires. Dépendances locales du scénario :

* Python 3.10+, bash, curl, pgrep, NVIDIA, limite déjà réglée à 200 W. La boucle refuse une autre limite et ne la modifie jamais.
* Bureau :1 disponible, OBS, Xvfb, xterm, nvitop, outils X11 et xdotool, ffmpeg et ffprobe. OBS prend brièvement le focus pour F9 et F8. La vidéo capture uniquement le bureau privé :190. Laisser libres :190 et le port local 18245.
* Docker rootless interne à Nestor avec python:3.12-alpine déjà chargée pour les cinq tests du code généré. Aucun montage du socket de l’hôte.

Chaque cycle affiche son journal job-….log. Les résultats restent dans bench/runs sous le runtime, avec un manifeste job-…/ready.json après succès. La première erreur arrête la boucle. Ctrl+C interrompt le cycle. Pour une exécution différée, utiliser le planificateur de la session graphique avec le même environnement. Exemple cron toutes les nuits à 2 h, adapter le chemin et vérifier les variables X11.

```cron
0 2 * * * cd /workspaces/benchmarks && python3 loop.py --cycles 1 >> "$HOME/benchmarks.log" 2>&1
```

## Hermes

```bash
python3 hermes_bench.py --samples 20
```

Mesure la médiane et le 95e percentile du temps de réponse de /api/status en direct et via le proxy interne. Vérifie la cohérence des paramètres d’authentification sans les journaliser. Ce scénario ne sollicite aucun modèle ni outil de l’agent.

## CI

Chaque push et pull request exécute les tests et une référence HTTP sur la boucle locale avec 10 requêtes de chauffe et 100 chronométrées. Aucun accès au lab pour ces tests. Résultats dans le résumé GitHub Actions.

Après intégration sur main, le lancement manuel permet de choisir hermes ou polystrata. Il exige un runner Linux dédié dans Nestor Full étiqueté nestor-full-gpu, un environnement protégé nestor-gpu et la variable de dépôt NESTOR_GPU_ENABLED=true. Réserver ce runner aux workflows de confiance, sans accès aux PR externes ni à la clé de publication. Les enregistrements restent dans Nestor.

## Publication depuis AI Assistant

Le client séparé récupère les deux passages via SSH et publie avec le seul compte ai-assistant. Garder la clé sur le poste de publication. Préparer un environnement Python avec paramiko 5 et OpenSSH. Fournir les variables suivantes dans la session, hors Git.

```bash
export POLY_SOURCE_ROOT=/workspaces/ai-nestor/.containers/nestor/benchmarks/poly-real
export POLY_GCS_BUCKET=moov-438615-europe-west1-public-images-web
export POLY_SSH_ALIAS=ai-nestor
export POLY_SFTP_HOST=files.vegito.app POLY_SFTP_PORT=23222
export POLY_CDN_BASE=https://images.vegito.app/vegito-app/benchmarks/
# Définir POLY_SFTP_IDENTITY (chemin de clé) et POLY_SFTP_HOST_SHA256
# (empreinte ED25519 du serveur vérifiée indépendamment).
python3 publication/publish_suite.py --job "$job"
# Après contrôle des deux enregistrements et de leur contenu public
python3 publication/publish_suite.py --job "$job" --publish-reviewed
```

Remplacer $job par l’identifiant job-… affiché pendant le cycle. Les seuls objets publiés sont les deux MP4, deux relevés GPU, deux JSON filtrés et la mise à jour de l’index. Le client vérifie les empreintes SFTP et HTTPS. Une réponse en cache peut retarder la validation du catalogue.

Un seul éditeur doit publier à la fois. Avec POLY_GCS_BUCKET, le client lit la génération courante dans le bucket public avant de fusionner le catalogue et après écriture. Si le CDN conserve une ancienne version, il affiche le lien de la génération vérifiée.
