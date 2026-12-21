# -*- coding: utf-8 -*-
"""Vidéo de test « vue de la route » sur les 120 premières secondes de la plage
commune GPS + accéléromètre du 4/12, avec les photos libres Panoramax.

Étapes (toutes par défaut) :
  segment    : 120 premières lignes de vibrations/secondes_plage_commune.csv, LAeq
               voie 0 de recalage/trajet_par_seconde.csv joint sur la seconde
               d'horloge Huawei ; couverture du segment (photo à < 20 m, et photo
               utilisable dans le sens de la marche) -> segment_test.csv
  selection  : photo par image (25 i/s) -> plan_photos.csv
  images     : téléchargement des photos retenues (cache images/, 1 requête / 0,5 s)
  rendu      : vidéo 1280x720, 25 i/s, H.264 + AAC -> video_test_4-12.mp4
Usage : python video_route.py [--etapes segment,selection,images,rendu]

Conventions :
- temps vidéo 0 = début de la 1re fenêtre de 1 s de secondes_plage_commune
  (heure Huawei) ; heure Xiaomi = heure Huawei - 391,3 s ; temps WAV = temps
  Huawei depuis START + 0,2507 s (décalage du segment 57-1470 s de 120307.WAV).
- photo : à < 20 m de la position ; photo plate gardée si |azimut - cap| <= 45° ;
  photo 360° recadrée en vue avant 90° dans le cap GPS ; continuité : +10 m de
  pénalité pour changer de séquence, durée minimale 0,4 s par photo ; fondu 0,2 s.
- son : voie 0 de 120307.WAV, échantillons copiés sans gain (PCM16), encodés en AAC.
"""
import argparse
import csv
import json
import math
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import map_coordinates

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chemins  # noqa: E402
ICI = chemins.TEST                 # dossier de travail du test (hors dépôt)
A412 = chemins.A412
RACINE = chemins.RACINE
sys.path.insert(0, str(chemins.DEPOUILLEMENT))
import style_analyseur as st  # noqa: E402
import vibrations_gps as vg  # noqa: E402

GPS = RACINE / "Data/2026-12-04/gps/Xiaomi M2007J3SG/Localisation (GPS) 2026-12-04 11-29-13.zip"
WAV = RACINE / "Data/2026-12-04/audio/120307.WAV"
D_HX = 391.3                      # heure Huawei - heure Xiaomi (s)
START_HUAWEI = datetime(2026, 12, 4, 11, 4, 23, 833000).timestamp()
DUREE, FPS, W, H = 120, 25, 1280, 720
RAYON, ANGLE_MAX, PENALITE_SEQ, TENUE_MIN, FONDU = 20.0, 45.0, 10.0, 0.4, 0.2
HFOV_360 = 90.0
TANGAGE_360 = 3.0                 # vue 360° relevée de 3° (réduit le porte-bagages du véhicule de prise de vue)
R = 6371008.8
UA = {"User-Agent": "depouillement-these/0.1 (video test)"}
POLICE = "C:/Windows/Fonts/segoeui.ttf"
POLICE_G = "C:/Windows/Fonts/segoeuib.ttf"


def hms(ts, ms=False):
    d = datetime.fromtimestamp(ts)
    return d.strftime("%H:%M:%S,%f")[:-5] if ms else d.strftime("%H:%M:%S")


def lire_csv(p):
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter=";"))


def ts_jour(hhmmss):
    h, m, s = hhmmss.split(":")
    return datetime(2026, 12, 4, int(h), int(m), 0).timestamp() + float(s)


def ecart_angle(a, b):
    return abs((a - b + 180) % 360 - 180)


