"""Application de démo DevSecOps : gestionnaire de notes (web + API + base de données)."""
import os

from flask import Flask, jsonify, render_template, request
from sqlalchemy import Column, Integer, String, create_engine, select
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, Session


class Base(DeclarativeBase):
    pass


class Note(Base):
    __tablename__ = "notes"
    id = Column(Integer, primary_key=True)
    title = Column(String(200), nullable=False)
    content = Column(String(2000), default="")

    def to_dict(self):
        return {"id": self.id, "title": self.title, "content": self.content}


def database_url_from_env():
    """URL de la base. Le mot de passe est lu dans un FICHIER (secret monté), pas une variable."""
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    password_file = os.environ.get("DB_PASSWORD_FILE")
    if password_file:
        with open(password_file, encoding="utf-8") as f:
            password = f.read().strip()
        return URL.create(
            "postgresql+psycopg",
            username=os.environ.get("DB_USER", "notes"),
            password=password,
            host=os.environ.get("DB_HOST", "localhost"),
            port=int(os.environ.get("DB_PORT", "5432")),
            database=os.environ.get("DB_NAME", "notes"),
        )
    return "sqlite:///notes.db"


def create_app(database_url=None):
    app = Flask(__name__)
    url = database_url or database_url_from_env()
    engine = create_engine(url)
    Base.metadata.create_all(engine)

    @app.after_request
    def security_headers(resp):
        h = resp.headers
        h["X-Content-Type-Options"] = "nosniff"
        h["X-Frame-Options"] = "DENY"
        # CSP complète : directives sans repli explicites (corrige ZAP 10055)
        h["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'self'"
        )
        h["Referrer-Policy"] = "no-referrer"
        h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"  # ZAP 10063
        h["Cross-Origin-Embedder-Policy"] = "require-corp"  # ZAP 90004
        h["Cross-Origin-Opener-Policy"] = "same-origin"
        h["Cross-Origin-Resource-Policy"] = "same-origin"
        h["Cache-Control"] = "no-store"  # ZAP 10049 : pas de mise en cache des données
        return resp

    from app.diag import bp as diag_bp

    app.register_blueprint(diag_bp)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/")
    def index():
        with Session(engine) as s:
            notes = s.scalars(select(Note).order_by(Note.id)).all()
            return render_template("index.html", notes=notes)

    @app.get("/api/notes")
    def list_notes():
        with Session(engine) as s:
            return jsonify([n.to_dict() for n in s.scalars(select(Note)).all()])

    @app.post("/api/notes")
    def create_note():
        data = request.get_json(silent=True) or {}
        title = str(data.get("title", "")).strip()
        if not title:
            return {"error": "title requis"}, 400
        with Session(engine) as s:
            note = Note(title=title[:200], content=str(data.get("content", ""))[:2000])
            s.add(note)
            s.commit()
            return note.to_dict(), 201

    @app.get("/api/notes/<int:note_id>")
    def get_note(note_id):
        with Session(engine) as s:
            note = s.get(Note, note_id)
            if note is None:
                return {"error": "introuvable"}, 404
            return note.to_dict()

    @app.delete("/api/notes/<int:note_id>")
    def delete_note(note_id):
        with Session(engine) as s:
            note = s.get(Note, note_id)
            if note is None:
                return {"error": "introuvable"}, 404
            s.delete(note)
            s.commit()
            return "", 204

    return app


app = create_app()
