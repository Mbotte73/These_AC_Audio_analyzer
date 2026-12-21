# -*- coding: utf-8 -*-
"""Contrôle de l'hyperlapse (version 3) : valeurs affichées contre les données, loi de temps.

1. 6 images extraites du MP4 (ville, ralentissement de 11:11:30, une minute d'autoroute stable, entrée du ralenti du
   péage, creux de vitesse au péage, dernière image avant le carton) -> video_finale/controle_<NOM>/*.png ; pour chacune :
   - texte affiché (journal du rendu, incrustations_<NOM>.csv) contre un recalcul indépendant à partir du trajet par seconde ;
   - tolérance (< 1 dB, < 0.05 m/s²) contre une fenêtre de 10 s CENTRÉE sur l'image, calculée avec les règles de la
     figure 5 directement sur les données recalées de figures_these.calc_0412 (points GPS, secondes de son, secondes
     d'accéléromètre), sans passer par le trajet par seconde ;
   - pas fixe de 10 s de la figure 5 le plus proche : pour information (décalé de l'image de 5 s au plus) ;
   - facteur affiché contre la loi recalculée ici (hors arrêt, fenêtre du péage et transitions) ou contre le facteur
     constant de la fenêtre du péage (durée de la fenêtre / 4 s) ;
2. même calcul que la vidéo (hyperlapse_30s.valeurs_10s) aux centres des 195 pas de la figure 5 : doit redonner la figure 5 ;
3. pic de vibrations et creux de vitesse autour du plus fort freinage ;
4. loi de temps : durées à l'écran (arrêt, ville, autoroute, freinage, péage), facteurs ; images dans la fenêtre du péage ;
5. (version 4) images du MP4 v4 comparées à celles du MP4 v2 (décodées) et journaux d'incrustation, jusqu'à la fin de
   la ville ; planches des images 0 à 200 de la v2 et de la v4 côte à côte (controle_v4/planche_v2_v4_*.png) ;
6. (version 4) photos tenues plus de 6 images et passages secs, en v2, v3 et v4 (sources des images : v4 lue dans
   sources_images_v4.csv ; v2 et v3 reconstituées depuis leur plan et leur règle de fondu).
Sortie : analyse/2026-12-04/video_finale/controle_video.md (régénéré à chaque fois). La vérification à l'œil est
écrite à la main dans controle_visuel.md, que ce script ne touche pas.
Usage : python controle_video.py
"""
import csv
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))
import chemins  # noqa: E402
import hyperlapse_30s as h30  # noqa: E402

FIN = chemins.FINALE
SEUIL_DB, SEUIL_AV = 1.0, 0.05


def lire(p, sep):
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter=sep))


def hh(t, d=1):
    s = datetime.fromtimestamp(t).strftime("%H:%M:%S.%f")
    return s[:9 + d] if d else s[:8]


def num(x):
    return float(x) if x not in ("", "nan", None) else np.nan


def recalcul(T, t):
    """Moyennes sur les secondes du trajet dont le centre est dans [t - 5, t + 5[ (calcul indépendant de la vidéo)."""
    rows = [r for r in T if t - 5 <= num(r["t_huawei_epoch_s"]) < t + 5]
    nv = np.array([int(r["n_points_GPS"]) for r in rows])
    v = np.array([num(r["vitesse_GPS_kmh"]) for r in rows])
    ns = np.array([int(r["n_secondes_son"]) for r in rows])
    la = np.array([num(r["LAeq_4voies_1s_dBA"]) for r in rows])
    av = np.array([num(r["a_v_1s_ms2"]) for r in rows])
    V = float(np.sum((nv * np.nan_to_num(v))[nv > 0]) / nv.sum()) if nv.sum() >= 5 else np.nan
    L = float(10 * np.log10(np.sum((ns * 10 ** (np.nan_to_num(la) / 10))[ns > 0]) / ns.sum())) if ns.sum() >= 5 else np.nan
    a = av[np.isfinite(av)]
    A = float(np.sqrt(np.mean(a ** 2))) if len(a) >= 5 else np.nan
    return V, L, A


def fenetre_brute(c, ft, t):
    """Règles de la figure 5 (figures_these.fig_5) sur la fenêtre [t - 5, t + 5[ centrée sur l'image, données recalées brutes."""
    a, b = t - 5, t + 5
    mv = (c["tb"] >= a) & (c["tb"] < b)
    V = float(np.mean(c["vb_kmh"][mv])) if mv.sum() >= 5 else np.nan
    ms_ = (c["t_son"] >= a) & (c["t_son"] < b)
    L = float(ft.dp.db(np.mean(c["e_son"][ms_]), ft.dp.PREF)) if ms_.sum() >= 5 else np.nan
    ma = (c["t_acc"] >= a) & (c["t_acc"] < b)
    sel = c["ms"][ma]
    sel = sel[np.isfinite(sel[:, 0])]
    A = float(np.sqrt(np.sum(np.mean(sel, 0)))) if len(sel) >= 5 else np.nan
    return V, L, A


