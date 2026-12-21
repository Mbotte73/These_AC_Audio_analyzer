# -*- coding: utf-8 -*-
"""Hyperlapse de 30 s du trajet du 4/12 : photos plates ; facteur de temps constant (version 1), puis lié à la vitesse (version 2).

Différences avec hyperlapse_plates.py (dont les fichiers ne sont pas modifiés) :
  - plage : début de l'arrêt (vitesse GPS < 2 km/h sans interruption jusqu'au départ, premières
    positions GPS comprises, même imprécises, sauts retirés), fin : voir « Version finale » ; pendant l'arrêt, position figée à la médiane des positions de l'arrêt ;
  - 30 s à 25 i/s = 700 images de route + 50 images de carton de fin (sources) ; facteur constant ;
  - photos plates jusqu'à 50 m de la position cible (surcoût de 4 m par mètre au-delà de 20 m),
    à <= 20° du cap de route ; trou : photo plate voisine jusqu'à 100 m (250 m après le début de
    la trace gardée) ; ni 360° ni « trucbidule », SAUF au début (arrêt et virage de sortie), où
    aucune autre photo plate n'existe : « trucbidule » pendant l'arrêt, puis vue avant des 360°
    Grand Lyon (choix de l'utilisateur, 21/12) ;
  - Eric S 2023 : surcoût de 150 m par sous-vue là où une autre photo plate convient ;
  - cadre fixe par séquence (CADRES, CADRE_ERIC) : horizon vers le milieu, capot, tableau de
    bord, rétroviseurs et forme sombre d'Eric S retirés ;
  - programmation dynamique : pénalité de changement de séquence 800 m, coût de 40 m par degré
    d'écart entre la variation d'azimut des photos et la variation du cap de route ;
  - affichage : heure, facteur réel, vitesse, bruit, vibrations, mini-carte ; plus de frise ni de
    bandeau de sources (carton de fin de 2 s).
Version finale (21/12) :
  - plage : du début de l'arrêt avant départ (11:08:06) à la fin du son (11:33:41, 123205.WAV) ;
  - valeurs affichées lues dans analyse/figures_these/trajet_par_seconde_these.csv (figures_these.py :
    même recalage que la figure 5) : vitesse GPS, bruit (LAeq des 4 micros, moyenne énergétique),
    vibrations a_v, sur 10 s ; positions de la mini-carte ; repère du plus fort freinage ;
  - sous-vue sans photo pendant le trajet : photo de la sous-vue voisine (3 sous-vues au plus) ;
  - étape credits : video_finale/photos_utilisees.csv et outils/video/credits_photos.csv (sans position) ;
  - sorties *_final* dans analyse/2026-12-04/video_finale/ (les essais précédents ne sont pas modifiés).
Version 2 (21/12, « la ville passe trop vite ») :
  - loi de temps : facteur instantané k(t) = c · max(v10(t), 25 km/h)^1.5 (v10 : vitesse GPS sur 10 s centrées,
    trajet par seconde), c tel que la route dure 28 s ; arrêt avant départ en 1.5 s à facteur constant, puis passage
    progressif (sur 20 s de temps réel, en log k) vers la loi de vitesse ; facteur affiché = facteur instantané arrondi ;
  - images successives sur la même photo (facteur faible) : fondu enchaîné entre photos successives, aligné par
    homographie quand elle est fiable (fondu simple sinon) ; image tenue pendant l'arrêt ;
  - recadrage de stabilisation 3.5 % (au lieu de 10 %), correction réduite si elle découvrait un bord ;
  - moyennes d'images (flou, fondus) pondérées par un masque de validité adouci sur 40 px : ni bords répétés ni couture ;
  - sorties *_v2* (la version 1, *_final*, n'est pas modifiée).
Version 3 (21/12) :
  - ralenti au péage : fenêtre du passage de v10 sous 110 km/h avant le plus fort freinage (arrivée à une barrière de
    péage) à son retour au-dessus de 110 km/h, à facteur constant pour 4 s à l'écran, transitions douces (log k,
    smoothstep, 20 s de temps réel) de part et d'autre ; c recalculé pour 28 s de route ;
  - fondus longs seulement entre photos alignées ; sinon photo tenue puis fondu de 3 images à la limite des paliers,
    ou passage sec si l'une des deux photos tient 3 images ou moins (fenêtre du péage : sinon presque toutes les images
    seraient dédoublées) ;
  - vues 360° du départ recadrées (même taille de sortie) à côté de la zone effacée du câble de la caméra : la vue est
    recalculée depuis les tuiles sur le champ recadré (même géométrie qu'un recadrage, sans agrandir l'image de 1280 px) ;
  - sorties *_v3* (versions 1 et 2 non modifiées).
Usage : python hyperlapse_30s.py [--etapes plan,images,brutes,rendu,credits] [--n-images 200]
(la commande complète, figures comprises, est regenerer_video.py)
"""
import argparse
from datetime import datetime
import csv
import json
import math
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chemins  # noqa: E402
import hyperlapse as hl  # noqa: E402
import hyperlapse_plates as hp  # noqa: E402
import couverture_panoramax as cp  # noqa: E402

ICI = chemins.FINALE               # dossier de travail et caches (hors dépôt)
hl.PLAN = "plan_v5.csv"
NOM = "v5"                         # suffixe des sorties de cette version (versions 1 « final », 2, 3 et 4 non modifiées)
MP4 = "hyperlapse_route_4-12_v5.mp4"                # remplacé par le nom avec la durée (étape plan, plan_v5.json)
vr, vg = hl.vr, hl.vg
_PJ = ICI / f"plan_{NOM}.json"                  # version 5 : nombre d'images de route et nom du MP4 fixés par l'étape plan
W, H, FPS, NSOUS = hl.W, hl.H, hl.FPS, hl.NSOUS
N_ROUTE, N_CARTON = 700, 50                     # versions 1 à 4 : 28 s de route + 2 s de carton = 30 s
if _PJ.exists():
    _d = json.loads(_PJ.read_text(encoding="utf-8"))
    N_ROUTE, MP4 = int(_d.get("images_route", N_ROUTE)), _d.get("fichier_mp4", MP4)
V_ARRET = 2.0                                   # km/h
RPLATE, RMAX, ANGLE, SURCOUT = 20.0, 50.0, 20.0, 4.0
COUT_AUTRE, PEN_SEQ, W_CAP, COUT_ERIC = 60.0, 800.0, 40.0, 150.0
R_SECOURS = 100.0                               # trou : photos plates à <= 20° jusqu'à 100 m (photo voisine gardée)
COUT_360_EVITABLE = 300.0                       # début : surcoût d'une 360° là où une photo plate convient (version 2)
R_SECOURS_TRAJET = 250.0                        # trou après le début de la trace gardée : jusqu'à 250 m
R_ROUTE, R_ROUTE_DEBUT, MARGE_DEBUT = 20.0, 50.0, 60.0
LISSAGE = hp.LISSAGE
RECADRAGE = 0.035                               # marge de stabilisation (version 1 : 10 %, hyperlapse_plates)
EXPOSANT, V_PLANCHER = 1.5, 25.0                # k(t) = c · max(v10, 25 km/h)^1.5
DUREE_ARRET_ECRAN = 1.5                         # s à l'écran pour l'arrêt avant départ (facteur constant)
T_TRANSITION = 20.0                             # s de temps réel : passage progressif du facteur de l'arrêt à la loi
V_PEAGE = 110.0                                 # km/h : fenêtre du ralenti au péage (v10 sous ce seuil autour du freinage)
DUREE_PEAGE_ECRAN = 4.0                         # s à l'écran pour la fenêtre du péage (facteur constant)
T_TRANSITION_PEAGE = 20.0                       # s de temps réel de part et d'autre de la fenêtre du péage
FONDU_COURT = 3                                 # images de fondu entre deux photos non alignées
MARGE_CABLE = 16                                # px : écart minimal entre le recadrage 360° et la zone effacée
DUREE_ROUTE_V2_V4 = 28.0                        # s de route des versions 2 à 4 (cible de la bissection de c)
DECALAGE_PARITE = 25                            # version 5 : image k = image k + 25 de la v2 (voir paliers)
DUREE_ARRET_ECRAN_V5 = 0.5                      # s à l'écran pour l'arrêt avant départ (version 5)
MARGE_IDENTIQUE = 100                           # images (version 4) : loi et photos de la v2 jusqu'à 100 images après la ville
T_RACCORD_C = 20.0                              # s de temps réel (version 4) : passage de c_v2 à c_autoroute
RECADRER_360 = False                            # version 3 : vues 360° recadrées ; version 4 : cadrage de la v2
DT_LOI = 0.05                                   # s, pas d'intégration de la loi
N_VOISINE = 12                                  # sous-vue sans photo : photo d'une sous-vue voisine à 12 sous-vues au plus
AUTEURS_EXCLUS = hp.AUTEURS_EXCLUS
CADRE_ERIC = (0.5, 0.20, 0.80)                 # (centre x, y0, y1) en fractions ; largeur déduite pour du 16:9
# cadre fixe par séquence (médiane de 12 photos examinée) : horizon ramené vers le milieu, capot,
# tableau de bord et rétroviseur exclus ; même construction que pour Eric S 2023
CADRES = {"8b64cb42": (0.50, 0.12, 0.72),        # Penegal 2025 : capot et tableau de bord sous 0,75
          "9d037441": (0.55, 0.06, 0.94),        # Matthieu F4FNE 2024 (2048 x 914) : rétroviseur à gauche
          "3b402c2a": (0.50, 0.45, 0.95),        # geraldchatagnon 2019 : horizon vers 0,72
          "9bf1eecd": (0.50, 0.50, 1.00),        # geraldchatagnon 2018 : horizon vers 0,80
          "71dd903c": (0.50, 0.51, 0.91),        # Lejun 2025 (grand-angle 2048 x 1792) : horizon 0,78, capot sous 0,92
          "e13c7024": (0.50, 0.35, 0.95)}        # trucbidule 2024-01-04 (grand-angle, lieu de l'arrêt) : horizon 0,68
CACHE30 = ICI / "cache_api_30s"
FOND_VIDE = (38, 42, 48)
UA = {"User-Agent": "depouillement-these/0.1 (hyperlapse)"}
# début (arrêt et virage de sortie, avant la trace gardée) : aucune photo plate hors « trucbidule » ;
# choix de l'utilisateur (21/12) : « trucbidule » recadré pendant l'arrêt, puis vue avant des 360° Grand Lyon
LIC = {"CC-BY-SA-4.0": "CC BY-SA 4.0", "etalab-2.0": "Licence Ouverte 2.0 (Etalab)", "CC-BY-4.0": "CC BY 4.0"}


hl.photos_route = lambda: hl.lire_csv(ICI / "photos_route_30s.csv")      # 360° du début : liste étendue
_tuiles_info = hl.tuiles_info


def tuiles_info():
    info = _tuiles_info()
    for f in CACHE30.glob("*.json"):
        for ft in json.loads(f.read_text(encoding="utf-8")).get("features", []):
            tpl = (ft.get("asset_templates") or {}).get("tiles", {}).get("href")
            tms = ((ft["properties"].get("tiles:tile_matrix_sets") or {}).get("geovisio") or {}).get("tileMatrix")
            if tpl and tms:
                m = tms[0]
                info[ft["id"]] = (tpl, int(m["matrixWidth"]), int(m["matrixHeight"]), int(m["tileWidth"]))
    return info


hl.tuiles_info = tuiles_info


def est_eric23(p):
    return ("Eric S" in p["auteur"] or "eric_s" in p["auteur"]) and p["date"].startswith("2023")


def ecart(a):
    return (np.asarray(a) + 180) % 360 - 180


# ------------------------------------------------------------------ valeurs affichées (source unique)
def lire_trajet():
    """trajet_par_seconde_these.csv (figures_these.py) : une ligne par seconde, horloge Huawei."""
    if not chemins.TRAJET.exists():
        raise SystemExit(f"{chemins.TRAJET} manque : lancer outils/depouillement/figures_these.py (ou regenerer_video.py)")
    with open(chemins.TRAJET, newline="", encoding="utf-8") as f:
        R = list(csv.DictReader(f))
    col = lambda k, typ=float: np.array([typ(r[k]) if r[k] != "" else np.nan for r in R])  # noqa: E731
    return dict(t=col("t_huawei_epoch_s"), v=col("vitesse_GPS_kmh"), nv=col("n_points_GPS"), la=col("LAeq_4voies_1s_dBA"),
                ns=col("n_secondes_son"), av=col("a_v_1s_ms2"), na=col("n_secondes_accel"), arret=col("arret_avant_depart"),
                freinage=col("plus_fort_freinage"), lat=col("latitude"), lon=col("longitude"))


def valeurs_10s(TR, tq, fen=10.0, n_min=5):
    """Vitesse, LAeq et a_v sur les secondes du trajet dont le centre est dans [t - 5 s, t + 5 s[ (10 secondes).
    Mêmes règles que la figure 5 : vitesse = moyenne des points GPS ; LAeq = moyenne énergétique des secondes de son
    (chacune déjà moyenne énergétique des 4 voies) ; a_v = racine de la moyenne de a_v(1 s)² ; vide si moins de 5 s."""
    out = np.full((len(tq), 3), np.nan)
    nv, ns, na = (np.nan_to_num(TR[k]) for k in ("nv", "ns", "na"))
    for i, x in enumerate(tq):
        m = (TR["t"] >= x - fen / 2) & (TR["t"] < x + fen / 2)
        if nv[m].sum() >= n_min:
            out[i, 0] = np.nansum(nv[m] * TR["v"][m]) / nv[m].sum()
        if ns[m].sum() >= n_min:
            out[i, 1] = 10 * np.log10(np.nansum(ns[m] * 10 ** (TR["la"][m] / 10)) / ns[m].sum())
        if na[m].sum() >= n_min:
            out[i, 2] = np.sqrt(np.nansum(na[m] * TR["av"][m] ** 2) / na[m].sum())
    return out


