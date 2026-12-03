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

### Partie A · 1. Inventaire des secrets

Commandes : `gitleaks git -v` (historique complet) et `bandit -r app wsgi.py`.

| Fichier et ligne | Outil / règle | Vrai secret ou faux positif ? | Justification |
|---|---|---|---|
| `app/config.py:10` `STORAGE_SECRET_ACCESS_KEY` | gitleaks `generic-api-key` (commit `3470061`) + bandit **B105** | **Vrai secret** | Clé secrète de stockage de 40 caractères à forte entropie, utilisable directement pour accéder au service. |
| `app/config.py:9` `STORAGE_ACCESS_KEY_ID` | **Aucun** (ni gitleaks, ni bandit) | **Vrai secret non détecté (faux négatif)** | Identifiant de clé au format AWS (`AKIA…`). La règle gitleaks `aws-access-token` n'accepte que l'alphabet base32 (`A-Z2-7`) : la valeur contient `0` et `1`, elle ne correspond donc pas au motif. Bandit ne la signale pas car le nom ne contient ni `secret` ni `password`. |
| `app/config.py:8` `SECRET_KEY` | bandit **B105** uniquement | **Vrai secret** | Clé de signature Flask (sessions, cookies) : sa fuite permet de forger des sessions. gitleaks ne la détecte pas car la valeur, composée de mots, a une entropie trop faible. |

Autres alertes bandit (hors secrets, traitées en partie B) : **B608** injection SQL (`routes.py:68`), **B506** `yaml.load` non sûr (`routes.py:76`),
**B104** écoute sur toutes les interfaces (`wsgi.py:6`, avec `debug=True`).

**Les deux outils ne trouvent pas les mêmes choses**, car ils ne regardent pas la même chose :
- **gitleaks** analyse les **valeurs** (motifs connus de fournisseurs + entropie) dans **tout l'historique Git** : il trouve des secrets même supprimés du code, mais rate les valeurs « humaines » à faible entropie et les formats non standard ;
- **bandit** analyse l'**arbre syntaxique Python** du **code actuel** : il repère une chaîne affectée à une variable au nom suspect (`secret`, `password`, `token`…), sans voir l'historique, et il détecte aussi d'autres classes de vulnérabilités.

Aucun outil n'a trouvé les trois secrets : leur combinaison reste incomplète, d'où la nécessité de la revue humaine et de la prévention (pre-commit, push protection).

### Partie A · 2. Procédure de remédiation (si les secrets étaient réels)

1. **Révoquer et remplacer immédiatement** chaque secret, avant toute autre action (PSSI R1 : sous 24 h) : désactiver la clé de stockage
   chez le fournisseur et en émettre une nouvelle, générer une nouvelle `SECRET_KEY` (toutes les sessions existantes deviennent invalides).
   Supprimer le secret du code ne suffit pas : il reste dans l'historique, les clones, les forks et les caches.
