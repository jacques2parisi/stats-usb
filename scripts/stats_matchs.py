"""Assemble les feuilles de stats reçues par mail et les croise avec le calendrier FFBB.

Entrées :
  travail/mails/index.json (écrit par boite_free.py), ou des fichiers passés en argument
  equipes.json, docs/data/<slug>.json (calendrier et scores officiels, écrits par releve.py)
Sorties :
  docs/data/stats-<slug>.json        collectif, public
  travail/stats-<slug>-prive.json    joueurs, chiffré ensuite par chiffrer.mjs

Règles :
  - Basket Stats App est la référence (stats, temps de jeu, fautes).
  - Un rapport n'est retenu que s'il correspond à un match du calendrier FFBB
    (même score, date proche) : c'est le calendrier qui donne journée, lieu et adversaire.
  - e-Marque ne sert qu'aux positions des tirs réussis, vérifiées par le nombre de tirs.
"""
import json
import re
import sys
import unicodedata
import zipfile
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import feuille_stats  # noqa: E402
import positions_tirs  # noqa: E402
import analyse_match  # noqa: E402

TRAVAIL = Path("travail")
FENETRE_JOURS = 4


def arrondi(x):
    return float(Decimal(str(x)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z0-9]", "", s.upper())


def jours(a, b):
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


def pieces():
    if len(sys.argv) > 1:
        return [{"fichier": f, "nom": Path(f).name, "recu": None} for f in sys.argv[1:]]
    idx = TRAVAIL / "mails" / "index.json"
    return json.load(open(idx, encoding="utf-8")) if idx.exists() else []


def lire_pieces(liste):
    """Sépare rapports Basket Stats App et zips e-Marque."""
    rapports, emarque, analyses = [], [], []
    for p in liste:
        f = Path(p["fichier"])
        if f.suffix.lower() == ".zip":
            dest = TRAVAIL / "zips" / f.stem
            dest.mkdir(parents=True, exist_ok=True)
            try:
                with zipfile.ZipFile(f) as z:
                    for n in z.namelist():
                        if n.lower().startswith("positiontir") and n.lower().endswith(".pdf") and "/" not in n:
                            cible = dest / Path(n).name
                            cible.write_bytes(z.read(n))
                            emarque.append({**p, "positiontir": str(cible), "nom_pt": Path(n).name})
            except zipfile.BadZipFile:
                print(f"zip illisible : {p['nom']}")
        elif f.suffix.lower() == ".pdf":
            if f.name.lower().startswith("positiontir"):
                emarque.append({**p, "positiontir": str(f), "nom_pt": f.name})
                continue
            try:
                txt = feuille_stats.texte_pdf(f).lower()
                if "basketballstatsassistant" in txt and "analyse du match" in txt:
                    a = analyse_match.lire(f)
                    a["recu"] = p.get("recu")
                    analyses.append(a)
                    continue
                if "basketstatsapp" not in txt:
                    continue
                r = feuille_stats.lire(f)
                r["recu"] = p.get("recu")
                r["nom_fichier"] = p["nom"]
                rapports.append(r)
            except Exception as e:
                print(f"rapport illisible ({p['nom']}) : {e}")
    return rapports, emarque, analyses


def indicateurs(t, poss, adv):
    """Indicateurs d'une équipe pour un match (t = totaux, adv = totaux adverses)."""
    def div(a, b, k=100):
        return arrondi(a / b * k) if b else None
    return {
        "pts": t["pts"], "poss": poss, "ortg": div(t["pts"], poss),
        "pct": div(t["tr"], t["tt"]), "efg": div(t["tr"] + 0.5 * t["r3"], t["tt"]),
        "pct2": div(t["r2"], t["t2"]), "pct3": div(t["r3"], t["t3"]), "pctlf": div(t["lfr"], t["lft"]),
        "t3": t["t3"], "part3": div(t["t3"], t["tt"]), "lft": t["lft"], "lf_rate": div(t["lft"], t["tt"]),
        "rebo": t["rebo"], "rebd": t["rebd"], "reb": t["reb"],
        "orb": div(t["rebo"], t["rebo"] + adv["rebd"]),
        "bp": t["bp"], "bp100": div(t["bp"], poss), "pd": t["pd"], "in": t["in"], "ct": t["ct"], "fp": t["fp"],
    }


def agreger(liste):
    """Moyennes sur un ensemble de matchs : pourcentages recalculés sur les sommes."""
    if not liste:
        return None
    n = len(liste)
    S = lambda cote, k: sum(m["t"][cote][k] or 0 for m in liste)  # noqa: E731
    P = lambda cote: sum(m["poss"] or 0 for m in liste)  # noqa: E731

    def bloc(cote, autre):
        def div(a, b, k=100):
            return arrondi(a / b * k) if b else None
        return {
            "pts": arrondi(S(cote, "pts") / n), "ortg": div(S(cote, "pts"), P(cote)),
            "pct": div(S(cote, "tr"), S(cote, "tt")), "efg": div(S(cote, "tr") + 0.5 * S(cote, "r3"), S(cote, "tt")),
            "pct2": div(S(cote, "r2"), S(cote, "t2")), "pct3": div(S(cote, "r3"), S(cote, "t3")),
            "pctlf": div(S(cote, "lfr"), S(cote, "lft")), "t3": arrondi(S(cote, "t3") / n),
            "lft": arrondi(S(cote, "lft") / n), "rebo": arrondi(S(cote, "rebo") / n),
            "rebd": arrondi(S(cote, "rebd") / n), "orb": div(S(cote, "rebo"), S(cote, "rebo") + S(autre, "rebd")),
            "bp": arrondi(S(cote, "bp") / n), "bp100": div(S(cote, "bp"), P(cote)),
            "pd": arrondi(S(cote, "pd") / n), "in": arrondi(S(cote, "in") / n), "fp": arrondi(S(cote, "fp") / n),
        }
    v = sum(1 for m in liste if m["res"] == "V")
    return {"n": n, "v": v, "d": n - v, "poss": arrondi(P("nous") / n),
            "nous": bloc("nous", "eux"), "eux": bloc("eux", "nous")}


def bloc_drive(u, a):
    """Moyennes d'une ligne du fichier collectif du coach, au format de agreger()."""
    if not u or not u.get("MJ"):
        return None
    n = u["MJ"]

    def div(x, y, k=100):
        return arrondi(x / y * k) if x is not None and y else None

    def cote(r, autre):
        return {"pts": r.get("PTS"), "pct": div(r.get("TR"), r.get("TT")),
                "efg": div((r.get("TR") or 0) + 0.5 * (r.get("R3") or 0), r.get("TT")),
                "pct2": div(r.get("R2"), r.get("T2")), "pct3": div(r.get("R3"), r.get("T3")),
                "pctlf": div(r.get("LFR"), r.get("LFT")), "t3": div(r.get("T3"), n, 1), "lft": div(r.get("LFT"), n, 1),
                "rebo": r.get("REBO"), "rebd": r.get("REBD"),
                "orb": div(r.get("REBO"), (r.get("REBO") or 0) + (autre.get("REBD") or 0)),
                "bp": r.get("BP"), "pd": r.get("PD") or None, "in": r.get("IN"), "fp": r.get("FP")}
    return {"n": n, "nous": cote(u, a or {}), "eux": cote(a or {}, u)}


def controle_drive(pub, prive, drive):
    """Compare nos calculs (Basket Stats App) aux moyennes du fichier du coach sur les mêmes matchs."""
    coll, indiv = drive.get("collectif", {}), drive.get("indiv", {})
    us, adv = coll.get("USB"), coll.get("Adv")
    if not us or not us.get("MJ"):
        return None, []
    n = int(us["MJ"])
    ms = sorted(pub, key=lambda m: m["j"])[:n]
    if len(ms) < n:
        return {"n": n, "ok": False, "texte": f"le fichier du coach couvre {n} matchs, nous n'en avons que {len(ms)}"}, []
    ids = {m["id"] for m in ms}
    ecarts = []

    def cmp(qui, cle, nous, eux, tol=0.051):
        if eux is None or nous is None:
            return
        if abs(nous - eux) > tol:
            ecarts.append(f"{qui} {cle} : nous {nous}, fichier du coach {eux}")
    for nom_d, cote, autre in (("USB", "nous", "eux"), ("Adv", "eux", "nous")):
        r = coll.get(nom_d) or {}
        S = lambda k: sum(m["t"][cote][k] or 0 for m in ms)  # noqa: E731
        for k_d, k in (("TR", "tr"), ("TT", "tt"), ("R3", "r3"), ("T3", "t3"), ("R2", "r2"), ("T2", "t2"), ("LFR", "lfr"), ("LFT", "lft")):
            cmp("Équipe" if cote == "nous" else "Adversaires", k_d, S(k), r.get(k_d), 0)
        for k_d, k in (("PTS", "pts"), ("REBO", "rebo"), ("REBD", "rebd"), ("BP", "bp"), ("IN", "in"), ("FP", "fp")):
            cmp("Équipe" if cote == "nous" else "Adversaires", k_d, arrondi(S(k) / n), r.get(k_d), 0.051 if k != "pts" else 0.51)
    detail = []
    nos = {norm(f["nom"]): f for f in prive.values()}
    for nom_j, r in indiv.items():
        f = nos.get(norm(nom_j))
        if not f:
            detail.append(f"{nom_j} : présent dans le fichier du coach, absent de nos feuilles")
            continue
        lm = [x for x in f["matchs"] if x["id"] in ids]
        avant = len(ecarts)
        if r.get("MJ") is not None and len(lm) != r["MJ"]:
            ecarts.append(f"{nom_j} matchs joués : nous {len(lm)}, fichier du coach {r['MJ']}")
        if lm:
            k_n = len(lm)
            # le fichier du coach compte les minutes entières (secondes ignorées) et arrondit à sa façon
            cmp(nom_j, "MIN", round(sum(x["min"] // 60 for x in lm) / k_n, 2), r.get("MIN"), 0.051)
            for k_d, k in (("PTS", "pts"), ("REB", "reb"), ("PD", "pd"), ("BP", "bp"), ("IN", "in"), ("FP", "fp")):
                cmp(nom_j, k_d, round(sum(x[k] or 0 for x in lm) / k_n, 2), r.get(k_d), 0.051 + 0.01 * (k_d == "BP"))
            for k_d, k in (("LFT", "lft"), ("TT", "tt"), ("T2", "t2"), ("T3", "t3")):
                cmp(nom_j, k_d, sum(x[k] or 0 for x in lm), r.get(k_d), 0)
        detail.extend(ecarts[avant:])
        del ecarts[avant:]
    ok = not ecarts and not detail
    texte = (f"J{ms[0]['j']} à J{ms[-1]['j']} ({n} matchs) : tout correspond au fichier du coach" if ok else
             f"J{ms[0]['j']} à J{ms[-1]['j']} ({n} matchs) : {len(ecarts) + len(detail)} écart(s) avec le fichier du coach")
    return {"n": n, "ok": ok, "texte": texte, "equipe": ecarts}, detail


def trouver_match(r, equipes, cal):
    """Match du calendrier correspondant au rapport : score identique, date proche."""
    nous, eux = r["totaux"][r["equipe"]]["pts"], r["totaux"][r["adversaire"]]["pts"]
    dates = [d for d in (r.get("date"), r.get("recu")) if d]
    cands = []
    for e in equipes:
        us = e["equipe"]
        for m in cal.get(e["slug"], {}).get("matches", []):
            if us not in (m["h"], m["a"]):
                continue
            dom = m["h"] == us
            x, y = (m["sh"], m["sa"]) if dom else (m["sa"], m["sh"])
            if (x, y) != (nous, eux):
                continue
            ecart = min(jours(d, m["di"]) for d in dates) if dates and m.get("di") else 0
            cands.append((e, m, dom, ecart))
    proches = [c[:3] for c in cands if c[3] <= FENETRE_JOURS]
    if proches:
        return proches
    # date du fichier ou du mail trop éloignée : on accepte un score unique à moins de 15 jours
    loin = [c[:3] for c in cands if c[3] <= 15]
    if len(loin) == 1:
        r["date_douteuse"] = True
    return loin if len(loin) == 1 else []


def associer_joueurs(joueurs_bsa, blocs_emarque):
    """Associe les joueurs e-Marque (ordre des numéros) aux joueurs Basket Stats App."""
    tri = sorted(joueurs_bsa, key=lambda j: j["num"])
    if len(tri) != len(blocs_emarque):
        return None, f"{len(blocs_emarque)} joueurs sur e-Marque, {len(tri)} sur Basket Stats App"
    # Carte gardée telle qu'e-Marque la donne, même si un panier manque ou est en trop
    ecarts = [f"n° {j['num']} : {len(b['tirs'])} tirs placés pour {j['tr']} réussis"
              for j, b in zip(tri, blocs_emarque) if len(b["tirs"]) != (j["tr"] or 0)]
    return {j["num"]: b["tirs"] for j, b in zip(tri, blocs_emarque)}, ("; ".join(ecarts) or None)


def main():
    equipes = json.load(open("equipes.json", encoding="utf-8"))
    cal = {}
    for e in equipes:
        f = Path(f"docs/data/{e['slug']}.json")
        if f.exists():
            cal[e["slug"]] = json.load(open(f, encoding="utf-8"))
    rapports, emarque, analyses = lire_pieces(pieces())
    # Analyses déjà reçues (gardées chiffrées dans docs/data/analyses.json, déchiffrées par cache.mjs)
    stock_f = TRAVAIL / "analyses.json"
    stock = json.load(open(stock_f, encoding="utf-8")) if stock_f.exists() else []
    uniques = {}
    for a in analyses + stock:
        uniques.setdefault((a.get("nous"), a.get("eux"), a.get("date")), a)
    analyses = list(uniques.values())
    TRAVAIL.mkdir(exist_ok=True)
    json.dump(analyses, open(stock_f, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"{len(rapports)} rapport(s) Basket Stats App, {len(emarque)} fichier(s) de positions e-Marque, "
          f"{len(analyses)} analyse(s) de match")

    par_slug = {e["slug"]: {} for e in equipes}
    anomalies = {e["slug"]: [] for e in equipes}
    for r in rapports:
        nom = r["nom_fichier"]
        if not r["controle"]["ok"]:
            print(f"{nom} : contrôle des points en échec {r['controle']}")
        c = trouver_match(r, equipes, cal)
        if len(c) != 1:
            msg = "aucun match du calendrier ne correspond" if not c else f"{len(c)} matchs possibles"
            print(f"{nom} : {msg} (score {r['totaux'][r['equipe']]['pts']}-{r['totaux'][r['adversaire']]['pts']}, date {r.get('date')})")
            continue
        e, m, dom = c[0]
        cle = f"J{m['j']}-{norm(m['h'])[:6]}-{norm(m['a'])[:6]}"
        if cle in par_slug[e["slug"]]:
            continue  # rapport reçu deux fois
        par_slug[e["slug"]][cle] = {"r": r, "m": m, "dom": dom, "e": e}
        if r.get("date_douteuse"):
            anomalies[e["slug"]].append(f"J{m['j']} : date du fichier ({r.get('date')}) éloignée du match ({m.get('di')}), "
                                        "rapproché par le score")
        if r.get("lieu") and r["lieu"] != ("domicile" if dom else "extérieur"):
            anomalies[e["slug"]].append(f"J{m['j']} : le fichier indique {r['lieu']}, le calendrier FFBB dit "
                                        f"{'domicile' if dom else 'extérieur'} (calendrier retenu)")

    # Analyses de match (Basketball Stats Assistant) : même score, date proche
    for a in analyses:
        cands = []
        for slug, matchs in par_slug.items():
            for x in matchs.values():
                r = x["r"]
                if (r["totaux"][r["equipe"]]["pts"], r["totaux"][r["adversaire"]]["pts"]) != (a.get("nous"), a.get("eux")):
                    continue
                dates = [d for d in (a.get("date"), a.get("recu")) if d]
                ecart = min(jours(d, x["m"]["di"]) for d in dates) if dates and x["m"].get("di") else 0
                cands.append((ecart, slug, x))
        cands.sort(key=lambda c: c[0])
        if not cands or cands[0][0] > 15 or (len(cands) > 1 and cands[1][0] <= 15):
            print(f"{a['source']} : analyse sans match correspondant (score {a.get('nous')}-{a.get('eux')})")
            continue
        _, slug, x = cands[0]
        if x.get("analyse"):
            continue  # reçue deux fois
        x["analyse"] = a
        if not a["controle"]["ok"]:
            c = a["controle"]
            anomalies[slug].append(f"J{x['m']['j']} : analyse du match incohérente (+/- des cinq {c['pm_cinqs']} pour un écart "
                                   f"de {c['ecart']}, {c['temps_cinqs'] // 60} min de cinq relevées)")

    # Positions e-Marque : NAQ_PNM_A_75_EQUIPEDOM_EQUIPEEXT
    for p in emarque:
        nom = re.sub(r"^positiontir_", "", Path(p["nom_pt"]).stem, flags=re.I)
        trouve = None
        for slug, matchs in par_slug.items():
            code = re.search(r"/competitions/([a-z0-9]+)", next(e["source"] for e in equipes if e["slug"] == slug))
            if code and f"_{code.group(1).upper()}_" not in nom.upper():
                continue  # autre championnat (coupe, autre équipe du club)
            for cle, x in matchs.items():
                # noms parfois tronqués dans le fichier : on compare le début de chaque nom
                n_, h_, a_ = norm(nom), norm(x["m"]["h"])[:20], norm(x["m"]["a"])[:20]
                if h_ in n_ and a_ in n_ and n_.index(h_) < n_.rindex(a_):
                    trouve = x
        if not trouve:
            print(f"{p['nom_pt']} : pas de rapport Basket Stats App correspondant")
            continue
        try:
            pt = positions_tirs.lire(p["positiontir"])
        except Exception as ex:
            anomalies[trouve["e"]["slug"]].append(f"J{trouve['m']['j']} : positions de tirs illisibles ({ex})")
            continue
        r = trouve["r"]
        nous, eux = (pt["A"], pt["B"]) if trouve["dom"] else (pt["B"], pt["A"])
        tr_n, tr_e = r["totaux"][r["equipe"]]["tr"], r["totaux"][r["adversaire"]]["tr"]
        if len(nous["tirs"]) != tr_n or len(eux["tirs"]) != tr_e:
            anomalies[trouve["e"]["slug"]].append(
                f"J{trouve['m']['j']} : e-Marque place {len(nous['tirs'])}-{len(eux['tirs'])} tirs réussis, "
                f"Basket Stats App en compte {tr_n}-{tr_e} (carte gardée telle quelle, stats de Basket Stats App)")
        par_joueur, pb = associer_joueurs(r["joueurs"], nous["joueurs"])
        if pb:
            quoi = "carte gardée telle quelle" if par_joueur else "tirs par joueur non attribués"
            anomalies[trouve["e"]["slug"]].append(f"J{trouve['m']['j']} : {quoi} ({pb})")
        trouve["tirs"] = {"nous": nous["tirs"], "eux": eux["tirs"], "periodes": nous["periodes"],
                          "joueurs": par_joueur or {}}

    maintenant = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for e in equipes:
        slug = e["slug"]
        matchs = sorted(par_slug[slug].values(), key=lambda x: x["m"]["j"])
        if not matchs and not Path(f"docs/data/stats-{slug}.json").exists():
            continue
        pub, prive, analyses_privees = [], {}, {}
        for x in matchs:
            r, m, dom = x["r"], x["m"], x["dom"]
            tn, te = r["totaux"][r["equipe"]], r["totaux"][r["adversaire"]]
            poss = r["possessions"].get(r["equipe"], {}).get("total")
            poss_e = r["possessions"].get(r["adversaire"], {}).get("total")
            mid = f"J{m['j']}"
            tirs = x.get("tirs", {})
            pub.append({
                "id": mid, "j": m["j"], "date": m["d"], "di": m.get("di"),
                "lieu": "domicile" if dom else "extérieur", "adversaire": m["a"] if dom else m["h"],
                "nous": tn["pts"], "eux": te["pts"], "res": "V" if tn["pts"] > te["pts"] else "D",
                "poss": poss, "quarts": {"nous": r["quarts"][r["equipe"]]["q"], "eux": r["quarts"][r["adversaire"]]["q"]},
                "t": {"nous": tn, "eux": te},
                "i": {"nous": indicateurs(tn, poss, te), "eux": indicateurs(te, poss_e or poss, tn)},
                "banc": r["points_banc"], "titulaires": r["points_titulaires"],
                "tirs": {"nous": tirs.get("nous", []), "eux": tirs.get("eux", [])},
                "tirs_q": tirs.get("periodes", {}),
            })
            a = x.get("analyse")
            if a:
                pub[-1]["cles"] = a["cles"]
                pub[-1]["facteurs"] = a["facteurs"]
                noms = {j["num"]: j["nom"] for j in r["joueurs"]}
                nom = lambda n, d=None: noms.get(n) or d or f"n° {n}"  # noqa: E731
                analyses_privees[mid] = {
                    "j": m["j"], "adversaire": pub[-1]["adversaire"], "res": pub[-1]["res"],
                    "cinqs": [{"noms": sorted(nom(n) for n in c["nums"]), "pm": c["pm"], "sec": c["sec"]} for c in a["cinqs"]],
                    "passes": [{"de": nom(p["de"], p["de_nom"]), "a": nom(p["a"], p["a_nom"]), "n": p["n"]} for p in a["passes"]],
                    "rebond_off": a["rebond_off"]}
            for j in r["joueurs"]:
                fiche = prive.setdefault(j["nom"], {"nom": j["nom"], "num": j["num"], "matchs": [], "tirs": []})
                fiche["num"] = j["num"]
                fiche["matchs"].append({"id": mid, "j": m["j"], "res": pub[-1]["res"], "lieu": pub[-1]["lieu"],
                                        "adversaire": pub[-1]["adversaire"], **{k: v for k, v in j.items() if k != "nom"}})
                for t in tirs.get("joueurs", {}).get(j["num"], []):
                    fiche["tirs"].append({**t, "id": mid})

        res = {"updatedAt": maintenant, "titre": e["titre"], "matchs": pub, "anomalies": anomalies[slug],
               "bilan": {"tous": agreger(pub),
                         "V": agreger([m for m in pub if m["res"] == "V"]),
                         "D": agreger([m for m in pub if m["res"] == "D"]),
                         "domicile": agreger([m for m in pub if m["lieu"] == "domicile"]),
                         "exterieur": agreger([m for m in pub if m["lieu"] == "extérieur"])}}
        # Fichiers de moyennes du coach (Drive) : contrôle, poste, saison précédente
        drive_f = TRAVAIL / "drive.json"
        if e.get("stats") != "emarque" and drive_f.exists() and pub:
            drive = json.load(open(drive_f, encoding="utf-8"))
            ctrl, detail = controle_drive(pub, prive, drive)
            if ctrl:
                res["controle_coach"] = ctrl
                print(f"{slug} : {ctrl['texte']}")
            prec = drive.get("collectif_precedente", {})
            if prec.get("USB"):
                res["bilan"]["precedente"] = bloc_drive(prec.get("USB"), prec.get("Adv"))
            for f in prive.values():
                for src, cle_p in (("indiv", "actuelle"), ("indiv_precedente", "precedente")):
                    r = next((v for k, v in drive.get(src, {}).items() if norm(k) == norm(f["nom"])), None)
                    if r:
                        f.setdefault("poste", r.get("Poste"))
                        if cle_p == "precedente":
                            f["saison_precedente"] = {k: r.get(k) for k in ("MJ", "MIN", "PTS", "REB", "REBO", "PD", "BP", "IN", "FP",
                                                                            "EVA", "PIR", "txT", "tx2", "tx3", "txLF")}
            controle_prive = detail
        else:
            controle_prive = []
        ancien = Path(f"docs/data/stats-{slug}.json")
        if not pub and ancien.exists():
            print(f"{slug} : aucune feuille retrouvée cette fois, page de stats laissée telle quelle")
            continue
        Path("docs/data").mkdir(parents=True, exist_ok=True)
        json.dump(res, open(ancien, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        TRAVAIL.mkdir(exist_ok=True)
        json.dump({"joueurs": sorted(prive.values(), key=lambda f: f["num"]), "controle_coach": controle_prive,
                   "associations": analyses_privees},
                  open(TRAVAIL / f"stats-{slug}-prive.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"{slug} : {len(pub)} match(s), {len(prive)} joueur(s), {len(anomalies[slug])} signalement(s)")


if __name__ == "__main__":
    main()
