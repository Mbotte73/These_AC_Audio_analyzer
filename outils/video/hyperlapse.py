# -*- coding: utf-8 -*-
"""Hyperlapse « vue de la route » du trajet du 4/12 (toute la plage commune GPS +
accéléromètre), 25 s à 25 i/s, sans son. Reprend le cache du test (video_test/)
sans le modifier ; tout est écrit dans video_finale/.

Étapes :
  plan     : 625 images, 3 sous-vues par image (flou de mouvement) ; choix des
             photos par programmation dynamique -> plan.csv, plan.json
  masques  : masque fixe par séquence 360° (coordonnées équirectangulaires), à
             partir d'images SD de la séquence -> masques/
  images   : tuiles de la vue avant, réduites à 16 px/degré -> images/
  brutes   : vues recadrées, inpainting, moyenne des 3 sous-vues -> brutes/
  rendu    : harmonisation des couleurs, affichage, encodage -> hyperlapse_4-12.mp4
Usage : python hyperlapse.py [--etapes plan,masques,images,brutes,rendu] [--n-images 125]
"""
import argparse
import csv
import json
import math
import subprocess
import sys
import time
from collections import Counter, OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import map_coordinates

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chemins  # noqa: E402
ICI = chemins.FINALE               # dossier de travail et caches (hors dépôt)
A412 = chemins.A412
TEST = chemins.TEST
RACINE = chemins.RACINE
sys.path.insert(0, str(chemins.DEPOUILLEMENT))
import video_route as vr  # noqa: E402  (fonctions du test, lues sans écrire dans video_test/)
import vibrations_gps as vg  # noqa: E402
import style_analyseur as st  # noqa: E402

N_IMAGES, FPS, W, H, NSOUS = 625, 25, 1280, 720, 3
HFOV, TANGAGE = 90.0, 3.0
PX_DEG = 16.0                          # résolution utile : 1280 px / 90° = 14,2 px/° (+ marge)
R360, R360_MAX, RPLATE, ANGLE_PLATE = 20.0, 40.0, 20.0, 20.0
PEN_SEQ, BONUS_GL, COUT_PLATE = 300.0, 25.0, 15.0
LISSAGE_CAP_M = 200.0
UA = vr.UA
FONT, FONTB = "C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/segoeuib.ttf"
assert vr.TANGAGE_360 == TANGAGE and vr.HFOV_360 == HFOV


def lire_csv(p):
    return vr.lire_csv(p)


PLAN = "plan.csv"            # plan utilisé par masques / images / vues (modifiable par hyperlapse_plates.py)


def photos_route():
    """Liste complète (couverture_complete.py) si elle existe, sinon celle du test."""
    f = ICI / "photos_route_complet.csv"
    return lire_csv(f if f.exists() else TEST / "photos_route.csv")


def tuiles_info():
    """id -> gabarit des tuiles, d'après les caches API du test et de video_finale."""
    info = vr.tuiles_info()
    for f in (ICI / "cache_api").glob("*.json"):
        for ft in json.loads(f.read_text(encoding="utf-8")).get("features", []):
            tpl = (ft.get("asset_templates") or {}).get("tiles", {}).get("href")
            tms = ((ft["properties"].get("tiles:tile_matrix_sets") or {}).get("geovisio") or {}).get("tileMatrix")
            if tpl and tms:
                m = tms[0]
                info[ft["id"]] = (tpl, int(m["matrixWidth"]), int(m["matrixHeight"]), int(m["tileWidth"]))
    return info


def est_gl2023(p):
    return p["auteur"] in ("grand lyon", "grand-lyon, Grand Lyon") and p["date"].startswith("2023")


# ------------------------------------------------------------------ trajectoire et mesures
def donnees():
    g = vg.lire_gps(vr.GPS, 180.0)
    T = lire_csv(TEST / "trace_couverture.csv")
    tx = np.array([float(t["t_xiaomi_s"]) for t in T])
    lat = np.array([float(t["lat"]) for t in T])
    lon = np.array([float(t["lon"]) for t in T])
    s = np.array([float(t["abscisse_m"]) for t in T])
    v = np.array([float(t["v_kmh"]) for t in T])
    th = g["t0_sys"] + tx + vr.D_HX                     # heure Huawei (s epoch) des points GPS
    lat0, lon0 = float(lat.mean()), float(lon.mean())
    x, y = vr.xy(lat, lon, lat0, lon0)
    vib = lire_csv(A412 / "vibrations/secondes_plage_commune.csv")
    frac = vr.centre_fenetres_frac()
    vh = np.array([vr.ts_jour(r["heure_tel_accel"]) + frac for r in vib])      # centres des fenêtres de 1 s
    av = np.array([float(r["a_v_1s"]) for r in vib])
    traj = lire_csv(A412 / "recalage/trajet_par_seconde.csv")
    lh = np.array([vr.ts_jour(r["heure_tel"]) for r in traj])                  # centres (heure Huawei)
    la = np.array([float(r["v0_LAeq_1s"]) for r in traj])
    return dict(th=th, lat=lat, lon=lon, x=x, y=y, s=s, v=v, lat0=lat0, lon0=lon0,
                vh=vh, av=av, lh=lh, la=la, h0=vh[0] - 0.5, h1=vh[-1] + 0.5)


def pos_abscisse(D, sq):
    """Position (x, y) à l'abscisse sq, interpolée le long de la trace."""
    s, i = np.unique(D["s"], return_index=True)
    return np.interp(sq, s, D["x"][i]), np.interp(sq, s, D["y"][i])


