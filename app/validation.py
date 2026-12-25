"""Validation des entrées, commune à l'interface web et à l'API."""
import re

from flask import request

TITLE_MAX = 200
CONTENT_MAX = 2000
PASSWORD_MIN = 12
PASSWORD_MAX = 128
USERNAME = re.compile(r"[a-z0-9][a-z0-9_.-]{2,29}")


class Invalid(ValueError):
    """Entrée refusée ; le message est destiné à l'utilisateur."""


def json_object():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise Invalid("Un objet JSON est attendu.")
    return data


def text_field(data, name, label, maximum):
    value = data.get(name, "")
    if not isinstance(value, str):
        raise Invalid(f"{label} : du texte est attendu.")
    # NUL et demi-codets UTF-16 isolés : refusés par PostgreSQL, sinon erreur 500
    if "\x00" in value or any("\ud800" <= c <= "\udfff" for c in value):
        raise Invalid(f"{label} : caractère non autorisé.")
    # un formulaire HTML envoie les fins de ligne en CRLF
    value = value.replace("\r\n", "\n")
    if len(value) > maximum:
        raise Invalid(f"{label} : {maximum} caractères maximum.")
    return value


def note_fields(data):
    title = text_field(data, "title", "Titre", TITLE_MAX).strip()
    if not title:
        raise Invalid("Le titre est obligatoire.")
    return {"title": title, "content": text_field(data, "content", "Contenu", CONTENT_MAX)}


def credentials(data):
    username = text_field(data, "username", "Nom d'utilisateur", 30).strip().lower()
    password = text_field(data, "password", "Mot de passe", PASSWORD_MAX)
    return username, password


def check_new_account(username, password):
    if not USERNAME.fullmatch(username):
        raise Invalid(
            "Nom d'utilisateur : 3 à 30 caractères, lettres sans accent, chiffres, point, "
            "tiret ou tiret bas."
        )
    if len(password) < PASSWORD_MIN:
        raise Invalid(f"Mot de passe : {PASSWORD_MIN} caractères minimum.")
    if username in password.lower():
        raise Invalid("Le mot de passe ne doit pas contenir le nom d'utilisateur.")
