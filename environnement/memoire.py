"""La memoire : le graphe des idees essayees, les lecons qu'on en tire, et la direction de chaque generation.

Trois roles, tous dans l'environnement (une lignee ne peut pas reecrire sa propre memoire) :
  graphe     chaque fille est reliee a l'idee qu'elle a essayee (ex. « tetes en baisse »), avec son issue :
             gain, perte, coupee a mi-chemin, rejetee, refusee. Sauve dans archive/memoire.json ;
  lecons     le meta-agent relit le graphe et ecrit archive/lecons.md : ce qui marche, ce qui echoue
             toujours, ce qui fait planter. Regles gratuites a chaque generation ; relecture par un LLM
             (claude -p ou api) toutes les 3 generations si --meta le demande ;
  direction  le planificateur (LLM couteux, --direction) lit la memoire et les lecons et fixe 1 a 3 pistes
             pour la generation ; les proposeurs (--chercheurs) ecrivent les filles le long de ces pistes.
Le score de controle cache n'entre jamais dans la memoire : elle sert a choisir, le controle sert a verifier.
"""
import json
import os
import re
import subprocess
from pathlib import Path

CHANGE = re.compile(r"(\w+) (\[[^\]]*\]|-?\d+)->(\[[^\]]*\]|-?\d+)")
MIN_ESSAIS = 3          # a partir de combien d'essais une idee sans aucun gain est evitee
TOUS_LES = 3            # frequence de la relecture des lecons par un LLM (en generations)


def _valeur(t):
    v = json.loads(t)
    return v[0] / v[1] if isinstance(v, list) and len(v) == 2 and v[1] else v


def idees_de(note):
    """Les idees d'une fille, lues dans sa note : « gene:hausse » pour une mutation, sinon la note elle-meme."""
    note = (note or "").strip()
    trouves = []
    for k, a, b in CHANGE.findall(note.split("genes changes :", 1)[-1] if "genes changes :" in note else ""):
        try:
            va, vb = _valeur(a), _valeur(b)
        except (ValueError, TypeError):
            continue
        if va != vb:
            trouves.append(f"{k}:{'hausse' if vb > va else 'baisse'}")
    if trouves:
        return trouves
    ligne = note.splitlines()[0][:160] if note else ""
    if ligne and "mutation pure" not in ligne and not ligne.startswith("chercheur aleatoire"):
        return ["code:" + ligne]
    return []


def issue(e, parents):
    if e.get("refusee"):
        return "refusee"
    if e.get("coupee"):
        return "coupee"
    if not e.get("ok"):
        return "rejetee"
    p = parents.get(e.get("parent"))
    if p and p.get("ok"):
        return "gain" if e["bpb"] < p["bpb"] else "perte"
    return "mesuree"


def graphe(journal):
    par_id = {e["id"]: e for e in journal}
    idees = {}
    for e in journal:
        if not e.get("parent"):
            continue
        s = issue(e, par_id)
        p = par_id.get(e["parent"], {})
        delta = (p["bpb"] - e["bpb"]) if s in ("gain", "perte") else None
        ids = idees_de(e.get("note"))
        raison = (e.get("raison") or "").strip().splitlines()[-1][:160] if s == "rejetee" and e.get("raison") else ""
        # un plantage est attribue aux idees dont le gene apparait dans le message d'erreur, sinon a toutes
        coupables = [i for i in ids if raison and i.split(":")[0].rstrip("0123456789").lower() in raison.lower()]
        for i in ids:
            n = idees.setdefault(i, {"essais": 0, "gain": 0, "perte": 0, "coupee": 0, "rejetee": 0,
                                     "refusee": 0, "mesuree": 0, "ecarts": [], "graines": [], "raisons": []})
            n["essais"] += 1
            n[s] += 1
            n["graines"].append(e["id"])
            if delta is not None:
                n["ecarts"].append(round(delta, 4))
            if raison and (i in coupables or not coupables):
                n["raisons"].append(raison)
    return {"idees": idees,
            "lignee": [{"id": e["id"], "parent": e.get("parent"), "autre": e.get("autre"),
                        "bpb": e.get("bpb") if e.get("ok") else None} for e in journal]}