def cap_route(D, sq):
    """Direction de la route à l'abscisse sq : corde entre sq - 100 m et sq + 100 m (degrés, nord = 0)."""
    a = np.clip(sq - LISSAGE_CAP_M / 2, 0, D["s"][-1])
    b = np.clip(sq + LISSAGE_CAP_M / 2, 0, D["s"][-1])
    xa, ya = pos_abscisse(D, a)
    xb, yb = pos_abscisse(D, b)
    return np.degrees(np.arctan2(xb - xa, yb - ya)) % 360


def freinage(D):
    """Plus forte décélération sur la vitesse GPS lissée sur 3 s (points gardés, 1 Hz)."""
    v = np.convolve(D["v"] / 3.6, np.ones(3) / 3, mode="same")
    dv = np.gradient(v, D["th"])
    dv[:2] = dv[-2:] = 0
    i = int(np.argmin(dv))
    m = (D["th"] >= D["h0"]) & (D["th"] <= D["h1"])
    i = int(np.flatnonzero(m)[np.argmin(dv[m])])
    j0 = i
    while j0 > 0 and dv[j0 - 1] < -0.5:
        j0 -= 1
    j1 = i
    while j1 < len(dv) - 1 and dv[j1 + 1] < -0.5:
        j1 += 1
    return dict(heure_huawei=vr.hms(D["th"][i], True), t_h=float(D["th"][i]), decel_max_ms2=float(-dv[i]),
                debut=vr.hms(D["th"][j0], True), fin=vr.hms(D["th"][j1], True),
                v_avant_kmh=float(D["v"][j0]), v_apres_kmh=float(D["v"][j1]),
                methode="vitesse GPS (points gardés, 1 Hz) lissée sur 3 s, dérivée ; bornes où la décélération dépasse 0,5 m/s²")


