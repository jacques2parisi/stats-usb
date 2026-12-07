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
import zipfile
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import feuille_stats  # noqa: E402
import positions_tirs  # noqa: E402

TRAVAIL = Path("travail")
FENETRE_JOURS = 4


def arrondi(x):
    return float(Decimal(str(x)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def norm(s):
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def jours(a, b):
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


def pieces():
    if len(sys.argv) > 1:
        return [{"fichier": f, "nom": Path(f).name, "recu": None} for f in sys.argv[1:]]
    idx = TRAVAIL / "mails" / "index.json"
    return json.load(open(idx, encoding="utf-8")) if idx.exists() else []


def lire_pieces(liste):
    """Sépare rapports Basket Stats App et zips e-Marque."""
    rapports, emarque = [], []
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
                if "basketstatsapp" not in feuille_stats.texte_pdf(f).lower():
                    continue
                r = feuille_stats.lire(f)
                r["recu"] = p.get("recu")
                r["nom_fichier"] = p["nom"]
                rapports.append(r)
            except Exception as e:
                print(f"rapport illisible ({p['nom']}) : {e}")
    return rapports, emarque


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
            if dates and m.get("di") and min(jours(d, m["di"]) for d in dates) > FENETRE_JOURS:
                continue
            cands.append((e, m, dom))
    return cands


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
    rapports, emarque = lire_pieces(pieces())
    print(f"{len(rapports)} rapport(s) Basket Stats App, {len(emarque)} fichier(s) de positions e-Marque")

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
        if r.get("lieu") and r["lieu"] != ("domicile" if dom else "extérieur"):
            anomalies[e["slug"]].append(f"J{m['j']} : le fichier indique {r['lieu']}, le calendrier FFBB dit "
                                        f"{'domicile' if dom else 'extérieur'} (calendrier retenu)")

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
        pub, prive = [], {}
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
        ancien = Path(f"docs/data/stats-{slug}.json")
        if not pub and ancien.exists():
            print(f"{slug} : aucune feuille retrouvée cette fois, page de stats laissée telle quelle")
            continue
        Path("docs/data").mkdir(parents=True, exist_ok=True)
        json.dump(res, open(ancien, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        TRAVAIL.mkdir(exist_ok=True)
        json.dump({"joueurs": sorted(prive.values(), key=lambda f: f["num"])},
                  open(TRAVAIL / f"stats-{slug}-prive.json", "w", encoding="utf-8"), ensure_ascii=False)
        print(f"{slug} : {len(pub)} match(s), {len(prive)} joueur(s), {len(anomalies[slug])} signalement(s)")


if __name__ == "__main__":
    main()
