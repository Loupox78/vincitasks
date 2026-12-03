#!/usr/bin/env python3
"""Calcule des indicateurs DORA et de performance du pipeline à partir de GitHub Actions.

Prérequis : GitHub CLI authentifiée (gh auth login), exécuté à la racine du dépôt.
Usage : python scripts/dora.py [--jours 7]

Hypothèses (à discuter dans le rapport) :
- un déploiement = une exécution réussie du workflow « CD » (production approuvée incluse) ;
- un échec de changement = une exécution « CD » en échec, ou un « Rollback production » ;
- temps de restauration = durée entre le début d'un rollback et sa fin réussie ;
- délai de mise en production = date du commit -> fin de l'exécution CD réussie.
"""

import argparse
import json
import statistics
import subprocess
from datetime import datetime, timedelta, timezone

CHAMPS = "databaseId,workflowName,conclusion,status,createdAt,updatedAt,headSha,event"


def gh(*args):
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def date(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def executions(workflow, limite=200):
    sortie = gh("run", "list", "--workflow", workflow, "--limit", str(limite), "--json", CHAMPS)
    return [r for r in json.loads(sortie) if r["status"] == "completed"]


def date_commit(sha):
    return date(
        gh(
            "api", f"repos/{{owner}}/{{repo}}/commits/{sha}", "--jq", ".commit.committer.date"
        ).strip()
    )


def minutes(delta):
    return round(delta.total_seconds() / 60, 1)


def percentile(valeurs, p):
    valeurs = sorted(valeurs)
    if not valeurs:
        return None
    k = max(0, min(len(valeurs) - 1, round(p / 100 * len(valeurs) + 0.5) - 1))
    return valeurs[k]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--jours", type=int, default=7)
    jours = parser.parse_args().jours
    debut = datetime.now(timezone.utc) - timedelta(days=jours)

    cd = [r for r in executions("cd.yml") if date(r["createdAt"]) >= debut]
    ci = [r for r in executions("ci.yml") if date(r["createdAt"]) >= debut]
    try:
        rollbacks = [r for r in executions("rollback.yml") if date(r["createdAt"]) >= debut]
    except subprocess.CalledProcessError:
        rollbacks = []

    succes = [r for r in cd if r["conclusion"] == "success"]
    echecs = [r for r in cd if r["conclusion"] == "failure"]

    print(f"=== Indicateurs DORA sur {jours} jours ===")
    print(f"Fréquence de déploiement : {len(succes)}, soit {len(succes) / jours:.2f} par jour")

    delais = [minutes(date(r["updatedAt"]) - date_commit(r["headSha"])) for r in succes]
    if delais:
        print(f"Délai de mise en production : médiane {statistics.median(delais)} min")

    total = len(succes) + len(echecs)
    if total:
        taux = (len(echecs) + len(rollbacks)) / total * 100
        print(f"Taux d'échec des changements : {taux:.0f} % ({len(rollbacks)} rollback(s))")

    restaurations = [
        minutes(date(r["updatedAt"]) - date(r["createdAt"]))
        for r in rollbacks
        if r["conclusion"] == "success"
    ]
    if restaurations:
        print(f"Temps de restauration (rollback) : médiane {statistics.median(restaurations)} min")

    print(f"\n=== Performance de la CI ({len(ci)} exécutions) ===")
    durees = [minutes(date(r["updatedAt"]) - date(r["createdAt"])) for r in ci]
    if durees:
        ok = sum(r["conclusion"] == "success" for r in ci)
        p95 = percentile(durees, 95)
        print(f"Durée médiane : {statistics.median(durees)} min, p95 : {p95} min")
        print(f"Taux de succès : {ok / len(ci) * 100:.0f} %")
        print(f"SLO 95 % des CI < 10 min : {'respecté' if p95 <= 10 else 'NON respecté'}")


if __name__ == "__main__":
    main()
