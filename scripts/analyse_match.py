"""Lit le PDF « Analyse du match » de Basketball Stats Assistant (analysis_game_*.pdf).

On y trouve : les clés du match, les quatre facteurs, l'efficacité au tir, les connexions de passe,
tous les cinq alignés avec leur +/- et leur temps de jeu, le rebond offensif après un tir raté et le +/-.

Contrôles : la somme des +/- des cinq = écart final, la somme des temps des cinq ≈ durée du match.

Usage : python scripts/analyse_match.py analysis_game.pdf
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from feuille_stats import texte_pdf  # noqa: E402

MOIS = {"jan": 1, "feb": 2, "fév": 2, "fev": 2, "mar": 3, "apr": 4, "avr": 4, "may": 5, "mai": 5, "jun": 6, "juin": 6,
        "jul": 7, "juil": 7, "aug": 8, "aoû": 8, "aou": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12, "déc": 12}


def signe(x):
    return int(x.replace("−", "-").replace("+", ""))


def lire(chemin):
    t = texte_pdf(chemin)
    if "basketballstatsassistant" not in t.lower() and "Analyse du match" not in t:
        raise ValueError("ce n'est pas une analyse Basketball Stats Assistant")
    lignes = [l.strip() for l in t.splitlines() if l.strip()]
    res = {"source": Path(chemin).name, "cles": [], "facteurs": {}, "efficacite": [], "passes": [], "cinqs": [],
           "rebond_off": {}, "pm": {}}

    m = re.search(r"(\d+)\s*[–-]\s*(\d+)\s+(.+?)\s*·\s*(\d{1,2})\s+([A-Za-zéûô]+)\.?\s+(\d{4})", t)
    if m:
        res["nous"], res["eux"], res["adversaire"] = int(m.group(1)), int(m.group(2)), m.group(3).strip()
        mois = MOIS.get(m.group(5).lower()[:4].rstrip(".")) or MOIS.get(m.group(5).lower()[:3])
        if mois:
            res["date"] = f"{m.group(6)}-{mois:02d}-{int(m.group(4)):02d}"

    section = None
    for l in lignes:
        if l.startswith("https://") or l == ":":
            continue
        if l.startswith("Les clés du match"):
            section = "cles"; continue
        if "Quatre facteurs" in l:
            section = "facteurs"; continue
        if l.startswith("Efficacité au tir"):
            section = "eff"; continue
        if l.startswith("Connexions de passe"):
            section = "passes"; continue
        if l.startswith("Meilleurs cinq"):
            section = "cinqs"; continue
        if l.startswith("Rebond offensif après"):
            section = "rebond"; continue
        if l in ("+/-", "+/−"):
            section = "pm"; continue
        if section == "cles" and l.startswith("•"):
            res["cles"].append(re.sub(r"(\d+) (\d{2}) de la fin", r"\1:\2 de la fin", l.lstrip("• ").strip()))
        elif section == "facteurs":
            f = re.match(r"(.+?)\s+(\d+)%\s+(\d+)%\s+(\d+)%$", l)
            if f:
                cle = {"Adresse": "efg", "Pertes": "tov", "Rebond": "orb", "Lancers": "ftr"}.get(f.group(1).split()[0])
                if cle:
                    res["facteurs"][cle] = {"nous": int(f.group(2)), "eux": int(f.group(3)), "moyenne": int(f.group(4))}
        elif section == "eff":
            f = re.match(r"#(\d+)\s+(.+?)\s+([\d.]+)% eFG \((\d+)/(\d+)\)", l)
            if f:
                res["efficacite"].append({"num": int(f.group(1)), "nom": f.group(2), "efg": float(f.group(3)),
                                          "tr": int(f.group(4)), "tt": int(f.group(5))})
        elif section == "passes":
            f = re.match(r"#(\d+)\s+(.+?)\s+→\s+#(\d+)\s+(.+?)\s+(\d+) AST", l)
            if f:
                res["passes"].append({"de": int(f.group(1)), "de_nom": f.group(2), "a": int(f.group(3)),
                                      "a_nom": f.group(4), "n": int(f.group(5))})
        elif section == "cinqs":
            f = re.match(r"((?:#\d+\s+){4}#\d+)\s+([+\-−]?\d+)\s*·\s*(\d+)[:\s](\d{2})$", l)
            if f:
                res["cinqs"].append({"nums": sorted(int(x) for x in re.findall(r"\d+", f.group(1))),
                                     "pm": signe(f.group(2)), "sec": int(f.group(3)) * 60 + int(f.group(4))})
        elif section == "rebond":
            f = re.match(r"Après un tir à (\d) raté\s+(\d+)% \((\d+)/(\d+)\)", l)
            if f:
                res["rebond_off"][f"t{f.group(1)}"] = {"pct": int(f.group(2)), "pris": int(f.group(3)), "rates": int(f.group(4))}
        elif section == "pm":
            f = re.match(r"#(\d+)\s+(.+?)\s+([+\-−]?\d+)$", l)
            if f:
                res["pm"][int(f.group(1))] = signe(f.group(3))

    somme_pm = sum(c["pm"] for c in res["cinqs"])
    somme_sec = sum(c["sec"] for c in res["cinqs"])
    ecart = res.get("nous", 0) - res.get("eux", 0)
    tolere = any(abs(somme_sec - (2400 + 300 * k)) <= 90 for k in range(4))  # 40 min + prolongations
    res["controle"] = {"pm_cinqs": somme_pm, "ecart": ecart, "temps_cinqs": somme_sec,
                       "ok": bool(res["cinqs"]) and somme_pm == ecart and tolere}
    return res


if __name__ == "__main__":
    print(json.dumps(lire(sys.argv[1]), ensure_ascii=False, indent=1))