def decoder(mp4, n):
    """Les n premières images du MP4, décodées en RVB 8 bits."""
    import imageio_ffmpeg
    pr = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-i", str(mp4), "-frames:v", str(n), "-f", "rawvideo",
                           "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    taille = h30.W * h30.H * 3
    for _ in range(n):
        b = pr.stdout.read(taille)
        if len(b) < taille:
            break
        yield np.frombuffer(b, np.uint8).reshape(h30.H, h30.W, 3)
    pr.stdout.close()
    pr.wait()


def sources_reconstituees(nom, regle, D):
    """Sources des images d'une version antérieure (plan_<nom>.csv) : paliers et fondus selon sa règle.
    regle = "v2" : fondu long partout ; "v3" : règle de la version 3 partout, alignement des paires lu dans le cache des
    images de la v3 (sous_vues_v3/photos_par_image.json : chaque fondu y garde son indicateur d'alignement)."""
    plan = lire(FIN / f"plan_{nom}.csv", ";")
    P, arret = h30.paliers(plan, h30.N_ROUTE, D)
    if regle == "v2":
        F = h30.fondus(P, h30.N_ROUTE, lambda i, j: True)
    else:
        al = {}
        for k_, v_ in json.loads((FIN / f"sous_vues_{nom}" / "photos_par_image.json").read_text(encoding="utf-8")).items():
            if v_[0] == "fondu":
                a_, b_ = k_.split(":", 2)[2].split("@")[0].split(">")
                al[(a_, b_)] = bool(v_[1])
        inconnues = []

        def aligne(i, j):
            c_ = (P[i]["id"], P[j]["id"])
            if c_ not in al:
                inconnues.append(c_)
            return al.get(c_, False)
        F = h30.fondus(P, h30.N_ROUTE, aligne)
        if inconnues:
            raise SystemExit(f"{nom} : alignement inconnu pour {len(inconnues)} paire(s)")
    return [dict(palier=i, suivant=j, alpha=a, longueur=P[i]["b"] - P[i]["a"] + 1, arret=bool(arret[k]), photo=P[i]["id"])
            for k, (i, j, a) in enumerate(F)]


def maintiens_coupes(S, zone):
    """Photo tenue : suite d'images pures (sans fondu) sur la même photo, plus de 6 images. Passage sec : deux images
    successives pures sur deux photos différentes, l'une des deux tenue 2 images ou plus (deux photos d'une image chacune
    qui se suivent sont le défilement normal de l'hyperlapse, non compté)."""
    pur = [x["suivant"] is None for x in S]
    tenues, k = [], 0
    while k < len(S):
        j = k
        while j + 1 < len(S) and pur[k] and pur[j + 1] and S[j + 1]["palier"] == S[k]["palier"]:
            j += 1
        if pur[k] and j - k + 1 > 6:
            tenues.append(dict(de=k, a=j, n=j - k + 1, arret=S[k]["arret"], hors_arret=sum(not S[m]["arret"] for m in range(k, j + 1)),
                               zone=any(zone[m] for m in range(k, j + 1))))
        k = j + 1
    coupes = [dict(image=k, zone=bool(zone[k] or zone[k - 1])) for k in range(1, len(S))
              if pur[k] and pur[k - 1] and S[k]["palier"] != S[k - 1]["palier"]
              and (S[k]["longueur"] >= 2 or S[k - 1]["longueur"] >= 2)]
    return tenues, coupes


def extraire(mp4, k, dest):
    import imageio_ffmpeg
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(mp4), "-vf", f"select=eq(n\\,{k})",
                    "-fps_mode", "passthrough", "-frames:v", "1", str(dest)], check=True)
    return dest


