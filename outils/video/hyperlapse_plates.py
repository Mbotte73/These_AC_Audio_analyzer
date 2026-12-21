# -*- coding: utf-8 -*-
"""Hyperlapse du 4/12 à partir de photos PLATES vers l'avant (Panoramax), 360° seulement en secours.

Choix (programmation dynamique, 3 sous-vues par image, avancée monotone) :
  - photo plate à < 20 m de la position cible et à <= 20° du cap de route (corde 200 m) ;
    coût = distance + 0 (Penegal) ou + 60 m (autres auteurs) ;
  - 360° seulement là où aucune plate ne convient (coût + 150 m, jusqu'à 40 m), vue avant
    recadrée par hyperlapse.vue (lacet = cap - view:azimuth, vérifié), masque de séquence ;
  - pénalité de 300 m à chaque changement de séquence.
Rendu des plates : pas de reprojection ; flou = moyenne des 2 ou 3 photos distinctes de l'image,
alignées sur la photo centrale (ORB + homographie RANSAC) ; stabilisation d'une image à la
suivante (similitude ORB, trajectoire lissée sur 15 images, remise à zéro aux changements de
séquence), recadrage de 10 % ; harmonisation des couleurs (hyperlapse.harmoniser).
Usage : python hyperlapse_plates.py [--etapes plan,images,brutes,rendu] [--n-images 125]
"""
import argparse
import csv
import json
import math
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chemins  # noqa: E402
import hyperlapse as hl  # noqa: E402
ICI = chemins.FINALE               # dossier de travail et caches (hors dépôt)

hl.PLAN = "plan_plates.csv"
N_IMAGES, NSOUS, W, H, FPS = hl.N_IMAGES, hl.NSOUS, hl.W, hl.H, hl.FPS
RPLATE, ANGLE, COUT_AUTRE, RPLATE_TROU = 20.0, 20.0, 60.0, 30.0
R360_MAX, COUT_360, PEN_SEQ = 40.0, 150.0, 300.0
RECADRAGE, LISSAGE = 0.10, 15
# séquences écartées après examen visuel : caméra derrière le pare-brise, essuie-glace et capot visibles
AUTEURS_EXCLUS = {"trucbidule": "essuie-glace et capot visibles (examen des images 30 à 55 du premier essai)"}


def est_penegal(p):
    return "enegal" in p["auteur"]


