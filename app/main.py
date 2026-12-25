"""Application de démo DevSecOps : gestionnaire de notes (web + API + base de données)."""
import logging
import os
import secrets
from datetime import UTC, datetime

from flask import Flask, render_template, request
from flask_wtf.csrf import CSRFProtect
from werkzeug.exceptions import HTTPException

from app import auth, notes
from app.db import database_url_from_env, open_database
from app.diag import bp as diag_bp
from app.validation import Invalid

ERROR_MESSAGES = {
    400: "Requête refusée. Recharge la page puis réessaie.",
    404: "Introuvable.",
    405: "Méthode non autorisée.",
    413: "Requête trop volumineuse.",
    500: "Erreur interne.",
}


def secret_key_from_env():
    """Clé de signature des cookies : fichier (secret monté), sinon variable, sinon aléatoire."""
    key_file = os.environ.get("SECRET_KEY_FILE")
    if key_file:
        with open(key_file, encoding="utf-8") as f:
            key = f.read().strip()
        if not key:
            raise RuntimeError("SECRET_KEY_FILE est vide")
        return key
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    logging.getLogger(__name__).warning(
        "SECRET_KEY absente : clé aléatoire, les sessions web seront perdues au redémarrage"
    )
    return secrets.token_hex(32)


def create_app(database_url=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=secret_key_from_env(),
        MAX_CONTENT_LENGTH=64 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        # Les navigateurs acceptent un cookie Secure sur http://localhost.
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "true").lower() != "false",
        WTF_CSRF_TIME_LIMIT=None,  # le jeton CSRF vit aussi longtemps que la session
    )
    app.extensions["engine"] = open_database(database_url or database_url_from_env())

    csrf = CSRFProtect(app)
    for api in (auth.api, notes.api):
        csrf.exempt(api)  # authentifiée par en-tête Bearer, jamais par cookie
    for bp in (auth.web, auth.api, notes.web, notes.api, diag_bp):
        app.register_blueprint(bp)

    @app.after_request
    def security_headers(resp):
        h = resp.headers
        h["X-Content-Type-Options"] = "nosniff"
        h["X-Frame-Options"] = "DENY"
        # CSP complète : directives sans repli explicites (corrige ZAP 10055)
        h["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'self'"
        )
        # same-origin : rien ne fuit vers un autre site, et Flask-WTF peut contrôler le Referer
        h["Referrer-Policy"] = "same-origin"
        h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"  # ZAP 10063
        h["Cross-Origin-Embedder-Policy"] = "require-corp"  # ZAP 90004
        h["Cross-Origin-Opener-Policy"] = "same-origin"
        h["Cross-Origin-Resource-Policy"] = "same-origin"
        h["Cache-Control"] = "no-store"  # ZAP 10049 : pas de mise en cache des données
        return resp

    @app.errorhandler(Invalid)
    def invalid(e):
        return {"error": str(e)}, 400

    @app.errorhandler(HTTPException)
    def http_error(e):
        if e.response is not None or e.code < 400:  # redirections
            return e
        message = ERROR_MESSAGES.get(e.code, "Requête refusée.")
        if request.path.startswith("/api/"):
            return {"error": message}, e.code
        return render_template("error.html", message=message), e.code

    @app.template_filter("date")
    def format_date(timestamp):
        return datetime.fromtimestamp(timestamp, UTC).strftime("%d/%m/%Y à %H:%M UTC")

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app


app = create_app()