def main():
    sys.path.insert(0, str(chemins.DEPOUILLEMENT))
    import figures_these as ft
    c04 = ft.calc_0412(chemins.DATA, chemins.FIGURES / "cache", False)
    T = lire(chemins.TRAJET, ",")
    F5 = lire(chemins.FIGURES / "fig5_trajet_pas10s_0412.csv", ",")
    J = lire(FIN / f"incrustations_{h30.NOM}.csv", ";")
    LT = lire(FIN / f"loi_temps_{h30.NOM}.csv", ";")
    pj = json.loads((FIN / f"plan_{h30.NOM}.json").read_text(encoding="utf-8"))
    q = json.loads((FIN / f"qualite_{h30.NOM}_{h30.N_ROUTE}.json").read_text(encoding="utf-8"))
    loi = pj["loi_de_temps"]
    mp4 = FIN / h30.MP4
    tj = np.array([num(r["t_huawei_epoch_s"]) for r in J])
    tT = np.array([num(r["t_huawei_epoch_s"]) for r in T])
    t0 = tT[0] - 0.5                                             # origine de la figure 5 (= START accéléromètre)
    c5 = t0 + np.array([num(r["t_depuis_debut_s"]) for r in F5])
    V5, L5, A5 = (np.array([num(r[k]) for r in F5]) for k in ("vitesse_GPS_kmh", "LAeq_4voies_dBA", "a_v_10s_ms2"))
    ar = np.array([r["arret_avant_depart"] == "1" for r in T])
    t_dep = float(tT[ar][-1] + 0.5)
    t_fr = float(tT[[r["plus_fort_freinage"] == "1" for r in T]][0])
    vT = np.array([num(r["vitesse_GPS_kmh"]) for r in T])
    t_1130 = datetime.fromtimestamp(tT[0]).replace(hour=11, minute=11, second=30, microsecond=0).timestamp()
    # minute d'autoroute stable : 60 s consécutives à >= 90 km/h, écart-type de vitesse minimal, dans la vidéo, loin du freinage
    best = None
    for i in range(len(T) - 60):
        w = vT[i:i + 60]
        c = tT[i] + 29.5
        if np.isfinite(w).all() and w.min() >= 90 and tj[0] + 30 < c < tj[-1] - 30 and abs(c - t_fr) > 120:
            s = float(np.std(w))
            if best is None or s < best[0]:
                best = (s, i, float(w.mean()))
    s_aut, i_aut, v_aut = best
    t_aut = tT[i_aut] + 29.5
    seg = loi["segments"]
    jour = datetime.fromtimestamp(tT[0]).date()
    ep = lambda x: datetime.combine(jour, datetime.strptime(x.replace(",", "."), "%H:%M:%S.%f").time()).timestamp()  # noqa: E731
    tp0, tp1 = ep(seg["peage"]["debut"]), ep(seg["peage"]["fin"])
    t_creux = ep(seg["creux_vitesse"]["heure"])
    cibles = [("Ville (départ + 30 s)", t_dep + 30), ("Ralentissement de 11:11:30", t_1130),
              (f"Autoroute stable ({hh(tT[i_aut] - 0.5, 0)} → {hh(tT[i_aut] + 59.5, 0)}, {v_aut:.1f} km/h, écart-type {s_aut:.1f} km/h)", t_aut),
              (f"Entrée du ralenti du péage ({hh(tp0)})", tp0), (f"Creux de vitesse au péage ({hh(t_creux)})", t_creux),
              ("Dernière image avant le carton", None)]
    # loi recalculée ici : k = c · max(v10, 25)^1.5 hors arrêt, transitions et fenêtre du péage (v10 = recalcul indépendant) ;
    # dans la fenêtre du péage : facteur constant = durée de la fenêtre / 4 s
    t_fin_tr = t_dep + h30.T_TRANSITION
    k_peage = (tp1 - tp0) / h30.DUREE_PEAGE_ECRAN
    # version 4 : c de la v2 jusqu'à la fin de la zone identique, raccord, puis c de l'autoroute
    c_v2 = loi.get("c_v2", loi["c"])
    t_c0 = ep(loi["fin_zone_identique_v2"]) if "fin_zone_identique_v2" in loi else -np.inf
    dos = FIN / f"controle_{h30.NOM}"
    dos.mkdir(exist_ok=True)
    lignes, ok_tout = [], True
    for nom, t in cibles:
        k = len(J) - 1 if t is None else int(np.argmin(np.abs(tj - t)))
        r = J[k]
        tk = tj[k]
        img = extraire(mp4, k, dos / f"image_{k:03d}.png")
        V, L, A = recalcul(T, tk)
        Vb, Lb, Ab = fenetre_brute(c04, ft, tk)
        j5 = int(np.argmin(np.abs(c5 - tk)))
        aff = (r["vitesse_affichee"], r["bruit_affiche"], r["vibrations_affichees"])
        eg = (aff[0] == h30.fmt(V, 0, "km/h"), aff[1] == h30.fmt(L, 1, "dB(A)"), aff[2] == h30.fmt(A, 2, "m/s²"),
              r["heure_affichee"] == hh(tk, 0))
        dv, dl, da = num(r["vitesse_kmh"]) - Vb, num(r["LAeq_dBA"]) - Lb, num(r["a_v_ms2"]) - Ab
        okc = abs(dl) < SEUIL_DB and abs(da) < SEUIL_AV
        kf = num(r["facteur"])
        if tp0 <= tk <= tp1:
            k_ind, k_nat = k_peage, "péage"
        elif tk <= t_fin_tr or tp0 - h30.T_TRANSITION_PEAGE < tk < tp1 + h30.T_TRANSITION_PEAGE or t_c0 <= tk <= t_c0 + h30.T_RACCORD_C:
            k_ind, k_nat = np.nan, "transition"
        else:
            k_ind, k_nat = (c_v2 if tk < t_c0 else loi["c"]) * max(V, h30.V_PLANCHER) ** h30.EXPOSANT, "loi"
        okf = r["facteur_affiche"] == f"× {h30.facteur_affiche(kf)}" and (np.isnan(k_ind) or abs(k_ind / kf - 1) < 0.01)
        ok_tout &= all(eg)
        lignes.append(dict(nom=nom, k=k, tk=tk, img=img.name, aff=aff, heure=r["heure_affichee"], V=V, L=L, A=A, eg=eg,
                           b=(Vb, Lb, Ab), ec=(dv, dl, da), okc=okc, j5=j5, d5=tk - c5[j5], f5=(V5[j5], L5[j5], A5[j5]),
                           repere=r["repere_freinage"], kf=kf, kaff=r["facteur_affiche"], k_ind=k_ind, okf=okf, k_nat=k_nat))
    # même calcul que la vidéo aux centres des pas de la figure 5
    X = h30.valeurs_10s(h30.lire_trajet(), c5)
    ex = [np.nanmax(np.abs(X[:, i] - ref)) for i, ref in enumerate((V5, L5, A5))]
    nan_ok = all((np.isnan(X[:, i]) == np.isnan(ref)).all() for i, ref in enumerate((V5, L5, A5)))
    # pic de vibrations et creux de vitesse autour du freinage
    v10 = np.array([num(r["vitesse_kmh"]) for r in J])
    a10 = np.array([num(r["a_v_ms2"]) for r in J])
    m = np.abs(tj - t_fr) <= 90
    kv, ka = np.flatnonzero(m)[np.nanargmin(v10[m])], np.flatnonzero(m)[np.nanargmax(a10[m])]
    m5 = np.abs(c5 - t_fr) <= 90
    j5v, j5a = np.flatnonzero(m5)[np.nanargmin(V5[m5])], np.flatnonzero(m5)[np.nanargmax(A5[m5])]
    mT = np.abs(tT - t_fr) <= 90
    iv = np.flatnonzero(mT)[np.nanargmin(vT[mT])]
    k_glob = int(np.nanargmax(a10))
    pic_ok = abs(tj[ka] - tj[kv]) <= 10 and j5a == j5v
    kc = np.array([num(r["facteur"]) for r in LT])
    t_lt = np.array([num(r["t_huawei_epoch_s"]) for r in LT])
    n_peage = int(np.sum((t_lt >= tp0) & (t_lt <= tp1)))
    kc_peage = kc[(t_lt >= tp0) & (t_lt <= tp1)]
    facteurs_ok = all(l_["okf"] for l_ in lignes)

    o = []
    w = o.append
    w(f"# Contrôle de la vidéo (version {h30.NOM.lstrip('v')})\n")
    w(f"Produit le {datetime.now():%d/%m/%Y %H:%M} par `outils/video/controle_video.py`. Vidéo : `{mp4.name}` "
      f"({mp4.stat().st_size / 1e6:.1f} Mo), {q['images']} images de route + {q['images_carton']} de carton à 25 i/s = {q['duree_s']:.0f} s ; "
      f"plage {pj['debut_huawei'].replace(',', '.')} → {pj['fin_huawei'].replace(',', '.')} (heure Huawei) ; loi de temps "
      f"{loi['formule']}, c = {loi['c']:.5f} ; facteur de {kc.min():.1f} à {kc.max():.1f} selon les images "
      f"(moyen {pj['facteur_moyen']:.2f}).\n")
    w("Sources : `analyse/figures_these/trajet_par_seconde_these.csv` (une ligne par seconde) et `fig5_trajet_pas10s_0412.csv` "
      "(pas fixes de 10 s), produits par `figures_these.py`, et les données recalées de `figures_these.calc_0412`. Valeurs affichées : "
      "moyennes sur les secondes dont le centre est à moins de 5 s de l'instant de l'image (10 s de temps réel), règles de la "
      "figure 5. Heure affichée : instant central de l'image, tronqué à la seconde. La vérification à l'œil est dans "
      "`controle_visuel.md` (écrit à la main, non régénéré).\n")
    w(f"## 1. {len(lignes)} images extraites du MP4\n")
    w(f"Images dans `controle_{h30.NOM}/`. « Affiché » = texte incrusté (journal du rendu) ; « recalculé » = moyenne sur 10 s refaite "
      f"ici à partir du trajet par seconde ; « fenêtre centrée » = règles de la figure 5 appliquées aux données recalées sur "
      f"[image − 5 s, image + 5 s[ ; tolérance : moins de {SEUIL_DB:g} dB et {SEUIL_AV:g} m/s² entre la valeur affichée (non arrondie) "
      f"et la fenêtre centrée. Facteur « recalculé » : c · max(v10, 25)^1.5 avec la vitesse recalculée (sans objet pendant "
      f"l'arrêt, les transitions, le raccord de c et la fenêtre du péage) ; c = c de la v2 ({c_v2:.5f}) jusqu'à la fin de la zone "
      f"identique à la v2, c de l'autoroute ({loi['c']:.5f}) ensuite ; dans la fenêtre du péage, facteur constant = durée de la fenêtre / 4 s.\n")
    w("| image | instant (Huawei) | heure affichée | facteur affiché (loi ; recalculé) | vitesse affichée / recalculée / fenêtre centrée | "
      "bruit affiché / recalculé / fenêtre centrée | vibrations affichées / recalculées / fenêtre centrée | écart à la fenêtre centrée "
      "(km/h ; dB ; m/s²) | affiché = recalculé | dans la tolérance |")
    w("|---|---|---|---|---|---|---|---|---|---|")
    for l_ in lignes:
        Vb, Lb, Ab = l_["b"]
        ki = "transition" if np.isnan(l_["k_ind"]) else (f"{l_['k_ind']:.2f}" + (" (fenêtre du péage)" if l_["k_nat"] == "péage" else ""))
        w(f"| {l_['nom']} : n° {l_['k']} (`{l_['img']}`) | {hh(l_['tk'])} | {l_['heure']} | {l_['kaff']} ({l_['kf']:.2f} ; {ki}) | "
          f"{l_['aff'][0]} / {l_['V']:.2f} / {Vb:.2f} | {l_['aff'][1]} / {l_['L']:.2f} / {Lb:.2f} | {l_['aff'][2]} / {l_['A']:.3f} / {Ab:.3f} | "
          f"{l_['ec'][0]:+.2f} ; {l_['ec'][1]:+.3f} ; {l_['ec'][2]:+.4f} | "
          f"{'oui' if all(l_['eg']) and l_['okf'] else 'NON ' + str(l_['eg']) + ' facteur ' + str(l_['okf'])} | {'oui' if l_['okc'] else 'NON'} |")
    w("")
    n_hors = sum(not l_["okc"] for l_ in lignes)
    w(f"Toutes les valeurs affichées (heure, facteur, vitesse, bruit, vibrations) sont égales, à l'arrondi d'affichage, au recalcul "
      f"indépendant : **{'oui' if ok_tout and facteurs_ok else 'NON'}**. Écart à la fenêtre centrée dans la "
      f"tolérance sur les {len(lignes)} images : **{'oui' if not n_hors else f'NON ({n_hors} image(s))'}**. Repère « plus fort freinage » "
      f"visible sur l'image du creux de vitesse au péage : {'oui' if lignes[4]['repere'] == '1' else 'NON'}.\n")
    w("Les petits écarts à la fenêtre centrée viennent de ce que la vidéo agrège des secondes entières du trajet par seconde "
      "(grille de la figure 5), alors que la fenêtre centrée coupe les données à l'instant exact de l'image.\n")
    w("Pas fixe de 10 s de la figure 5 le plus proche, pour information (il peut être décalé de l'image de 5 s au plus ; en phase "
      "de freinage, la grandeur varie vite et l'écart n'est pas une erreur) :\n")
    w("| image | centre du pas (décalage) | vitesse / bruit / vibrations de la figure 5 | écart affiché − figure 5 |")
    w("|---|---|---|---|")
    for l_ in lignes:
        V5_, L5_, A5_ = l_["f5"]
        w(f"| n° {l_['k']} | {F5[l_['j5']]['heure_huawei']} ({l_['d5']:+.1f} s) | {V5_:.1f} km/h / {L5_:.1f} dB(A) / {A5_:.3f} m/s² | "
          f"{l_['V'] - V5_:+.1f} km/h ; {l_['L'] - L5_:+.2f} dB ; {l_['A'] - A5_:+.3f} m/s² |")
    w("")
    w("## 2. Même calcul que la vidéo aux centres des pas de la figure 5\n")
    w(f"`hyperlapse_30s.valeurs_10s` appliqué aux {len(c5)} centres de pas de la figure 5 : écart maximal {ex[0]:.3f} km/h, "
      f"{ex[1]:.3f} dB, {ex[2]:.4f} m/s² (arrondis du CSV de la figure 5 : 0.05 km/h, 0.05 dB, 0.0005 m/s²) ; "
      f"valeurs vides aux mêmes pas : {'oui' if nan_ok else 'NON'}.\n")
    w("## 3. Pic de vibrations et creux de vitesse au freinage\n")
    w(f"Plus fort freinage (trajet par seconde, définition de la figure 6) : {hh(t_fr)}. Sur ±90 s :\n")
    w(f"- vidéo : vitesse minimale à l'image {kv} ({hh(tj[kv])}, {v10[kv]:.1f} km/h) ; vibrations maximales à l'image {ka} "
      f"({hh(tj[ka])}, {a10[ka]:.2f} m/s²) ; écart {tj[ka] - tj[kv]:+.1f} s de temps réel, {ka - kv:+d} image(s) ;")
    w(f"- figure 5 : creux de vitesse au pas centré sur {F5[j5v]['heure_huawei']} ({V5[j5v]:.1f} km/h), pic de vibrations au pas "
      f"{F5[j5a]['heure_huawei']} ({A5[j5a]:.3f} m/s²) : {'même pas' if j5a == j5v else 'pas différents'} ;")
    w(f"- par seconde : vitesse minimale à {T[iv]['heure_huawei']} ({vT[iv]:.1f} km/h), {tT[iv] - t_fr:+.0f} s après l'instant de plus forte décélération ;")
    w(f"- maximum des vibrations sur toute la vidéo : image {k_glob} ({hh(tj[k_glob])}, {a10[k_glob]:.2f} m/s²).\n")
    w(f"Le pic de vibrations tombe sur le creux de vitesse du freinage (à 10 s près dans la vidéo, même pas de 10 s dans la figure 5) : "
      f"**{'oui' if pic_ok else 'NON'}**.\n")
    w("## 4. Loi de temps\n")
    w(f"Facteur instantané {loi['formule']} avec v10 la vitesse GPS sur 10 s centrées ; c = {loi['c']:.5f}, choisi pour que la route "
      f"dure {loi['route_ecran_s']:.2f} s à l'écran (+ 2 s de carton). Arrêt avant départ à facteur constant {loi['k_arret']:.2f}, "
      f"puis passage progressif vers la loi sur {loi['transition_reel_s']:g} s de temps réel.\n")
    w(f"Fenêtre du péage : {seg['peage']['debut'].replace(',', '.')} → {seg['peage']['fin'].replace(',', '.')}, "
      f"{seg['peage']['reel_s']:.1f} s réelles, {seg['peage']['ecran_s']:.2f} s à l'écran, facteur constant {seg['peage']['facteur']:.2f}.\n")
    w("| vitesse | 30 km/h | 50 km/h | 90 km/h | 130 km/h |")
    w("|---|---|---|---|---|")
    fa = loi["facteur_a"]
    w(f"| facteur | {fa['30_kmh']:.1f} | {fa['50_kmh']:.1f} | {fa['90_kmh']:.1f} | {fa['130_kmh']:.1f} |\n")
    w("| tronçon | heures (Huawei) | durée réelle | durée à l'écran | facteur moyen |")
    w("|---|---|---|---|---|")
    for cle, nom in (("arret", "Arrêt avant départ"), ("ville", "Ville"), ("autoroute", "Autoroute (freinage exclu)"),
                     ("peage", "Fenêtre du péage (facteur constant)"), ("peage_transitions", "Fenêtre du péage et ses transitions"),
                     ("freinage", "Freinage (jusqu'au creux de vitesse)"), ("freinage_episode", "Épisode de freinage (jusqu'au retour à 120 km/h)")):
        s_ = seg[cle]
        hs = (f"{s_['debut']} → {s_['fin']}" if "debut" in s_ else
              f"{s_['avant_freinage']['debut']} → {s_['avant_freinage']['fin']} et {s_['apres_freinage']['debut']} → {s_['apres_freinage']['fin']}")
        w(f"| {nom} | {hs.replace(',', '.')} | {s_['reel_s']:.1f} s | {s_['ecran_s']:.2f} s | × {s_['facteur_moyen']:.1f} |")
    w("")
    noms = dict(ville="ville", autoroute="autoroute", freinage="freinage", freinage_episode="épisode de freinage",
                peage="fenêtre du péage", peage_transitions="fenêtre du péage et transitions")
    w("Définitions :\n")
    for k_, n_ in noms.items():
        w(f"- {n_} : {seg[k_]['definition'].replace('>=', '≥')} ;")
    w("")
    w(f"Images de route dans la fenêtre du péage : {n_peage} ({h30.DUREE_PEAGE_ECRAN:g} s × 25 i/s = {h30.DUREE_PEAGE_ECRAN * 25:g}) ; "
      f"facteur de ces images : {kc_peage.min():.3f} à {kc_peage.max():.3f} (durée de la fenêtre / 4 s = {k_peage:.3f}).\n")
    w(f"Images de route pendant l'arrêt avant départ : {pj['images_pendant_arret']} (1.5 s × 25 i/s = 37.5). Facteur des images : "
      f"{kc.min():.2f} à {kc.max():.2f} ; facteurs affichés : {', '.join('× ' + str(x) for x in q['facteurs_affiches'])}.\n")
    if h30.NOM == "v4":
        o.extend(sections_v4(J, T, D=h30.donnees(), dos=dos, tp=(tp0, tp1)))
    (FIN / "controle_video.md").write_text("\n".join(o) + "\n", encoding="utf-8")
    print("\n".join(o))
    print(json.dumps(dict(valeurs_egales=ok_tout, facteurs_ok=facteurs_ok, figure5_exacte=[float(x) for x in ex],
                          pic_ok=bool(pic_ok), hors_tolerance=n_hors), ensure_ascii=False))


