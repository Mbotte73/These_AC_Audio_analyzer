# -*- coding: utf-8 -*-
"""Couverture Panoramax le long de la trace GPS du 4/12 (Xiaomi M2007J3SG).

Trace : points gardés par vibrations_gps.lire_gps (180 s exclues au début, sauts
retirés), heure Huawei = heure Xiaomi + 391,3 s (recalage déjà calculé).
Requêtes : api.panoramax.xyz/api/search par boîte englobante (tronçons de ~250 m
de trace, marge 30 m), 1,2 s entre deux requêtes, réponses mises en cache.

Usage : python couverture_panoramax.py
Sorties (dans ce dossier) : cache_api/, photos_route.csv, trace_couverture.csv,
couverture.json, carte_couverture.png
"""
import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chemins  # noqa: E402
ICI = chemins.TEST                 # sorties et cache de l'API (hors dépôt)
RACINE = chemins.RACINE
sys.path.insert(0, str(chemins.DEPOUILLEMENT))
import style_analyseur as st  # noqa: E402
import vibrations_gps as vg  # noqa: E402

GPS = RACINE / "Data/2026-12-04/gps/Xiaomi M2007J3SG/Localisation (GPS) 2026-12-04 11-29-13.zip"
DECALAGE_HUAWEI_XIAOMI = 391.3
API = "https://api.panoramax.xyz/api/search"
UA = {"User-Agent": "depouillement-these/0.1 (test couverture)"}
PAUSE_S = 1.2
TRONCON_M, MARGE_M, RAYON_M, TROU_M = 250.0, 30.0, 20.0, 100.0
CACHE = ICI / "cache_api"
R = 6371008.8


def get_json(url):
    cle = CACHE / (urllib.parse.quote(url.split("?", 1)[1], safe="")[:180] + ".json")
    if cle.exists():
        return json.loads(cle.read_text(encoding="utf-8")), False
    for essai in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                d = json.load(r)
            break
        except Exception as e:  # noqa: BLE001
            print("  erreur", e, "nouvel essai dans", 5 * (essai + 1), "s")
            time.sleep(5 * (essai + 1))
    else:
        raise RuntimeError("API injoignable : " + url)
    cle.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return d, True


def projeter(lat, lon, lat0, lon0):
    return (np.radians(lon - lon0) * R * np.cos(np.radians(lat0)), np.radians(lat - lat0) * R)


def dist_polyligne(px, py, x, y, s_cum):
    """Distance de chaque point (px,py) à la polyligne (x,y) + abscisse curviligne du projeté."""
    ax, ay, bx, by = x[:-1], y[:-1], x[1:], y[1:]
    dx, dy = bx - ax, by - ay
    L2 = np.maximum(dx * dx + dy * dy, 1e-9)
    d_out, s_out = np.empty(len(px)), np.empty(len(px))
    for i, (u, v) in enumerate(zip(px, py)):
        t = np.clip(((u - ax) * dx + (v - ay) * dy) / L2, 0, 1)
        qx, qy = ax + t * dx, ay + t * dy
        d = np.hypot(u - qx, v - qy)
        j = int(np.argmin(d))
        d_out[i], s_out[i] = d[j], s_cum[j] + t[j] * np.sqrt(L2[j])
    return d_out, s_out


def proprietes(f):
    p = f["properties"]
    via = next((lk for lk in f.get("links", []) if lk.get("rel") == "via"), {})
    lic = next((lk for lk in f.get("links", []) if lk.get("rel") == "license"), {})
    fov = (p.get("pers:interior_orientation") or {}).get("field_of_view")
    proj = (p.get("exif") or {}).get("Xmp.GPano.ProjectionType", "")
    prod = [pr["name"] for pr in f.get("providers", []) if "producer" in pr.get("roles", [])]
    return dict(
        id=f["id"], collection=f.get("collection", ""), lon=f["geometry"]["coordinates"][0], lat=f["geometry"]["coordinates"][1],
        date=p.get("datetime", "")[:10], azimut=p.get("view:azimuth"), fov=fov,
        est_360=bool(fov == 360 or proj.lower() == "equirectangular"),
        instance=via.get("instance_name", ""), instance_url=via.get("href", ""),
        licence=p.get("license", ""), licence_url=lic.get("href", ""),
        auteur=", ".join(prod) or p.get("geovisio:producer", ""),
        sd=f["assets"].get("sd", {}).get("href", ""), hd=f["assets"].get("hd", {}).get("href", ""),
    )


