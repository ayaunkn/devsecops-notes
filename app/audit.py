"""Journal d'audit : une ligne JSON par événement de sécurité, sur la sortie standard."""
import json
import logging
import sys

from flask import request

log = logging.getLogger("notes.audit")
log.setLevel(logging.INFO)
if not log.handlers:
    _handler = logging.StreamHandler(sys.stdout)
    _handler.setFormatter(logging.Formatter("%(message)s"))
    log.addHandler(_handler)


def audit(event, **fields):
    # json.dumps échappe les retours à la ligne : pas de fausse ligne de journal injectable
    log.info(json.dumps({"event": event, "ip": request.remote_addr, **fields}))
