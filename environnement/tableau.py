"""Page de suivi de l'evolution, lisible sur telephone : archive/tableau.html (autonome, sans internet)."""
import html
import json
from pathlib import Path


def _e(t):
    return html.escape(str(t if t is not None else ""))


def _texte(e, n):
    t = (e.get("note") or "").strip()
    if not e.get("ok") and e.get("raison"):
        t = (t + " — " if t else "") + e["raison"].strip()
    return _e(t[:n])


def _statut(e):
    if e.get("ok"):
        return "ok", f"{e['bpb']:.4f}"
    if e.get("coupee"):
        return "coupee", "coupée"
    if e.get("refusee"):
        return "refusee", "refusée"
    return "rejetee", "rejetée"


def _courbe(journal):
    """Meilleur score de selection a ce jour, et score de controle de cette meilleure graine."""
    pts, meilleur = [], None
    for i, e in enumerate(journal):
        if e.get("ok") and (meilleur is None or e["bpb"] < meilleur["bpb"]):
            meilleur = e
        if meilleur:
            pts.append((i, meilleur["bpb"], meilleur.get("bpb_controle"), e["bpb"] if e.get("ok") else None))
    if len(pts) < 2:
        return "<p class=d>La courbe apparaît après deux graines mesurées.</p>"
    W, H, G = 360, 170, 30
    vals = [v for p in pts for v in p[1:] if v is not None]
    lo, hi = min(vals), max(vals)
    hi = hi if hi > lo else lo + 1e-3
    n = max(p[0] for p in pts) or 1
    X = lambda i: G + (W - G - 6) * i / n          # noqa: E731
    Y = lambda v: 8 + (H - G) * (hi - v) / (hi - lo)  # noqa: E731
    sel = " ".join(f"{X(i):.1f},{Y(b):.1f}" for i, b, _, _ in pts)
    ctl = " ".join(f"{X(i):.1f},{Y(c):.1f}" for i, _, c, _ in pts if c is not None)
    nuage = "".join(f'<circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="1.8" fill="#bbb"/>' for i, _, _, v in pts if v)
    axes = (f'<text x="2" y="{Y(hi) + 4:.0f}">{hi:.3f}</text><text x="2" y="{Y(lo) + 4:.0f}">{lo:.3f}</text>'
            f'<text x="{G}" y="{H - 4}">graine 0</text><text x="{W - 60}" y="{H - 4}">graine {n}</text>')
    return (f'<svg viewBox="0 0 {W} {H}" width="100%">{nuage}'
            f'<polyline points="{sel}" fill="none" stroke="#1a7f37" stroke-width="2"/>'
            f'<polyline points="{ctl}" fill="none" stroke="#c2410c" stroke-width="1.5" stroke-dasharray="4 3"/>'
            f'{axes}</svg><p class=d><b style="color:#1a7f37">━</b> meilleure graine (mesure, sert à choisir) '
            f'<b style="color:#c2410c">┅</b> la même sur le texte de contrôle caché · '
            f'gris : chaque fille. Si l\'orange remonte quand le vert baisse, la lignée s\'adapte au texte de mesure '
            f'au lieu de progresser.</p>')


def _arbre(journal):
    enfants = {}
    for e in journal:
        enfants.setdefault(e.get("parent"), []).append(e)

    def noeud(e):
        cls, s = _statut(e)
        note = _texte(e, 200)
        sous = "".join(noeud(c) for c in enfants.get(e["id"], []))
        tete = f'<span class="{cls}">{_e(e["id"])} · {s}</span> <span class=d>{note}</span>'
        return f"<li><details open><summary>{tete}</summary><ul>{sous}</ul></details></li>" if sous else f"<li>{tete}</li>"
    return "<ul class=arbre>" + "".join(noeud(e) for e in enfants.get(None, [])) + "</ul>"