# ------------------------------------------------------------------ plan
def etape_plan():
    D = hl.donnees()
    pas = (D["h1"] - D["h0"]) / N_IMAGES
    th = (D["h0"] + (np.arange(N_IMAGES)[:, None] + (np.arange(NSOUS)[None, :] + 0.5) / NSOUS) * pas).ravel()
    sq = np.interp(th, D["th"], D["s"])
    xq, yq = hl.pos_abscisse(D, sq)
    capq = hl.cap_route(D, sq)
    P = hl.photos_route()
    px, py = hl.vr.xy(np.array([float(p["lat"]) for p in P]), np.array([float(p["lon"]) for p in P]), D["lat0"], D["lon0"])
    ps = np.array([float(p["abscisse_m"]) for p in P])
    e360 = np.array([p["est_360"] == "True" for p in P])
    az = np.array([float(p["azimut"]) if p["azimut"] not in ("", "None") else np.nan for p in P])
    pen = np.array([est_penegal(p) for p in P])
    excl = np.array([p["auteur"] in AUTEURS_EXCLUS for p in P])
    _, cidx = np.unique(np.array([p["collection"] for p in P]), return_inverse=True)
    cands, couts = [], []
    for i in range(len(th)):
        d = np.hypot(px - xq[i], py - yq[i])
        da = np.abs((np.nan_to_num(az, nan=1e9) - capq[i] + 180) % 360 - 180)
        # plates à <= 20° du cap : jusqu'à 20 m, puis jusqu'à 30 m avec un surcoût de 4 m par mètre au-delà de 20 m
        c = np.flatnonzero(~e360 & ~excl & (d < RPLATE_TROU) & (da <= ANGLE))
        cout = d[c] + COUT_AUTRE * ~pen[c] + 4 * np.maximum(d[c] - RPLATE, 0)
        if len(c) == 0:
            c = np.flatnonzero(e360 & (d < R360_MAX))
            cout = d[c] + COUT_360 + 2 * np.maximum(d[c] - 20, 0)
        if len(c) == 0:
            j = np.flatnonzero(e360)[np.argmin(d[e360])]
            c, cout = np.array([j]), np.array([d[j] + 200.0])
        o = np.argsort(cout)[:60]
        cands.append(c[o])
        couts.append(cout[o])
    BIG = 1e7
    Dp, back = couts[0].copy(), []
    for i in range(1, len(cands)):
        a, b = cands[i - 1], cands[i]
        tot = Dp[:, None] + PEN_SEQ * (cidx[a][:, None] != cidx[b][None, :]) + BIG * (ps[b][None, :] < ps[a][:, None])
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
    L = []
    for i, j in enumerate(ids):
        p = P[j]
        L.append(dict(sous_vue=i, image=i // NSOUS, heure_huawei=hl.vr.hms(th[i], True), t_h=f"{th[i]:.3f}",
                      abscisse_m=f"{sq[i]:.1f}", cap_route_deg=f"{capq[i]:.2f}", photo_id=p["id"], collection=p["collection"],
                      auteur=p["auteur"], date=p["date"], licence=p["licence"], est_360=p["est_360"], azimut=p["azimut"],
                      fov=p["fov"], dist_m=f"{math.hypot(px[j] - xq[i], py[j] - yq[i]):.1f}",
                      ecart_cap_deg=f"{abs((az[j] - capq[i] + 180) % 360 - 180):.1f}" if not np.isnan(az[j]) else "",
                      abscisse_photo_m=p["abscisse_m"], sd=p["sd"]))
    with open(ICI / hl.PLAN, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(L[0]), delimiter=";")
        w.writeheader()
        w.writerows(L)
    dist = np.array([float(r["dist_m"]) for r in L])
    centre = [L[k * NSOUS + 1] for k in range(N_IMAGES)]
    cap_img = hl.cap_route(D, np.interp(D["h0"] + (np.arange(N_IMAGES) + 0.5) * pas, D["th"], D["s"]))
    res = dict(images=N_IMAGES, sous_vues=len(L), pas_reel_s=pas, facteur=pas * FPS,
               debut_huawei=hl.vr.hms(D["h0"], True), fin_huawei=hl.vr.hms(D["h1"], True),
               changements_sequence_sous_vues=sum(1 for a, b in zip(L[:-1], L[1:]) if a["collection"] != b["collection"]),
               changements_sequence_images=sum(1 for a, b in zip(centre[:-1], centre[1:]) if a["collection"] != b["collection"]),
               part_360_sous_vues=float(np.mean([r["est_360"] == "True" for r in L])),
               part_360_images=float(np.mean([r["est_360"] == "True" for r in centre])),
               part_penegal_sous_vues=float(np.mean([est_penegal(r) for r in L])),
               dist_photo_position_m=dict(mediane=float(np.median(dist)), p95=float(np.percentile(dist, 95)), max=float(dist.max())),
               ecart_cap_plates_deg=dict(mediane=float(np.median([float(r["ecart_cap_deg"]) for r in L if r["est_360"] != "True"])),
                                         max=float(np.max([float(r["ecart_cap_deg"]) for r in L if r["est_360"] != "True"]))),
               variation_cap_route_max_deg_par_image=float(np.max(np.abs((np.diff(cap_img) + 180) % 360 - 180))),
               avancee_monotone=all(float(b["abscisse_photo_m"]) >= float(a["abscisse_photo_m"]) for a, b in zip(L[:-1], L[1:])),
               photos_distinctes=len(set(r["photo_id"] for r in L)),
               sequences=dict(Counter(f"{r['auteur']} {r['date']} {r['licence']} ({r['collection'][:8]}){' 360°' if r['est_360'] == 'True' else ''}"
                                      for r in L)),
               licences=dict(Counter(r["licence"] for r in L)), freinage=hl.freinage(D), auteurs_exclus=AUTEURS_EXCLUS,
               parametres=dict(RPLATE=RPLATE, ANGLE=ANGLE, COUT_AUTRE=COUT_AUTRE, R360_MAX=R360_MAX, COUT_360=COUT_360,
                               PEN_SEQ=PEN_SEQ, RPLATE_TROU=RPLATE_TROU, LISSAGE_CAP_M=hl.LISSAGE_CAP_M))
    (ICI / "plan_plates.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


# ------------------------------------------------------------------ images plates (SD, 2048 px)
def etape_images(n_images=None):
    plan = hl.lire_csv(ICI / hl.PLAN)
    if n_images:
        plan = [r for r in plan if int(r["image"]) < n_images]
    (ICI / "images_plates").mkdir(exist_ok=True)
    taches = [(r["sd"], ICI / "images_plates" / f"{r['photo_id']}.jpg") for r in
              {r["photo_id"]: r for r in plan if r["est_360"] != "True"}.values()]
    taches = [t for t in taches if not t[1].exists()]
    print(f"  {len(taches)} photos plates à télécharger")
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda t: hl.telecharger(*t), taches))
    if any(r["est_360"] == "True" for r in plan):
        hl.etape_masques()
        hl.etape_images(n_images)
    tot = sum(f.stat().st_size for d in ("images", "images_plates", "masques/sd") for f in (ICI / d).rglob("*.jpg") if (ICI / d).exists())
    print(f"  cache images : {tot / 1e9:.2f} Go")