# ------------------------------------------------------------------ loi de temps (version 2)
def facteur_affiche(k):
    """Facteur instantané arrondi : à 1 sous × 20, à 5 au-dessus."""
    return int(math.floor(k + 0.5)) if k < 19.5 else int(5 * math.floor(k / 5 + 0.5))


def loi_de_temps(D, variante="v4"):
    """Facteur instantané k(t) et temps écran τ(t) sur [h0, h1] (pas DT_LOI).
    Loi de la version 2 (variante « v2 », calcul inchangé) :
    - v10(t) : vitesse GPS sur les 10 s centrées sur t (valeurs_10s, mêmes règles que les valeurs affichées) ;
    - loi : k = c · max(v10, V_PLANCHER)^EXPOSANT ;
    - arrêt avant départ [t_arret0, t_arret1] : k constant = durée de l'arrêt / DUREE_ARRET_ECRAN ;
    - après l'arrêt : log k passe de celui de l'arrêt à celui de la loi sur T_TRANSITION s (smoothstep) ;
    - c (bissection) : τ(h1) = N_ROUTE / FPS (28 s).
    Version 4 : la loi v2 est reprise telle quelle (mêmes nombres) jusqu'à t_c0, MARGE_IDENTIQUE images après la fin de
    la ville en v2 ; ensuite c passe progressivement (log c, smoothstep, T_RACCORD_C s) de c_v2 à c_autoroute ; fenêtre
    du péage [tp0, tp1] (v10 < V_PEAGE autour du plus fort freinage) à k constant = durée / DUREE_PEAGE_ECRAN, raccordée
    par T_TRANSITION_PEAGE s de chaque côté (comme en version 3) ; c_autoroute (bissection) : τ(h1) = 28 s."""
    TR = D["TR"]
    ta0, ta1 = D["t_arret"]
    tg = np.arange(D["h0"], D["h1"] + DT_LOI / 2, DT_LOI)
    v = valeurs_10s(TR, tg)[:, 0]
    ok = np.isfinite(v)
    v_interp = int((~ok).sum())
    v = np.interp(tg, tg[ok], v[ok])
    ka = (ta1 - ta0) / DUREE_ARRET_ECRAN
    x = np.clip((tg - ta1) / T_TRANSITION, 0, 1)
    w = x * x * (3 - 2 * x)

    def facteurs(c):                                     # loi v2 (code de la version 2, inchangé)
        kv = c * np.maximum(v, V_PLANCHER) ** EXPOSANT
        return np.where(tg <= ta1, ka, np.exp((1 - w) * math.log(ka) + w * np.log(kv)))

    def ecran(k):
        f = 1 / k
        return np.r_[0, np.cumsum((f[1:] + f[:-1]) / 2 * DT_LOI)]

    def bissection(fk):
        lo, hi = 1e-4, 10.0
        for _ in range(100):
            c = math.sqrt(lo * hi)
            if ecran(fk(c))[-1] > DUREE_ROUTE_V2_V4:
                lo = c
            else:
                hi = c
        return c

    c2 = bissection(facteurs)
    k2 = facteurs(c2)
    tau2 = ecran(k2)
    # fin de la ville (définition de segments_loi) et fin de la zone identique à la v2
    n60 = int(round(60 / DT_LOI))
    run = np.convolve((v >= 90).astype(int), np.ones(n60, int), "full")[n60 - 1:]
    t_ville = float(tg[int(np.flatnonzero((tg > ta1) & (run >= n60))[0])])
    t_c0 = float(np.interp(np.interp(t_ville, tg, tau2) + MARGE_IDENTIQUE / FPS, tau2, tg))
    # fenêtre du péage : v10 sous V_PEAGE, autour du plus fort freinage (version 3)
    t_fr = float(TR["t"][TR["freinage"] == 1][0])
    i_fr = int(np.searchsorted(tg, t_fr))
    i_p0 = int(np.flatnonzero(v[:i_fr] >= V_PEAGE)[-1]) + 1          # premier point sous le seuil
    m = (tg >= t_fr) & (tg <= t_fr + 60)
    i_cr = int(np.flatnonzero(m)[np.argmin(v[m])])                     # creux de vitesse
    i_p1 = i_cr + int(np.flatnonzero(v[i_cr:] >= V_PEAGE)[0])          # retour au-dessus du seuil
    tp0, tp1 = float(tg[i_p0]), float(tg[i_p1])
    kp = (tp1 - tp0) / DUREE_PEAGE_ECRAN
    sm = lambda z: z * z * (3 - 2 * z)  # noqa: E731
    wp = np.where((tg >= tp0) & (tg <= tp1), 1.0,
                  np.where(tg < tp0, sm(np.clip(1 - (tp0 - tg) / T_TRANSITION_PEAGE, 0, 1)),
                           sm(np.clip(1 - (tg - tp1) / T_TRANSITION_PEAGE, 0, 1))))
    rc = sm(np.clip((tg - t_c0) / T_RACCORD_C, 0, 1))
    assert not wp[tg < t_c0 + T_RACCORD_C].any(), "la fenêtre du péage chevauche la zone identique à la v2"

    def facteurs4(ca):
        kv = np.exp(math.log(c2) + rc * (math.log(ca) - math.log(c2))) * np.maximum(v, V_PLANCHER) ** EXPOSANT
        lk = (1 - w) * math.log(ka) + w * np.log(kv)
        return np.where(tg < t_c0, k2, np.exp((1 - wp) * lk + wp * math.log(kp)))

    if variante == "v2":
        k, c, tau = k2, c2, tau2
    else:
        c = bissection(facteurs4)
        k = facteurs4(c)
        tau = ecran(k)
    return dict(tg=tg, v=v, k=k, tau=tau, c=c, c_v2=c2, k_arret=ka, v_interpolees=v_interp, peage=(tp0, tp1), k_peage=kp,
                i_peage=(i_p0, i_p1), k2=k2, tau2=tau2,
                creux_peage=float(tg[i_cr]), t_ville=t_ville, t_c0=t_c0, variante=variante,
                t_de_tau=lambda q: np.interp(q, tau, tg), k_de_t=lambda t: np.interp(t, tg, k),
                tau_de_t=lambda t: np.interp(t, tg, tau), v_de_t=lambda t: np.interp(t, tg, v))


def loi_v5(D):
    """Loi de la version 5, construite sur les temps écran τ des versions 2 et 4 (mêmes nombres là où elles sont reprises) :
    - arrêt avant départ : τ_v2 × DUREE_ARRET_ECRAN_V5 / DUREE_ARRET_ECRAN (facteur constant 3 fois celui de la v2) ;
    - de la fin de l'arrêt au raccord avant le péage : τ = τ_v2 − (DUREE_ARRET_ECRAN − DUREE_ARRET_ECRAN_V5), soit 1.00 s
      exactement, donc 25 images : l'image k de la v5 est l'image k + 25 de la v2 ;
    - zone du péage (fenêtre et transitions de T_TRANSITION_PEAGE s, indices de grille de la v4) : τ = τ_v4 − m / FPS,
      m entier : l'image k de la v5 est l'image k + m de la v4 ;
    - raccord avant la zone : log c passe de c_v2 à c_autoroute de la v4 (smoothstep) sur R s, R ajusté (bissection, R >= 20 s)
      pour que le décalage avec la v4 tombe sur un nombre entier d'images ;
    - raccord après la zone : log c revient de c_autoroute à c_v2 sur T_RACCORD_C s ; ensuite, loi de la v2.
    La durée de route est celle qui en résulte, arrondie à l'image."""
    L2, L4 = loi_de_temps(D, "v2"), loi_de_temps(D, "v4")
    tg, v = L2["tg"], L2["v"]
    tau2, k2, tau4, k4 = L2["tau"], L2["k"], L4["tau"], L4["k"]
    ta0, ta1 = D["t_arret"]
    n_tr = int(round(T_TRANSITION_PEAGE / DT_LOI))
    iz0, iz1 = L4["i_peage"][0] - n_tr, L4["i_peage"][1] + n_tr
    lr = math.log(L4["c"] / L2["c"])
    sm = lambda z: z * z * (3 - 2 * z)  # noqa: E731
    arret = tg <= ta1
    d_arret = DUREE_ARRET_ECRAN - DUREE_ARRET_ECRAN_V5
    i1 = int(np.flatnonzero(arret)[-1]) + 1                  # premier point après l'arrêt

    def avant_zone(R):
        """τ_v5 et k_v5 de la fin de l'arrêt à iz0 (inclus) pour un raccord de R s finissant en iz0."""
        s_ = sm(np.clip((tg[i1:iz0 + 1] - (tg[iz0] - R)) / R, 0, 1))
        kk = k2[i1:iz0 + 1] * np.exp(s_ * lr)
        d = np.r_[0, np.cumsum(((1 / kk[1:] + 1 / kk[:-1]) - (1 / k2[i1 + 1:iz0 + 1] + 1 / k2[i1:iz0])) / 2 * DT_LOI)]
        return tau2[i1:iz0 + 1] - d_arret + d, kk

    f = lambda R: avant_zone(R)[0][-1] - tau4[iz0]  # noqa: E731
    cible = math.floor(f(20.0) * FPS) / FPS                  # décalage entier d'images le plus proche, atteignable
    lo, hi = 20.0, 200.0
    assert f(hi) < cible <= f(lo)
    for _ in range(100):
        mi = (lo + hi) / 2
        if f(mi) > cible:
            lo = mi
        else:
            hi = mi
    R = (lo + hi) / 2
    m = int(round(-cible * FPS))
    t5a, k5a = avant_zone(R)
    tau5 = np.empty_like(tau2)
    k5 = np.empty_like(k2)
    tau5[:i1] = tau2[:i1] * (DUREE_ARRET_ECRAN_V5 / DUREE_ARRET_ECRAN)
    k5[:i1] = k2[:i1] * (DUREE_ARRET_ECRAN / DUREE_ARRET_ECRAN_V5)
    tau5[i1:iz0 + 1], k5[i1:iz0 + 1] = t5a, k5a
    tau5[iz0:iz1 + 1] = tau4[iz0:iz1 + 1] - m / FPS          # zone du péage : τ de la v4 décalé de m images
    k5[iz0:iz1 + 1] = k4[iz0:iz1 + 1]
    s_ = sm(np.clip(1 - (tg[iz1:] - tg[iz1]) / T_RACCORD_C, 0, 1))
    k5[iz1:] = k2[iz1:] * np.exp(s_ * lr)
    f_ = 1 / k5[iz1:]
    tau5[iz1:] = tau5[iz1] + np.r_[0, np.cumsum((f_[1:] + f_[:-1]) / 2 * DT_LOI)]
    t_r0 = float(tg[iz0] - R)
    return dict(tg=tg, v=v, k=k5, tau=tau5, c=L2["c"], c_v2=L2["c"], c_autoroute_v4=L4["c"], k_arret=float(k5[0]),
                v_interpolees=L2["v_interpolees"], peage=L4["peage"], k_peage=L4["k_peage"], creux_peage=L4["creux_peage"],
                t_ville=L2["t_ville"], t_c0=t_r0, variante="v5", decalage_v2_images=int(round(d_arret * FPS)),
                decalage_v4_images=m, raccord_avant_s=R, raccord_avant=(t_r0, float(tg[iz0])),
                zone_peage=(float(tg[iz0]), float(tg[iz1])), raccord_apres=(float(tg[iz1]), float(tg[iz1] + T_RACCORD_C)),
                L2=L2, L4=L4,
                t_de_tau=lambda q: np.interp(q, tau5, tg), k_de_t=lambda t: np.interp(t, tg, k5),
                tau_de_t=lambda t: np.interp(t, tg, tau5), v_de_t=lambda t: np.interp(t, tg, v))


