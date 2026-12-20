"""Métriques DevSecOps du dépôt (Phase 6).

Calcule à partir de l'API GitHub :
  - durée et taux de succès de chaque pipeline (branche main),
  - livraisons bloquées par un contrôle de sécurité,
  - vulnérabilités ouvertes par sévérité (onglet Security / code scanning),
  - MTTR : temps moyen de correction des alertes,
  - délai de prise en compte des mises à jour Dependabot.

Usage : GITHUB_TOKEN=... GITHUB_REPOSITORY=owner/repo python scripts/metrics.py sortie/
Produit : metrics.json, metrics.md (résumé) et dashboard.html (tableau de bord autonome).
"""
import html
import json
import os
import statistics
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

API = "https://api.github.com"
PIPELINES = ["CI", "Security", "Container", "Deploy staging + DAST", "Scorecard"]
SECURITY_GATES = ["Security", "Container", "Deploy staging + DAST"]
SEVERITIES = ["critical", "high", "medium", "low", "warning", "note", "error"]


def get(path):
    req = urllib.request.Request(API + path, headers={
        "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    with urllib.request.urlopen(req, timeout=30) as r:  # nosec B310
        return json.load(r)


def get_pages(path, key=None, pages=3):
    out = []
    sep = "&" if "?" in path else "?"
    for p in range(1, pages + 1):
        data = get(f"{path}{sep}per_page=100&page={p}")
        items = data[key] if key else data
        out += items
        if len(items) < 100:
            break
    return out


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def p90(values):
    v = sorted(values)
    return v[min(len(v) - 1, int(round(0.9 * (len(v) - 1))))] if v else 0


def pipeline_metrics(repo):
    runs = get_pages(f"/repos/{repo}/actions/runs?status=completed", "workflow_runs")
    res = {}
    for name in PIPELINES:
        rs = [r for r in runs if r["name"] == name]
        main = [r for r in rs if r["head_branch"] == "main"]
        durations = [(ts(r["updated_at"]) - ts(r["run_started_at"])).total_seconds() / 60
                     for r in main if r.get("run_started_at")]
        ok = sum(r["conclusion"] == "success" for r in main)
        res[name] = {
            "executions_main": len(main),
            "taux_succes_pct": round(100 * ok / len(main), 1) if main else None,
            "duree_mediane_min": round(statistics.median(durations), 1) if durations else None,
            "duree_p90_min": round(p90(durations), 1) if durations else None,
            "echecs_toutes_branches": sum(r["conclusion"] == "failure" for r in rs),
        }
    blocked = sum(res[n]["echecs_toutes_branches"] for n in SECURITY_GATES)
    return res, blocked


def alert_metrics(repo):
    try:
        alerts = get_pages(f"/repos/{repo}/code-scanning/alerts?state=open")
        fixed = get_pages(f"/repos/{repo}/code-scanning/alerts?state=fixed")
    except urllib.error.HTTPError as e:
        return {"erreur": f"code scanning indisponible ({e.code})"}
    by_sev = {}
    by_tool = {}
    for a in alerts:
        sev = a["rule"].get("security_severity_level") or a["rule"].get("severity") or "inconnue"
        by_sev[sev] = by_sev.get(sev, 0) + 1
        tool = a["tool"]["name"]
        by_tool[tool] = by_tool.get(tool, 0) + 1
    hours = [(ts(a["fixed_at"]) - ts(a["created_at"])).total_seconds() / 3600
             for a in fixed if a.get("fixed_at")]
    return {
        "ouvertes": len(alerts),
        "ouvertes_par_severite": dict(sorted(by_sev.items(), key=lambda kv: (
            SEVERITIES.index(kv[0]) if kv[0] in SEVERITIES else 99))),
        "ouvertes_par_outil": by_tool,
        "corrigees": len(fixed),
        "mttr_heures": round(statistics.mean(hours), 1) if hours else None,
    }


def dependabot_metrics(repo):
    prs = [p for p in get_pages(f"/repos/{repo}/pulls?state=all")
           if p["user"]["login"] == "dependabot[bot]"]
    merged = [p for p in prs if p.get("merged_at")]
    delays = [(ts(p["merged_at"]) - ts(p["created_at"])).total_seconds() / 3600 for p in merged]
    return {
        "pr_ouvertes": sum(p["state"] == "open" for p in prs),
        "pr_fusionnees": len(merged),
        "delai_moyen_fusion_heures": round(statistics.mean(delays), 1) if delays else None,
    }


def bar_svg(rows, unit):
    """Barres horizontales, une seule série (une teinte), valeurs étiquetées."""
    rows = [(k, v) for k, v in rows if v is not None]
    if not rows:
        return "<p class='muted'>Pas encore de données.</p>"
    vmax = max(v for _, v in rows) or 1
    w, label_w, bar_h, gap = 560, 190, 18, 12
    h = len(rows) * (bar_h + gap)
    parts = [f"<svg viewBox='0 0 {w} {h}' role='img' width='100%' style='max-width:720px'>"]
    for i, (k, v) in enumerate(rows):
        y = i * (bar_h + gap)
        bw = max(2, (w - label_w - 70) * v / vmax)
        k_e = html.escape(str(k))
        parts.append(
            f"<g class='bar'><title>{k_e} : {v} {unit}</title>"
            f"<rect x='0' y='{y - 4}' width='{w}' height='{bar_h + 8}' fill='transparent'/>"
            f"<text x='{label_w - 8}' y='{y + 13}' text-anchor='end' class='lbl'>{k_e}</text>"
            f"<rect x='{label_w}' y='{y}' width='{bw:.1f}' height='{bar_h}' rx='4' class='mark'/>"
            f"<text x='{label_w + bw + 6:.1f}' y='{y + 13}' class='val'>{v} {unit}</text></g>")
    parts.append("</svg>")
    return "".join(parts)


def table(headers, rows):
    th = "".join(f"<th>{html.escape(h)}</th>" for h in headers)
    trs = "".join("<tr>" + "".join(f"<td>{html.escape(str('—' if c is None else c))}</td>"
                                   for c in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table>"


def render_html(m):
    p, a, d = m["pipelines"], m["alertes"], m["dependabot"]

    def tile(label, value, sub=""):
        return (f"<div class='tile'><div class='muted'>{html.escape(label)}</div>"
                f"<div class='big'>{html.escape(str('—' if value is None else value))}</div>"
                f"<div class='muted'>{html.escape(sub)}</div></div>")

    tiles = "".join([
        tile("Livraisons bloquées", m["livraisons_bloquees"], "échecs des contrôles de sécurité"),
        tile("Vulnérabilités ouvertes", a.get("ouvertes"), "onglet Security"),
        tile("MTTR", a.get("mttr_heures"), "heures (alertes corrigées)"),
        tile("PR Dependabot ouvertes", d["pr_ouvertes"], f"{d['pr_fusionnees']} fusionnées"),
    ])
    dur = bar_svg([(k, v["duree_mediane_min"]) for k, v in p.items()], "min")
    sev = bar_svg(list(a.get("ouvertes_par_severite", {}).items()), "")
    ptab = table(["Pipeline", "Exécutions (main)", "Succès %", "Médiane (min)", "P90 (min)",
                  "Échecs (toutes branches)"],
                 [[k, v["executions_main"], v["taux_succes_pct"], v["duree_mediane_min"],
                   v["duree_p90_min"], v["echecs_toutes_branches"]] for k, v in p.items()])
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<title>Tableau de bord DevSecOps</title><style>
:root{{--bg:#fff;--fg:#191919;--muted:#666;--mark:#257de0;--grid:#e7e7e7}}
@media (prefers-color-scheme:dark){{:root{{--bg:#191919;--fg:#efefef;
--muted:#9c9c9c;--mark:#338ced;--grid:#303030}}}}
body{{font-family:system-ui,sans-serif;background:var(--bg);color:var(--fg);
max-width:960px;margin:2rem auto;padding:0 1rem}}
.tiles{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}}
.tile{{border:1px solid var(--grid);border-radius:8px;padding:12px}}
.big{{font-size:2rem;font-weight:600}} .muted{{color:var(--muted);font-size:.85rem}}
.mark{{fill:var(--mark)}} .bar:hover .mark{{opacity:.8}} .lbl,.val{{fill:var(--fg);font-size:12px}}
table{{border-collapse:collapse;width:100%;font-size:.9rem}}
td,th{{border-bottom:1px solid var(--grid);padding:6px;text-align:left}}
</style></head><body>
<h1>Tableau de bord DevSecOps</h1>
<p class="muted">Dépôt {html.escape(m['depot'])} · généré le {html.escape(m['genere_le'])}</p>
<div class="tiles">{tiles}</div>
<h2>Durée médiane des pipelines (main)</h2>{dur}
<h2>Vulnérabilités ouvertes par sévérité</h2>{sev}
<h2>Détail des pipelines</h2>{ptab}
</body></html>"""


def render_md(m):
    p, a, d = m["pipelines"], m["alertes"], m["dependabot"]
    lines = ["## Métriques DevSecOps", "",
             f"- **Livraisons bloquées** par un contrôle de sécurité : {m['livraisons_bloquees']}",
             f"- **Vulnérabilités ouvertes** : {a.get('ouvertes', a.get('erreur'))} "
             f"{a.get('ouvertes_par_severite', '')}",
             f"- **MTTR** (alertes corrigées) : {a.get('mttr_heures')} h",
             f"- **Dependabot** : {d['pr_ouvertes']} PR ouvertes, {d['pr_fusionnees']} fusionnées",
             "", "| Pipeline | Exécutions | Succès % | Médiane (min) | P90 (min) |",
             "|---|---|---|---|---|"]
    for k, v in p.items():
        lines.append(f"| {k} | {v['executions_main']} | {v['taux_succes_pct']} | "
                     f"{v['duree_mediane_min']} | {v['duree_p90_min']} |")
    return "\n".join(lines) + "\n"


def main():
    repo = os.environ["GITHUB_REPOSITORY"]
    out = sys.argv[1] if len(sys.argv) > 1 else "metrics"
    os.makedirs(out, exist_ok=True)
    pipelines, blocked = pipeline_metrics(repo)
    m = {
        "depot": repo,
        "genere_le": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "pipelines": pipelines,
        "livraisons_bloquees": blocked,
        "alertes": alert_metrics(repo),
        "dependabot": dependabot_metrics(repo),
    }
    with open(os.path.join(out, "metrics.json"), "w", encoding="utf-8") as f:
        json.dump(m, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out, "metrics.md"), "w", encoding="utf-8") as f:
        f.write(render_md(m))
    with open(os.path.join(out, "dashboard.html"), "w", encoding="utf-8") as f:
        f.write(render_html(m))
    print(render_md(m))


if __name__ == "__main__":
    main()
