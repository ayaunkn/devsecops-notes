"""Notes : pages web et API REST. Chaque requête est filtrée par propriétaire."""
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.audit import audit
from app.auth import api_login_required, web_login_required
from app.db import Note
from app.validation import CONTENT_MAX, TITLE_MAX, Invalid, json_object, note_fields

INTEGER_MAX = 2**31 - 1  # au-delà, PostgreSQL renvoie une erreur

web = Blueprint("notes", __name__)
api = Blueprint("notes_api", __name__, url_prefix="/api/notes")


@web.context_processor
def limits():
    return {"title_max": TITLE_MAX, "content_max": CONTENT_MAX}


def _db():
    return Session(current_app.extensions["engine"])


def _own_note(s, note_id):
    """Note de l'utilisateur courant. Celle d'un autre donne 404 : son existence reste cachée."""
    note = None
    if note_id <= INTEGER_MAX:
        note = s.scalar(select(Note).where(Note.id == note_id, Note.owner_id == g.user_id))
    if note is None:
        abort(404)
    return note


def _search(s, q=""):
    query = select(Note).where(Note.owner_id == g.user_id).order_by(Note.id.desc())
    if q:
        # autoescape : % et _ saisis par l'utilisateur sont cherchés tels quels
        matches = (c.icontains(q, autoescape=True) for c in (Note.title, Note.content))
        query = query.where(or_(*matches))
    return s.scalars(query).all()


def _query_text():
    return request.args.get("q", "").replace("\x00", "").strip()[:TITLE_MAX]


def _create(s, fields):
    note = Note(owner_id=g.user_id, **fields)
    s.add(note)
    s.commit()
    audit("note_created", user=g.username, note=note.id)
    return note


def _update(s, note_id, data):
    note = _own_note(s, note_id)
    for name, value in note_fields(data).items():
        setattr(note, name, value)
    s.commit()
    audit("note_updated", user=g.username, note=note_id)
    return note


def _delete(s, note_id):
    s.delete(_own_note(s, note_id))
    s.commit()
    audit("note_deleted", user=g.username, note=note_id)


# --- Pages web ---


def _index_page(status=200, **context):
    q = _query_text()
    with _db() as s:
        return render_template("index.html", notes=_search(s, q), q=q, **context), status


@web.get("/")
@web_login_required
def index():
    return _index_page()


@web.post("/notes")
@web_login_required
def create():
    try:
        with _db() as s:
            _create(s, note_fields(request.form))
    except Invalid as e:
        return _index_page(400, error=str(e), draft=request.form)
    flash("Note ajoutée.")
    return redirect(url_for("notes.index"))


@web.get("/notes/<int:note_id>/edit")
@web_login_required
def edit(note_id):
    with _db() as s:
        return render_template("edit.html", note=_own_note(s, note_id), note_id=note_id)


@web.post("/notes/<int:note_id>/edit")
@web_login_required
def edit_submit(note_id):
    try:
        with _db() as s:
            _update(s, note_id, request.form)
    except Invalid as e:
        page = render_template("edit.html", note=request.form, note_id=note_id, error=str(e))
        return page, 400
    flash("Note enregistrée.")
    return redirect(url_for("notes.index"))


@web.post("/notes/<int:note_id>/delete")
@web_login_required
def remove(note_id):
    with _db() as s:
        _delete(s, note_id)
    flash("Note supprimée.")
    return redirect(url_for("notes.index"))


# --- API REST ---


@api.get("")
@api_login_required
def api_list():
    with _db() as s:
        return jsonify([n.to_dict() for n in _search(s, _query_text())])


@api.post("")
@api_login_required
def api_create():
    with _db() as s:
        return _create(s, note_fields(json_object())).to_dict(), 201


@api.get("/<int:note_id>")
@api_login_required
def api_get(note_id):
    with _db() as s:
        return _own_note(s, note_id).to_dict()


@api.put("/<int:note_id>")
@api_login_required
def api_update(note_id):
    with _db() as s:
        return _update(s, note_id, json_object()).to_dict()


@api.delete("/<int:note_id>")
@api_login_required
def api_delete(note_id):
    with _db() as s:
        _delete(s, note_id)
    return "", 204
