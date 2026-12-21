# -*- coding: utf-8 -*-
"""Couverture Panoramax complète de la trace du 4/12.

Le test (video_test/) interrogeait l'API par boîtes avec limit=500 ; 6 boîtes sur 194
ont renvoyé 500 photos, sans lien de page suivante : réponses tronquées. Ici, on
relit le cache du test (sans le modifier) et on réinterroge avec limit=10000 toute
boîte dont la réponse atteignait la limite. Nouveau cache : cache_api/.

Sorties : photos_route_complet.csv (photos à < 20 m de la trace), couverture_plates.json
(couverture par photos plates vers l'avant, Penegal en particulier), trace_plates.csv.
"""
import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chemins  # noqa: E402
ICI = chemins.FINALE               # sorties et cache de l'API (hors dépôt)
TEST = chemins.TEST
import couverture_panoramax as cp  # noqa: E402

UA = {"User-Agent": "depouillement-these/0.1 (couverture complete)"}
ANGLE = 20.0


def main():
    (ICI / "cache_api").mkdir(exist_ok=True)
    feats, n_req = {}, 0
    for f in sorted((TEST / "cache_api").glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        q = urllib.parse.unquote(f.stem)
        if len(d["features"]) >= 500:
            bbox = q.split("bbox=")[1].split("&")[0]
            url = f"{cp.API}?bbox={bbox}&limit=10000"
            dest = ICI / "cache_api" / (urllib.parse.quote(f"bbox={bbox}&limit=10000", safe="") + ".json")
            if dest.exists():
                d = json.loads(dest.read_text(encoding="utf-8"))
            else:
                with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180) as r:
                    d = json.load(r)
                dest.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
                n_req += 1
                time.sleep(1.5)
            print(f"  boîte {bbox} : {len(d['features'])} photos (limit 10000)")
            assert len(d["features"]) < 10000
        for ft in d["features"]:
            feats[ft["id"]] = ft
    print(f"  requêtes réseau : {n_req} ; photos distinctes : {len(feats)}")

    g = cp.vg.lire_gps(cp.GPS, 180.0)
    k = g["garde"]
    t, lat, lon, cap = g["t"][k], g["lat"][k], g["lon"][k], g["cap"][k]
    th = g["t0_sys"] + t + cp.DECALAGE_HUAWEI_XIAOMI
    lat0, lon0 = float(np.mean(lat)), float(np.mean(lon))
    x, y = cp.projeter(lat, lon, lat0, lon0)
    s = np.concatenate([[0], np.cumsum(np.hypot(np.diff(x), np.diff(y)))])
    # cap de route : corde sur 200 m (comme l'hyperlapse)
    su, iu = np.unique(s, return_index=True)
    def pos(sq):
        return np.interp(sq, su, x[iu]), np.interp(sq, su, y[iu])
    xa, ya = pos(np.clip(s - 100, 0, s[-1]))
    xb, yb = pos(np.clip(s + 100, 0, s[-1]))
    caproute = np.degrees(np.arctan2(xb - xa, yb - ya)) % 360

    P = [cp.proprietes(f) for f in feats.values()]
    px, py = cp.projeter(np.array([p["lat"] for p in P]), np.array([p["lon"] for p in P]), lat0, lon0)
    d_, s_ = cp.dist_polyligne(px, py, x, y, s)
    for p, a, b in zip(P, d_, s_):
        p["dist_route_m"], p["abscisse_m"] = round(float(a), 2), round(float(b), 1)
    proches = sorted([p for p in P if p["dist_route_m"] < 20], key=lambda p: p["abscisse_m"])
    cols = ["id", "collection", "lat", "lon", "dist_route_m", "abscisse_m", "date", "azimut", "fov", "est_360",
            "instance", "instance_url", "licence", "licence_url", "auteur", "sd", "hd"]
    with open(ICI / "photos_route_complet.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, cols, delimiter=";")
        w.writeheader()
        for p in proches:
            w.writerow({c: p[c] for c in cols})

    # couverture par point de trace : photo plate à < 20 m et à <= 20° du cap de route
    qx, qy = cp.projeter(np.array([p["lat"] for p in proches]), np.array([p["lon"] for p in proches]), lat0, lon0)
    az = np.array([np.nan if p["azimut"] is None else float(p["azimut"]) for p in proches])
    plate = np.array([not p["est_360"] for p in proches])
    pen = np.array(["enegal" in p["auteur"] for p in proches])
    col = np.array([p["collection"] for p in proches])
    cov_pen, cov_plate, cov_360 = np.zeros(len(x), bool), np.zeros(len(x), bool), np.zeros(len(x), bool)
    par_seq = defaultdict(int)
    for i in range(len(x)):
        dd = np.hypot(qx - x[i], qy - y[i])
        da = np.abs((np.nan_to_num(az, nan=1e9) - caproute[i] + 180) % 360 - 180)
        ok = (dd < 20) & plate & (da <= ANGLE)
        cov_plate[i] = ok.any()
        cov_pen[i] = (ok & pen).any()
        cov_360[i] = ((dd < 20) & ~plate).any()
        for c in set(col[ok & pen]):
            par_seq[c] += 1
    longueur = np.diff(s, append=s[-1])                      # longueur de route rattachée à chaque point
    def part(m):
        return dict(points=round(float(m.mean()), 4), longueur_km=round(float(longueur[m].sum() / 1000), 2))
    pen_ph = [p for p in proches if "enegal" in p["auteur"]]
    res = dict(
        photos_a_moins_de_20m=len(proches), longueur_trace_km=round(float(s[-1] / 1000), 2),
        critere="photo à < 20 m d'un point de trace, plate, azimut à <= 20° du cap de route (corde 200 m)",
        couverture_penegal=part(cov_pen), couverture_plates_toutes=part(cov_plate),
        couverture_plates_ou_360=part(cov_plate | cov_360),
        penegal=dict(photos_a_moins_de_20m=len(pen_ph),
                     sequences={c: dict(date=next(p["date"] for p in pen_ph if p["collection"] == c),
                                        licence=next(p["licence"] for p in pen_ph if p["collection"] == c),
                                        photos=sum(1 for p in pen_ph if p["collection"] == c),
                                        points_trace_couverts=par_seq.get(c, 0))
                                for c in dict.fromkeys(p["collection"] for p in pen_ph)},
                     licences=dict(Counter(p["licence"] for p in pen_ph)),
                     etendue_heure_huawei=[cp.vg.heure(th[cov_pen][0]), cp.vg.heure(th[cov_pen][-1])] if cov_pen.any() else None),
        plates_par_auteur=dict(Counter(p["auteur"] for p in proches if not p["est_360"])),
        licences_plates=dict(Counter(p["licence"] for p in proches if not p["est_360"])),
    )
    (ICI / "couverture_plates.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    with open(ICI / "trace_plates.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["heure_huawei", "lat", "lon", "abscisse_m", "cap_route_deg", "plate_penegal", "plate_autre", "photo_360"])
        for i in range(len(x)):
            w.writerow([cp.vg.heure(th[i]), f"{lat[i]:.6f}", f"{lon[i]:.6f}", f"{s[i]:.1f}", f"{caproute[i]:.1f}",
                        int(cov_pen[i]), int(cov_plate[i] and not cov_pen[i]), int(cov_360[i])])
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