def ecrire(archive, alerte=""):
    archive = Path(archive)
    journal = json.loads((archive / "journal.json").read_text())
    ok = sorted([e for e in journal if e.get("ok")], key=lambda e: e["bpb"])
    compte = {k: sum(1 for e in journal if _statut(e)[0] == k) for k in ("ok", "coupee", "refusee", "rejetee")}
    gpu_h = sum(e.get("duree", 0) for e in journal) / 3600
    gens = max(int(e["id"][1:4]) for e in journal) if journal else 0
    best = ok[0] if ok else None
    tete = (f"<b>{_e(best['id'])}</b> · mesure {best['bpb']:.4f} · contrôle "
            f"{best.get('bpb_controle', float('nan')):.4f}" if best else "aucune graine valide")
    lignes = ""
    for e in reversed(journal[-41:]):
        cls, s = _statut(e)
        lignes += (f"<tr><td>{_e(e['id'])}</td><td class={cls}>{s}</td>"
                   f"<td>{'' if e.get('bpb_controle') is None else format(e['bpb_controle'], '.4f')}</td>"
                   f"<td class=d>{_texte(e, 220)}</td></tr>")
    plan_html = ""
    if (archive / "plans.json").exists():
        plans = json.loads((archive / "plans.json").read_text())
        if plans:
            p = plans[-1]
            part = ", ".join(f"{k} {round(v * 100)} %" for k, v in p.get("chercheurs", {}).items())
            plan_html = (f"<h2>Plan de la génération {p['generation']} : {_e(p['mode'])}</h2>"
                         f"<div>{_e(p.get('raison', ''))}</div><div class=d>chercheurs : {_e(part)} · "
                         f"mutation ×{p.get('force')} · croisement {round(p.get('croisement', 0) * 100)} % · "
                         f"exploration {round(p.get('exploration', 0) * 100)} % · coupe à "
                         f"{round(p.get('coupe', 0.05) * 100)} %</div>"
                         + "".join(f"<div>piste : {_e(x)}</div>" for x in p.get("pistes", [])))
    lecons_html = ""
    if (archive / "lecons.md").exists():
        lignes_l = [l for l in (archive / "lecons.md").read_text().splitlines() if l.strip() and not l.startswith("## ")]
        lecons_html = "<h2>Leçons</h2>" + "".join(f"<div class=d>{_e(l)}</div>" for l in lignes_l[:23])
    page = f"""<!DOCTYPE html><html lang=fr><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1"><title>La graine — évolution</title>
<style>body{{font:11px/1.35 system-ui,sans-serif;margin:8px;color:#222;max-width:760px}}
h1{{font-size:14px;margin:0 0 4px}}h2{{font-size:12px;margin:12px 0 4px}}.d{{color:#666}}
.ok{{color:#1a7f37}}.coupee{{color:#b45309}}.refusee{{color:#6d28d9}}.rejetee{{color:#b91c1c}}
.alerte{{background:#fff7ed;border:1px solid #fdba74;padding:4px 6px;margin:6px 0}}
table{{border-collapse:collapse;width:100%}}td{{border-top:1px solid #eee;padding:2px 4px;vertical-align:top}}
ul.arbre,ul.arbre ul{{list-style:none;padding-left:10px;margin:0}}summary{{cursor:pointer}}
svg text{{font-size:9px;fill:#888}}</style></head><body>
<h1>La graine — {gens} génération(s), {len(journal)} graines</h1>
<div>Meilleure : {tete}</div>
<div class=d>{compte['ok']} mesurées · {compte['coupee']} coupées à mi-chemin · {compte['refusee']} refusées
par le critique · {compte['rejetee']} rejetées · {gpu_h:.2f} h de GPU</div>
{f'<div class=alerte>{_e(alerte)}</div>' if alerte else ''}
{plan_html}
{lecons_html}
<h2>Progrès</h2>{_courbe(journal)}
<h2>Arbre généalogique</h2>{_arbre(journal)}
<h2>Dernières graines</h2><table><tr class=d><td>graine</td><td>mesure</td><td>contrôle</td><td>ce qui a changé</td></tr>
{lignes}</table></body></html>"""
    (archive / "tableau.html").write_text(page)