def evitees(g):
    """Idees essayees au moins MIN_ESSAIS fois sans jamais un gain : le critique les refuse avant le GPU."""
    return {i for i, n in g["idees"].items() if n["essais"] >= MIN_ESSAIS and n["gain"] == 0}


def texte(g, n=41):
    """La memoire lisible par le chercheur : les idees les plus essayees, avec leur bilan."""
    lignes = []
    tri = sorted(g["idees"].items(), key=lambda kv: (-kv[1]["essais"], kv[0]))[:n]
    for i, s in tri:
        moy = f", ecart moyen {sum(s['ecarts']) / len(s['ecarts']):+.4f} bpb" if s["ecarts"] else ""
        lignes.append(f"- {i} : {s['essais']} essai(s) - {s['gain']} gain, {s['perte']} perte, "
                      f"{s['coupee']} coupee, {s['rejetee']} rejetee, {s['refusee']} refusee{moy}")
    return "\n".join(lignes) or "(aucune idee essayee)"


def regles(g):
    """Les lecons gratuites, tirees du graphe sans LLM."""
    l = []
    for i, s in sorted(g["idees"].items()):
        if s["essais"] >= 2 and s["gain"] and s["gain"] >= s["essais"] / 2:
            l.append(f"PROMETTEUR - {i} : {s['gain']}/{s['essais']} gains.")
        if i in evitees(g):
            l.append(f"A EVITER - {i} : {s['essais']} essais, aucun gain (refuse avant le GPU).")
        for r in set(s["raisons"]):
            l.append(f"FAIT PLANTER - {i} : {r}")
    return l


def _llm(mode, texte_, delai, modele_env, defaut):
    if mode == "claude":
        r = subprocess.run(["claude", "-p", "--output-format", "text"], input=texte_,
                           capture_output=True, text=True, timeout=delai)
        if r.returncode != 0 or not r.stdout.strip():
            raise RuntimeError((r.stderr or r.stdout or "sans reponse").strip()[:200])
        return r.stdout.strip()
    import anthropic
    client = anthropic.Anthropic(timeout=delai)
    rep = client.messages.create(model=os.environ.get(modele_env, defaut), max_tokens=2003,
                                 messages=[{"role": "user", "content": texte_}])
    return rep.content[0].text.strip()


def lecons(archive, journal, generation, mode=None, delai=601):
    """Le meta-agent : ecrit archive/lecons.md et renvoie son texte."""
    g = graphe(journal)
    (Path(archive) / "memoire.json").write_text(json.dumps(g, indent=1, ensure_ascii=False))
    base = regles(g)
    distille = ""
    f = Path(archive) / "lecons.md"
    if mode and generation % TOUS_LES == 0:
        consigne = ("Tu es le meta-agent d'une evolution de graines qui font pousser des modeles de langage "
                    "(score : bits par octet, plus bas = meilleur, temps de croissance fixe). Voici le bilan de "
                    "toutes les idees essayees et les regles deja tirees. Ecris au plus 7 lecons courtes, "
                    "concretes, qui aideront les prochains chercheurs : ce qui marche, ce qui echoue toujours, "
                    "ce qui fait planter, et ce qui n'a pas encore ete essaye alors que ce serait logique. "
                    "Une lecon par ligne, commencant par « - ».\n\nIdees :\n" + texte(g, 97) +
                    "\n\nRegles :\n" + "\n".join(base))
        try:
            brut = _llm(mode, consigne, delai, "MODELE_META", "claude-sonnet-5-6")
            distille = "\n".join(l.strip() for l in brut.splitlines() if l.strip().startswith("-"))[:4001]
            if not distille:
                raise RuntimeError("reponse sans lecon")
        except Exception as e:  # la memoire ne doit jamais arreter l'evolution
            distille = f"(relecture indisponible : {e.__class__.__name__})"
    elif f.exists():
        ancien = f.read_text()
        if "## Lecons du meta-agent" in ancien:
            distille = ancien.split("## Lecons du meta-agent", 1)[1].split("\n## ", 1)[0].strip()
    t = "## Regles tirees du graphe\n" + ("\n".join(base) or "(pas encore assez d'essais)")
    if distille:
        t += "\n\n## Lecons du meta-agent\n" + distille
    f.write_text(t + "\n")
    return t


