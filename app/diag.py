"""Endpoint de diagnostic : résolution DNS d'un nom d'hôte.

!!! VERSION VOLONTAIREMENT VULNÉRABLE - UNIQUEMENT POUR LA DÉMONSTRATION !!!
Injection de commande : /api/diag/dns?host=example.com;cat%20/etc/passwd
Le pipeline DOIT bloquer ce code (Bandit B602 HIGH + Semgrep).
"""
import subprocess

from flask import Blueprint, request

bp = Blueprint("diag", __name__)


@bp.get("/api/diag/dns")
def dns():
    host = request.args.get("host", "")
    out = subprocess.run(f"nslookup {host}", shell=True, capture_output=True, text=True)
    return {"host": host, "resultat": out.stdout}
