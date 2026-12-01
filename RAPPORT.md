# Rapport de TP – CI/CD M1

Nom(s) : Adam Pastre (Loupox78) — relecteurs / code owners : Mems932, ERM-ops
Dépôt : https://github.com/Loupox78/vincitasks

![CI](https://github.com/Loupox78/vincitasks/actions/workflows/ci.yml/badge.svg)

## Jour 1 – Contrôle des changements et premier pipeline

### 1. Règles de protection de `main` (ruleset `protection-main`)

| Règle | Risque couvert |
|---|---|
| Ruleset **Active** sur la branche par défaut | Sans statut Active, les règles existent mais ne s'appliquent pas. |
| Restrict deletions | Empêche la suppression accidentelle ou malveillante de la branche de production et de son historique. |
| Block force pushes | Empêche la réécriture de l'historique partagé (perte de commits, effacement de traces d'audit). |
| Require a pull request (1 approbation) | Tout changement est relu par un autre membre : fin des pushs directs non testés à l'origine des 2 incidents. |
| Dismiss stale approvals | Un commit poussé après l'approbation doit être relu : on ne fusionne pas du code que personne n'a vu. |
| Require review from Code Owners | Les fichiers sensibles (notamment `.github/workflows/`) ne changent qu'avec l'accord de leurs responsables. |
| Require conversation resolution | Aucune remarque de revue ne peut être ignorée avant la fusion. |
| Require status checks : `Lint (ruff)`, `Tests (Python 3.11)`, `Tests (Python 3.12)` | Du code qui casse le style ou les tests ne peut pas atteindre `main`. |
| Require branches up to date | Les checks sont rejoués sur le code tel qu'il sera après fusion : évite les régressions d'intégration entre deux PR vertes. |
| Bypass list **vide** | Personne, administrateur compris, ne peut contourner les règles. |

Fichiers de contribution : `.github/CODEOWNERS` (revue automatique demandée aux code owners) et
`.github/pull_request_template.md` (Pourquoi / Quoi / Comment tester / Impact sécurité), utilisé sur toutes les PR.

La revue obligatoire bloque bien la fusion tant qu'un code owner n'a pas approuvé, même avec la CI au vert :

![PR bloquée en attente de revue code owner](captures/pr-vert.png)

### 2. Preuve du refus de push direct

`git push` directement sur `main` → refus `GH013: Repository rule violations`
(« Changes must be made through a pull request »). Commit local annulé ensuite par `git reset --hard origin/main`.

![Refus du push direct](captures/refus-push.png)

### 3. Pull Request « priorite »

Branche `feat/priorite-taches`, commits Conventional Commits (`feat: ajout du champ priorite`, puis `test: ...`).
Colonne `priority TEXT NOT NULL DEFAULT 'normale'`, validation des valeurs `basse` / `normale` / `haute` (sinon 400),
champ `priorite` renvoyé par l'API. 3 tests ajoutés : priorité par défaut, priorité `haute` acceptée, priorité invalide refusée.
Revue par un code owner avec commentaire résolu avant approbation.

### 4. Premier pipeline (TP 1B)

Workflow initial : un seul job `test` (checkout → setup-python 3.12 → pip install → ruff → pytest), `permissions: contents: read`.

![Workflow initial](captures/workflow-v1.png)

