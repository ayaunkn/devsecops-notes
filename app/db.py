"""Accès aux données : modèles, URL de connexion et mise à niveau du schéma."""
import os
import time

from sqlalchemy import (
    BigInteger,
    Column,
    ForeignKey,
    Integer,
    String,
    create_engine,
    inspect,
    text,
)
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase

SCHEMA_LOCK = 20262027  # identifiant arbitraire du verrou PostgreSQL de mise à niveau


def now():
    return int(time.time())


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(30), nullable=False, unique=True)
    password_hash = Column(String(255), nullable=False)


class Token(Base):
    """Session ouverte (web ou API). Seule l'empreinte du jeton est stockée."""

    __tablename__ = "tokens"
    token_hash = Column(String(64), primary_key=True)
    user_id = Column(ForeignKey("users.id"), nullable=False, index=True)
    expires_at = Column(BigInteger, nullable=False)


class LoginFailure(Base):
    __tablename__ = "login_failures"
    id = Column(Integer, primary_key=True)
    username = Column(String(30), nullable=False, index=True)
    ip = Column(String(45), nullable=False)
    at = Column(BigInteger, nullable=False, index=True)


class Note(Base):
    __tablename__ = "notes"
    id = Column(Integer, primary_key=True)
    title = Column(String(200), nullable=False)
    content = Column(String(2000), default="")
    # NULL uniquement pour les notes créées avant l'ajout des comptes : visibles par personne
    owner_id = Column(ForeignKey("users.id"), index=True)
    updated_at = Column(BigInteger, default=now, onupdate=now)

    def to_dict(self):
        return {
            "id": self.id,
            "title": self.title,
            "content": self.content,
            "updated_at": self.updated_at,
        }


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


def open_database(url):
    """Ouvre la base, crée les tables et ajoute les colonnes absentes d'une ancienne version."""
    engine = create_engine(url)
    with engine.begin() as conn:
        if engine.dialect.name == "postgresql":
            # deux réplicas peuvent démarrer ensemble : un seul modifie le schéma à la fois
            conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": SCHEMA_LOCK})
        Base.metadata.create_all(conn)
        columns = {c["name"] for c in inspect(conn).get_columns("notes")}
        if "owner_id" not in columns:
            conn.execute(text("ALTER TABLE notes ADD COLUMN owner_id INTEGER REFERENCES users(id)"))
            conn.execute(text("CREATE INDEX ix_notes_owner_id ON notes (owner_id)"))
        if "updated_at" not in columns:
            conn.execute(text("ALTER TABLE notes ADD COLUMN updated_at BIGINT"))
    # --preload : les connexions ouvertes ici ne doivent pas être partagées entre workers
    engine.dispose()
    return engine
