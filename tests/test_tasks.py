def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "ko"


def test_create_and_list(client):
    resp = client.post("/tasks", json={"title": "Écrire le pipeline"})
    assert resp.status_code == 201
    assert resp.get_json()["done"] is False
    tasks = client.get("/tasks").get_json()
    assert [t["title"] for t in tasks] == ["Écrire le pipeline"]


def test_title_required(client):
    resp = client.post("/tasks", json={"title": "  "})
    assert resp.status_code == 400


def test_complete_task(client):
    task_id = client.post("/tasks", json={"title": "Relire la PR"}).get_json()["id"]
    resp = client.post(f"/tasks/{task_id}/done")
    assert resp.status_code == 200
    assert resp.get_json()["done"] is True


def test_unknown_task(client):
    assert client.get("/tasks/999").status_code == 404


def test_search(client):
    client.post("/tasks", json={"title": "Configurer la CI"})
    client.post("/tasks", json={"title": "Déployer en recette"})
    titles = [t["title"] for t in client.get("/tasks/search?q=CI").get_json()]
    assert titles == ["Configurer la CI"]


def test_priorite_par_defaut(client):
    resp = client.post("/tasks", json={"title": "Sans priorité"})
    assert resp.status_code == 201
    assert resp.get_json()["priorite"] == "normale"


def test_priorite_haute(client):
    resp = client.post("/tasks", json={"title": "Urgent", "priorite": "haute"})
    assert resp.status_code == 201
    assert resp.get_json()["priorite"] == "haute"


def test_priorite_invalide_refusee(client):
    resp = client.post("/tasks", json={"title": "Bizarre", "priorite": "critique"})
    assert resp.status_code == 400
