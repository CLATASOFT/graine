"""Le planificateur : avant chaque generation, l'orchestrateur relit l'archive et re-planifie.

Il change la strategie, jamais le budget : le nombre de filles, le temps de croissance et le nombre de
generations restent ceux que tu as autorises. Il ne choisit un chercheur que parmi ceux que tu as
autorises (--chercheurs), et n'utilise jamais le score de controle pour choisir une graine.

Regles, de la plus urgente a la moins urgente :
  surajustement  la meilleure bat la precedente sur la mesure mais perd sur le controle
                 -> moins de pression de selection, et alerte pour renouveler le texte de mesure ;
  releve         le modele a deja ecrit lui-meme une fille acceptee et meilleure que son parent
                 -> plus de filles ecrites par le modele (si 'soi' est autorise) ;
  coupes         plus de la moitie des dernieres filles coupees ou rejetees
                 -> pas plus petits, selection plus stricte ;
  stagnation     aucun progres depuis deux generations
                 -> exploration : mutations plus fortes, croisements, branches anciennes de l'archive,
                    et coupe a mi-chemin plus tolerante (10 %) pour laisser leur chance aux idees lentes ;
  progres        sinon, on garde le cap.
"""

NORMAL = {"mode": "progres", "force": 1, "tournoi": 3, "exploration": 0.1, "croisement": 0.5, "consigne": "",
          "coupe": 0.05}


def _depuis_meilleur(journal):
    """Nombre de filles nees depuis la derniere amelioration du meilleur score."""
    best, depuis = None, 0
    for e in journal:
        if e.get("ok") and (best is None or e["bpb"] < best):
            best, depuis = e["bpb"], 0
        else:
            depuis += 1
    return depuis


def _releve(journal):
    par_id = {e["id"]: e for e in journal}
    for e in journal:
        p = par_id.get(e.get("parent"))
        if (e.get("chercheur") in ("soi", "memo") and e.get("ok") and p and p.get("ok") and e["bpb"] < p["bpb"]
                and "mutation pure" not in (e.get("note") or "")):
            return e["id"]
    return None


def planifier(journal, enfants, chercheurs, alerte=""):
    plan = dict(NORMAL)
    # Avant la releve, le modele n'ecrit qu'une petite part des filles : assez pour detecter le jour ou il
    # sait se reproduire, sans perdre de temps sur des filles qui retomberont presque toutes sur la mutation.
    poids = {c: (0.25 if c in ("soi", "memo") else 1.0) for c in chercheurs}
    recents = journal[-enfants:] if enfants else []
    echecs = sum(1 for e in recents if not e.get("ok") and not e.get("refusee"))
    depuis = _depuis_meilleur(journal)
    releve = _releve(journal)

    if alerte:
        plan.update(mode="surajustement", tournoi=2, exploration=0.25,
                    raison="la meilleure graine progresse sur la mesure mais recule sur le controle cache ; "
                           "pression de selection reduite. Renouvelle le texte de mesure (nouveau dossier "
                           "prepare.py) si l'alerte persiste.")
    elif releve and ("soi" in poids or "memo" in poids):
        for c in ("soi", "memo"):
            if c in poids:
                poids[c] = 3.0
        plan.update(mode="releve", raison=f"le modele a deja ecrit seul une fille meilleure ({releve}) : "
                                          "il ecrit maintenant la majorite des filles.")
    elif recents and echecs * 2 > len(recents):
        plan.update(mode="coupes", force=1, tournoi=5, exploration=0.0, croisement=0.25,
                    consigne="Beaucoup de filles recentes ont ete coupees ou rejetees : fais un changement "
                             "plus petit et plus sur que d'habitude.",
                    raison=f"{echecs} des {len(recents)} dernieres filles coupees ou rejetees : pas plus petits.")
    elif depuis >= 2 * enfants:
        plan.update(mode="stagnation", force=3, tournoi=2, exploration=0.3, croisement=0.75, coupe=0.1,
                    consigne="L'evolution stagne : ose une idee nettement plus audacieuse que les precedentes "
                             "(architecture, optimiseur ou donnees), pas un simple reglage.",
                    raison=f"aucun progres depuis {depuis} filles : exploration renforcee.")
    else:
        plan["raison"] = "progres en cours : on garde le cap."
    total = sum(poids.values())
    plan["chercheurs"] = {c: round(p / total, 3) for c, p in poids.items()}
    return plan