# ------------------------------------------------------------------ plan (programmation dynamique)
def etape_plan():
    D = donnees()
    pas = (D["h1"] - D["h0"]) / N_IMAGES
    th_sous = D["h0"] + (np.arange(N_IMAGES)[:, None] + (np.arange(NSOUS)[None, :] + 0.5) / NSOUS) * pas
    th_sous = th_sous.ravel()
    sq = np.interp(th_sous, D["th"], D["s"])
    xq, yq = pos_abscisse(D, sq)
    capq = cap_route(D, sq)
    P = lire_csv(TEST / "photos_route.csv")
    px, py = vr.xy(np.array([float(p["lat"]) for p in P]), np.array([float(p["lon"]) for p in P]), D["lat0"], D["lon0"])
    ps = np.array([float(p["abscisse_m"]) for p in P])
    e360 = np.array([p["est_360"] == "True" for p in P])
    az = np.array([float(p["azimut"]) if p["azimut"] not in ("", "None") else np.nan for p in P])
    gl = np.array([est_gl2023(p) for p in P])
    col = np.array([p["collection"] for p in P])
    ucol, cidx = np.unique(col, return_inverse=True)

    cands, couts = [], []
    for i in range(len(th_sous)):
        d = np.hypot(px - xq[i], py - yq[i])
        c360 = np.flatnonzero(e360 & (d < R360_MAX))
        cout = d[c360] + 2 * np.maximum(d[c360] - R360, 0) - BONUS_GL * gl[c360]
        if not (e360 & (d < R360)).any():
            da = np.abs((np.nan_to_num(az, nan=1e9) - capq[i] + 180) % 360 - 180)
            cpl = np.flatnonzero(~e360 & (d < RPLATE) & (da <= ANGLE_PLATE))
            c360 = np.concatenate([c360, cpl])
            cout = np.concatenate([cout, d[cpl] + COUT_PLATE])
        if len(c360) == 0:                                   # secours : 360° la plus proche
            j = np.flatnonzero(e360)[np.argmin(d[e360])]
            c360, cout = np.array([j]), np.array([d[j] + 100.0])
        o = np.argsort(cout)[:60]
        cands.append(c360[o])
        couts.append(cout[o])

    # programmation dynamique : coût cumulé, pénalité de changement de séquence, abscisse monotone
    BIG = 1e7
    D_prev, back = couts[0].copy(), []
    for i in range(1, len(cands)):
        a, b = cands[i - 1], cands[i]
        trans = PEN_SEQ * (cidx[a][:, None] != cidx[b][None, :]) + BIG * (ps[b][None, :] < ps[a][:, None])
        tot = D_prev[:, None] + trans
        k = np.argmin(tot, 0)
        back.append(k)
        D_prev = tot[k, np.arange(len(b))] + couts[i]
    j = int(np.argmin(D_prev))
    choix = [None] * len(cands)
    choix[-1] = j
    for i in range(len(cands) - 1, 0, -1):
        j = int(back[i - 1][j])
        choix[i - 1] = j
    ids = [int(cands[i][choix[i]]) for i in range(len(cands))]

    lignes = []
    for i, j in enumerate(ids):
        p = P[j]
        d = float(math.hypot(px[j] - xq[i], py[j] - yq[i]))
        lignes.append(dict(sous_vue=i, image=i // NSOUS, heure_huawei=vr.hms(th_sous[i], True), t_h=f"{th_sous[i]:.3f}",
                           abscisse_m=f"{sq[i]:.1f}", cap_route_deg=f"{capq[i]:.2f}", photo_id=p["id"], collection=p["collection"],
                           auteur=p["auteur"], date=p["date"], licence=p["licence"], est_360=p["est_360"], azimut=p["azimut"],
                           fov=p["fov"], dist_m=f"{d:.1f}", abscisse_photo_m=p["abscisse_m"]))
    with open(ICI / "plan.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(lignes[0]), delimiter=";")
        w.writeheader()
        w.writerows(lignes)
    chg = sum(1 for a_, b_ in zip(lignes[:-1], lignes[1:]) if a_["collection"] != b_["collection"])
    dist = np.array([float(l_["dist_m"]) for l_ in lignes])
    cap_img = cap_route(D, np.interp(D["h0"] + (np.arange(N_IMAGES) + 0.5) * pas, D["th"], D["s"]))
    dcap = np.abs((np.diff(cap_img) + 180) % 360 - 180)
    mono = all(float(b_["abscisse_photo_m"]) >= float(a_["abscisse_photo_m"]) for a_, b_ in zip(lignes[:-1], lignes[1:]))
    res = dict(images=N_IMAGES, sous_vues=len(lignes), pas_reel_s=pas, facteur=pas * FPS,
               debut_huawei=vr.hms(D["h0"], True), fin_huawei=vr.hms(D["h1"], True),
               changements_sequence_sous_vues=chg,
               changements_sequence_images=sum(1 for k in range(1, N_IMAGES)
                                               if lignes[k * NSOUS + 1]["collection"] != lignes[(k - 1) * NSOUS + 1]["collection"]),
               part_360=float(np.mean([l_["est_360"] == "True" for l_ in lignes])),
               dist_photo_position_m=dict(mediane=float(np.median(dist)), p95=float(np.percentile(dist, 95)), max=float(dist.max())),
               variation_cap_max_deg_par_image=float(dcap.max()),
               avancee_monotone=mono, photos_distinctes=len(set(l_["photo_id"] for l_ in lignes)),
               sequences=dict(Counter(f"{l_['auteur']} {l_['date'][:7]} ({l_['collection'][:8]})" for l_ in lignes)),
               part_grand_lyon_2023=float(np.mean([est_gl2023(l_) for l_ in lignes])),
               freinage=freinage(D),
               parametres=dict(R360=R360, R360_MAX=R360_MAX, RPLATE=RPLATE, ANGLE_PLATE=ANGLE_PLATE, PEN_SEQ=PEN_SEQ,
                               BONUS_GL=BONUS_GL, COUT_PLATE=COUT_PLATE, LISSAGE_CAP_M=LISSAGE_CAP_M))
    (ICI / "plan.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "sequences"}, ensure_ascii=False, indent=1))
    print(json.dumps(res["sequences"], ensure_ascii=False, indent=1))


# ------------------------------------------------------------------ téléchargements
def telecharger(url, dest):
    for essai in range(4):
        try:
            import urllib.request
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                dest.write_bytes(r.read())
            time.sleep(0.1)
            return True
        except Exception as e:  # noqa: BLE001
            print("  erreur", url, e)
            time.sleep(5 * (essai + 1))
    return False


def taille_cache():
    return sum(f.stat().st_size for d in ("images", "masques/sd") for f in (ICI / d).rglob("*.jpg") if (ICI / d).exists())


# ------------------------------------------------------------------ masques par séquence
def etape_masques(n_ech=24):
    plan = lire_csv(ICI / PLAN)
    P = photos_route()
    cols = Counter(r["collection"] for r in plan if r["est_360"] == "True")
    (ICI / "masques/sd").mkdir(parents=True, exist_ok=True)
    resume = {}
    for c, n in cols.items():
        ph = sorted([p for p in P if p["collection"] == c and p["est_360"] == "True"], key=lambda p: float(p["abscisse_m"]))
        # échantillon réparti, photos espacées d'au moins 30 m
        ech, dern = [], -1e9
        for p in ph:
            if float(p["abscisse_m"]) - dern >= 30:
                ech.append(p)
                dern = float(p["abscisse_m"])
        if len(ech) > n_ech:
            ech = [ech[k] for k in np.linspace(0, len(ech) - 1, n_ech).round().astype(int)]
        imgs = []
        for p in ech:
            dest = ICI / "masques/sd" / f"{p['id']}.jpg"
            if not dest.exists():
                telecharger(p["sd"], dest)
            im = cv2.imread(str(dest))
            if im is not None:
                imgs.append(cv2.resize(im, (2048, 1024)))
        if len(imgs) < 8:
            resume[c] = dict(n_images=len(imgs), masque=False, raison="moins de 8 images SD")
            continue
        gris = np.stack([cv2.cvtColor(im, cv2.COLOR_BGR2GRAY) for im in imgs]).astype(np.float32)
        bords = []
        for gimg in gris:
            gx_ = cv2.Sobel(gimg, cv2.CV_32F, 1, 0, ksize=3)
            gy_ = cv2.Sobel(gimg, cv2.CV_32F, 0, 1, ksize=3)
            bords.append(np.hypot(gx_, gy_) > 40)
        persist = np.mean(bords, 0)
        coul = np.stack([im.astype(np.float32) for im in imgs])
        et = np.sqrt(np.mean(np.var(coul, 0), -1))                       # écart-type de couleur entre photos
        med = np.median(gris, 0)
        # élément fixe du véhicule : contour présent sur presque toutes les photos ET couleur constante
        statique = (persist > 0.6) & (et < 22)
        # zone des câbles oscillants : lignes sombres quasi verticales, fréquentes au même endroit
        # (fréquence, sur les photos de la séquence, d'une ligne sombre fine à +/- 7 px près)
        lignes = np.mean([cv2.dilate(((cv2.morphologyEx(g_.astype(np.uint8), cv2.MORPH_BLACKHAT,
                                                         cv2.getStructuringElement(cv2.MORPH_RECT, (25, 1))) > 40) * 255).astype(np.uint8),
                                     np.ones((1, 15), np.uint8)) > 0 for g_ in gris], 0)
        z = ((lignes > 0.6) * 255).astype(np.uint8)
        z = cv2.morphologyEx(z, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 31)))
        z = cv2.morphologyEx(z, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 81)))   # structures verticales seules
        n_, lab, stats, _ = cv2.connectedComponentsWithStats(z)
        for k in range(1, n_):          # garde les composantes allongées verticalement (h >= 150 px, h >= 4 l)
            if stats[k, cv2.CC_STAT_HEIGHT] < 150 or stats[k, cv2.CC_STAT_HEIGHT] < 4 * stats[k, cv2.CC_STAT_WIDTH]:
                z[lab == k] = 0
        z = cv2.dilate(z, cv2.getStructuringElement(cv2.MORPH_RECT, (61, 21)))   # +/- 30 px (environ 5°) : balancement du câble
        cv2.imwrite(str(ICI / "masques" / f"{c}_zone_cable.png"), z)
        m = statique.astype(np.uint8) * 255
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
        # seulement les éléments fins (câbles, mâts, barres) : ouverture large -> parties épaisses retirées
        epais = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (41, 41)))
        m[epais > 0] = 0
        n_, lab, stats, _ = cv2.connectedComponentsWithStats(m)
        for k in range(1, n_):
            top_, h_ = stats[k, cv2.CC_STAT_TOP], stats[k, cv2.CC_STAT_HEIGHT]
            if stats[k, cv2.CC_STAT_AREA] < 150 or (top_ >= 440 and top_ + h_ <= 590):
                m[lab == k] = 0                                           # îlots isolés, fragments sur l'horizon (±15°)
        m = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
        m[(med < 12) & (et < 6)] = 0                                      # fond noir du nadir : hors vue, non effacé
        cv2.imwrite(str(ICI / "masques" / f"{c}.png"), m)
        apercu = np.median(np.stack(imgs), 0).astype(np.uint8)
        rouge = apercu.copy()
        rouge[m > 0] = (0.4 * rouge[m > 0] + 0.6 * np.array([0, 0, 255])).astype(np.uint8)
        rouge[(z > 0) & (m == 0)] = (0.5 * rouge[(z > 0) & (m == 0)] + 0.5 * np.array([255, 200, 0])).astype(np.uint8)
        cv2.imwrite(str(ICI / "masques" / f"{c}_apercu.jpg"), cv2.resize(np.vstack([apercu, rouge]), (1024, 1024)))
        resume[c] = dict(n_images=len(imgs), masque=True, part_masquee=float((m > 0).mean()),
                         part_zone_cable=float((z > 0).mean()), sous_vues=n,
                         auteur=ech[0]["auteur"], date=ech[0]["date"])
    (ICI / "masques/masques.json").write_text(json.dumps(resume, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(resume, ensure_ascii=False, indent=1))


# ------------------------------------------------------------------ tuiles de la vue avant
def besoins(plan):
    """Pour chaque photo : caps des sous-vues qui l'utilisent."""
    b = OrderedDict()
    for r in plan:
        b.setdefault(r["photo_id"], []).append(float(r["cap_route_deg"]))
    return b


def etape_images(n_images=None):
    plan = [r for r in lire_csv(ICI / PLAN) if r["est_360"] == "True" or PLAN == "plan.csv"]
    if n_images:
        plan = [r for r in plan if int(r["image"]) < n_images]
    P = {p["id"]: p for p in photos_route()}
    tinfo = tuiles_info()
    (ICI / "images").mkdir(exist_ok=True)
    meta = json.loads((ICI / "images/meta.json").read_text(encoding="utf-8")) if (ICI / "images/meta.json").exists() else {}
    taches = []
    for u, caps in besoins(plan).items():
        p = P[u]
        if p["est_360"] == "True" and u in tinfo:
            tpl, ncol, nrow, tw = tinfo[u]
            fac = min(1.0, PX_DEG / (ncol * tw / 360))
            meta[u] = dict(ncol=ncol, nrow=nrow, tw=tw, tw_red=int(round(tw * fac)), facteur=fac)
            cols = sorted(set(c for cp in caps for c in vr.colonnes_utiles(float(p["azimut"]), cp, ncol, 3.0)[0]))
            for c in cols:
                for r in vr.lignes_utiles(nrow):
                    dest = ICI / "images" / u / f"{c}_{r}.jpg"
                    if not dest.exists():
                        taches.append((tpl.replace("{TileCol}", str(c)).replace("{TileRow}", str(r)), dest, fac,
                                       TEST / "images" / u / f"{c}_{r}.jpg"))
        else:
            dest = ICI / "images" / f"{u}_sd.jpg"
            meta[u] = dict(plate=True)
            if not dest.exists():
                taches.append((p["sd"], dest, 1.0, None))
    (ICI / "images/meta.json").write_text(json.dumps(meta), encoding="utf-8")
    print(f"  {len(taches)} fichiers à obtenir")

    def une(t):
        url, dest, fac, test = t
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".tmp")
        if test is not None and test.exists():          # tuile déjà en cache dans video_test/ (lue, non modifiée)
            src = test
            net = False
        else:
            if not telecharger(url, tmp):
                return 0
            src, net = tmp, True
        im = Image.open(src).convert("RGB")
        if fac < 1:
            im = im.resize((max(1, round(im.width * fac)), max(1, round(im.height * fac))), Image.LANCZOS)
        im.save(dest, quality=92)
        if tmp.exists():
            tmp.unlink()
        return int(net)

    n_net = 0
    with ThreadPoolExecutor(4) as ex:
        for k, r_ in enumerate(ex.map(une, taches)):
            n_net += r_
            if k % 200 == 0:
                print(f"\r  {k}/{len(taches)} (réseau {n_net}), cache {taille_cache() / 1e9:.2f} Go", end="", flush=True)
    print(f"\n  cache images : {taille_cache() / 1e9:.2f} Go")