# ------------------------------------------------------------------ rendu des images brutes
ORB = cv2.ORB_create(3000)
BF = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)


def base_plate(u):
    """Photo plate à 1280 px de large, recadrée au centre en 16:9 (sans reprojection)."""
    im = cv2.cvtColor(cv2.imread(str(ICI / "images_plates" / f"{u}.jpg")), cv2.COLOR_BGR2RGB)
    s = max(W / im.shape[1], H / im.shape[0])
    im = cv2.resize(im, (round(im.shape[1] * s), round(im.shape[0] * s)), interpolation=cv2.INTER_AREA)
    y0, x0 = (im.shape[0] - H) // 2, (im.shape[1] - W) // 2
    return im[y0:y0 + H, x0:x0 + W]


def points(im):
    g = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY)
    m = np.zeros_like(g)
    m[: int(0.85 * H)] = 255                       # bas de l'image (capot éventuel) exclu
    return ORB.detectAndCompute(g, m)


def homographie(a, b, kpa=None, kpb=None):
    """Homographie qui amène b sur a (None si alignement non fiable)."""
    ka, da = kpa or points(a)
    kb, db = kpb or points(b)
    if da is None or db is None or len(ka) < 50 or len(kb) < 50:
        return None, 0
    m = sorted(BF.match(db, da), key=lambda x: x.distance)[:600]
    if len(m) < 40:
        return None, 0
    src = np.float32([kb[x.queryIdx].pt for x in m])
    dst = np.float32([ka[x.trainIdx].pt for x in m])
    Hm, inl = cv2.findHomography(src, dst, cv2.RANSAC, 4.0)
    if Hm is None or inl.sum() < 60 or inl.mean() < 0.3:
        return None, int(inl.sum()) if inl is not None else 0
    # déformation plausible : aire des coins transformés entre 0,7 et 1,4 fois l'aire de l'image
    c = cv2.perspectiveTransform(np.float32([[[0, 0]], [[W, 0]], [[W, H]], [[0, H]]]), Hm)[:, 0]
    aire = 0.5 * abs(np.dot(c[:, 0], np.roll(c[:, 1], 1)) - np.dot(c[:, 1], np.roll(c[:, 0], 1))) / (W * H)
    return (Hm, int(inl.sum())) if 0.7 < aire < 1.4 else (None, int(inl.sum()))


def similitude(a, b):
    """Similitude (dx, dy, angle, log échelle) de a vers b, ou None."""
    ka, da = points(a)
    kb, db = points(b)
    if da is None or db is None:
        return None
    m = sorted(BF.match(da, db), key=lambda x: x.distance)[:600]
    if len(m) < 40:
        return None
    A, inl = cv2.estimateAffinePartial2D(np.float32([ka[x.queryIdx].pt for x in m]), np.float32([kb[x.trainIdx].pt for x in m]),
                                         method=cv2.RANSAC, ransacReprojThreshold=3.0)
    if A is None or inl.sum() < 25:
        return None
    sc = math.hypot(A[0, 0], A[1, 0])
    return np.array([A[0, 2], A[1, 2], math.atan2(A[1, 0], A[0, 0]), math.log(sc)])


