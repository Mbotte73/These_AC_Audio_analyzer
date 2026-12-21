# -*- coding: utf-8 -*-
"""Contrôle de l'hyperlapse final : valeurs affichées contre trajet_par_seconde_these.csv et la figure 5.

1. 5 images extraites du MP4 (départ, départ + 2 min, plus fort freinage, une minute d'autoroute stable,
   dernière image avant le carton) -> video_finale/controle_final/*.png ;
2. pour chacune : texte affiché (journal du rendu, incrustations_final.csv), valeurs recalculées ici
   indépendamment à partir du trajet par seconde, pas de 10 s de la figure 5 le plus proche ;
3. même calcul que la vidéo (hyperlapse_30s.valeurs_10s) appliqué aux centres des 195 pas de la figure 5 :
   doit redonner la figure 5 ;
4. pic de vibrations et creux de vitesse autour du plus fort freinage.
Sortie : analyse/2026-12-04/video_finale/controle_video.md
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
SEUIL_DB, SEUIL_AV, SEUIL_V = 1.0, 0.05, 2.0


def lire(p, sep):
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter=sep))


def hh(t, d=1):
    s = datetime.fromtimestamp(t).strftime("%H:%M:%S.%f")
    return s[:9 + d] if d else s[:8]


def num(x):
    return float(x) if x not in ("", "nan", None) else np.nan


def recalcul(T, t):
    """Moyennes sur les secondes dont le centre est dans [t - 5, t + 5[ (calcul indépendant de la vidéo)."""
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
    return V, L, A, len(rows)


def extraire(mp4, k, dest):
    import imageio_ffmpeg
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(mp4), "-vf", f"select=eq(n\\,{k})",
                    "-fps_mode", "passthrough", "-frames:v", "1", str(dest)], check=True)
    return dest


def main():
    T = lire(chemins.TRAJET, ",")
    F5 = lire(chemins.FIGURES / "fig5_trajet_pas10s_0412.csv", ",")
    J = lire(FIN / f"incrustations_{h30.NOM}.csv", ";")
    pj = json.loads((FIN / f"plan_{h30.NOM}.json").read_text(encoding="utf-8"))
    q = json.loads((FIN / f"qualite_{h30.NOM}_{h30.N_ROUTE}.json").read_text(encoding="utf-8"))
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
    cibles = [("Départ (fin de l'arrêt avant départ)", t_dep), ("Départ + 2 min", t_dep + 120), ("Plus fort freinage", t_fr),
              (f"Autoroute stable ({hh(tT[i_aut] - 0.5, 0)} → {hh(tT[i_aut] + 59.5, 0)}, {v_aut:.1f} km/h, écart-type {s_aut:.1f} km/h)", t_aut),
              ("Dernière image avant le carton", None)]
    dos = FIN / "controle_final"
    dos.mkdir(exist_ok=True)
    lignes, ok_tout = [], True
    for nom, t in cibles:
        k = len(J) - 1 if t is None else int(np.argmin(np.abs(tj - t)))
        r = J[k]
        tk = tj[k]
        img = extraire(mp4, k, dos / f"image_{k:03d}.png")
        V, L, A, n = recalcul(T, tk)
        j5 = int(np.argmin(np.abs(c5 - tk)))
        d5 = tk - c5[j5]
        aff = (r["vitesse_affichee"], r["bruit_affiche"], r["vibrations_affichees"])
        eg = (aff[0] == h30.fmt(V, 0, "km/h"), aff[1] == h30.fmt(L, 1, "dB(A)"), aff[2] == h30.fmt(A, 2, "m/s²"),
              r["heure_affichee"] == hh(tk, 0))
        e5 = (V - V5[j5], L - L5[j5], A - A5[j5])
        ok5 = abs(e5[1]) < SEUIL_DB and abs(e5[2]) < SEUIL_AV
        ok_tout &= all(eg)
        lignes.append(dict(nom=nom, k=k, tk=tk, img=img.name, aff=aff, heure=r["heure_affichee"], V=V, L=L, A=A, n=n, eg=eg,
                           j5=j5, d5=d5, f5=(V5[j5], L5[j5], A5[j5]), e5=e5, ok5=ok5, repere=r["repere_freinage"]))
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
    pas = pj["pas_reel_s"]
    pic_ok = abs(tj[ka] - tj[kv]) <= 10 and j5a == j5v

    o = []
    w = o.append
    w("# Contrôle de la vidéo finale\n")
    w(f"Produit le {datetime.now():%d/%m/%Y %H:%M} par `outils/video/controle_video.py`. Vidéo : `{mp4.name}` "
      f"({mp4.stat().st_size / 1e6:.1f} Mo), {q['images']} images de route + {q['images_carton']} de carton à 25 i/s = {q['duree_s']:.0f} s ; "
      f"plage {pj['debut_huawei'].replace(',', '.')} → {pj['fin_huawei'].replace(',', '.')} (heure Huawei) ; pas réel {pas:.3f} s par image, "
      f"facteur {pj['facteur']:.2f} (affiché « × {q['facteur_affiche']} »).\n")
    w("Sources : `analyse/figures_these/trajet_par_seconde_these.csv` (une ligne par seconde) et `fig5_trajet_pas10s_0412.csv` "
      "(pas fixes de 10 s), produits par `figures_these.py`. Valeurs affichées : moyennes sur les secondes dont le centre est à moins "
      "de 5 s de l'instant de l'image (10 s), mêmes règles que la figure 5. Heure affichée : instant central de l'image, tronqué à la seconde.\n")
    w("## 1. Cinq images extraites du MP4\n")
    w(f"Images dans `controle_final/`. « Affiché » = texte incrusté (journal du rendu, vérifié à l'œil sur les images extraites) ; "
      f"« recalculé » = moyenne sur 10 s refaite ici à partir du trajet par seconde ; « figure 5 » = pas de 10 s le plus proche "
      f"(son centre est à moins de 5 s de l'image). Écart attendu à la figure 5 : moins de {SEUIL_DB:g} dB et {SEUIL_AV:g} m/s².\n")
    w("| image | instant (Huawei) | heure affichée | vitesse affichée / recalculée / fig. 5 | bruit affiché / recalculé / fig. 5 | "
      "vibrations affichées / recalculées / fig. 5 | écart à la fig. 5 (km/h ; dB ; m/s²) | affiché = recalculé | écart fig. 5 dans la tolérance |")
    w("|---|---|---|---|---|---|---|---|---|")
    for l_ in lignes:
        V5_, L5_, A5_ = l_["f5"]
        w(f"| {l_['nom']} : n° {l_['k']} (`{l_['img']}`) | {hh(l_['tk'])} | {l_['heure']} | {l_['aff'][0]} / {l_['V']:.2f} / {V5_:.1f} | "
          f"{l_['aff'][1]} / {l_['L']:.2f} / {L5_:.1f} | {l_['aff'][2]} / {l_['A']:.3f} / {A5_:.3f} | "
          f"{l_['e5'][0]:+.1f} ; {l_['e5'][1]:+.2f} ; {l_['e5'][2]:+.3f} (pas centré à {l_['d5']:+.1f} s) | "
          f"{'oui' if all(l_['eg']) else 'NON ' + str(l_['eg'])} | {'oui' if l_['ok5'] else 'NON'} |")
    w("")
    w(f"Toutes les valeurs affichées sont égales, à l'arrondi d'affichage, au recalcul indépendant : **{'oui' if ok_tout else 'NON'}**. "
      f"Repère « plus fort freinage » visible sur l'image du freinage : {'oui' if lignes[2]['repere'] == '1' else 'NON'}.\n")
    n_hors = sum(not l_["ok5"] for l_ in lignes)
    if n_hors:
        w(f"**{n_hors} image(s) hors de la tolérance par rapport à la figure 5.** La vidéo et la figure 5 n'ont pas les mêmes fenêtres : "
          "la vidéo moyenne les 10 s centrées sur l'image, la figure 5 des pas fixes de 10 s ; quand la grandeur varie vite (freinage), "
          "deux fenêtres décalées de quelques secondes donnent des valeurs différentes. Le contrôle exact est le § 2.\n")
    w("## 2. Même calcul que la vidéo aux centres des pas de la figure 5\n")
    w(f"`hyperlapse_30s.valeurs_10s` appliqué aux {len(c5)} centres de pas de la figure 5 : écart maximal {ex[0]:.3f} km/h, "
      f"{ex[1]:.3f} dB, {ex[2]:.4f} m/s² (arrondis du CSV de la figure 5 : 0.05 km/h, 0.05 dB, 0.0005 m/s²) ; "
      f"valeurs vides aux mêmes pas : {'oui' if nan_ok else 'NON'}.\n")
    w("## 3. Pic de vibrations et creux de vitesse au freinage\n")
    w(f"Plus fort freinage (trajet par seconde, définition de la figure 6) : {hh(t_fr)}. Sur ±90 s :\n")
    w(f"- vidéo : vitesse minimale à l'image {kv} ({hh(tj[kv])}, {v10[kv]:.1f} km/h) ; vibrations maximales à l'image {ka} "
      f"({hh(tj[ka])}, {a10[ka]:.2f} m/s²) ; écart {tj[ka] - tj[kv]:+.1f} s ({(tj[ka] - tj[kv]) / pas:+.0f} image(s)) ;")
    w(f"- figure 5 : creux de vitesse au pas centré sur {F5[j5v]['heure_huawei']} ({V5[j5v]:.1f} km/h), pic de vibrations au pas "
      f"{F5[j5a]['heure_huawei']} ({A5[j5a]:.3f} m/s²) : {'même pas' if j5a == j5v else 'pas différents'} ;")
    w(f"- par seconde : vitesse minimale à {T[iv]['heure_huawei']} ({vT[iv]:.1f} km/h), {tT[iv] - t_fr:+.0f} s après l'instant de plus forte décélération ;")
    w(f"- maximum des vibrations sur toute la vidéo : image {k_glob} ({hh(tj[k_glob])}, {a10[k_glob]:.2f} m/s²).\n")
    w(f"Le pic de vibrations tombe sur le creux de vitesse du freinage (à 10 s près dans la vidéo, même pas de 10 s dans la figure 5) : "
      f"**{'oui' if pic_ok else 'NON'}**.\n")
    (FIN / "controle_video.md").write_text("\n".join(o) + "\n", encoding="utf-8")
    print("\n".join(o))
    print(json.dumps(dict(valeurs_egales=ok_tout, figure5_exacte=[float(x) for x in ex], pic_ok=bool(pic_ok),
                          hors_tolerance=n_hors), ensure_ascii=False))


if __name__ == "__main__":
    main()