# ------------------------------------------------------------------ vues
_MASQUES, _BANDES = {}, OrderedDict()


def masque(col):
    if col not in _MASQUES:
        f = ICI / "masques" / f"{col}.png"
        _MASQUES[col] = cv2.imread(str(f), cv2.IMREAD_GRAYSCALE) if f.exists() else None
    return _MASQUES[col]


_ZONES = {}


def zone_cable(col):
    if col not in _ZONES:
        f = ICI / "masques" / f"{col}_zone_cable.png"
        z = cv2.imread(str(f), cv2.IMREAD_GRAYSCALE) if f.exists() else None
        _ZONES[col] = z if z is not None and z.any() else None
    return _ZONES[col]


def bande(u, col, cols, rows, m, inpaint=True):
    """Bande équirectangulaire (colonnes cols, lignes rows) ; masque de séquence effacé par inpainting Telea."""
    cle = (u, tuple(cols), inpaint)
    if cle in _BANDES:
        _BANDES.move_to_end(cle)
        return _BANDES[cle]
    tw = m["tw_red"]
    b = np.zeros((len(rows) * tw, len(cols) * tw, 3), np.uint8)
    for i, c in enumerate(cols):
        for j, r in enumerate(rows):
            t = np.asarray(Image.open(ICI / "images" / u / f"{c}_{r}.jpg").convert("RGB"))
            b[j * tw:j * tw + t.shape[0], i * tw:i * tw + t.shape[1]] = t[:tw, :tw]
    mk = masque(col)
    if inpaint and mk is not None:
        ws, hs = m["ncol"] * tw, m["nrow"] * tw
        uu = ((np.array(cols)[:, None] * tw + np.arange(tw)[None, :]).ravel() + 0.5) / ws
        vv = ((np.array(rows)[:, None] * tw + np.arange(tw)[None, :]).ravel() + 0.5) / hs
        iy = np.clip((vv * mk.shape[0]).astype(int), 0, mk.shape[0] - 1)
        ix = np.clip((uu * mk.shape[1]).astype(int), 0, mk.shape[1] - 1)
        mm = mk[iy][:, ix] > 0
        zc = zone_cable(col)
        if zc is not None:
            zz = zc[iy][:, ix] > 0
            if zz.any():   # câble détecté sur cette photo, dans la zone fixe de la séquence
                gr = cv2.cvtColor(b, cv2.COLOR_RGB2GRAY)
                bh = cv2.morphologyEx(gr, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (41, 1)))
                cab = (bh > 22) & zz
                cab = cv2.dilate(cab.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))) > 0
                mm |= cab
        if mm.any():
            b = cv2.inpaint(b, mm.astype(np.uint8) * 255, 5, cv2.INPAINT_TELEA)
    _BANDES[cle] = b
    if len(_BANDES) > 12:
        _BANDES.popitem(last=False)
    return b


