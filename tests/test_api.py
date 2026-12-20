import pytest

from app.main import create_app, database_url_from_env


@pytest.fixture
def client(tmp_path):
    app = create_app(f"sqlite:///{tmp_path / 'test.db'}")
    app.config["TESTING"] = True
    return app.test_client()


def test_health(client):
    assert client.get("/health").json == {"status": "ok"}


def test_create_and_get_note(client):
    r = client.post("/api/notes", json={"title": "Bonjour", "content": "test"})
    assert r.status_code == 201
    note_id = r.json["id"]
    assert client.get(f"/api/notes/{note_id}").json["title"] == "Bonjour"


def test_title_required(client):
    assert client.post("/api/notes", json={}).status_code == 400


def test_delete_note(client):
    note_id = client.post("/api/notes", json={"title": "x"}).json["id"]
    assert client.delete(f"/api/notes/{note_id}").status_code == 204
    assert client.get(f"/api/notes/{note_id}").status_code == 404


def test_security_headers(client):
    r = client.get("/")
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    assert "Permissions-Policy" in r.headers
    assert r.headers["Cross-Origin-Embedder-Policy"] == "require-corp"
    assert r.headers["Cache-Control"] == "no-store"


def test_xss_escaped(client):
    client.post("/api/notes", json={"title": "<script>alert(1)</script>"})
    assert b"<script>alert(1)</script>" not in client.get("/").data


def test_db_password_from_file(tmp_path, monkeypatch):
    secret = tmp_path / "password"
    secret.write_text("s3cr3t\n")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("DB_PASSWORD_FILE", str(secret))
    monkeypatch.setenv("DB_HOST", "notes-db")
    url = database_url_from_env()
    assert url.password == "s3cr3t" and url.host == "notes-db"


def test_diag_dns_rejects_injection(client):
    r = client.get("/api/diag/dns", query_string={"host": "example.com; cat /etc/passwd"})
    assert r.status_code == 400


def test_diag_dns_localhost(client):
    r = client.get("/api/diag/dns", query_string={"host": "localhost"})
    assert r.status_code == 200 and r.json["adresses"]
