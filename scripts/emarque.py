"""Stats d'une équipe à partir des seules feuilles e-Marque (équipes sans Basket Stats App).

Équipes concernées : celles marquées "stats": "emarque" dans equipes.json.

  python scripts/emarque.py preparer   -> liste des résumés à faire lire par Claude
  python scripts/emarque.py assembler  -> docs/data/stats-<slug>.json (public, collectif)
                                          travail/stats-<slug>-prive.json (joueurs, chiffré ensuite)

Le résumé e-Marque est une image : Claude le recopie en JSON (consigne-resume.md), puis on
vérifie tout par le calcul (points = 3 x 3 pts + 2 x 2 pts + LF, somme des joueurs = total,
total = score officiel FFBB). Une lecture validée est gardée dans la partie chiffrée de la page
pour ne pas être refaite à chaque mise à jour.
"""
import hashlib
import json
import re
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import positions_tirs  # noqa: E402

TRAVAIL = Path("travail")
DOSSIER = TRAVAIL / "resumes"
CHAMPS = ["pts", "tr", "r3", "r2i", "r2e", "lf", "fautes"]


def arrondi(x):
    return float(Decimal(str(x)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def norm(s):
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def secondes(t):
    m = re.match(r"(\d+):(\d{2})", str(t or ""))
    return int(m.group(1)) * 60 + int(m.group(2)) if m else 0


def equipes_emarque():
    return [e for e in json.load(open("equipes.json", encoding="utf-8")) if e.get("stats") == "emarque"]


def code_compet(e):
    m = re.search(r"/competitions/([a-z0-9]+)", e["source"])
    return m.group(1).upper() if m else None


def correspond(nom_fichier, m):
    n, h, a = norm(nom_fichier), norm(m["h"])[:20], norm(m["a"])[:20]
    return h in n and a in n and n.index(h) < n.rindex(a)


def zips():
    idx = TRAVAIL / "mails" / "index.json"
    liste = json.load(open(idx, encoding="utf-8")) if idx.exists() else []
    return [p for p in liste if p["fichier"].lower().endswith(".zip")]


def sha(f):
    return hashlib.sha256(Path(f).read_bytes()).hexdigest()[:16]


def matchs_trouves(e):
    """{cle: {m, dom, resume, positiontir}} pour les zips de cette équipe."""
    cal = json.load(open(f"docs/data/{e['slug']}.json", encoding="utf-8"))
    code, us, res = code_compet(e), e["equipe"], {}
    for p in zips():
        try:
            z = zipfile.ZipFile(p["fichier"])
        except zipfile.BadZipFile:
            continue
        noms = [n for n in z.namelist() if "/" not in n]
        cible = next((n for n in noms if n.lower().startswith("resume_")), None)
        if not cible or (code and f"_{code}_" not in cible.upper()):
            continue
        m = next((m for m in cal["matches"] if us in (m["h"], m["a"]) and correspond(cible, m)), None)
        if not m:
            print(f"{cible} : aucun match du calendrier ne correspond")
            continue
        dest = DOSSIER / e["slug"] / f"J{m['j']}"
        dest.mkdir(parents=True, exist_ok=True)
        fichiers = {}
        for n in noms:
            if n.lower().startswith(("resume_", "positiontir_")) and n.lower().endswith(".pdf"):
                (dest / n).write_bytes(z.read(n))
                fichiers[n.split("_")[0].lower()] = str(dest / n)
        res[f"J{m['j']}"] = {"m": m, "dom": m["h"] == us, "dossier": str(dest), **fichiers}
    return res


def ancien(slug):
    f = TRAVAIL / f"stats-{slug}-ancien.json"
    return json.load(open(f, encoding="utf-8")).get("resumes", {}) if f.exists() else {}


def preparer():
    a_lire = []
    for e in equipes_emarque():
        trouves = matchs_trouves(e)
        deja = ancien(e["slug"])
        for cle, x in sorted(trouves.items()):
            h = sha(x["resume"])
            if deja.get(cle, {}).get("sha") == h:
                continue
            subprocess.run(["pdftoppm", "-r", "130", "-png", x["resume"], str(Path(x["dossier"]) / "page")], check=True)
            pages = sorted(str(p) for p in Path(x["dossier"]).glob("page-*.png"))
            a_lire.append({"slug": e["slug"], "cle": cle, "pages": pages, "sortie": str(Path(x["dossier"]) / "lu.json"),
                           "locaux": x["m"]["h"], "visiteurs": x["m"]["a"], "score": [x["m"]["sh"], x["m"]["sa"]]})
        print(f"{e['slug']} : {len(trouves)} feuille(s) e-Marque, {sum(1 for x in a_lire if x['slug'] == e['slug'])} résumé(s) à lire")
    DOSSIER.mkdir(parents=True, exist_ok=True)
    json.dump(a_lire, open(DOSSIER / "a-lire.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def verifier(lu, score):
    """Liste des problèmes d'une lecture. Vide = lecture fiable."""
    pb = []
    for cote, attendu in zip(("A", "B"), score):
        eq = lu.get(cote) or {}
        js, tot = eq.get("joueurs") or [], eq.get("total") or {}
        if not js:
            pb.append(f"{cote} : aucun joueur")
            continue
        for j in js:
            try:
                if j["pts"] != 3 * j["r3"] + 2 * (j["r2i"] + j["r2e"]) + j["lf"]:
                    pb.append(f"{cote} n° {j['num']} : points incohérents")
                if j["tr"] != j["r3"] + j["r2i"] + j["r2e"]:
                    pb.append(f"{cote} n° {j['num']} : tirs incohérents")
            except (KeyError, TypeError):
                pb.append(f"{cote} n° {j.get('num')} : ligne incomplète")
        for k in CHAMPS:
            s = sum(j.get(k) or 0 for j in js)
            if tot.get(k) is not None and s != tot[k]:
                pb.append(f"{cote} : somme {k} des joueurs {s} pour un total de {tot[k]}")
        if tot.get("pts") != attendu:
            pb.append(f"{cote} : total {tot.get('pts')} pour un score officiel de {attendu}")
    return pb


def bilan(ms):
    if not ms:
        return None

    def bloc(c):
        S = lambda k: sum(m["t"][c][k] for m in ms)  # noqa: E731
        n = len(ms)
        return {"pts": arrondi(S("pts") / n), "tr": arrondi(S("tr") / n), "r3": arrondi(S("r3") / n),
                "r2i": arrondi(S("r2i") / n), "r2e": arrondi(S("r2e") / n), "lf": arrondi(S("lf") / n),
                "fautes": arrondi(S("fautes") / n), "banc": arrondi(sum(m["banc"][c] for m in ms) / n),
                "mt1": arrondi(sum(m["mt"][c][0] for m in ms) / n), "mt2": arrondi(sum(m["mt"][c][1] for m in ms) / n),
                "part3": arrondi(S("r3") * 3 / S("pts") * 100) if S("pts") else None,
                "partlf": arrondi(S("lf") / S("pts") * 100) if S("pts") else None}
    v = sum(1 for m in ms if m["res"] == "V")
    return {"n": len(ms), "v": v, "d": len(ms) - v, "nous": bloc("nous"), "eux": bloc("eux")}


def assembler():
    maintenant = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for e in equipes_emarque():
        slug = e["slug"]
        trouves = matchs_trouves(e)
        deja = ancien(slug)
        resumes, anomalies, pub, joueurs, adversaires = {}, [], [], {}, {}
        for cle, x in sorted(trouves.items(), key=lambda kv: kv[1]["m"]["j"]):
            m, dom = x["m"], x["dom"]
            h = sha(x["resume"])
            lu = None
            f = Path(x["dossier"]) / "lu.json"
            if f.exists():
                try:
                    lu = json.load(open(f, encoding="utf-8"))
                except json.JSONDecodeError:
                    anomalies.append(f"{cle} : lecture du résumé illisible")
            if lu is None and deja.get(cle, {}).get("sha") == h:
                lu = deja[cle]["lu"]
            if lu is None:
                anomalies.append(f"{cle} : résumé e-Marque pas encore lu")
                continue
            pb = verifier(lu, [m["sh"], m["sa"]])
            total_ok = not any("score officiel" in p or "aucun joueur" in p for p in pb)
            if pb:
                anomalies.append(f"{cle} : " + " ; ".join(pb[:4]) + (" (match écarté)" if not total_ok else ""))
            if not total_ok:
                continue
            resumes[cle] = {"sha": h, "lu": lu}
            nous, eux = (lu["A"], lu["B"]) if dom else (lu["B"], lu["A"])
            tirs = {"nous": [], "eux": [], "joueurs": {}}
            if x.get("positiontir"):
                try:
                    pt = positions_tirs.lire(x["positiontir"])
                    pn, pe = (pt["A"], pt["B"]) if dom else (pt["B"], pt["A"])
                    tirs["nous"], tirs["eux"] = pn["tirs"], pe["tirs"]
                    tri = sorted(nous["joueurs"], key=lambda j: j["num"])
                    if len(tri) == len(pn["joueurs"]):
                        tirs["joueurs"] = {j["num"]: b["tirs"] for j, b in zip(tri, pn["joueurs"])}
                        ec = [f"n° {j['num']} : {len(b['tirs'])} placés pour {j['tr']}" for j, b in zip(tri, pn["joueurs"])
                              if len(b["tirs"]) != j["tr"]]
                        if ec:
                            anomalies.append(f"{cle} : carte gardée telle quelle ({'; '.join(ec)})")
                    else:
                        anomalies.append(f"{cle} : tirs par joueur non attribués ({len(pn['joueurs'])} joueurs sur la carte, {len(tri)} sur le résumé)")
                except Exception as ex:
                    anomalies.append(f"{cle} : positions de tirs illisibles ({ex})")
            t = {c: {k: q["total"].get(k, sum(j[k] for j in q["joueurs"])) for k in CHAMPS} for c, q in (("nous", nous), ("eux", eux))}
            res = "V" if t["nous"]["pts"] > t["eux"]["pts"] else "D"
            pub.append({
                "id": cle, "j": m["j"], "date": m["d"], "di": m.get("di"), "lieu": "domicile" if dom else "extérieur",
                "adversaire": m["a"] if dom else m["h"], "nous": t["nous"]["pts"], "eux": t["eux"]["pts"], "res": res,
                "t": t,
                "banc": {c: sum(j["pts"] for j in q["joueurs"] if not j.get("depart")) for c, q in (("nous", nous), ("eux", eux))},
                "mt": {c: [(q.get("mi_temps") or [0, 0])[0], (q.get("mi_temps") or [0, 0])[1]] for c, q in (("nous", nous), ("eux", eux))},
                "donnees": {"avantage_max": lu.get("donnees", {}).get("avantage_max"),
                            "serie_max": lu.get("donnees", {}).get("serie_max"),
                            "egalites": lu.get("donnees", {}).get("egalites"),
                            "duree_avantage": lu.get("donnees", {}).get("duree_avantage"),
                            "ordre": "nous-eux" if dom else "eux-nous"},
                "tirs": {"nous": tirs["nous"], "eux": tirs["eux"]},
            })
            for j in nous["joueurs"]:
                cle_j = j.get("nom") or f"n° {j['num']}"
                fiche = joueurs.setdefault(cle_j, {"nom": cle_j, "num": j["num"], "matchs": [], "tirs": []})
                fiche["num"] = j["num"]
                fiche["matchs"].append({"id": cle, "j": m["j"], "res": res, "lieu": pub[-1]["lieu"],
                                        "adversaire": pub[-1]["adversaire"], "num": j["num"], "titulaire": bool(j.get("depart")),
                                        "min": secondes(j.get("min")), **{k: j[k] for k in CHAMPS}})
                for tir in tirs["joueurs"].get(j["num"], []):
                    fiche["tirs"].append({**tir, "id": cle})
            adversaires[cle] = {"nom": pub[-1]["adversaire"],
                                "joueurs": [{"num": j["num"], "nom": j.get("nom"), "titulaire": bool(j.get("depart")),
                                             "min": secondes(j.get("min")), **{k: j[k] for k in CHAMPS}} for j in eux["joueurs"]]}
        if not pub:
            print(f"{slug} : aucune feuille e-Marque exploitable")
            continue
        sortie = {"updatedAt": maintenant, "titre": e["titre"], "source": "emarque", "matchs": pub, "anomalies": anomalies,
                  "bilan": {"tous": bilan(pub), "V": bilan([x for x in pub if x["res"] == "V"]),
                            "D": bilan([x for x in pub if x["res"] == "D"]),
                            "domicile": bilan([x for x in pub if x["lieu"] == "domicile"]),
                            "exterieur": bilan([x for x in pub if x["lieu"] == "extérieur"])}}
        json.dump(sortie, open(f"docs/data/stats-{slug}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        json.dump({"source": "emarque", "joueurs": sorted(joueurs.values(), key=lambda f: f["num"]),
                   "adversaires": adversaires, "resumes": resumes},
                  open(TRAVAIL / f"stats-{slug}-prive.json", "w", encoding="utf-8"), ensure_ascii=False)
        print(f"{slug} : {len(pub)} match(s) e-Marque, {len(joueurs)} joueur(s), {len(anomalies)} signalement(s)")


def consignes():
    """Une consigne par résumé à lire (pour la boucle Claude du workflow)."""
    f = DOSSIER / "a-lire.json"
    if not f.exists():
        return
    modele = open("scripts/consigne-resume.md", encoding="utf-8").read()
    for t in json.load(open(f, encoding="utf-8")):
        txt = (modele.replace("PAGES", " et ".join(t["pages"])).replace("LOCAUX_NOM", t["locaux"])
               .replace("VISITEURS_NOM", t["visiteurs"]).replace("SCORE_A", str(t["score"][0]))
               .replace("SCORE_B", str(t["score"][1])).replace("SORTIE", t["sortie"]))
        (DOSSIER / f"consigne-{t['slug']}-{t['cle']}.md").write_text(txt, encoding="utf-8")


def controler(chemin_consigne):
    """Code de sortie 0 si la lecture correspondant à cette consigne est fiable."""
    nom = Path(chemin_consigne).stem.replace("consigne-", "")
    slug, cle = nom.rsplit("-", 1)
    t = next(x for x in json.load(open(DOSSIER / "a-lire.json", encoding="utf-8")) if x["slug"] == slug and x["cle"] == cle)
    try:
        pb = verifier(json.load(open(t["sortie"], encoding="utf-8")), t["score"])
    except Exception as ex:
        pb = [str(ex)]
    print(f"{slug} {cle} : " + ("lecture vérifiée" if not pb else " ; ".join(pb[:3])))
    sys.exit(1 if pb else 0)


if __name__ == "__main__":
    if sys.argv[1] == "controler":
        controler(sys.argv[2])
    {"preparer": preparer, "assembler": assembler, "consignes": consignes}[sys.argv[1]]()