def vue(r, meta, inpaint=True):
    u = r["photo_id"]
    m = meta[u]
    cap = float(r["cap_route_deg"])
    if m.get("plate"):
        img = Image.open(ICI / "images" / f"{u}_sd.jpg").convert("RGB")
        fov = float(r["fov"]) if r["fov"] not in ("", "None") else 70.0
        s = max(W / img.width, H / img.height)
        img = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
        dx = ((cap - float(r["azimut"]) + 180) % 360 - 180) * img.width / fov
        x0 = int(np.clip((img.width - W) / 2 + dx, 0, img.width - W))
        y0 = (img.height - H) // 2
        return np.asarray(img.crop((x0, y0, x0 + W, y0 + H)), dtype=np.float32)
    az = float(r["azimut"])
    cols_u = sorted(set(json.loads(r["_cols"])))
    rows = vr.lignes_utiles(m["nrow"])
    b = bande(u, r["collection"], cols_u, rows, m, inpaint)
    tw, ws, hs = m["tw_red"], m["ncol"] * m["tw_red"], m["nrow"] * m["tw_red"]
    f = (W / 2) / math.tan(math.radians(HFOV) / 2)
    uu, vv = np.meshgrid(np.arange(W) - W / 2 + 0.5, np.arange(H) - H / 2 + 0.5)
    p_ = math.radians(TANGAGE)
    yv, zv = -vv * math.cos(p_) + f * math.sin(p_), vv * math.sin(p_) + f * math.cos(p_)
    lon = np.arctan2(uu, zv) + math.radians((cap - az + 180) % 360 - 180)
    lat = np.arctan2(yv, np.hypot(uu, zv))
    gx_ = ((0.5 + lon / (2 * math.pi)) * ws - 0.5) % ws                          # colonne équirect. globale
    # position dans la bande : colonnes de tuiles listées dans cols_u (contiguës modulo ncol)
    tcol = np.floor(gx_ / tw).astype(int)
    pos = {c: i for i, c in enumerate(cols_u)}
    idx = np.vectorize(lambda c: pos.get(c, -1))(tcol)
    sx = np.where(idx >= 0, idx * tw + (gx_ - tcol * tw), 0)
    sy = (0.5 - lat / math.pi) * hs - 0.5 - rows[0] * tw
    out = np.stack([map_coordinates(b[:, :, k].astype(np.float32), [sy, sx], order=1, mode="nearest") for k in range(3)], -1)
    return out


def plan_avec_colonnes():
    plan = lire_csv(ICI / PLAN)
    meta = json.loads((ICI / "images/meta.json").read_text(encoding="utf-8"))
    caps = besoins(plan)
    for r in plan:
        m = meta.get(r["photo_id"])
        if m and not m.get("plate"):
            r["_cols"] = json.dumps(sorted(set(c for cp in caps[r["photo_id"]]
                                               for c in vr.colonnes_utiles(float(r["azimut"]), cp, m["ncol"], 3.0)[0])))
    return plan, meta


