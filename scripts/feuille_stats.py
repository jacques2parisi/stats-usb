"""Lit un rapport de match Basket Stats App (PDF) et le transforme en données.

Usage : python scripts/feuille_stats.py rapport.pdf  -> affiche le JSON
Nécessite pdftotext (paquet poppler-utils).
"""
import json
import re
import subprocess
import sys
from pathlib import Path

COLONNES = ["min", "pts", "tr", "tt", "pct", "r3", "t3", "pct3", "r2", "t2", "pct2", "lfr", "lft", "pctlf",
            "rebo", "rebd", "reb", "pd", "bp", "in", "ct", "sr", "fp", "fpp", "pir", "eva", "pm"]


def texte_pdf(chemin):
    return subprocess.run(["pdftotext", "-layout", str(chemin), "-"], check=True,
                          capture_output=True, text=True).stdout


def nombre(x):
    x = x.strip().replace("%", "")
    if x in ("-", ""):
        return None
    return float(x) if "." in x else int(x)


def ligne_stats(reste):
    """reste = 'MM SS PTS TR ...' ou, pour le total, sans minutes."""
    v = reste.split()
    return v


def lire(chemin):
    txt = texte_pdf(chemin)
    lignes = txt.splitlines()
    res = {"source": Path(chemin).name, "quarts": {}, "possessions": {}, "joueurs": [], "totaux": {}}

    # Scores et possessions par quart-temps
    for bloc in ("Points", "Possessions"):
        for i, l in enumerate(lignes):
            if re.match(rf"\s*{bloc}\s+Q1", l):
                for l2 in lignes[i + 1:i + 3]:
                    m = re.match(r"\s*(.+?)\s{2,}((?:\d+\s+)+\d+)\s*$", l2)
                    if m:
                        nums = [int(n) for n in m.group(2).split()]
                        cle = "quarts" if bloc == "Points" else "possessions"
                        res[cle][m.group(1).strip()] = {"q": nums[:-1], "total": nums[-1]}
                break
    equipes = list(res["quarts"].keys())
    if len(equipes) != 2:
        raise ValueError("équipes introuvables dans le tableau des points par quart-temps")
    res["equipe"], res["adversaire"] = equipes[0], equipes[1]

    # Tableau joueurs puis ligne Total (une fois pour nous, une fois pour l'adversaire)
    section = None
    for l in lignes:
        s = l.strip()
        if s in equipes:
            section = s
            continue
        if not section or not s or s.startswith("Nº") or s.startswith("https://"):
            continue
        m = re.match(r"(\d+)\s+(\*\s*)?(.+?)\s+(\d{2})\s+(\d{2})\s+(-?[\d.%\s-]+)$", s)
        if m and section == res["equipe"]:
            vals = m.group(6).split()
            if len(vals) != len(COLONNES) - 1:
                continue
            j = {"num": int(m.group(1)), "nom": m.group(3).strip(), "titulaire": bool(m.group(2)),
                 "min": int(m.group(4)) * 60 + int(m.group(5))}
            for k, v in zip(COLONNES[1:], vals):
                j[k] = nombre(v)
            res["joueurs"].append(j)
            continue
        m = re.match(r"Total\s+([-\d.%\s]+)$", s)
        if m and section not in res["totaux"]:
            vals = m.group(1).split()
            if len(vals) == len(COLONNES) - 1:
                res["totaux"][section] = {k: nombre(v) for k, v in zip(COLONNES[1:], vals)}

    # Contrôles de cohérence
    nous = res["totaux"].get(res["equipe"], {})
    somme = sum(j["pts"] for j in res["joueurs"])
    res["controle"] = {
        "points_joueurs_vs_total": [somme, nous.get("pts")],
        "total_vs_quarts": [nous.get("pts"), res["quarts"][res["equipe"]]["total"]],
        "ok": somme == nous.get("pts") == res["quarts"][res["equipe"]]["total"],
    }
    res["points_titulaires"] = sum(j["pts"] for j in res["joueurs"] if j["titulaire"])
    res["points_banc"] = somme - res["points_titulaires"]

    # Infos tirées du nom de fichier : ..._Adversaire_JJ-MM-AAAA_home|away_report.pdf
    m = re.search(r"_(\d{2})-(\d{2})-(\d{4})_(home|away)", Path(chemin).name)
    if m:
        res["date"] = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
        res["lieu"] = "domicile" if m.group(4) == "home" else "extérieur"
    return res


if __name__ == "__main__":
    print(json.dumps(lire(sys.argv[1]), ensure_ascii=False, indent=1))