| Mesure (exécution #1) | Valeur |
|---|---|
| Durée totale de l'exécution | 13 s |
| Durée du job `test` | 9 s |
| Étape `pip install` | 3 s |

Les 4 s d'écart entre la durée totale et celle du job correspondent à la mise en file d'attente et au démarrage du runner GitHub : ce temps est incompressible et aucun cache ne le réduit.

![Exécution #1](captures/run-v1.png)

### 5. Analyse de l'échec volontaire

`test_health` modifié pour attendre `"status" == "ko"`. La PR passe au rouge, et les logs indiquent précisément :

```
>       assert resp.get_json()["status"] == "ko"
E       AssertionError: assert 'ok' == 'ko'
FAILED tests/test_tasks.py::test_health - AssertionError: assert 'ok' == 'ko'
Error: Process completed with exit code 1.
```

C'est le **code de sortie 1** de pytest qui fait échouer l'étape, donc le job, puis le statut de la PR.

![Logs de l'échec](captures/echec-test.png)
![Exécution en échec](captures/run-echec.png)

**Délai entre le push et la détection de l'échec : 18 s.**
Ce délai court est essentiel pour l'équipe : le développeur est encore dans le contexte de sa modification, la correction prend
quelques minutes, et le code cassé n'atteint jamais `main`. Plus le retour est lent, plus on empile d'autres commits par-dessus et
plus l'erreur est coûteuse à isoler. Sans CI, l'erreur aurait été découverte en production, comme lors des deux incidents du mois dernier.
On note aussi que le job a duré 18 s contre 9 s au premier passage, pour un pytest de 0,08 s : les runners partagés ont une
durée variable, il faut donc comparer plusieurs mesures plutôt qu'une seule.

Retour au vert par `git revert` (jamais de push forcé).

### 6. Pipeline industrialisé (TP 1C)

- Job `lint` (« Lint (ruff) »), puis job `test` qui en dépend (`needs: lint`) : on ne lance pas les tests si le style est déjà KO.
- Matrice Python **3.11 / 3.12** avec `fail-fast: false` : on garantit le fonctionnement sur les deux versions, et l'échec de l'une n'interrompt pas l'autre.
- Rapport JUnit archivé avec `actions/upload-artifact@v4` et `if: always()` : il est disponible même (et surtout) en cas d'échec.
- `permissions: contents: read` : principe du moindre privilège pour le jeton `GITHUB_TOKEN`.
- `concurrency` avec `cancel-in-progress: true` : une exécution devenue obsolète est annulée dès qu'un nouveau commit arrive.
- `workflow_dispatch` : relance manuelle possible.

![Graphe des jobs](captures/jobs-matrice.png)

Exécution #6 : 46 s au total (Lint 16 s, puis Tests 3.11 22 s et Tests 3.12 9 s en parallèle). Le pipeline est plus long qu'avec un
seul job, car chaque job démarre sa propre VM et refait checkout, setup-python et pip install. C'est le prix d'un retour séparé
(style / tests) et d'une couverture multi-versions.

Les artefacts sont identifiés par une empreinte **sha256**, ce qui garantit l'intégrité du rapport archivé :

![Artefacts JUnit](captures/artefacts.png)

### 7. Cache pip : mesures et analyse

| Étape `pip install` (Tests Python 3.12) | Sans cache | Cache – 1er passage (#7) | Cache – 2e passage (#7, attempt 2) |
|---|---|---|---|
| Durée | 3 s | 3 s | … s |

![Cache – 1er passage](captures/cache-1.png)

Analyse :
- **Le cache a été utilisé dès le premier passage.** Le log indique `Cache hit occurred on the primary key ... not saving cache`.
  La clé est construite à partir de l'OS, de la version de Python et du hash SHA-256 de `requirements-dev.txt`. Or le job `Lint`, qui
  s'exécute avant, utilise lui aussi Python 3.12 et le même fichier : il a créé le cache, réutilisé ensuite par `Tests (Python 3.12)`.
- **Le gain est nul ici.** Le cache de `setup-python` ne conserve que les fichiers téléchargés (`~/.cache/pip`), pas les paquets
  installés. Une quinzaine de petits paquets se téléchargent en moins d'une seconde sur le réseau de GitHub : les 3 s restantes
  sont dues à la résolution et à l'installation, que ce cache ne supprime pas.
- **Pour un gain réel**, il faudrait mettre en cache tout l'environnement virtuel (`actions/cache` sur `.venv`), ou utiliser un
  installeur plus rapide (`uv`). Le cache pip devient rentable avec des dépendances lourdes (numpy, pandas, paquets à compiler).
- Toute modification de `requirements-dev.txt` change le hash, donc invalide automatiquement le cache : on ne risque pas
  d'utiliser des dépendances périmées.

### 8. Checks obligatoires et blocage d'une PR en échec

Les 3 checks sont déclarés obligatoires dans le ruleset, avec « Require branches to be up to date before merging » :

![Checks obligatoires](captures/status-checks.png)

PR #6 (test cassé volontairement) : **la PR est approuvée par un code owner et pourtant la fusion reste bloquée**
(« Merging is blocked due to failing merge requirements »), car les 2 checks de tests marqués *Required* sont en échec.
La revue humaine ne suffit plus : la CI a le dernier mot. La PR a ensuite été fermée sans être fusionnée.

![Fusion bloquée](captures/merge-bloque.png)

### 9. Badge et annulation des exécutions obsolètes

Deux pushs rapprochés sur la PR #7 : l'exécution #10 a été **annulée** automatiquement au profit de la #11
(groupe de concurrence `ci-<ref>`). On économise les minutes de runner et on n'attend jamais le résultat d'un commit déjà dépassé.

![Concurrency](captures/concurrency.png)

![Badge CI](captures/badge.png)

### 10. Difficultés rencontrées

- **Authentification SSH** absente sur le Mac (`Permission denied (publickey)`) : création d'une clé ed25519, ajout au trousseau et sur GitHub.
- **`python` introuvable** sur macOS : utilisation de `python3` pour créer le venv.
- **CODEOWNERS bloquant** : `/.github/workflows/` n'avait que l'auteur comme propriétaire. GitHub n'autorisant pas l'auteur
  à approuver sa propre PR, la PR CI ne pouvait jamais être fusionnée. Correction préalable par une PR dédiée, qui ajoute les
  binômes comme code owners des workflows (GitHub lit le CODEOWNERS de la branche cible).
- **Double `git revert HEAD`** : le second a annulé le premier (« Reapply ») et la PR est restée rouge. Diagnostic avec
  `git log --oneline`, correction par un nouveau revert plutôt qu'un push forcé, pour garder un historique traçable.
- **Avertissement `Node.js 20 is deprecated`** sur `actions/checkout@v4` et `actions/setup-python@v5` : il faudra passer à des
  versions plus récentes de ces actions. La chaîne CI elle-même doit être maintenue (lien avec la supply chain, Jour 3).

## Jour 2 – Build, versionnement et déploiement continu

### 1. Dockerfile

| Exigence | Mise en œuvre |
|---|---|
| Multi-stage | Étape `build` : `pip install --prefix=/install` ; l'image finale ne fait que `COPY --from=build /install /usr/local` (pip et fichiers temporaires restent dans l'étape de build). |
| Image de base | `python:3.12-slim` pour les deux étapes. |
| Non root | Utilisateur `vincitasks`, **UID 10001**, `USER 10001`. |
| Serveur | `gunicorn -b 0.0.0.0:8000 wsgi:app`. |
| Version | `ARG APP_VERSION` recopié dans `ENV APP_VERSION`, renvoyé par `/health`. |
| Base de données | `VINCITASKS_DB=/tmp/vincitasks.db` (seul répertoire inscriptible pour l'utilisateur non root). |
| HEALTHCHECK | Appel de `/health` en Python (l'image slim ne contient pas `curl`). |
| Cache des couches | `requirements.txt` copié et installé **avant** le code ; `ARG APP_VERSION` placé en fin de fichier pour qu'un changement de version n'invalide pas la couche des dépendances. |

`.dockerignore` : `.git`, `.github`, `.venv`, `tests`, `*.db`, caches Python, captures et rapport (contexte de build réduit, aucun fichier inutile ou sensible dans l'image).

### 2. Tailles d'images

| Image | Base | Taille sur disque | Taille compressée (téléchargée) |
|---|---|---|---|
| `vincitasks:local` | `python:3.12-slim` | **222 Mo** | **47,6 Mo** |
| `vincitasks:full` | `python:3.12` | **1,62 Go** | **405 Mo** |

![Comparaison des tailles](captures/docker-tailles.png)

L'image slim est environ **7 fois plus petite** sur disque et **8,5 fois plus légère** à télécharger. La base complète embarque une Debian
avec compilateurs, en-têtes et outils de build inutiles à l'exécution. Gains : déploiement et retour arrière plus rapides (moins de données
à tirer), stockage réduit dans le registre et surtout **surface d'attaque réduite** (moins de paquets, donc moins de CVE à corriger).

### 3. Publication de l'image (`cd.yml`, job `image`)

- Déclenché sur push dans `main` et sur les tags `v*.*.*`.
- `permissions: {}` au niveau du workflow, puis **par job** : `image` → `contents: read` + `packages: write` uniquement.
- Buildx (`docker/setup-buildx-action@v3`), connexion à `ghcr.io` avec `secrets.GITHUB_TOKEN` : **aucun secret en clair**.
- Tags calculés par `docker/metadata-action@v5` : `type=sha` et `type=semver,pattern={{version}}` (`latest` ajouté automatiquement sur une version semver).
- `docker/build-push-action@v6` avec `APP_VERSION=${{ steps.meta.outputs.version }}` et le cache `type=gha,mode=max`
  (lors d'un rebuild, 44 % des étapes ont été servies par le cache, build en 7 s).
- `concurrency` avec `cancel-in-progress: false` : contrairement à la CI, on n'annule jamais une publication ou un déploiement en cours.

![Exécution CD](captures/cd-run.png)

### 4. Version 1.0.0 : tag et digest

Digest de l'image `1.0.0` : **`sha256:6370e9e653361e98a8e91a14c049a77128342e5ad57de7ebb2a199196fe23b5e`**

Les tags `latest`, `1.0.0` et `sha-46eac9a` pointent tous vers ce même digest : le tag `v1.0.0` a été posé sur le commit déjà construit,
l'image est donc identique et porte simplement trois étiquettes.

![Package GHCR](captures/package-tags.png)

**Tag ou digest ?** Un tag est une étiquette lisible mais **mobile** : on peut la faire pointer vers une autre image en repoussant le même tag.
Un digest est l'empreinte SHA-256 du contenu de l'image : il est **immuable**, donc déployer par digest garantit que l'image exécutée
est exactement celle qui a été construite, testée et approuvée.

### 5. Environnements et déploiement continu

| Environnement | Protection | Branches / tags autorisés |
|---|---|---|
| `recette` | Aucune (déploiement automatique) | `main`, `v*` |
| `production` | **Required reviewer** (Mems932), **Prevent self-review**, pas de contournement administrateur | `main`, `v*` |

![Environnement production](captures/env-production.png)

Chaîne : `image` → `deploy-recette` → `deploy-production`.

- Le job `image` expose deux sorties : `version` et `image` = `ghcr.io/loupox78/vincitasks@<digest>` (référence immuable).
- Les jobs de déploiement n'ont que `contents: read` + `packages: read`, se connectent à GHCR, **déploient par digest**
  (`scripts/deploy.sh`) puis lancent `scripts/smoke-test.sh`, qui vérifie que `/health` répond **avec la version attendue**
  (un conteneur qui répond avec une autre version fait échouer le déploiement).
- Les sorties sont passées aux scripts par variables d'environnement (`env:`) et non interpolées dans le shell, pour éviter toute injection de commande.
- `.gitattributes` (`*.sh text eol=lf`) garantit des fins de ligne Unix pour les scripts.

![Pipeline CD](captures/cd-pipeline.png)

La production attend l'approbation d'un relecteur ; l'auteur ne peut pas s'auto-approuver :

![Attente d'approbation](captures/attente-approbation.png)

Après approbation par Mems932, le job écrit un résumé (image par digest, version, commit, auteur, date) :

![Résumé de déploiement](captures/resume-deploiement.png)

### 6. Release v1.1.0 et justification semver

Job `release` : uniquement sur les tags (`if: startsWith(github.ref, 'refs/tags/v')`), après la production, seul job à disposer de
`contents: write`. Il exécute `gh release create "$GITHUB_REF_NAME" --generate-notes --verify-tag`.

![Job release](captures/release-job.png)

**Pourquoi un incrément mineur (1.0.0 → 1.1.0) ?** Selon le versionnement sémantique (MAJEUR.MINEUR.CORRECTIF), on incrémente le MINEUR
pour une **nouvelle fonctionnalité rétrocompatible**. Le champ `priorite` est une fonctionnalité nouvelle, mais **optionnelle** : il a une valeur par
défaut (`normale`), un client existant qui crée une tâche sans ce champ fonctionne exactement comme avant, et le champ ajouté dans les réponses
ne casse pas les clients qui l'ignorent. Ce n'est pas un correctif (pas de bug corrigé) ni une rupture de contrat (pas de MAJEUR).

### 7. Retour arrière et exercice d'incident

`rollback.yml` : `workflow_dispatch` avec une entrée `version` obligatoire, exécuté dans l'environnement **production** (donc avec approbation).
Il valide d'abord le format `X.Y.Z` de l'entrée, tire `ghcr.io/loupox78/vincitasks:<version>` en échouant explicitement si l'image n'existe pas,
résout son digest, déploie **par digest** puis lance le test de fumée avec cette version.

Scénario : la 1.1.0 est déclarée défectueuse, retour à la 1.0.0.

| Jalon | Heure (Paris) |
|---|---|
| Décision et déclenchement du rollback* | ≈ 15:11:02 |
| Approbation production (Mems932) | ≈ 15:11:51 |
| Test de fumée réussi | **15:12:09** |
| **Temps de restauration mesuré** | **≈ 1 min 07 s** |

\* L'heure exacte de la décision n'a pas été notée ; l'heure de déclenchement du workflow (horodatée par GitHub) est utilisée comme
référence, le rollback ayant été lancé immédiatement après la décision. Le temps réel est donc très légèrement supérieur.

Le digest restauré (`sha256:6370e9e6…`) est **identique** à celui de la 1.0.0 relevé au §4 : le retour arrière redéploie l'image d'origine,
au bit près, et non une reconstruction.

![Rollback](captures/rollback.png)

Analyse : sur 1 min 07 s, le job lui-même ne dure que **18 s** ; environ **49 s** sont passées à attendre l'approbation humaine.

**Deux pistes pour réduire le temps de restauration :**
1. **Réduire l'attente d'approbation**, poste le plus coûteux : plusieurs approbateurs d'astreinte, ou un environnement dédié au rollback avec
   une règle allégée (la version ciblée a déjà été validée en production), tout en gardant la traçabilité.
2. **Raccourcir le déploiement** : conserver les images précédentes en cache sur la cible (pas de `docker pull`), ou passer à un déploiement
   blue/green où l'ancienne version reste démarrée et où le rollback se réduit à une bascule de trafic ; le test de fumée peut aussi interroger
   `/health` plus fréquemment que toutes les 2 s.

### 8. Difficultés rencontrées

- **Remote Git en minuscules** (`loupox78`) : GitHub redirigeait avec un avertissement « This repository moved » ; corrigé avec `git remote set-url`.
- **« Allow administrators to bypass »** coché par défaut sur l'environnement production : décoché, sinon l'administrateur pouvait déployer sans approbation.
- **Comparaison slim / complète** : réalisée sans modifier le Dockerfile, en substituant la base à la volée (`sed ... | docker build -f -`).

## Jour 3 – Sécurité dans le pipeline (secrets, SAST, SCA)

## Jour 4 – DAST, non-régression, performance du pipeline