def direction(archive, journal, plan, mode, enfants, delai=601):
    """Le planificateur couteux : 1 a 3 pistes pour la generation, reparties entre les filles."""
    if not mode:
        return []
    ok = sorted([e for e in journal if e.get("ok")], key=lambda e: e["bpb"])[:5]
    meilleures = "\n".join(f"- {e['id']} bpb {e['bpb']:.4f} : {(e.get('note') or '').strip()[:200]}" for e in ok)
    lecons_txt = (Path(archive) / "lecons.md").read_text() if (Path(archive) / "lecons.md").exists() else ""
    consigne = (f"Tu planifies la prochaine generation ({enfants} graines filles) d'une evolution de graines qui "
                "font pousser des modeles de langage (bits par octet, plus bas = meilleur, temps fixe). "
                f"Mode de l'orchestrateur : {plan['mode']} ({plan['raison']}).\n\nMeilleures graines :\n{meilleures}"
                f"\n\nMemoire des idees :\n{texte(graphe(journal))}\n\n{lecons_txt}\n\n"
                "Donne 1 a 3 pistes distinctes, nettes, qui n'ont pas deja echoue. Une piste par ligne, "
                "commencant par « PISTE : ». Rien d'autre.")
    try:
        brut = _llm(mode, consigne, delai, "MODELE_PLAN", "claude-opus-5-6")
    except Exception:
        return []
    return [l.split(":", 1)[1].strip() for l in brut.splitlines() if l.strip().upper().startswith("PISTE")][:3]


def pour_le_chercheur(journal, archive, n=31):
    """Ce que lit le chercheur : memoire des idees, lecons, puis les dernieres filles. Jamais le controle."""
    lecons_txt = (Path(archive) / "lecons.md").read_text() if (Path(archive) / "lecons.md").exists() else ""
    dernieres = []
    for e in journal[-n:]:
        s = f"bpb {e['bpb']:.4f}" if e.get("ok") else f"rejetee ({e.get('raison', '')[:120]})"
        dernieres.append(f"- {e['id']} (parent {e.get('parent')}) : {s} - {(e.get('note') or '').strip()[:300]}")
    return ("MEMOIRE DES IDEES (toutes les filles depuis le debut) :\n" + texte(graphe(journal)) +
            "\n\nLECONS :\n" + (lecons_txt or "(aucune)") +
            "\n\nDERNIERES FILLES :\n" + ("\n".join(dernieres) or "(vide)"))


def questions_reponses(journal, taille=11003):
    """Le corpus MeMo : la memoire de la lignee en questions/reponses courtes, a apprendre par le modele.

    Ecrit dans chaque fille (memoire.md), il entre dans le germe que grow.py melange a l'entrainement :
    le modele apprend sa memoire en meme temps que la langue, et le chercheur « memo » l'interroge.
    Seules les idees de genes y figurent (une reponse doit pouvoir diriger une mutation).
    """
    g = graphe(journal)
    bonnes, mauvaises, faits = [], [], []
    for i, s in g["idees"].items():
        if i.startswith("code:"):
            continue
        faits.append(f"Q: {i} ? R: {s['gain']} gain sur {s['essais']}\n")
        if s["gain"]:
            bonnes += [f"Q: idee prometteuse ? R: {i}\n"] * s["gain"]
        elif s["essais"] >= 2:
            mauvaises.append(f"Q: idee a eviter ? R: {i}\n")
    if not bonnes:
        return ""
    bloc = "".join(bonnes + mauvaises + faits)
    return (bloc * max(1, taille // len(bloc)))[:taille]
