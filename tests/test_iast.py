"""IAST pédagogique : instrumentation à l'exécution du « puits » SQL.

Pendant les tests fonctionnels, chaque appel à execute() est intercepté.
Les entrées envoyées contiennent un marqueur ; si ce marqueur apparaît
dans le texte SQL lui-même (et non dans les paramètres liés), la donnée
utilisateur a atteint la requête sans paramétrage : injection possible.
"""

import pytest

import app.routes as routes

MARQUEUR = "ZZTAINTZZ"


class SondeConnexion:
    """Enveloppe la connexion SQLite et observe les requêtes exécutées."""

    def __init__(self, conn, alertes):
        self._conn = conn
        self._alertes = alertes

    def execute(self, sql, params=()):
        if MARQUEUR in sql:
            self._alertes.append(sql)
        return self._conn.execute(sql, params)

    def __getattr__(self, nom):
        return getattr(self._conn, nom)


@pytest.fixture
def alertes_iast(monkeypatch):
    alertes = []
    get_db_original = routes.get_db
    monkeypatch.setattr(routes, "get_db", lambda: SondeConnexion(get_db_original(), alertes))
    return alertes


@pytest.mark.parametrize(
    "methode, url, corps",
    [
        ("post", "/tasks", {"title": MARQUEUR}),
        ("get", f"/tasks/search?q={MARQUEUR}", None),
        ("post", "/tasks/import", f"- {MARQUEUR}\n"),
    ],
)
def test_aucune_entree_utilisateur_dans_le_sql(client, alertes_iast, methode, url, corps):
    appel = getattr(client, methode)
    if isinstance(corps, dict):
        appel(url, json=corps)
    elif corps is not None:
        appel(url, data=corps)
    else:
        appel(url)
    assert alertes_iast == [], f"Entrée non paramétrée détectée dans : {alertes_iast}"
