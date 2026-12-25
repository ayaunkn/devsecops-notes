import json
import re

import pytest
from sqlalchemy import create_engine, inspect, text

from app import auth
from app.db import database_url_from_env
from app.main import create_app, secret_key_from_env

PASSWORD = "une phrase assez longue"


@pytest.fixture
def app(tmp_path):
    app = create_app(f"sqlite:///{tmp_path / 'test.db'}")
    app.config["TESTING"] = True
    yield app
    app.extensions["engine"].dispose()


@pytest.fixture
def client(app):
    return app.test_client()


def bearer(client, username):
    body = {"username": username, "password": PASSWORD}
    assert client.post("/api/register", json=body).status_code == 201
    r = client.post("/api/token", json=body)
    assert r.status_code == 201
    return {"Authorization": f"Bearer {r.json['token']}"}


@pytest.fixture
def alice(client):
    return bearer(client, "alice")


def csrf(page):
    return re.search(rb'name="csrf_token" value="([^"]+)"', page.data).group(1).decode()


def web_client(app, username="alice"):
    """Navigateur connecté : base https pour que le cookie Secure soit renvoyé."""
    browser = app.test_client()
    form = {"csrf_token": csrf(browser.get("/register", base_url="https://localhost"))}
    form |= {"username": username, "password": PASSWORD}
    r = submit(browser, "/register", form)
    assert r.status_code == 302 and r.location == "/"
    return browser


def submit(browser, path, form):
    headers = {"Referer": "https://localhost/"}
    return browser.post(path, data=form, base_url="https://localhost", headers=headers)


def page(browser, path="/"):
    return browser.get(path, base_url="https://localhost")


# --- API ---


def test_health(client):
    assert client.get("/health").json == {"status": "ok"}


def test_note_lifecycle(client, alice):
    r = client.post("/api/notes", json={"title": "Bonjour", "content": "test"}, headers=alice)
    assert r.status_code == 201
    url = f"/api/notes/{r.json['id']}"
    assert client.get(url, headers=alice).json["title"] == "Bonjour"
    r = client.put(url, json={"title": "Bonsoir"}, headers=alice)
    assert r.json["title"] == "Bonsoir" and r.json["content"] == ""
    assert client.delete(url, headers=alice).status_code == 204
    assert client.get(url, headers=alice).status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"title": "   "},
        {"title": 12},
        {"title": "x" * 201},
        {"title": "x", "content": "x" * 2001},
        {"title": "a\x00b"},
        {"title": "\ud800"},
        ["liste"],
    ],
)
def test_invalid_note_rejected(client, alice, body):
    r = client.post("/api/notes", json=body, headers=alice)
    assert r.status_code == 400 and r.json["error"]


def test_search_treats_wildcards_literally(client, alice):
    for title in ("Remise 100%", "Courses"):
        client.post("/api/notes", json={"title": title}, headers=alice)
    found = client.get("/api/notes", query_string={"q": "%"}, headers=alice).json
    assert [n["title"] for n in found] == ["Remise 100%"]
    assert len(client.get("/api/notes", query_string={"q": "COURSES"}, headers=alice).json) == 1


def test_huge_id_and_body(client, alice):
    assert client.get(f"/api/notes/{10**30}", headers=alice).status_code == 404
    big = client.post("/register", data={"x": "y" * 70_000})
    assert big.status_code == 413


# --- Contrôle d'accès ---


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/notes"),
        ("POST", "/api/notes"),
        ("GET", "/api/notes/1"),
        ("PUT", "/api/notes/1"),
        ("DELETE", "/api/notes/1"),
        ("DELETE", "/api/token"),
    ],
)
def test_api_requires_token(client, method, path):
    assert client.open(path, method=method).status_code == 401
    bad = {"Authorization": "Bearer faux"}
    assert client.open(path, method=method, headers=bad).status_code == 401


