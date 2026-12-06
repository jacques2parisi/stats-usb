"""Récupère les pièces jointes des mails de stats dans la boîte Free (IMAP).

- Ne lit QUE les mails des expéditeurs donnés dans le secret STATS_EXPEDITEURS
  (adresses séparées par des virgules, gardées hors du dépôt public).
- Lecture seule : les mails ne sont ni marqués comme lus, ni déplacés, ni supprimés.
- Les pièces jointes (PDF, zip) sont rangées dans travail/mails/ qui n'est jamais publié.

Secrets attendus (GitHub) : FREE_USER (adresse complète), FREE_PASS, STATS_EXPEDITEURS.
"""
import email
import imaplib
import json
import os
import re
import sys
from datetime import datetime
from email.header import decode_header, make_header
from email.utils import parsedate_to_datetime
from pathlib import Path

SORTIE = Path("travail/mails")
SERVEUR = "imap.free.fr"
DEBUT_SAISON = "2026-08-15"


def texte(h):
    try:
        return str(make_header(decode_header(h or "")))
    except Exception:
        return h or ""


def propre(nom):
    nom = re.sub(r"[^\w.\-]+", "_", nom).strip("._")
    return nom[:150] or "piece"


def main():
    user, mdp = os.environ.get("FREE_USER"), os.environ.get("FREE_PASS")
    expediteurs = [e.strip() for e in os.environ.get("STATS_EXPEDITEURS", "").split(",") if "@" in e]
    if not user or not mdp or not expediteurs:
        print("FREE_USER / FREE_PASS / STATS_EXPEDITEURS absents : lecture de la boîte ignorée.")
        return 0
    SORTIE.mkdir(parents=True, exist_ok=True)
    depuis = datetime.strptime(DEBUT_SAISON, "%Y-%m-%d").strftime("%d-%b-%Y")
    index = []
    with imaplib.IMAP4_SSL(SERVEUR, 993) as m:
        m.login(user, mdp)
        m.select("INBOX", readonly=True)
        for exp in expediteurs:
            typ, data = m.search(None, "FROM", f'"{exp}"', "SINCE", depuis)
            ids = data[0].split() if typ == "OK" and data and data[0] else []
            print(f"expéditeur n° {expediteurs.index(exp) + 1} : {len(ids)} mail(s)")
            for i in ids:
                typ, msg = m.fetch(i, "(BODY.PEEK[])")
                if typ != "OK":
                    continue
                mail = email.message_from_bytes(msg[0][1])
                # double vérification de l'expéditeur
                if exp.lower() not in texte(mail.get("From")).lower():
                    continue
                try:
                    recu = parsedate_to_datetime(mail.get("Date")).date().isoformat()
                except Exception:
                    recu = None
                for part in mail.walk():
                    nom = part.get_filename()
                    if not nom:
                        continue
                    nom = texte(nom)
                    if not nom.lower().endswith((".pdf", ".zip")):
                        continue
                    contenu = part.get_payload(decode=True)
                    if not contenu:
                        continue
                    fichier = SORTIE / f"{i.decode()}_{propre(nom)}"
                    fichier.write_bytes(contenu)
                    index.append({"fichier": str(fichier), "nom": nom, "recu": recu,
                                  "objet": texte(mail.get("Subject"))})
    json.dump(index, open(SORTIE / "index.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{len(index)} pièce(s) jointe(s) récupérée(s)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except imaplib.IMAP4.error as e:
        print(f"Connexion à la boîte Free refusée : {e}")
        sys.exit(0)
