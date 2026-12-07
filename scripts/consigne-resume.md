Recopie fidèlement la feuille « résumé » e-Marque d'un match de basket (FFBB).

Ouvre les images PAGES avec l'outil Read. Équipe A (LOCAUX) : LOCAUX_NOM. Équipe B (VISITEURS) : VISITEURS_NOM.
Score officiel attendu : A SCORE_A - SCORE_B B.

Écris le fichier SORTIE, au format JSON exact, sans rien d'autre :
{
 "A": {
  "joueurs": [{"num": 6, "nom": "KPASSOU, Lionel", "depart": true, "min": "28:19", "pts": 11, "tr": 5, "r3": 0, "r2i": 5, "r2e": 0, "lf": 1, "fautes": 4}],
  "total": {"pts": 79, "tr": 32, "r3": 7, "r2i": 22, "r2e": 3, "lf": 8, "fautes": 16},
  "mi_temps": [42, 37]
 },
 "B": { ...même forme pour les visiteurs... },
 "donnees": {"avantage_max": [7, 8], "serie_max": [8, 10], "egalites": 5, "duree_avantage": ["08:09", "01:39"]}
}

Correspondance des colonnes du tableau : N° Maillot = num ; NOM Prénom = nom ; une croix dans « 5 de départ » = depart true ;
Tps de jeu = min ; Nb Pts Marqués = pts ; Nb Tirs Réussis = tr ; 3 Pts Réussis = r3 ; 2 Int Réussis = r2i ;
2 Ext Réussis = r2e ; LF Réussis = lf ; Ftes Com = fautes.
"total" = ligne « Total Équipe ». "mi_temps" = points des lignes « Total 1ère Mi-temps » et « Total 2ème Mi-temps ».
"donnees" vient de la page 2 (première valeur = LOCAUX, deuxième = VISITEURS).

Règles :
- Une ligne par joueur inscrit, y compris ceux à 0. Ignore les lignes vides et la ligne « Entraîneur ».
- Recopie les chiffres tels qu'ils sont écrits, sans rien corriger ni inventer.
- Vérifie avant d'écrire : pour chaque joueur, pts = 3 x r3 + 2 x (r2i + r2e) + lf et tr = r3 + r2i + r2e ;
  la somme des joueurs doit donner la ligne Total Équipe. Si un contrôle échoue, relis l'image.