def segments_loi(D, LT):
    """Durées réelles et à l'écran : arrêt, ville, autoroute, freinage (définitions écrites dans le JSON du plan)."""
    tg, v, tau = LT["tg"], LT["v"], LT["tau"]
    ta0, ta1 = D["t_arret"]
    TR = D["TR"]
    t_fr = float(TR["t"][TR["freinage"] == 1][0])
    # ville : de la fin de l'arrêt au premier instant à partir duquel v10 reste >= 90 km/h pendant 60 s
    n60 = int(round(60 / DT_LOI))
    haut = v >= 90
    run = np.convolve(haut.astype(int), np.ones(n60, int), "full")[n60 - 1:]       # nb de points >= 90 dans [i, i + 60 s[
    i_v = int(np.flatnonzero((tg > ta1) & (run >= n60))[0])
    t_ville = float(tg[i_v])
    # freinage : de la dernière v10 >= 120 km/h avant le plus fort freinage au creux de v10 qui suit (60 s au plus) ;
    # épisode complet : jusqu'au retour de v10 à 120 km/h
    i_fr = int(np.searchsorted(tg, t_fr))
    i_a = int(np.flatnonzero(v[:i_fr] >= 120)[-1])
    m = (tg >= t_fr) & (tg <= t_fr + 60)
    i_b = int(np.flatnonzero(m)[np.argmin(v[m])])
    i_c = i_b + int(np.flatnonzero(v[i_b:] >= 120)[0])
    T = lambda a, b: dict(debut=vr.hms(a, True), fin=vr.hms(b, True), reel_s=round(float(b - a), 1),  # noqa: E731
                          ecran_s=round(float(LT["tau_de_t"](b) - LT["tau_de_t"](a)), 2),
                          facteur_moyen=round(float((b - a) / max(LT["tau_de_t"](b) - LT["tau_de_t"](a), 1e-9)), 1))
    aut1, aut2 = T(t_ville, tg[i_a]), T(tg[i_c], D["h1"])
    seg = dict(
        arret=dict(**T(ta0, ta1), definition="vitesse GPS < 2 km/h sans interruption jusqu'au départ (facteur constant)"),
        transition=dict(**T(ta1, ta1 + T_TRANSITION), definition=f"{T_TRANSITION:g} s de temps réel après l'arrêt"),
        ville=dict(**T(ta1, t_ville), definition="de la fin de l'arrêt au premier instant à partir duquel la vitesse sur 10 s "
                                                 "reste >= 90 km/h pendant 60 s (transition comprise)"),
        freinage=dict(**T(tg[i_a], tg[i_b]), definition="de la dernière vitesse sur 10 s >= 120 km/h avant le plus fort freinage "
                                                        "au creux de vitesse qui suit"),
        freinage_episode=dict(**T(tg[i_a], tg[i_c]), definition="du début du freinage au retour de la vitesse sur 10 s à 120 km/h"),
        autoroute=dict(reel_s=round(aut1["reel_s"] + aut2["reel_s"], 1), ecran_s=round(aut1["ecran_s"] + aut2["ecran_s"], 2),
                       avant_freinage=aut1, apres_freinage=aut2,
                       definition="de la fin de la ville à la fin du son, épisode de freinage exclu"),
        creux_vitesse=dict(heure=vr.hms(tg[i_b], True), v10_kmh=round(float(v[i_b]), 1)),
        peage=dict(**T(*LT["peage"]), facteur=round(LT["k_peage"], 2),
                   definition=f"de la première v10 < {V_PEAGE:g} km/h avant le plus fort freinage au retour de v10 à "
                              f"{V_PEAGE:g} km/h après le creux (facteur constant)"),
        peage_transitions=dict(**T(LT["peage"][0] - T_TRANSITION_PEAGE, LT["peage"][1] + T_TRANSITION_PEAGE),
                               definition=f"fenêtre du péage et {T_TRANSITION_PEAGE:g} s de transition de chaque côté"))
    seg["autoroute"]["facteur_moyen"] = round(seg["autoroute"]["reel_s"] / seg["autoroute"]["ecran_s"], 1)
    return seg


# ------------------------------------------------------------------ trajectoire étendue
def donnees():
    g = vg.lire_gps(vr.GPS, 180.0)
    thg = g["t0_sys"] + g["t"] + vr.D_HX
    vg_kmh = g["v"] * 3.6
    T = hl.lire_csv(hl.TEST / "trace_couverture.csv")
    tk = g["t0_sys"] + np.array([float(t["t_xiaomi_s"]) for t in T]) + vr.D_HX
    latk = np.array([float(t["lat"]) for t in T])
    lonk = np.array([float(t["lon"]) for t in T])
    # arrêt : dernier bloc continu de points à v < 2 km/h avant le début de la trace gardée
    lent = np.nan_to_num(vg_kmh, nan=np.inf) < V_ARRET
    i1 = int(np.flatnonzero(lent & (thg < tk[0]))[-1])
    i0 = i1
    while i0 > 0 and lent[i0 - 1]:
        i0 -= 1
    mlat, mlon = float(np.median(g["lat"][i0:i1 + 1])), float(np.median(g["lon"][i0:i1 + 1]))
    deb = np.arange(i0, len(thg))
    deb = deb[(thg[deb] < tk[0] - 0.5)]
    sauts = deb[g["saut"][deb]]
    deb = deb[~g["saut"][deb]]
    lat_d, lon_d = g["lat"][deb].copy(), g["lon"][deb].copy()
    lat_d[deb <= i1], lon_d[deb <= i1] = mlat, mlon
    th = np.r_[thg[deb], tk]
    lat, lon = np.r_[lat_d, latk], np.r_[lon_d, lonk]
    lat0, lon0 = float(lat.mean()), float(lon.mean())
    x, y = vr.xy(lat, lon, lat0, lon0)
    s = np.r_[0, np.cumsum(np.hypot(np.diff(x), np.diff(y)))]
    TR = lire_trajet()
    h1 = float(TR["t"][np.nan_to_num(TR["ns"]) > 0].max() + 0.5)                     # fin du son (dernière seconde)
    hacc = g["hacc"][i0:i1 + 1]
    arret = dict(debut=vr.hms(thg[i0], True), fin=vr.hms(thg[i1], True), duree_s=float(thg[i1] - thg[i0]),
                 points=int(i1 - i0 + 1), lat_mediane=mlat, lon_mediane=mlon,
                 hacc_mediane_m=float(np.median(hacc)), hacc_max_m=float(hacc.max()),
                 critere=f"vitesse GPS < {V_ARRET:g} km/h sans interruption jusqu'au départ")
    debut = dict(points_ajoutes=int(len(deb)), sauts_retires=[vr.hms(thg[i], True) for i in sauts],
                 de=vr.hms(thg[deb[0]], True), a=vr.hms(thg[deb[-1]], True),
                 hacc_mediane_m=float(np.median(g["hacc"][deb])), hacc_max_m=float(g["hacc"][deb].max()),
                 longueur_m=float(s[len(deb)]) if len(deb) < len(s) else float(s[-1]))
    return dict(th=th, lat=lat, lon=lon, x=x, y=y, s=s, lat0=lat0, lon0=lon0, s_trace0=float(s[len(deb)]),
                TR=TR, h0=float(thg[i0]), h1=float(h1),
                t_arret=(float(thg[i0]), float(thg[i1])), arret=arret, debut=debut)


# ------------------------------------------------------------------ photos le long de la trace étendue
def get_json(url):
    CACHE30.mkdir(exist_ok=True)
    cle = CACHE30 / (urllib.parse.quote(url.split("?", 1)[1], safe="")[:180] + ".json")
    if cle.exists():
        return json.loads(cle.read_text(encoding="utf-8"))
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
        d = json.load(r)
    cle.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    time.sleep(1.2)
    return d


def photos(D):
    f = ICI / "photos_route_30s.csv"
    if f.exists():
        return hl.lire_csv(f)
    # nouvelles boîtes : tronçons de 250 m du début (arrêt -> début de la trace gardée + 100 m), marge 60 m
    m = D["s"] <= D["s_trace0"] + 100
    sd, latd, lond = D["s"][m], D["lat"][m], D["lon"][m]
    dlat = MARGE_DEBUT / 111_000
    dlon = MARGE_DEBUT / (111_000 * math.cos(math.radians(D["lat0"])))
    n_req = 0
    for a in np.arange(0, sd[-1] + 1, 250):
        k = (sd >= a - 1) & (sd <= a + 251)
        bb = f"{lond[k].min() - dlon:.6f},{latd[k].min() - dlat:.6f},{lond[k].max() + dlon:.6f},{latd[k].max() + dlat:.6f}"
        d = get_json(f"{cp.API}?bbox={bb}&limit=10000")
        assert len(d["features"]) < 10000
        n_req += 1
    feats = {}
    for dossier in (hl.TEST / "cache_api", ICI / "cache_api", CACHE30):
        for fj in sorted(dossier.glob("*.json")):
            for ft in json.loads(fj.read_text(encoding="utf-8")).get("features", []):
                feats[ft["id"]] = ft
    P = [cp.proprietes(ft) for ft in feats.values()]
    px, py = vr.xy(np.array([p["lat"] for p in P]), np.array([p["lon"] for p in P]), D["lat0"], D["lon0"])
    # polyligne sans points répétés (arrêt figé)
    garde = np.r_[True, np.hypot(np.diff(D["x"]), np.diff(D["y"])) > 0.01]
    xs, ys, ss = D["x"][garde], D["y"][garde], D["s"][garde]
    from scipy.spatial import cKDTree
    pres = cKDTree(np.c_[xs, ys]).query(np.c_[px, py], distance_upper_bound=300)[0] < 300
    idx = np.flatnonzero(pres)
    d_, s_ = cp.dist_polyligne(px[idx], py[idx], xs, ys, ss)
    out = []
    for j, a, b in zip(idx, d_, s_):
        lim = R_ROUTE_DEBUT if b <= D["s_trace0"] else R_ROUTE
        if a < lim:
            p = P[j]
            p["dist_route_m"], p["abscisse_m"] = round(float(a), 2), round(float(b), 1)
            out.append(p)
    out.sort(key=lambda p: p["abscisse_m"])
    cols = ["id", "collection", "lat", "lon", "dist_route_m", "abscisse_m", "date", "azimut", "fov", "est_360",
            "instance", "instance_url", "licence", "licence_url", "auteur", "sd", "hd"]
    with open(f, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, cols, delimiter=";")
        w.writeheader()
        for p in out:
            w.writerow({c: p[c] for c in cols})
    print(f"  requêtes du début (cache_api_30s) : {n_req} ; photos retenues : {len(out)}")
    return hl.lire_csv(f)


# ------------------------------------------------------------------ plan
def selection(D, th, forced=None):
    """Choix d'une photo par sous-vue (instants th) : candidats, coûts et programmation dynamique (code de la version 2).
    forced : {sous-vue: indice de photo} imposés (version 4 : photos de la v2 sur la ville et la marge qui suit)."""
    sq = np.interp(th, D["th"], D["s"])
    xq, yq = hl.pos_abscisse(D, sq)
    capq = hl.cap_route(D, sq)
    P = [p for p in photos(D) if p["azimut"] not in ("", "None")]
    px, py = vr.xy(np.array([float(p["lat"]) for p in P]), np.array([float(p["lon"]) for p in P]), D["lat0"], D["lon0"])
    ps = np.array([float(p["abscisse_m"]) for p in P])
    az = np.array([float(p["azimut"]) for p in P])
    pen = np.array([hp.est_penegal(p) for p in P])
    e23 = np.array([est_eric23(p) for p in P])
    e360 = np.array([p["est_360"] == "True" for p in P])
    tb = np.array([p["auteur"] in AUTEURS_EXCLUS for p in P])
    normale = ~e360 & ~tb
    _, cidx = np.unique(np.array([p["collection"] for p in P]), return_inverse=True)
    VIDE = len(P)                                         # candidat fictif « sans photo »
    px, py, ps = np.r_[px, np.nan], np.r_[py, np.nan], np.r_[ps, np.nan]
    az, pen, e23 = np.r_[az, np.nan], np.r_[pen, False], np.r_[e23, False]
    e360, tb, normale = np.r_[e360, False], np.r_[tb, False], np.r_[normale, False]
    az_tr = np.where(e360, np.nan, az)                   # 360° : vue avant au cap de route, sans écart d'azimut
    cidx = np.r_[cidx, -1]
    eric_evitable = np.zeros(len(th), bool)
    cands, couts, secours = [], [], Counter()
    for i in range(len(th)):
        d = np.hypot(px - xq[i], py - yq[i])
        da = np.abs(ecart(az - capq[i]))
        ok = normale & (d < RMAX) & (da <= ANGLE)
        eric_evitable[i] = (ok & ~e23).any()
        c = np.flatnonzero(ok)
        if len(c) == 0:
            c = np.flatnonzero(normale & (d < R_SECOURS) & (da <= ANGLE))
            secours["50_a_100m"] += len(c) > 0
        if len(c) == 0 and sq[i] > D["s_trace0"]:
            c = np.flatnonzero(normale & (d < R_SECOURS_TRAJET) & (da <= ANGLE))
            secours["100_a_250m"] += len(c) > 0
        if len(c) == 0 and sq[i] <= D["s_trace0"]:
            c = np.flatnonzero(tb & ~e360 & (d < RMAX) & (da <= ANGLE))
            secours["trucbidule_debut"] += len(c) > 0
            if len(c):
                cout = d[c] + COUT_AUTRE
                o = np.argsort(cout)[:60]
                cands.append(c[o])
                couts.append(cout[o])
                continue
            c = np.flatnonzero(e360 & (d < RMAX))
            secours["360_debut"] += len(c) > 0
            if len(c):
                cout = d[c] + COUT_AUTRE
                o = np.argsort(cout)[:60]
                cands.append(c[o])
                couts.append(cout[o])
                continue
        if len(c) == 0:
            cands.append(np.array([VIDE]))             # aucune photo plate utilisable : image neutre
            couts.append(np.array([0.0]))
            secours["sans_photo"] += 1
            continue
        # Eric S 2023 : surcoût de 150 m par sous-vue là où une autre photo plate convient (sinon recadré)
        cout = d[c] + COUT_AUTRE * ~pen[c] + SURCOUT * np.maximum(d[c] - RPLATE, 0) + COUT_ERIC * (e23[c] & eric_evitable[i])
        o = np.argsort(cout)[:60]
        c, cout = c[o], cout[o]
        if sq[i] <= D["s_trace0"]:
            # début : 360° gardées en recours coûteux là où une photo plate existe, pour que l'avancée reste monotone
            # au passage 360° -> photo plate (version 2 : l'échantillonnage plus fin y faisait reculer de 33 m)
            c3 = np.flatnonzero(e360 & (d < RMAX))
            o3 = np.argsort(d[c3])[:20]
            c, cout = np.r_[c, c3[o3]], np.r_[cout, d[c3[o3]] + COUT_AUTRE + COUT_360_EVITABLE]
            secours["360_recours_debut"] += len(c3) > 0
        cands.append(c)
        couts.append(cout)
    for i, j in (forced or {}).items():                  # choix imposés (version 4 : photos de la v2)
        cands[i], couts[i] = np.array([j]), np.array([0.0])
    BIG = 1e7
    Dp, back = couts[0].copy(), []
    for i in range(1, len(cands)):
        a, b = cands[i - 1], cands[i]
        dcap = ecart(capq[i] - capq[i - 1])
        exc = np.nan_to_num(np.abs(ecart(az_tr[b][None, :] - az_tr[a][:, None] - dcap)), nan=0.0)
        with np.errstate(invalid="ignore"):
            recul = (ps[b][None, :] < ps[a][:, None])
        tot = (Dp[:, None] + PEN_SEQ * (cidx[a][:, None] != cidx[b][None, :]) + W_CAP * exc + BIG * recul)
        k = np.argmin(tot, 0)
        back.append(k)
        Dp = tot[k, np.arange(len(b))] + couts[i]
    j = int(np.argmin(Dp))
    ch = [0] * len(cands)
    ch[-1] = j
    for i in range(len(cands) - 1, 0, -1):
        j = int(back[i - 1][j])
        ch[i - 1] = j
    ids = [int(cands[i][ch[i]]) for i in range(len(cands))]
    return dict(sq=sq, xq=xq, yq=yq, capq=capq, P=P, px=px, py=py, az=az, e360=e360, e23=e23, eric_evitable=eric_evitable,
                ids=ids, secours=secours, VIDE=VIDE)


