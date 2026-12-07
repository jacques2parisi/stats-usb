"""Fichiers de moyennes du coach (dossier Google Drive partagé par lien).

Lit la liste publique du dossier, télécharge les tableaux de moyennes de la saison en cours
(préfixe 2627_) et de la saison précédente (sans préfixe = 2025-26), et écrit travail/drive.json.

Le dossier doit rester partagé « toute personne disposant du lien ». Rien n'est publié tel quel :
ces chiffres servent à vérifier nos calculs et à compléter les fiches (poste, saison dernière).
"""
import io
import json
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

import openpyxl

DOSSIER = "1-a3jKpd7Vw4jZH0n9pRjT3kp5lCxasVI"
SAISON = "2627"
SORTIE = Path("travail/drive.json")


def http(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def lister():
    html = http(f"https://drive.google.com/embeddedfolderview?id={DOSSIER}").decode("utf-8", "replace")
    res = {}
    for fid, nom in re.findall(r'href="https://drive\.google\.com/file/d/([\w-]+)/view[^"]*".*?<div class="flip-entry-title">([^<]+)<', html, re.S):
        res[nom.strip()] = fid
    return res


def classeur(contenu):
    """Ouvre le xlsx en ignorant les dessins et tableaux manquants (export Drive)."""
    zi = zipfile.ZipFile(io.BytesIO(contenu))
    noms, sortie = set(zi.namelist()), io.BytesIO()
    with zipfile.ZipFile(sortie, "w") as zo:
        for n in zi.namelist():
            d = zi.read(n)
            if n.endswith(".rels"):
                base = "xl/worksheets/" if "worksheets" in n else "xl/"

                def garder(m):
                    t = re.search(r'Target="([^"]+)"', m.group(0)).group(1)
                    complet = t[1:] if t.startswith("/") else re.sub(r"[^/]+/\.\./", "", base + t)
                    return m.group(0) if (complet in noms or not re.search(r"drawing|table", t)) else ""
                d = re.sub(r"<Relationship [^>]*/>", garder, d.decode()).encode()
            zo.writestr(n, d)
    return openpyxl.load_workbook(sortie, data_only=True)


def nombre(v):
    return v if isinstance(v, (int, float)) else None


def feuille(wb, nom="saison"):
    """Lignes du premier tableau (en-tête = ligne 1) puis du tableau des tirs (en-tête 'Joueur', 'txLF')."""
    if nom not in wb.sheetnames:
        return [], []
    lignes = [list(r) for r in wb[nom].iter_rows(values_only=True)]
    blocs, cur = [], None
    for r in lignes:
        vals = [c for c in r if c not in (None, "")]
        if vals and all(isinstance(c, str) for c in vals) and len(vals) > 4:
            cur = {"entete": [str(c) for c in r], "lignes": []}
            blocs.append(cur)
        elif cur and vals:
            cur["lignes"].append(dict(zip(cur["entete"], r)))
    principal = blocs[0]["lignes"] if blocs else []
    tirs = next((b["lignes"] for b in blocs[1:] if "txLF" in b["entete"]), [])
    return principal, tirs


def main():
    try:
        fichiers = lister()
    except Exception as e:
        print(f"Dossier Drive inaccessible : {e}")
        return 0
    print(f"Drive : {len(fichiers)} fichier(s) dans le dossier")
    res = {}
    for cle, nom in (("indiv", f"{SAISON}_moyenne_indiv.xlsx"), ("collectif", f"{SAISON}_moyenne_collective.xlsx"),
                     ("indiv_precedente", "moyenne_indiv.xlsx"), ("collectif_precedente", "moyenne_collective.xlsx")):
        if nom not in fichiers:
            print(f"Drive : {nom} absent")
            continue
        try:
            wb = classeur(http(f"https://drive.google.com/uc?export=download&id={fichiers[nom]}"))
        except Exception as e:
            print(f"Drive : {nom} illisible ({e})")
            continue
        principal, tirs = feuille(wb)
        joueurs = {}
        for l in principal:
            nomj = l.get("Joueur") or l.get("Num")
            if not nomj:
                continue
            joueurs[str(nomj).strip()] = {k: (nombre(v) if k not in ("Poste", "Joueur", "Num") else v) for k, v in l.items() if k}
        for l in tirs:
            if l.get("Joueur") and str(l["Joueur"]).strip() in joueurs:
                joueurs[str(l["Joueur"]).strip()].update({k: nombre(v) for k, v in l.items() if k and k != "Joueur"})
        res[cle] = joueurs
        print(f"Drive : {nom} lu ({len(joueurs)} lignes)")
    SORTIE.parent.mkdir(exist_ok=True)
    json.dump(res, open(SORTIE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