# ------------------------------------------------------------------ images brutes (vues moyennées)
POIDS_FLOU = {"egal": (1 / 3, 1 / 3, 1 / 3), "pondere": (0.25, 0.5, 0.25)}


def etape_brutes(n_images=None, flou="egal"):
    """Sous-vues en cache (sous_vues/, JPEG q95), puis moyenne des 3 sous-vues de chaque image (brutes_<flou>/)."""
    plan, meta = plan_avec_colonnes()
    (ICI / "sous_vues").mkdir(exist_ok=True)
    (ICI / f"brutes_{flou}").mkdir(exist_ok=True)
    n = n_images or N_IMAGES
    t0 = time.time()
    for k in range(n):
        dest = ICI / f"brutes_{flou}" / f"{k:04d}.png"
        if dest.exists():
            continue
        vs = []
        for i in range(k * NSOUS, (k + 1) * NSOUS):
            f = ICI / "sous_vues" / f"{i:05d}.jpg"
            if not f.exists():
                Image.fromarray(np.clip(vue(plan[i], meta), 0, 255).astype(np.uint8)).save(f, quality=95)
            vs.append(np.asarray(Image.open(f), dtype=np.float32))
        moy = np.tensordot(np.array(POIDS_FLOU[flou]), np.stack(vs), axes=1)
        Image.fromarray(np.clip(moy, 0, 255).astype(np.uint8)).save(dest)
        if k % 25 == 0:
            print(f"\r  image {k}/{n} ({time.time() - t0:.0f} s)", end="", flush=True)
    print()