def grille(n):
    """Temps écran des sous-vues de n images : 25 i/s, 3 sous-vues par image."""
    return ((np.arange(n)[:, None] + (np.arange(NSOUS)[None, :] + 0.5) / NSOUS) / FPS).ravel()


def etape_plan():
    global N_ROUTE, MP4
    D = donnees()
    LT = loi_v5(D)
    N_ROUTE = int(round(LT["tau"][-1] * FPS))
    MP4 = f"hyperlapse_route_4-12_{(N_ROUTE + N_CARTON) / FPS:.1f}s_v5.mp4"
    tau_q = grille(N_ROUTE)
    th = LT["t_de_tau"](tau_q)
    # plans des versions 2 et 4 recalculés (mêmes lois, même code) : leurs instants et leurs photos sont repris là où la
    # v5 reprend leur temps écran (v2 décalée de 25 images après l'arrêt ; v4 décalée de m images dans la zone du péage)
    L2, L4 = LT["L2"], LT["L4"]
    th2, th4 = L2["t_de_tau"](grille(700)), L4["t_de_tau"](grille(700))
    ids2 = selection(D, th2)["ids"]
    pref = np.flatnonzero(th2 < L4["t_c0"])
    pref = pref[pref == np.arange(len(pref))]
    assert np.array_equal(th4[pref], th2[pref])
    ids4 = selection(D, th4, {int(i): ids2[i] for i in pref})["ids"]
    d2, d4 = NSOUS * LT["decalage_v2_images"], NSOUS * LT["decalage_v4_images"]
    r0, (z0, z1) = LT["raccord_avant"][0], LT["zone_peage"]
    forced, ecarts, groupes = {}, {"v2": 0.0, "v4": 0.0}, Counter()
    for s_ in range(len(th)):
        if tau_q[s_] <= DUREE_ARRET_ECRAN_V5 and 0 <= s_ + d2 < len(th2):      # arrêt : photo de l'arrêt de la v2
            forced[s_] = ids2[s_ + d2]
            groupes["arret"] += 1
        elif th[s_] < r0 and 0 <= s_ + d2 < len(th2):                          # v2 décalée de 25 images
            ecarts["v2"] = max(ecarts["v2"], abs(th[s_] - th2[s_ + d2]))
            th[s_] = th2[s_ + d2]
            forced[s_] = ids2[s_ + d2]
            groupes["v2"] += 1
        elif z0 <= th[s_] <= z1 and 0 <= s_ + d4 < len(th4):                  # zone du péage : v4 décalée de m images
            ecarts["v4"] = max(ecarts["v4"], abs(th[s_] - th4[s_ + d4]))
            th[s_] = th4[s_ + d4]
            forced[s_] = ids4[s_ + d4]
            groupes["v4"] += 1
    assert max(ecarts.values()) < 1e-6, ecarts                                  # mêmes instants, aux arrondis près
    S = selection(D, th, forced)
    sq, xq, yq, capq, P, px, py, az = (S[k] for k in ("sq", "xq", "yq", "capq", "P", "px", "py", "az"))
    e360, e23, eric_evitable, ids, secours, VIDE = (S[k] for k in ("e360", "e23", "eric_evitable", "ids", "secours", "VIDE"))
    L = []
    for i, j in enumerate(ids):
        if j == VIDE:
            L.append(dict(sous_vue=i, image=i // NSOUS, heure_huawei=vr.hms(th[i], True), t_h=f"{th[i]:.3f}",
                          abscisse_m=f"{sq[i]:.1f}", cap_route_deg=f"{capq[i]:.2f}", photo_id="", collection="aucune",
                          auteur="", date="", licence="", instance="", est_360="", azimut="", dist_m="", ecart_cap_deg="",
                          eric_s_2023=0, eric_evitable=0, abscisse_photo_m="", sd=""))
            continue
        p = P[j]
        L.append(dict(sous_vue=i, image=i // NSOUS, heure_huawei=vr.hms(th[i], True), t_h=f"{th[i]:.3f}",
                      abscisse_m=f"{sq[i]:.1f}", cap_route_deg=f"{capq[i]:.2f}", photo_id=p["id"], collection=p["collection"],
                      auteur=p["auteur"], date=p["date"], licence=p["licence"], instance=p["instance"], est_360=p["est_360"],
                      azimut=p["azimut"], dist_m=f"{math.hypot(px[j] - xq[i], py[j] - yq[i]):.1f}",
                      ecart_cap_deg="" if e360[j] else f"{abs(ecart(az[j] - capq[i])):.1f}", eric_s_2023=int(e23[j]),
                      eric_evitable=int(eric_evitable[i]),
                      abscisse_photo_m=p["abscisse_m"], sd=p["sd"]))
    # sous-vue sans photo pendant le trajet (après le début de la trace gardée) : photo de la sous-vue suivante
    # (sinon précédente) la plus proche, à N_VOISINE sous-vues au plus ; l'avancée reste monotone
    voisines = []
    vides_avant = [dict(sous_vue=i, image=i // NSOUS, heure=vr.hms(th[i], True)) for i, r in enumerate(L) if not r["photo_id"]]
    for i, r in enumerate(L):
        r["photo_voisine"] = 0
    for i, r in enumerate(L):
        if r["photo_id"] or sq[i] <= D["s_trace0"]:
            continue
        for dj in [*range(1, N_VOISINE + 1), *range(-1, -N_VOISINE - 1, -1)]:
            j = i + dj
            if 0 <= j < len(L) and L[j]["photo_id"] and not L[j]["photo_voisine"]:
                q = dict(L[j])
                pj_ = ids[j]
                q.update(sous_vue=i, image=i // NSOUS, heure_huawei=vr.hms(th[i], True), t_h=f"{th[i]:.3f}", abscisse_m=f"{sq[i]:.1f}",
                         cap_route_deg=f"{capq[i]:.2f}", dist_m=f"{math.hypot(px[pj_] - xq[i], py[pj_] - yq[i]):.1f}",
                         ecart_cap_deg="" if e360[pj_] else f"{abs(ecart(az[pj_] - capq[i])):.1f}", photo_voisine=1)
                L[i] = q
                voisines.append(dict(sous_vue=i, image=i // NSOUS, heure=vr.hms(th[i], True), de_la_sous_vue=j,
                                     photo_id=q["photo_id"], dist_m=q["dist_m"]))
                break
    with open(ICI / hl.PLAN, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(L[0]), delimiter=";")
        w.writeheader()
        w.writerows(L)
    # loi par image (instant central = sous-vue centrale) : sans position
    tc = th[1::NSOUS]
    kc = LT["k_de_t"](tc)
    kc[tau_q[1::NSOUS] <= DUREE_ARRET_ECRAN_V5] = LT["k_arret"]          # images de l'arrêt : facteur de l'arrêt
    with open(ICI / f"loi_temps_{NOM}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["image", "temps_ecran_s", "t_huawei_epoch_s", "heure_huawei", "vitesse_10s_kmh", "facteur", "facteur_affiche"])
        for k_ in range(N_ROUTE):
            w.writerow([k_, f"{(k_ + 0.5) / FPS:.3f}", f"{tc[k_]:.3f}", vr.hms(tc[k_], True), f"{LT['v_de_t'](tc[k_]):.2f}",
                        f"{kc[k_]:.3f}", facteur_affiche(kc[k_])])
    seg = segments_loi(D, LT)
    c = LT["c"]
    loi = dict(formule=f"k(t) = c · max(v10(t), {V_PLANCHER:g} km/h)^{EXPOSANT:g}", c=c, k_arret=LT["k_arret"],
               c_v2=LT["c_v2"], fin_ville=vr.hms(LT["t_ville"], True), fin_zone_identique_v2=vr.hms(LT["t_c0"], True),
               c_autoroute_v4=LT["c_autoroute_v4"], arret_ecran_v5_s=DUREE_ARRET_ECRAN_V5,
               decalage_v2_images=LT["decalage_v2_images"], decalage_v4_images=LT["decalage_v4_images"],
               raccord_avant=[vr.hms(x, True) for x in LT["raccord_avant"]], raccord_avant_s=LT["raccord_avant_s"],
               zone_peage=[vr.hms(x, True) for x in LT["zone_peage"]], raccord_apres=[vr.hms(x, True) for x in LT["raccord_apres"]],
               hors_loi=[[vr.hms(D["t_arret"][0], True), vr.hms(D["t_arret"][1] + T_TRANSITION, True)],
                         [vr.hms(LT["raccord_avant"][0], True), vr.hms(LT["raccord_apres"][1], True)]],
               sous_vues_reprises=dict(groupes), ecart_max_instants_s=ecarts,
               sous_vues_imposees_v2=len(forced), images_imposees_v2=len(forced) // NSOUS,
               arret_ecran_s=DUREE_ARRET_ECRAN_V5, transition_reel_s=T_TRANSITION, route_ecran_s=float(LT["tau"][-1]),
               facteur_a=dict((f"{x}_kmh", round(c * max(x, V_PLANCHER) ** EXPOSANT, 2)) for x in (25, 30, 50, 90, 110, 130)),
               facteur_min=float(LT["k"].min()), facteur_max=float(LT["k"].max()),
               facteur_images=dict(min=float(kc.min()), max=float(kc.max()), mediane=float(np.median(kc))),
               pas_reel_images_s=dict(min=float(np.diff(tc).min()), max=float(np.diff(tc).max())),
               v10_interpolees=LT["v_interpolees"], segments=seg)
    res = dict(images_route=N_ROUTE, images_carton=N_CARTON, fichier_mp4=MP4, duree_s=(N_ROUTE + N_CARTON) / FPS, sous_vues=len(L),
               loi_de_temps=loi, facteur_moyen=(D["h1"] - D["h0"]) / (N_ROUTE / FPS),
               debut_huawei=vr.hms(D["h0"], True), fin_huawei=vr.hms(D["h1"], True),
               arret=D["arret"], debut_trace=D["debut"], sous_vues_sans_photo_avant_comblement=vides_avant,
               images_pendant_arret=int(np.sum((th[1::NSOUS] >= D["t_arret"][0]) & (th[1::NSOUS] <= D["t_arret"][1]))),
               photos_pendant_arret=sorted(set(L[i]["photo_id"] for i in range(len(L)) if D["t_arret"][0] <= th[i] <= D["t_arret"][1])),
               secours=dict(secours), sous_vues_photo_voisine=voisines, freinage=None,
               parametres=dict(RPLATE=RPLATE, RMAX=RMAX, ANGLE=ANGLE, SURCOUT_m_par_m=SURCOUT, COUT_AUTRE=COUT_AUTRE,
                               PEN_SEQ=PEN_SEQ, W_CAP_m_par_deg=W_CAP, COUT_ERIC=COUT_ERIC, R_SECOURS=R_SECOURS,
                               R_SECOURS_TRAJET=R_SECOURS_TRAJET, LISSAGE_CAP_M=hl.LISSAGE_CAP_M, N_VOISINE=N_VOISINE, COUT_360_EVITABLE=COUT_360_EVITABLE,
                               R_ROUTE=R_ROUTE, R_ROUTE_DEBUT=R_ROUTE_DEBUT, CADRE_ERIC=CADRE_ERIC, CADRES=CADRES),
               auteurs_exclus=AUTEURS_EXCLUS)
    res.update(mesures_plan(L, N_ROUTE))
    (ICI / f"plan_{NOM}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k not in ("photos_pendant_arret",)}, ensure_ascii=False, indent=1))


def mesures_plan(L, n):
    """Mesures de qualité du plan sur les n premières images (sous-vue centrale de chaque image)."""
    Lt = L[:n * NSOUS]
    c_tout = [Lt[k * NSOUS + 1] for k in range(n)]
    vides = [r for r in c_tout if not r["photo_id"]]
    L = [r for r in Lt if r["photo_id"]]
    # variations entre images successives qui ont toutes deux une photo
    paires = [(a, b) for a, b in zip(c_tout[:-1], c_tout[1:]) if a["photo_id"] and b["photo_id"]]
    c = [r for r in c_tout if r["photo_id"]]
    azv = lambda r: float(r["cap_route_deg"] if r["est_360"] == "True" else r["azimut"])  # noqa: E731  (360° : vue au cap)
    az0 = np.array([azv(a) for a, _ in paires])
    az1 = np.array([azv(b) for _, b in paires])
    dph = np.abs(ecart(az1 - az0))
    dcr = ecart(np.array([float(b["cap_route_deg"]) - float(a["cap_route_deg"]) for a, b in paires]))
    drt = np.abs(dcr)
    exc = np.abs(ecart(az1 - az0 - dcr))
    hv = drt <= 8.0                                       # hors virage : le cap de route varie de 8° au plus
    dist = np.array([float(r["dist_m"]) for r in L])
    pc = lambda x, q: float(np.percentile(x, q)) if len(x) else None  # noqa: E731
    return dict(
        images_sans_photo=len(vides),
        images_sans_photo_heures=[vides[0]["heure_huawei"], vides[-1]["heure_huawei"]] if vides else None,
        changements_sequence_images=int(sum(a["collection"] != b["collection"] for a, b in zip(c[:-1], c[1:]))),
        changements_sequence_sous_vues=int(sum(a["collection"] != b["collection"] for a, b in zip(L[:-1], L[1:]))),
        variation_cap_photos_deg=dict(max=float(dph.max()), p95=pc(dph, 95), mediane=float(np.median(dph)),
                                      images_sup_8=int((dph > 8).sum())),
        variation_cap_photos_hors_virage_deg=dict(max=float(dph[hv].max()), p95=pc(dph[hv], 95),
                                                  images_sup_8=int((dph[hv] > 8).sum()), transitions=int(hv.sum())),
        variation_cap_route_deg=dict(max=float(drt.max()), p95=pc(drt, 95)),
        ecart_variation_photos_route_deg=dict(max=float(exc.max()), p95=pc(exc, 95)),
        dist_photo_position_m=dict(mediane=float(np.median(dist)), p95=pc(dist, 95), max=float(dist.max()),
                                   part_sup_20m=float(np.mean(dist > 20))),
        ecart_cap_photo_route_deg=dict(mediane=float(np.median([float(r["ecart_cap_deg"]) for r in L if r["ecart_cap_deg"]])),
                                       max=float(np.max([float(r["ecart_cap_deg"]) for r in L if r["ecart_cap_deg"]]))),
        images_360=int(sum(r["est_360"] == "True" for r in c)),
        images_trucbidule=int(sum(r["auteur"] in AUTEURS_EXCLUS for r in c)),
        part_360=float(np.mean([r["est_360"] == "True" for r in L])),
        part_eric_s_2023_sous_vues=float(np.mean([str(r["eric_s_2023"]) == "1" for r in L])),
        eric_s_2023_sous_vues_avec_autre_photo_possible=int(sum(str(r["eric_s_2023"]) == "1" and str(r["eric_evitable"]) == "1" for r in L)),
        sous_vues_au_dela_de_50m=int(sum(float(r["dist_m"]) >= RMAX for r in L)),
        part_penegal_sous_vues=float(np.mean([hp.est_penegal(r) for r in L])),
        avancee_monotone=all(float(b["abscisse_photo_m"]) >= float(a["abscisse_photo_m"]) for a, b in zip(L[:-1], L[1:])),
        photos_distinctes=len(set(r["photo_id"] for r in L)),
        sequences=dict(Counter(f"{r['auteur']} {r['date']} {r['licence']} ({r['collection'][:8]})" for r in L)),
        licences=dict(Counter(r["licence"] for r in L)),
    )


# ------------------------------------------------------------------ images
def etape_images(n_images=None):
    plan = hl.lire_csv(ICI / hl.PLAN)
    if n_images:
        plan = [r for r in plan if int(r["image"]) < n_images]
    (ICI / "images_plates").mkdir(exist_ok=True)
    taches = [(r["sd"], ICI / "images_plates" / f"{r['photo_id']}.jpg") for r in {r["photo_id"]: r for r in plan if r["photo_id"] and r["est_360"] != "True"}.values()]
    taches = [t for t in taches if not t[1].exists()]
    print(f"  {len(taches)} photos plates à télécharger")
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda t: hl.telecharger(*t), taches))
    if any(r["est_360"] == "True" for r in plan):
        masques_nouveaux(plan)
        hl.etape_images(n_images)
    tot = sum(f.stat().st_size for d in ("images", "images_plates", "masques/sd") for f in (ICI / d).rglob("*.jpg") if (ICI / d).exists())
    print(f"  cache images (tout video_finale) : {tot / 1e9:.2f} Go")


def masques_nouveaux(plan):
    """Masques des séquences 360° du plan qui n'en ont pas encore (masques existants non recalculés)."""
    cols = sorted({r["collection"] for r in plan if r["est_360"] == "True"})
    nouv = [c for c in cols if not (ICI / "masques" / f"{c}.png").exists()]
    print(f"  séquences 360° : {len(cols)}, masques à calculer : {len(nouv)}")
    if not nouv:
        return
    tmp = f"plan_{NOM}_masques.csv"
    lignes = [r for r in plan if r["collection"] in nouv]
    with open(ICI / tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(lignes[0]), delimiter=";")
        w.writeheader()
        w.writerows(lignes)
    fj = ICI / "masques" / "masques.json"
    avant = json.loads(fj.read_text(encoding="utf-8")) if fj.exists() else {}
    ancien, hl.PLAN = hl.PLAN, tmp
    try:
        hl.etape_masques()
    finally:
        hl.PLAN = ancien
    nouveau = json.loads(fj.read_text(encoding="utf-8"))
    (ICI / "masques" / f"masques_{NOM}.json").write_text(json.dumps(nouveau, ensure_ascii=False, indent=1), encoding="utf-8")
    fj.write_text(json.dumps({**avant, **nouveau}, ensure_ascii=False, indent=1), encoding="utf-8")


def cadre(r):
    return CADRE_ERIC if str(r["eric_s_2023"]) == "1" else CADRES.get(r["collection"][:8])


def base_plate(u, cad):
    """Photo plate en 1280 x 720 sans reprojection : cadre fixe de la séquence, sinon recadrage central 16:9."""
    im = cv2.cvtColor(cv2.imread(str(ICI / "images_plates" / f"{u}.jpg")), cv2.COLOR_BGR2RGB)
    if cad:
        h, w = im.shape[:2]
        cx, y0, y1 = cad
        lw = (y1 - y0) * h * W / H
        x0 = int(round(min(max(cx * w - lw / 2, 0), w - lw)))
        im = im[round(y0 * h):round(y1 * h), x0:x0 + int(round(lw))]
        return cv2.resize(im, (W, H), interpolation=cv2.INTER_AREA if im.shape[1] >= W else cv2.INTER_CUBIC)
    s = max(W / im.shape[1], H / im.shape[0])
    im = cv2.resize(im, (round(im.shape[1] * s), round(im.shape[0] * s)), interpolation=cv2.INTER_AREA)
    y0, x0 = (im.shape[0] - H) // 2, (im.shape[1] - W) // 2
    return im[y0:y0 + H, x0:x0 + W]


PLUME = 40.0                                    # px : le masque de validité passe de 0 à 1 sur 40 px depuis le bord
EPS_SECOURS = 0.01                              # poids de l'image de secours (bords répétés) là où aucune couche n'est valide
VERSION_IMAGES = "v5b"                          # entre dans la clé du cache des images


def deformer(im, M):
    """Image déformée par l'homographie M (bords répétés) et masque de validité adouci : 0 hors de l'image source,
    1 à plus de PLUME px de son bord (pas de couture visible là où une couche s'arrête)."""
    out = cv2.warpPerspective(im, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    m = cv2.warpPerspective(np.ones((H, W), np.uint8), M, (W, H), flags=cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT)
    m[[0, -1], :] = 0
    m[:, [0, -1]] = 0
    d = cv2.distanceTransform(m, cv2.DIST_L2, 3)
    return out, np.clip(d / PLUME, 0, 1)[:, :, None].astype(np.float32)


def melange(couches, secours):
    """Moyenne pondérée de (image, masque, poids) ; l'image de secours ne compte que là où aucune couche n'est valide."""
    num = sum(p * m * im for im, m, p in couches) + EPS_SECOURS * secours
    den = sum(p * m for _, m, p in couches) + EPS_SECOURS
    return num / den


def fondu(A, B, al, Hm):
    """Fondu enchaîné de A (al = 0) vers B (al = 1). Hm : homographie qui amène B sur A (None : fondu simple).
    Avec Hm : B part aligné sur A et revient à sa géométrie, A part de la sienne et finit aligné sur B (matrices
    interpolées linéairement) ; les pixels sans source valide ne comptent pas."""
    if Hm is None:
        return (1 - al) * A.astype(np.float32) + al * B.astype(np.float32)
    I3 = np.eye(3)
    Hb = Hm / Hm[2, 2]
    Hi = np.linalg.inv(Hb)
    Hi /= Hi[2, 2]
    At, mA = deformer(A, (1 - al) * I3 + al * Hi)
    Bt, mB = deformer(B, (1 - al) * Hb + al * I3)
    return melange([(At, mA, 1 - al), (Bt, mB, al)], (1 - al) * At + al * Bt)


def paliers(plan, n, D):
    """Paliers : images successives sur la même photo centrale. Chaque palier a une ancre (son milieu) où la photo est
    pure ; pendant l'arrêt, l'ancre s'étend jusqu'à la dernière image de l'arrêt (photo tenue)."""
    c = [plan[k * NSOUS + 1] for k in range(n)]
    t = np.array([float(r["t_h"]) for r in c])
    arret = (t >= D["t_arret"][0]) & (t <= D["t_arret"][1])
    P = []
    for k in range(n):
        if P and P[-1]["id"] == c[k]["photo_id"] and c[k]["photo_id"]:
            P[-1]["b"] = k
        else:
            P.append(dict(id=c[k]["photo_id"], a=k, b=k))
    for p in P:
        st = [k for k in range(p["a"], p["b"] + 1) if arret[k]]
        p["lo"], p["hi"] = (p["a"], max(st)) if st else ((p["a"] + p["b"]) / 2,) * 2
        # ligne centrale (cap des vues 360°) : arrondi au pair comme dans la version de référence, dont les indices d'image
        # sont décalés de DECALAGE_PARITE (version 5 : 25 images de plus en v2) ; round() de Python arrondit les demis au pair
        p["ligne"] = c[int(round((p["a"] + p["b"]) / 2 + DECALAGE_PARITE)) - DECALAGE_PARITE]
    return P, arret


def fondus(P, n, aligne, zone=None):
    """Pour chaque image : (indice du palier, indice du palier suivant ou None, al). Entre les ancres de deux paliers :
    - photos alignées (aligne(i, j) vrai) : fondu long, al = position entre les deux ancres ;
    - sinon (version 3) : photo tenue, puis fondu de FONDU_COURT images centré sur la limite des deux paliers
      (al = 1/4, 1/2, 3/4 pour 3 images, la moitié sur la 1re image du palier suivant), photo suivante tenue ensuite ;
      si l'un des deux paliers a FONDU_COURT images ou moins, il n'y a pas la place de tenir la photo : passage sec.
    Un palier d'une image a son ancre sur l'image. aligne n'est appelé que s'il y a des images entre les deux ancres.
    zone (version 4) : booléen par image ; la règle de la version 3 ne s'applique qu'aux paires de paliers dont une image
    intermédiaire est dans la zone (fenêtre du péage et ses transitions) ; ailleurs, fondu long comme en version 2."""
    out = [None] * n
    for i, p in enumerate(P):
        for k in range(p["a"], p["b"] + 1):
            out[k] = (i, None, 0.0)
    for i in range(len(P) - 1):
        p, q = P[i], P[i + 1]
        ks = [k for k in range(n) if p["hi"] < k < q["lo"]]
        if not ks or not p["id"] or not q["id"]:
            continue
        if (zone is not None and not any(zone[k] for k in ks)) or aligne(i, i + 1):
            for k in ks:
                out[k] = (i, i + 1, (k - p["hi"]) / (q["lo"] - p["hi"]))
        elif min(p["b"] - p["a"], q["b"] - q["a"]) + 1 <= FONDU_COURT:   # suites trop courtes pour tenir la photo :
            for k in ks:                                                    # passage sec, sans image dédoublée
                out[k] = (i, None, 0.0) if k < q["a"] else (i + 1, None, 0.0)
        else:
            for k in ks:
                al = min(max((k - q["a"]) / (FONDU_COURT + 1) + 0.5, 0.0), 1.0)      # 1/4, 1/2, 3/4 autour de q["a"]
                out[k] = (i, None, 0.0) if al <= 0 else ((i + 1, None, 0.0) if al >= 1 else (i, i + 1, al))
    return out


def couvre(M):
    """Vrai si l'image stabilisée (transformée affine M) couvre tout le cadre : aucun bord découvert."""
    Mi = cv2.invertAffineTransform(M)
    c = np.array([[0, 0, 1], [W - 1, 0, 1], [W - 1, H - 1, 1], [0, H - 1, 1]], float) @ Mi.T
    return bool((c[:, 0] >= 0).all() and (c[:, 0] <= W - 1).all() and (c[:, 1] >= 0).all() and (c[:, 1] <= H - 1).all())


HORIZON_Y = H / 2 + (W / 2) / math.tan(math.radians(hl.HFOV) / 2) * math.tan(math.radians(hl.TANGAGE))   # ≈ 393 px


def vue_recadree(r, meta, x0, y0, w, inpaint=True):
    """hyperlapse.vue (photo 360°) sur le champ [x0, x0 + w] × [y0, y0 + w·H/W] de la vue W × H (mêmes axes, même
    focale), rendu en W × H directement depuis les tuiles : même cadre que recadrer puis agrandir la vue, sans
    l'agrandissement de l'image de W px."""
    from scipy.ndimage import map_coordinates
    u = r["photo_id"]
    m = meta[u]
    cap, az = float(r["cap_route_deg"]), float(r["azimut"])
    cols_u = sorted(set(json.loads(r["_cols"])))
    rows = vr.lignes_utiles(m["nrow"])
    b = hl.bande(u, r["collection"], cols_u, rows, m, inpaint)
    tw, ws, hs = m["tw_red"], m["ncol"] * m["tw_red"], m["nrow"] * m["tw_red"]
    f = (W / 2) / math.tan(math.radians(hl.HFOV) / 2)
    h = w * H / W
    uu, vv = np.meshgrid(x0 + (np.arange(W) + 0.5) * w / W - W / 2, y0 + (np.arange(H) + 0.5) * h / H - H / 2)
    p_ = math.radians(hl.TANGAGE)
    yv, zv = -vv * math.cos(p_) + f * math.sin(p_), vv * math.sin(p_) + f * math.cos(p_)
    lon = np.arctan2(uu, zv) + math.radians((cap - az + 180) % 360 - 180)
    lat = np.arctan2(yv, np.hypot(uu, zv))
    gx_ = ((0.5 + lon / (2 * math.pi)) * ws - 0.5) % ws
    tcol = np.floor(gx_ / tw).astype(int)
    pos = {c: i for i, c in enumerate(cols_u)}
    idx = np.vectorize(lambda c: pos.get(c, -1))(tcol)
    sx = np.where(idx >= 0, idx * tw + (gx_ - tcol * tw), 0)
    sy = (0.5 - lat / math.pi) * hs - 0.5 - rows[0] * tw
    return np.stack([map_coordinates(b[:, :, k].astype(np.float32), [sy, sx], order=1, mode="nearest") for k in range(3)], -1)


def zone_effacee(r, meta):
    """Pixels effacés par inpainting dans la vue 360° (câble devant la caméra et zone traitée autour, toit du véhicule) :
    différence entre la vue sans et avec effacement, élargie de MARGE_CABLE px. Renvoie le masque et la colonne du câble
    (colonne la plus effacée entre 40 et 560 px de haut)."""
    a, b = hl.vue(r, meta, inpaint=False), hl.vue(r, meta)
    d = (np.abs(a - b).sum(2) > 12).astype(np.uint8)
    d = cv2.morphologyEx(d, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    d = cv2.dilate(d, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * MARGE_CABLE + 1, 2 * MARGE_CABLE + 1)))
    return d, int(np.argmax(d[40:560].mean(0)))


def cadres_libres(d, xc, w, cote, dy_max=120):
    """Cadres 16:9 de largeur w sans pixel effacé, du côté `cote` de la colonne du câble xc, horizon à 54.6 % de la
    hauteur du cadre à dy_max px près. Renvoie (x0, y0) le plus proche du centre de l'image, ou None."""
    w = int(w)
    h = int(round(w * H / W))
    S = np.pad(d.astype(np.int64).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    y0s = np.arange(0, H - h + 1, 2)
    x0s = np.arange(0, W - w + 1, 2)
    if not len(y0s) or not len(x0s):
        return None
    Y, X = np.meshgrid(y0s, x0s, indexing="ij")
    R = S[Y + h, X + w] - S[Y, X + w] - S[Y + h, X] + S[Y, X]
    ystar = HORIZON_Y - 0.546 * h
    ok = (R == 0) & (np.abs(Y - ystar) <= dy_max) & ((X >= xc) if cote == "droite" else (X + w <= xc))
    if not ok.any():
        return None
    cout = np.where(ok, np.abs(X - (W - w) / 2) + 0.5 * np.abs(Y - ystar), np.inf)
    j = np.unravel_index(np.argmin(cout), cout.shape)
    return int(X[j]), int(Y[j])


def recadrages_360(P, meta, idx):
    """Recadrage 16:9 de chaque palier 360° (indices idx, dans l'ordre) hors des pixels effacés (zone_effacee).
    - pour chaque côté du câble, plus grande largeur possible (pas de 8 px) ;
    - côté : un seul changement de côté sur la suite, choisi pour garder les cadres les plus larges ;
    - largeur lissée (minimum glissant sur 5 paliers puis moyenne sur 5), jamais au-delà de la largeur possible ;
    - position : la plus proche du centre de l'image, horizon à 54.6 % de la hauteur du cadre (comme la vue entière)."""
    Z = [zone_effacee(P[i]["ligne"], meta) for i in idx]
    n = len(idx)
    dispo = {}
    for cote in ("droite", "gauche"):
        L = []
        for d, xc in Z:
            w_ok = 0
            for w in range(W, 199, -8):
                if cadres_libres(d, xc, w, cote) is not None:
                    w_ok = w
                    break
            L.append(w_ok)
        dispo[cote] = np.array(L, float)
    best = None
    for premier, second in (("droite", "gauche"), ("gauche", "droite")):
        for sw in range(n + 1):
            wv = np.r_[dispo[premier][:sw], dispo[second][sw:]]
            if (wv < 200).any():
                continue
            cout = float(np.sum(1 / wv))
            if best is None or cout < best[0]:
                best = (cout, premier, second, sw)
    _, premier, second, sw = best
    cote = [premier if j < sw else second for j in range(n)]
    wd = np.array([dispo[cote[j]][j] for j in range(n)])
    wl = wd.copy()
    for seg in (list(range(0, sw)), list(range(sw, n))):
        if not seg:
            continue
        x = wd[seg]
        mn = np.array([x[max(0, j - 2):j + 3].min() for j in range(len(x))])
        av = np.array([mn[max(0, j - 2):j + 3].mean() for j in range(len(x))])
        wl[seg] = np.minimum(av, x)
    out = {}
    for j, i in enumerate(idx):
        d, xc = Z[j]
        w = int(wl[j]) // 2 * 2
        pos = cadres_libres(d, xc, w, cote[j])
        while pos is None:                               # grille de 2 px : réduire jusqu'à trouver un cadre libre
            w -= 8
            pos = cadres_libres(d, xc, w, cote[j])
        out[i] = dict(photo_id=P[i]["id"], images=[P[i]["a"], P[i]["b"]], colonne_cable=xc, cote=cote[j],
                      largeur_possible=int(wd[j]), x0=pos[0], y0=pos[1], largeur=w, agrandissement=round(W / w, 3),
                      pixels_effaces_dans_le_cadre=int(d[pos[1]:pos[1] + round(w * H / W), pos[0]:pos[0] + w].sum()))
    return out


def etape_brutes(n_images=None):
    plan = hl.lire_csv(ICI / hl.PLAN)
    n = n_images or N_ROUTE
    D = donnees()
    meta = None
    if any(r["est_360"] == "True" for r in plan[:n * NSOUS]):
        plan, meta = hl.plan_avec_colonnes()
    (ICI / f"brutes_{NOM}").mkdir(exist_ok=True)
    (ICI / f"sous_vues_{NOM}").mkdir(exist_ok=True)
    stats = dict(images_flou_1=0, images_flou_2=0, images_flou_3=0, alignements_rejetes=0, images_fondu=0, fondus_longs_alignes=0,
                 fondus_courts_non_alignes=0, paires_fondu=0, paires_fondu_alignees=0, images_tenues_arret=0, images_eric_recadrees=0,
                 images_cadre_fixe=0, images_360=0)
    P, arret = paliers(plan, n, D)
    idx360 = [i for i, p in enumerate(P) if p["id"] and p["ligne"]["est_360"] == "True"]
    rec = recadrages_360(P, meta, idx360) if idx360 and RECADRER_360 else {}
    (ICI / f"recadrages_360_{NOM}.json").write_text(json.dumps(list(rec.values()), ensure_ascii=False, indent=1), encoding="utf-8")
    imgs, seq_c = [], []
    fnb = ICI / f"sous_vues_{NOM}" / "photos_par_image.json"
    nbs = json.loads(fnb.read_text(encoding="utf-8")) if fnb.exists() else {}
    cache_im, cache_H = {}, {}

    def image_palier(i):
        """Image d'une photo de palier : vue avant (360°) au cap de la ligne centrale du palier, sinon photo plate cadrée."""
        if i not in cache_im:
            if len(cache_im) > 6:
                cache_im.pop(next(iter(cache_im)))
            r = P[i]["ligne"]
            if r["est_360"] == "True" and i in rec:      # vue avant recadrée à côté de la zone effacée (version 3)
                q = rec[i]
                cache_im[i] = np.clip(vue_recadree(r, meta, q["x0"], q["y0"], q["largeur"]), 0, 255).astype(np.uint8)
            elif r["est_360"] == "True":                 # vue avant au cap de route, sans recadrage (versions 2 et 4)
                cache_im[i] = np.clip(hl.vue(r, meta), 0, 255).astype(np.uint8)
            else:
                cache_im[i] = base_plate(r["photo_id"], cadre(r))
        return cache_im[i]

    def homog(i, j):
        if (i, j) not in cache_H:
            Hm, _ = hp.homographie(image_palier(i), image_palier(j))
            cache_H[(i, j)] = Hm
            stats["paires_fondu"] += 1
            stats["paires_fondu_alignees"] += Hm is not None
        return cache_H[(i, j)]

    LTc = hl.lire_csv(ICI / f"loi_temps_{NOM}.csv")
    tci = np.array([float(r["t_huawei_epoch_s"]) for r in LTc])[:n]
    pj = json.loads((ICI / f"plan_{NOM}.json").read_text(encoding="utf-8"))["loi_de_temps"]["segments"]["peage_transitions"]
    jour = datetime.fromtimestamp(tci[0]).date()
    ep = lambda x: datetime.combine(jour, datetime.strptime(x.replace(",", "."), "%H:%M:%S.%f").time()).timestamp()  # noqa: E731
    zone = (tci >= ep(pj["debut"])) & (tci <= ep(pj["fin"]))      # fenêtre du péage et ses transitions
    F = fondus(P, n, lambda i, j: homog(i, j) is not None, zone)
    with open(ICI / f"sources_images_{NOM}.csv", "w", newline="", encoding="utf-8") as fh:   # sans position
        w_ = csv.writer(fh, delimiter=";")
        w_.writerow(["image", "palier", "photo", "palier_suivant", "photo_suivante", "alpha", "longueur_palier", "zone_peage", "arret"])
        for k in range(n):
            i, j, al = F[k]
            w_.writerow([k, i, P[i]["id"], "" if j is None else j, "" if j is None else P[j]["id"], f"{al:.5f}",
                         P[i]["b"] - P[i]["a"] + 1, int(zone[k]), int(arret[k])])
    for k in range(n):
        sv = plan[k * NSOUS:(k + 1) * NSOUS]
        c = sv[1]
        seq_c.append(c["collection"])
        stats["images_eric_recadrees"] += c["eric_s_2023"] == "1"
        stats["images_cadre_fixe"] += bool(c["photo_id"]) and cadre(c) is not None
        stats["images_360"] += c["est_360"] == "True"
        stats["images_tenues_arret"] += bool(arret[k])
        f = ICI / f"sous_vues_{NOM}" / f"{k:04d}.png"
        if not c["photo_id"]:                            # sans photo : fond neutre (texte ajouté au rendu)
            imgs.append(np.full((H, W, 3), FOND_VIDE, np.uint8))
            stats["images_sans_photo"] = stats.get("images_sans_photo", 0) + 1
            continue
        i, j, al = F[k]
        if j is not None and al > 1e-6:                  # fondu entre deux paliers
            cle = f"{VERSION_IMAGES}:{k}:{P[i]['id']}>{P[j]['id']}@{al:.5f}"
        else:
            cle = f"{VERSION_IMAGES}:{k}:{'/'.join(x['photo_id'] for x in sv)}"
        for q_ in (i, j):                                # recadrage 360° dans la clé : changé, l'image est recalculée
            if q_ in rec:
                cle += f"|{rec[q_]['x0']},{rec[q_]['y0']},{rec[q_]['largeur']}"
        if f.exists() and cle in nbs:
            imgs.append(np.asarray(Image.open(f).convert("RGB")))
            e = nbs[cle]
            if e[0] == "fondu":
                stats["images_fondu"] += 1
                stats["fondus_longs_alignes" if e[1] else "fondus_courts_non_alignes"] += 1
            else:
                stats[f"images_flou_{e[0]}"] += 1
                stats["alignements_rejetes"] += e[1]
            continue
        if j is not None and al > 1e-6:
            Hm = homog(i, j)
            im = np.clip(fondu(image_palier(i), image_palier(j), al, Hm), 0, 255).astype(np.uint8)
            stats["images_fondu"] += 1
            stats["fondus_longs_alignes" if Hm is not None else "fondus_courts_non_alignes"] += 1
            nbs[cle] = ("fondu", int(Hm is not None))
        elif c["est_360"] == "True" and i in rec:        # vue avant recadrée du palier seule (version 3)
            im = image_palier(i)
            stats["images_flou_1"] += 1
            nbs[cle] = (1, 0)
        elif c["est_360"] == "True":                     # vue avant de la sous-vue centrale seule (versions 2 et 4) : la
            im = np.clip(hl.vue(c, meta), 0, 255).astype(np.uint8)   # moyenne de 360° non alignées dédouble l'image
            stats["images_flou_1"] += 1
            nbs[cle] = (1, 0)
        else:                                            # flou de mouvement : photos des sous-vues alignées sur la centrale
            rej0 = stats["alignements_rejetes"]
            ref = base_plate(c["photo_id"], cadre(c))
            couches, nb = [(ref.astype(np.float32), np.ones((H, W, 1), np.float32), 1.0)], 1   # référence : valide partout
            kref = hp.points(ref)
            autres = {x["photo_id"]: x for x in (sv[0], sv[2])
                      if x["photo_id"] and x["est_360"] != "True" and x["photo_id"] != c["photo_id"]}
            for u, r in autres.items():
                o = base_plate(u, cadre(r))
                Hm, _ = hp.homographie(ref, o, kpa=kref)
                if Hm is None:
                    stats["alignements_rejetes"] += 1
                    continue
                couches.append((*deformer(o, Hm), 1.0))
                nb += 1
            stats[f"images_flou_{nb}"] += 1
            nbs[cle] = (nb, stats["alignements_rejetes"] - rej0)
            im = np.clip(melange(couches, couches[0][0]), 0, 255).astype(np.uint8)
        Image.fromarray(im).save(f)
        imgs.append(im)
        if k % 25 == 0:
            print(f"\r  images {k}/{n}", end="", flush=True)
    print()
    fnb.write_text(json.dumps(nbs), encoding="utf-8")
    # stabilisation (comme hyperlapse_plates) : similitudes cumulées, lissées sur 15 images, remise à zéro
    # aux changements de séquence et aux échecs d'alignement ; images identiques (arrêt) : mouvement nul
    T = np.zeros((n, 4))
    ok = np.zeros(n, bool)
    for k in range(1, n):
        if np.array_equal(imgs[k], imgs[k - 1]):
            s_ = np.zeros(4)
        else:
            s_ = hp.similitude(imgs[k - 1], imgs[k]) if seq_c[k] == seq_c[k - 1] else None
        if s_ is not None and abs(s_[0]) < 0.25 * W and abs(s_[1]) < 0.25 * H and abs(s_[2]) < 0.15 and abs(s_[3]) < 0.4:
            T[k] = T[k - 1] + s_
            ok[k] = True
    seg = np.cumsum(~np.r_[True, ok[1:]])
    corr = np.zeros_like(T)
    for sgi in np.unique(seg):
        idx = np.flatnonzero(seg == sgi)
        for j in range(4):
            sm = np.convolve(np.pad(T[idx, j], LISSAGE // 2, mode="edge"), np.ones(LISSAGE) / LISSAGE, mode="valid")
            corr[idx, j] = sm - T[idx, j]
    zoom = 1 / (1 - RECADRAGE)
    reduites = 0
    for k in range(n):
        dx, dy, da, ds = corr[k]
        dx = float(np.clip(dx, -RECADRAGE / 2 * W, RECADRAGE / 2 * W))
        dy = float(np.clip(dy, -RECADRAGE / 2 * H, RECADRAGE / 2 * H))
        da = float(np.clip(da, -math.radians(1.0), math.radians(1.0)))
        ds = float(np.clip(ds, -0.03, 0.03))
        # correction réduite (par pas de 10 %) jusqu'à ce que l'image couvre tout le cadre : aucun bord répété
        for fr in np.linspace(1, 0, 11):
            M = cv2.getRotationMatrix2D((W / 2, H / 2), math.degrees(da * fr), math.exp(ds * fr) * zoom)
            M[:, 2] += [dx * fr, dy * fr]
            if couvre(M):
                break
        reduites += fr < 1
        corr[k] = (dx * fr, dy * fr, da * fr, ds * fr)
        out = cv2.warpAffine(imgs[k], M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        Image.fromarray(out).save(ICI / f"brutes_{NOM}" / f"{k:04d}.png")
    photo = np.array([bool(plan[k * NSOUS + 1]["photo_id"]) for k in range(n)])
    tp = photo[1:] & photo[:-1]                           # transitions entre deux images avec photo
    stats.update(paliers=len(P), paliers_de_plus_d_une_image=int(sum(p["b"] > p["a"] for p in P)),
                 palier_le_plus_long=int(max(p["b"] - p["a"] + 1 for p in P)),
                 transitions_entre_photos=int(tp.sum()), transitions_stabilisees_entre_photos=int((ok[1:] & tp).sum()),
                 transitions_meme_photo=int(sum(plan[k * NSOUS + 1]["photo_id"] == plan[(k - 1) * NSOUS + 1]["photo_id"]
                                                for k in range(1, n) if photo[k])),
                 segments_stabilisation=int(seg.max()), corrections_reduites_bord=int(reduites),
                 correction_max_px=float(np.abs(corr[:, :2]).max()), correction_max_deg=float(np.degrees(np.abs(corr[:, 2]).max())),
                 recadrage=RECADRAGE,
                 corrections_bornees=f"dx {RECADRAGE / 2:.2%} W, dy {RECADRAGE / 2:.2%} H, 1°, 3 %, puis réduites si un bord est découvert")
    (ICI / f"stabilisation_{NOM}_{n}.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False))
    return stats


# ------------------------------------------------------------------ carton de fin
def nom_licence(c):
    return LIC.get(c, c)


def carton(fond, plan):
    """Image du carton de fin : fond = dernière image de route assombrie et floutée."""
    im = Image.fromarray(fond).filter(ImageFilter.GaussianBlur(12))
    im = Image.blend(im, Image.new("RGB", im.size, (10, 12, 16)), 0.78)
    dr = ImageDraw.Draw(im)
    fT, fS, fXS = ImageFont.truetype(hl.FONTB, 34), ImageFont.truetype(hl.FONT, 20), ImageFont.truetype(hl.FONT, 17)
    blanc, clair, gris = (255, 255, 255), (225, 228, 234), (175, 180, 190)
    dr.text((W / 2, 62), "Sources des images", font=fT, fill=blanc, anchor="mm")
    dr.text((W / 2, 108), "Photos de rue libres de Panoramax (panoramax.fr), retouchées : recadrage, stabilisation,", font=fS,
            fill=clair, anchor="mm")
    dr.text((W / 2, 136), "flou de mouvement par moyenne de photos voisines, fondus enchaînés, couleurs harmonisées.", font=fS, fill=clair, anchor="mm")
    par = Counter()
    ans, lics = {}, {}
    for r in (r for r in plan if r["photo_id"]):
        par[r["auteur"]] += 1
        ans.setdefault(r["auteur"], set()).add(r["date"][:4])
        lics.setdefault(r["auteur"], set()).add(nom_licence(r["licence"]))
    lignes = [f"{a} ({', '.join(sorted(ans[a]))}) : {', '.join(sorted(lics[a]))}" for a, _ in par.most_common()]
    y = 184
    dr.text((W / 2, y), "Auteurs des photos sur Panoramax, année de prise de vue et licence", font=fXS, fill=gris, anchor="mm")
    y += 34
    col = 2 if len(lignes) > 9 else 1
    nlig = math.ceil(len(lignes) / col)
    for i, t_ in enumerate(lignes):
        cx = W / 2 if col == 1 else (W / 4 + 40 if i < nlig else 3 * W / 4 - 40)
        dr.text((cx, y + (i % nlig) * 30), t_, font=fS, fill=blanc, anchor="mm")
    y += nlig * 30 + 24
    if any(r["licence"] == "etalab-2.0" for r in plan):
        dr.text((W / 2, y), "Photos 360° du Grand Lyon (Métropole de Lyon) : Licence Ouverte 2.0 (Etalab)", font=fS, fill=blanc, anchor="mm")
        y += 36
    dr.text((W / 2, y + 6), "Vidéo diffusée sous licence CC BY-SA 4.0", font=fS, fill=blanc, anchor="mm")
    dr.text((W / 2, H - 102), "Accéléré variable : facteur proportionnel à la vitesse puissance 1.5 (25 km/h au moins) ; arrêt avant départ en 1.5 s.",
            font=fXS, fill=gris, anchor="mm")
    dr.text((W / 2, H - 78), "Mesures : trajet du 4/12/2026, heure réelle du téléphone Huawei.", font=fXS, fill=gris, anchor="mm")
    dr.text((W / 2, H - 54), "Bruit : LAeq moyen des 4 micros de la cellule ; vibrations : a_v ISO 2631-1 ; vitesse : GPS ; moyennes sur 10 s.",
            font=fXS, fill=gris, anchor="mm")
    return np.asarray(im)


# ------------------------------------------------------------------ rendu
def fmt(x, d, unite=""):
    return "—" if not np.isfinite(x) else f"{x:.{d}f}" + (f" {unite}" if unite else "")


def carte_trajet(D, h0, h1):
    """Positions de la mini-carte, lues dans le trajet par seconde : secondes de [h0, h1] avec position ;
    pendant l'arrêt avant départ, position figée à la médiane des positions de l'arrêt (comme le plan)."""
    TR = D["TR"]
    m = (TR["t"] >= h0 - 1) & (TR["t"] <= h1 + 1) & np.isfinite(TR["lat"])
    lat, lon, t = TR["lat"][m].copy(), TR["lon"][m].copy(), TR["t"][m]
    ar = TR["arret"][m] == 1
    if ar.any():
        lat[ar], lon[ar] = np.median(lat[ar]), np.median(lon[ar])
    x, y = vr.xy(lat, lon, D["lat0"], D["lon0"])
    return t, x, y


def encodeur(sortie):
    """ffmpeg (libx264, CRF 18, preset slow) qui lit des images RVB 24 bits sur son entrée standard."""
    import imageio_ffmpeg
    return subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                             "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "slow", "-crf", "18",
                             "-pix_fmt", "yuv420p", "-an", "-movflags", "+faststart", str(sortie)], stdin=subprocess.PIPE)


def etape_rendu(n_images=None, nom=None, apercus=(0, 100, 200, 350, 500, 699), version=None, rappel=None, ecrire=True,
                encoder_vers=None):
    """Rendu (harmonisation des couleurs, incrustations, carton) et encodage. version : sorties d'une autre version à
    rendre (fichiers plan_<version>, loi_temps_<version>, brutes_<version>) ; rappel(k, image) reçoit chaque image avant
    encodage (contrôle) ; ecrire=False : ni MP4, ni journal, ni aperçus, ni fichier de qualité ; encoder_vers : avec
    ecrire=False, MP4 de vérification écrit à ce chemin (même encodage)."""
    D = donnees()
    ver = version or NOM
    pj = json.loads((ICI / f"plan_{ver}.json").read_text(encoding="utf-8"))
    plan = hl.lire_csv(ICI / f"plan_{ver}.csv")
    n_tot = int(pj["images_route"])
    n = n_images or n_tot
    complet = n >= n_tot
    LTc = hl.lire_csv(ICI / f"loi_temps_{ver}.csv")             # loi de temps par image (étape plan)
    tc = np.array([float(r["t_huawei_epoch_s"]) for r in LTc])
    kc = np.array([float(r["facteur"]) for r in LTc])
    TR = D["TR"]
    v10, l10, a10 = valeurs_10s(TR, tc).T
    amax = max(0.5, math.ceil(float(np.nanmax(a10)) * 1.1 * 2) / 2)
    t_fr = float(TR["t"][TR["freinage"] == 1][0])
    tm, xm_, ym_ = carte_trajet(D, D["h0"], D["h1"])
    xq, yq = np.interp(tc, tm, xm_), np.interp(tc, tm, ym_)
    x_fr, y_fr = float(np.interp(t_fr, tm, xm_)), float(np.interp(t_fr, tm, ym_))
    bru = [np.asarray(Image.open(ICI / f"brutes_{ver}" / f"{k:04d}.png").convert("RGB")) for k in range(n)]
    vide = np.array([not plan[k * NSOUS + 1]["photo_id"] for k in range(n)])
    sl = [hl.stats_lab(b) for b in bru]
    hL = np.stack([s_[0] for s_ in sl])
    mab = np.stack([s_[1] for s_ in sl])
    hL[vide], mab[vide] = 0, 0                            # images sans photo exclues de la référence
    R_ = int(3 * hl.SIGMA_REF)
    wk = np.exp(-0.5 * (np.arange(-R_, R_ + 1) / hl.SIGMA_REF) ** 2)
    lum_av, lum_ap = [], []
    fT, fB, fM = ImageFont.truetype(hl.FONTB, 30), ImageFont.truetype(hl.FONTB, 34), ImageFont.truetype(hl.FONTB, 24)
    fS, fXS = ImageFont.truetype(hl.FONT, 16), ImageFont.truetype(hl.FONT, 14)
    mp4 = pj.get("fichier_mp4", MP4)
    sortie = ICI / (nom or (mp4 if complet else mp4.replace(".mp4", f"_{n}images.mp4")))
    proc = encodeur(sortie) if ecrire else (encodeur(encoder_vers) if encoder_vers else None)

    def emettre(k_, arr):
        if rappel is not None:
            rappel(k_, arr)
        if proc is not None:
            proc.stdin.write(arr.tobytes())
    MX, MY, MW, MH = W - 20 - 250, 20, 250, 190
    ech = min((MW - 30) / np.ptp(xm_), (MH - 40) / np.ptp(ym_))
    cxm, cym = (xm_.min() + xm_.max()) / 2, (ym_.min() + ym_.max()) / 2
    carte = lambda X, Y: (MX + MW / 2 + (X - cxm) * ech, MY + MH / 2 + 8 - (Y - cym) * ech)  # noqa: E731
    trace_carte = [carte(a_, b_) for a_, b_ in zip(xm_, ym_)]
    ORANGE = (232, 160, 60)
    PX0, PX1 = 20, 400                                    # panneau des mesures
    journal = []
    derniere = None
    for k in range(n):
        a = bru[k]
        lo, hi = max(0, k - R_), min(n, k + R_ + 1)
        w_ = wk[lo - k + R_:hi - k + R_] * ~vide[lo:hi]
        if vide[k]:
            b = a
        else:
            b = hl.harmoniser(a, np.tensordot(w_, hL[lo:hi], axes=1), np.tensordot(w_, mab[lo:hi], axes=1) / w_.sum())
            lum_av.append(float(a.mean()))
            lum_ap.append(float(b.mean()))
            derniere = b
        im = Image.fromarray(b)
        dr = ImageDraw.Draw(im, "RGBA")
        if vide[k]:
            arret = D["t_arret"][0] <= tc[k] <= D["t_arret"][1]
            dr.text((W / 2 + 60, H / 2 + 20), "Arrêt" if arret else "Départ", font=fB, fill=(235, 238, 242), anchor="mm")
            dr.text((W / 2 + 60, H / 2 + 66), "pas de photo plate libre de ce tronçon sur Panoramax", font=fS,
                    fill=(190, 195, 205), anchor="mm")
        dr.rounded_rectangle((PX0, 20, PX1, 330), 14, fill=(12, 15, 20, 170))
        x0 = PX0 + 16
        x1 = PX1 - 16
        t_heure = vr.hms(tc[k])
        dr.text((x0, 28), t_heure, font=fT, fill=(255, 255, 255))
        dr.text((x0, 66), "heure réelle (téléphone Huawei)", font=fXS, fill=(175, 180, 190))
        t_f = f"× {facteur_affiche(kc[k])}"                # facteur instantané (loi de temps), arrondi
        dr.rounded_rectangle((x1 - 98, 34, x1, 66), 8, fill=(80, 160, 255, 230))
        dr.text((x1 - 49, 50), t_f, font=fM, fill=(255, 255, 255), anchor="mm")
        dr.text((x1 - 49, 72), "accéléré", font=fXS, fill=(175, 180, 190), anchor="ma")
        t_v = fmt(v10[k], 0, "km/h")
        dr.text((x0, 94), t_v, font=fB, fill=(255, 255, 255))
        dr.text((x1, 112), "vitesse GPS, 10 s", font=fXS, fill=(175, 180, 190), anchor="ra")
        dr.text((x0, 148), "Bruit dans la cellule, moyenne des 4 micros", font=fS, fill=(230, 232, 236))
        L = l10[k]
        t_l = fmt(L, 1, "dB(A)")
        dr.text((x0, 172), t_l, font=fM, fill=(255, 255, 255))
        dr.text((x1, 180), "LAeq sur 10 s", font=fXS, fill=(175, 180, 190), anchor="ra")
        x0b, x1b, yb = x0, x1, 214
        for xx in range(x0b, x1b):
            dr.line((xx, yb, xx, yb + 10), fill=hl.couleur_db(50 + 40 * (xx - x0b) / (x1b - x0b)) + (255,))
        if np.isfinite(L):
            xm = x0b + (min(max(L, 50), 90) - 50) / 40 * (x1b - x0b)
            dr.polygon([(xm, yb - 1), (xm - 7, yb - 10), (xm + 7, yb - 10)], fill=(255, 255, 255))
        for v_ in (50, 60, 70, 80, 90):
            dr.text((x0b + (v_ - 50) / 40 * (x1b - x0b), yb + 12), f"{v_} dB(A)" if v_ == 90 else str(v_), font=fXS,
                    fill=(175, 180, 190), anchor="ra" if v_ == 90 else "ma")
        A = a10[k]
        t_a = fmt(A, 2, "m/s²")
        dr.text((x0, 250), "Vibrations a_v", font=fS, fill=(230, 232, 236))
        dr.text((x0, 270), "ISO 2631-1, sur 10 s", font=fXS, fill=(175, 180, 190))
        dr.text((x1, 252), t_a, font=fM, fill=(255, 255, 255), anchor="ra")
        x0b, x1b, yb = x0, x1, 296
        dr.rectangle((x0b, yb, x1b, yb + 12), fill=(255, 255, 255, 45))
        if np.isfinite(A):
            dr.rectangle((x0b, yb, x0b + (x1b - x0b) * min(A, amax) / amax, yb + 12), fill=ORANGE + (255,))
        for v_ in np.arange(0, amax + 1e-9, 0.5):
            dr.text((x0b + (x1b - x0b) * v_ / amax, yb + 14), (f"{v_:g} m/s²" if v_ >= amax - 1e-9 else f"{v_:g}"), font=fXS,
                    fill=(175, 180, 190), anchor="ra" if v_ >= amax - 1e-9 else "ma")
        repere = abs(tc[k] - t_fr) <= 25.0
        if repere:                                      # repère discret du plus fort freinage, sous le panneau
            dr.rounded_rectangle((PX0, 338, PX0 + 196, 366), 8, fill=(12, 15, 20, 170))
            dr.ellipse((PX0 + 12, 347, PX0 + 22, 357), fill=ORANGE + (255,))
            dr.text((PX0 + 30, 352), "plus fort freinage", font=fS, fill=(240, 220, 190), anchor="lm")
        dr.rounded_rectangle((MX - 8, MY - 8, MX + MW + 8, MY + MH + 8), 12, fill=(12, 15, 20, 170))
        dr.line(trace_carte, fill=(150, 156, 166, 255), width=3)
        if k > 0:
            dr.line([carte(a_, b_) for a_, b_ in zip(xq[:k + 1], yq[:k + 1])], fill=(80, 160, 255, 255), width=4)
        fx, fy = carte(x_fr, y_fr)
        dr.ellipse((fx - 4, fy - 4, fx + 4, fy + 4), fill=ORANGE + (255,))
        pxp, pyp = carte(xq[k], yq[k])
        dr.ellipse((pxp - 6, pyp - 6, pxp + 6, pyp + 6), fill=(255, 255, 255), outline=(20, 20, 20), width=2)
        dr.text((MX + 2, MY - 2), "trajet du 4/12", font=fXS, fill=(230, 232, 236))
        e_km = 5000 * ech
        dr.line((MX + 4, MY + MH - 6, MX + 4 + e_km, MY + MH - 6), fill=(230, 232, 236), width=2)
        dr.text((MX + 8 + e_km, MY + MH - 15), "5 km", font=fXS, fill=(230, 232, 236))
        dr.ellipse((MX + MW - 104, MY + MH - 14, MX + MW - 96, MY + MH - 6), fill=ORANGE + (255,))
        dr.text((MX + MW - 90, MY + MH - 10), "freinage", font=fXS, fill=(230, 232, 236), anchor="lm")
        im_a = np.asarray(im)
        emettre(k, im_a)
        journal.append(dict(image=k, t_huawei_epoch_s=f"{tc[k]:.3f}", heure_affichee=t_heure, facteur=f"{kc[k]:.3f}",
                            facteur_affiche=t_f, vitesse_affichee=t_v, bruit_affiche=t_l,
                            vibrations_affichees=t_a, vitesse_kmh=f"{v10[k]:.4f}", LAeq_dBA=f"{L:.4f}", a_v_ms2=f"{A:.5f}",
                            repere_freinage=int(repere), sans_photo=int(vide[k]),
                            empreinte_sha256=__import__("hashlib").sha256(im_a.tobytes()).hexdigest()[:16]))
        if k in apercus and ecrire:
            im.save(ICI / f"apercu_{NOM}_{k:03d}.png")
    fin = carton(derniere, plan[:n_tot * NSOUS])
    if ecrire:
        Image.fromarray(fin).save(ICI / f"carton_fin_{NOM}.png")
    if complet:
        for j in range(N_CARTON):
            al = min(1.0, (j + 1) / 8)                       # fondu de 8 images vers le carton
            emettre(n + j, (al * fin + (1 - al) * derniere).astype(np.uint8))
    if not ecrire:
        if proc is not None:
            proc.stdin.close()
            proc.wait()
        return journal
    proc.stdin.close()
    proc.wait()
    with open(ICI / f"incrustations_{NOM}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(journal[0]), delimiter=";")
        w.writeheader()
        w.writerows(journal)
    dl_av, dl_ap = np.abs(np.diff(lum_av)), np.abs(np.diff(lum_ap))
    q = dict(images=n, images_carton=N_CARTON if complet else 0, duree_s=(n + (N_CARTON if complet else 0)) / FPS,
             facteur_moyen=pj["facteur_moyen"], loi_de_temps=pj["loi_de_temps"]["formule"],
             facteur_images=dict(min=float(kc.min()), max=float(kc.max())),
             facteurs_affiches=sorted({facteur_affiche(x) for x in kc}), debut=vr.hms(D["h0"], True), fin=vr.hms(D["h1"], True),
             freinage=vr.hms(t_fr, True), variation_luminosite_moyenne_avant=float(dl_av.mean()),
             variation_luminosite_moyenne_apres=float(dl_ap.mean()),
             variation_luminosite_p95_apres=float(np.percentile(dl_ap, 95)),
             variation_luminosite_max_avant=float(dl_av.max()), variation_luminosite_max_apres=float(dl_ap.max()),
             echelle_vibrations_max=amax, note="luminosité = moyenne des niveaux RVB (0-255) de l'image avant affichage")
    q["plan"] = mesures_plan(plan, n)
    st_f = ICI / f"stabilisation_{NOM}_{n}.json"
    if st_f.exists():
        q["stabilisation"] = json.loads(st_f.read_text(encoding="utf-8"))
    (ICI / f"qualite_{NOM}_{n}.json").write_text(json.dumps(q, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in q.items() if k != "plan"}, ensure_ascii=False))
    print(f"  {sortie} ({sortie.stat().st_size / 1e6:.1f} Mo)")
    return sortie


# ------------------------------------------------------------------ crédits
CREDITS = Path(__file__).resolve().parent / "credits_photos.csv"


def etape_credits():
    """photos_utilisees.csv (video_finale/, hors dépôt : une ligne par photo, positions comprises) et
    credits_photos.csv (outils/video/, versionné : une ligne par auteur, date et licence, SANS identifiant ni position)."""
    plan = [r for r in hl.lire_csv(ICI / hl.PLAN) if r["photo_id"]]
    info = {p["id"]: p for p in hl.lire_csv(ICI / "photos_route_30s.csv")}
    par = {}
    for r in plan:
        d = par.setdefault(r["photo_id"], dict(r=r, images=set(), sous_vues=0))
        d["images"].add(int(r["image"]))
        d["sous_vues"] += 1
    cols = ["photo_id", "auteur", "date", "licence", "licence_url", "instance", "instance_url", "sequence", "est_360", "azimut",
            "lat", "lon", "url_api", "premiere_image", "derniere_image", "sous_vues"]
    with open(ICI / "photos_utilisees.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(cols)
        for u, d in par.items():
            r, p = d["r"], info[u]
            w.writerow([u, r["auteur"], r["date"], r["licence"], p["licence_url"], r["instance"], p["instance_url"], r["collection"],
                        r["est_360"], r["azimut"], p["lat"], p["lon"],
                        f"https://api.panoramax.xyz/api/collections/{r['collection']}/items/{u}",
                        min(d["images"]), max(d["images"]), d["sous_vues"]])
    agr = {}
    for u, d in par.items():
        r, p = d["r"], info[u]
        k = (r["auteur"], r["date"], r["licence"], p["licence_url"], p["instance_url"])
        a = agr.setdefault(k, dict(photos=0, sous_vues=0, images=set()))
        a["photos"] += 1
        a["sous_vues"] += d["sous_vues"]
        a["images"] |= d["images"]
    with open(CREDITS, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=",")
        w.writerow(["auteur", "date_prise_de_vue", "licence", "licence_url", "source", "photos", "sous_vues", "images_video"])
        for k, a in sorted(agr.items(), key=lambda kv: -kv[1]["sous_vues"]):
            w.writerow([k[0], k[1], nom_licence(k[2]), k[3], f"Panoramax ({k[4]})", a["photos"], a["sous_vues"], len(a["images"])])
    sys.path.insert(0, str(chemins.DEPOUILLEMENT))
    import figures_these as ft
    lat = np.array([float(p["lat"]) for p in info.values()])
    lon = np.array([float(p["lon"]) for p in info.values()])
    pb = ft.controle_positions([CREDITS], lat, lon)
    if pb:
        raise SystemExit("credits_photos.csv contient des positions :\n  " + "\n  ".join(pb))
    print(f"  {len(par)} photos, {len(agr)} lignes de crédits ({CREDITS.name}, contrôle des positions : aucune)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--etapes", default="plan,images,brutes,rendu,credits")
    ap.add_argument("--n-images", type=int, default=None)
    a = ap.parse_args()
    et = a.etapes.split(",")
    if "plan" in et:
        etape_plan()
    if "images" in et:
        etape_images(a.n_images)
    if "brutes" in et:
        etape_brutes(a.n_images)
    if "rendu" in et:
        etape_rendu(a.n_images)
    if "credits" in et:
        etape_credits()


if __name__ == "__main__":
    main()