def sections_v4(J, T, D, dos, tp):
    from PIL import Image, ImageDraw
    o = []
    w = o.append
    LT4 = lire(FIN / "loi_temps_v4.csv", ";")
    pj4 = json.loads((FIN / "plan_v4.json").read_text(encoding="utf-8"))
    seg = pj4["loi_de_temps"]["segments"]
    jour = datetime.fromtimestamp(num(LT4[0]["t_huawei_epoch_s"])).date()
    ep = lambda x: datetime.combine(jour, datetime.strptime(x.replace(",", "."), "%H:%M:%S.%f").time()).timestamp()  # noqa: E731
    t4 = np.array([num(r["t_huawei_epoch_s"]) for r in LT4])
    k_ville = int(np.flatnonzero(t4 <= ep(seg["ville"]["fin"]))[-1])           # dernière image de la ville
    # 5. identité avec la v2
    J2 = lire(FIN / "incrustations_v2.csv", ";")
    n_cmp = 400
    diff_img, diff_txt = [], [k for k in range(n_cmp) if J2[k] != J[k]]
    planche = []
    for k, (a, b) in enumerate(zip(decoder(FIN / "hyperlapse_route_4-12_30s_v2.mp4", n_cmp), decoder(FIN / h30.MP4, n_cmp))):
        if not np.array_equal(a, b):
            diff_img.append((k, int((a != b).any(2).sum()), int(np.abs(a.astype(int) - b.astype(int)).max())))
        if k <= 200:
            planche.append((k, a[::6, ::6].copy(), b[::6, ::6].copy()))
    for g in range(0, len(planche), 50):
        lot = planche[g:g + 50]
        tw, th_ = lot[0][1].shape[1], lot[0][1].shape[0]
        S = Image.new("RGB", (5 * (2 * tw + 12), 10 * (th_ + 16)), (20, 20, 20))
        d_ = ImageDraw.Draw(S)
        for m, (k, a, b) in enumerate(lot):
            x0, y0 = (m % 5) * (2 * tw + 12), (m // 5) * (th_ + 16)
            S.paste(Image.fromarray(a), (x0, y0 + 14))
            S.paste(Image.fromarray(b), (x0 + tw + 2, y0 + 14))
            d_.text((x0 + 2, y0 + 1), f"{k} : v2 | v4" + ("" if not any(x[0] == k for x in diff_img) else " DIFFÉRENTES"), fill=(255, 230, 0))
        S.save(dos / f"planche_v2_v4_{lot[0][0]:03d}_{lot[-1][0]:03d}.png")
    prem = diff_img[0][0] if diff_img else None
    w("## 5. Ville identique à la v2\n")
    w(f"Images 0 à {n_cmp - 1} des deux MP4 décodées et comparées pixel par pixel ; journaux d'incrustation (`incrustations_v2.csv`, "
      f"`incrustations_v4.csv` : heure, facteur, valeurs affichées et non arrondies) comparés ligne par ligne. Fin de la ville : "
      f"{seg['ville']['fin'].replace(',', '.')}, dernière image de la ville n° {k_ville} (v2 et v4).\n")
    ok_v = (prem is None or prem > k_ville) and all(k > k_ville for k in diff_txt)
    w(f"- Images identiques à la v2 jusqu'à la fin de la ville (0 à {k_ville}), incrustations comprises : **{'oui' if ok_v else 'NON'}**.")
    w(f"- Première image décodée différente : {prem if prem is not None else 'aucune avant ' + str(n_cmp)} ; première ligne d'incrustation "
      f"différente : {diff_txt[0] if diff_txt else 'aucune'}. Fin de la zone où la loi et les photos de la v2 sont reprises : "
      f"{pj4['loi_de_temps']['fin_zone_identique_v2'].replace(',', '.')} (image {pj4['loi_de_temps']['images_imposees_v2']}).")
    if diff_img and prem <= k_ville:
        w(f"- Images de la ville qui diffèrent : {', '.join(str(x[0]) for x in diff_img if x[0] <= k_ville)}.")
    w(f"- Planches : `controle_v4/planche_v2_v4_*.png` (images 0 à 200, v2 à gauche, v4 à droite).\n")
    # 6. photos tenues et passages secs
    w("## 6. Photos tenues plus de 6 images et passages secs\n")
    w("Photo tenue : suite d'images pures (sans fondu) sur la même photo, plus de 6 images (0.24 s). Passage sec : deux images "
      "successives pures sur deux photos différentes, l'une des deux tenue 2 images ou plus (deux photos d'une seule image qui se "
      "suivent sont le défilement normal de l'hyperlapse, non compté). « Péage » : image dans la fenêtre du péage ou ses "
      "transitions (11:21:32.3 → 11:23:04.3).\n")
    tz0, tz1 = ep(seg["peage_transitions"]["debut"]), ep(seg["peage_transitions"]["fin"])
    res = {}
    for nom in ("v2", "v3", "v4"):
        if nom == "v4":
            S = [dict(palier=int(r["palier"]), suivant=None if r["palier_suivant"] == "" else int(r["palier_suivant"]),
                      alpha=float(r["alpha"]), longueur=int(r["longueur_palier"]), arret=r["arret"] == "1", photo=r["photo"])
                 for r in lire(FIN / "sources_images_v4.csv", ";")]
        else:
            S = sources_reconstituees(nom, nom, D)
        tt = np.array([num(r["t_huawei_epoch_s"]) for r in lire(FIN / f"loi_temps_{nom}.csv", ";")])
        zone = (tt >= tz0) & (tt <= tz1)
        res[nom] = maintiens_coupes(S, zone)
        tenues, coupes = res[nom]
        hors = [c for c in coupes if not c["zone"]]
        w(f"**{nom}** : {len(tenues)} photo(s) tenue(s) plus de 6 images ; {len(coupes)} passage(s) sec(s), dont {len(hors)} hors du péage.\n")
        for x in tenues:
            w(f"- tenue : images {x['de']} à {x['a']} ({x['n']} images, {x['n'] / 25:.2f} s)"
              + (f" — arrêt avant départ ({x['n'] - x['hors_arret']} images pendant l'arrêt, {x['hors_arret']} après)" if x["arret"] else "")
              + (" — péage" if x["zone"] else ""))
        if coupes:
            w(f"- passages secs (image d'arrivée) : {', '.join(str(c['image']) + (' (péage)' if c['zone'] else '') for c in coupes)}")
        w("")
    t4n, c4n = res["v4"]
    reste = [x for x in t4n if not x["zone"] and (not x["arret"] or x["hors_arret"] > 0)] + [c for c in c4n if not c["zone"]]
    w(f"Hors de la fenêtre du péage et de ses transitions, il reste en v4 : "
      f"{'aucune photo tenue ni passage sec' if not reste else str(len(reste)) + ' cas (voir la liste)'}, en dehors de l'arrêt avant départ.\n")
    print(json.dumps(dict(ville_identique=ok_v, premiere_image_differente=prem, reste_v4=len(reste)), ensure_ascii=False))
    return o


if __name__ == "__main__":
    main()
