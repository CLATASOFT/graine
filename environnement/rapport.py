"""Envoie au relais le rapport de fin d'une ile : journal, meilleure graine, fin du suivi.
Sert a garder les resultats quand la machine (ex. un pod loue) est detruite ensuite.

  python environnement/rapport.py IDENTIFIANT_ILE [--relais https://graine.clatasoft.com]
"""
import json
import sys
import urllib.request
from pathlib import Path

MAX = 150 * 1024


def lire(p, n=None):
    try:
        t = Path(p).read_text(errors="replace")
    except OSError:
        return None
    return t[-n:] if n else t


def main():
    ile = sys.argv[1]
    relais = sys.argv[3] if len(sys.argv) > 3 and sys.argv[2] == "--relais" else "https://graine.clatasoft.com"
    a = Path("archive")
    journal = json.loads(lire(a / "journal.json") or "[]")
    ok = sorted([e for e in journal if e.get("ok")], key=lambda e: e["bpb"])
    meilleure = {}
    if ok:
        d = a / ok[0]["id"]
        meilleure = {"id": ok[0]["id"], "bpb": ok[0]["bpb"], "bpb_controle": ok[0].get("bpb_controle"),
                     "fichiers": {f: lire(d / f) for f in ("genes.json", "grow.py", "reproduce.py", "note.md")}}
    r = {"ile": ile, "meilleure_txt": lire(a / "meilleure.txt"), "meilleure": meilleure,
         "journal": journal, "suivi": lire("lancement.log", 20000), "tableau": lire(a / "tableau.html")}
    corps = json.dumps(r, ensure_ascii=False)
    if len(corps) > MAX:
        r["tableau"] = None
        corps = json.dumps(r, ensure_ascii=False)
    if len(corps) > MAX:
        r["suivi"] = (r["suivi"] or "")[-4000:]
        corps = json.dumps(r, ensure_ascii=False)
    req = urllib.request.Request(relais.rstrip("/") + "/rapports", data=corps.encode(), method="POST",
                                 headers={"content-type": "application/json", "user-agent": "graine/1"})
    with urllib.request.urlopen(req, timeout=61) as rep:
        print("rapport envoye :", rep.read().decode()[:200])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # le script appelant reessaie
        print("rapport non envoye :", e)
        sys.exit(1)