def test_user_cannot_reach_notes_of_another(app, client, alice):
    """IDOR : connaître l'identifiant d'une note ne suffit pas."""
    note_id = client.post("/api/notes", json={"title": "privé"}, headers=alice).json["id"]
    bob = bearer(client, "bob")
    url = f"/api/notes/{note_id}"
    assert client.get("/api/notes", headers=bob).json == []
    assert client.get(url, headers=bob).status_code == 404
    assert client.put(url, json={"title": "volé"}, headers=bob).status_code == 404
    assert client.delete(url, headers=bob).status_code == 404

    eve = web_client(app, "eve")
    token = csrf(page(eve))
    assert page(eve, f"/notes/{note_id}/edit").status_code == 404
    form = {"csrf_token": token, "title": "volé"}
    assert submit(eve, f"/notes/{note_id}/edit", form).status_code == 404
    assert submit(eve, f"/notes/{note_id}/delete", form).status_code == 404
    assert client.get(url, headers=alice).json["title"] == "privé"


def test_session_cookie_is_not_accepted_by_api(app):
    assert page(web_client(app), "/api/notes").status_code == 401


# --- Comptes et connexion ---


@pytest.mark.parametrize(
    ("username", "password"),
    [("al", PASSWORD), ("a<b>c", PASSWORD), ("carole", "court"), ("carole", "carole-carole-1")],
)
def test_weak_account_rejected(client, username, password):
    r = client.post("/api/register", json={"username": username, "password": password})
    assert r.status_code == 400


def test_username_is_unique(client, alice):
    r = client.post("/api/register", json={"username": "ALICE", "password": PASSWORD})
    assert r.status_code == 400


def test_secrets_are_hashed_in_database(app, alice):
    token = alice["Authorization"].removeprefix("Bearer ")
    with app.extensions["engine"].connect() as conn:
        stored = conn.execute(text("SELECT password_hash FROM users")).scalar_one()
        digest = conn.execute(text("SELECT token_hash FROM tokens")).scalar_one()
    assert stored.startswith("scrypt:") and PASSWORD not in stored
    assert digest != token