def avant_apres(n=3):
    """Avant / après inpainting sur 3 photos 360° de séquences masquées différentes."""
    plan, meta = plan_avec_colonnes()
    vus, sortie = set(), []
    for r in plan:
        if r["est_360"] == "True" and masque(r["collection"]) is not None and r["collection"] not in vus and r["photo_id"] in meta \
                and (ICI / "images" / r["photo_id"]).exists():
            try:
                a = vue(r, meta, inpaint=False)
                b = vue(r, meta, inpaint=True)
            except FileNotFoundError:
                continue
            vus.add(r["collection"])
            sortie.append((r, a, b))
        if len(sortie) == n:
            break
    fnt = ImageFont.truetype(FONT, 22)
    for i, (r, a, b) in enumerate(sortie):
        im = Image.new("RGB", (W, 2 * H + 40), (255, 255, 255))
        im.paste(Image.fromarray(a.astype(np.uint8)), (0, 40))
        im.paste(Image.fromarray(b.astype(np.uint8)), (0, H + 40))
        ImageDraw.Draw(im).text((10, 6), f"{r['auteur']} {r['date']} - photo {r['photo_id'][:8]} - en haut : avant ; en bas : après inpainting",
                                font=fnt, fill=(0, 0, 0))
        im.resize((W // 2, (2 * H + 40) // 2)).save(ICI / f"masque_avant_apres_{i + 1}.jpg", quality=90)
    print(f"  {len(sortie)} comparaisons écrites")


# ------------------------------------------------------------------ rendu
SIGMA_REF, MELANGE_L = 25.0, 0.7          # référence glissante : gaussienne de 1 s ; part de la luminance appariée


def stats_lab(a):
    lab = cv2.cvtColor(a, cv2.COLOR_RGB2LAB)
    return np.bincount(lab[:, :, 0].ravel(), minlength=256).astype(np.float64), lab[:, :, 1:].reshape(-1, 2).mean(0)


def harmoniser(a, href_L, ref_ab):
    """Luminance : correspondance d'histogramme (L de Lab) vers la référence glissante, mélangée à MELANGE_L ;
    balance des blancs : moyennes a/b décalées vers celles de la référence."""
    lab = cv2.cvtColor(a, cv2.COLOR_RGB2LAB).astype(np.float32)
    h = np.bincount(lab[:, :, 0].astype(np.uint8).ravel(), minlength=256).astype(np.float64)
    lut = np.interp(np.cumsum(h) / h.sum(), np.cumsum(href_L) / href_L.sum(), np.arange(256))
    L = lab[:, :, 0]
    lab[:, :, 0] = MELANGE_L * lut[L.astype(np.uint8)] + (1 - MELANGE_L) * L
    moy = lab[:, :, 1:].reshape(-1, 2).mean(0)
    lab[:, :, 1:] += (ref_ab - moy)[None, None, :]
    return cv2.cvtColor(np.clip(lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB)


def moy_glissante(t, val, tq, fen=10.0, energie=False, quad=False):
    out = np.full(len(tq), np.nan)
    for i, x in enumerate(tq):
        m = np.abs(t - x) <= fen / 2
        v = val[m]
        v = v[~np.isnan(v)]
        if len(v) < 0.5 * fen:
            continue
        out[i] = 10 * np.log10(np.mean(10 ** (v / 10))) if energie else (np.sqrt(np.mean(v ** 2)) if quad else np.mean(v))
    return out


def couleur_db(L):
    r, g, b, _ = st.CMAP_DB(min(max((L - 50) / 40, 0), 1))
    return int(r * 255), int(g * 255), int(b * 255)


def etape_rendu(n_images=None, nom="hyperlapse_4-12.mp4", flou="egal"):
    import imageio_ffmpeg
    D = donnees()
    pj = json.loads((ICI / PLAN.replace(".csv", ".json")).read_text(encoding="utf-8"))
    plan = lire_csv(ICI / PLAN)
    n = n_images or N_IMAGES
    pas = pj["pas_reel_s"]
    tc = D["h0"] + (np.arange(N_IMAGES) + 0.5) * pas
    v10 = moy_glissante(D["th"], D["v"], tc)
    l10 = moy_glissante(D["lh"], D["la"], tc, energie=True)
    a10 = moy_glissante(D["vh"], D["av"], tc, quad=True)
    # frise : toute la plage, une valeur toutes les 2 s
    tf = np.arange(D["h0"], D["h1"], 2.0)
    lf = moy_glissante(D["lh"], D["la"], tf, energie=True)
    af = moy_glissante(D["vh"], D["av"], tf, quad=True)
    fr = pj["freinage"]
    # carte
    sq = np.interp(tc, D["th"], D["s"])
    xq, yq = pos_abscisse(D, sq)

    # harmonisation : référence = moyenne glissante (gaussienne, sigma 25 images = 1 s) des statistiques brutes
    bru = [np.asarray(Image.open(ICI / f"brutes_{flou}" / f"{k:04d}.png").convert("RGB")) for k in range(n)]
    sl = [stats_lab(b) for b in bru]
    hL = np.stack([s_[0] for s_ in sl])
    mab = np.stack([s_[1] for s_ in sl])
    R_ = int(3 * SIGMA_REF)
    wk = np.exp(-0.5 * (np.arange(-R_, R_ + 1) / SIGMA_REF) ** 2)
    lum_av, lum_ap = [], []
    fT = ImageFont.truetype(FONTB, 30)
    fB = ImageFont.truetype(FONTB, 34)
    fM = ImageFont.truetype(FONTB, 24)
    fS = ImageFont.truetype(FONT, 16)
    fXS = ImageFont.truetype(FONT, 14)
    facteur = round(pj["facteur"])
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    sortie = ICI / nom
    proc = subprocess.Popen([ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                             "-i", "-", "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p", "-an",
                             "-movflags", "+faststart", str(sortie)], stdin=subprocess.PIPE)
    # géométrie de l'affichage
    FX0, FX1, FY0, FY1 = 20, W - 20, 560, 680               # frise
    MX, MY, MW, MH = W - 20 - 250, 20, 250, 190              # mini-carte
    gx_all, gy_all = D["x"], D["y"]
    ech = min((MW - 30) / np.ptp(gx_all), (MH - 40) / np.ptp(gy_all))
    cxm, cym = (gx_all.min() + gx_all.max()) / 2, (gy_all.min() + gy_all.max()) / 2
    carte = lambda X, Y: (MX + MW / 2 + (X - cxm) * ech, MY + MH / 2 + 8 - (Y - cym) * ech)  # noqa: E731
    tx_ = lambda t: FX0 + 70 + (t - D["h0"]) / (D["h1"] - D["h0"]) * (FX1 - FX0 - 80)       # noqa: E731
    amax = float(np.nanmax(af)) * 1.1
    yL = lambda L: FY0 + 52 - (np.clip(L, 50, 90) - 50) / 40 * 44                          # noqa: E731
    yA = lambda a: FY1 - 6 - np.clip(a, 0, amax) / amax * 44                              # noqa: E731
    for k in range(n):
        a = bru[k]
        lo, hi = max(0, k - R_), min(n, k + R_ + 1)
        w_ = wk[lo - k + R_:hi - k + R_]
        b = harmoniser(a, np.tensordot(w_, hL[lo:hi], axes=1), np.tensordot(w_, mab[lo:hi], axes=1) / w_.sum())
        lum_av.append(float(a.mean()))
        lum_ap.append(float(b.mean()))
        im = Image.fromarray(b)
        dr = ImageDraw.Draw(im, "RGBA")
        # en-tête
        dr.rounded_rectangle((20, 20, 330, 300), 14, fill=(12, 15, 20, 170))
        dr.text((36, 28), vr.hms(tc[k]), font=fT, fill=(255, 255, 255))
        dr.text((36, 66), "heure réelle (Huawei)", font=fXS, fill=(175, 180, 190))
        bx = 200
        dr.rounded_rectangle((bx, 34, bx + 98, 66), 8, fill=(80, 160, 255, 230))
        dr.text((bx + 49, 50), f"× {facteur}", font=fM, fill=(255, 255, 255), anchor="mm")
        # vitesse
        dr.text((36, 96), f"{v10[k]:.0f} km/h" if not np.isnan(v10[k]) else "—", font=fB, fill=(255, 255, 255))
        dr.text((200, 112), "vitesse, 10 s", font=fXS, fill=(175, 180, 190))
        # LAeq
        L = l10[k]
        dr.text((36, 146), f"{L:.1f} dB(A)".replace(".", ",") if not np.isnan(L) else "— dB(A)", font=fM, fill=(255, 255, 255))
        dr.text((200, 154), "LAeq, 10 s", font=fXS, fill=(175, 180, 190))
        x0b, x1b, yb = 36, 314, 184
        for xx in range(x0b, x1b):
            dr.line((xx, yb, xx, yb + 10), fill=couleur_db(50 + 40 * (xx - x0b) / (x1b - x0b)) + (255,))
        if not np.isnan(L):
            xm = x0b + (min(max(L, 50), 90) - 50) / 40 * (x1b - x0b)
            dr.polygon([(xm, yb - 1), (xm - 7, yb - 10), (xm + 7, yb - 10)], fill=(255, 255, 255))
        for v_, lab in ((50, "50"), (70, "70"), (90, "90")):
            dr.text((x0b + (v_ - 50) / 40 * (x1b - x0b), yb + 12), lab, font=fXS, fill=(175, 180, 190), anchor="ma")
        # vibrations
        A = a10[k]
        dr.text((36, 218), "Vibrations (m/s²)", font=fS, fill=(230, 232, 236))
        dr.text((314, 218), f"{A:.2f}".replace(".", ",") if not np.isnan(A) else "—", font=fM, fill=(255, 255, 255), anchor="ra")
        x0b, x1b, yb = 36, 314, 254
        dr.rectangle((x0b, yb, x1b, yb + 12), fill=(255, 255, 255, 45))
        if not np.isnan(A):
            dr.rectangle((x0b, yb, x0b + (x1b - x0b) * min(A, amax) / amax, yb + 12), fill=(232, 160, 60, 255))
        for v_ in np.arange(0, amax, 0.5):
            xt = x0b + (x1b - x0b) * v_ / amax
            dr.text((xt, yb + 14), f"{v_:g}".replace(".", ","), font=fXS, fill=(175, 180, 190), anchor="ma")
        # mini-carte
        dr.rounded_rectangle((MX - 8, MY - 8, MX + MW + 8, MY + MH + 8), 12, fill=(12, 15, 20, 170))
        dr.line([carte(a_, b_) for a_, b_ in zip(gx_all, gy_all)], fill=(150, 156, 166, 255), width=3)
        dr.line([carte(a_, b_) for a_, b_ in zip(xq[:k + 1], yq[:k + 1])], fill=(80, 160, 255, 255), width=4) if k > 0 else None
        pxp, pyp = carte(xq[k], yq[k])
        dr.ellipse((pxp - 6, pyp - 6, pxp + 6, pyp + 6), fill=(255, 255, 255), outline=(20, 20, 20), width=2)
        dr.text((MX + 2, MY - 2), "trajet du 4/12", font=fXS, fill=(230, 232, 236))
        e_km = 5000 * ech
        dr.line((MX + 4, MY + MH - 6, MX + 4 + e_km, MY + MH - 6), fill=(230, 232, 236), width=2)
        dr.text((MX + 8 + e_km, MY + MH - 15), "5 km", font=fXS, fill=(230, 232, 236))
        # frise
        dr.rounded_rectangle((FX0, FY0 - 8, FX1, FY1 + 6), 12, fill=(12, 15, 20, 170))
        dr.text((FX0 + 10, FY0 + 14), "LAeq", font=fXS, fill=(230, 232, 236))
        dr.text((FX0 + 10, FY1 - 36), "Vibr.", font=fXS, fill=(230, 232, 236))
        segL = [(tx_(t_), yL(l_)) for t_, l_ in zip(tf, lf)]
        cour = []
        for p_, l_ in zip(segL, lf):
            if np.isnan(l_):
                if len(cour) > 1:
                    dr.line(cour, fill=(120, 200, 255, 255), width=2)
                cour = []
            else:
                cour.append(p_)
        if len(cour) > 1:
            dr.line(cour, fill=(120, 200, 255, 255), width=2)
        dr.line([(tx_(t_), yA(a_)) for t_, a_ in zip(tf, np.nan_to_num(af))], fill=(232, 160, 60, 255), width=2)
        xf = tx_(fr["t_h"])
        dr.line((xf, FY0 - 2, xf, FY1), fill=(255, 90, 90, 220), width=1)
        dr.polygon([(xf, FY0 + 2), (xf - 6, FY0 - 6), (xf + 6, FY0 - 6)], fill=(255, 90, 90, 255))
        dr.text((xf + 8, FY0 - 6), f"freinage {fr['decel_max_ms2']:.1f} m/s²".replace(".", ","), font=fXS, fill=(255, 150, 150))
        xc = tx_(tc[k])
        dr.line((xc, FY0 - 4, xc, FY1 + 2), fill=(255, 255, 255, 255), width=2)
        # sources
        sv = plan[k * NSOUS:(k + 1) * NSOUS]
        aut = ", ".join(dict.fromkeys(r["auteur"] for r in sv))
        lic = ", ".join(dict.fromkeys(r["licence"] for r in sv))
        dr.rectangle((0, H - 30, W, H), fill=(0, 0, 0, 190))
        dr.text((14, H - 24), f"Photos Panoramax, {aut}, {lic}, photos retouchées", font=fS, fill=(240, 240, 240))
        proc.stdin.write(im.tobytes())
        if k in (0, 60, 120, 300, 500):
            im.save(ICI / f"apercu_{k:03d}_{flou}.png")
    proc.stdin.close()
    proc.wait()
    dl_av = np.abs(np.diff(lum_av))
    dl_ap = np.abs(np.diff(lum_ap))
    q = dict(images=n, variation_luminosite_moyenne_avant=float(dl_av.mean()), variation_luminosite_moyenne_apres=float(dl_ap.mean()),
             variation_luminosite_max_avant=float(dl_av.max()), variation_luminosite_max_apres=float(dl_ap.max()),
             note="luminosité = moyenne des niveaux RVB (0-255) de l'image avant affichage")
    (ICI / f"qualite_couleurs_{n}_{flou}.json").write_text(json.dumps(q, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(q, ensure_ascii=False))
    print(f"  {sortie} ({sortie.stat().st_size / 1e6:.1f} Mo)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--etapes", default="plan,masques,images,brutes,rendu")
    ap.add_argument("--n-images", type=int, default=None)
    ap.add_argument("--nom", default=None)
    ap.add_argument("--flou", default="egal", choices=["egal", "pondere"])
    a = ap.parse_args()
    et = a.etapes.split(",")
    if "plan" in et:
        etape_plan()
    if "masques" in et:
        etape_masques()
    if "images" in et:
        etape_images(a.n_images)
    if "avant_apres" in et:
        avant_apres()
    if "brutes" in et:
        etape_brutes(a.n_images, a.flou)
    if "rendu" in et:
        etape_rendu(a.n_images, a.nom or (f"hyperlapse_4-12_{a.flou}.mp4" if not a.n_images else f"hyperlapse_4-12_{a.n_images}images_{a.flou}.mp4"), a.flou)


if __name__ == "__main__":
    main()
