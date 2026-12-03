import yaml
from flask import Blueprint, current_app, jsonify, request

from app.db import get_db

bp = Blueprint("api", __name__)
PRIORITES = ("basse", "normale", "haute")

def _to_dict(row):
    return {
        "id": row["id"],
        "title": row["title"],
        "done": bool(row["done"]),
        "priorite": row["priority"],
    }

@bp.get("/health")
def health():
    return jsonify(status="ok", version=current_app.config["APP_VERSION"])


@bp.get("/tasks")
def list_tasks():
    rows = get_db().execute("SELECT * FROM tasks ORDER BY id").fetchall()
    return jsonify([_to_dict(r) for r in rows])


@bp.post("/tasks")
def create_task():
    data = request.get_json(silent=True) or {}
    title = str(data.get("title", "")).strip()
    if not title:
        return jsonify(error="Le champ 'title' est obligatoire"), 400
    priorite = data.get("priorite", "normale")
    if priorite not in PRIORITES:
        return jsonify(error=f"Le champ 'priorite' doit valoir : {', '.join(PRIORITES)}"), 400
    db = get_db()
    cur = db.execute(
        "INSERT INTO tasks (title, priority) VALUES (?, ?)", (title, priorite)
    )
    db.commit()
    row = db.execute("SELECT * FROM tasks WHERE id = ?", (cur.lastrowid,)).fetchone()
    return jsonify(_to_dict(row)), 201


@bp.get("/tasks/<int:task_id>")
def get_task(task_id):
    row = get_db().execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None:
        return jsonify(error="Tâche introuvable"), 404
    return jsonify(_to_dict(row))


@bp.post("/tasks/<int:task_id>/done")
def complete_task(task_id):
    db = get_db()
    cur = db.execute("UPDATE tasks SET done = 1 WHERE id = ?", (task_id,))
    db.commit()
    if cur.rowcount == 0:
        return jsonify(error="Tâche introuvable"), 404
    return get_task(task_id)


@bp.get("/tasks/search")
def search_tasks():
    q = request.args.get("q", "")
    # Requête paramétrée : l'entrée utilisateur n'est jamais concaténée au SQL
    rows = get_db().execute(
        "SELECT * FROM tasks WHERE title LIKE ? ORDER BY id", (f"%{q}%",)
    ).fetchall()
    return jsonify([_to_dict(r) for r in rows])


@bp.post("/tasks/import")
def import_tasks():
    """Importe une liste de tâches au format YAML."""
    # safe_load : aucune instanciation d'objet Python arbitraire
    data = yaml.safe_load(request.get_data(as_text=True))
    db = get_db()
    for item in data or []:
        db.execute("INSERT INTO tasks (title) VALUES (?)", (str(item),))
    db.commit()
    return jsonify(imported=len(data or [])), 201