def test_brute_force_is_blocked(client, alice, monkeypatch):
    wrong = {"username": "alice", "password": "mauvais mot de passe"}
    codes = [client.post("/api/token", json=wrong).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    right = {"username": "alice", "password": PASSWORD}
    assert client.post("/api/token", json=right).status_code == 429
    later = auth.now() + auth.FAILURE_WINDOW + 1
    monkeypatch.setattr(auth, "now", lambda: later)
    assert client.post("/api/token", json=right).status_code == 201


def test_token_expires_and_can_be_revoked(client, alice, monkeypatch):
    assert client.delete("/api/token", headers=alice).status_code == 204
    assert client.get("/api/notes", headers=alice).status_code == 401
    fresh = bearer(client, "bob")
    later = auth.now() + auth.TOKEN_LIFETIME + 1
    monkeypatch.setattr(auth, "now", lambda: later)
    assert client.get("/api/notes", headers=fresh).status_code == 401


# --- Interface web ---


def test_anonymous_is_sent_to_login(client):
    r = client.get("/")
    assert r.status_code == 302 and r.location == "/login"


def test_web_note_lifecycle(app):
    browser = web_client(app)
    token = csrf(page(browser))
    submit(browser, "/notes", {"csrf_token": token, "title": "Courses", "content": "lait\r\npain"})
    assert "Courses" in page(browser).text
    assert "lait\npain</textarea>" in page(browser, "/notes/1/edit").text
    submit(browser, "/notes/1/edit", {"csrf_token": token, "title": "Marché"})
    assert "Marché" in page(browser).text and "Courses" not in page(browser).text
    submit(browser, "/notes/1/delete", {"csrf_token": token})
    assert "Marché" not in page(browser).text


def test_web_invalid_note_keeps_draft(app):
    browser = web_client(app)
    form = {"csrf_token": csrf(page(browser)), "title": " ", "content": "brouillon"}
    r = submit(browser, "/notes", form)
    assert r.status_code == 400 and "brouillon</textarea>" in r.text


def test_csrf_token_required(app):
    browser = web_client(app)
    for path in ("/notes", "/notes/1/edit", "/notes/1/delete", "/logout", "/login", "/register"):
        assert submit(browser, path, {"title": "forgé"}).status_code == 400
    assert "forgé" not in page(browser).text


def test_logout_revokes_stolen_cookie(app):
    browser = web_client(app)
    stolen = browser.get_cookie("session").value
    assert submit(browser, "/logout", {"csrf_token": csrf(page(browser))}).status_code == 302
    thief = app.test_client()
    thief.set_cookie("session", stolen, secure=True)
    assert page(thief).location == "/login"


def test_session_cookie_flags(client):
    cookie = client.get("/login").headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=Lax" in cookie


def test_security_headers(client):
    r = client.get("/login")
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    assert "Permissions-Policy" in r.headers
    assert r.headers["Cross-Origin-Embedder-Policy"] == "require-corp"
    assert r.headers["Cache-Control"] == "no-store"


def test_xss_escaped(app):
    browser = web_client(app)
    payload = '"><script>alert(1)</script>'
    submit(browser, "/notes", {"csrf_token": csrf(page(browser)), "title": payload})
    for path in ("/", "/notes/1/edit", "/?q=%22%3E%3Cscript%3Ealert(1)"):
        body = page(browser, path).text
        assert "&lt;script&gt;" in body and "<script" not in body


# --- Journal, configuration et schéma ---


def test_audit_log(client, alice, caplog):
    client.post("/api/token", json={"username": "alice", "password": "mauvais secret"})
    client.post("/api/token", json={"username": "Mot de passe!", "password": "mauvais secret"})
    events = [json.loads(m) for m in caplog.messages]
    assert events[0]["event"] == "login_failed" and events[0]["user"] == "alice"
    assert events[1]["user"] is None
    assert "mauvais secret" not in caplog.text and "Mot de passe!" not in caplog.text


def test_db_password_from_file(tmp_path, monkeypatch):
    secret = tmp_path / "password"
    secret.write_text("s3cr3t\n")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("DB_PASSWORD_FILE", str(secret))
    monkeypatch.setenv("DB_HOST", "notes-db")
    url = database_url_from_env()
    assert url.password == "s3cr3t" and url.host == "notes-db"


def test_secret_key_from_file(tmp_path, monkeypatch):
    key = tmp_path / "key"
    key.write_text("cle-de-test\n")
    monkeypatch.setenv("SECRET_KEY_FILE", str(key))
    assert secret_key_from_env() == "cle-de-test"
    key.write_text("")
    with pytest.raises(RuntimeError):
        secret_key_from_env()


def test_old_database_is_upgraded(tmp_path):
    """Une base de la première version garde ses notes, sans les montrer à un nouveau compte."""
    url = f"sqlite:///{tmp_path / 'old.db'}"
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(
            text("CREATE TABLE notes (id INTEGER PRIMARY KEY, title VARCHAR(200), content TEXT)")
        )
        conn.execute(text("INSERT INTO notes (title) VALUES ('ancienne')"))
    create_app(url)
    client = create_app(url).test_client()  # second démarrage : rien à refaire
    assert {"owner_id", "updated_at"} <= {c["name"] for c in inspect(engine).get_columns("notes")}
    assert client.get("/api/notes", headers=bearer(client, "alice")).json == []
    with engine.connect() as conn:
        assert conn.execute(text("SELECT title FROM notes")).scalar_one() == "ancienne"


# --- Diagnostic DNS ---


def test_diag_dns_rejects_injection(client):
    r = client.get("/api/diag/dns", query_string={"host": "example.com; cat /etc/passwd"})
    assert r.status_code == 400


def test_diag_dns_localhost(client):
    r = client.get("/api/diag/dns", query_string={"host": "localhost"})
    assert r.status_code == 200 and r.json["adresses"]
