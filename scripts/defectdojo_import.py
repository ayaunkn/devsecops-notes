"""Centralise les rapports de sécurité du pipeline dans DefectDojo (Phase 6).

1. Télécharge les artefacts du dernier run réussi de Security, Container et
   Deploy staging + DAST sur main (API GitHub).
2. Les (ré)importe dans DefectDojo : produit "devsecops-notes", engagement "CI/CD".
   Le ré-import déduplique et FERME automatiquement les vulnérabilités corrigées,
   ce qui permet à DefectDojo de calculer le temps de correction (MTTR).

Pré-requis : pip install requests
Variables d'environnement (jamais dans le dépôt !) :
  GITHUB_TOKEN   jeton GitHub en lecture seule (fine-grained, permission "Actions: read")
  DOJO_URL       ex. http://localhost:8080
  DOJO_TOKEN     clé API DefectDojo (menu utilisateur -> API v2 Key)
Usage : python scripts/defectdojo_import.py [owner/repo]
"""
import io
import os
import sys
import zipfile
from pathlib import Path

import requests

GH = "https://api.github.com"
WORKFLOWS = ["Security", "Container", "Deploy staging + DAST"]
# fichier -> (type de scan DefectDojo, titre du test)
SCAN_TYPES = {
    "gitleaks.sarif": ("SARIF", "Secrets - Gitleaks"),
    "semgrep.sarif": ("SARIF", "SAST - Semgrep"),
    "bandit.sarif": ("SARIF", "SAST - Bandit"),
    "trivy-fs.sarif": ("SARIF", "SCA - Trivy (dépendances)"),
    "pip-audit.json": ("pip-audit Scan", "SCA - pip-audit"),
    "checkov.sarif": ("SARIF", "IaC - Checkov"),
    "trivy-image.sarif": ("SARIF", "Conteneur - Trivy image"),
    "zap-report.xml": ("ZAP Scan", "DAST - OWASP ZAP"),
}


def download_reports(repo, dest):
    s = requests.Session()
    s.headers.update({"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                      "Accept": "application/vnd.github+json"})
    runs = s.get(f"{GH}/repos/{repo}/actions/runs",
                 params={"branch": "main", "status": "success", "per_page": 50},
                 timeout=30).json()["workflow_runs"]
    for name in WORKFLOWS:
        run = next((r for r in runs if r["name"] == name), None)
        if not run:
            print(f"  (aucun run réussi pour {name})")
            continue
        arts = s.get(run["artifacts_url"], timeout=30).json()["artifacts"]
        for a in arts:
            z = s.get(a["archive_download_url"], timeout=120)
            z.raise_for_status()
            zipfile.ZipFile(io.BytesIO(z.content)).extractall(dest)
            print(f"  {name} : artefact {a['name']} téléchargé")


def import_reports(folder):
    url = os.environ["DOJO_URL"].rstrip("/") + "/api/v2/reimport-scan/"
    headers = {"Authorization": f"Token {os.environ['DOJO_TOKEN']}"}
    for path in sorted(Path(folder).rglob("*")):
        if path.name not in SCAN_TYPES:
            continue
        scan_type, title = SCAN_TYPES[path.name]
        data = {
            "scan_type": scan_type, "test_title": title,
            "product_type_name": "PFA DevSecOps", "product_name": "devsecops-notes",
            "engagement_name": "CI/CD", "auto_create_context": "true",
            "close_old_findings": "true", "active": "true", "verified": "false",
            "minimum_severity": "Info",
        }
        with open(path, "rb") as f:
            r = requests.post(url, headers=headers, data=data,
                              files={"file": (path.name, f)}, timeout=300)
        status = "OK" if r.ok else f"ERREUR {r.status_code} {r.text[:200]}"
        print(f"  {title:<32} {status}")


def main():
    repo = sys.argv[1] if len(sys.argv) > 1 else "ayaunkn/devsecops-notes"
    folder = Path("rapports-securite")
    folder.mkdir(exist_ok=True)
    print("1) Téléchargement des rapports depuis GitHub Actions")
    download_reports(repo, folder)
    print("2) Import dans DefectDojo")
    import_reports(folder)


if __name__ == "__main__":
    main()