def main():
    CACHE.mkdir(exist_ok=True)
    g = vg.lire_gps(GPS, 180.0)
    k = g["garde"]
    t, lat, lon, v, cap = g["t"][k], g["lat"][k], g["lon"][k], g["v"][k], g["cap"][k]
    t_huawei = g["t0_sys"] + t + DECALAGE_HUAWEI_XIAOMI
    lat0, lon0 = float(np.mean(lat)), float(np.mean(lon))
    x, y = projeter(lat, lon, lat0, lon0)
    s = np.concatenate([[0], np.cumsum(np.hypot(np.diff(x), np.diff(y)))])
    print(f"Trace : {len(t)} points gardés, {s[-1] / 1000:.2f} km, {vg.heure(t_huawei[0])} → {vg.heure(t_huawei[-1])} (heure Huawei)")

    # tronçons de ~250 m -> boîtes englobantes avec marge
    bornes = np.searchsorted(s, np.arange(0, s[-1] + TRONCON_M, TRONCON_M))
    bornes = np.unique(np.clip(bornes, 0, len(s) - 1))
    feats, n_req, n_net = {}, 0, 0
    dlat = np.degrees(MARGE_M / R)
    for a, b in zip(bornes[:-1], bornes[1:]):
        la, lo = lat[a:b + 1], lon[a:b + 1]
        dlon = dlat / np.cos(np.radians(la.mean()))
        bbox = f"{lo.min() - dlon:.6f},{la.min() - dlat:.6f},{lo.max() + dlon:.6f},{la.max() + dlat:.6f}"
        url = f"{API}?bbox={bbox}&limit=500"
        while url:
            d, net = get_json(url)
            n_req += 1
            n_net += net
            for f in d.get("features", []):
                feats[f["id"]] = f
            url = next((lk["href"] for lk in d.get("links", []) if lk.get("rel") == "next"), None)
            if net:
                time.sleep(PAUSE_S)
        print(f"\r  requêtes {n_req} (réseau {n_net}), photos distinctes {len(feats)}", end="", flush=True)
    print()

    P = [proprietes(f) for f in feats.values()]
    if P:
        px, py = projeter(np.array([p["lat"] for p in P]), np.array([p["lon"] for p in P]), lat0, lon0)
        dph, sph = dist_polyligne(px, py, x, y, s)
    else:
        px = py = dph = sph = np.array([])
    for p, d_, s_ in zip(P, dph, sph):
        p["dist_route_m"], p["abscisse_m"] = round(float(d_), 2), round(float(s_), 1)
    proches = sorted([p for p in P if p["dist_route_m"] < RAYON_M], key=lambda p: p["abscisse_m"])

    # couverture par point de trace : distance à la photo proche la plus voisine
    if proches:
        qx, qy = projeter(np.array([p["lat"] for p in proches]), np.array([p["lon"] for p in proches]), lat0, lon0)
        d_pt = np.array([np.min(np.hypot(qx - u, qy - w)) for u, w in zip(x, y)])
    else:
        d_pt = np.full(len(x), np.inf)
    # couverture utilisable dans le sens de la marche : photo 360°, ou photo plate à <= 45° du cap GPS
    cap_l = np.unwrap(np.nan_to_num(cap, nan=0), period=360) % 360
    if proches:
        az = np.array([np.nan if p["azimut"] is None else float(p["azimut"]) for p in proches])
        e360 = np.array([p["est_360"] for p in proches])
        d_sens = np.empty(len(x))
        for i, (u, w_) in enumerate(zip(x, y)):
            ok = e360 | (np.abs((np.nan_to_num(az, nan=1e9) - cap_l[i] + 180) % 360 - 180) <= 45)
            d_sens[i] = np.min(np.hypot(qx[ok] - u, qy[ok] - w_)) if ok.any() else np.inf
        n100 = np.array([np.sum(np.abs(np.array([p["abscisse_m"] for p in proches]) - si) <= 50) for si in s])
    else:
        d_sens, n100 = np.full(len(x), np.inf), np.zeros(len(x))

    # écarts le long de la route, trous > 100 m (début et fin de trace compris)
    sa = np.array([p["abscisse_m"] for p in proches])
    bords = np.concatenate([[0.0], sa, [s[-1]]])
    ecarts = np.diff(sa) if len(sa) > 1 else np.array([])
    trous = []
    for i, (s1, s2) in enumerate(zip(bords[:-1], bords[1:])):
        if s2 - s1 > TROU_M:
            i1, i2 = np.searchsorted(s, s1), min(np.searchsorted(s, s2), len(s) - 1)
            trous.append(dict(de_m=round(float(s1)), a_m=round(float(s2)), longueur_m=round(float(s2 - s1)),
                              de_heure_huawei=vg.heure(t_huawei[i1]), a_heure_huawei=vg.heure(t_huawei[i2]),
                              debut_trace=bool(i == 0), fin_trace=bool(i == len(bords) - 2)))
    annees = Counter(p["date"][:4] for p in proches)
    res = dict(
        source_api=API, requetes=n_req, requetes_reseau=n_net, pause_s=PAUSE_S, troncon_m=TRONCON_M, marge_m=MARGE_M,
        trace=dict(points=int(len(t)), longueur_km=round(float(s[-1] / 1000), 3),
                   debut_huawei=vg.heure(t_huawei[0]), fin_huawei=vg.heure(t_huawei[-1])),
        photos_dans_boites=len(P), photos_moins_20m=len(proches),
        ecart_entre_photos_m=dict(median=round(float(np.median(ecarts)), 1) if len(ecarts) else None,
                                  maximal=round(float(ecarts.max()), 1) if len(ecarts) else None,
                                  note="écarts d'abscisse le long de la trace entre photos successives à < 20 m (photos des deux sens confondues)"),
        trous_sup_100m=trous, longueur_trous_km=round(sum(tr["longueur_m"] for tr in trous) / 1000, 3),
        part_trace_photo_20m=round(float(np.mean(d_pt < RAYON_M)), 4),
        part_trace_photo_20m_sens=round(float(np.mean(d_sens < RAYON_M)), 4),
        distance_photo_sens_m=dict(mediane=round(float(np.median(d_sens)), 1), p95=round(float(np.percentile(d_sens, 95)), 1),
                                   max=round(float(np.max(d_sens)), 1)),
        photos_par_100m_route=dict(mediane=float(np.median(n100)), min=int(n100.min()), max=int(n100.max())),
        dates=dict(min=min((p["date"] for p in proches), default=None), max=max((p["date"] for p in proches), default=None),
                   par_annee=dict(sorted(annees.items()))),
        part_360=round(float(np.mean([p["est_360"] for p in proches])), 4) if proches else None,
        instances=dict(Counter(p["instance"] for p in proches)), licences=dict(Counter(p["licence"] for p in proches)),
        auteurs=dict(Counter(p["auteur"] for p in proches)),
    )
    (ICI / "couverture.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    cols = ["id", "collection", "lat", "lon", "dist_route_m", "abscisse_m", "date", "azimut", "fov", "est_360",
            "instance", "instance_url", "licence", "licence_url", "auteur", "sd", "hd"]
    with open(ICI / "photos_route.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, cols, delimiter=";")
        w.writeheader()
        for p in proches:
            w.writerow({c: p[c] for c in cols})
    with open(ICI / "trace_couverture.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["t_xiaomi_s", "heure_huawei", "lat", "lon", "v_kmh", "cap_deg", "abscisse_m", "dist_photo_m",
                    "dist_photo_sens_m", "photos_20m_sur_100m"])
        for i in range(len(t)):
            w.writerow([f"{t[i]:.2f}", vg.heure(t_huawei[i]), f"{lat[i]:.6f}", f"{lon[i]:.6f}", f"{v[i] * 3.6:.1f}",
                        "" if np.isnan(cap[i]) else f"{cap[i]:.1f}", f"{s[i]:.1f}", f"{d_pt[i]:.1f}", f"{d_sens[i]:.1f}", int(n100[i])])

    # carte : trace colorée selon la distance à la photo la plus proche
    st.appliquer()
    fig, (ax,) = st.figure(1180, 820)
    classes = [(0, 5, "#1b5e3a", "< 5 m"), (5, 10, "#2e8b57", "5 à 10 m"), (10, 20, "#c98a3b", "10 à 20 m"),
               (20, 100, "#d9622b", "20 à 100 m"), (100, np.inf, "#b3261e", "> 100 m (trou)")]
    from matplotlib.collections import LineCollection
    segs = np.stack([np.c_[x[:-1], y[:-1]], np.c_[x[1:], y[1:]]], 1) / 1000
    for lo_, hi_, c, lab in classes:
        m = (d_sens >= lo_) & (d_sens < hi_)
        ax.add_collection(LineCollection(segs[m[:-1]], colors=c, linewidths=3, capstyle="round"))
        ax.plot([], [], color=c, lw=3, label=f"{lab} : {100 * m.mean():.1f} % des points".replace(".", ","))
    ax.autoscale()
    ax.plot(x[0] / 1000, y[0] / 1000, "o", color=st.ENCRE, ms=5)
    ax.annotate(f"départ {vg.heure(t_huawei[0])}", (x[0] / 1000, y[0] / 1000), xytext=(6, 6), textcoords="offset points", color=st.ENCRE)
    ax.plot(x[-1] / 1000, y[-1] / 1000, "s", color=st.ENCRE, ms=5)
    ax.annotate(f"fin {vg.heure(t_huawei[-1])}", (x[-1] / 1000, y[-1] / 1000), xytext=(6, -12), textcoords="offset points", color=st.ENCRE)
    ax.set_aspect("equal")
    ax.set_xlabel("Est (km)")
    ax.set_ylabel("Nord (km)")
    ax.set_title(f"Couverture Panoramax le long de la trace du 4/12 : {len(proches)} photos à moins de 20 m ; "
                 f"couleur = distance à la photo utilisable la plus proche (360°, ou plate à ≤ 45° du cap)")
    ax.legend(loc="upper right", title="distance, part des points de trace")
    st.enregistrer(fig, ICI / "carte_couverture.png")
    print(json.dumps({k_: res[k_] for k_ in res if k_ != "trous_sup_100m"}, ensure_ascii=False, indent=1))
    print(f"trous > 100 m : {len(trous)}")


if __name__ == "__main__":
    main()
