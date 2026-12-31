"""Le reseau : chaque ile publie ses graines au relais, importe celles des autres (migration),
et les refait pousser chez elle pour les confirmer ou les refuser.

Ce qui part au relais : les fichiers de la graine, ses scores, le type de machine et un identifiant
d'ile tire au hasard. Jamais de nom, d'adresse ou de chemin de fichier.
Une graine importee ne s'execute que dans le conteneur ; son reproduce.py est remplace par celui,
de confiance, de l'ile qui l'accueille.
"""
import json
import secrets
import shutil
import urllib.request
from pathlib import Path

FICHIERS = ("genes.json", "grow.py", "reproduce.py", "genome.md")


def ile(archive):
    f = Path(archive) / "ile.txt"
    if not f.exists():
        f.write_text(secrets.token_hex(16))
    return f.read_text().strip()


def machine():
    try:
        import torch
        return torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu"
    except Exception:
        return "inconnue"


class Relais:
    def __init__(self, url, archive, jeton_ancre=None):
        self.url = url.rstrip("/")
        self.ile = ile(archive)
        self.jeton = jeton_ancre

    def _req(self, methode, chemin, corps=None):
        data = json.dumps(corps).encode() if corps is not None else None
        r = urllib.request.Request(self.url + chemin, data=data, method=methode,
                                   headers={"content-type": "application/json", "user-agent": "graine/1"})
        if self.jeton:
            r.add_header("x-ancre", self.jeton)
        try:
            with urllib.request.urlopen(r, timeout=61) as rep:
                return json.loads(rep.read())
        except urllib.error.HTTPError as e:
            return {"erreur": f"HTTP {e.code} : {e.read()[:300].decode(errors='ignore')}"}
        except Exception as e:
            return {"erreur": f"{e.__class__.__name__}: {e}"}

    def publier(self, graine, ref, gain, bpb, parent=None, note=""):
        fichiers = {f: (Path(graine) / f).read_text() for f in FICHIERS}
        return self._req("POST", "/graines", {"ile": self.ile, "ref": ref, "fichiers": fichiers, "gain": gain,
                                              "bpb": bpb, "parent": parent, "note": note[:400], "machine": machine()})

    def meilleures(self, ref, n):
        r = self._req("GET", f"/meilleures?ref={ref}&n={n}&exclure_ile={self.ile}")
        return r if isinstance(r, list) else []

    def confirmer(self, gid, ok, gain=None, raison=""):
        return self._req("POST", "/confirmations", {"id": gid, "ile": self.ile, "ok": bool(ok),
                                                    "gain": gain, "raison": raison[:300]})


def installer_migrant(m, dossier, reproduce_confiance):
    """Ecrit une graine importee ; son reproduce.py est remplace par celui de l'ile."""
    dossier = Path(dossier)
    dossier.mkdir(parents=True)
    for f in FICHIERS:
        (dossier / f).write_text(m["fichiers"][f])
    shutil.copy2(reproduce_confiance, dossier / "reproduce.py")
    (dossier / "note.md").write_text(
        f"migrante du reseau ({m['statut']}, gain {m['gain'] * 100:.2f} % declare ailleurs) - {m.get('note') or ''}"[:500] + "\n")
