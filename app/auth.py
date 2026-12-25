"""Comptes, connexion et sessions.

Web  : cookie de session signé (HttpOnly, Secure, SameSite) + jeton anti-CSRF.
API  : jeton opaque dans l'en-tête Authorization: Bearer (pas de cookie, donc pas de CSRF).
"""
import hashlib
import secrets
from functools import wraps

from flask import (
    Blueprint,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from werkzeug.security import check_password_hash, generate_password_hash

from app.audit import audit
from app.db import LoginFailure, Token, User, now
from app.validation import USERNAME, Invalid, check_new_account, credentials, json_object

TOKEN_LIFETIME = 8 * 3600
MAX_FAILURES = 5
FAILURE_WINDOW = 15 * 60

# Vérifié quand le compte n'existe pas : le temps de réponse ne révèle pas les noms valides
DUMMY_HASH = generate_password_hash(secrets.token_hex())

web = Blueprint("auth", __name__)
api = Blueprint("auth_api", __name__, url_prefix="/api")


class LoginRefused(Exception):
    def __init__(self, message, status):
        super().__init__(message)
        self.status = status


def _db():
    return Session(current_app.extensions["engine"])


def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _open_token(s, user):
    token = secrets.token_urlsafe(32)
    s.execute(delete(Token).where(Token.expires_at <= now()))
    s.add(Token(token_hash=_digest(token), user_id=user.id, expires_at=now() + TOKEN_LIFETIME))
    return token


def _revoke(token):
    with _db() as s:
        s.execute(delete(Token).where(Token.token_hash == _digest(token)))
        s.commit()


def authenticate(username, password):
    """Vérifie les identifiants et renvoie un nouveau jeton, ou lève LoginRefused."""
    refused = LoginRefused("Identifiants incorrects.", 401)
    if not USERNAME.fullmatch(username):
        # nom non journalisé : ce peut être un mot de passe saisi dans le mauvais champ
        audit("login_failed", user=None)
        raise refused
    ip = request.remote_addr or ""
    with _db() as s:
        s.execute(delete(LoginFailure).where(LoginFailure.at <= now() - FAILURE_WINDOW))
        mine = (LoginFailure.username == username, LoginFailure.ip == ip)
        failures = s.scalar(select(func.count()).select_from(LoginFailure).where(*mine))
        if failures >= MAX_FAILURES:
            audit("login_blocked", user=username)
            raise LoginRefused("Trop de tentatives. Réessaie dans 15 minutes.", 429)
        user = s.scalar(select(User).where(User.username == username))
        valid = check_password_hash(user.password_hash if user else DUMMY_HASH, password)
        if user is None or not valid:
            s.add(LoginFailure(username=username, ip=ip, at=now()))
            s.commit()
            audit("login_failed", user=username)
            raise refused
        s.execute(delete(LoginFailure).where(*mine))
        token = _open_token(s, user)
        s.commit()
    audit("login", user=username)
    return token


def register(username, password):
    check_new_account(username, password)
    with _db() as s:
        s.add(User(username=username, password_hash=generate_password_hash(password)))
        try:
            s.commit()
        except IntegrityError:
            raise Invalid("Ce nom d'utilisateur est déjà pris.") from None
    audit("register", user=username)


def _bearer():
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    return token.strip() if scheme.lower() == "bearer" else None


def _load_user(token):
    g.user_id = g.username = None
    if not token:
        return False
    with _db() as s:
        row = s.execute(
            select(User.id, User.username)
            .join(Token, Token.user_id == User.id)
            .where(Token.token_hash == _digest(token), Token.expires_at > now())
        ).first()
    if row is None:
        return False
    g.user_id, g.username = row
    return True


def api_login_required(view):
    """API : jeton Bearer uniquement. Le cookie du navigateur y est volontairement ignoré."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if not _load_user(_bearer()):
            return {"error": "Authentification requise."}, 401, {"WWW-Authenticate": "Bearer"}
        return view(*args, **kwargs)

    return wrapped


def web_login_required(view):
    """Pages web : cookie de session, ou jeton Bearer (utilisé par le scan ZAP authentifié)."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if not _load_user(_bearer() or session.get("token")):
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)

    return wrapped


def _start_web_session(token):
    session.clear()  # nouvelle session à la connexion : pas de fixation de session
    session["token"] = token


@web.get("/login")
def login():
    return render_template("login.html")


@web.post("/login")
def login_submit():
    try:
        username, password = credentials(request.form)
        token = authenticate(username, password)
    except Invalid as e:
        return render_template("login.html", error=str(e)), 400
    except LoginRefused as e:
        return render_template("login.html", error=str(e)), e.status
    _start_web_session(token)
    return redirect(url_for("notes.index"))


@web.get("/register")
def register_form():
    return render_template("register.html")


@web.post("/register")
def register_submit():
    try:
        username, password = credentials(request.form)
        register(username, password)
        token = authenticate(username, password)
    except Invalid as e:
        return render_template("register.html", error=str(e)), 400
    except LoginRefused as e:
        return render_template("login.html", error=str(e)), e.status
    _start_web_session(token)
    flash("Compte créé. Bienvenue !")
    return redirect(url_for("notes.index"))


@web.post("/logout")
def logout():
    token = session.get("token")
    if token:
        _revoke(token)  # un cookie volé ne fonctionne plus après la déconnexion
    session.clear()
    return redirect(url_for("auth.login"))


@api.post("/register")
def api_register():
    username, password = credentials(json_object())
    register(username, password)
    return {"username": username}, 201


@api.post("/token")
def api_token():
    try:
        token = authenticate(*credentials(json_object()))
    except LoginRefused as e:
        return {"error": str(e)}, e.status
    return {"token": token, "expires_in": TOKEN_LIFETIME}, 201


@api.delete("/token")
@api_login_required
def api_revoke():
    _revoke(_bearer())
    return "", 204
