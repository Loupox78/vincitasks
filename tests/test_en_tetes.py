"""Non-régression du DAST : les en-têtes de sécurité doivent être présents sur toutes les routes."""
import pytest

EN_TETES_ATTENDUS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'",
    "Cache-Control": "no-store",
}


@pytest.fixture
def tache(client):
    return client.post("/tasks", json={"title": "Tâche de test"}).get_json()["id"]


@pytest.mark.parametrize(
    "methode, route",
    [
        ("get", "/health"),
        ("get", "/tasks"),
        ("get", "/tasks/search?q=test"),
        ("get", "/tasks/{id}"),
        ("get", "/tasks/999999"),
        ("post", "/tasks/{id}/done"),
        ("get", "/route-inexistante"),
    ],
)
def test_en_tetes_securite(client, tache, methode, route):
    resp = getattr(client, methode)(route.format(id=tache))
    for nom, valeur in EN_TETES_ATTENDUS.items():
        assert nom in resp.headers, f"{nom} absent sur {route}"
        assert resp.headers[nom].startswith(valeur), f"{nom} incorrect sur {route}"


def test_csp_directives_sans_repli(client):
    """Alerte ZAP 10055 : les directives sans repli sur default-src doivent être définies."""
    csp = client.get("/health").headers["Content-Security-Policy"]
    for directive in ("frame-ancestors 'none'", "form-action 'none'", "base-uri 'none'"):
        assert directive in csp


def test_en_tetes_sur_creation(client):
    resp = client.post("/tasks", json={"title": "Nouvelle"})
    assert resp.status_code == 201
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
