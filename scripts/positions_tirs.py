"""Lit le PDF « positiontir » d'e-Marque (FFBB) : position de chaque tir réussi.

Chaque croix est une petite image placée sur le dessin du terrain : on relit ses
coordonnées exactes dans le PDF (pas de reconnaissance d'image).

Ordre des blocs dans le PDF : équipe A (total), joueurs de A par numéro croissant,
équipe B (total), joueurs de B. On découpe en vérifiant que la somme des croix des
joueurs est égale au total de l'équipe.

Coordonnées renvoyées : x et y entre 0 et 1 sur une demi-terrain, panier en haut
(x = 0,5 au centre, y = 0 sur la ligne de fond).

Usage : python scripts/positions_tirs.py positiontir.pdf
"""
import json
import math
import sys

import pdfplumber

TERRAIN = (506, 470)   # taille en pixels de l'image du grand terrain
MINI_LARGEUR = 120     # les mini-terrains par période font ~103 pt de large
CROIX = (32, 32)
PANIER = (124.5, 26.0)  # position du panier sur le grand terrain (en points)
SEUIL_3PTS = 112        # distance au panier au-delà de laquelle le tir est à 3 points
PERIODES = {(0, 0): "Q1", (1, 0): "Q3", (2, 0): "P", (0, 1): "Q2", (1, 1): "Q4"}


def zone(x, y, w, h):
    """Zone de tir à partir de la position en points sur le grand terrain (w x h)."""
    dx, dy = x - PANIER[0], y - PANIER[1]
    if math.hypot(dx, dy) >= SEUIL_3PTS or abs(dx) >= 108:
        return "3 pts coin" if y <= 60 else "3 pts"
    if abs(dx) <= 43 and y <= 102:
        return "raquette"
    return "mi-distance"


def centre(im):
    return im["x0"] + im["width"] / 2, im["top"] + im["height"] / 2


def dedans(c, b, marge=6):
    return b["x0"] - marge <= c[0] <= b["x1"] + marge and b["top"] - marge <= c[1] <= b["bottom"] + marge


def blocs(chemin):
    """Liste des blocs (un par grand terrain) dans l'ordre du document."""
    res = []
    with pdfplumber.open(chemin) as pdf:
        for page in pdf.pages:
            ims = page.images
            croix = [centre(i) for i in ims if tuple(i["srcsize"]) == CROIX]
            grands = sorted((i for i in ims if tuple(i["srcsize"]) == TERRAIN and i["width"] > 200),
                            key=lambda i: i["top"])
            minis = [i for i in ims if tuple(i["srcsize"]) == TERRAIN and i["width"] < MINI_LARGEUR]
            for g in grands:
                w, h = g["width"], g["height"]
                tirs = []
                for c in croix:
                    if dedans(c, g):
                        x, y = c[0] - g["x0"], c[1] - g["top"]
                        tirs.append({"x": round(x / w, 3), "y": round(y / h, 3), "zone": zone(x, y, w, h)})
                # mini-terrains du même bloc : à droite, à la même hauteur
                miens = [m for m in minis if g["top"] - 20 <= m["top"] <= g["bottom"]]
                periodes = {}
                if miens:
                    xs = sorted({round(m["x0"]) for m in miens})
                    ys = sorted({round(m["top"]) for m in miens})
                    for m in miens:
                        col = min(range(len(xs)), key=lambda k: abs(xs[k] - m["x0"]))
                        lig = min(range(len(ys)), key=lambda k: abs(ys[k] - m["top"]))
                        p = PERIODES.get((col, lig))
                        if p:
                            periodes[p] = sum(1 for c in croix if dedans(c, m, 3))
                res.append({"tirs": tirs, "periodes": periodes})
    return res


def decouper(bl):
    """Sépare équipe A / joueurs A / équipe B / joueurs B grâce aux totaux."""
    if not bl:
        raise ValueError("aucun terrain trouvé")
    equipes, i = [], 0
    while i < len(bl) and len(equipes) < 2:
        total = len(bl[i]["tirs"])
        joueurs, s, k = [], 0, i + 1
        if len(equipes) == 0:
            # on prend des joueurs jusqu'à atteindre le total ; ceux à 0 qui suivent
            # appartiennent encore à A tant que le bloc d'après n'est pas le total de B
            while k < len(bl) and s < total:
                joueurs.append(bl[k]); s += len(bl[k]["tirs"]); k += 1
            reste = bl[k:]
            # blocs vides entre la fin de A et le total de B : le total de B est le
            # premier bloc dont le nombre de croix égale la somme des blocs suivants
            j = 0
            while j < len(reste) and len(reste[j]["tirs"]) != sum(len(b["tirs"]) for b in reste[j + 1:]):
                joueurs.append(reste[j]); j += 1
            k += j
        else:
            joueurs = bl[k:]
            s = sum(len(b["tirs"]) for b in joueurs)
            k = len(bl)
        if s != total:
            raise ValueError(f"équipe {'AB'[len(equipes)]} : {s} croix chez les joueurs pour {total} au total")
        equipes.append({"tirs": bl[i]["tirs"], "periodes": bl[i]["periodes"], "joueurs": joueurs})
        i = k
    if len(equipes) != 2:
        raise ValueError("deux équipes attendues")
    return {"A": equipes[0], "B": equipes[1]}


def lire(chemin):
    return decouper(blocs(chemin))


if __name__ == "__main__":
    d = lire(sys.argv[1])
    for e in "AB":
        z = {}
        for t in d[e]["tirs"]:
            z[t["zone"]] = z.get(t["zone"], 0) + 1
        print(e, len(d[e]["tirs"]), "tirs réussis", z, d[e]["periodes"],
              [len(j["tirs"]) for j in d[e]["joueurs"]])