def etape_brutes(n_images=None):
    plan, meta = hl.plan_avec_colonnes()
    n = n_images or N_IMAGES
    (ICI / "brutes_plates").mkdir(exist_ok=True)
    (ICI / "sous_vues_plates").mkdir(exist_ok=True)
    stats = dict(images_flou_2=0, images_flou_3=0, images_flou_1=0, alignements_rejetes=0, images_360=0)
    # 1) image floue de chaque pas (photos distinctes alignées sur la centrale)
    imgs, seq_c = [], []
    for k in range(n):
        sv = plan[k * NSOUS:(k + 1) * NSOUS]
        c = sv[1]
        seq_c.append(c["collection"])
        f = ICI / "sous_vues_plates" / f"{k:04d}.png"
        if f.exists():
            imgs.append(np.asarray(Image.open(f).convert("RGB")))
            continue
        if c["est_360"] == "True":
            im = np.clip(np.mean([hl.vue(r, meta) for r in sv if r["est_360"] == "True"], 0), 0, 255).astype(np.uint8)
            stats["images_360"] += 1
        else:
            ref = base_plate(c["photo_id"])
            acc, nb = ref.astype(np.float32), 1
            kref = points(ref)
            for r in dict.fromkeys(x["photo_id"] for x in (sv[0], sv[2]) if x["est_360"] != "True"):
                if r == c["photo_id"]:
                    continue
                o = base_plate(r)
                Hm, _ = homographie(ref, o, kpa=kref)
                if Hm is None:
                    stats["alignements_rejetes"] += 1
                    continue
                acc += cv2.warpPerspective(o, Hm, (W, H), borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
                nb += 1
            stats[f"images_flou_{nb}"] += 1
            im = (acc / nb).astype(np.uint8)
        Image.fromarray(im).save(f)
        imgs.append(im)
        if k % 25 == 0:
            print(f"\r  flou {k}/{n}", end="", flush=True)
    print()
    # 2) stabilisation : trajectoire cumulée des similitudes, lissée, remise à zéro aux changements de séquence
    T = np.zeros((n, 4))
    ok = np.zeros(n, bool)
    for k in range(1, n):
        s_ = similitude(imgs[k - 1], imgs[k]) if seq_c[k] == seq_c[k - 1] else None
        if s_ is not None and abs(s_[0]) < 0.25 * W and abs(s_[1]) < 0.25 * H and abs(s_[2]) < 0.15 and abs(s_[3]) < 0.4:
            T[k] = T[k - 1] + s_
            ok[k] = True
        else:
            T[k] = 0                                       # nouveau segment : pas de correction héritée
    seg = np.cumsum(~np.r_[True, ok[1:]])                 # numéro de segment continu
    corr = np.zeros_like(T)
    for sgi in np.unique(seg):
        idx = np.flatnonzero(seg == sgi)
        for j in range(4):
            sm = np.convolve(np.pad(T[idx, j], LISSAGE // 2, mode="edge"), np.ones(LISSAGE) / LISSAGE, mode="valid")
            corr[idx, j] = sm - T[idx, j]
    zoom = 1 / (1 - RECADRAGE)
    for k in range(n):
        dx, dy, da, ds = corr[k]
        dx = float(np.clip(dx, -RECADRAGE / 2 * W, RECADRAGE / 2 * W))      # bornée à la marge du recadrage
        dy = float(np.clip(dy, -RECADRAGE / 2 * H, RECADRAGE / 2 * H))
        da = float(np.clip(da, -math.radians(1.0), math.radians(1.0)))
        ds = float(np.clip(ds, -0.03, 0.03))
        corr[k] = (dx, dy, da, ds)
        # correction (inverse du mouvement parasite) puis recadrage de 10 % autour du centre
        M = cv2.getRotationMatrix2D((W / 2, H / 2), math.degrees(da), math.exp(ds) * zoom)
        M[:, 2] += [dx, dy]
        out = cv2.warpAffine(imgs[k], M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        Image.fromarray(out).save(ICI / "brutes_plates" / f"{k:04d}.png")
    stats.update(transitions_stabilisees=int(ok.sum()), segments_stabilisation=int(seg.max()),
                 correction_max_px=float(np.abs(corr[:, :2]).max()), corrections_bornees="dx 5 % W, dy 5 % H, 1°, 3 %", correction_max_deg=float(np.degrees(np.abs(corr[:, 2]).max())))
    (ICI / f"stabilisation_{n}.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--etapes", default="plan,images,brutes,rendu")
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
        hl.etape_rendu(a.n_images, f"hyperlapse_plates_4-12{'_' + str(a.n_images) + 'images' if a.n_images else ''}.mp4", "plates")


if __name__ == "__main__":
    main()
