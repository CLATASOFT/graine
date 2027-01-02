"""L'evolution : une population de graines, une archive, un critique, la selection par le juge.

  python environnement/evolve.py --chercheur claude --critique claude --generations 1

A chaque generation, N graines filles naissent de parents choisis dans l'archive (tournoi).
Chaque fille passe d'abord le critique (doublon, syntaxe, relecture optionnelle), puis pousse ;
le juge la coupe a mi-chemin si elle est nettement plus mauvaise que son parent, sinon la mesure
sur le texte de mesure (selection) et sur le texte de controle cache. Tout est garde dans l'archive,
et archive/tableau.html montre l'evolution, lisible sur telephone.
Rien ne demarre sans ta confirmation (sauf --oui), et la boucle s'arrete apres le nombre de
generations que tu autorises. Relancer la commande reprend la ou l'archive s'est arretee.
"""
import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))
import critique  # noqa: E402
import memoire  # noqa: E402
import juge  # noqa: E402
import planificateur  # noqa: E402
import reseau  # noqa: E402
import tableau  # noqa: E402

CHERCHEURS = ("aleatoire", "claude", "api", "soi", "memo")


def charger(archive):
    f = archive / "journal.json"
    return json.loads(f.read_text()) if f.exists() else []


def surajustement(journal):
    """Alerte si la meilleure graine actuelle bat la precedente sur la mesure mais perd sur le controle."""
    meilleures, m = [], None
    for e in journal:
        if e.get("ok") and e.get("bpb_controle") is not None and (m is None or e["bpb"] < m["bpb"]):
            m = e
            meilleures.append(e)
    if len(meilleures) < 2:
        return ""
    a, b = meilleures[-2], meilleures[-1]
    if b["bpb_controle"] > a["bpb_controle"]:
        return (f"Surajustement possible : {b['id']} bat {a['id']} sur la mesure ({b['bpb']:.4f} < {a['bpb']:.4f}) "
                f"mais perd sur le contrôle caché ({b['bpb_controle']:.4f} > {a['bpb_controle']:.4f}).")
    return ""


def sauver(archive, journal):
    (archive / "journal.json").write_text(json.dumps(journal, indent=2, ensure_ascii=False))
    ok = sorted([e for e in journal if e["ok"]], key=lambda e: e["bpb"])
    if ok:
        (archive / "meilleure.txt").write_text(f"{ok[0]['id']}  bpb {ok[0]['bpb']:.4f}\n")
    alerte = surajustement(journal)
    tableau.ecrire(archive, alerte)
    return alerte


def historique(journal, n=31):
    """Ce que voit le chercheur : jamais le score de controle."""
    lignes = []
    for e in journal[-n:]:
        s = f"bpb {e['bpb']:.4f}" if e["ok"] else f"rejetee ({e.get('raison', '')[:120]})"
        lignes.append(f"- {e['id']} (parent {e.get('parent')}) : {s} - {e.get('note', '').strip()[:300]}")
    return "\n".join(lignes) or "(vide)"


def tournoi(valides, rng, k=3):
    return min(rng.sample(valides, min(k, len(valides))), key=lambda e: e["bpb"])


