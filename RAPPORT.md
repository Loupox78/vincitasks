# Rapport de TP – CI/CD M1

Nom(s) : Adam Pastre (Loupox78)
Dépôt : https://github.com/Loupox78/vincitasks

## Jour 1 – Contrôle des changements et premier pipeline

### Preuve du refus de push direct

Commande `git push` directement sur `main` → refus `GH013: Repository rule violations`
(« Changes must be made through a pull request »). Commit local ensuite annulé par `git reset --hard origin/main`.

![Refus du push direct](captures/refus-push.png)

### Pull Request « priorite »

Branche `feat/priorite-taches`, commits Conventional Commits (`feat:` puis `test:`),
3 tests ajoutés (défaut `normale`, `haute` acceptée, valeur invalide → 400),
revue par un binôme avec commentaire résolu avant approbation.

### Pipeline CI
- Durée totale du job : … s — dont `pip install` : … s
- Durée avant / après cache : (à compléter, étape 11)
- Analyse de l'échec volontaire : (à compléter, étape 9)

### Difficultés rencontrées
- Authentification SSH absente sur le Mac (`Permission denied (publickey)`) : création d'une clé ed25519 et ajout sur GitHub.
- Commande `python` introuvable sur macOS : utilisation de `python3` pour créer le venv.

## Jour 2 – Build, versionnement et déploiement continu

## Jour 3 – Sécurité dans le pipeline (secrets, SAST, SCA)

## Jour 4 – DAST, non-régression, performance du pipeline
