"""Endpoint de diagnostic : résolution DNS d'un nom d'hôte (version SÉCURISÉE)."""
import re
import socket

from flask import Blueprint, request

bp = Blueprint("diag", __name__)

# Liste blanche stricte : lettres, chiffres, points et tirets uniquement
HOSTNAME = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?$")


@bp.get("/api/diag/dns")
def dns():
    host = request.args.get("host", "")
    if not HOSTNAME.fullmatch(host):
        return {"error": "nom d'hôte invalide"}, 400
    try:
        addrs = sorted({info[4][0] for info in socket.getaddrinfo(host, None)})
    except socket.gaierror:
        return {"error": "résolution impossible"}, 404
    return {"host": host, "adresses": addrs}