def elaguer(archive, journal, garder):
    """Garde les poids des meilleures graines seulement (disque)."""
    ok = sorted([e for e in journal if e["ok"]], key=lambda e: e["bpb"])
    for e in ok[garder:]:
        p = archive / e["id"] / "modele.pt"
        if p.exists():
            p.unlink()


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--graine", default="graine")
    a.add_argument("--donnees", default="donnees")
    a.add_argument("--archive", default="archive")
    a.add_argument("--budget", type=float, default=293, help="secondes de croissance par graine")
    a.add_argument("--enfants", type=int, default=7, help="graines filles par generation")
    a.add_argument("--generations", type=int, default=1)
    a.add_argument("--chercheur", default="aleatoire", choices=CHERCHEURS)
    a.add_argument("--chercheurs", help="chercheurs que l'orchestrateur peut alterner, ex. claude,soi,aleatoire "
                                         "(par defaut : --chercheur seul)")
    a.add_argument("--critique", default="aucune", choices=("aucune", "claude", "api"),
                   help="relecture avant GPU (doublons et syntaxe sont toujours verifies)")
    a.add_argument("--meta", default="aucune", choices=("aucune", "claude", "api"),
                   help="meta-agent : relit la memoire des idees et ecrit les lecons (toutes les 3 generations)")
    a.add_argument("--direction", default="aucune", choices=("aucune", "claude", "api"),
                   help="planificateur LLM : fixe 1 a 3 pistes par generation, suivies par les chercheurs")
    a.add_argument("--delai", type=int, default=1801, help="secondes max pour que le chercheur reponde")
    a.add_argument("--garder", type=int, default=5, help="nombre de modeles dont on garde les poids")
    a.add_argument("--prix-heure", type=float, default=2.5, help="prix d'une heure de GPU, pour l'estimation")
    a.add_argument("--oui", action="store_true", help="ne pas demander de confirmation")
    a.add_argument("--relais", help="adresse du relais, ex. https://graine.clatasoft.com : publie les graines, "
                                    "importe et confirme celles des autres iles")
    a.add_argument("--migrants", type=int, default=2, help="graines importees du reseau par generation")
    a.add_argument("--sans-conteneur", action="store_true",
                   help="DANGEREUX : executer les graines du reseau hors conteneur (tests seulement)")
    o = a.parse_args()

    chercheurs = [c.strip() for c in (o.chercheurs or o.chercheur).split(",") if c.strip()]
    for c in chercheurs:
        if c not in CHERCHEURS:
            sys.exit(f"Chercheur inconnu : {c} (possibles : {', '.join(CHERCHEURS)})")
    archive = Path(o.archive)
    archive.mkdir(exist_ok=True)
    relais = None
    if o.relais:
        if not os.environ.get("JUGE_DOCKER_IMAGE") and not o.sans_conteneur:
            sys.exit("Mode reseau : les graines des autres iles sont du code ecrit par des inconnus. Elles ne "
                     "s'executent que dans un conteneur sans reseau. Definis JUGE_DOCKER_IMAGE "
                     "(ex. export JUGE_DOCKER_IMAGE=pytorch/pytorch:latest) puis relance.")
        relais = reseau.Relais(o.relais, archive, os.environ.get("ANCRE_JETON"))
        print(f"Reseau : ile {relais.ile[:8]}… -> {o.relais} (envoi : graines, scores, type de machine ; "
              f"rien de personnel){' - ANCRE' if relais.jeton else ''}")
    d = Path(o.donnees)
    train, val, controle = d / "train.bin", d / "val.bin", d / "test.bin"
    for f in (train, val):
        if not f.exists():
            sys.exit(f"Donnees absentes : {f}. Lance d'abord environnement/prepare.py")
    if not controle.exists():
        print("Attention : pas de texte de controle cache (test.bin) ; le surajustement ne sera pas detecte. "
              "Refais prepare.py dans un nouveau dossier pour l'avoir.")
        controle = None
    journal = charger(archive)

    n_croissances = (o.enfants + (o.migrants if relais else 0)) * o.generations + (0 if journal else 1)
    heures = n_croissances * (o.budget + juge.MARGE) / 3600
    print(f"Prevu : au plus {n_croissances} croissances de {o.budget:.0f} s -> au plus {heures:.1f} h de GPU, "
          f"soit ~{heures * o.prix_heure:.0f} $ a {o.prix_heure} $/h (moins avec les coupes et les refus). "
          f"Chercheurs autorises : {', '.join(chercheurs)}. Critique : {o.critique}.")
    print(f"Memoire des idees : toujours. Meta-agent : {o.meta}. Direction : {o.direction}.")
    if "api" in chercheurs or "api" in (o.critique, o.meta, o.direction):
        print("Attention : 'api' est facture a l'usage en plus du GPU.")
    if not o.oui and input("Lancer ? [o/N] ").strip().lower() not in ("o", "oui", "y", "yes"):
        sys.exit("Rien n'a ete lance.")

    if not journal:
        gid = "g000-00"
        shutil.copytree(o.graine, archive / gid)
        print(f"{gid} : graine d'origine, croissance...", flush=True)
        r = juge.evaluer(archive / gid, train, val, o.budget, controle)
        journal.append({"id": gid, "parent": None, "chercheur": "origine", "note": "graine d'origine",
                        "empreinte": critique.empreinte(archive / gid), "budget": o.budget, **r,
                        "t": time.strftime("%Y-%m-%d %H:%M")})
        (archive / gid / "score.json").write_text(json.dumps(r, indent=2))
        sauver(archive, journal)
        print(f"   -> {r.get('bpb', r.get('raison'))}")
        if relais and r.get("ok"):
            p = relais.publier(archive / gid, journal[0]["empreinte"], 0.0, r["bpb"], note="graine de reference")
            journal[0]["id_reseau"] = p.get("id")
            sauver(archive, journal)

    ref = journal[0]
    def gain_rel(bpb):
        return (ref["bpb"] - bpb) / ref["bpb"] if ref.get("ok") else 0.0

    def publier(entree, dossier):
        if not (relais and entree.get("ok")) or gain_rel(entree["bpb"]) <= 0:
            return                          # le reseau ne recoit que les graines qui battent la reference
        par = next((e for e in journal if e["id"] == entree.get("parent")), {})
        p = relais.publier(dossier, ref["empreinte"], gain_rel(entree["bpb"]), entree["bpb"],
                           par.get("id_reseau"), entree.get("note", ""))
        if p.get("id"):
            entree["id_reseau"] = p["id"]
        else:
            print(f"   (relais : {p.get('erreur')})", flush=True)

    def migrer(gen):
        """Importe des graines d'autres iles, les fait pousser ici, et confirme ou refuse au relais."""
        if not (relais and o.migrants and ref.get("ok")):
            return
        connues = {e.get("id_reseau") for e in journal}
        venues = [m for m in relais.meilleures(ref["empreinte"], o.migrants + len(connues)) if m["id"] not in connues]
        for j, m in enumerate(venues[:o.migrants]):
            mid = f"g{gen:03d}-m{j}"
            dossier = archive / mid
            reseau.installer_migrant(m, dossier, archive / ref["id"] / "reproduce.py")
            print(f"{mid} : migrante du reseau ({m['statut']}), croissance ici...", flush=True)
            connus_local = {e["empreinte"]: e["id"] for e in journal if e.get("empreinte")}
            accepte, raison, emp = critique.critiquer(archive / ref["id"], dossier, connus_local)
            if accepte:
                r = juge.evaluer(dossier, train, val, o.budget, controle)
            else:
                r = {"ok": False, "refusee": True, "raison": raison}
            (dossier / "score.json").write_text(json.dumps(r, indent=2))
            entree = {"id": mid, "parent": None, "chercheur": "migration", "budget": o.budget,
                      "empreinte": emp, "id_reseau": m["id"], "note": (dossier / "note.md").read_text(),
                      **r, "t": time.strftime("%Y-%m-%d %H:%M")}
            journal.append(entree)
            sauver(archive, journal)
            if r.get("ok"):
                relais.confirmer(m["id"], True, gain_rel(r["bpb"]))
                print(f"   -> bpb {r['bpb']:.4f}, gain ici {gain_rel(r['bpb']) * 100:.2f} % : confirmation envoyee", flush=True)
            else:
                relais.confirmer(m["id"], False, raison=r.get("raison", ""))
                print(f"   -> {r.get('raison', '')[:160]} : refus envoye", flush=True)

    gen0 = max(int(e["id"][1:4]) for e in journal) + 1
    rng = random.Random(len(journal))
    for gen in range(gen0, gen0 + o.generations):
        migrer(gen)
        valides = [e for e in journal if e["ok"]]
        if not valides:
            sys.exit("Aucune graine valide dans l'archive : corrige la graine d'origine.")
        plan = planificateur.planifier(journal, o.enfants, chercheurs, surajustement(journal))
        plans_f = archive / "plans.json"
        plans = json.loads(plans_f.read_text()) if plans_f.exists() else []
        memoire.lecons(archive, journal, gen, None if o.meta == "aucune" else o.meta, o.delai)
        pistes = memoire.direction(archive, journal, plan, None if o.direction == "aucune" else o.direction,
                                   o.enfants, o.delai)
        evitees = memoire.evitees(memoire.graphe(journal))
        plans.append({"generation": gen, **plan, "pistes": pistes, "t": time.strftime("%Y-%m-%d %H:%M")})
        plans_f.write_text(json.dumps(plans, indent=2, ensure_ascii=False))
        print(f"\n== Generation {gen} - plan : {plan['mode']} - {plan['raison']}", flush=True)
        for pst in pistes:
            print(f"   piste : {pst[:200]}", flush=True)
        if evitees:
            print(f"   idees evitees (essayees sans aucun gain) : {', '.join(sorted(evitees))[:300]}", flush=True)
        env = {**os.environ, "FORCE_MUTATION": str(plan["force"]), "CONSIGNE_PLAN": plan["consigne"]}
        noms, poids = list(plan["chercheurs"]), list(plan["chercheurs"].values())
        for i in range(o.enfants):
            if rng.random() < plan["exploration"]:
                parent = rng.choice(valides)            # une branche quelconque de l'archive, meme ancienne
            else:
                parent = tournoi(valides, rng, plan["tournoi"])
            autres = [e for e in valides if e["id"] != parent["id"]]
            autre = rng.choice(autres) if autres and rng.random() < plan["croisement"] else None
            chercheur = rng.choices(noms, weights=poids)[0]
            cid = f"g{gen:03d}-{i:02d}"
            fille = archive / cid
            hist_txt = memoire.pour_le_chercheur(journal, archive)
            env_fille = dict(env)
            if pistes:
                env_fille["CONSIGNE_PLAN"] = (plan["consigne"] + "\nPISTE A SUIVRE POUR CETTE FILLE : "
                                              + pistes[i % len(pistes)]).strip()
            hist = archive / "historique.txt"
            hist.write_text(hist_txt)
            cmd = [sys.executable, str(archive / parent["id"] / "reproduce.py"),
                   "--parent", str(archive / parent["id"]), "--sortie", str(fille),
                   "--chercheur", chercheur, "--journal", str(hist),
                   "--hasard", str(rng.randrange(1 << 30)), "--delai", str(o.delai)]
            if autre:
                cmd += ["--autre", str(archive / autre["id"])]
            print(f"{cid} <- {parent['id']} ({chercheur}) : reproduction...", flush=True)
            entree = {"id": cid, "parent": parent["id"], "autre": autre["id"] if autre else None,
                      "chercheur": chercheur, "plan": plan["mode"], "budget": o.budget}
            try:
                rp = subprocess.run(cmd, capture_output=True, text=True, timeout=o.delai + 120, env=env_fille)
                echec_repro = None if fille.exists() else (rp.stderr or rp.stdout)[-600:]
            except subprocess.TimeoutExpired:
                echec_repro = "reproduction hors delai"
            if not echec_repro:
                memo = memoire.questions_reponses(journal)
                if memo:                      # MeMo : la fille apprendra la memoire de sa lignee en poussant
                    (fille / "memoire.md").write_text(memo)
            if echec_repro:
                r = {"ok": False, "raison": f"reproduction en echec : {echec_repro}"}
                note = ""
            else:
                note = (fille / "note.md").read_text() if (fille / "note.md").exists() else ""
                print(f"   {note.strip()[:200]}", flush=True)
                connues = {e["empreinte"]: e["id"] for e in journal if e.get("empreinte")}
                accepte, raison, emp = critique.critiquer(
                    archive / parent["id"], fille, connues, hist_txt,
                    None if o.critique == "aucune" else o.critique, o.delai)
                deja = [x for x in memoire.idees_de(note) if x in evitees]
                if accepte and deja:
                    accepte, raison = False, f"idee deja essayee sans aucun gain : {', '.join(deja)}"
                entree["empreinte"] = emp
                if not accepte:
                    r = {"ok": False, "refusee": True, "raison": raison}
                else:
                    meme_budget = parent.get("budget") == o.budget
                    r = juge.evaluer(fille, train, val, o.budget, controle,
                                     parent.get("bpb_mi") if meme_budget else None,
                                     parent.get("vitesse") if meme_budget else None, plan["coupe"])
                (fille / "score.json").write_text(json.dumps(r, indent=2))
            journal.append({**entree, "note": note, **r, "t": time.strftime("%Y-%m-%d %H:%M")})
            publier(journal[-1], fille)
            alerte = sauver(archive, journal)
            if r["ok"]:
                gain = parent["bpb"] - r["bpb"]
                ctl = f", controle {r['bpb_controle']:.4f}" if r.get("bpb_controle") is not None else ""
                lent = f", machine a {r['machine_lente']:.0%} de sa vitesse : pas de coupe" if r.get("machine_lente") else ""
                print(f"   -> bpb {r['bpb']:.4f} ({'+' if gain >= 0 else ''}{gain:.4f} vs parent{ctl}{lent})", flush=True)
            else:
                print(f"   -> {r['raison'][:200]}", flush=True)
            if alerte:
                print(f"   !! {alerte}", flush=True)
            valides = [e for e in journal if e["ok"]]
        elaguer(archive, journal, o.garder)

    ok = sorted([e for e in journal if e["ok"]], key=lambda e: e["bpb"])
    if not ok:
        sys.exit("Aucune graine valide.")
    print("\nClassement :")
    for e in ok[:5]:
        ctl = f" controle {e['bpb_controle']:.4f}" if e.get("bpb_controle") is not None else ""
        print(f"  {e['id']}  bpb {e['bpb']:.4f}{ctl}  {e.get('note', '').strip()[:100]}")
    print(f"\nSuivi : {archive / 'tableau.html'}   Generation suivante : relance la meme commande.")


if __name__ == "__main__":
    main()