# ------------------------------------------------------------------ segment
def etape_segment():
    vib = lire_csv(A412 / "vibrations/secondes_plage_commune.csv")[:DUREE]
    traj = lire_csv(A412 / "recalage/trajet_par_seconde.csv")
    par_sec = {}
    for r in traj:
        par_sec.setdefault(math.floor(ts_jour(r["heure_tel"])), r)
    g = vg.lire_gps(GPS, 180.0)
    k = g["garde"]
    tg, cap = g["t"][k], g["cap"][k]
    # centre exact des fenêtres de 1 s (vibrations_gps.par_seconde) : on prend
    # la fraction de seconde des centres via la 1re ligne et un pas de 1 s
    phot = lire_csv(ICI / "photos_route.csv")
    lat0, lon0 = float(vib[0]["lat"]), float(vib[0]["lon"])
    px, py = xy(np.array([float(p["lat"]) for p in phot]), np.array([float(p["lon"]) for p in phot]), lat0, lon0)
    az = np.array([float(p["azimut"]) if p["azimut"] not in ("", "None") else np.nan for p in phot])
    est360 = np.array([p["est_360"] == "True" for p in phot])
    lignes = []
    for i, r in enumerate(vib):
        sec = math.floor(ts_jour(r["heure_tel_accel"]))
        t = par_sec.get(sec)
        t_x = ts_jour(r["heure_tel_gps"]) + 0.5 - g["t0_sys"]
        c = float(np.interp(t_x, tg, np.unwrap(np.nan_to_num(cap, nan=0), period=360)) % 360)
        x, y = xy(float(r["lat"]), float(r["lon"]), lat0, lon0)
        d = np.hypot(px - x, py - y)
        proche = d < RAYON
        sens = proche & (est360 | (np.nan_to_num(np.array([ecart_angle(a, c) for a in az]), nan=999) <= ANGLE_MAX))
        lignes.append(dict(t_video_s=i, heure_huawei=r["heure_tel_accel"], heure_xiaomi=r["heure_tel_gps"],
                           lat=r["lat"], lon=r["lon"], v_kmh=r["v_kmh"], cap_deg=f"{c:.1f}",
                           a_v_1s=r["a_v_1s"], aw_z_1s=r["aw_z_1s"],
                           laeq_v0_dBA=t["v0_LAeq_1s"] if t else "", heure_tel_laeq=t["heure_tel"] if t else "",
                           t_wav_s=t["t_wav_s"] if t else "",
                           n_photos_20m=int(proche.sum()), n_photos_20m_sens=int(sens.sum()),
                           dist_photo_m=f"{d.min():.1f}", dist_photo_sens_m=f"{d[sens].min():.1f}" if sens.any() else ""))
    with open(ICI / "segment_test.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(lignes[0]), delimiter=";")
        w.writeheader()
        w.writerows(lignes)
    part = np.mean([l_["n_photos_20m"] > 0 for l_ in lignes])
    part_sens = np.mean([l_["n_photos_20m_sens"] > 0 for l_ in lignes])
    res = dict(debut_huawei=lignes[0]["heure_huawei"], fin_huawei=lignes[-1]["heure_huawei"],
               secondes=len(lignes), part_photo_20m=round(float(part), 4), part_photo_20m_sens=round(float(part_sens), 4),
               laeq_joint=sum(1 for l_ in lignes if l_["laeq_v0_dBA"] != ""),
               v_kmh=[min(float(l_["v_kmh"]) for l_ in lignes), max(float(l_["v_kmh"]) for l_ in lignes)],
               a_v=[min(float(l_["a_v_1s"]) for l_ in lignes), max(float(l_["a_v_1s"]) for l_ in lignes)],
               laeq=[min(float(l_["laeq_v0_dBA"]) for l_ in lignes if l_["laeq_v0_dBA"]),
                     max(float(l_["laeq_v0_dBA"]) for l_ in lignes if l_["laeq_v0_dBA"])])
    (ICI / "segment_test.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False))
    return res


def xy(lat, lon, lat0, lon0):
    return (np.radians(np.asarray(lon) - lon0) * R * math.cos(math.radians(lat0)), np.radians(np.asarray(lat) - lat0) * R)


# ------------------------------------------------------------------ trajectoire fine (par image)
def trajectoire():
    seg = lire_csv(ICI / "segment_test.csv")
    g = vg.lire_gps(GPS, 180.0)
    k = g["garde"]
    tg, lat, lon, cap = g["t"][k], g["lat"][k], g["lon"][k], g["cap"][k]
    # temps vidéo 0 = début de la 1re fenêtre ; centre de fenêtre = heure Xiaomi (s entière) + fraction
    vib_centre_frac = centre_fenetres_frac()
    t0_x = ts_jour(seg[0]["heure_xiaomi"]) + vib_centre_frac - 0.5 - g["t0_sys"]
    tv = np.arange(DUREE * FPS) / FPS
    tx = t0_x + tv
    la = np.interp(tx, tg, lat)
    lo = np.interp(tx, tg, lon)
    c = np.interp(tx, tg, np.unwrap(np.nan_to_num(cap, nan=0), period=360)) % 360
    h_huawei = ts_jour(seg[0]["heure_huawei"]) + vib_centre_frac - 0.5 + tv
    return dict(tv=tv, lat=la, lon=lo, cap=c, h_huawei=h_huawei, seg=seg, gps=(tg, lat, lon))


def centre_fenetres_frac():
    """Fraction de seconde du centre des fenêtres de 1 s de vibrations_gps (heure Huawei).
    tc = tg[0] + (k + 0,5) ; heure = START Huawei + tc ; tg[0] = 1er temps de l'export accéléromètre."""
    import depouillement as dp
    z = RACINE / "Data/2026-12-04/accelero/HUAWEI EML-L29/Accélération (sans g) 2026-12-04 11-36-59.zip"
    ph = dp.lire_phyphox(z)
    t0 = float(ph["donnees"][0, 0])
    return (START_HUAWEI + t0 + 0.5) % 1.0


# ------------------------------------------------------------------ sélection
def etape_selection():
    tr = trajectoire()
    phot = lire_csv(ICI / "photos_route.csv")
    lat0, lon0 = float(tr["lat"][0]), float(tr["lon"][0])
    px, py = xy(np.array([float(p["lat"]) for p in phot]), np.array([float(p["lon"]) for p in phot]), lat0, lon0)
    az = np.array([float(p["azimut"]) if p["azimut"] not in ("", "None") else np.nan for p in phot])
    est360 = np.array([p["est_360"] == "True" for p in phot])
    col = np.array([p["collection"] for p in phot])
    x, y = xy(tr["lat"], tr["lon"], lat0, lon0)
    choix, courant, depuis = [], None, -1e9
    for i in range(len(x)):
        d = np.hypot(px - x[i], py - y[i])
        da = np.array([ecart_angle(a, tr["cap"][i]) if not np.isnan(a) else 999 for a in az])
        ok = (d < RAYON) & (est360 | (da <= ANGLE_MAX))
        if not ok.any():
            choix.append(courant if courant is not None and d[courant] < RAYON * 1.5 else None)
            continue
        cout = d + np.where(col == (col[courant] if courant is not None else ""), 0, PENALITE_SEQ)
        cout[~ok] = np.inf
        j = int(np.argmin(cout))
        if courant is not None and j != courant and (tr["tv"][i] - depuis) < TENUE_MIN and ok[courant]:
            j = courant
        if j != courant:
            courant, depuis = j, tr["tv"][i]
        choix.append(courant)
    with open(ICI / "plan_photos.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["image", "t_video_s", "heure_huawei", "lat", "lon", "cap_deg", "photo_id", "dist_m", "ecart_cap_deg", "est_360"])
        for i, j in enumerate(choix):
            if j is None:
                w.writerow([i, f"{tr['tv'][i]:.2f}", hms(tr["h_huawei"][i], True), f"{tr['lat'][i]:.6f}", f"{tr['lon'][i]:.6f}",
                            f"{tr['cap'][i]:.1f}", "", "", "", ""])
                continue
            dd = math.hypot(px[j] - x[i], py[j] - y[i])
            w.writerow([i, f"{tr['tv'][i]:.2f}", hms(tr["h_huawei"][i], True), f"{tr['lat'][i]:.6f}", f"{tr['lon'][i]:.6f}",
                        f"{tr['cap'][i]:.1f}", phot[j]["id"], f"{dd:.1f}",
                        "" if np.isnan(az[j]) else f"{ecart_angle(az[j], tr['cap'][i]):.0f}", phot[j]["est_360"]])
    ids = [phot[j]["id"] for j in choix if j is not None]
    uniq = list(dict.fromkeys(ids))
    n360 = sum(1 for u in uniq if next(p for p in phot if p["id"] == u)["est_360"] == "True")
    print(f"sélection : {len(uniq)} photos distinctes, {n360} en 360°, images sans photo : {sum(1 for j in choix if j is None)}")
    return uniq


# ------------------------------------------------------------------ téléchargement
def tuiles_info():
    """id -> (gabarit des tuiles, colonnes, lignes, taille tuile) d'après les réponses API en cache."""
    info = {}
    for f in (ICI / "cache_api").glob("*.json"):
        for ft in json.loads(f.read_text(encoding="utf-8")).get("features", []):
            tpl = (ft.get("asset_templates") or {}).get("tiles", {}).get("href")
            tms = ((ft["properties"].get("tiles:tile_matrix_sets") or {}).get("geovisio") or {}).get("tileMatrix")
            if tpl and tms:
                m = tms[0]
                info[ft["id"]] = (tpl, int(m["matrixWidth"]), int(m["matrixHeight"]), int(m["tileWidth"]))
    return info


def colonnes_utiles(azimut, cap, ncol, marge=6.0):
    """Colonnes de tuiles couvrant cap +/- (HFOV/2 + marge), le centre de l'image étant à l'azimut de la photo."""
    rel = (cap - azimut) % 360
    lo, hi = rel - HFOV_360 / 2 - marge, rel + HFOV_360 / 2 + marge
    larg = 360 / ncol
    c0 = math.floor((lo + 180) / larg)
    c1 = math.floor((hi + 180) / larg)
    return [c % ncol for c in range(c0, c1 + 1)], c0


def lignes_utiles(nrow, marge=6.0):
    vfov = 2 * math.degrees(math.atan(math.tan(math.radians(HFOV_360 / 2)) * H / W))
    haut = 180 / nrow
    r0 = math.floor((90 - (vfov / 2 + TANGAGE_360 + marge)) / haut)
    r1 = math.floor((90 + (vfov / 2 - TANGAGE_360 + marge)) / haut)
    return list(range(max(r0, 0), min(r1, nrow - 1) + 1))


def cap_par_photo(plan):
    caps = {}
    for r in plan:
        if r["photo_id"]:
            caps.setdefault(r["photo_id"], []).append(float(r["cap_deg"]))
    return {u: float(np.degrees(np.angle(np.mean(np.exp(1j * np.radians(c))))) % 360) for u, c in caps.items()}


def telecharger(url, dest):
    for essai in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                dest.write_bytes(r.read())
            return True
        except Exception as e:  # noqa: BLE001
            print("  erreur", url, e)
            time.sleep(5 * (essai + 1))
    return False


def etape_images():
    plan = lire_csv(ICI / "plan_photos.csv")
    phot = {p["id"]: p for p in lire_csv(ICI / "photos_route.csv")}
    uniq = list(dict.fromkeys(r["photo_id"] for r in plan if r["photo_id"]))
    caps = cap_par_photo(plan)
    tinfo = tuiles_info()
    dossier = ICI / "images"
    dossier.mkdir(exist_ok=True)
    n_net, octets = 0, 0
    locale = {}
    for i, u in enumerate(uniq):
        p = phot[u]
        if p["est_360"] == "True" and u in tinfo:
            tpl, ncol, nrow, _ = tinfo[u]
            cols, _ = colonnes_utiles(float(p["azimut"]), caps[u], ncol)
            rows = lignes_utiles(nrow)
            d = dossier / u
            d.mkdir(exist_ok=True)
            a_faire = [(tpl.replace("{TileCol}", str(c)).replace("{TileRow}", str(r)), d / f"{c}_{r}.jpg")
                       for c in cols for r in rows]
            a_faire = [(url, dest) for url, dest in a_faire if not (dest.exists() and dest.stat().st_size > 0)]
            if a_faire:
                # 4 téléchargements simultanés au plus, 0,1 s de pause par requête et par fil
                def un(arg):
                    ok = telecharger(*arg)
                    time.sleep(0.1)
                    return ok
                with ThreadPoolExecutor(4) as ex:
                    list(ex.map(un, a_faire))
                n_net += len(a_faire)
            octets += sum(f_.stat().st_size for f_ in d.glob("*.jpg"))
            locale[u] = f"images/{u}/"
        else:
            dest = dossier / f"{u}_sd.jpg"
            if not (dest.exists() and dest.stat().st_size > 0):
                telecharger(p["sd"], dest)
                n_net += 1
                time.sleep(0.5)
            octets += dest.stat().st_size
            locale[u] = f"images/{u}_sd.jpg"
        print(f"\r  photos {i + 1}/{len(uniq)} (requêtes {n_net}, {octets / 1e6:.0f} Mo)", end="", flush=True)
    print()
    with open(ICI / "photos_utilisees.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["photo_id", "auteur", "date", "licence", "licence_url", "instance", "instance_url", "est_360",
                    "azimut", "cap_affichage_deg", "lat", "lon", "image_locale", "url_api",
                    "premiere_image", "derniere_image", "duree_affichage_s"])
        for u in uniq:
            p = phot[u]
            idx = [int(r["image"]) for r in plan if r["photo_id"] == u]
            w.writerow([u, p["auteur"], p["date"], p["licence"], p["licence_url"], p["instance"], p["instance_url"],
                        p["est_360"], p["azimut"], f"{caps[u]:.1f}", p["lat"], p["lon"], locale[u],
                        f"https://api.panoramax.xyz/api/collections/{p['collection']}/items/{u}",
                        min(idx), max(idx), f"{len(idx) / FPS:.2f}"])


# ------------------------------------------------------------------ rendu
def vue_360(dossier, azimut_photo, cap, tinfo):
    """Vue avant rectilinéaire (HFOV 90°) dans le cap, à partir des tuiles équirectangulaires en cache."""
    _, ncol, nrow, tw = tinfo
    cols, c0 = colonnes_utiles(azimut_photo, cap, ncol)
    rows = lignes_utiles(nrow)
    bande = np.zeros((len(rows) * tw, len(cols) * tw, 3), np.float32)
    for i, c in enumerate(cols):
        for j, r in enumerate(rows):
            t = np.asarray(Image.open(dossier / f"{c}_{r}.jpg").convert("RGB"), dtype=np.float32)
            bande[j * tw:j * tw + t.shape[0], i * tw:i * tw + t.shape[1]] = t
    ws, hs = ncol * tw, nrow * tw
    f = (W / 2) / math.tan(math.radians(HFOV_360) / 2)
    u, v = np.meshgrid(np.arange(W) - W / 2 + 0.5, np.arange(H) - H / 2 + 0.5)
    p = math.radians(TANGAGE_360)
    yv, zv = -v * math.cos(p) + f * math.sin(p), v * math.sin(p) + f * math.cos(p)   # vue relevée de TANGAGE_360
    lon = np.arctan2(u, zv) + math.radians((cap - azimut_photo + 180) % 360 - 180)
    lat = np.arctan2(yv, np.hypot(u, zv))
    sx = ((0.5 + lon / (2 * math.pi)) * ws - 0.5 - c0 * tw) % ws
    sy = (0.5 - lat / math.pi) * hs - 0.5 - rows[0] * tw
    out = np.stack([map_coordinates(bande[:, :, k], [sy, sx], order=1, mode="nearest") for k in range(3)], -1)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


def vue_plate(img):
    img = img.convert("RGB")
    s = max(W / img.width, H / img.height)
    img = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
    x0, y0 = (img.width - W) // 2, (img.height - H) // 2
    return img.crop((x0, y0, x0 + W, y0 + H))


def couleur_db(L, lo=50, hi=90):
    r, g, b, _ = st.CMAP_DB(min(max((L - lo) / (hi - lo), 0), 1))
    return int(r * 255), int(g * 255), int(b * 255)


def etape_rendu():
    import imageio_ffmpeg
    tr = trajectoire()
    seg = tr["seg"]
    plan = lire_csv(ICI / "plan_photos.csv")
    util = {p["photo_id"]: p for p in lire_csv(ICI / "photos_utilisees.csv")}
    n = len(plan)
    ids = [r["photo_id"] or None for r in plan]

    # vues : une par photo, au cap moyen de son affichage
    tinfo = tuiles_info()
    vues = {}
    for u in dict.fromkeys(i for i in ids if i):
        p = util[u]
        if p["est_360"] == "True":
            vues[u] = vue_360(ICI / p["image_locale"], float(p["azimut"]), float(p["cap_affichage_deg"]), tinfo[u])
        else:
            vues[u] = vue_plate(Image.open(ICI / p["image_locale"]))
    print(f"  {len(vues)} vues préparées")

    # son : voie 0, échantillons bruts, sans gain
    t_wav0 = (tr["h_huawei"][0] - START_HUAWEI) + 0.25072978109179034
    info = sf.info(str(WAV))
    i0 = int(round(t_wav0 * info.samplerate))
    son, fs = sf.read(str(WAV), start=i0, stop=i0 + DUREE * info.samplerate, dtype="int16", always_2d=True)
    sf.write(str(ICI / "son_120307_voie0_extrait.wav"), son[:, 0], fs, subtype="PCM_16")
    (ICI / "son_extrait.json").write_text(json.dumps(dict(
        fichier="120307.WAV", voie=0, t_wav_debut_s=t_wav0, echantillon_debut=i0, duree_s=DUREE,
        heure_huawei_debut=hms(tr["h_huawei"][0], True), gain="aucun (échantillons PCM16 copiés)",
        crete_dBFS=float(20 * np.log10(np.abs(son[:, 0]).max() / 32768)),
        rms_dBFS=float(10 * np.log10(np.mean((son[:, 0] / 32768.0) ** 2)))), ensure_ascii=False, indent=1), encoding="utf-8")

    # carte : trace complète du 4/12 (gris), segment (bleu), position
    tg, glat, glon = tr["gps"]
    MW, MH, MX, MY = 300, 220, W - 300 - 20, H - 220 - 56
    la0, lo0 = float(np.mean(tr["lat"])), float(np.mean(tr["lon"]))
    gx, gy = xy(glat, glon, la0, lo0)
    sx_, sy_ = xy(tr["lat"], tr["lon"], la0, lo0)
    cx_, cy_ = (sx_.min() + sx_.max()) / 2, (sy_.min() + sy_.max()) / 2
    sx_, sy_, gx, gy = sx_ - cx_, sy_ - cy_, gx - cx_, gy - cy_
    echelle = min((MW - 40) / np.ptp(sx_), (MH - 70) / np.ptp(sy_))
    carte_px = lambda X, Y: (MW / 2 + X * echelle, MH / 2 + 6 - Y * echelle)  # noqa: E731  (repère de la couche carte)

    fT = ImageFont.truetype(POLICE_G, 44)
    fM = ImageFont.truetype(POLICE_G, 26)
    fS = ImageFont.truetype(POLICE, 17)
    fXS = ImageFont.truetype(POLICE, 15)
    sec_val = lambda k_, cle: seg[min(int(k_), len(seg) - 1)][cle]  # noqa: E731
    av_max_echelle = 2.5

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    sortie = ICI / "video_test_4-12.mp4"
    cmd = [ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-i", str(ICI / "son_120307_voie0_extrait.wav"), "-map", "0:v", "-map", "1:a",
           "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "256k", "-shortest", "-movflags", "+faststart", str(sortie)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    nf = int(FONDU * FPS)
    noir = Image.new("RGB", (W, H), (20, 22, 26))
    for i in range(n):
        u = ids[i]
        base = vues[u] if u else noir
        credits = [u] if u else []
        # fondu : pendant les nf images qui suivent un changement, mélange avec la photo précédente
        j = i
        while j > 0 and ids[j - 1] == u:
            j -= 1
        if j > 0 and ids[j - 1] and (i - j) < nf:
            prev = ids[j - 1]
            a = (i - j + 1) / (nf + 1)
            base = Image.blend(vues[prev], base, a)
            credits = [prev] + credits
        im = base.copy()
        dr = ImageDraw.Draw(im, "RGBA")
        k = int(tr["tv"][i])
        v_kmh = float(sec_val(k, "v_kmh"))
        L = sec_val(k, "laeq_v0_dBA")
        av = float(sec_val(k, "a_v_1s"))
        # panneau mesures
        dr.rounded_rectangle((20, 20, 380, 318), 14, fill=(15, 18, 24, 175))
        dr.text((38, 30), f"{hms(tr['h_huawei'][i])}  (heure Huawei)", font=fS, fill=(230, 232, 236))
        dr.text((38, 52), f"t = {int(tr['tv'][i]) // 60}:{int(tr['tv'][i]) % 60:02d} / 2:00", font=fS, fill=(170, 176, 186))
        dr.text((38, 80), f"{v_kmh:.0f} km/h", font=fT, fill=(255, 255, 255))
        if L != "":
            Lf = float(L)
            c = couleur_db(Lf)
            dr.text((38, 140), f"{Lf:.1f} dB(A)".replace(".", ","), font=fM, fill=(255, 255, 255))
            dr.text((196, 148), "LAeq 1 s, voie 0", font=fXS, fill=(170, 176, 186))
            # échelle colorée 50-90 dB(A)
            x0b, x1b, yb = 38, 362, 180
            for xx in range(x0b, x1b):
                dr.line((xx, yb, xx, yb + 12), fill=couleur_db(50 + 40 * (xx - x0b) / (x1b - x0b)) + (255,))
            xm = x0b + (min(max(Lf, 50), 90) - 50) / 40 * (x1b - x0b)
            dr.polygon([(xm, yb - 2), (xm - 7, yb - 11), (xm + 7, yb - 11)], fill=(255, 255, 255))
            dr.rectangle((xm - 1.5, yb - 2, xm + 1.5, yb + 14), fill=(255, 255, 255))
            for tv_, lab in ((50, "50"), (70, "70"), (90, "90")):
                xt = x0b + (tv_ - 50) / 40 * (x1b - x0b)
                dr.text((xt, yb + 15), lab, font=fXS, fill=(170, 176, 186), anchor="ma")
            _ = c
        # barre vibrations
        dr.text((38, 216), f"{av:.2f} m/s²".replace(".", ","), font=fM, fill=(255, 255, 255))
        dr.text((178, 224), "a_v 1 s, ISO 2631-1", font=fXS, fill=(170, 176, 186))
        x0b, x1b, yb = 38, 362, 256
        dr.rectangle((x0b, yb, x1b, yb + 14), fill=(255, 255, 255, 40))
        dr.rectangle((x0b, yb, x0b + (x1b - x0b) * min(av, av_max_echelle) / av_max_echelle, yb + 14), fill=(232, 160, 60, 255))
        for tv_ in (0, 0.5, 1.0, 1.5, 2.0, 2.5):
            xt = x0b + (x1b - x0b) * tv_ / av_max_echelle
            dr.line((xt, yb + 14, xt, yb + 19), fill=(170, 176, 186))
            dr.text((xt, yb + 20), f"{tv_:g}".replace(".", ","), font=fXS, fill=(170, 176, 186), anchor="ma")
        # mini-carte, dessinée sur une couche découpée au cadre
        dr.rounded_rectangle((MX - 8, MY - 8, MX + MW + 8, MY + MH + 8), 12, fill=(15, 18, 24, 175))
        couche = Image.new("RGBA", (MW, MH), (0, 0, 0, 0))
        dc = ImageDraw.Draw(couche)
        pts = [carte_px(a_, b_) for a_, b_ in zip(gx, gy)]
        pts = [(a_, b_) for a_, b_ in pts if -200 < a_ < MW + 200 and -200 < b_ < MH + 200]
        if len(pts) > 1:
            dc.line(pts, fill=(150, 156, 166, 255), width=3)
        dc.line([carte_px(a_, b_) for a_, b_ in zip(sx_, sy_)], fill=(80, 160, 255, 255), width=4)
        pxp, pyp = carte_px(sx_[i], sy_[i])
        dc.ellipse((pxp - 7, pyp - 7, pxp + 7, pyp + 7), fill=(255, 255, 255, 255), outline=(20, 20, 20, 255), width=2)
        im.paste(couche, (MX, MY), couche)
        dr = ImageDraw.Draw(im, "RGBA")
        ech_m = 500
        dr.line((MX + 10, MY + MH - 12, MX + 10 + ech_m * echelle, MY + MH - 12), fill=(230, 232, 236), width=2)
        dr.text((MX + 14 + ech_m * echelle, MY + MH - 22), "500 m", font=fXS, fill=(230, 232, 236))
        dr.text((MX + MW - 4, MY + 2), "N ↑", font=fXS, fill=(230, 232, 236), anchor="ra")
        dr.text((MX + 4, MY + 2), "trace du 4/12, segment en bleu", font=fXS, fill=(230, 232, 236))
        # bandeau des sources
        dr.rectangle((0, H - 40, W, H), fill=(0, 0, 0, 185))
        if credits:
            txt = " · ".join(dict.fromkeys(f"Photos Panoramax, {util[c_]['auteur']}, {util[c_]['licence']} ({util[c_]['date']})" for c_ in credits))
        else:
            txt = "Pas de photo Panoramax utilisable à moins de 20 m"
        dr.text((16, H - 30), txt, font=fS, fill=(240, 240, 240))
        proc.stdin.write(im.tobytes())
        if i % 250 == 0:
            print(f"\r  image {i}/{n}", end="", flush=True)
            if i in (250, 1500, 2750):
                im.save(ICI / f"apercu_image_{i}.png")
    proc.stdin.close()
    proc.wait()
    print(f"\n  {sortie} ({sortie.stat().st_size / 1e6:.1f} Mo)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--etapes", default="segment,selection,images,rendu")
    a = ap.parse_args()
    et = a.etapes.split(",")
    if "segment" in et:
        res = etape_segment()
        if res["part_photo_20m"] < 0.70:
            print("Moins de 70 % du segment a une photo à moins de 20 m : arrêt.")
            return
    if "selection" in et:
        etape_selection()
    if "images" in et:
        etape_images()
    if "rendu" in et:
        etape_rendu()


if __name__ == "__main__":
    main()
