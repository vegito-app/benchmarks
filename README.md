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

## Scénarios et rapport local

Depuis la racine du dépôt dans Nestor Full, `make test` exécute les tests unitaires et la référence HTTP. `make hermes` chronomètre la Webapp et `make polystrata` lance les deux prises OBS.

`make suite` exécute les deux prises, interroge la Webapp puis teste les outils du registre Hermes avec le serveur à 4 096 tokens. Après arrêt du serveur, la suite démarre le même modèle avec un contexte de 65 536 tokens pour Hermes Agent. Le fichier de configuration initial reste intact.

| Scénario | Preuve recherchée |
| --- | --- |
| lookup | Appel de bench_lookup avec B7 puis restitution exacte du code aléatoire |
| chain | Transmission de ce code à bench_confirm puis restitution du reçu aléatoire |
| no_tool | Réponse JADE sans appel |

Les outils de test vivent en mémoire dans un profil temporaire. Un texte simulant un appel ne suffit pas. Les essais ne couvrent ni les outils système ni les services externes d’un profil utilisateur. Chaque modèle peut être testé sur son propre serveur local avec `BENCH_MODEL` et le script hermes_tools.py. La suite intégrée est calibrée pour Qwen4 UD-Q3_K_XL.

Le rapport HTML autonome est généré dans le dossier du job. Pour le reconstruire sans nouvelle inférence ni envoi, utiliser `make report JOB=job-…`. Conserver les fichiers du runtime. La commande `make publish JOB=job-…` depuis AI Assistant envoie les deux prises après validation.

## CI

Les PR et les push ordinaires exécutent les tests sur GitHub. Une PR ne déclenche aucun benchmark GPU. Après fusion sur main, sélectionner Benchmarks dans Actions puis hermes, polystrata ou suite. La variable NESTOR_GPU_ENABLED doit valoir true. Le lancement de validation avant fusion est réservé au push marqué [nestor] sur feat/polystrata-nestor.

Le runner nestor-full-benchmarks, étiquette nestor-full-gpu, est un conteneur séparé du Docker rootless interne. Il ne reçoit aucun volume, accès X11, clé de publication ni socket hôte. Son étape dépose un numéro de run et un nom de scénario. Le processus Nestor ci/worker.py vérifie avec GitHub la révision autorisée et le workflow avant de lancer une cible Make locale. Il n’exécute aucun fichier reçu du runner.

Pour une nouvelle installation, faire passer un jeton temporaire d’enregistrement du dépôt sur l’entrée standard de `bash ci/register.sh` dans Nestor Full. Pour mettre à jour le processus Nestor, arrêter le précédent après le dernier travail puis lancer `python3 -u ci/worker.py "$(git rev-parse HEAD)"` depuis un clone propre de la révision relue. Relancer ce processus après recréation de Nestor. Ne pas faire tourner plusieurs versions en parallèle. Le runner redémarre avec son moteur Docker tant que ses données sont conservées.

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

Pour automatiser une suite depuis AI Assistant, démarrer `python3 publication/wait_publish.py --run ID_GITHUB --sha SHA_COMPLET --publish` avec la révision relue. Le client attend que GitHub confirme la réussite et que la suite locale ait écrit son marqueur de fin. Il publie aussi le rapport HTML filtré des appels d’outils. Chaque commande suit une seule exécution. Sans `--publish`, aucune écriture SFTP.

### Campagne comparative

Dans Nestor Full, lancer `make campaign` ou choisir `campaign` dans Actions avec le worker épinglé au commit relu. Le runner attend au plus 90 minutes la présence des deux GGUF en deux parties sous `/workspaces/ai/huggingface` et des deux exécutables indiqués dans campaign.py. Préparer llama-server avec CUDA pour la carte locale et vérifier les sommes des modèles avant le lancement.

Le même serveur reste chargé à 65 536 tokens par configuration pour le test HTTP simple, la réservation puis sa répétition, le registre Hermes et l’agent. OBS tourne sur :1 et ne filme que les terminaux privés. Le test exige une limite de 200 W. La comparaison porte sur les moteurs avec leurs optimisations respectives. Un seul cycle ne suffit pas pour estimer la variabilité. Les contrôles de stock sont séquentiels, une erreur peut donc en affecter plusieurs. Les échecs fonctionnels restent visibles. Une erreur d’infrastructure bloque la publication.

Depuis la session de publication configurée, lancer `python3 publication/wait_publish.py --run NUMERO --sha COMMIT --publish`. Le catalogue campaign-job-….json est envoyé après contrôle des fichiers SFTP et HTTPS. Le site découvre les campagnes sans modifier index.json ni les archives.

Le résumé Actions pointe vers la campagne. Après publication, `make campaign-notes RUN=52117132595` affiche son Markdown. Sur la machine de publication connectée à GitHub, `make campaign-release RUN=52117132595` crée une release dédiée au commit mesuré, sans remplacer la dernière release logicielle. La commande refuse une campagne incomplète et ne modifie aucune release existante.

### Capture dans Nestor Full

Installer btop (thème flat-remix-light), nvtop avec l’option -P, nvitop, xterm et DejaVu Sans Mono. OBS reste sur :1 et enregistre uniquement le bureau privé 1600 × 900. En haut, btop affiche CPU, mémoire, swap, réseau et processus triés par charge CPU à gauche et nvitop affiche le GPU à droite avec un relevé de puissance agrandi. En bas apparaissent le code et les courbes nvtop. La vue compacte de btop montre le PID, le nom du programme, l’utilisateur abrégé, la mémoire et le CPU. Les listes GPU restent masquées.

Pour la RTX 2080 Ti avec le pilote 535 du lab et le toolkit 12.8, utiliser `-DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=75-real -DGGML_CUDA_COMPRESSION_MODE=none` à la configuration CMake. Le contrôle de placement des poids sur CUDA requiert le niveau de journalisation 4.

Une seule piste vidéo est encodée. Le lecteur propose les boutons « Horizontal » et « 4 cadrans » pour les prises marquées quad-v1. Le recadrage horizontal utilise les pixels de la piste principale et ne rajoute pas de détail.
