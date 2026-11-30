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

## Jour 3 – Sécurité dans le pipeline (secrets, SAST, SCA)

## Jour 4 – DAST, non-régression, performance du pipeline