2. **Stocker les nouveaux secrets dans le coffre** (secrets d'environnement GitHub, R7) et redéployer avec ces valeurs.
3. **Prévenir** : le RSSI (incident de sécurité, traçabilité), le responsable du service de stockage, l'équipe ; si des données personnelles ont pu
   être exposées, le DPO (évaluation d'une notification CNIL sous 72 h, RGPD art. 33).
4. **Rechercher un usage frauduleux** sur toute la période d'exposition (depuis le premier commit) : journaux d'accès du fournisseur
   (CloudTrail ou équivalent) filtrés par l'identifiant de clé, adresses IP et régions inhabituelles, volumes de lecture/écriture anormaux,
   ressources créées, facturation ; côté application, sessions créées ou signées de façon suspecte.
5. **Corriger la cause** : externaliser les secrets, ajouter gitleaks en CI et en pre-commit, activer la push protection.
6. **Documenter** l'incident (chronologie, impact, actions) et conserver les preuves (R10).

**Faut-il réécrire l'historique Git (git filter-repo / BFG) ?**
- *Avantages* : le secret disparaît du dépôt, les scanners ne le signalent plus, les futurs clones ne le contiennent pas.
- *Risques* : tous les SHA changent ; il faut un push forcé sur `main` (interdit par notre ruleset, donc à faire par dérogation tracée, R8) ;
  chaque membre doit re-cloner ; les PR, liens vers commits, tags signés et références dans les releases sont cassés.
- *Ce que cela ne résout pas* : le secret a **déjà** été exposé (dépôt public, forks, clones locaux, caches GitHub, journaux CI). La réécriture
  ne remplace **jamais** la révocation ; elle n'est qu'un nettoyage complémentaire.
- *Décision* : ici, **pas de réécriture**. Les secrets sont révoqués ; leurs empreintes sont déclarées dans `.gitleaksignore` avec la date de
  révocation, ce qui garde un historique traçable et respecte l'interdiction du push forcé.

### Partie A · 3. Externalisation des secrets

- `app/config.py` : chaque valeur en dur est remplacée par `os.environ.get("NOM", "")`.
- Secret d'environnement `SECRET_KEY` créé dans l'environnement **production** (coffre GitHub, chiffré, masqué dans les journaux).
- Passage au conteneur : `env: SECRET_KEY: ${{ secrets.SECRET_KEY }}` dans les jobs de déploiement en production et de rollback, puis
  `docker run ... -e SECRET_KEY` dans `scripts/deploy.sh` (la valeur n'apparaît jamais dans la ligne de commande ni dans le code).
- Les tests passent toujours (aucun test ne dépend de ces valeurs).

### Partie A · 4. gitleaks en CI et en pre-commit

Workflow `security.yml`, job **Secrets (gitleaks)**, avec `fetch-depth: 0` pour disposer de tout l'historique.

**Le job échoue-t-il alors que les secrets ont été retirés ?** Sur la PR #13, le job **Secrets (gitleaks)** est **vert**.
Ce n'est pas parce que le dépôt est sain : sur un évènement `pull_request`, `gitleaks-action` ne scanne que les **commits de la PR**, et le
secret se trouve dans le commit d'import initial `3470061`, hors de cette plage. En revanche, un scan de **tout l'historique** (`gitleaks git`
en local, ou le job lancé manuellement via `workflow_dispatch`) le retrouve toujours : retirer un secret du code ne le retire pas de
l'historique. C'est pourquoi le secret, révoqué, est déclaré dans `.gitleaksignore` par son empreinte, avec la date de révocation
(2026-12-02) : c'est une exception tracée et justifiée, pas un masquage, et un scan complet repasse au vert sans réécrire l'historique.

Hook pre-commit gitleaks : un commit contenant un faux jeton `ghp_…` est refusé avant même d'atteindre le dépôt.

![Commit refusé par pre-commit](captures/precommit-refus.png)

Côté GitHub, **Secret Protection** (secret scanning) et **Push protection** sont activées : GitHub analyse le dépôt en continu et refuse
un push contenant un secret reconnu, même si le hook pre-commit local n'est pas installé. Le secret `SECRET_KEY` est stocké comme
secret d'environnement de **production** (chiffré, jamais affiché) :

![Secret d'environnement](captures/secret-env.png)

### Partie A · 5. Durcissement des workflows

| Mesure | Application |
|---|---|
| `permissions: {}` au niveau du workflow | `ci.yml`, `cd.yml`, `rollback.yml`, `security.yml` ; droits accordés job par job (`contents: read` partout, `packages: write` pour la publication, `contents: write` uniquement pour la release). |
| `persist-credentials: false` | Sur tous les `actions/checkout` : aucun job ne pousse dans le dépôt, le jeton n'a pas à rester dans `.git/config`. |
| Épinglage par SHA complet | `actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683 # v4.2.2`, `actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065 # v5.6.0` : un tag peut être déplacé par un attaquant qui compromet l'action, un SHA est immuable. |
| Pas de `${{ github.event... }}` dans `run:` | Vérifié (aucune occurrence). Les valeurs dynamiques (digest, version, secrets) passent par `env:`, ce qui empêche l'injection de commande. |

### Partie A · 6. Dependabot

`.github/dependabot.yml` : écosystèmes `pip`, `github-actions` et `docker`, fréquence hebdomadaire. Dès la fusion, Dependabot a ouvert **11 PR** :

| Écosystème | PR ouvertes |
|---|---|
| pip (application) | #25 gunicorn 22.0.0 → 27.0.1, #24 werkzeug 3.0.3 → 3.1.9, #23 pyyaml 6.0.2 → 6.0.4, #19 requests 2.31.0 → 2.34.2 |
| pip (développement) | #22 ruff 0.7.4 → 0.17.6 |
| github-actions | #21 setup-buildx-action 3 → 4, #20 build-push-action 6 → 7, #18 gitleaks-action 2 → 3, #17 setup-python 5.6.0 → 7.1.0, #16 upload-artifact 4 → 7 |
| docker | #15 python 3.12-slim → 3.15-slim |

Analyse : les PR **pip** mettent à jour des composants livrés en production dont les versions sont anciennes (`requests` 2.31.0 et `werkzeug` 3.0.3
font l'objet de vulnérabilités publiées) : elles relèvent de la règle **R3** et sont prioritaires, chacune validée par la CI. Les **montées majeures**
(actions v4 à v7, `ruff` 0.17 qui peut ajouter des règles de lint, image Python 3.15) peuvent casser le pipeline : revue au cas par cas, pas de fusion en bloc.
La PR #17 montre que l'épinglage par SHA reste maintenable : Dependabot met à jour le SHA **et** le commentaire de version.
Aucune PR Dependabot n'a été fusionnée à ce stade, comme demandé.


## Jour 4 – DAST, non-régression, performance du pipeline

### 1. DAST avec OWASP ZAP (PSSI R9)

`dast.yml` se déclenche **après le workflow CD** (`workflow_run`, `types: [completed]`) et manuellement (`workflow_dispatch`). Le job ne
s'exécute que si le CD a réussi (`github.event.workflow_run.conclusion == 'success'`). Il construit l'image du commit déployé, la démarre sur le runner
(recette simulée, comme au jour 2), vérifie `/health`, crée une tâche, lance `zap-baseline.py` sur `/tasks` avec `zap-rules.tsv`, puis archive
`zap-rapport.html` et `zap-rapport.json` (`if: always()`, conservés **90 jours** : PSSI R10). Droits du job : `contents: read` uniquement.

**Preuve avant / après** : un scan a été lancé (`workflow_dispatch`) sur une branche de test `test/dast-sans-entetes`, identique à `main` mais
**sans les en-têtes de sécurité**, puis sur le code corrigé, déployé automatiquement après le CD.

| Scan | Résultat ZAP | Job |
|---|---|---|
| Sans en-têtes (exécution `47086551353`) | `FAIL-NEW: 1  WARN-NEW: 3  IGNORE: 1  PASS: 63` | **Échec** : `X-Content-Type-Options Header Missing [10021]` |
| Code corrigé, après le CD (exécution `47086120101`, 1 min 31 s) | `FAIL-NEW: 0  WARN-NEW: 1  IGNORE: 1  PASS: 66` | **Succès** ; reste `CSP: Failure to Define Directive with No Fallback [10055]` |
| Après correction de la CSP (exécution `47093630963`, après le CD de la PR #26) | `FAIL-NEW: 0  WARN-NEW: 0  IGNORE: 1  PASS: 67` | **Succès** : plus aucune alerte |

Décisions par alerte (fichier `zap-rules.tsv`, ajusté par rapport au fichier fourni) :

| Règle ZAP | Risque ZAP | Décision | Justification (lien PSSI) |
|---|---|---|---|
| 10021 · X-Content-Type-Options manquant | Faible | **FAIL** | Sans `nosniff`, un navigateur peut réinterpréter une réponse JSON comme script (XSS par confusion de type). Correctif trivial et sans effet de bord : on le rend bloquant pour éviter toute régression. |
| 10038 · Content-Security-Policy absente | **Moyen** | **FAIL** *(WARN dans le fichier fourni)* | ZAP la classe en sévérité **moyenne** : la règle **R4** impose que les anomalies moyennes ou supérieures soient **bloquantes**. L'en-tête est en place, le passer en FAIL empêche qu'il disparaisse. |
| 10055 · CSP sans directive de repli | **Moyen** | **FAIL** | Apparue après l'ajout de la CSP : `frame-ancestors`, `form-action` et `base-uri` ne héritent pas de `default-src`. Sévérité moyenne, donc bloquante (R4) ; corrigée en ajoutant `form-action 'none'; base-uri 'none'`. |
| 10063 · Permissions-Policy absente | Faible | **WARN** | Une API JSON n'utilise ni caméra ni géolocalisation : risque faible, non bloquant selon R4. L'en-tête est tout de même ajouté (défense en profondeur). |
| 90004 · Cross-Origin-Resource-Policy absente | Faible | **WARN** | Limite la lecture de nos réponses par d'autres origines ; risque faible, non bloquant. Corrigé (`same-origin`). |
| 10049 · Contenu stockable / non stockable | Informatif | **IGNORE** | Sans `no-store`, ZAP signale un contenu mis en cache ; avec `no-store`, il signale l'inverse. C'est une **information**, pas une faille : le comportement voulu (`no-store`, pas de données métier en cache) est assuré et vérifié par le test de non-régression. |

### 2. Correctifs et test de non-régression

Fonction `@app.after_request` dans `app/__init__.py` : `X-Content-Type-Options: nosniff`, `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'`,
`Cache-Control: no-store`, ainsi que `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cross-Origin-Resource-Policy: same-origin` et `Permissions-Policy`.
Le hook s'applique à **toutes** les réponses, y compris les erreurs 404.

`tests/test_en_tetes.py` vérifie les trois en-têtes obligatoires sur 7 routes (dont une tâche inexistante et une route inconnue), sur une création, et les directives CSP sans repli (alerte 10055) :
c'est le **test de non-régression du DAST**. Il s'exécute en quelques millisecondes à chaque PR, alors que le scan ZAP ne tourne qu'après le déploiement.
Une régression sur les en-têtes est donc détectée **avant** la fusion.

### 3. IAST pédagogique

**Fonctionnement** : la fixture remplace `get_db()` par une sonde qui enveloppe la connexion SQLite et intercepte chaque `execute()` (le **puits instrumenté**).
Les requêtes de test envoient un **marqueur** (`ZZTAINTZZ`) dans les entrées utilisateur. Si ce marqueur se retrouve **dans le texte SQL** et non dans les
paramètres liés, la donnée a suivi un **flux** direct de l'entrée jusqu'à la requête sans paramétrage : une injection est possible, et le test échoue.

**Échec sur le code de départ** :

```
E   Left contains one more item: "SELECT * FROM tasks WHERE title LIKE '%ZZTAINTZZ%'"
FAILED tests/test_iast.py::test_aucune_entree_utilisateur_dans_le_sql[get-/tasks/search?q=ZZTAINTZZ-None]
1 failed, 2 passed
```

**Succès sur le code corrigé** (requête paramétrée `LIKE ?` dans `/tasks/search`) :

```
test_aucune_entree_utilisateur_dans_le_sql[post-/tasks-corps0] PASSED
test_aucune_entree_utilisateur_dans_le_sql[get-/tasks/search?q=ZZTAINTZZ-None] PASSED
test_aucune_entree_utilisateur_dans_le_sql[post-/tasks/import-- ZZTAINTZZ\n] PASSED
3 passed
```

Corrections associées : `yaml.load(..., Loader=yaml.Loader)` remplacé par `yaml.safe_load` (désérialisation non sûre, bandit B506), et serveur de
développement de `wsgi.py` limité à `127.0.0.1` sans mode debug par défaut (B104). Bandit ne remonte plus aucune anomalie.

**Ce que ce test ne peut pas détecter** :
- **la désérialisation YAML non sûre** (`yaml.load`) : le test passait déjà sur `/tasks/import` avec le code vulnérable, car le titre importé est ensuite inséré
  avec une requête paramétrée. Le seul puits instrumenté est `execute()` : un objet Python malveillant instancié par `yaml.load` ne passe jamais par lui ;
- **les secrets en dur, les en-têtes HTTP manquants, les droits d'accès** (aucune authentification) ou une XSS : ce ne sont pas des flux vers le SQL ;
- **les chemins non exercés** : un IAST ne voit que le code réellement exécuté par les tests ; une route sans test n'est pas analysée ;
- **l'injection de second ordre** ou une concaténation qui ne recopie pas le marqueur à l'identique (encodage, troncature).

### 4. Performance du pipeline

Optimisations appliquées :

| Optimisation | Où | Effet attendu |
|---|---|---|
| `timeout-minutes` | les 9 jobs (10 à 15 min) | Un job bloqué ne consomme plus 6 h de runner par défaut ; échec rapide et visible. |
| `concurrency` + `cancel-in-progress` | Security, DAST (CI déjà fait au jour 1) | Une exécution devenue obsolète est annulée dès qu'un nouveau commit arrive. |
| Scan gitleaks complet **planifié la nuit** | Security (`schedule`) | Le scan de tout l'historique ne ralentit plus les PR, qui ne scannent que leurs commits. |
| `paths-ignore` (`**.md`, `captures/**`) | CI et CD, **sur push uniquement** | Un commit de documentation ne reconstruit et ne redéploie plus l'image. |
| Cache des couches Docker `type=gha` | CD (en place depuis le jour 2) | Rebuild avec 44 % des étapes servies par le cache. |

**Choix important** : `paths-ignore` n'est **pas** appliqué aux `pull_request` de la CI. Les checks CI sont obligatoires dans le ruleset : un workflow
ignoré ne rapporte jamais de statut, et la PR resterait bloquée indéfiniment en « Expected — Waiting for status to be reported ».

Mesures sur `main` (durée du workflow ; pour le CD, somme des jobs, **hors attente d'approbation** humaine) :

| Workflow | Durée avant | Optimisation | Durée après |
|---|---|---|---|
| CI | 33 s (médiane de 9 exécutions) | `timeout-minutes`, `paths-ignore` sur push | 31 s |
| Security | 15 s | `concurrency`, `timeout-minutes`, scan complet déplacé la nuit | 10 s |
| CD | 57 s (build 28 s + recette 14 s + production 15 s) | `timeout-minutes`, `paths-ignore`, cache `type=gha` (déjà actif) | 54 s (29 + 10 + 15 s) ; **0 s** pour un commit de documentation |
| DAST | — (nouveau) | `concurrency`, `timeout-minutes` | 1 min 31 s (scan ZAP 1 min 23 s) |

**Analyse honnête** : sur un changement de code, les gains sont faibles (de 2 à 5 s), car le pipeline était déjà court et le cache Docker actif
depuis le jour 2. Les optimisations agissent surtout sur les **cas défavorables** : un commit de documentation ne déclenche plus ni CI ni CD sur `main`
(environ 1 min 30 s de runner et une approbation de production économisées), un job bloqué s'arrête au bout de 10 à 15 min au lieu de 6 h, une rafale de
pushs n'exécute que le dernier, et le scan complet de l'historique n'allonge plus les PR. Le poste le plus long reste l'**attente d'approbation humaine**
en production, que ces optimisations ne touchent pas, et le DAST (1 min 31 s), qui pourrait n'être lancé que sur les tags de version.

### 5. Indicateurs DORA et SLO

Sortie de `python scripts/dora.py --jours 7` (3 décembre 2026) :

```
=== Indicateurs DORA sur 7 jours ===
Fréquence de déploiement : 6, soit 0.86 par jour
Délai de mise en production : médiane 3.6 min
Taux d'échec des changements : 17 % (1 rollback(s))
Temps de restauration (rollback) : médiane 1.1 min

=== Performance de la CI (24 exécutions) ===
Durée médiane : 0.55 min, p95 : 0.8 min
Taux de succès : 83 %
SLO 95 % des CI < 10 min : respecté
```

**Critique des hypothèses** :
- **« Un déploiement = une exécution CD réussie »** : le CD se déclenche aussi sur les tags, donc une même version compte deux fois (fusion puis tag v1.0.0, v1.1.0).
  Un CD réussi ne prouve pas non plus que la production a changé. Il faudrait compter les **déploiements effectifs** de l'environnement production (API Deployments de GitHub).
- **« Un échec = un CD en échec ou un rollback »** : un CD qui échoue au build n'a rien cassé en production (ce n'est pas un échec de *changement*). À l'inverse,
  un bug découvert en production et corrigé par un *hotfix* sans rollback n'est pas compté. Le taux de 17 % repose sur **un rollback simulé** pour l'exercice.
- **Délai de mise en production = commit → fin du CD** : il inclut l'attente d'approbation, mais ignore le temps de revue de la PR. DORA mesure normalement du
  **premier commit** de la PR à la production ; ici le commit de fusion est très récent, ce qui raccourcit artificiellement le délai.
- **Temps de restauration = durée du workflow de rollback** : il omet le temps de **détection** et de **décision**, souvent le plus long dans un vrai incident.
- **Échantillon** : 7 jours de TP et une seule personne, sans trafic réel. Les chiffres (déploiement plusieurs fois par jour, restauration en une minute)
  correspondraient à une équipe « elite » DORA, mais ne sont pas représentatifs.

**Pour une vraie équipe** : compter les déploiements de l'environnement production, relier les échecs aux incidents réels (outil de ticketing, supervision),
mesurer la restauration depuis l'**alerte** jusqu'au retour du service, calculer le délai depuis le premier commit de la PR, et suivre les tendances sur 30 à 90 jours.
Le SLO « 95 % des CI en moins de 10 min » est respecté (p95 = 0,8 min) : il est trop lâche pour ce projet, un objectif de 2 min serait plus utile.

### 6. Analyse de cause d'un échec réel

**Symptôme** : le 30 novembre, workflow **CI**, job **test**, étape `Run pytest`, exécution `46436464143` sur la branche `ci/premier-pipeline`,
commit `ff7f1e2 Reapply "test: casse volontaire de test_health"`. Message : `AssertionError: assert 'ok' == 'ko'`. La PR #5 est restée rouge alors que
l'on pensait avoir annulé la casse volontaire de l'étape 9.

![Exécution en échec](captures/run-echec.png)

**Composant défaillant** : la **configuration du dépôt** (contenu de la branche), suite à une erreur de manipulation Git ; ni le code applicatif, ni l'outil de CI.

**Cinq pourquoi** :
1. *Pourquoi la CI est-elle rouge ?* Parce que `test_health` attend `"ko"` alors que l'API renvoie `"ok"`.
2. *Pourquoi le test attend-il encore `"ko"` ?* Parce que le dernier commit de la branche, « Reapply », a réintroduit la modification volontairement cassée.
3. *Pourquoi un commit « Reapply » ?* Parce que `git revert HEAD` a été exécuté **deux fois** : la seconde fois, `HEAD` désignait le commit de revert, qui a donc été annulé.
4. *Pourquoi la commande a-t-elle pu être relancée sans effet visible ?* Parce que `git revert HEAD` n'est **pas idempotent** : il vise le dernier commit, quel qu'il soit,
   et l'état de la branche n'a pas été vérifié (`git log`) entre les deux exécutions.
5. *Pourquoi l'erreur n'a-t-elle été découverte qu'après le push, en CI ?* Parce qu'**aucun contrôle local** ne lançait les tests avant le push : la CI était le premier
   et le seul filet de sécurité.

**Cause principale** : une commande non idempotente appliquée sans vérifier l'état de la branche, et **l'absence de contrôle avant le push**.

**Correction appliquée** : un nouveau `git revert` (commit `56df6b5`) plutôt qu'un push forcé, pour garder l'historique traçable ; la CI est repassée au vert.

**Contrôle ajouté** :
- un hook **pre-push** dans `.pre-commit-config.yaml` qui exécute `pytest` : un push dont les tests échouent est refusé en local, en quelques secondes,
  au lieu d'être découvert 18 s plus tard en CI (activation : `pre-commit install --hook-type pre-push`) ;
- une règle d'équipe : toujours cibler un SHA explicite (`git revert <sha>`) plutôt que `HEAD`, après un `git log --oneline` ;
- la protection de `main` (jour 1) garantissait déjà que l'erreur ne pouvait pas atteindre la production : elle a été contenue dans la PR.
