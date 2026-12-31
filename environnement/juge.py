"""Le juge : fait pousser une graine dans un dossier a part, puis la mesure.

Il est hors de la graine : aucune graine ne peut le modifier ni voir les textes de mesure.
1. Loi des nombres premiers verifiee.
2. Premiere moitie de croissance, puis mesure a mi-chemin. Si la fille est nettement plus mauvaise
   que son parent au meme moment, elle est coupee : la seconde moitie du GPU est economisee.
3. Seconde moitie, puis mesure finale sur le texte de mesure (selection) et sur le texte de controle
   cache (jamais utilise pour choisir).
Isolation renforcee (recommandee des que le chercheur reecrit le code) :
  export JUGE_DOCKER_IMAGE=pytorch/pytorch:latest   -> croissance dans un conteneur sans reseau,
  qui ne voit que la graine et les donnees d'entrainement.
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import loi

ICI = Path(__file__).resolve().parent
VOCAB = 256          # octets : fixe par l'environnement, pas par la graine
MARGE = 180          # secondes accordees en plus du budget (demarrages, sauvegardes)
COUPE = 0.05         # coupee a mi-chemin si plus de 5 % plus mauvaise que le parent au meme moment ;
                     # pas plus strict : certaines idees (modeles plus gros) demarrent lentement puis gagnent
OCTETS_MI = 1 << 18  # mesure rapide a mi-chemin : 256 Ko du texte de mesure
LENTEUR = 0.9        # machine a moins de 90 % de sa vitesse lors de la croissance du parent : pas de coupe


def etalonner():
    """Vitesse de la machine juste avant une croissance (multiplications de matrices par seconde).
    Le temps de croissance est fixe : une machine plus chargee fait moins de pas. Sans cet etalon,
    la coupe a mi-chemin punirait une fille saine pour un ralentissement de la machine."""
    import torch
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    n = 1024 if dev == "cuda" else 256
    a = torch.randn(n, n, device=dev)
    for _ in range(3):
        a @ a
    if dev == "cuda":
        torch.cuda.synchronize()
    t0, k = time.time(), 0
    while time.time() - t0 < 1.0:
        for _ in range(10):
            a @ a
        k += 10
        if dev == "cuda":
            torch.cuda.synchronize()
    return round(k / (time.time() - t0), 1)


def _lancer(cmd, cwd, delai, journal):
    with open(journal, "a") as log:
        p = subprocess.Popen(cmd, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            return p.wait(timeout=delai)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
            return None


def _croissance(travail, train, budget, extra):
    image = os.environ.get("JUGE_DOCKER_IMAGE")
    if image:
        return ["docker", "run", "--rm", "--network", "none", "--gpus", "all",
                "-v", f"{travail}:/graine", "-v", f"{train}:/donnees/train.bin:ro", "-w", "/graine",
                image, "python", "grow.py", "--donnees", "/donnees/train.bin",
                "--budget", str(budget), "--vocab", str(VOCAB)] + extra
    return [sys.executable, "grow.py", "--donnees", str(train), "--budget", str(budget),
            "--vocab", str(VOCAB)] + extra


def _mesure(travail, modele, val, controle=None, octets=None):
    cmd = [sys.executable, str(ICI / "mesure.py"), "--graine", str(travail), "--modele", str(modele),
           "--val", str(val)]
    if controle:
        cmd += ["--controle", str(controle)]
    if octets:
        cmd += ["--octets", str(octets)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return {"ok": False, "raison": "mesure illisible : " + (r.stderr or r.stdout)[-600:]}


def evaluer(graine, train, val, budget, controle=None, ref_mi=None, ref_vitesse=None, coupe=COUPE):
    """ref_mi, ref_vitesse : score a mi-chemin et vitesse machine du parent ; sans eux, aucune coupe."""
    graine = Path(graine).resolve()
    train, val = Path(train).resolve(), Path(val).resolve()
    controle = Path(controle).resolve() if controle and Path(controle).exists() else None
    t0 = time.time()
    duree = lambda: round(time.time() - t0, 1)  # noqa: E731
    fautes = loi.verifier(graine)
    if fautes:
        return {"ok": False, "raison": "loi des nombres premiers violee : " + " ; ".join(fautes[:5]), "duree": duree()}
    log = graine / "croissance.log"
    log.write_text("")

    with tempfile.TemporaryDirectory(prefix="pousse_") as tmp:
        travail = Path(tmp) / "graine"
        shutil.copytree(graine, travail, ignore=shutil.ignore_patterns("modele.pt", "*.log", "score.json"))

        def echec(code, etape):
            if code is None:
                return {"ok": False, "raison": f"croissance hors delai ({etape})", "duree": duree()}
            return {"ok": False, "raison": f"croissance en echec ({etape}, code {code}) : {log.read_text()[-600:]}",
                    "duree": duree()}

        # 1. premiere moitie
        vitesse = etalonner()
        mi = budget / 2
        code = _lancer(_croissance(travail, train, budget, ["--sortie", "etat.pt", "--arret", str(mi)]),
                       travail, mi + MARGE, log)
        if code != 0 or not (travail / "etat.pt").exists():
            return echec(code, "premiere moitie")
        r_mi = _mesure(travail, travail / "etat.pt", val, octets=OCTETS_MI)
        if not r_mi.get("ok"):
            r_mi["duree"] = duree()
            return r_mi
        bpb_mi = r_mi["bpb"]
        machine_lente = ref_vitesse is not None and vitesse < ref_vitesse * LENTEUR
        if ref_mi is not None and not machine_lente and bpb_mi > ref_mi * (1 + coupe):
            return {"ok": False, "coupee": True, "bpb_mi": bpb_mi, "vitesse": vitesse, "duree": duree(),
                    "raison": f"coupee a mi-chemin : {bpb_mi:.4f} contre {ref_mi:.4f} pour le parent au meme moment"}

        # 2. seconde moitie
        code = _lancer(_croissance(travail, train, budget, ["--sortie", "modele.pt", "--reprendre", "etat.pt"]),
                       travail, budget - mi + MARGE, log)
        if code != 0 or not (travail / "modele.pt").exists():
            return echec(code, "seconde moitie")
        res = _mesure(travail, travail / "modele.pt", val, controle)
        if res.get("ok"):
            import torch
            etat = torch.load(travail / "modele.pt", map_location="cpu", weights_only=False)
            torch.save({k: etat[k] for k in ("genes", "vocab", "poids")}, graine / "modele.pt")
    res["bpb_mi"] = bpb_mi
    res["vitesse"] = vitesse
    if machine_lente:
        res["machine_lente"] = round(vitesse / ref_vitesse, 2)
    res["duree"] = duree()
    return res


if __name__ == "__main__":
    import argparse
    a = argparse.ArgumentParser()
    a.add_argument("graine")
    a.add_argument("--donnees", default="donnees")
    a.add_argument("--budget", type=float, default=293)
    a.add_argument("--ref-mi", type=float)
    o = a.parse_args()
    d = Path(o.donnees)
    print(json.dumps(evaluer(o.graine, d / "train.bin", d / "val.bin", o.budget, d / "test.bin", o.ref_mi), indent=2))
