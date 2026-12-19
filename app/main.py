"""Application de démo DevSecOps : gestionnaire de notes (web + API + base de données)."""
import os

from flask import Flask, jsonify, render_template, request
from sqlalchemy import Column, Integer, String, create_engine, select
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


def create_app(database_url=None):
    app = Flask(__name__)
    url = database_url or os.environ.get("DATABASE_URL", "sqlite:///notes.db")
    engine = create_engine(url)
    Base.metadata.create_all(engine)

    @app.after_request
    def security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Content-Security-Policy"] = "default-src 'self'"
        resp.headers["Referrer-Policy"] = "no-referrer"
        return resp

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
